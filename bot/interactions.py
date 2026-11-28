from __future__ import annotations

import random

from playwright.async_api import Page

from bot.human import bezier_move, human_click, human_delay, quick_click, scroll_to_element, smooth_scroll
from bot.navigation import dismiss_overlays
from bot.qa import ask_product_question
from bot.selectors import SELECTORS
from config import FeatureFlags
from core.log_bus import LOG_BUS


async def _favorite_is_active(page: Page) -> bool:
    fav = page.locator("[data-testid='favorite-toggle']").first
    try:
        if await fav.count() == 0:
            return False
        cls = await fav.evaluate(
            "el => (el.querySelector('i')?.className || '') + ' ' + (el.getAttribute('aria-pressed') || '')",
            timeout=2000,
        )
        low = cls.lower()
        return (
            "heart-filled" in low
            or "i-heart-fill" in low
            or "aria-pressed=true" in low.replace(" ", "")
            or "_red_" in low
        )
    except Exception:
        return False


async def _cart_button_state(page: Page) -> str:
    for sel in SELECTORS["add_to_cart"].split(", "):
        loc = page.locator(sel.strip()).first
        try:
            if await loc.count() > 0 and await loc.is_visible(timeout=1500):
                return (await loc.inner_text(timeout=2000)).strip()
        except Exception:
            continue
    return ""


async def view_product_page(page: Page, bot_id: int, speed: float, *, scroll_bursts: int) -> None:
    LOG_BUS.emit("INFO", bot_id, "👀 Ürün inceleniyor...")
    await smooth_scroll(page, bot_id, bursts=scroll_bursts, speed=speed)
    title = page.locator(SELECTORS["product_title"]).first
    try:
        t = await title.inner_text(timeout=6000)
        LOG_BUS.emit("INFO", bot_id, f"📦 {t.strip()[:80]}")
    except Exception:
        pass


async def browse_photo_gallery(page: Page, bot_id: int, speed: float) -> None:
    LOG_BUS.emit("INFO", bot_id, "🖼️ Fotoğraflara bakılıyor...")
    imgs = page.locator(SELECTORS["gallery_image"])
    count = min(await imgs.count(), 5)
    for i in range(count):
        try:
            await imgs.nth(i).click(timeout=3000)
            await human_delay(bot_id, 1.5, 3.5, label="Fotoğraf inceleme", speed=speed)
            nxt = page.locator(SELECTORS["gallery_next"]).first
            if await nxt.is_visible(timeout=1000):
                await nxt.click()
        except Exception:
            pass


async def read_reviews(page: Page, bot_id: int, speed: float) -> None:
    LOG_BUS.emit("INFO", bot_id, "💬 Yorumlar okunuyor...")
    tab = page.locator(SELECTORS["reviews_tab"]).first
    try:
        if await tab.is_visible(timeout=4000):
            await tab.click()
            await human_delay(bot_id, 2, 4, speed=speed)
    except Exception:
        await scroll_to_element(page, SELECTORS["review_item"], bot_id)

    reviews = page.locator(SELECTORS["review_item"])
    count = min(await reviews.count(), 4)
    for i in range(count):
        await reviews.nth(i).scroll_into_view_if_needed()
        read_time = random.uniform(3, 8) / max(speed, 0.1)
        LOG_BUS.emit("INFO", bot_id, f"📖 Yorum okuma ({read_time:.0f}sn)...")
        await human_delay(bot_id, read_time * 0.8, read_time * 1.2, speed=speed)


async def like_review(page: Page, bot_id: int, speed: float) -> None:
    btn = page.locator(SELECTORS["review_helpful"]).first
    try:
        if await btn.is_visible(timeout=3000):
            await btn.click()
            LOG_BUS.emit("SUCCESS", bot_id, "👍 Faydalı butonuna basıldı.")
            await human_delay(bot_id, 1, 2, speed=speed)
    except Exception:
        pass


async def add_favorite(page: Page, bot_id: int, speed: float, *, turbo: bool = False) -> bool:
    LOG_BUS.emit("INFO", bot_id, "Favoriye ekleniyor...")
    await dismiss_overlays(page, bot_id)

    if await _favorite_is_active(page):
        LOG_BUS.emit("INFO", bot_id, "Zaten favorilerde.")
        return True

    fav = page.locator("[data-testid='favorite-toggle']").first
    try:
        await fav.scroll_into_view_if_needed(timeout=5000)
    except Exception:
        pass

    clicked = False
    try:
        async with page.expect_response(
            lambda r: "add-to-favorites" in r.url and r.status == 200,
            timeout=8_000,
        ):
            for sel in SELECTORS["favorite_btn"].split(", "):
                sel = sel.strip()
                if turbo:
                    ok = await quick_click(page, sel, bot_id, timeout=4_000, force=True)
                else:
                    ok = await human_click(page, sel, bot_id)
                if ok:
                    clicked = True
                    break
            if not clicked:
                return False
        LOG_BUS.emit("SUCCESS", bot_id, "Favoriye eklendi (dogrulandi).")
        return True
    except Exception:
        clicked = False
        for sel in SELECTORS["favorite_btn"].split(", "):
            sel = sel.strip()
            if turbo:
                ok = await quick_click(page, sel, bot_id, timeout=4_000, force=True)
            else:
                ok = await human_click(page, sel, bot_id)
            if ok:
                clicked = True
                break

    if not clicked:
        LOG_BUS.emit("WARNING", bot_id, "Favori butonu bulunamadi.")
        return False

    await page.wait_for_timeout(1500)

    if await _favorite_is_active(page):
        LOG_BUS.emit("SUCCESS", bot_id, "Favoriye eklendi (dogrulandi).")
        return True

    try:
        fav = page.locator("[data-testid='favorite-toggle']").first
        cls = await fav.evaluate("el => el.querySelector('i')?.className || ''", timeout=2000)
        if "heart" in cls.lower() and "_black_" not in cls:
            LOG_BUS.emit("SUCCESS", bot_id, "Favoriye eklendi (ikon degisti).")
            return True
    except Exception:
        pass

    LOG_BUS.emit("WARNING", bot_id, "Favori islemi tamamlanamadi — cookie/popup veya gecersiz urun linki olabilir.")
    return False


async def add_to_cart(page: Page, bot_id: int, speed: float, *, turbo: bool = False) -> bool:
    LOG_BUS.emit("INFO", bot_id, "Sepete ekleme deneniyor...")
    await dismiss_overlays(page, bot_id)

    state = await _cart_button_state(page)
    if "tükendi" in state.lower() or "tukendi" in state.lower():
        LOG_BUS.emit("WARNING", bot_id, "Urun tukendi — sepete eklenemez.")
        return False
    if "eklendi" in state.lower():
        LOG_BUS.emit("INFO", bot_id, "Zaten sepette.")
        return True

    sizes = page.locator(SELECTORS["size_option"])
    try:
        if await sizes.count() > 0:
            idx = random.randint(0, min(await sizes.count(), 5) - 1)
            await sizes.nth(idx).click(timeout=3_000, force=True)
            if not turbo:
                await human_delay(bot_id, 0.8, 1.5, speed=speed)
    except Exception:
        pass

    clicked = False
    for sel in SELECTORS["add_to_cart"].split(", "):
        sel = sel.strip()
        if turbo:
            ok = await quick_click(page, sel, bot_id, timeout=4_000, force=True)
        else:
            ok = await human_click(page, sel, bot_id)
        if ok:
            clicked = True
            break

    if not clicked:
        LOG_BUS.emit("WARNING", bot_id, "Sepete Ekle butonu bulunamadi.")
        return False

    await page.wait_for_timeout(2500 if turbo else 1500)
    after = await _cart_button_state(page)
    if "eklendi" in after.lower():
        LOG_BUS.emit("SUCCESS", bot_id, "Sepete eklendi (dogrulandi).")
        return True

    LOG_BUS.emit("WARNING", bot_id, "Sepet butonuna tiklandi ama 'Sepete Eklendi' gorulmedi.")
    return False


async def browse_store(page: Page, bot_id: int, speed: float) -> None:
    LOG_BUS.emit("INFO", bot_id, "🏪 Mağazaya bakılıyor...")
    seller = page.locator(SELECTORS["seller_link"]).first
    try:
        if await seller.is_visible(timeout=5000):
            await seller.click()
            await human_delay(bot_id, 8, 15, label="Mağaza içi", speed=speed)
            await smooth_scroll(page, bot_id, bursts=3, speed=speed)
            LOG_BUS.emit("INFO", bot_id, "⬆️ Yukarı çıkılıyor...")
            await smooth_scroll(page, bot_id, direction=-1, bursts=2, speed=speed)
            await page.go_back()
            await human_delay(bot_id, 2, 4, label="Ürüne geri dönüldü", speed=speed)
            LOG_BUS.emit("INFO", bot_id, "↩️ Ürüne geri dönüldü.")
    except Exception as exc:
        LOG_BUS.emit("WARNING", bot_id, f"Mağaza gezintisi atlandı: {exc}")


def _is_seller_follow_response(response) -> bool:
    if response.request.method not in ("POST", "PUT", "PATCH"):
        return False
    if not (200 <= response.status < 300):
        return False
    url = response.url.lower()
    if "unfollow" in url:
        return False
    if "discovery-sellerstore-gateway-service/api/follow" in url:
        return True
    compact = url.replace("-", "").replace("_", "")
    if any(
        marker in compact
        for marker in (
            "sellerfollowing",
            "sellerfollow",
            "merchantfollow",
            "followseller",
            "magazafollow",
        )
    ):
        return True
    if "/api/follow/" in url and "product" not in url and "influencer" not in url:
        return True
    return False


async def _resolve_store_follow_button(page: Page, *, turbo: bool = False):
    fast_sel = "button[data-testid='follow'], button:has-text('Takip Et')"
    timeout = 3500 if turbo else 7000
    if not turbo:
        try:
            await page.evaluate("window.scrollTo(0, 0)")
        except Exception:
            pass
        await page.wait_for_timeout(200)
    try:
        loc = page.locator("button[data-testid='follow']").first
        await loc.wait_for(state="visible", timeout=timeout)
        return loc
    except Exception:
        pass
    try:
        loc = page.locator(fast_sel).first
        await loc.wait_for(state="visible", timeout=timeout if turbo else 4000)
        return loc
    except Exception:
        return None


async def _follow_button_is_following(btn, *, turbo: bool = False) -> bool:
    text_timeout = 600 if turbo else 3000
    try:
        if await btn.count() == 0:
            return True
        text = (await btn.inner_text(timeout=text_timeout)).strip().lower()
        aria = (await btn.get_attribute("aria-label") or "").strip().lower()
        combined = f"{text} {aria}"
    except Exception:
        return False
    if "takip et ve kazan" in combined or combined.strip() == "takip et":
        return False
    if "takip et" in combined and "takip ediliyor" not in combined:
        return False
    return (
        "takip ediliyor" in combined
        or "takibi bırak" in combined
        or "takibi birak" in combined
        or "unfollow" in combined
    )


async def wait_for_store_follow_button(
    page: Page, bot_id: int, *, timeout: int = 12_000, turbo: bool = False,
) -> bool:
    btn = await _resolve_store_follow_button(page, turbo=turbo)
    if btn is not None:
        return True
    try:
        await page.wait_for_selector(
            "button[data-testid='follow'], button:has-text('Takip Et')",
            state="visible",
            timeout=timeout if not turbo else min(timeout, 4000),
        )
        return True
    except Exception:
        LOG_BUS.emit("WARNING", bot_id, "Magaza takip butonu yuklenmedi.")
        return False


async def _wait_follow_button_state(page, btn, *, turbo: bool) -> bool:
    import asyncio
    import time

    deadline = time.monotonic() + (1.5 if turbo else 2.5)
    while time.monotonic() < deadline:
        try:
            if await page.locator("button[data-testid='follow']").count() == 0:
                return True
        except Exception:
            pass
        if await _follow_button_is_following(btn, turbo=turbo):
            return True
        await asyncio.sleep(0.12 if turbo else 0.2)
    return False


async def follow_store(page: Page, bot_id: int, speed: float, *, turbo: bool = False) -> bool:
    LOG_BUS.emit("INFO", bot_id, "Magaza takip ediliyor...")
    await dismiss_overlays(page, bot_id, turbo=turbo)

    if "/magaza/" not in (page.url or "").lower() and "mid=" not in (page.url or "").lower():
        LOG_BUS.emit("WARNING", bot_id, "Magaza/satici sayfasi degil — takip atlaniyor.")
        return False

    btn = await _resolve_store_follow_button(page, turbo=turbo)
    if btn is None:
        LOG_BUS.emit("WARNING", bot_id, "Magaza takip butonu bulunamadi.")
        return False

    if await _follow_button_is_following(btn, turbo=turbo):
        LOG_BUS.emit("INFO", bot_id, "Magaza zaten takip ediliyor (buton).")
        return True

    if not turbo:
        try:
            await btn.scroll_into_view_if_needed(timeout=3000)
        except Exception:
            pass

    api_timeout = 6000 if turbo else 10_000
    clicked = False
    api_ok = False
    try:
        async with page.expect_response(_is_seller_follow_response, timeout=api_timeout) as resp_info:
            await btn.evaluate("el => el.click()")
            clicked = True
        response = await resp_info.value
        api_ok = True
        try:
            payload = await response.json()
            if isinstance(payload, dict) and payload.get("isSuccess") is False:
                LOG_BUS.emit("WARNING", bot_id, "Takip API basarisiz yanit verdi.")
                return False
        except Exception:
            pass
    except Exception:
        if not clicked:
            try:
                await btn.evaluate("el => el.click()")
                clicked = True
            except Exception:
                pass

    if not clicked:
        LOG_BUS.emit("WARNING", bot_id, "Magaza takip butonuna tiklanamadi.")
        return False

    if api_ok:
        LOG_BUS.emit("SUCCESS", bot_id, "Magaza takip edildi (API dogrulandi).")
        return True

    btn = await _resolve_store_follow_button(page, turbo=turbo) or btn
    if await _wait_follow_button_state(page, btn, turbo=turbo):
        LOG_BUS.emit("SUCCESS", bot_id, "Magaza takip edildi (buton dogrulandi).")
        return True

    LOG_BUS.emit("WARNING", bot_id, "Tiklandi ama takip dogrulanamadi.")
    return False


async def collect_coupon(page: Page, bot_id: int, speed: float) -> None:
    btn = page.locator(SELECTORS["coupon_btn"]).first
    try:
        if await btn.is_visible(timeout=3000):
            await btn.click()
            LOG_BUS.emit("SUCCESS", bot_id, "🎟️ Kupon toplandı.")
            await human_delay(bot_id, 1, 2, speed=speed)
    except Exception:
        pass

async def ask_question(page: Page, bot_id: int, question_text: str, speed: float) -> bool:
    return await ask_product_question(page, bot_id, question_text, speed)


async def ask_question_with_account(
    page: Page,
    bot_id: int,
    question_text: str,
    speed: float,
    email: str,
    password: str,
) -> bool:
    return await ask_product_question(
        page, bot_id, question_text, speed, email=email, password=password,
    )


async def browse_qa(page: Page, bot_id: int, speed: float) -> None:
    tab = page.locator(SELECTORS["qa_tab"]).first
    try:
        if await tab.is_visible(timeout=3000):
            await tab.click()
            await human_delay(bot_id, 3, 6, label="Soru-Cevap gezintisi", speed=speed)
    except Exception:
        pass


async def run_interactions(
    page: Page,
    bot_id: int,
    speed: float,
    features: FeatureFlags,
    *,
    cart_priority: float,
    favorite_priority: float,
    read_reviews_flag: bool,
    browse_store_flag: bool,
    photo_gallery_flag: bool,
    scroll_intensity: int,
) -> dict[str, bool]:
    result = {"favorite": False, "cart": False}

    await view_product_page(page, bot_id, speed, scroll_bursts=scroll_intensity)

    if photo_gallery_flag and features.photo_gallery:
        await browse_photo_gallery(page, bot_id, speed)

    if read_reviews_flag and features.review_like:
        await read_reviews(page, bot_id, speed)
        await like_review(page, bot_id, speed)

    if browse_store_flag and features.store_browse:
        await browse_store(page, bot_id, speed)

    if features.qa_browse:
        await browse_qa(page, bot_id, speed)

    if features.coupon:
        await collect_coupon(page, bot_id, speed)

    if features.store_follow:
        await follow_store(page, bot_id, speed)

    if features.favorite and random.random() < favorite_priority:
        result["favorite"] = await add_favorite(page, bot_id, speed)

    if features.cart and random.random() < cart_priority:
        result["cart"] = await add_to_cart(page, bot_id, speed)

    return result
