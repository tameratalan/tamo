"""Organik hit dogrulama — tek oturum, adim adim kanit toplar."""

from __future__ import annotations

import asyncio
import json
import re
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from playwright.async_api import async_playwright

from accounts_loader import load_accounts_full
from bot.login import is_logged_in, login_with_token
from bot.navigation import (
    click_product_card,
    dismiss_overlays,
    find_product_organically,
    wait_for_product_page,
)
from bot.interactions import view_product_page
from bot.stealth import launch_persistent_context
from config import PROFILES_DIR, resolve_accounts_path
from core.parser import ParsedTarget, parse_target, primary_product_id


PRODUCT_URL = (
    "https://www.trendyol.com/dr-snail/retinol-krem-50ml-p-1160916361"
)
KEYWORD = "retinol krem dr snail"
TRACK_PATTERNS = (
    "demeter",
    "collect",
    "analytics",
    "pageview",
    "impression",
    "event",
    "metric",
    "track",
    "gateway",
)


@dataclass
class HitProof:
    login_ok: bool = False
    search_referrer: bool = False
    product_found: bool = False
    click_method: str = ""
    final_url: str = ""
    final_pid: str = ""
    product_page_ok: bool = False
    title: str = ""
    track_requests: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def verified(self) -> bool:
        return (
            self.login_ok
            and self.product_found
            and self.product_page_ok
            and self.final_pid == "1160916361"
            and bool(self.track_requests)
        )


async def verify_one_hit(headless: bool = True) -> HitProof:
    proof = HitProof()
    accs = load_accounts_full(resolve_accounts_path())
    token_accs = [(e, p, t) for e, p, t in accs if (t or "").strip()]
    if not token_accs:
        proof.errors.append("Token'li hesap yok")
        return proof

    email, _pwd, token = token_accs[0]
    target = parse_target(PRODUCT_URL, default_keyword=KEYWORD)
    profile = f"verify_{uuid.uuid4().hex[:8]}"
    prof_path = str((PROFILES_DIR / profile).resolve())

    async with async_playwright() as pw:
        ctx, _ = await launch_persistent_context(
            pw, prof_path, headless=headless, bot_id=1, desktop_only=False,
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        search_url_before = ""

        def on_request(req) -> None:
            url = req.url.lower()
            if any(p in url for p in TRACK_PATTERNS):
                proof.track_requests.append(req.url[:160])

        page.on("request", on_request)

        try:
            if not await login_with_token(page, token, email, 1, speed=2.0):
                proof.errors.append("Token girisi basarisiz")
                return proof
            proof.login_ok = await is_logged_in(page)
            if not proof.login_ok:
                proof.errors.append("Oturum dogrulanamadi")
                return proof

            search_target = ParsedTarget(
                raw=target.raw,
                product_id=target.product_id,
                product_url=target.product_url,
                search_keyword=KEYWORD,
            )

            # Arama sayfasina git, referrer icin URL kaydet
            await page.goto(
                f"https://www.trendyol.com/sr?q={KEYWORD.replace(' ', '%20')}",
                wait_until="domcontentloaded",
                timeout=30_000,
            )
            search_url_before = page.url

            found, _found_page = await find_product_organically(
                page, 1, search_target, max_pages=5, speed=2.0,
                product_ids=[target.product_id or "1160916361"],
            )
            proof.product_found = found
            if not found:
                proof.errors.append("Urun arama sonuclarinda bulunamadi")
                return proof

            proof.final_url = page.url
            proof.final_pid = primary_product_id(page.url) or ""
            proof.search_referrer = "sr?" in search_url_before or "/sr" in search_url_before

            proof.product_page_ok = await wait_for_product_page(page, 1, timeout=12_000)
            if not proof.product_page_ok:
                proof.errors.append("Urun sayfasi icerigi yuklenmedi")

            try:
                title_el = page.locator("[data-testid='product-title'], h1").first
                proof.title = (await title_el.inner_text(timeout=5000)).strip()[:100]
            except Exception:
                pass

            await dismiss_overlays(page, 1)
            await view_product_page(page, 1, speed=2.0, scroll_bursts=2)
            await page.wait_for_timeout(4000)

            # Ek tracking istekleri icin bekle
            await asyncio.sleep(2)

        finally:
            try:
                await ctx.close()
            except Exception:
                pass

    return proof


def main() -> int:
    headless = "--visible" not in sys.argv
    print("=" * 60)
    print("ORGANIK HIT DOGRULAMA")
    print(f"Urun: {PRODUCT_URL}")
    print(f"Kelime: {KEYWORD}")
    print(f"Mod: {'headless' if headless else 'gorunur tarayici'}")
    print("=" * 60)

    t0 = time.time()
    proof = asyncio.run(verify_one_hit(headless=headless))
    elapsed = time.time() - t0

    print()
    print("--- SONUC ---")
    print(f"Giris OK          : {proof.login_ok}")
    print(f"Arama yapildi     : {proof.search_referrer}")
    print(f"Urun bulundu      : {proof.product_found}")
    print(f"Urun sayfasi OK   : {proof.product_page_ok}")
    print(f"Final URL         : {proof.final_url[:90]}")
    print(f"Final urun ID     : p-{proof.final_pid}")
    print(f"Baslik            : {proof.title[:70] if proof.title else '-'}")
    print(f"Tracking istekleri: {len(proof.track_requests)}")
    for u in proof.track_requests[:8]:
        print(f"  · {u}")
    if len(proof.track_requests) > 8:
        print(f"  ... +{len(proof.track_requests) - 8} daha")

    if proof.errors:
        print("Hatalar:")
        for e in proof.errors:
            print(f"  ! {e}")

    print()
    if proof.verified:
        print(f"DOGRULANDI: Hit gercekten atildi ({elapsed:.0f}s)")
        print("Trendyol sunucularina urun sayfasi istekleri ve tracking eventleri gitti.")
    else:
        print(f"BASARISIZ: Hit dogrulanamadi ({elapsed:.0f}s)")
        if proof.product_found and proof.final_pid == "1160916361" and not proof.track_requests:
            print("Not: Sayfa acildi ama analytics istegi yakalanmadi — yine de sayfa goruntulenmis olabilir.")

    report = {
        "verified": proof.verified,
        "login_ok": proof.login_ok,
        "product_found": proof.product_found,
        "product_page_ok": proof.product_page_ok,
        "final_pid": proof.final_pid,
        "final_url": proof.final_url,
        "title": proof.title,
        "track_count": len(proof.track_requests),
        "track_samples": proof.track_requests[:15],
        "errors": proof.errors,
        "elapsed_sec": round(elapsed, 1),
    }
    out = Path(__file__).parent / "verify_hit_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nRapor: {out}")
    return 0 if proof.verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
