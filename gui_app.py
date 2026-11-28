"""
Film Sahnesi — kompakt GUI (MacBook / yayin icin)
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from tkinter import filedialog, messagebox

try:
    import customtkinter as ctk
except ImportError:
    raise SystemExit("customtkinter eksik. Calistirin: pip install customtkinter")

from accounts_loader import load_accounts, load_accounts_full, mask_email
import config as app_config
from config import PROXY_FILE, reload_proxies, resolve_accounts_path
from core.proxy import test_proxies
from account_creator import create_accounts, save_hesaplar
from bot.single_action import run_batch_accounts, run_single_action
from core.async_utils import should_stop
from core.fallback_test import run_fallback_test
from core.log_bus import LOG_BUS
from core.rank_store import RankSnapshot, load_snapshot, save_snapshot
from core.state import STATE
from hit_engine import HitEngine, HitJob
from rank_checker import RankResult, format_rank_report, scan_all_keywords

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# Lüks koyu palet — MacBook / yayin icin kompakt
ACCENT = "#8b7cf6"
ACCENT_H = "#7c6df0"
ACCENT_SOFT = "#2a2440"
GOLD = "#c4a962"
GOLD_SOFT = "#3d3520"
VIOLET = "#a78bfa"
VIOLET_H = "#8b5cf6"
SKY = "#38bdf8"
SKY_H = "#0ea5e9"
BG = "#050507"
SIDEBAR = "#08080d"
CARD = "#0f0f15"
CARD_HOVER = "#14141c"
INSET = "#070709"
BORDER = "#1c1c28"
BORDER_HI = "#2a2a3d"
TEXT = "#f4f4f5"
SUBTLE = "#a1a1aa"
MUTED = "#52525b"
OK = "#4ade80"
FAIL = "#f87171"
WARN = "#fbbf24"
HIT_LOG = "#ef4444"  # urun hit basarili — canli log kirmizi

PAD = 12
PAD_SM = 6
GAP = 8
GAP_SM = 4
RADIUS = 10
RADIUS_SM = 7
SIDEBAR_W = 148
LOG_W = 272

SIZE_H1 = 16
SIZE_H2 = 11
SIZE_BODY = 11
SIZE_SUB = 10
SIZE_MICRO = 9

BTN_H_PRIMARY = 36
BTN_H_SECONDARY = 30

FONT = "SF Pro Text"
FONT_MONO = "Menlo"

DEFAULT_KEYWORDS = (
    "retinol krem dr snail",
    "retinol krem",
    "yaşlanma karşıtı krem",
    "",
)


class TrendyolHitApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Operasyon Paneli")
        self.geometry("1140x700")
        self.minsize(960, 580)
        self._active_page = ""
        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        self._pages: dict[str, ctk.CTkFrame] = {}
        self.configure(fg_color=BG)
        self.grid_propagate(False)
        # customtkinter'in kendi <Configure> izleyicisi (_update_dimensions_event),
        # sekmeler icindeki yogun icerik (ozellikle Araclar) kurulurken olusan
        # gecici/gercek boyut sicramalarini "_current_width/_height" olarak
        # kaydedip DPI olcekleme tetiklendiginde o (yanlislikla buyumus) boyutu
        # pencereye geri uyguluyor — grid_propagate(False) bunu engellemiyor.
        # Kurulum sirasinda bu izleyiciyi kapatip sonunda gercek boyutu elle
        # geri yaziyoruz.
        self._block_update_dimensions_event = True

        self.engine = HitEngine()
        self._accounts: list[tuple[str, str, str | None]] = []
        self._running = False
        self._tools_running = False
        self._batch_running = False
        self._batch_accounts: list[tuple[str, str, str | None]] = []
        self._worker: threading.Thread | None = None
        self._batch_worker: threading.Thread | None = None
        self._rank_before: list[RankResult] = []
        self._rank_after: list[RankResult] = []
        self._rank_snapshot: RankSnapshot | None = load_snapshot()
        self._hit_target: int = 0
        self._batch_live_counts = {"hit": 0, "favorite": 0, "cart": 0, "store_follow": 0}
        self._batch_seen_events: set[tuple[int, str, str]] = set()
        self._rank_row_widgets: list[ctk.CTkFrame] = []
        self._kw_stat_labels: dict[str, ctk.CTkLabel] = {}
        self._rank_live_initial: int | None = None
        self._rank_live_current: int | None = None
        self._rank_live_kw: str = ""
        self._last_log_count = 0

        self._log_tags_ready = False
        self._build_ui()

        self.update_idletasks()
        self.geometry("1140x700")
        self.update_idletasks()
        self._current_width = 1140
        self._current_height = 700
        self.minsize(960, 580)
        # Kullanici pencereyi serbestce genisletip daraltabilsin; maxsize
        # ozellikle log panelini buyutmeyi engelledigi icin artik kullanilmiyor.
        self._block_update_dimensions_event = False

        self._poll_logs()
        self.after(100, self._refresh_tool_acc_label)
        self.after(150, self._load_batch_accounts)
        self.after(200, self._load_embedded_accounts)
        if self._rank_snapshot:
            self.after(100, lambda: self._render_rank_dashboard(self._rank_snapshot))

    def _on_tab_changed(self) -> None:
        """CTkTabview'da (ozellikle yeni Araclar sekmesi) bir sekme ilk kez
        gorunur oldugunda Tk/macOS bazen pencereyi icerigin dogal boyutuna
        gore buyutebiliyor (grid_propagate(False) bunu her zaman engellemiyor).
        Sekme degisiminden hemen sonra gercek boyutu olcup, kilitli/bilinen
        boyuttan (kullanicinin elle ayarladigi son boyut) buyukse geri
        cekiyoruz; kucukse (kullanici kucultmus/yeniden boyutlandirmis) yeni
        degeri kilitli boyut olarak benimsiyoruz."""
        self.update_idletasks()
        w, h = self.winfo_width(), self.winfo_height()
        lw, lh = self._locked_size
        if w > lw or h > lh:
            cur_min = self.winfo_toplevel().wm_minsize()
            cur_max = self.winfo_toplevel().wm_maxsize()
            self.maxsize(lw, lh)
            self.minsize(lw, lh)
            self.geometry(f"{lw}x{lh}")
            self.update_idletasks()
            self._current_width = lw
            self._current_height = lh
            self.minsize(*cur_min)
            self.maxsize(*cur_max)
        else:
            self._locked_size = (w, h)

    def _card(self, parent, title: str | None = None) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(
            parent, fg_color=CARD, corner_radius=RADIUS,
            border_width=1, border_color=BORDER,
        )
        if title:
            hdr = ctk.CTkFrame(frame, fg_color="transparent")
            hdr.pack(fill="x", padx=PAD, pady=(PAD_SM + 2, 4))
            ctk.CTkLabel(
                hdr,
                text=title.upper(),
                font=ctk.CTkFont(family=FONT, size=SIZE_H2, weight="bold"),
                text_color=GOLD,
            ).pack(side="left")
        return frame

    def _field_label(self, parent, text: str) -> ctk.CTkLabel:
        return ctk.CTkLabel(
            parent, text=text,
            font=ctk.CTkFont(family=FONT, size=SIZE_SUB, weight="bold"),
            text_color=SUBTLE,
        )

    def _build_keyword_fields(self, parent) -> None:
        """4 yan yana anahtar kelime kutusu."""
        self._field_label(parent, "Anahtar kelimeler").pack(anchor="w")
        kw_row = ctk.CTkFrame(parent, fg_color="transparent")
        kw_row.pack(fill="x", pady=(4, 4))
        for col in range(4):
            kw_row.grid_columnconfigure(col, weight=1, uniform="kw")

        self.ent_keywords: list[ctk.CTkEntry] = []
        for i, default in enumerate(DEFAULT_KEYWORDS):
            pad_l = 0 if i == 0 else 3
            pad_r = 0 if i == 3 else 3
            cell = ctk.CTkFrame(
                kw_row, fg_color=CARD, corner_radius=RADIUS_SM,
                border_width=1, border_color=BORDER,
            )
            cell.grid(row=0, column=i, sticky="nsew", padx=(pad_l, pad_r))

            hdr = ctk.CTkFrame(cell, fg_color="transparent")
            hdr.pack(fill="x", padx=6, pady=(5, 2))
            ctk.CTkLabel(
                hdr, text=f"KELIME {i + 1}",
                font=ctk.CTkFont(family=FONT, size=SIZE_MICRO, weight="bold"),
                text_color=GOLD,
            ).pack(side="left")

            ent = ctk.CTkEntry(
                cell, height=30, corner_radius=RADIUS_SM,
                font=ctk.CTkFont(family=FONT, size=SIZE_BODY),
                fg_color=INSET, border_color=BORDER_HI,
                placeholder_text="arama kelimesi",
            )
            ent.insert(0, default)
            ent.pack(fill="x", padx=6, pady=(0, 7))
            self.ent_keywords.append(ent)

        ctk.CTkLabel(
            parent,
            text="Organik hit bu kelimelerle arama yapar — bos kutular atlanir",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO),
            text_color=MUTED,
        ).pack(anchor="w", pady=(0, GAP))

    def _get_keywords_list(self) -> list[str]:
        kws: list[str] = []
        for ent in getattr(self, "ent_keywords", []):
            text = ent.get().strip()
            if text and not text.startswith("#"):
                kws.append(text)
        return kws

    def _secondary_btn(self, parent, text: str, command, *, width: int | None = None, height: int = BTN_H_SECONDARY) -> ctk.CTkButton:
        kwargs = dict(
            text=text, height=height, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold"),
            fg_color=BORDER, hover_color=BORDER_HI, text_color=TEXT,
            command=command,
        )
        if width is not None:
            kwargs["width"] = width
        return ctk.CTkButton(parent, **kwargs)

    def _nav_btn(self, parent, page_id: str, label: str) -> ctk.CTkButton:
        btn = ctk.CTkButton(
            parent, text=label, anchor="w",
            height=34, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold"),
            fg_color="transparent", hover_color=CARD_HOVER,
            text_color=SUBTLE, border_width=0,
            command=lambda p=page_id: self._show_page(p),
        )
        btn.pack(fill="x", pady=2)
        self._nav_buttons[page_id] = btn
        return btn

    def _show_page(self, page_id: str) -> None:
        if page_id not in self._pages:
            return
        for pid, frame in self._pages.items():
            if pid == page_id:
                frame.grid(row=0, column=0, sticky="nsew")
            else:
                frame.grid_remove()
        self._active_page = page_id
        for pid, btn in self._nav_buttons.items():
            active = pid == page_id
            btn.configure(
                fg_color=ACCENT_SOFT if active else "transparent",
                text_color=TEXT if active else SUBTLE,
                border_width=2 if active else 0,
                border_color=ACCENT if active else BORDER,
            )

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(self, fg_color=SIDEBAR, corner_radius=0, height=46)
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)

        brand = ctk.CTkFrame(top, fg_color="transparent")
        brand.grid(row=0, column=0, padx=(14, 8), pady=8, sticky="w")
        ctk.CTkLabel(
            brand, text="◆", font=ctk.CTkFont(size=14), text_color=GOLD,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkLabel(
            brand, text="Film Sahnesi",
            font=ctk.CTkFont(family=FONT, size=SIZE_H1, weight="bold"),
            text_color=TEXT,
        ).pack(side="left")

        self.lbl_stats = ctk.CTkLabel(
            top, text="Hazir",
            font=ctk.CTkFont(family=FONT, size=SIZE_SUB),
            text_color=MUTED,
        )
        self.lbl_stats.grid(row=0, column=1, padx=8, pady=8, sticky="w")

        stat_pill = ctk.CTkFrame(top, fg_color=CARD, corner_radius=20, border_width=1, border_color=BORDER)
        stat_pill.grid(row=0, column=2, padx=(8, 10), pady=6, sticky="e")
        self.lbl_hit_ok = ctk.CTkLabel(
            stat_pill, text="0", font=ctk.CTkFont(size=13, weight="bold"), text_color=OK,
        )
        self.lbl_hit_ok.pack(side="left", padx=(10, 2), pady=3)
        ctk.CTkLabel(stat_pill, text="OK", font=ctk.CTkFont(size=SIZE_MICRO), text_color=MUTED).pack(side="left", padx=(0, 6), pady=3)
        ctk.CTkFrame(stat_pill, fg_color=BORDER, width=1, height=14).pack(side="left", pady=6)
        self.lbl_hit_fail = ctk.CTkLabel(
            stat_pill, text="0", font=ctk.CTkFont(size=13, weight="bold"), text_color=FAIL,
        )
        self.lbl_hit_fail.pack(side="left", padx=(6, 2), pady=3)
        ctk.CTkLabel(stat_pill, text="FAIL", font=ctk.CTkFont(size=SIZE_MICRO), text_color=MUTED).pack(side="left", padx=(0, 6), pady=3)
        ctk.CTkFrame(stat_pill, fg_color=BORDER, width=1, height=14).pack(side="left", pady=6)
        self.lbl_hit_waves = ctk.CTkLabel(
            stat_pill, text="D0", font=ctk.CTkFont(size=SIZE_MICRO), text_color=MUTED,
        )
        self.lbl_hit_waves.pack(side="left", padx=(6, 10), pady=3)
        self.lbl_hit_goal = ctk.CTkLabel(top, text="/ 50", font=ctk.CTkFont(size=SIZE_MICRO), text_color=MUTED)
        self.lbl_hit_goal.grid(row=0, column=3, padx=(0, 12), pady=8, sticky="e")

        self.lbl_stream_rank = ctk.CTkLabel(
            top,
            text='Sira: baslangic — · anlik — · durum Hazir',
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold"),
            text_color=GOLD,
            anchor="w",
        )
        self.lbl_hit_count_help = ctk.CTkLabel(
            top,
            text="OK = HIT SAYILDI: dogru urun + min ~4sn sayfada | FAIL = oturum basarisiz | Panel gosterimi ayri",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO),
            text_color=MUTED,
            anchor="w",
        )
        self.lbl_stream_rank.grid(row=1, column=0, columnspan=4, sticky="ew", padx=14, pady=(0, 2))
        self.lbl_hit_count_help.grid(row=2, column=0, columnspan=4, sticky="ew", padx=14, pady=(0, 8))

        body = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_columnconfigure(1, weight=1)
        body.grid_columnconfigure(2, weight=0, minsize=LOG_W)
        body.grid_rowconfigure(0, weight=1)
        self._locked_size = (1140, 700)

        self._build_sidebar(body)
        self._build_content_area(body)
        self._build_log_rail(body)

        self.progress = ctk.CTkProgressBar(
            self, mode="indeterminate", height=2, corner_radius=0, progress_color=ACCENT,
        )
        self.progress.grid(row=2, column=0, sticky="ew")
        self.progress.set(0)

        self._show_page("hedefler")
        self.geometry("1140x700")

    def _build_sidebar(self, parent) -> None:
        side = ctk.CTkFrame(parent, fg_color=SIDEBAR, corner_radius=0, width=SIDEBAR_W)
        side.grid(row=0, column=0, sticky="ns", padx=0, pady=0)
        side.grid_propagate(False)

        nav = ctk.CTkFrame(side, fg_color="transparent")
        nav.pack(fill="both", expand=True, padx=8, pady=(12, 8))

        ctk.CTkLabel(
            nav, text="MENU",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO, weight="bold"),
            text_color=MUTED, anchor="w",
        ).pack(fill="x", padx=4, pady=(0, 6))

        self._nav_btn(nav, "hedefler", "  Hedefler")
        self._nav_btn(nav, "hit", "  Organik Hit")
        self._nav_btn(nav, "araclar", "  Araclar")
        self._nav_btn(nav, "toplu", "  Toplu Islem")
        self._nav_btn(nav, "hesaplar", "  Hesaplar")
        self._nav_btn(nav, "siralama", "  Siralama")

        foot = ctk.CTkFrame(side, fg_color=CARD, corner_radius=RADIUS_SM, border_width=1, border_color=BORDER)
        foot.pack(fill="x", padx=8, pady=(0, 10))
        self.sw_headless = ctk.CTkSwitch(
            foot, text="Arka plan",
            font=ctk.CTkFont(family=FONT, size=SIZE_SUB),
            progress_color=ACCENT, button_color=ACCENT, button_hover_color=ACCENT_H,
        )
        self.sw_headless.select()
        self.sw_headless.pack(anchor="w", padx=10, pady=(10, 4))
        self.sw_guest = ctk.CTkSwitch(foot, text="")
        self.sw_guest.deselect()

    def _build_content_area(self, parent) -> None:
        host = ctk.CTkFrame(parent, fg_color=BG, corner_radius=0)
        host.grid(row=0, column=1, sticky="nsew", padx=(0, 0), pady=0)
        host.grid_columnconfigure(0, weight=1)
        host.grid_rowconfigure(0, weight=1)

        for page_id, builder in (
            ("hedefler", self._build_page_hedefler),
            ("hit", self._build_page_hit),
            ("araclar", self._build_page_araclar),
            ("toplu", self._build_page_toplu),
            ("hesaplar", self._build_page_hesaplar),
            ("siralama", self._build_page_siralama),
        ):
            scroll = ctk.CTkScrollableFrame(host, fg_color=BG, corner_radius=0)
            scroll.grid(row=0, column=0, sticky="nsew")
            scroll.grid_columnconfigure(0, weight=1)
            self._pages[page_id] = scroll
            builder(scroll)

    def _build_log_rail(self, parent) -> None:
        rail = ctk.CTkFrame(parent, fg_color=SIDEBAR, corner_radius=0, width=LOG_W)
        rail.grid(row=0, column=2, sticky="nsew")
        rail.grid_propagate(False)
        rail.grid_rowconfigure(1, weight=1)
        rail.grid_columnconfigure(0, weight=1)

        hdr = ctk.CTkFrame(rail, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 6))
        ctk.CTkLabel(
            hdr, text="CANLI AKIS",
            font=ctk.CTkFont(family=FONT, size=SIZE_H2, weight="bold"),
            text_color=GOLD,
        ).pack(side="left")
        live_dot = ctk.CTkLabel(hdr, text="●", font=ctk.CTkFont(size=10), text_color=OK)
        live_dot.pack(side="right")

        log_wrap = ctk.CTkFrame(rail, fg_color=CARD, corner_radius=RADIUS, border_width=1, border_color=BORDER)
        log_wrap.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        log_wrap.grid_rowconfigure(0, weight=1)
        log_wrap.grid_columnconfigure(0, weight=1)

        self.txt_log_tools = ctk.CTkTextbox(
            log_wrap, font=ctk.CTkFont(family=FONT_MONO, size=SIZE_MICRO), state="disabled",
            corner_radius=RADIUS_SM, fg_color=INSET, border_width=0, wrap="word",
        )
        self.txt_log_tools.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)
        self.txt_log = self.txt_log_tools
        self.txt_log_acc = self.txt_log_tools

        self.lbl_batch_status = ctk.CTkLabel(
            rail, text="Hazir",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO),
            text_color=MUTED, anchor="w",
        )
        self.lbl_batch_status.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 10))
        self.lbl_tools_status = self.lbl_batch_status

    def _build_page_hedefler(self, parent) -> None:
        card = self._card(parent, "Hedefler")
        card.pack(fill="x", padx=10, pady=(10, GAP))
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=PAD, pady=(0, PAD))

        self._field_label(inner, "Urun linki").pack(anchor="w")
        self.ent_tool_url = ctk.CTkEntry(
            inner, height=32, corner_radius=RADIUS_SM,
            placeholder_text="trendyol.com/...-p-123456",
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY),
            fg_color=INSET, border_color=BORDER,
        )
        self.ent_tool_url.pack(fill="x", pady=(3, GAP))

        self._build_keyword_fields(inner)

        self._field_label(inner, "Magaza linki").pack(anchor="w")
        self.ent_store_url = ctk.CTkEntry(
            inner, height=32, corner_radius=RADIUS_SM,
            placeholder_text="trendyol.com/magaza/...",
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY),
            fg_color=INSET, border_color=BORDER,
        )
        self.ent_store_url.pack(fill="x", pady=(3, 0))
        self.ent_url = self.ent_tool_url

    def _build_page_hit(self, parent) -> None:
        card = self._card(parent, "Organik Hit")
        card.pack(fill="x", padx=10, pady=(10, GAP))
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=PAD, pady=(0, PAD))

        mode_row = ctk.CTkFrame(inner, fg_color=INSET, corner_radius=RADIUS_SM)
        mode_row.pack(fill="x", pady=(0, GAP))
        ctk.CTkLabel(
            mode_row,
            text="Her oturum: token ile giris → anahtar kelime aramasi → urune tikla",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO),
            text_color=MUTED, wraplength=420, justify="left",
        ).pack(anchor="w", padx=PAD_SM, pady=6)
        self.lbl_hit_mode = ctk.CTkLabel(
            mode_row,
            text="Mod: Hesapli organik arama (token zorunlu)",
            font=ctk.CTkFont(family=FONT, size=SIZE_SUB, weight="bold"),
            text_color=OK,
        )
        self.lbl_hit_mode.pack(anchor="w", padx=PAD_SM, pady=(0, 6))

        hit_sliders = ctk.CTkFrame(inner, fg_color="transparent")
        hit_sliders.pack(fill="x", pady=(0, GAP))
        for col in range(3):
            hit_sliders.grid_columnconfigure(col, weight=1)

        hit_box = ctk.CTkFrame(hit_sliders, fg_color="transparent")
        hit_box.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ctk.CTkLabel(hit_box, text="Hit", font=ctk.CTkFont(size=SIZE_MICRO), text_color=MUTED).pack(anchor="w")
        self.ent_total_hits = ctk.CTkEntry(
            hit_box, height=28, width=50, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY), fg_color=INSET,
        )
        self.ent_total_hits.insert(0, "50")
        self.ent_total_hits.pack(anchor="w")

        for col, (label, attr_slider, attr_lbl, default, steps, to_) in enumerate([
            ("Sayfa", "slider_pages", "lbl_pages", 20, 499, 500),
            ("Paralel", "slider_parallel", "lbl_parallel", 5, 99, 100),
        ], start=1):
            box = ctk.CTkFrame(hit_sliders, fg_color="transparent")
            box.grid(row=0, column=col, sticky="ew", padx=(0, 0 if col == 2 else 8))
            ctk.CTkLabel(box, text=label, font=ctk.CTkFont(size=SIZE_MICRO), text_color=MUTED).pack(anchor="w")
            row = ctk.CTkFrame(box, fg_color="transparent")
            row.pack(fill="x")
            cb = self._parallel_changed if label == "Paralel" else self._pages_changed
            slider = ctk.CTkSlider(
                row, from_=1, to=to_, number_of_steps=steps, height=12,
                progress_color=ACCENT, button_color=ACCENT, button_hover_color=ACCENT_H, command=cb,
            )
            slider.set(default)
            slider.pack(side="left", fill="x", expand=True, padx=(0, 4))
            lbl = ctk.CTkLabel(row, text=str(default), width=22, font=ctk.CTkFont(size=SIZE_SUB))
            lbl.pack(side="right")
            setattr(self, attr_slider, slider)
            setattr(self, attr_lbl, lbl)

        hit_btns = ctk.CTkFrame(inner, fg_color="transparent")
        hit_btns.pack(fill="x", pady=(0, GAP))
        self._secondary_btn(hit_btns, "Sira tara", self._check_rank_before, width=76, height=30).pack(side="left", padx=(0, GAP_SM))
        self._secondary_btn(hit_btns, "Tam test", self._full_test, width=76, height=30).pack(side="left", padx=(0, GAP_SM))
        self.sw_split_kw = ctk.CTkSwitch(
            hit_btns, text="Esit bol", font=ctk.CTkFont(size=SIZE_SUB), progress_color=ACCENT,
        )
        self.sw_split_kw.pack(side="left", padx=(0, 8))
        self.sw_skip_rank = ctk.CTkSwitch(
            hit_btns, text="Sira atla", font=ctk.CTkFont(size=SIZE_SUB), progress_color=ACCENT,
        )
        self.sw_skip_rank.pack(side="left", padx=(0, 8))
        self.sw_skip_rank.select()
        self.btn_start = ctk.CTkButton(
            hit_btns, text="BASLAT", height=34, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold"),
            fg_color=ACCENT, hover_color=ACCENT_H, command=self._start,
        )
        self.btn_start.pack(side="left", fill="x", expand=True, padx=(0, GAP_SM))
        self.btn_stop = ctk.CTkButton(
            hit_btns, text="DUR", width=58, height=34, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold"),
            fg_color="#5c1a1a", hover_color="#7f1d1d",
            command=self._stop, state="disabled",
        )
        self.btn_stop.pack(side="left")

        self.kw_stats_frame = ctk.CTkFrame(
            inner, fg_color=INSET, corner_radius=RADIUS_SM, border_width=1, border_color=BORDER,
        )
        self.kw_stats_frame.pack(fill="x")
        self.lbl_kw_stats_empty = ctk.CTkLabel(
            self.kw_stats_frame,
            text="Kelime bazli sayac hit ile dolacak",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO), text_color=MUTED,
        )
        self.lbl_kw_stats_empty.pack(anchor="w", padx=PAD_SM, pady=6)

        tip = self._card(parent, "Ipucu")
        hit_count = self._card(parent, "Hit sayaci")
        hit_count.pack(fill="x", padx=10, pady=(0, GAP))
        ctk.CTkLabel(
            hit_count,
            text="OK: logda 'HIT SAYILDI OK' — hedef -p-ID, urun sayfasi ~4 sn.\n"
                 "FAIL: arama/giris/tiklanamadi veya yanlis urun.\n"
                 "D: dalga no (ust cubuk). Satıcı paneli canli hit sayisi bot OK ile ayni olmayabilir.",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO),
            text_color=SUBTLE, justify="left",
        ).pack(anchor="w", padx=PAD, pady=PAD)

        tip = self._card(parent, "Ipucu")
        tip.pack(fill="x", padx=10, pady=(0, 10))
        ctk.CTkLabel(
            tip,
            text="Urun linki ve anahtar kelimeleri Hedefler menusunden girin.\n"
                 "Token'li hesaplar kelimede urunu arar ve tiklar.\n"
                 "Sira atla acik = bilinen sayfadan arar (or. 148-151), 1..147 atlanir. "
                 "Proxy: Hesaplar menusu → proxy.txt kaydet (TRNDYL ile ayni satir formati). "
                 "Panel artmiyorsa: Arka plan kapali, paralel 1-2, logda demeter>0.",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO),
            text_color=MUTED, justify="left",
        ).pack(anchor="w", padx=PAD, pady=PAD)

    def _build_page_araclar(self, parent) -> None:
        """Tek oturum, tek aksiyon — HitEngine'den bagimsiz."""
        card = self._card(parent, "Tekil Aksiyon")
        card.pack(fill="x", padx=10, pady=(10, GAP))
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=PAD, pady=(0, PAD))

        ctk.CTkLabel(
            inner,
            text="Urun linki Hedefler menusunden alinir. Tek hesap, tek oturum.",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO),
            text_color=MUTED, justify="left",
        ).pack(anchor="w", pady=(0, GAP))

        self.lbl_tool_acc = ctk.CTkLabel(
            inner, text="Hesap: — (Hesaplar menusunden yukleyin)",
            font=ctk.CTkFont(family=FONT, size=SIZE_SUB), text_color=SUBTLE,
        )
        self.lbl_tool_acc.pack(anchor="w", pady=(0, GAP))

        self._field_label(inner, "Soru metni").pack(anchor="w")
        self.ent_question = ctk.CTkEntry(
            inner, height=28, corner_radius=RADIUS_SM,
            placeholder_text="Urun orijinal mi?",
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY), fg_color=INSET,
        )
        self.ent_question.pack(fill="x", pady=(3, GAP))

        btn_row = ctk.CTkFrame(inner, fg_color="transparent")
        btn_row.pack(fill="x")
        btn_font = ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold")
        ctk.CTkButton(
            btn_row, text="Soru Sor", height=BTN_H_SECONDARY, corner_radius=RADIUS_SM, font=btn_font,
            fg_color=VIOLET, hover_color=VIOLET_H,
            command=lambda: self._start_tool_action("question"),
        ).pack(side="left", padx=(0, GAP_SM), fill="x", expand=True)
        ctk.CTkButton(
            btn_row, text="Favorile", height=BTN_H_SECONDARY, corner_radius=RADIUS_SM, font=btn_font,
            fg_color=ACCENT, hover_color=ACCENT_H,
            command=lambda: self._start_tool_action("favorite"),
        ).pack(side="left", padx=(0, GAP_SM), fill="x", expand=True)
        ctk.CTkButton(
            btn_row, text="Sepete Ekle", height=BTN_H_SECONDARY, corner_radius=RADIUS_SM, font=btn_font,
            fg_color=SKY, hover_color=SKY_H, text_color="#08131a",
            command=lambda: self._start_tool_action("cart"),
        ).pack(side="left", padx=(0, GAP_SM), fill="x", expand=True)
        ctk.CTkButton(
            btn_row, text="Magaza Takip", height=BTN_H_SECONDARY, corner_radius=RADIUS_SM, font=btn_font,
            fg_color=GOLD_SOFT, hover_color=GOLD, text_color=TEXT,
            command=lambda: self._start_tool_action("store_follow"),
        ).pack(side="left", fill="x", expand=True)

        fb = self._card(parent, "URL Fallback Testi")
        fb.pack(fill="x", padx=10, pady=(0, GAP))
        fb_inner = ctk.CTkFrame(fb, fg_color="transparent")
        fb_inner.pack(fill="x", padx=PAD, pady=(0, PAD))
        ctk.CTkLabel(
            fb_inner,
            text="Hedef link + 1. kelime ile tek oturum. Referrer ve demeter logda.",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO),
            text_color=MUTED, justify="left",
        ).pack(anchor="w", pady=(0, GAP))
        fb_row = ctk.CTkFrame(fb_inner, fg_color="transparent")
        fb_row.pack(fill="x", pady=(0, GAP))
        ctk.CTkButton(
            fb_row, text="Kart tikla", height=BTN_H_SECONDARY, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold"),
            fg_color=ACCENT, hover_color=ACCENT_H,
            command=lambda: self._start_fallback_test("card_click"),
        ).pack(side="left", padx=(0, GAP_SM), fill="x", expand=True)
        ctk.CTkButton(
            fb_row, text="URL fallback", height=BTN_H_SECONDARY, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold"),
            fg_color=GOLD_SOFT, hover_color=GOLD, text_color=TEXT,
            command=lambda: self._start_fallback_test("url_goto"),
        ).pack(side="left", fill="x", expand=True)
        self.lbl_fallback_result = ctk.CTkLabel(
            fb_inner,
            text="Sonuc: —",
            font=ctk.CTkFont(family=FONT_MONO, size=SIZE_MICRO),
            text_color=SUBTLE, justify="left", wraplength=420,
        )
        self.lbl_fallback_result.pack(anchor="w")

        note = self._card(parent, "Not")
        note.pack(fill="x", padx=10, pady=(0, 10))
        ctk.CTkLabel(
            note,
            text="Magaza takip icin Hedefler menusundeki magaza linkini kullanir.\n"
                 "Her buton yalnizca 1 tarayici acar. Toplu islem icin Toplu Islem menusu.",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO),
            text_color=MUTED, justify="left",
        ).pack(anchor="w", padx=PAD, pady=PAD)

    def _build_page_toplu(self, parent) -> None:
        card = self._card(parent, "Toplu Islem")
        card.pack(fill="x", padx=10, pady=(10, GAP))
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=PAD, pady=(0, PAD))

        action_row = ctk.CTkFrame(inner, fg_color="transparent")
        action_row.pack(fill="x", pady=(0, GAP))
        ctk.CTkLabel(
            action_row,
            text="Hit icin Organik Hit menusunu kullanin",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO),
            text_color=MUTED,
        ).pack(side="left", padx=(0, 10))
        self.chk_batch_hit = ctk.CTkCheckBox(action_row, text="")
        self.chk_batch_hit.deselect()
        self.chk_batch_favorite = self._chk_inline(action_row, "Favori")
        self.chk_batch_cart = self._chk_inline(action_row, "Sepet")
        self.chk_batch_store_follow = self._chk_inline(action_row, "Magaza")
        self.chk_batch_question = ctk.CTkCheckBox(
            action_row, text="Soru", font=ctk.CTkFont(size=SIZE_SUB), width=58,
            command=self._toggle_batch_question,
        )
        self.chk_batch_question.pack(side="left")

        self.ent_batch_question = ctk.CTkEntry(
            inner, height=28, corner_radius=RADIUS_SM,
            placeholder_text="Soru metni",
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY), state="disabled",
            fg_color=INSET,
        )
        self.ent_batch_question.pack(fill="x", pady=(0, GAP))

        ctrl = ctk.CTkFrame(inner, fg_color="transparent")
        ctrl.pack(fill="x", pady=(0, GAP))
        ctk.CTkLabel(ctrl, text="Paralel", font=ctk.CTkFont(size=SIZE_MICRO), text_color=MUTED).grid(row=0, column=0, sticky="w")
        self.ent_batch_parallel = ctk.CTkEntry(ctrl, width=40, height=28, corner_radius=RADIUS_SM, fg_color=INSET)
        self.ent_batch_parallel.insert(0, "10")
        self.ent_batch_parallel.grid(row=1, column=0, padx=(0, 10), sticky="w")
        ctk.CTkLabel(ctrl, text="Limit", font=ctk.CTkFont(size=SIZE_MICRO), text_color=MUTED).grid(row=0, column=1, sticky="w")
        self.ent_batch_limit = ctk.CTkEntry(ctrl, width=48, height=28, corner_radius=RADIUS_SM, fg_color=INSET)
        self.ent_batch_limit.insert(0, "500")
        self.ent_batch_limit.grid(row=1, column=1, padx=(0, 10), sticky="w")
        self.chk_batch_turbo = ctk.CTkCheckBox(ctrl, text="Turbo", font=ctk.CTkFont(size=SIZE_SUB), width=64)
        self.chk_batch_turbo.select()
        self.chk_batch_turbo.grid(row=1, column=2, sticky="w")

        btn_row = ctk.CTkFrame(inner, fg_color="transparent")
        btn_row.pack(fill="x", pady=(0, GAP))
        self.btn_batch_start = ctk.CTkButton(
            btn_row, text="BASLAT", height=BTN_H_PRIMARY, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold"),
            fg_color=ACCENT, hover_color=ACCENT_H, command=self._start_batch_action,
        )
        self.btn_batch_start.pack(side="left", fill="x", expand=True, padx=(0, GAP_SM))
        self.btn_batch_stop = ctk.CTkButton(
            btn_row, text="DUR", width=64, height=BTN_H_PRIMARY, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold"),
            fg_color="#5c1a1a", hover_color="#7f1d1d",
            command=self._stop_batch_action, state="disabled",
        )
        self.btn_batch_stop.pack(side="left")

        count_row = ctk.CTkFrame(inner, fg_color=INSET, corner_radius=RADIUS_SM)
        count_row.pack(fill="x")
        self.lbl_batch_counter_hit = ctk.CTkLabel(
            count_row, text="", font=ctk.CTkFont(family=FONT_MONO, size=0),
        )
        self.lbl_batch_counter_fav = ctk.CTkLabel(
            count_row, text="Fav 0", font=ctk.CTkFont(family=FONT_MONO, size=SIZE_MICRO), text_color=SUBTLE,
        )
        self.lbl_batch_counter_fav.pack(side="left", padx=6, pady=5)
        self.lbl_batch_counter_cart = ctk.CTkLabel(
            count_row, text="Sepet 0", font=ctk.CTkFont(family=FONT_MONO, size=SIZE_MICRO), text_color=SUBTLE,
        )
        self.lbl_batch_counter_cart.pack(side="left", padx=6, pady=5)
        self.lbl_batch_counter_store = ctk.CTkLabel(
            count_row, text="Mag 0", font=ctk.CTkFont(family=FONT_MONO, size=SIZE_MICRO), text_color=SUBTLE,
        )
        self.lbl_batch_counter_store.pack(side="left", padx=6, pady=5)

        self.lbl_batch_count = ctk.CTkLabel(
            parent, text="Hesap listesi bekleniyor",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO), text_color=MUTED,
        )
        self.lbl_batch_count.pack(anchor="w", padx=14, pady=(0, 8))

    def _build_page_hesaplar(self, parent) -> None:
        card = self._card(parent, "Hesaplar")
        card.pack(fill="x", padx=10, pady=(10, GAP))
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=PAD, pady=(0, PAD))

        row = ctk.CTkFrame(inner, fg_color="transparent")
        row.pack(fill="x", pady=(0, GAP))
        self._secondary_btn(row, "Yukle", self._load_accounts_file, width=68, height=28).pack(side="left", padx=(0, GAP_SM))
        self._secondary_btn(row, "Kaydet", self._save_accounts_file, width=68, height=28).pack(side="left", padx=(0, GAP))
        self.lbl_acc_count = ctk.CTkLabel(row, text="0 hesap", font=ctk.CTkFont(size=SIZE_SUB), text_color=MUTED)
        self.lbl_acc_count.pack(side="right")
        self._secondary_btn(row, "Yenile", self._load_embedded_accounts, width=68, height=28).pack(
            side="left", padx=(0, GAP_SM),
        )
        self.lbl_acc_source = ctk.CTkLabel(
            inner,
            text="",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO),
            text_color=MUTED,
            anchor="w",
        )
        self.lbl_acc_source.pack(anchor="w", pady=(0, 4))

        create_row = ctk.CTkFrame(inner, fg_color=INSET, corner_radius=RADIUS_SM)
        create_row.pack(fill="x", pady=(0, GAP))
        ctk.CTkLabel(create_row, text="Olustur", font=ctk.CTkFont(size=SIZE_MICRO), text_color=MUTED).pack(side="left", padx=(8, 4), pady=8)
        self.ent_create_count = ctk.CTkEntry(create_row, width=32, height=26, corner_radius=RADIUS_SM, fg_color=CARD)
        self.ent_create_count.insert(0, "2")
        self.ent_create_count.pack(side="left", padx=(0, 8), pady=8)
        ctk.CTkLabel(create_row, text="Paralel", font=ctk.CTkFont(size=SIZE_MICRO), text_color=MUTED).pack(side="left", padx=(0, 4), pady=8)
        self.ent_create_parallel = ctk.CTkEntry(create_row, width=32, height=26, corner_radius=RADIUS_SM, fg_color=CARD)
        self.ent_create_parallel.insert(0, "1")
        self.ent_create_parallel.pack(side="left", padx=(0, 8), pady=8)
        ctk.CTkButton(
            create_row, text="Hesap Ac", width=80, height=26, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(size=SIZE_SUB, weight="bold"),
            fg_color=GOLD_SOFT, hover_color=GOLD, text_color=TEXT,
            command=self._create_accounts,
        ).pack(side="left", pady=8)

        self.txt_accounts = ctk.CTkTextbox(
            inner, height=120, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT_MONO, size=SIZE_MICRO), fg_color=INSET,
        )
        self.txt_accounts.pack(fill="x")
        self.txt_accounts.insert("1.0", "# email:sifre:token veya email:token\n")
        self.lbl_tool_acc = ctk.CTkLabel(
            inner, text="Hesap: —",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO), text_color=MUTED,
        )
        self.lbl_tool_acc.pack(anchor="w", pady=(4, 0))

        proxy_card = self._card(parent, "Proxy (TRNDYL +)")
        proxy_card.pack(fill="x", padx=10, pady=(0, 10))
        pc_inner = ctk.CTkFrame(proxy_card, fg_color="transparent")
        pc_inner.pack(fill="x", padx=PAD, pady=(0, PAD))
        ctk.CTkLabel(
            pc_inner,
            text="http://user:pass@host:port veya host:port:user:pass · Her oturum sirayla proxy.",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO), text_color=MUTED, anchor="w",
        ).pack(anchor="w", pady=(0, 4))
        self.txt_proxies = ctk.CTkTextbox(
            pc_inner, height=90, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT_MONO, size=SIZE_MICRO), fg_color=INSET,
        )
        self.txt_proxies.pack(fill="x", pady=(0, 6))
        prow = ctk.CTkFrame(pc_inner, fg_color="transparent")
        prow.pack(fill="x")
        ctk.CTkButton(
            prow, text="Proxy Kaydet", width=100, height=28, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(size=SIZE_SUB, weight="bold"),
            fg_color=ACCENT, hover_color=ACCENT_H, command=self._save_proxies,
        ).pack(side="left", padx=(0, GAP_SM))
        self._secondary_btn(prow, "Test", self._test_proxies_gui, width=60, height=28).pack(side="left")
        self.lbl_proxy_status = ctk.CTkLabel(
            prow, text="", font=ctk.CTkFont(size=SIZE_MICRO), text_color=MUTED,
        )
        self.lbl_proxy_status.pack(side="left", padx=(10, 0))
        self._load_proxies_into_box()
        self._update_proxy_status()

    def _build_page_siralama(self, parent) -> None:
        head = ctk.CTkFrame(parent, fg_color="transparent")
        head.pack(fill="x", padx=10, pady=(10, GAP))
        self.lbl_rank_updated = ctk.CTkLabel(
            head, text="Son tarama: —", font=ctk.CTkFont(size=SIZE_SUB), text_color=MUTED, anchor="w",
        )
        self.lbl_rank_updated.pack(side="left")
        self._secondary_btn(head, "Yenile", self._check_rank_before, width=68, height=28).pack(side="right")

        self.lbl_rank_product = ctk.CTkLabel(
            parent, text="Urun: —", font=ctk.CTkFont(size=SIZE_SUB), text_color=SUBTLE, anchor="w",
        )
        self.lbl_rank_product.pack(fill="x", padx=14, pady=(0, GAP))

        dash = self._card(parent, "Kelime Sonuclari")
        dash.pack(fill="x", padx=10, pady=(0, GAP))
        self.rank_rows_frame = ctk.CTkScrollableFrame(dash, fg_color="transparent", height=140)
        self.rank_rows_frame.pack(fill="x", padx=PAD_SM, pady=(0, PAD_SM))

        cmp_card = self._card(parent, "Karsilastirma")
        cmp_card.pack(fill="x", padx=10, pady=(0, 10))
        self.txt_rank = ctk.CTkTextbox(
            cmp_card, height=80, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT_MONO, size=SIZE_MICRO), fg_color=INSET,
        )
        self.txt_rank.pack(fill="x", padx=PAD, pady=(0, PAD))
        self.txt_rank.insert("1.0", "Tam test sonrasi karsilastirma burada.\n")

    def _build_corporate_panel(self, parent) -> None:
        """Eski layout — artik kullanilmiyor; geriye uyumluluk icin bos."""
        pass

    def _build_hit_tab(self, parent) -> None:
        form = self._card(parent)
        form.grid(row=0, column=0, sticky="ew", pady=(0, GAP))

        inner = ctk.CTkFrame(form, fg_color="transparent")
        inner.pack(fill="x", padx=PAD, pady=(10, PAD_SM))

        self._field_label(inner, "Urun linki").pack(anchor="w")
        self.ent_url = ctk.CTkEntry(
            inner, height=32, corner_radius=RADIUS_SM, placeholder_text="trendyol.com/...-p-123456",
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY),
        )
        self.ent_url.pack(fill="x", pady=(4, GAP_SM))

        self._field_label(inner, "Anahtar kelimeler").pack(anchor="w")
        self.txt_keywords = ctk.CTkTextbox(inner, height=52, corner_radius=RADIUS_SM, font=ctk.CTkFont(family=FONT, size=SIZE_BODY))
        self.txt_keywords.pack(fill="x", pady=(4, GAP_SM))
        self.txt_keywords.insert("1.0", "retinol krem\nretinol krem dr snail\n")

        sliders = ctk.CTkFrame(inner, fg_color="transparent")
        sliders.pack(fill="x", pady=(2, 2))
        for col in range(3):
            sliders.grid_columnconfigure(col, weight=1)

        for col, (label, attr_slider, attr_lbl, default, steps, to_) in enumerate([
            ("Sayfa", "slider_pages", "lbl_pages", 20, 499, 500),
            ("Paralel", "slider_parallel", "lbl_parallel", 5, 99, 100),
        ]):
            box = ctk.CTkFrame(sliders, fg_color="transparent")
            box.grid(row=0, column=col, sticky="ew", padx=(0, 14 if col < 2 else 0))
            ctk.CTkLabel(box, text=label, font=ctk.CTkFont(family=FONT, size=SIZE_MICRO), text_color=MUTED).pack(anchor="w")
            row = ctk.CTkFrame(box, fg_color="transparent")
            row.pack(fill="x")
            cb = self._parallel_changed if label == "Paralel" else self._pages_changed
            slider = ctk.CTkSlider(row, from_=1, to=to_, number_of_steps=steps, height=14, progress_color=ACCENT, button_color=ACCENT, button_hover_color=ACCENT_H, command=cb)
            slider.set(default)
            slider.pack(side="left", fill="x", expand=True, padx=(0, 8))
            lbl = ctk.CTkLabel(row, text=str(default), width=28, font=ctk.CTkFont(family=FONT, size=SIZE_SUB))
            lbl.pack(side="right")
            setattr(self, attr_slider, slider)
            setattr(self, attr_lbl, lbl)

        hit_box = ctk.CTkFrame(sliders, fg_color="transparent")
        hit_box.grid(row=0, column=2, sticky="ew")
        ctk.CTkLabel(hit_box, text="Hit", font=ctk.CTkFont(family=FONT, size=SIZE_MICRO), text_color=MUTED).pack(anchor="w")
        self.ent_total_hits = ctk.CTkEntry(hit_box, height=28, width=60, corner_radius=RADIUS_SM, font=ctk.CTkFont(family=FONT, size=SIZE_BODY))
        self.ent_total_hits.insert(0, "50")
        self.ent_total_hits.pack(anchor="w")

        # --- aksiyon satiri: ikincil (Sira tara/Tam test) solda, birincil (BASLAT/DUR) sagda ---
        actions = ctk.CTkFrame(parent, fg_color="transparent")
        actions.grid(row=1, column=0, sticky="ew", pady=(0, GAP_SM))
        actions.grid_columnconfigure(2, weight=1)

        self._secondary_btn(actions, "Sira tara", self._check_rank_before, width=92).grid(row=0, column=0, padx=(0, GAP_SM))
        self._secondary_btn(actions, "Tam test", self._full_test, width=92).grid(row=0, column=1, padx=(0, 14))

        self.btn_start = ctk.CTkButton(
            actions, text="BASLAT", height=BTN_H_PRIMARY, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT, size=15, weight="bold"),
            fg_color=ACCENT, hover_color=ACCENT_H, command=self._start,
        )
        self.btn_start.grid(row=0, column=2, sticky="ew", padx=(0, GAP_SM))
        self.btn_stop = ctk.CTkButton(
            actions, text="DUR", width=68, height=BTN_H_PRIMARY, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold"),
            fg_color="#7f1d1d", hover_color="#991b1b",
            command=self._stop, state="disabled",
        )
        self.btn_stop.grid(row=0, column=3)

        # kelime bazli sayac — buton ve log arasinda ince bir durum seridi
        self.kw_stats_frame = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=RADIUS_SM, border_width=1, border_color=BORDER)
        self.kw_stats_frame.grid(row=2, column=0, sticky="ew", pady=(0, GAP))
        self.lbl_kw_stats_empty = ctk.CTkLabel(
            self.kw_stats_frame,
            text="Kelime bazli sayac hit ile dolacak",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO),
            text_color=MUTED,
        )
        self.lbl_kw_stats_empty.pack(anchor="w", padx=PAD_SM, pady=6)

        # --- log ---
        log_card = self._card(parent, "Canli log")
        log_card.grid(row=4, column=0, sticky="nsew")
        self.txt_log = ctk.CTkTextbox(
            log_card, font=ctk.CTkFont(family=FONT_MONO, size=SIZE_SUB), state="disabled",
            corner_radius=RADIUS_SM, fg_color=INSET, border_width=0,
        )
        self.txt_log.pack(fill="both", expand=True, padx=PAD, pady=(0, PAD_SM))

    def _build_rank_tab(self, parent) -> None:
        head = ctk.CTkFrame(parent, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, GAP_SM))
        head.grid_columnconfigure(0, weight=1)

        self.lbl_rank_updated = ctk.CTkLabel(
            head, text="Son tarama: —", font=ctk.CTkFont(family=FONT, size=SIZE_SUB), text_color=MUTED, anchor="w",
        )
        self.lbl_rank_updated.grid(row=0, column=0, sticky="w")
        self._secondary_btn(head, "Yenile", self._check_rank_before, width=76).grid(row=0, column=1)

        self.lbl_rank_product = ctk.CTkLabel(
            parent, text="Urun: —", font=ctk.CTkFont(family=FONT, size=SIZE_SUB), text_color=SUBTLE, anchor="w",
        )
        self.lbl_rank_product.grid(row=1, column=0, sticky="ew", pady=(0, GAP))

        dash = self._card(parent, "Kelime sonuclari")
        dash.grid(row=2, column=0, sticky="nsew", pady=(0, GAP))
        dash.grid_rowconfigure(1, weight=1)
        self.rank_rows_frame = ctk.CTkScrollableFrame(dash, fg_color="transparent", height=160)
        self.rank_rows_frame.pack(fill="both", expand=True, padx=PAD_SM, pady=(0, PAD_SM))

        cmp_card = self._card(parent, "Once / sonra")
        cmp_card.grid(row=3, column=0, sticky="ew")
        self.txt_rank = ctk.CTkTextbox(
            cmp_card, height=56, corner_radius=RADIUS_SM, font=ctk.CTkFont(family=FONT_MONO, size=SIZE_SUB),
            fg_color=INSET,
        )
        self.txt_rank.pack(fill="x", padx=PAD, pady=(0, PAD_SM))
        self.txt_rank.insert("1.0", "Tam test sonrasi karsilastirma burada.\n")

    def _build_account_tab(self, parent) -> None:
        acc = self._card(parent, "Hesaplar")
        acc.pack(fill="x", pady=(0, GAP))

        row = ctk.CTkFrame(acc, fg_color="transparent")
        row.pack(fill="x", padx=PAD, pady=(0, GAP_SM))
        self._secondary_btn(row, "Yukle", self._load_accounts_file, width=72, height=32).pack(side="left", padx=(0, GAP_SM))
        self._secondary_btn(row, "Kaydet", self._save_accounts_file, width=72, height=32).pack(side="left", padx=(0, 16))
        ctk.CTkLabel(row, text="Olustur:", font=ctk.CTkFont(family=FONT, size=SIZE_SUB), text_color=SUBTLE).pack(side="left")
        self.ent_create_count = ctk.CTkEntry(row, width=36, height=32, corner_radius=RADIUS_SM)
        self.ent_create_count.insert(0, "2")
        self.ent_create_count.pack(side="left", padx=6)
        ctk.CTkLabel(row, text="Paralel:", font=ctk.CTkFont(family=FONT, size=SIZE_SUB), text_color=SUBTLE).pack(side="left", padx=(8, 0))
        self.ent_create_parallel = ctk.CTkEntry(row, width=36, height=32, corner_radius=RADIUS_SM)
        self.ent_create_parallel.insert(0, "1")
        self.ent_create_parallel.pack(side="left", padx=6)
        ctk.CTkButton(
            row, text="Hesap ac", width=84, height=32, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold"),
            fg_color=ACCENT, hover_color=ACCENT_H, command=self._create_accounts,
        ).pack(side="left", padx=(8, 8))
        self.lbl_acc_count = ctk.CTkLabel(row, text="0 hesap", font=ctk.CTkFont(family=FONT, size=SIZE_SUB), text_color=MUTED)
        self.lbl_acc_count.pack(side="right")

        self.txt_accounts = ctk.CTkTextbox(
            acc, height=72, corner_radius=RADIUS_SM, font=ctk.CTkFont(family=FONT_MONO, size=SIZE_SUB), fg_color=INSET,
        )
        self.txt_accounts.pack(fill="x", padx=PAD, pady=(0, GAP_SM))
        self.txt_accounts.insert("1.0", "# eposta:sifre\n")

        self.sw_guest = ctk.CTkSwitch(
            acc, text="Misafir modu (hesapsiz hit)",
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY), progress_color=ACCENT,
            command=self._toggle_guest,
        )
        self.sw_guest.select()
        self.sw_guest.pack(anchor="w", padx=PAD, pady=(0, PAD_SM))

        adv = self._card(parent, "Gelismis")
        adv.pack(fill="x", pady=(0, GAP))

        self.sw_split_kw = ctk.CTkSwitch(
            adv,
            text="Hit'i kelimelere esit bol",
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY), progress_color=ACCENT,
        )
        self.sw_split_kw.pack(anchor="w", padx=PAD, pady=(6, GAP_SM))

        self.sw_headless = ctk.CTkSwitch(
            adv, text="Arka planda calis (headless — Chrome gorunmez)",
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY), progress_color=ACCENT,
        )
        self.sw_headless.select()
        self.sw_headless.pack(anchor="w", padx=PAD, pady=(0, 10))

        log_card = self._card(parent, "Canli log")
        log_card.pack(fill="both", expand=True, pady=(0, GAP))
        self.txt_log_acc = ctk.CTkTextbox(
            log_card, font=ctk.CTkFont(family=FONT_MONO, size=SIZE_SUB), state="disabled",
            corner_radius=RADIUS_SM, fg_color=INSET, border_width=0,
        )
        self.txt_log_acc.pack(fill="both", expand=True, padx=PAD, pady=(0, PAD_SM))

    def _build_tools_tab(self, parent) -> None:
        # Tekil aksiyon + Toplu Hesap Aksiyonu + log birlikte 580px yuksekligi asabildigi
        # icin sekme icerigi kaydirilabilir bir cerceveye sarilir — pencere boyutu sabit
        # kalir, kart dili/aralik degerleri (PAD/GAP/RADIUS) degismeden korunur.
        # height sabitlenmezse CTkScrollableFrame icerigin dogal boyutunu
        # yukari dogru istekte bulunup pencereyi buyutebiliyor; sabit bir
        # deger vererek tab alani icinde kaydirma ile sinirli tutuyoruz.
        scroll = ctk.CTkScrollableFrame(parent, fg_color="transparent", height=420)
        scroll.grid(row=0, column=0, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1)
        # CTkScrollableFrame.grid_propagate() kutuphanede parametresiz cagriliyor
        # (kwargs iletilmiyor), bu yuzden dogrudan ic frame'e erisip kapatiyoruz —
        # aksi halde ic icerik disariya tasip pencereyi buyutebiliyor.
        scroll._parent_frame.grid_propagate(False)
        parent.grid_propagate(False)
        parent = scroll

        form = self._card(parent, "Tekil aksiyon")
        form.pack(fill="x", pady=(0, GAP))

        inner = ctk.CTkFrame(form, fg_color="transparent")
        inner.pack(fill="x", padx=PAD, pady=(0, PAD_SM))

        self._field_label(inner, "Urun linki").pack(anchor="w")
        self.ent_tool_url = ctk.CTkEntry(
            inner, height=32, corner_radius=RADIUS_SM, placeholder_text="trendyol.com/...-p-123456",
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY),
        )
        self.ent_tool_url.pack(fill="x", pady=(4, GAP_SM))

        self._field_label(inner, "Soru metni").pack(anchor="w")
        self.ent_question = ctk.CTkEntry(inner, height=30, corner_radius=RADIUS_SM, placeholder_text="Urun orijinal mi?", font=ctk.CTkFont(family=FONT, size=SIZE_BODY))
        self.ent_question.pack(fill="x", pady=(4, GAP_SM))

        self.lbl_tool_acc = ctk.CTkLabel(
            inner, text="Hesap: — (Hesap sekmesinden yukleyin)",
            font=ctk.CTkFont(family=FONT, size=SIZE_SUB), text_color=MUTED,
        )
        self.lbl_tool_acc.pack(anchor="w", pady=(0, GAP_SM))

        actions = ctk.CTkFrame(inner, fg_color="transparent")
        actions.pack(fill="x", pady=(4, 0))
        btn_font = ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold")
        ctk.CTkButton(
            actions, text="Soru Sor", height=BTN_H_SECONDARY + 2, corner_radius=RADIUS_SM, font=btn_font,
            fg_color=VIOLET, hover_color=VIOLET_H,
            command=lambda: self._start_tool_action("question"),
        ).pack(side="left", padx=(0, GAP_SM), fill="x", expand=True)
        ctk.CTkButton(
            actions, text="Favorile", height=BTN_H_SECONDARY + 2, corner_radius=RADIUS_SM, font=btn_font,
            fg_color=ACCENT, hover_color=ACCENT_H,
            command=lambda: self._start_tool_action("favorite"),
        ).pack(side="left", padx=(0, GAP_SM), fill="x", expand=True)
        ctk.CTkButton(
            actions, text="Sepete Ekle", height=BTN_H_SECONDARY + 2, corner_radius=RADIUS_SM, font=btn_font,
            fg_color=SKY, hover_color=SKY_H, text_color="#08131a",
            command=lambda: self._start_tool_action("cart"),
        ).pack(side="left", padx=(0, GAP_SM), fill="x", expand=True)
        ctk.CTkButton(
            actions, text="Magaza Takip", height=BTN_H_SECONDARY + 2, corner_radius=RADIUS_SM, font=btn_font,
            fg_color=GOLD_SOFT, hover_color=GOLD, text_color=TEXT,
            command=lambda: self._start_tool_action("store_follow"),
        ).pack(side="left", fill="x", expand=True)

        self.lbl_tools_status = ctk.CTkLabel(
            parent, text="Hazir", font=ctk.CTkFont(family=FONT, size=SIZE_SUB), text_color=SUBTLE, anchor="w",
        )
        self.lbl_tools_status.pack(fill="x", pady=(0, GAP_SM))

        self._build_batch_panel(parent)

        log_card = self._card(parent, "Canli log")
        log_card.pack(fill="both", expand=True, pady=(0, GAP))
        self.txt_log_tools = ctk.CTkTextbox(
            log_card, height=160, font=ctk.CTkFont(family=FONT_MONO, size=SIZE_SUB), state="disabled",
            corner_radius=RADIUS_SM, fg_color=INSET, border_width=0,
        )
        self.txt_log_tools.pack(fill="both", expand=True, padx=PAD, pady=(0, PAD_SM))

    def _build_batch_panel(self, parent) -> None:
        batch = self._card(parent, "Toplu Hesap Aksiyonu")
        batch.pack(fill="x", pady=(0, GAP))

        inner = ctk.CTkFrame(batch, fg_color="transparent")
        inner.pack(fill="x", padx=PAD, pady=(0, PAD_SM))

        # --- hesap kaynagi ---
        acc_row = ctk.CTkFrame(inner, fg_color="transparent")
        acc_row.pack(fill="x", pady=(0, GAP_SM))
        self._secondary_btn(
            acc_row, "Hesaplari Yukle", lambda: self._load_batch_accounts(from_button=True), width=134, height=32,
        ).pack(side="left", padx=(0, GAP_SM))
        self.lbl_batch_count = ctk.CTkLabel(
            acc_row, text="Yukleniyor...", font=ctk.CTkFont(family=FONT, size=SIZE_SUB), text_color=MUTED,
        )
        self.lbl_batch_count.pack(side="left")
        ctk.CTkLabel(
            acc_row, text="Urun linki: yukaridaki alan kullanilir",
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO), text_color=MUTED,
        ).pack(side="right")

        # --- aksiyon secimi ---
        chk_row = ctk.CTkFrame(inner, fg_color="transparent")
        chk_row.pack(fill="x", pady=(0, GAP_SM))
        self._field_label(chk_row, "Aksiyonlar:").pack(side="left", padx=(0, GAP_SM))
        self.chk_batch_hit = ctk.CTkCheckBox(
            chk_row, text="Hit", width=64,
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold"),
            text_color=ACCENT, fg_color=ACCENT, hover_color=ACCENT_H,
        )
        self.chk_batch_hit.select()
        self.chk_batch_hit.pack(side="left", padx=(0, 10))
        self.chk_batch_favorite = self._chk_inline(chk_row, "Favori")
        self.chk_batch_cart = self._chk_inline(chk_row, "Sepet")
        self.chk_batch_question = ctk.CTkCheckBox(
            chk_row, text="Soru Sor", font=ctk.CTkFont(size=12), width=90,
            command=self._toggle_batch_question,
        )
        self.chk_batch_question.pack(side="left")
        self.chk_batch_store_follow = self._chk_inline(chk_row, "Magaza Takip")

        self.ent_batch_question = ctk.CTkEntry(
            inner, height=30, corner_radius=RADIUS_SM, placeholder_text="Soru metni (Soru Sor secildiginde)",
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY), state="disabled",
        )
        self.ent_batch_question.pack(fill="x", pady=(0, GAP_SM))

        # --- paralel + baslat/dur ---
        ctrl_row = ctk.CTkFrame(inner, fg_color="transparent")
        ctrl_row.pack(fill="x", pady=(0, GAP_SM))
        ctk.CTkLabel(
            ctrl_row, text="Paralel:", font=ctk.CTkFont(family=FONT, size=SIZE_SUB), text_color=SUBTLE,
        ).pack(side="left")
        self.ent_batch_parallel = ctk.CTkEntry(ctrl_row, width=36, height=32, corner_radius=RADIUS_SM)
        self.ent_batch_parallel.insert(0, "10")
        self.ent_batch_parallel.pack(side="left", padx=(6, 12))
        self.chk_batch_turbo = ctk.CTkCheckBox(
            ctrl_row, text="Turbo (yayin)", font=ctk.CTkFont(size=12), width=110,
        )
        self.chk_batch_turbo.select()
        self.chk_batch_turbo.pack(side="left", padx=(0, 12))

        self.btn_batch_start = ctk.CTkButton(
            ctrl_row, text="BASLAT", height=BTN_H_PRIMARY, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT, size=15, weight="bold"),
            fg_color=ACCENT, hover_color=ACCENT_H, command=self._start_batch_action,
        )
        self.btn_batch_start.pack(side="left", fill="x", expand=True, padx=(0, GAP_SM))
        self.btn_batch_stop = ctk.CTkButton(
            ctrl_row, text="DUR", width=68, height=BTN_H_PRIMARY, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(family=FONT, size=SIZE_BODY, weight="bold"),
            fg_color="#7f1d1d", hover_color="#991b1b",
            command=self._stop_batch_action, state="disabled",
        )
        self.btn_batch_stop.pack(side="left")

        count_row = ctk.CTkFrame(inner, fg_color=INSET, corner_radius=RADIUS_SM)
        count_row.pack(fill="x", pady=(0, GAP_SM))
        self.lbl_batch_counter_hit = ctk.CTkLabel(
            count_row, text="Hit: 0", font=ctk.CTkFont(family=FONT_MONO, size=SIZE_SUB), text_color=SUBTLE,
        )
        self.lbl_batch_counter_hit.pack(side="left", padx=(10, 8), pady=5)
        self.lbl_batch_counter_fav = ctk.CTkLabel(
            count_row, text="Favori: 0", font=ctk.CTkFont(family=FONT_MONO, size=SIZE_SUB), text_color=SUBTLE,
        )
        self.lbl_batch_counter_fav.pack(side="left", padx=8, pady=5)
        self.lbl_batch_counter_cart = ctk.CTkLabel(
            count_row, text="Sepet: 0", font=ctk.CTkFont(family=FONT_MONO, size=SIZE_SUB), text_color=SUBTLE,
        )
        self.lbl_batch_counter_cart.pack(side="left", padx=8, pady=5)
        self.lbl_batch_counter_store = ctk.CTkLabel(
            count_row, text="Magaza: 0", font=ctk.CTkFont(family=FONT_MONO, size=SIZE_SUB), text_color=SUBTLE,
        )
        self.lbl_batch_counter_store.pack(side="left", padx=8, pady=5)

        self.lbl_batch_status = ctk.CTkLabel(
            inner, text="Hazir", font=ctk.CTkFont(family=FONT, size=SIZE_SUB), text_color=SUBTLE, anchor="w",
        )
        self.lbl_batch_status.pack(fill="x", pady=(2, 0))

    def _chk_inline(self, parent, text: str, default: bool = False) -> ctk.CTkCheckBox:
        cb = ctk.CTkCheckBox(parent, text=text, font=ctk.CTkFont(size=12), width=90)
        if default:
            cb.select()
        cb.pack(side="left", padx=(0, 10))
        return cb

    def _clear_rank_rows(self) -> None:
        for w in self._rank_row_widgets:
            w.destroy()
        self._rank_row_widgets.clear()

    def _format_rank_line(self, r: RankResult) -> tuple[str, str, str]:
        if r.found:
            title = f'"{r.keyword}"'
            value = f"Sayfa {r.page} · sira {r.position_on_page} · ~#{r.estimated_rank}"
            return title, value, OK
        title = f'"{r.keyword}"'
        value = f"Listede yok ({r.pages_scanned} sayfa)"
        return title, value, FAIL

    def _render_rank_dashboard(self, snap: RankSnapshot | None) -> None:
        self._clear_rank_rows()
        if not snap or not snap.results:
            self.lbl_rank_updated.configure(text="Son tarama: —")
            self.lbl_rank_product.configure(text="Urun: — · Sira tara ile guncelle")
            empty = ctk.CTkLabel(
                self.rank_rows_frame,
                text="Henuz tarama yok. \"Sira tara\" ile baslatin.",
                font=ctk.CTkFont(family=FONT, size=SIZE_SUB),
                text_color=MUTED,
            )
            empty.pack(fill="x", padx=PAD_SM, pady=16)
            self._rank_row_widgets.append(empty)
            return

        self.lbl_rank_updated.configure(text=f"Son tarama: {snap.display_time}")
        pid = snap.product_id or "?"
        self.lbl_rank_product.configure(text=f"p-{pid} · {len(snap.results)} kelime")

        for r in snap.results:
            row = ctk.CTkFrame(self.rank_rows_frame, fg_color=INSET, corner_radius=RADIUS_SM)
            row.pack(fill="x", pady=3, padx=2)
            self._rank_row_widgets.append(row)

            title, value, color = self._format_rank_line(r)
            inner = ctk.CTkFrame(row, fg_color="transparent")
            inner.pack(fill="x", padx=PAD_SM + 2, pady=8)
            ctk.CTkLabel(
                inner, text=title, font=ctk.CTkFont(family=FONT, size=SIZE_SUB), text_color=TEXT, anchor="w",
            ).pack(side="left")
            ctk.CTkLabel(
                inner, text=value, font=ctk.CTkFont(family=FONT, size=SIZE_SUB, weight="bold"), text_color=color, anchor="e",
            ).pack(side="right")

    def _save_and_show_rank(self, product_url: str, results: list[RankResult]) -> None:
        snap = save_snapshot(product_url, results)
        self._rank_snapshot = snap
        self._render_rank_dashboard(snap)

    def _pages_changed(self, val: float) -> None:
        self.lbl_pages.configure(text=str(int(val)))

    def _parallel_changed(self, val: float) -> None:
        self.lbl_parallel.configure(text=str(int(val)))

    def _parse_total_hits(self) -> int:
        try:
            return max(0, int(self.ent_total_hits.get().strip()))
        except ValueError:
            return 50

    def _toggle_guest(self) -> None:
        guest = self.sw_guest.get()
        self.txt_accounts.configure(state="disabled" if guest else "normal")
        if hasattr(self, "lbl_hit_mode"):
            if guest:
                self.lbl_hit_mode.configure(
                    text="Mod: Misafir (giris yok)",
                    text_color=WARN,
                )
            else:
                self.lbl_hit_mode.configure(
                    text="Mod: Hesapli (token gerekli)",
                    text_color=OK,
                )

    def _load_embedded_accounts(self) -> None:
        path = resolve_accounts_path()
        if hasattr(self, "lbl_acc_source"):
            self.lbl_acc_source.configure(text=f"Kaynak: {path}")
        if not path.is_file():
            if hasattr(self, "lbl_acc_count"):
                self.lbl_acc_count.configure(text="0 hesap (dosya yok)")
            return
        acc = load_accounts_full(path)
        if not acc:
            self.lbl_acc_count.configure(text="0 hesap (token yok)")
            return
        self._reload_accounts_ui(acc)
        LOG_BUS.emit("INFO", 0, f"Hesaplar yuklendi: {path.name} ({len(acc)} hesap)")

    def _load_accounts_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Hesap listesi",
            filetypes=[("Text", "*.txt"), ("All", "*.*")],
        )
        if not path:
            return
        acc = load_accounts_full(Path(path))
        if not acc:
            messagebox.showwarning("Uyari", "Dosyada token'li hesap bulunamadi.\nFormat: email:sifre:token veya email:token")
            return
        self._reload_accounts_ui(acc)
        if hasattr(self, "lbl_acc_source"):
            self.lbl_acc_source.configure(text=f"Kaynak: {path} (manuel)")

    def _save_accounts_file(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".txt", initialfile="hesaplar.txt")
        if path:
            Path(path).write_text(self.txt_accounts.get("1.0", "end"), encoding="utf-8")

    def _load_proxies_into_box(self) -> None:
        if not hasattr(self, "txt_proxies"):
            return
        hint = "# host:port:user:pass veya http://user:pass@host:port\n"
        src = PROXY_FILE
        if not src.is_file():
            dl = Path.home() / "Downloads" / "proxy.txt"
            if dl.is_file():
                src = dl
        self.txt_proxies.delete("1.0", "end")
        if src.is_file():
            try:
                self.txt_proxies.insert("1.0", src.read_text(encoding="utf-8"))
            except Exception:
                self.txt_proxies.insert("1.0", hint)
        else:
            self.txt_proxies.insert("1.0", hint)

    def _update_proxy_status(self) -> None:
        if not hasattr(self, "lbl_proxy_status"):
            return
        n = len(app_config.PROXY_LIST)
        if n:
            self.lbl_proxy_status.configure(
                text=f"● {n} proxy — oturum basina rotate",
                text_color=OK,
            )
        else:
            self.lbl_proxy_status.configure(text="○ Proxy yok — dogrudan IP", text_color=MUTED)

    def _save_proxies(self) -> None:
        if not hasattr(self, "txt_proxies"):
            return
        text = self.txt_proxies.get("1.0", "end")
        rows = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
        try:
            if not rows:
                PROXY_FILE.unlink(missing_ok=True)
            else:
                PROXY_FILE.parent.mkdir(parents=True, exist_ok=True)
                PROXY_FILE.write_text("\n".join(rows) + "\n", encoding="utf-8")
            reload_proxies()
            self._update_proxy_status()
            LOG_BUS.emit("INFO", 0, f"Proxy kaydedildi: {len(app_config.PROXY_LIST)} satir ({PROXY_FILE})")
        except Exception as exc:
            messagebox.showerror("Proxy", str(exc))

    def _test_proxies_gui(self) -> None:
        if not hasattr(self, "txt_proxies"):
            return
        text = self.txt_proxies.get("1.0", "end")

        def work() -> None:
            try:
                test_proxies(text)
            except Exception as exc:
                LOG_BUS.emit("WARNING", 0, f"Proxy test: {exc}")

        threading.Thread(target=work, daemon=True).start()

    def _parse_accounts_from_text(self) -> list[tuple[str, str, str | None]]:
        tmp = Path("_tmp_acc.txt")
        tmp.write_text(self.txt_accounts.get("1.0", "end"), encoding="utf-8")
        try:
            return load_accounts_full(tmp)
        finally:
            tmp.unlink(missing_ok=True)

    def _reload_accounts_ui(self, accs: list[tuple[str, str, str | None]]) -> None:
        self._accounts = accs
        self.txt_accounts.configure(state="normal")
        self.txt_accounts.delete("1.0", "end")
        for email, _pwd, _tok in accs:
            self.txt_accounts.insert("end", f"{mask_email(email)}\n")
        token_n = sum(1 for _e, _p, t in accs if t)
        extra = f" ({token_n} tokenli)" if token_n else ""
        self.lbl_acc_count.configure(text=f"{len(accs)} hesap{extra}")
        self.sw_guest.deselect()
        self._refresh_tool_acc_label()
        self._batch_accounts = accs
        if accs:
            self.lbl_batch_count.configure(text=f"{len(accs)} hesap yuklendi{extra}", text_color=OK)

    def _create_accounts(self) -> None:
        try:
            count = max(1, min(20, int(self.ent_create_count.get())))
        except ValueError:
            count = 2

        try:
            parallel = max(1, min(4, int(self.ent_create_parallel.get())))
        except ValueError:
            parallel = 1

        headless = bool(self.sw_headless.get())

        def work() -> None:
            LOG_BUS.clear()
            mode = "arka planda (headless)" if headless else "Chrome acilarak"
            LOG_BUS.emit("INFO", 0, f"Hesap olusturma basladi ({mode})")
            path = Path(__file__).parent / "hesaplar.txt"
            # save_path sayesinde her hesap basarili olur olmaz aninda
            # hesaplar.txt'ye yaziliyor — batch bitmeden kesinti/crash olsa
            # bile o ana kadar acilan hesaplar kaybolmuyor. Asagidaki
            # save_hesaplar cagrisi artik sadece bir guvenlik agi: zaten
            # kaydedilmis hesaplari tekrar yazmak zararsiz (merge/idempotent).
            accs = asyncio.run(
                create_accounts(count=count, headless=headless, parallel=parallel, save_path=path)
            )
            if accs:
                save_hesaplar(path, accs)
            all_accs = load_accounts_full(path)
            LOG_BUS.emit("INFO", 0, f"hesaplar.txt kaydedildi ({len(all_accs)} hesap)")
            self.after(0, lambda: self._reload_accounts_ui(all_accs))

        self._run_async_job(work, f"{count} hesap olusturuldu")

    def _get_product_url(self) -> str | None:
        url = self.ent_tool_url.get().strip()
        if not url:
            messagebox.showwarning("Eksik", "Urun linki girin")
            return None
        return url

    def _get_url_keywords(self) -> tuple[str, list[str]] | None:
        url = self._get_product_url()
        if not url:
            return None
        kws = self._get_keywords_list()
        if not kws:
            messagebox.showwarning("Eksik", "En az bir anahtar kelime girin")
            return None
        return url, kws

    def _show_rank_report(
        self,
        before: list[RankResult],
        after: list[RankResult] | None = None,
        *,
        product_url: str = "",
    ) -> None:
        if product_url and after is None:
            self._save_and_show_rank(product_url, before)
        elif product_url and after is not None:
            self._save_and_show_rank(product_url, after)
        lines = [format_rank_report("ONCE", before)]
        if after is not None:
            lines.append("")
            lines.append(format_rank_report("SONRA", after))
            lines.append("")
            lines.append("=== KARSILASTIRMA ===")
            for b, a in zip(before, after):
                if b.found and a.found:
                    diff = b.estimated_rank - a.estimated_rank
                    if diff > 0:
                        lines.append(f'"{b.keyword}": ~{b.estimated_rank} -> ~{a.estimated_rank}  (+{diff})')
                    elif diff < 0:
                        lines.append(f'"{b.keyword}": ~{b.estimated_rank} -> ~{a.estimated_rank}  ({diff})')
                    else:
                        lines.append(f'"{b.keyword}": ayni (~{a.estimated_rank})')
                elif not b.found and a.found:
                    lines.append(f'"{b.keyword}": yok -> Sayfa {a.page} sira {a.position_on_page}')
                elif b.found and not a.found:
                    lines.append(f'"{b.keyword}": kayboldu')
                else:
                    lines.append(f'"{b.keyword}": hala yok')
        self.txt_rank.delete("1.0", "end")
        self.txt_rank.insert("1.0", "\n".join(lines))

    def _run_async_job(self, coro_fn, on_done_msg: str = "Tamamlandi") -> None:
        if self._running or self._batch_running:
            return
        STATE.reset_stop()
        self._running = True
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.progress.start()
        self.lbl_stats.configure(text="Calisiyor...")

        def worker() -> None:
            try:
                coro_fn()
            except Exception as exc:
                LOG_BUS.emit("ERROR", 0, f"Islem hatasi: {exc}")
                err = str(exc)
                self.after(0, lambda e=err: messagebox.showerror("Hata", e))
            finally:
                self.after(0, lambda: self._on_done_custom(on_done_msg))

        self._worker = threading.Thread(target=worker, daemon=True)
        self._worker.start()

    def _on_done_custom(self, msg: str) -> None:
        self._running = False
        self.progress.stop()
        self.btn_start.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        if STATE.is_stopped():
            self.lbl_stats.configure(text="Durduruldu")
        else:
            self.lbl_stats.configure(text=msg)

    def _check_rank_before(self) -> None:
        data = self._get_url_keywords()
        if not data:
            return
        url, kws = data
        headless = bool(self.sw_headless.get())
        max_p = int(self.slider_pages.get())

        def work() -> None:
            LOG_BUS.clear()
            results = asyncio.run(
                scan_all_keywords(url, kws, max_pages=max_p, headless=headless)
            )
            self._rank_before = results
            self.after(0, lambda: self._show_rank_report(results, product_url=url))

        self._run_async_job(work, "Siralama tamam")

    def _full_test(self) -> None:
        job = self._build_job()
        if not job:
            return
        url, kws = job.product_url, job.keywords
        max_p = int(self.slider_pages.get())
        headless = bool(self.sw_headless.get())
        job.headless = True
        hit_label = str(job.total_hits) if job.total_hits > 0 else "sonsuz"

        self.lbl_stats.configure(text=f"Tam test · {hit_label} hit")
        LOG_BUS.emit("INFO", 0, f"Tam test: max {max_p} sayfa, {hit_label} hit")

        def work() -> None:
            LOG_BUS.clear()
            LOG_BUS.emit("INFO", 0, "=== 1/3 ONCE SIRALAMA ===")
            before = asyncio.run(
                scan_all_keywords(url, kws, max_pages=max_p, headless=headless)
            )
            self._rank_before = before
            self.after(0, lambda: self._show_rank_report(before, product_url=url))

            if should_stop():
                return

            LOG_BUS.emit("INFO", 0, "=== 2/3 HIT ===")
            asyncio.run(self.engine.run(job))

            if should_stop():
                self.after(0, lambda: self._show_rank_report(before, product_url=url))
                return

            LOG_BUS.emit("INFO", 0, "=== 3/3 SONRA SIRALAMA ===")
            after = asyncio.run(
                scan_all_keywords(url, kws, max_pages=max_p, headless=headless)
            )
            self._rank_after = after
            self.after(0, lambda: self._show_rank_report(before, after, product_url=url))

        self._run_async_job(work, "Tam test bitti")

    def _get_accounts_full(self) -> list[tuple[str, str, str | None]]:
        if self._accounts:
            return self._accounts
        path = resolve_accounts_path()
        if path.is_file():
            accounts = load_accounts_full(path)
            if accounts:
                self._accounts = accounts
                return accounts
        default_file = Path(__file__).parent / "hesaplar.txt"
        if default_file.exists():
            accounts = load_accounts_full(default_file)
            if accounts:
                self._accounts = accounts
        return self._accounts

    def _get_accounts(self) -> list[tuple[str, str, str | None]]:
        return self._get_accounts_full()

    def _build_job(self) -> HitJob | None:
        data = self._get_url_keywords()
        if not data:
            return None
        url, kws = data

        guest = False
        accounts = self._get_accounts()
        if not accounts:
            messagebox.showwarning(
                "Hesap gerekli",
                "Organik hit icin token'li hesap yukleyin.\n\n"
                "Hesaplar menusu → email:token veya email:sifre:token",
            )
            return None
        if not any(t for _e, _p, t in accounts):
            messagebox.showwarning(
                "Token gerekli",
                "Hesaplarda token yok.\nFormat: email:sifre:token veya email:token",
            )
            return None

        return HitJob(
            product_url=url,
            keywords=kws,
            max_pages=int(self.slider_pages.get()),
            headless=bool(self.sw_headless.get()),
            guest_mode=False,
            accounts=accounts,
            parallel=int(self.slider_parallel.get()),
            total_hits=self._parse_total_hits(),
            delay_between=0.5,
            split_by_keyword=bool(self.sw_split_kw.get()),
            skip_rank_precheck=bool(self.sw_skip_rank.get()),
        )

    def _start(self) -> None:
        if self._running:
            return
        if self._batch_running or self._tools_running:
            messagebox.showwarning("Mesgul", "Baska bir islem calisiyor, bekleyin.")
            return
        job = self._build_job()
        if not job:
            return
        self._run_hit_job(job)

    def _run_hit_job(self, job: HitJob) -> None:
        if self._running or self._batch_running:
            return

        self._running = True
        STATE.reset_stop()
        self._hit_target = job.total_hits if job.total_hits > 0 else 0
        self._rank_live_initial = None
        self._rank_live_current = None
        kw0 = next((k.strip() for k in job.keywords if k.strip()), "")
        self._rank_live_kw = kw0
        self._last_log_count = 0
        self._update_stream_rank_bar()
        self._reset_hit_counter()
        kws = [k.strip() for k in job.keywords if k.strip()]
        if kws:
            self.engine.keyword_stats = {k: {"ok": 0, "fail": 0} for k in kws}
            self._render_keyword_stats(self.engine.keyword_stats)
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.progress.start()
        if job.skip_rank_precheck:
            self.lbl_stats.configure(text="Hit calisiyor...", text_color=MUTED)
        else:
            self.lbl_stats.configure(
                text="Once sira taranıyor — hit 1-3 dk icinde baslar (Sira atla ile aninda)",
                text_color=MUTED,
            )

        def worker() -> None:
            try:
                asyncio.run(self.engine.run(job))
            finally:
                self.after(0, self._on_done)

        self._worker = threading.Thread(target=worker, daemon=True)
        self._worker.start()

    def _stop(self) -> None:
        if not self._running:
            return
        STATE.request_stop()
        self.engine.stop()
        self.lbl_stats.configure(text="Durduruluyor...")
        LOG_BUS.emit("WARNING", 0, ">>> DUR <<<")

    def _on_done(self) -> None:
        self._running = False
        self.progress.stop()
        self.btn_start.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        self._update_stream_rank_bar()
        if STATE.is_stopped():
            self.lbl_stats.configure(text="Durduruldu")
            return
        s = self.engine.stats
        self.lbl_stats.configure(text=f"Bitti · {s['ok']} OK / {s['fail']} FAIL")
        self._refresh_hit_counter()

    def _reset_hit_counter(self) -> None:
        self.lbl_hit_ok.configure(text="0")
        self.lbl_hit_fail.configure(text="0")
        if self._hit_target > 0:
            self.lbl_hit_goal.configure(text=f"/ {self._hit_target}")
        else:
            self.lbl_hit_goal.configure(text="/ ∞")
        self._render_keyword_stats({})

    def _render_keyword_stats(self, kw_stats: dict[str, dict[str, int]]) -> None:
        for w in self.kw_stats_frame.winfo_children():
            w.destroy()
        self._kw_stat_labels.clear()
        if not kw_stats:
            self.lbl_kw_stats_empty = ctk.CTkLabel(
                self.kw_stats_frame,
                text="Kelime bazli sayac hit ile dolacak",
                font=ctk.CTkFont(family=FONT, size=SIZE_MICRO),
                text_color=MUTED,
            )
            self.lbl_kw_stats_empty.pack(anchor="w", padx=PAD_SM, pady=6)
            return
        parts: list[str] = []
        for kw, st in kw_stats.items():
            ok = st.get("ok", 0)
            fail = st.get("fail", 0)
            short = kw if len(kw) <= 22 else kw[:19] + "..."
            parts.append(f"{short} {ok}/{fail}")
        ctk.CTkLabel(
            self.kw_stats_frame,
            text="  ·  ".join(parts),
            font=ctk.CTkFont(family=FONT, size=SIZE_MICRO),
            text_color=SUBTLE,
            anchor="w",
        ).pack(fill="x", padx=PAD_SM, pady=6)

    def _refresh_hit_counter(self) -> None:
        s = self.engine.stats
        ok = s.get("ok", 0)
        fail = s.get("fail", 0)
        waves = s.get("waves", 0)
        self.lbl_hit_ok.configure(text=str(ok))
        self.lbl_hit_fail.configure(text=str(fail))
        if hasattr(self, "lbl_hit_waves"):
            self.lbl_hit_waves.configure(text=f"D{waves}")
        if self._hit_target > 0:
            self.lbl_hit_goal.configure(text=f"/ {self._hit_target}")
        else:
            self.lbl_hit_goal.configure(text=f"/ ∞ ({ok + fail})")
        self._render_keyword_stats(self.engine.keyword_stats)
        if self._running:
            if self._hit_target > 0:
                self.lbl_stats.configure(text=f"Hit · {ok}/{self._hit_target}")
            else:
                self.lbl_stats.configure(text=f"Hit · {ok} OK")

    def _refresh_tool_acc_label(self) -> None:
        accounts = self._get_accounts()
        if accounts:
            self.lbl_tool_acc.configure(text=f"Hesap: {mask_email(accounts[0][0])} (ilk hesap kullanilir)")
        else:
            self.lbl_tool_acc.configure(text="Hesap: — (Hesaplar menusunden yukleyin)")

    def _start_tool_action(self, action: str) -> None:
        if self._running or self._tools_running or self._batch_running:
            messagebox.showwarning("Mesgul", "Baska bir islem calisiyor, bekleyin.")
            return

        if action == "store_follow":
            url = self.ent_store_url.get().strip()
            if not url:
                messagebox.showwarning("Eksik", "Magaza linki girin (Hedefler menusu)")
                return
        else:
            url = self.ent_tool_url.get().strip()
            if not url:
                messagebox.showwarning("Eksik", "Urun linki girin (Hedefler menusu)")
                return

        question_text = self.ent_question.get().strip() or "Urun orijinal mi?"
        if action == "question" and not self.ent_question.get().strip():
            messagebox.showwarning("Eksik", "Soru metnini yazin")
            return

        accounts = self._get_accounts()
        if not accounts:
            messagebox.showwarning("Eksik", "En az bir hesap yukleyin (Hesaplar menusu)")
            return
        email, password, token = accounts[0]
        if not token:
            messagebox.showwarning("Eksik", "Token gerekli — email:sifre:token formatinda hesap yukleyin")
            return
        headless = bool(self.sw_headless.get())

        labels = {
            "question": "Soru gonderiliyor...",
            "favorite": "Favoriye ekleniyor...",
            "cart": "Sepete ekleniyor...",
            "store_follow": "Magaza takip ediliyor...",
        }
        label = labels[action]

        self._tools_running = True
        STATE.reset_stop()
        self.lbl_tools_status.configure(text=label)
        self.lbl_stats.configure(text=label)
        self.progress.start()
        LOG_BUS.clear()
        LOG_BUS.emit("INFO", 0, f"{label} — {mask_email(email)} — {'headless' if headless else 'gorunur'}")

        def worker() -> None:
            try:
                ok = asyncio.run(
                    run_single_action(
                        url, email, password, action,
                        question_text=question_text,
                        headless=headless,
                        token=token,
                    )
                )
            except Exception as exc:
                LOG_BUS.emit("ERROR", 0, f"Islem hatasi: {exc}")
                ok = False
            finally:
                self.after(0, lambda: self._on_tool_done(action, ok))

        threading.Thread(target=worker, daemon=True).start()

    def _start_fallback_test(self, mode: str) -> None:
        if self._running or self._tools_running or self._batch_running:
            messagebox.showwarning("Mesgul", "Baska bir islem calisiyor, bekleyin.")
            return
        url = self.ent_tool_url.get().strip()
        if not url:
            messagebox.showwarning("Eksik", "Urun linki girin (Hedefler)")
            return
        kws = self._get_keywords_list()
        keyword = (kws[0] if kws else "").strip()
        if not keyword:
            messagebox.showwarning("Eksik", "En az bir anahtar kelime girin (Hedefler)")
            return
        accounts = self._get_accounts()
        if not accounts:
            messagebox.showwarning("Eksik", "Token'li hesap yukleyin")
            return
        email, _pwd, token = accounts[0]
        if not token:
            messagebox.showwarning("Eksik", "Ilk hesapta token yok")
            return
        headless = bool(self.sw_headless.get())
        max_pages = max(1, int(self.slider_pages.get()))

        label = "Fallback: kart tikla" if mode == "card_click" else "Fallback: URL goto"
        self._tools_running = True
        STATE.reset_stop()
        self.lbl_stats.configure(text=label)
        self.lbl_tools_status.configure(text=label)
        self.lbl_fallback_result.configure(text="Sonuc: calisiyor...", text_color=MUTED)
        self.progress.start()
        LOG_BUS.clear()
        LOG_BUS.emit("INFO", 0, f"{label} — {mask_email(email)}")

        def worker() -> None:
            try:
                result = asyncio.run(
                    run_fallback_test(
                        mode=mode,  # type: ignore[arg-type]
                        product_url=url,
                        keyword=keyword,
                        email=email,
                        token=token,
                        headless=headless,
                        max_pages=min(max_pages, 30),
                    )
                )
            except Exception as exc:
                LOG_BUS.emit("ERROR", 0, f"Fallback test hatasi: {exc}")
                from core.fallback_test import FallbackTestResult

                result = FallbackTestResult(False, mode, error=str(exc))  # type: ignore[arg-type]
            finally:
                self.after(0, lambda r=result: self._on_fallback_done(r))

        threading.Thread(target=worker, daemon=True).start()

    def _on_fallback_done(self, result) -> None:
        self._tools_running = False
        self.progress.stop()
        if result.ok:
            self.lbl_fallback_result.configure(text=f"Sonuc: {result.summary()}", text_color=OK)
            self.lbl_stats.configure(text="Fallback test OK")
        else:
            msg = result.error or "Basarisiz"
            self.lbl_fallback_result.configure(
                text=f"Sonuc: {msg} ({result.mode})",
                text_color=FAIL,
            )
            self.lbl_stats.configure(text="Fallback test basarisiz")

    def _on_tool_done(self, action: str, ok: bool) -> None:
        self._tools_running = False
        self.progress.stop()
        labels_ok = {
            "question": "Soru gonderildi",
            "favorite": "Favoriye eklendi",
            "cart": "Sepete eklendi",
            "store_follow": "Magaza takip edildi",
        }
        labels_fail = {
            "question": "Soru basarisiz",
            "favorite": "Favorileme basarisiz",
            "cart": "Sepete ekleme basarisiz",
            "store_follow": "Magaza takip basarisiz",
        }
        msg = labels_ok[action] if ok else labels_fail[action]
        self.lbl_tools_status.configure(text=msg)
        self.lbl_stats.configure(text=msg)

    def _toggle_batch_question(self) -> None:
        enabled = bool(self.chk_batch_question.get())
        self.ent_batch_question.configure(state="normal" if enabled else "disabled")

    def _load_batch_accounts(self, *, from_button: bool = False) -> None:
        if from_button:
            path_str = filedialog.askopenfilename(
                title="Hesap listesi",
                filetypes=[("Text", "*.txt"), ("All", "*.*")],
            )
            if not path_str:
                return
            path = Path(path_str)
        else:
            path = Path(__file__).parent / "hesaplar.txt"
        accs = load_accounts_full(path)
        self._batch_accounts = accs
        if accs:
            token_count = sum(1 for _e, _p, tok in accs if tok)
            extra = f" ({token_count} tokenli)" if token_count else ""
            self.lbl_batch_count.configure(text=f"{len(accs)} hesap yuklendi{extra}", text_color=OK)
        else:
            self.lbl_batch_count.configure(text="Dosya bos veya hesap bulunamadi", text_color=MUTED)

    def _get_batch_actions(self) -> list[str]:
        actions: list[str] = []
        if self.chk_batch_hit.get():
            actions.append("hit")
        if self.chk_batch_favorite.get():
            actions.append("favorite")
        if self.chk_batch_cart.get():
            actions.append("cart")
        if self.chk_batch_question.get():
            actions.append("question")
        if self.chk_batch_store_follow.get():
            actions.append("store_follow")
        return actions

    def _reset_batch_counters(self) -> None:
        self._batch_live_counts = {"hit": 0, "favorite": 0, "cart": 0, "store_follow": 0}
        self._batch_seen_events = set()
        for lbl, text in (
            (self.lbl_batch_counter_hit, "Hit 0"),
            (self.lbl_batch_counter_fav, "Fav 0"),
            (self.lbl_batch_counter_cart, "Sepet 0"),
            (self.lbl_batch_counter_store, "Mag 0"),
        ):
            lbl.configure(text=text, text_color=SUBTLE)

    def _refresh_batch_counters(self, results: list[dict] | None = None) -> None:
        if results is not None:
            counts = {
                "hit": sum(1 for r in results if r.get("results", {}).get("hit")),
                "favorite": sum(1 for r in results if r.get("results", {}).get("favorite")),
                "cart": sum(1 for r in results if r.get("results", {}).get("cart")),
                "store_follow": sum(1 for r in results if r.get("results", {}).get("store_follow")),
            }
            self._batch_live_counts = counts
        else:
            entries = LOG_BUS.snapshot(500)
            markers = {
                "hit": "Hit tamamlandi",
                "favorite": "Favoriye eklendi",
                "cart": "Sepete eklendi",
                "store_follow": "Magaza takip edildi",
            }
            for e in entries:
                for action, marker in markers.items():
                    if marker not in e.message:
                        continue
                    event_key = (e.bot_id, e.ts, e.message)
                    if event_key in self._batch_seen_events:
                        continue
                    self._batch_seen_events.add(event_key)
                    self._batch_live_counts[action] += 1
            counts = dict(self._batch_live_counts)

        self.lbl_batch_counter_hit.configure(text=f"Hit {counts['hit']}", text_color=OK if counts["hit"] else SUBTLE)
        self.lbl_batch_counter_fav.configure(text=f"Fav {counts['favorite']}", text_color=OK if counts["favorite"] else SUBTLE)
        self.lbl_batch_counter_cart.configure(text=f"Sepet {counts['cart']}", text_color=OK if counts["cart"] else SUBTLE)
        self.lbl_batch_counter_store.configure(text=f"Mag {counts['store_follow']}", text_color=OK if counts["store_follow"] else SUBTLE)

    def _start_batch_action(self) -> None:
        if self._running or self._tools_running or self._batch_running:
            messagebox.showwarning("Mesgul", "Baska bir islem calisiyor, bekleyin.")
            return

        actions = self._get_batch_actions()
        if not actions:
            messagebox.showwarning("Eksik", "En az bir aksiyon secin (Favori/Sepet/Soru/Magaza)")
            return

        product_actions = [a for a in actions if a != "store_follow"]
        store_actions = [a for a in actions if a == "store_follow"]
        product_url = self.ent_tool_url.get().strip()
        store_url = self.ent_store_url.get().strip()
        if product_actions and not product_url:
            messagebox.showwarning("Eksik", "Favori/Sepet/Soru icin Urun linki girin")
            return
        if store_actions and not store_url:
            messagebox.showwarning("Eksik", "Magaza Takip icin Magaza linki girin")
            return

        question_text = self.ent_batch_question.get().strip()
        if "question" in actions and not question_text:
            messagebox.showwarning("Eksik", "Soru metnini yazin")
            return

        if not self._batch_accounts:
            self._load_batch_accounts()
        token_accounts = [(e, p, t) for e, p, t in self._batch_accounts if t]
        if not token_accounts:
            messagebox.showwarning("Eksik", "Token'li hesap bulunamadi.\nFormat: email:sifre:token veya email:token")
            return
        skipped_no_token = len(self._batch_accounts) - len(token_accounts)

        try:
            parallel = max(1, min(30, int(self.ent_batch_parallel.get())))
        except ValueError:
            parallel = 10

        try:
            batch_limit = max(1, min(5000, int(self.ent_batch_limit.get())))
        except ValueError:
            batch_limit = 500

        turbo = bool(self.chk_batch_turbo.get())

        headless = bool(self.sw_headless.get())
        accounts_payload = list(token_accounts)
        total = min(batch_limit, len(accounts_payload))

        self._batch_running = True
        STATE.reset_stop()
        self.btn_batch_start.configure(state="disabled")
        self.btn_batch_stop.configure(state="normal")
        self.lbl_batch_status.configure(text=f"Calisiyor... 0/{total} hesap", text_color=SUBTLE)
        self._reset_batch_counters()
        LOG_BUS.clear()
        LOG_BUS.emit(
            "INFO", 0,
            f"Toplu hesap aksiyonu basladi: {len(token_accounts)} tokenli hesap"
            + (f" ({skipped_no_token} tokensiz atlandi)" if skipped_no_token else "")
            + f", limit {batch_limit}, {parallel} paralel"
            + (", TURBO" if turbo else "")
            + f", aksiyonlar: {', '.join(actions)}",
        )

        def work() -> None:
            try:
                run_url = product_url if product_actions else store_url
                results = asyncio.run(
                    run_batch_accounts(
                        run_url, accounts_payload, actions,
                        store_url=store_url,
                        question_text=question_text, headless=headless,
                        speed=1.0, parallel=parallel, turbo=turbo,
                        batch_limit=batch_limit,
                    )
                )
            except Exception as exc:
                LOG_BUS.emit("ERROR", 0, f"Toplu islem hatasi: {exc}")
                results = []
            finally:
                self.after(0, lambda: self._on_batch_done(results, actions, total))

        self._batch_worker = threading.Thread(target=work, daemon=True)
        self._batch_worker.start()

    def _stop_batch_action(self) -> None:
        if not self._batch_running:
            return
        STATE.request_stop()
        self.lbl_batch_status.configure(text="Durduruluyor...")
        LOG_BUS.emit("WARNING", 0, ">>> DUR <<<")

    def _on_batch_done(self, results: list[dict], actions: list[str], total: int) -> None:
        self._batch_running = False
        self.btn_batch_start.configure(state="normal")
        self.btn_batch_stop.configure(state="disabled")
        if STATE.is_stopped():
            self._refresh_batch_counters(results)
            self.lbl_batch_status.configure(text=f"Durduruldu ({len(results)}/{total} hesap islendi)", text_color=WARN)
            return

        labels = {
            "hit": "Hit",
            "favorite": "Favori",
            "cart": "Sepet",
            "question": "Soru",
            "store_follow": "Magaza",
        }
        per_action_ok = {a: 0 for a in actions}
        for r in results:
            for a, ok in r.get("results", {}).items():
                if ok and a in per_action_ok:
                    per_action_ok[a] += 1

        self._refresh_batch_counters(results)
        parts = [f"{labels.get(a, a)}: {per_action_ok[a]}/{total} basarili" for a in actions]
        summary = f"{len(results)}/{total} hesap tamamlandi, " + ", ".join(parts)
        self.lbl_batch_status.configure(text=summary, text_color=OK)
        LOG_BUS.emit("SUCCESS", 0, summary)

    def _ensure_log_tags(self) -> None:
        if self._log_tags_ready:
            return
        for widget in (self.txt_log, self.txt_log_acc, self.txt_log_tools):
            try:
                widget._textbox.tag_configure("hit_ok", foreground=HIT_LOG)
            except Exception:
                pass
        self._log_tags_ready = True

    @staticmethod
    def _is_hit_success_message(message: str) -> bool:
        m = message.lower()
        return (
            "hit sayildi ok" in m
            or "hit ok" in m
            or "hedef urune hit ok" in m
            or "hit tamamlandi" in m
        )

    @staticmethod
    def _format_rank_pos(n: int | None) -> str:
        if n is None:
            return "—"
        if n <= 0:
            return "yok"
        return f"{n}. sira"

    def _ingest_sira_message(self, msg: str) -> None:
        if msg.startswith("SIRA|"):
            parts = msg.split("|")
            if len(parts) < 5:
                return
            phase, kw, rank_s, found_s = parts[1], parts[2], parts[3], parts[4]
            try:
                rank = int(rank_s)
            except ValueError:
                rank = 0
            found = found_s == "1"
            if kw:
                self._rank_live_kw = kw
            if phase == "initial":
                self._rank_live_initial = rank if found and rank > 0 else -1
            elif phase == "live" and found and rank > 0:
                self._rank_live_current = rank
            self._update_stream_rank_bar()
            return
        if "Baslangic sirasi:" in msg and "~" in msg:
            try:
                frag = msg.split("~", 1)[1].strip()
                num = int(frag.split(".", 1)[0].strip())
                if num > 0:
                    self._rank_live_initial = num
                    self._update_stream_rank_bar()
            except (ValueError, IndexError):
                pass
        elif "Anlik sira:" in msg and "~" in msg:
            try:
                frag = msg.split("~", 1)[1].strip()
                num = int(frag.split(".", 1)[0].strip())
                if num > 0:
                    self._rank_live_current = num
                    self._update_stream_rank_bar()
            except (ValueError, IndexError):
                pass

    def _update_stream_rank_bar(self) -> None:
        if not hasattr(self, "lbl_stream_rank"):
            return
        init = self._format_rank_pos(
            None if self._rank_live_initial is None else (
                None if self._rank_live_initial == -1 else self._rank_live_initial
            )
        )
        if self._rank_live_initial == -1:
            init = "siralamada yok"
        live = self._format_rank_pos(self._rank_live_current)
        kw = self._rank_live_kw or "kelime"
        ok = int(self.lbl_hit_ok.cget("text") or "0")
        if self._running:
            if ok > 0:
                durum = f"HIT AKTIF ({ok} OK)"
                color = OK
            else:
                durum = "BASLIYOR (sira taranıyor olabilir)"
                color = GOLD
        else:
            durum = "Hazir"
            color = GOLD
        self.lbl_stream_rank.configure(
            text=f'"{kw}" · Baslangic: {init} · Anlik: {live} · {durum}',
            text_color=color,
        )

    def _render_log_entries(self, entries) -> None:
        self._ensure_log_tags()
        seen: set[int] = set()
        for widget in (self.txt_log, self.txt_log_acc, self.txt_log_tools):
            wid = id(widget)
            if wid in seen:
                continue
            seen.add(wid)
            widget.configure(state="normal")
            tb = widget._textbox
            tb.delete("1.0", "end")
            for e in entries:
                if e.message.startswith("SIRA|"):
                    continue
                line = f"[{e.ts}] {e.message}\n"
                if self._is_hit_success_message(e.message):
                    tb.insert("end", line, "hit_ok")
                else:
                    tb.insert("end", line)
            tb.see("end")
            widget.configure(state="disabled")

    def _poll_logs(self) -> None:
        entries = LOG_BUS.snapshot(500)
        if len(entries) > self._last_log_count:
            for e in entries[self._last_log_count :]:
                self._ingest_sira_message(e.message)
            self._last_log_count = len(entries)
        elif len(entries) < self._last_log_count:
            self._last_log_count = 0
        if self._running:
            self._refresh_hit_counter()
            self._update_stream_rank_bar()
            if entries:
                last = entries[-1].message
                if "Dalga " in last and "baslatiliyor" in last:
                    self.lbl_stats.configure(text="Hit atiyor (dalga)")
                elif "ERR_NAME_NOT_RESOLVED" in last or "DNS/internet" in last:
                    self.lbl_stats.configure(
                        text="DNS/Internet hatasi — Trendyol acilmiyor (paralel dusur)",
                        text_color=FAIL,
                    )
                elif "HIT SAYILDI OK" in last or "Hedef urune hit OK" in last:
                    self.lbl_stats.configure(text="Hit atiyor — son oturum sayildi (OK)")
                elif "Siralama on kontrolu" in last or "Atlandi — siralamada yok" in last:
                    self.lbl_stats.configure(
                        text="Sira taranıyor — hit henuz baslamadi (Sira atla ile aninda)",
                    )
        if self._batch_running:
            self._refresh_batch_counters()
        if entries:
            self._render_log_entries(entries[-60:])
        self.after(400, self._poll_logs)


def main() -> None:
    app = TrendyolHitApp()
    app.mainloop()


if __name__ == "__main__":
    main()
