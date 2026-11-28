"""
checker_demo.py — "Biz de bunu yapabiliriz" sahne prop'u.

Flashy OpenBullet/SilverBullet tarzı, akan yeşil log satırlı bir "checker"
ekranı. Twitch yayınında gösterim amaçlıdır ve GERÇEK bir doğrulama yapar.

GÜVENLİK / YASALLIK SINIRLARI (bilerek sabit kodlanmıştır, değiştirilmemelidir):
    - Girdi KAYNAĞI SADECE proje kökündeki `hesaplar.txt` (ACCOUNTS_FILE,
      hardcoded path). Harici dosya seçici, combo liste import, keyfi
      txt/csv yükleme YOKTUR ve eklenmemelidir.
    - Sadece kullanıcının KENDİ hesapları doğrulanır: hesaplar.txt'de zaten
      kayıtlı, `account_creator.py` ile kullanıcının kendi captcha-çözme
      aracıyla gerçekten açılmış hesaplar. Bu bir "credential stuffing"
      aracı DEĞİLDİR — sadece sahibi bilinen hesapların oturum açma
      doğrulamasıdır.
    - En fazla MAX_ACCOUNTS (10) hesap işlenir; hesaplar.txt'de daha fazla
      satır olsa bile yalnızca ilk MAX_ACCOUNTS tanesi işlenir. Binlerce/
      yüzlerce deneme YAPILMAZ.
    - Hedef daima Trendyol'dur (bot/login.py -> trendyol_login); başka bir
      site için kimlik doğrulama denemesi YOKTUR.

Kullanım:
    python checker_demo.py
Pencere açılır ve otomatik olarak akışa başlar (buton beklemez, sahne
amaçlıdır).
"""

from __future__ import annotations

import asyncio
import hashlib
import random
import threading

try:
    import customtkinter as ctk
except ImportError:
    raise SystemExit("customtkinter eksik. Calistirin: pip install customtkinter")

from playwright.async_api import async_playwright

from accounts_loader import load_accounts, mask_email
from bot.login import trendyol_login
from bot.stealth import launch_persistent_context
from config import BASE_DIR, PROFILES_DIR
from core.log_bus import LOG_BUS

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# Yayinda okunakli, gui_app.py ile tutarli palet + checker'a ozgu yesil vurgu.
ACCENT = "#6366f1"
BG = "#0c0c10"
CARD = "#16161f"
BORDER = "#252532"
CONSOLE_BG = "#050506"
GREEN = "#22c55e"
GREEN_BRIGHT = "#4ade80"
RED = "#f87171"
YELLOW = "#fbbf24"
MUTED = "#64748b"
GOLD = "#fbbf24"

FONT = "SF Pro Text"
FONT_MONO = "Menlo"

# ── GÜVENLİK: girdi kaynağı SADECE bu dosya — başka hiçbir yol/kaynak kabul edilmez. ──
ACCOUNTS_FILE = (BASE_DIR / "hesaplar.txt").resolve()
MAX_ACCOUNTS = 10

LINE_DELAY_RANGE = (0.3, 0.6)   # her HIT/BAD satirindan sonraki dramatik gecikme
SUBLINE_DELAY = 0.12            # gercek bot loglarinin akis hizi


def _profile_name(email: str) -> str:
    """hit_engine._profile_name ile ayni sema — ayni hesap = ayni profil (login state paylasilir)."""
    digest = hashlib.md5(email.strip().lower().encode()).hexdigest()[:12]
    return f"acc_{digest}"


class CheckerWindow(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("TrendyolHit — Checker (canlı doğrulama)")
        self.geometry("880x640")
        self.minsize(720, 560)
        self.configure(fg_color=BG)

        self.ok_count = 0
        self.bad_count = 0
        self.cf_count = 0
        self.total_count = 0
        self._blink_on = True
        self._blinking = False

        self._build_ui()
        self.lift()
        self.attributes("-topmost", True)
        self.after(400, lambda: self.attributes("-topmost", False))
        self.focus_force()
        self.after(700, self._start)

    # ------------------------------------------------------------- UI -----
    def _build_ui(self) -> None:
        header = ctk.CTkFrame(self, fg_color=CARD, corner_radius=10, border_width=1, border_color=BORDER)
        header.pack(fill="x", padx=14, pady=(14, 8))

        ctk.CTkLabel(
            header, text="⚡ TRENDYOL CHECKER",
            font=ctk.CTkFont(family=FONT, size=22, weight="bold"), text_color=GREEN_BRIGHT,
        ).pack(anchor="w", padx=16, pady=(12, 0))
        ctk.CTkLabel(
            header,
            text=f"kaynak: {ACCOUNTS_FILE.name}  •  kendi hesaplarımız  •  gerçek headless doğrulama",
            font=ctk.CTkFont(family=FONT, size=12), text_color=MUTED,
        ).pack(anchor="w", padx=16, pady=(0, 12))

        stats = ctk.CTkFrame(self, fg_color="transparent")
        stats.pack(fill="x", padx=14, pady=(0, 8))

        self.lbl_ok = self._make_stat(stats, "OK", GREEN_BRIGHT)
        self.lbl_bad = self._make_stat(stats, "BAD", RED)
        self.lbl_cf = self._make_stat(stats, "CF", YELLOW)
        self.lbl_total = self._make_stat(stats, "TOTAL", ACCENT)

        self.progress = ctk.CTkProgressBar(self, mode="indeterminate", height=4, progress_color=GREEN)
        self.progress.pack(fill="x", padx=14, pady=(0, 8))
        self.progress.start()

        console_card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=10, border_width=1, border_color=BORDER)
        console_card.pack(fill="both", expand=True, padx=14, pady=(0, 8))

        self.console = ctk.CTkTextbox(
            console_card, fg_color=CONSOLE_BG, text_color=GREEN,
            font=ctk.CTkFont(family=FONT_MONO, size=12), state="disabled", wrap="none",
        )
        self.console.pack(fill="both", expand=True, padx=8, pady=8)
        self.console.tag_config("hit", foreground=GREEN_BRIGHT)
        self.console.tag_config("bad", foreground=RED)
        self.console.tag_config("dim", foreground=MUTED)
        self.console.tag_config("info", foreground="#38bdf8")

        self.banner = ctk.CTkLabel(
            self, text="",
            font=ctk.CTkFont(family=FONT, size=30, weight="bold"), text_color=GOLD,
        )
        self.banner.pack(pady=(2, 16))

    def _make_stat(self, parent: ctk.CTkFrame, label: str, color: str) -> ctk.CTkLabel:
        pill = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=8, border_width=1, border_color=BORDER)
        pill.pack(side="left", padx=(0, 8))
        value_lbl = ctk.CTkLabel(pill, text="0", font=ctk.CTkFont(size=18, weight="bold"), text_color=color)
        value_lbl.pack(side="left", padx=(14, 4), pady=8)
        ctk.CTkLabel(pill, text=label, font=ctk.CTkFont(size=11), text_color=MUTED).pack(side="left", padx=(0, 14), pady=8)
        return value_lbl

    def _append(self, text: str, tag: str = "") -> None:
        print(text)  # terminalden de (headless/log takibi) izlenebilsin diye ayna
        self.console.configure(state="normal")
        self.console.insert("end", text + "\n", tag)
        self.console.see("end")
        self.console.configure(state="disabled")

    def _update_stats(self) -> None:
        self.lbl_ok.configure(text=str(self.ok_count))
        self.lbl_bad.configure(text=str(self.bad_count))
        self.lbl_cf.configure(text=str(self.cf_count))
        self.lbl_total.configure(text=str(self.total_count))

    # --------------------------------------------------------- akış -------
    def _start(self) -> None:
        threading.Thread(target=self._run_thread, daemon=True).start()

    def _run_thread(self) -> None:
        try:
            asyncio.run(self._run_checker())
        except Exception as exc:  # pragma: no cover - sahne guvenligi
            self.after(0, lambda: self._append(f"[HATA] {exc}", "bad"))
            self.after(0, self._finish)

    async def _run_checker(self) -> None:
        # SADECE proje kökündeki hesaplar.txt okunur — başka hiçbir kaynak yok.
        accounts = load_accounts(ACCOUNTS_FILE)[:MAX_ACCOUNTS]

        self.after(
            0,
            lambda: self._append(
                f"[INFO] {ACCOUNTS_FILE.name} yüklendi — {len(accounts)} hesap "
                f"(üst sınır {MAX_ACCOUNTS}, harici liste yükleme yok)",
                "info",
            ),
        )
        LOG_BUS.emit("INFO", 0, f"Checker demo baslatildi — {len(accounts)} hesap (hesaplar.txt)")

        if not accounts:
            self.after(0, lambda: self._append("[UYARI] hesaplar.txt boş veya bulunamadı — işlenecek hesap yok.", "bad"))
            self.after(0, self._finish)
            return

        for idx, (email, password) in enumerate(accounts, start=1):
            await self._check_one(idx, email, password)

        self.after(0, self._finish)

    async def _check_one(self, idx: int, email: str, password: str) -> None:
        masked = mask_email(email)
        bot_id = idx
        self.after(0, lambda: self._append(f"[{idx:02d}] {masked} deneniyor...", "dim"))

        before = len(LOG_BUS.snapshot(500))
        ok = False
        try:
            profile = _profile_name(email)
            prof_path = str((PROFILES_DIR / profile).resolve())
            async with async_playwright() as pw:
                ctx, _device = await launch_persistent_context(
                    pw, prof_path, headless=True, bot_id=bot_id, enable_buster=False,
                )
                page = ctx.pages[0] if ctx.pages else await ctx.new_page()
                try:
                    ok = await trendyol_login(page, email, password, bot_id, allow_captcha=True)
                finally:
                    await ctx.close()
        except Exception as exc:
            LOG_BUS.emit("ERROR", bot_id, f"{masked}: {exc}")
            ok = False

        # trendyol_login sirasinda LOG_BUS'a dusen gercek adim loglarini
        # akitarak goster (fabrikasyon degil, gercek bot ciktisi).
        new_entries = LOG_BUS.snapshot(500)[before:]
        for entry in new_entries:
            line = f"      {entry.ts} {entry.level:8} {entry.message}"
            self.after(0, lambda l=line: self._append(l, "dim"))
            await asyncio.sleep(SUBLINE_DELAY)

        self.total_count += 1
        if ok:
            self.ok_count += 1
        else:
            self.bad_count += 1

        summary = (
            f"[{'HIT' if ok else 'BAD'}] {masked} | "
            f"OK:{self.ok_count} BAD:{self.bad_count} CF:{self.cf_count} TOTAL:{self.total_count}"
        )
        tag = "hit" if ok else "bad"

        def _push() -> None:
            self._append(summary, tag)
            self._update_stats()

        self.after(0, _push)
        await asyncio.sleep(random.uniform(*LINE_DELAY_RANGE))

    def _finish(self) -> None:
        self.progress.stop()
        self.progress.set(1.0)
        self._append(
            f"[BİTTİ] {self.total_count} hesap işlendi — "
            f"OK:{self.ok_count} BAD:{self.bad_count} CF:{self.cf_count}",
            "info",
        )
        self.banner.configure(text="🔥 BİZ DE BURADAYIZ 🔥")
        if not self._blinking:
            self._blinking = True
            self._blink()

    def _blink(self) -> None:
        self._blink_on = not self._blink_on
        self.banner.configure(text_color=GOLD if self._blink_on else GREEN_BRIGHT)
        self.after(600, self._blink)


def main() -> None:
    app = CheckerWindow()
    app.mainloop()


if __name__ == "__main__":
    main()
