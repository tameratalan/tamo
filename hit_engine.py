"""TrendyolHit — organik arama ve gezinti (hit) kampanya motoru."""

from __future__ import annotations

import asyncio
import hashlib
import random
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from playwright.async_api import Playwright, async_playwright

from bot.interactions import view_product_page
from bot.login import login_with_token, is_logged_in
from bot.navigation import dismiss_overlays, find_product_organically
from bot.stealth import launch_persistent_context
from config import PROFILES_DIR
from core.async_utils import interruptible_sleep, should_stop
from core.log_bus import LOG_BUS
from core.parser import ParsedTarget, href_matches_product, parse_target, primary_product_id
from core.rank_store import load_snapshot
from core.state import STATE
from rank_checker import resolve_product_ids, scan_rank


@dataclass
class HitJob:
    product_url: str
    keywords: list[str]
    max_pages: int = 50
    headless: bool = True
    guest_mode: bool = False
    accounts: list[tuple[str, str, str | None]] = field(default_factory=list)
    delay_between: float = 1.0
    parallel: int = 10
    total_hits: int = 50  # 0 = DURDUR'a kadar sonsuz dalga
    product_ids: list[str] = field(default_factory=list)
    split_by_keyword: bool = False  # toplam hit'i kelimelere esit bol
    session_timeout: float = 180.0  # tek oturum max saniye (cok sayfa taramasinda)
    dwell_on_product_ms: int = 4_000  # urun sayfasinda kalma (sn)
    rank_check_pages: int = 25  # hit oncesi sira taramasi max sayfa
    skip_rank_precheck: bool = True  # True: on kontrol + baslangic/anlik sira taramasi yok, hemen hit


class HitEngine:
    def __init__(self) -> None:
        self.stats: dict[str, int] = {"ok": 0, "fail": 0, "total": 0, "waves": 0}
        self.keyword_stats: dict[str, dict[str, int]] = {}
        self._excluded_keywords: set[str] = set()
        self._keyword_fail_counts: dict[str, int] = {}
        self._keyword_rank_pages: dict[str, int] = {}

    def stop(self) -> None:
        STATE.request_stop()
        LOG_BUS.emit("WARNING", 0, "DURDUR — islem kesiliyor...")

    def reset(self) -> None:
        STATE.reset_stop()
        self.stats = {"ok": 0, "fail": 0, "total": 0, "waves": 0}
        self.keyword_stats = {}
        self._excluded_keywords = set()
        self._keyword_fail_counts = {}
        self._keyword_rank_pages = {}

    def _seed_rank_pages_from_snapshot(self, job: HitJob) -> None:
        snap = load_snapshot()
        if not snap or not snap.results:
            return
        job_url = job.product_url.strip().rstrip("/")
        snap_url = (snap.product_url or "").strip().rstrip("/")
        if job_url and snap_url and job_url != snap_url:
            return
        for r in snap.results:
            if r.found and r.page > 0 and r.keyword:
                self._keyword_rank_pages.setdefault(r.keyword.strip(), r.page)

    def _search_page_window(self, job: HitJob, keyword: str) -> tuple[int, int, bool]:
        """
        Donus: (baslangic_sayfa, bitis_sayfa, dar_pencere_kullanildi).
        Sira atla acikken bilinen sayfa varsa ~onceki sayfadan baslar (or. 148-151).
        """
        cap = max(1, job.max_pages)
        known = self._keyword_rank_pages.get(keyword)
        margin_before = 1
        margin_after = 2
        if known is not None and known > 0:
            start = max(1, known - margin_before)
            end = min(cap, known + margin_after)
            return start, max(end, start), True
        if job.skip_rank_precheck:
            return 1, cap, False
        cap = max(job.rank_check_pages, 15)
        return 1, min(job.max_pages, cap), False

    def _active_keywords(self, keywords: list[str]) -> list[str]:
        return [k for k in keywords if k not in self._excluded_keywords]

    async def _filter_ranked_keywords(self, job: HitJob, keywords: list[str]) -> list[str]:
        """Organik hit oncesi: sadece siralamada bulunan kelimeleri birak."""
        ranked: list[str] = []
        check_pages = max(1, min(job.max_pages, job.rank_check_pages))
        LOG_BUS.emit(
            "INFO",
            0,
            f"Siralama on kontrolu ({len(keywords)} kelime, max {check_pages} sayfa)...",
        )
        for kw in keywords:
            if should_stop():
                break
            result = await scan_rank(
                job.product_url,
                kw,
                max_pages=check_pages,
                headless=job.headless,
                desktop_only=False,
            )
            if result.found:
                ranked.append(kw)
                self._keyword_rank_pages[kw] = result.page
                LOG_BUS.emit(
                    "SUCCESS",
                    0,
                    f'Hit icin uygun: "{kw}" (sayfa {result.page}, sira ~{result.estimated_rank})',
                )
            else:
                self._excluded_keywords.add(kw)
                LOG_BUS.emit(
                    "WARNING",
                    0,
                    f'Atlandi — siralamada yok: "{kw}" ({result.pages_scanned} sayfa tarandi)',
                )
        return ranked

    def _emit_rank(self, phase: str, keyword: str, result) -> None:
        """Dashboard icin yapisal sira satiri yayinlar: SIRA|phase|keyword|rank|found"""
        rank = int(getattr(result, "estimated_rank", 0) or 0) if result else 0
        found = 1 if (result and getattr(result, "found", False)) else 0
        LOG_BUS.emit("INFO", 0, f"SIRA|{phase}|{keyword}|{rank}|{found}")

    async def _scan_and_emit_rank(self, job: HitJob, keyword: str, phase: str) -> None:
        """Bir kelimenin anlik sirasini tarar ve dashboard'a yayinlar."""
        if not keyword:
            return
        try:
            pages = max(1, min(job.max_pages, max(job.rank_check_pages, 15)))
            result = await scan_rank(
                job.product_url,
                keyword,
                max_pages=pages,
                headless=job.headless,
                desktop_only=False,
            )
            self._emit_rank(phase, keyword, result)
            if result and result.found:
                label = "Baslangic sirasi" if phase == "initial" else "Anlik sira"
                LOG_BUS.emit(
                    "INFO", 0,
                    f'{label}: "{keyword}" ~{result.estimated_rank}. sira (sayfa {result.page})',
                )
            elif phase == "initial":
                LOG_BUS.emit(
                    "WARNING", 0,
                    f'Baslangic sirasi bulunamadi: "{keyword}" (siralamada gorunmuyor)',
                )
        except Exception as exc:
            LOG_BUS.emit("WARNING", 0, f"Sira taramasi hatasi ({keyword}): {exc}")

    def _init_keyword_stats(self, keywords: list[str]) -> None:
        self.keyword_stats = {kw: {"ok": 0, "fail": 0} for kw in keywords}

    def _record_keyword_result(self, keyword: str, ok: bool) -> None:
        if keyword not in self.keyword_stats:
            self.keyword_stats[keyword] = {"ok": 0, "fail": 0}
        if ok:
            self.keyword_stats[keyword]["ok"] += 1
        else:
            self.keyword_stats[keyword]["fail"] += 1

    def _keyword_for_session(self, job: HitJob, keywords: list[str], index: int) -> str:
        active = self._active_keywords(keywords)
        if not active:
            return keywords[0] if keywords else ""
        if len(active) == 1:
            return active[0]
        if not job.split_by_keyword or job.total_hits <= 0:
            return active[index % len(active)]
        per_kw = max(1, job.total_hits // len(active))
        extra = job.total_hits % len(active)
        slots: list[str] = []
        for i, kw in enumerate(active):
            n = per_kw + (1 if i < extra else 0)
            slots.extend([kw] * n)
        if index < len(slots):
            return slots[index]
        return active[index % len(active)]

    def _profile_name(self, index: int, guest: bool, email: str | None = None) -> str:
        if guest:
            return f"guest_{index}_{uuid.uuid4().hex[:8]}"
        if email:
            digest = hashlib.md5(email.strip().lower().encode()).hexdigest()[:12]
            return f"acc_{digest}"
        return f"hit_profile_{index}"

    async def _run_one(
        self,
        pw: Playwright,
        job: HitJob,
        keyword: str,
        session_index: int,
        email: str | None,
        password: str | None,
        token: str | None = None,
    ) -> bool:
        if should_stop():
            return False

        bot_id = session_index + 1
        target = parse_target(job.product_url, default_keyword=keyword)
        profile = self._profile_name(session_index, job.guest_mode, email)
        prof_path = str((PROFILES_DIR / profile).resolve())
        # Headless cok hizlanirsa sayfa/analytics tam tetiklenmeyebilir
        speed = 1.0 if job.headless else 1.0
        scroll_bursts = 4 if job.headless else 5

        await asyncio.sleep(random.uniform(0.3, 2.0))

        pid = target.product_id or "?"
        LOG_BUS.emit(
            "INFO",
            bot_id,
            f"#{session_index + 1} | hedef -p-{pid} | \"{keyword}\" | "
            f"hesap={email or '?'}",
        )

        ctx, _device = await launch_persistent_context(
            pw,
            prof_path,
            headless=job.headless,
            bot_id=bot_id,
            desktop_only=False,
            enable_buster=not job.headless,
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        demeter_events = 0

        def _count_demeter(req) -> None:
            nonlocal demeter_events
            if "demeter-api.trendyol.com" in req.url:
                demeter_events += 1

        page.on("request", _count_demeter)

        try:
            if not email or not (token or "").strip():
                LOG_BUS.emit("ERROR", bot_id, "Token yok — hesapli organik hit icin token gerekli")
                return False
            if not await login_with_token(page, token, email, bot_id, speed=speed):
                LOG_BUS.emit("ERROR", bot_id, "Token ile giris basarisiz")
                return False
            if not await is_logged_in(page):
                LOG_BUS.emit("ERROR", bot_id, "Oturum acilamadi")
                return False

            if not target.product_id:
                LOG_BUS.emit("ERROR", bot_id, "Hedef urun ID yok — baska urune tiklanmaz, iptal")
                return False
            search_target = ParsedTarget(
                raw=target.raw,
                product_id=target.product_id,
                product_url=target.product_url,
                search_keyword=keyword,
            )
            ids = job.product_ids or ([target.product_id] if target.product_id else [])
            start_p, end_p, jumped = self._search_page_window(job, keyword)
            known = self._keyword_rank_pages.get(keyword)
            if jumped and known:
                LOG_BUS.emit(
                    "INFO",
                    bot_id,
                    f'Hedef p-{ids[0]} — sira atla: sayfa {start_p}-{end_p} '
                    f'(son bilinen ~{known}, slider {job.max_pages})',
                )
            else:
                LOG_BUS.emit(
                    "INFO",
                    bot_id,
                    f"Hedef p-{ids[0]} araniyor (sayfa 1-{end_p}, slider {job.max_pages})",
                )
            found, found_page = await find_product_organically(
                page,
                bot_id,
                search_target,
                max_pages=end_p,
                start_page=start_p,
                end_page=end_p,
                speed=speed,
                product_ids=ids,
            )
            if found and found_page > 0:
                self._keyword_rank_pages[keyword] = found_page

            if should_stop():
                LOG_BUS.emit("WARNING", bot_id, "Oturum durduruldu")
                return False
            if not found and jumped:
                LOG_BUS.emit(
                    "WARNING",
                    bot_id,
                    f"Sayfa {start_p}-{end_p} icinde yok — tam tarama 1-{job.max_pages}",
                )
                self._keyword_rank_pages.pop(keyword, None)
                found, found_page = await find_product_organically(
                    page,
                    bot_id,
                    search_target,
                    max_pages=job.max_pages,
                    start_page=1,
                    end_page=job.max_pages,
                    speed=speed,
                    product_ids=ids,
                )
                if found and found_page > 0:
                    self._keyword_rank_pages[keyword] = found_page
            if should_stop():
                LOG_BUS.emit("WARNING", bot_id, "Oturum durduruldu")
                return False
            if not found:
                fails = self._keyword_fail_counts.get(keyword, 0) + 1
                self._keyword_fail_counts[keyword] = fails
                if fails >= 3:
                    self._excluded_keywords.add(keyword)
                    LOG_BUS.emit(
                        "WARNING",
                        bot_id,
                        f'"{keyword}" — 3 basarisiz deneme; kelime atlandi',
                    )
                else:
                    LOG_BUS.emit(
                        "WARNING",
                        bot_id,
                        f'"{keyword}" — hedef -p-{pid} bulunamadi ({fails}/3)',
                    )
                return False

            await dismiss_overlays(page, bot_id)
            await view_product_page(page, bot_id, speed=speed, scroll_bursts=scroll_bursts)
            dwell = max(2_000, int(job.dwell_on_product_ms))
            await page.wait_for_timeout(dwell)

            opened = primary_product_id(page.url) or "?"
            if not href_matches_product(page.url, ids):
                LOG_BUS.emit("ERROR", bot_id, f"Hit sayilmadi — yanlis urun p-{opened}")
                return False
            demeter_note = (
                f"demeter={demeter_events}"
                if demeter_events > 0
                else "demeter=0"
            )
            LOG_BUS.emit(
                "SUCCESS",
                bot_id,
                f"HIT SAYILDI OK #{self.stats['ok'] + 1} | -p-{opened} | {demeter_note} | "
                f"~{dwell // 1000}sn urun",
            )
            return True
        finally:
            try:
                page.remove_listener("request", _count_demeter)
            except Exception:
                pass
            try:
                await asyncio.wait_for(ctx.close(), timeout=10.0)
            except asyncio.TimeoutError:
                LOG_BUS.emit("WARNING", bot_id, "Tarayici kapanma zaman asimi")
            except Exception:
                pass
            await asyncio.sleep(0.1)

    def _session_credentials(
        self,
        job: HitJob,
        index: int,
        keywords: list[str],
    ) -> tuple[str, str | None, str | None, str | None]:
        kw = self._keyword_for_session(job, keywords, index)
        acc = job.accounts[index % len(job.accounts)]
        email = acc[0]
        pwd = acc[1] if len(acc) >= 2 else ""
        tok = acc[2] if len(acc) >= 3 else None
        return kw, email, pwd, tok

    async def _run_wave(
        self,
        pw: Playwright,
        job: HitJob,
        keywords: list[str],
        *,
        wave_size: int,
        start_index: int,
    ) -> tuple[int, int]:
        """Paralel dalga — wave_size tarayici ayni anda."""
        sem = asyncio.Semaphore(max(1, job.parallel))

        async def _guarded(idx: int) -> bool:
            if should_stop():
                return False
            async with sem:
                if should_stop():
                    return False
                kw, email, pwd, tok = self._session_credentials(job, idx, keywords)
                bot_id = idx + 1
                try:
                    ok = await asyncio.wait_for(
                        self._run_one(pw, job, kw, idx, email, pwd, tok),
                        timeout=job.session_timeout,
                    )
                except asyncio.TimeoutError:
                    LOG_BUS.emit(
                        "ERROR",
                        bot_id,
                        f'Oturum zaman asimi ({int(job.session_timeout)}sn) — "{kw}" atlandi',
                    )
                    ok = False
                except Exception as exc:
                    LOG_BUS.emit("ERROR", bot_id, f"Oturum hatasi: {exc}")
                    ok = False
                self._record_keyword_result(kw, ok)
                if ok:
                    self.stats["ok"] += 1
                else:
                    self.stats["fail"] += 1
                self.stats["total"] = self.stats["ok"] + self.stats["fail"]
                return ok

        tasks = [_guarded(start_index + i) for i in range(wave_size)]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        ok = fail = 0
        for r in results:
            if r is True:
                ok += 1
            elif r is False:
                fail += 1
            else:
                fail += 1
        return ok, fail

    async def _resolve_product_ids(self, pw: Playwright, product_url: str) -> list[str]:
        """Siralama tarayicisi ile ayni: link + urun sayfasindaki tum varyant ID'leri."""
        profile = f"id_resolve_{uuid.uuid4().hex[:8]}"
        prof_path = str((PROFILES_DIR / profile).resolve())
        ctx = None
        try:
            ctx, _ = await launch_persistent_context(
                pw, prof_path, headless=True, bot_id=0,
                desktop_only=True, enable_buster=False,
            )
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            return await resolve_product_ids(page, product_url)
        except Exception as exc:
            LOG_BUS.emit("WARNING", 0, f"ID cozme hatasi: {exc}")
            return []
        finally:
            if ctx:
                try:
                    await ctx.close()
                except Exception:
                    pass
            try:
                shutil.rmtree(Path(prof_path), ignore_errors=True)
            except Exception:
                pass

    async def run(self, job: HitJob) -> dict[str, int]:
        self.reset()
        LOG_BUS.clear()

        if not job.product_url.strip():
            LOG_BUS.emit("ERROR", 0, "Urun linki bos")
            return self.stats

        keywords = [k.strip() for k in job.keywords if k.strip()]
        if not keywords:
            LOG_BUS.emit("ERROR", 0, "Anahtar kelime bos")
            return self.stats

        job.guest_mode = False
        token_accounts = [
            (e, p, t) for e, p, t in job.accounts
            if (t or "").strip()
        ]
        if not token_accounts:
            LOG_BUS.emit(
                "ERROR", 0,
                "Token'li hesap gerekli — Hesaplar menusunden yukleyin (email:token)",
            )
            return self.stats
        job.accounts = token_accounts

        target = parse_target(job.product_url, default_keyword=keywords[0] if keywords else "")
        if not target.product_id:
            LOG_BUS.emit(
                "ERROR",
                0,
                "Organik mod: linkte -p-URUNID olmali (sadece o urune hit)",
            )
            return self.stats

        parallel = max(1, min(job.parallel, 100))
        unlimited = job.total_hits <= 0

        if unlimited:
            planned = "sonsuz (DURDUR)"
        else:
            planned = str(job.total_hits or len(keywords))

        try:
            import socket

            socket.getaddrinfo("www.trendyol.com", 443, type=socket.SOCK_STREAM)
        except OSError as exc:
            LOG_BUS.emit(
                "ERROR",
                0,
                f"DNS kontrolu basarisiz — trendyol.com cozulemiyor ({exc}). "
                "Hit baslamadan internet/VPN/IP degistirici kontrol edin.",
            )
            return self.stats

        LOG_BUS.emit(
            "INFO",
            0,
            f"HEDEF -p-{target.product_id or '?'} | {parallel} tarayici paralel | "
            f"toplam hit: {planned} | {len(keywords)} kelime | arka plan",
        )
        if len(keywords) > 1:
            kw_list = ", ".join(f'"{k}"' for k in keywords[:4])
            extra = f" (+{len(keywords) - 4})" if len(keywords) > 4 else ""
            LOG_BUS.emit("INFO", 0, f"Coklu kelime: {kw_list}{extra} — ayni dalgada paralel")
            if job.split_by_keyword and job.total_hits > 0:
                per = max(1, job.total_hits // len(keywords))
                LOG_BUS.emit(
                    "INFO",
                    0,
                    f"Esit bolme: ~{per} hit / kelime (toplam {job.total_hits})",
                )
        if parallel >= 15:
            LOG_BUS.emit(
                "WARNING",
                0,
                f"{parallel} paralel = ayni anda {parallel} Chrome; 8GB RAM icin 3-5, 16GB icin 8-12 onerilir",
            )
        elif parallel >= 8:
            LOG_BUS.emit(
                "INFO",
                0,
                f"{parallel} paralel tarayici — RAM/CPU yuksek olabilir",
            )

        completed = 0
        session_index = 0

        async with async_playwright() as pw:
            job.product_ids = await self._resolve_product_ids(pw, job.product_url)
            if not job.product_ids and target.product_id:
                job.product_ids = [target.product_id]
            if job.product_ids:
                preview = ", ".join(f"p-{x}" for x in job.product_ids)
                LOG_BUS.emit(
                    "INFO",
                    0,
                    f"Hedef ID (sadece link): {preview}",
                )

            self._seed_rank_pages_from_snapshot(job)
            seeded = [k for k in keywords if k in self._keyword_rank_pages]
            if seeded:
                LOG_BUS.emit(
                    "INFO",
                    0,
                    "Kayitli sira sayfalari: "
                    + ", ".join(f'"{k}"→s.{self._keyword_rank_pages[k]}' for k in seeded[:4]),
                )

            if job.skip_rank_precheck:
                LOG_BUS.emit(
                    "INFO",
                    0,
                    f"Sira on kontrolu atlandi — {len(keywords)} kelime ile hit basliyor "
                    f"(arama max {min(job.max_pages, max(job.rank_check_pages, 15))} sayfa/kelime)",
                )
            else:
                keywords = await self._filter_ranked_keywords(job, keywords)
                if not keywords:
                    LOG_BUS.emit(
                        "ERROR",
                        0,
                        "Hicbir kelimede urun siralamada bulunamadi — hit baslatilmadi. "
                        'Operasyon Paneli\'nde "Sira atla" acin veya siralamada olan kelime kullanin '
                        '(ornek: retinol krem dr snail).',
                    )
                    return self.stats
            skipped = self._excluded_keywords
            if skipped:
                kw_preview = ", ".join(f'"{k}"' for k in keywords)
                LOG_BUS.emit(
                    "INFO",
                    0,
                    f"Hit sadece {len(keywords)} kelime icin: {kw_preview}",
                )

            self._init_keyword_stats(keywords)

            primary_kw = keywords[0] if keywords else ""
            scan_ranks_during_hit = not job.skip_rank_precheck
            if primary_kw and scan_ranks_during_hit and not should_stop():
                LOG_BUS.emit("INFO", 0, f'Baslangic sirasi taraniyor: "{primary_kw}"...')
                await self._scan_and_emit_rank(job, primary_kw, "initial")
            elif primary_kw and job.skip_rank_precheck:
                LOG_BUS.emit(
                    "INFO",
                    0,
                    f'Sira atla acik — baslangic sira taramasi yok, dalgalar hemen basliyor '
                    f'(sira icin Organik Hit\'te "Sira tara" kullanin).',
                )

            if unlimited:
                while not should_stop():
                    if not self._active_keywords(keywords):
                        LOG_BUS.emit("WARNING", 0, "Tum kelimeler siralama disi — hit durduruldu")
                        break
                    wave = parallel
                    self.stats["waves"] += 1
                    LOG_BUS.emit(
                        "INFO",
                        0,
                        f"Dalga {self.stats['waves']}: {wave} tarayici baslatiliyor...",
                    )
                    ok, fail = await self._run_wave(
                        pw, job, keywords, wave_size=wave, start_index=session_index,
                    )
                    session_index += wave
                    LOG_BUS.emit(
                        "INFO",
                        0,
                        f"Dalga bitti: +{ok} OK / +{fail} FAIL | "
                        f"toplam {self.stats['ok']} OK / {self.stats['fail']} FAIL",
                    )
                    if should_stop():
                        break
                    if scan_ranks_during_hit and primary_kw and self.stats["waves"] % 2 == 0:
                        await self._scan_and_emit_rank(job, primary_kw, "live")
                    if job.delay_between > 0:
                        if not await interruptible_sleep(job.delay_between):
                            break
            else:
                total = job.total_hits if job.total_hits > 0 else len(keywords)
                self.stats["total"] = total
                while completed < total and not should_stop():
                    if not self._active_keywords(keywords):
                        LOG_BUS.emit("WARNING", 0, "Tum kelimeler siralama disi — hit durduruldu")
                        break
                    wave = min(parallel, total - completed)
                    self.stats["waves"] += 1
                    ok, fail = await self._run_wave(
                        pw, job, keywords, wave_size=wave, start_index=session_index,
                    )
                    session_index += wave
                    completed += wave
                    LOG_BUS.emit(
                        "INFO",
                        0,
                        f"Dalga {self.stats['waves']} bitti · {completed}/{total} · "
                        f"OK {self.stats['ok']} FAIL {self.stats['fail']}",
                    )
                    if should_stop():
                        break
                    if (
                        scan_ranks_during_hit
                        and primary_kw
                        and completed < total
                        and self.stats["waves"] % 2 == 0
                    ):
                        await self._scan_and_emit_rank(job, primary_kw, "live")
                    if completed < total and job.delay_between > 0:
                        if not await interruptible_sleep(job.delay_between):
                            break

        if should_stop():
            LOG_BUS.emit(
                "WARNING",
                0,
                f"Durduruldu: {self.stats['ok']} OK / {self.stats['fail']} FAIL "
                f"({self.stats['waves']} dalga)",
            )
        else:
            LOG_BUS.emit(
                "INFO",
                0,
                f"Bitti: {self.stats['ok']} OK / {self.stats['fail']} FAIL "
                f"({self.stats['waves']} dalga)",
            )
        return self.stats
