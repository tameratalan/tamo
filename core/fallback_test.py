"""Kart tiklamasi vs URL fallback — tek oturum karsilastirma."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal

from playwright.async_api import async_playwright

from bot.login import is_logged_in, login_with_token
from bot.navigation import (
    card_product_href,
    click_product_card,
    dismiss_overlays,
    goto_search_page,
    search_keyword,
    wait_for_product_page,
)
from bot.stealth import launch_persistent_context
from config import PROFILES_DIR
from core.log_bus import LOG_BUS
from core.parser import href_matches_product, parse_target, primary_product_id

FallbackMode = Literal["card_click", "url_goto"]
DEMETER = "demeter-api.trendyol.com"


@dataclass
class FallbackTestResult:
    ok: bool
    mode: FallbackMode
    error: str = ""
    found_page: int = 0
    path: str = ""
    referrer: str = ""
    demeter_events: int = 0
    product_id: str = ""

    def summary(self) -> str:
        if self.error:
            return f"Fallback test HATA ({self.mode}): {self.error}"
        ref = self.referrer[:70] if self.referrer else "(bos)"
        return (
            f"Fallback [{self.mode}] sayfa {self.found_page} | yol={self.path} | "
            f"referrer={ref} | demeter={self.demeter_events} | p-{self.product_id or '?'}"
        )


async def _find_card_on_search(page, bot_id: int, keyword: str, product_ids: list[str], max_pages: int):
    await search_keyword(page, bot_id, keyword, speed=2.0)
    for page_num in range(1, max_pages + 1):
        if page_num > 1:
            await goto_search_page(page, bot_id, keyword, page_num)
        links = page.locator("a[href*='-p-']")
        count = await links.count()
        for i in range(count):
            card = links.nth(i)
            href = await card_product_href(card)
            if href_matches_product(href, product_ids):
                return card, href, page_num
    return None, "", 0


async def run_fallback_test(
    *,
    mode: FallbackMode,
    product_url: str,
    keyword: str,
    email: str,
    token: str,
    headless: bool = True,
    max_pages: int = 15,
) -> FallbackTestResult:
    target = parse_target(product_url.strip(), default_keyword=keyword)
    ids = [target.product_id] if target.product_id else []
    if not ids:
        return FallbackTestResult(False, mode, error="Urun linkinde -p- ID yok")
    if not (token or "").strip():
        return FallbackTestResult(False, mode, error="Token yok")

    demeter = 0

    def on_req(req) -> None:
        nonlocal demeter
        if DEMETER in req.url:
            demeter += 1

    profile = f"fallback_test_{uuid.uuid4().hex[:8]}"
    prof_path = str((PROFILES_DIR / profile).resolve())
    LOG_BUS.emit("INFO", 0, f'Fallback test basladi: {mode} | "{keyword}"')

    async with async_playwright() as pw:
        ctx, _ = await launch_persistent_context(
            pw, prof_path, headless=headless, bot_id=1, desktop_only=False,
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        page.on("request", on_req)
        try:
            if not await login_with_token(page, token, email, 1, speed=2.0):
                return FallbackTestResult(False, mode, error="Token girisi basarisiz")
            if not await is_logged_in(page):
                return FallbackTestResult(False, mode, error="Oturum dogrulanamadi")

            card, href, found_page = await _find_card_on_search(
                page, 1, keyword, ids, max_pages=max(1, max_pages),
            )
            if not card:
                return FallbackTestResult(
                    False, mode, error=f"Urun bulunamadi ({max_pages} sayfa, \"{keyword}\")",
                )

            path = ""
            if mode == "card_click":
                clicked = await click_product_card(page, card, 1, href)
                path = "card_click" if clicked else "click_failed"
                if not clicked:
                    return FallbackTestResult(
                        False, mode, error="Kart tiklanamadi", found_page=found_page, path=path,
                    )
            else:
                url = href if href.startswith("http") else f"https://www.trendyol.com{href}"
                path = "url_goto_simulated"
                LOG_BUS.emit("WARNING", 1, "URL fallback testi — dogrudan goto (kart atlandi)")
                await page.goto(url, wait_until="domcontentloaded", timeout=25_000)
                await dismiss_overlays(page, 1)

            await page.wait_for_load_state("domcontentloaded", timeout=15_000)
            await wait_for_product_page(page, 1, timeout=12_000)
            await page.wait_for_timeout(2500)

            referrer = await page.evaluate("() => document.referrer || ''")
            pid = primary_product_id(page.url) or ""
            ok = href_matches_product(page.url, ids)
            res = FallbackTestResult(
                ok=ok,
                mode=mode,
                found_page=found_page,
                path=path,
                referrer=referrer,
                demeter_events=demeter,
                product_id=pid,
            )
            level = "SUCCESS" if ok else "WARNING"
            LOG_BUS.emit(level, 0, res.summary())
            return res
        finally:
            try:
                page.remove_listener("request", on_req)
                await ctx.close()
            except Exception:
                pass