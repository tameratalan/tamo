#!/usr/bin/env python3
"""10 cm × 10 cm Vichy Laboratoires güvenlik etiketi — termal S/B."""

from __future__ import annotations

from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

SIZE_MM = 100
DPI = 600
PX = int(round(SIZE_MM / 25.4 * DPI))
THERMAL_DPI = 203
THERMAL_PX = int(round(SIZE_MM / 25.4 * THERMAL_DPI))
PT_PAGE = SIZE_MM / 25.4 * 72

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "not_ornekleri"
SLUG = "vichy_security"

BLACK = 0
PAPER = 255
AVENIR = "/System/Library/Fonts/Avenir Next.ttc"
DIDOT = "/System/Library/Fonts/Supplemental/Didot.ttc"


def font(path: str, size: int, index: int = 0) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size, index=index)


def draw_border(draw: ImageDraw.ImageDraw, w: int) -> None:
    m1, m2 = int(w * 0.038), int(w * 0.048)
    thick = max(4, w // 380)
    thin = max(2, w // 650)
    radius = int(w * 0.018)
    draw.rounded_rectangle((m1, m1, w - m1, w - m1), radius=radius, outline=BLACK, width=thick)
    draw.rounded_rectangle((m2, m2, w - m2, w - m2), radius=max(2, radius - 8), outline=BLACK, width=thin)


def draw_spaced(draw: ImageDraw.ImageDraw, y: int, text: str, fnt: ImageFont.FreeTypeFont, tracking: float) -> tuple[float, float, float]:
    widths = [draw.textlength(ch, font=fnt) for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    x = (PX - total) / 2
    for ch, w in zip(text, widths):
        draw.text((x, y), ch, font=fnt, fill=BLACK)
        x += w + tracking
    return (PX - total) / 2, total, y


def compose() -> Image.Image:
    canvas = Image.new("L", (PX, PX), PAPER)
    draw = ImageDraw.Draw(canvas)
    draw_border(draw, PX)

    f_brand = font(DIDOT, int(PX * 0.118), 2)  # Bold
    f_sub = font(AVENIR, int(PX * 0.036), 0)  # Bold
    f_tm = font(AVENIR, int(PX * 0.022), 0)
    f_sec = font(AVENIR, int(PX * 0.028), 0)

    brand = "VICHY"
    sub = "LABORATOIRES"
    tm = "®"

    brand_w = draw.textlength(brand, font=f_brand)
    y_brand = int(PX * 0.30)
    draw.text(((PX - brand_w) / 2, y_brand), brand, font=f_brand, fill=BLACK)

    tracking = PX * 0.008
    y_sub = y_brand + int(PX * 0.145)
    x0, sub_w, _ = draw_spaced(draw, y_sub, sub, f_sub, tracking)
    draw.text((x0 + sub_w + PX * 0.006, y_sub - PX * 0.010), tm, font=f_tm, fill=BLACK)

    # SECURITY LABEL — alt bölüm
    y_sec = int(PX * 0.78)
    sec = "SECURITY LABEL"
    sec_w = draw.textlength(sec, font=f_sec)
    gap = int(PX * 0.028)
    line_w = int(PX * 0.18)
    line_y = y_sec + int(PX * 0.018)
    cx = PX / 2
    draw.text(((PX - sec_w) / 2, y_sec), sec, font=f_sec, fill=BLACK)
    draw.line((cx - sec_w / 2 - gap - line_w, line_y, cx - sec_w / 2 - gap, line_y), fill=BLACK, width=max(3, PX // 700))
    draw.line((cx + sec_w / 2 + gap, line_y, cx + sec_w / 2 + gap + line_w, line_y), fill=BLACK, width=max(3, PX // 700))
    return canvas


def save(img: Image.Image) -> None:
    OUT_DIR.mkdir(exist_ok=True)
    png = OUT_DIR / f"{SLUG}.png"
    pdf = OUT_DIR / f"{SLUG}.pdf"
    rgb = img.convert("RGB")
    rgb.save(png, "PNG", dpi=(DPI, DPI))

    one = fitz.open()
    page = one.new_page(width=PT_PAGE, height=PT_PAGE)
    page.insert_image(fitz.Rect(0, 0, PT_PAGE, PT_PAGE), filename=str(png))
    one.set_metadata({"title": "Vichy Laboratoires Security Label", "creator": "vichy_security_10x10.py"})
    one.save(pdf, deflate=True)
    one.close()

    thermal_master = img
    thermal_master.save(OUT_DIR / f"{SLUG}_net_600dpi.png", "PNG", dpi=(DPI, DPI))
    thermal = thermal_master.resize((THERMAL_PX, THERMAL_PX), Image.Resampling.LANCZOS)
    thermal = thermal.filter(ImageFilter.UnsharpMask(radius=0.8, percent=180, threshold=2))
    thermal = thermal.point(lambda p: 0 if p < 220 else 255, mode="1")
    thermal.save(OUT_DIR / f"{SLUG}_zebra_203dpi.png", "PNG", dpi=(THERMAL_DPI, THERMAL_DPI))

    zpl_bits = ImageOps.invert(thermal.convert("L")).convert("1")
    graphic = zpl_bits.tobytes()
    bytes_per_row = (THERMAL_PX + 7) // 8
    zpl = (
        f"^XA\n^PW{THERMAL_PX}\n^LL{THERMAL_PX}\n^LH0,0\n^PR2\n^SD30\n"
        f"^FO0,0^GFA,{len(graphic)},{len(graphic)},{bytes_per_row},"
        f"{graphic.hex().upper()}^FS\n^PQ1\n^XZ\n"
    )
    (OUT_DIR / f"{SLUG}_zebra.zpl").write_text(zpl, encoding="ascii")
    print(f"{SLUG}  {img.size[0]}x{img.size[1]} px")


def main() -> None:
    img = compose()
    save(img)


if __name__ == "__main__":
    main()
