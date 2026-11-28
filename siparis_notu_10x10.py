#!/usr/bin/env python3
"""10 cm × 10 cm müşteri not kartı — termal (S/B) + marka filigranı."""

from __future__ import annotations

from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

SIZE_MM = 100  # 10 cm
DPI = 600
PX = int(round(SIZE_MM / 25.4 * DPI))
THERMAL_DPI = 203
THERMAL_PX = int(round(SIZE_MM / 25.4 * THERMAL_DPI))
PT_PAGE = SIZE_MM / 25.4 * 72

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "not_ornekleri"

# Müşteriye değişikliği nazikçe açıklayan, kısa ve samimi özür notları.
NOTES = [
    {
        "slug": "01_ozur_notu",
        "brand": "L'ORÉAL",
        "sub": "PROFESSIONNEL  PARIS",
        "watermark_sub": "PROFESSIONNEL PARIS",
        "title": "Küçük bir özür notu",
        "paras": [
            "Sevgili müşterimiz,",
            "Siparişinizde bulunan 500 ml ürünün temininde yaşanan kısa süreli aksaklık nedeniyle sizi daha fazla bekletmek istemedik.",
            "Bu nedenle aynı ürünün orijinal 300 ml boyundan iki adet gönderdik.",
            "Yaşanan değişiklik için içtenlikle özür dileriz.",
        ],
        "badge": "%100 ORİJİNAL ÜRÜN",
        "closing": "Anlayışınız ve güveniniz için teşekkür ederiz.",
    },
    {
        "slug": "02_anlayisiniz_icin",
        "brand": "L'ORÉAL",
        "sub": "PROFESSIONNEL  PARIS",
        "watermark_sub": "PROFESSIONNEL PARIS",
        "title": "Anlayışınız için teşekkür ederiz",
        "paras": [
            "Değerli müşterimiz,",
            "Sipariş verdiğiniz 500 ml ürünün stoklarımızda geçici olarak tükenmesi nedeniyle, sizi bekletmemek adına aynı ürünün 300 ml boyundan iki adet gönderdik.",
            "Ürünlerinizin tamamı orijinaldir.",
            "Bu değişiklik için özür diler, anlayışınıza sığınırız.",
        ],
        "badge": "%100 ORİJİNAL ÜRÜN",
        "closing": "Bizi tercih ettiğiniz için çok teşekkür ederiz.",
    },
    {
        "slug": "03_sevgili_musterimiz",
        "brand": "L'ORÉAL",
        "sub": "PROFESSIONNEL  PARIS",
        "watermark_sub": "PROFESSIONNEL PARIS",
        "title": "Sevgili müşterimiz",
        "paras": [
            "Siparişinizdeki 500 ml ürünün tedariğinde yaşanan aksaklık için özür dileriz.",
            "Sizi bekletmemek ve mağdur etmemek adına aynı ürünün orijinal 300 ml boyundan iki adet gönderdik.",
            "Umarız bu küçük değişikliği anlayışla karşılarsınız.",
        ],
        "badge": "%100 ORİJİNAL ÜRÜN",
        "closing": "Ürünlerinizi güzel günlerde kullanmanız dileğiyle.",
    },
    {
        "slug": "04_sudocrem_ozur",
        "brand": "SUDOCREM",
        "sub": "ORIGINAL  PRODUCT",
        "watermark_sub": "ORIGINAL PRODUCT",
        "title": "Küçük bir özür notu",
        "paras": [
            "Sevgili müşterimiz,",
            "Siparişinizde bulunan 400 gr ürünün temininde yaşanan kısa süreli aksaklık nedeniyle sizi daha fazla bekletmek istemedik.",
            "Bu nedenle aynı ürünün 250 gr boyundan iki adet gönderdik.",
            "Yaşanan değişiklik için içtenlikle özür dileriz.",
        ],
        "badge": "",
        "closing": "Mağazamıza vereceğiniz 5 yıldız, size daha iyi hizmet verebilmemiz için çok önemlidir.",
    },
    {
        "slug": "05_kerastase_ozur",
        "brand": "KÉRASTASE",
        "sub": "PARIS",
        "watermark_sub": "PARIS",
        "title": "Küçük bir özür notu",
        "paras": [
            "Sevgili müşterimiz,",
            "Kasım kampanyaları nedeniyle siparişinizdeki 250 ml ürünün temininde kısa süreli bir aksaklık yaşandı.",
            "Sizi bekletmemek adına aynı ürünün orijinal 1000 ml boyunu gönderdik.",
            "Yaşanan değişiklik için içtenlikle özür dileriz.",
        ],
        "badge": "%100 ORİJİNAL ÜRÜN",
        "closing": "Anlayışınız ve güveniniz için teşekkür ederiz.",
    },
    {
        "slug": "06_new_fawor_yorum",
        "brand": "NEW FAWOR",
        "sub": "PURPLE  SHAMPOO",
        "watermark_sub": "PURPLE SHAMPOO",
        "title": "Küçük bir ricamız var",
        "paras": [
            "Sevgili müşterimiz,",
            "New Fawor mor şampuanınızı özenle hazırladık; keyifle kullanmanız dileğiyle.",
            "Kısa bir yorumunuz, size daha güzel hizmet verebilmemiz için bize çok yardımcı olur.",
        ],
        "badge": "",
        "closing": "Desteğiniz ve güveniniz için teşekkür ederiz.",
    },
]

# Thermal: solid black text, light gray watermark (printer dithers it).
BLACK = 0
RULE = 40
WATER = 228  # ekranda silik; termal biraz koyulaştırır
PAPER = 255

DIDOT = "/System/Library/Fonts/Supplemental/Didot.ttc"
ATHELAS = "/System/Library/Fonts/Supplemental/Athelas.ttc"
AVENIR = "/System/Library/Fonts/Avenir Next.ttc"


def font(path: str, size: int, index: int = 0) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size, index=index)


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        trial = w if not cur else f"{cur} {w}"
        if draw.textlength(trial, font=fnt) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def draw_heart(draw: ImageDraw.ImageDraw, cx: float, cy: float, s: float, fill: int) -> None:
    r = s * 0.28
    draw.ellipse((cx - s * 0.42 - r, cy - r * 0.35, cx - s * 0.42 + r, cy - r * 0.35 + 2 * r), fill=fill)
    draw.ellipse((cx + s * 0.42 - r, cy - r * 0.35, cx + s * 0.42 + r, cy - r * 0.35 + 2 * r), fill=fill)
    draw.polygon(
        [
            (cx - s * 0.70, cy + r * 0.35),
            (cx, cy + s * 0.95),
            (cx + s * 0.70, cy + r * 0.35),
        ],
        fill=fill,
    )


def draw_blossom(draw: ImageDraw.ImageDraw, cx: float, cy: float, s: float, fill: int) -> None:
    for dx, dy in ((0, -1), (0.95, -0.3), (0.6, 0.8), (-0.6, 0.8), (-0.95, -0.3)):
        px, py = cx + dx * s * 0.55, cy + dy * s * 0.55
        draw.ellipse((px - s * 0.38, py - s * 0.38, px + s * 0.38, py + s * 0.38), outline=fill, width=max(2, PX // 900))
    draw.ellipse((cx - s * 0.22, cy - s * 0.22, cx + s * 0.22, cy + s * 0.22), fill=fill)


def draw_border(draw: ImageDraw.ImageDraw, w: int) -> None:
    m1, m2 = int(w * 0.038), int(w * 0.048)
    thick = max(3, w // 420)
    thin = max(2, w // 700)
    draw.rectangle((m1, m1, w - m1, w - m1), outline=BLACK, width=thick)
    draw.rectangle((m2, m2, w - m2, w - m2), outline=BLACK, width=thin)
    # Köşe işaretleri
    arm = int(w * 0.028)
    for x0, y0, dx, dy in (
        (m2, m2, 1, 1),
        (w - m2, m2, -1, 1),
        (m2, w - m2, 1, -1),
        (w - m2, w - m2, -1, -1),
    ):
        draw.line((x0, y0, x0 + dx * arm, y0), fill=BLACK, width=thin)
        draw.line((x0, y0, x0, y0 + dy * arm), fill=BLACK, width=thin)


def draw_watermark(base: Image.Image, brand: str, sub: str) -> None:
    """Diagonal stacked wordmark, faint gray, under the note text."""
    layer = Image.new("L", base.size, PAPER)
    d = ImageDraw.Draw(layer)

    f_brand = font(DIDOT, int(PX * 0.12), 0)
    try:
        f_sub = font(AVENIR, int(PX * 0.036), 7)  # Regular
    except OSError:
        f_sub = font("/System/Library/Fonts/Supplemental/Arial.ttf", int(PX * 0.036), 0)

    def spaced_width(text: str, fnt: ImageFont.FreeTypeFont, tracking: float) -> float:
        return sum(d.textlength(ch, font=fnt) + tracking for ch in text) - tracking

    def draw_spaced(td: ImageDraw.ImageDraw, xy, text: str, fnt, fill: int, tracking: float) -> None:
        x, y = xy
        for ch in text:
            td.text((x, y), ch, font=fnt, fill=fill)
            x += d.textlength(ch, font=fnt) + tracking

    tracking = PX * 0.006
    bw = d.textlength(brand, font=f_brand)
    sw = spaced_width(sub, f_sub, tracking)
    gap = int(PX * 0.014)
    line_w = max(int(sw * 0.98), 1)
    tile_w = int(max(bw, sw) + PX * 0.06)
    tile_h = int(PX * 0.20)
    tile = Image.new("L", (tile_w, tile_h), PAPER)
    td = ImageDraw.Draw(tile)
    y = int(PX * 0.008)
    td.text(((tile_w - bw) / 2, y), brand, font=f_brand, fill=WATER)
    y2 = y + int(PX * 0.118)
    lx0 = (tile_w - line_w) / 2
    td.line((lx0, y2, lx0 + line_w, y2), fill=WATER, width=max(2, PX // 900))
    y3 = y2 + gap
    draw_spaced(td, ((tile_w - sw) / 2, y3), sub, f_sub, WATER, tracking)

    rotated = tile.rotate(32, expand=True, fillcolor=PAPER, resample=Image.Resampling.BICUBIC)
    rx, ry = rotated.size
    ox = (PX - rx) // 2
    oy = (PX - ry) // 2 + int(PX * 0.02)
    base.paste(rotated, (ox, oy))


def draw_wordmark(draw: ImageDraw.ImageDraw, y: int, brand: str, sub: str) -> int:
    """Üstte okunur marka yazısı. Termalde gri kaybolmasın diye siyah."""
    f_brand = font(DIDOT, int(PX * 0.064), 2)  # Bold
    try:
        f_sub = font(AVENIR, int(PX * 0.021), 0)  # Bold
    except OSError:
        f_sub = font(AVENIR, int(PX * 0.021), 0)
    bw = draw.textlength(brand, font=f_brand)
    draw.text(((PX - bw) / 2, y), brand, font=f_brand, fill=BLACK)
    y += int(PX * 0.070)
    tracking = PX * 0.0045
    sw = sum(draw.textlength(ch, font=f_sub) + tracking for ch in sub) - tracking
    x = (PX - sw) / 2
    for ch in sub:
        draw.text((x, y), ch, font=f_sub, fill=BLACK)
        x += draw.textlength(ch, font=f_sub) + tracking
    return y + int(PX * 0.036)


def compose(note: dict, *, watermark: bool = True) -> Image.Image:
    canvas = Image.new("L", (PX, PX), PAPER)
    brand = note.get("brand", "L'ORÉAL")
    sub = note.get("sub", "PROFESSIONNEL  PARIS")
    watermark_sub = note.get("watermark_sub", sub.replace("  ", " "))
    if watermark:
        draw_watermark(canvas, brand, watermark_sub)
    draw = ImageDraw.Draw(canvas)
    draw_border(draw, PX)

    title_f = font(DIDOT, int(PX * 0.048), 2)  # Bold
    body_f = font(ATHELAS, int(PX * 0.032), 3)  # Bold
    italic_f = font(ATHELAS, int(PX * 0.031), 2)  # Bold Italic
    badge_f = font(AVENIR, int(PX * 0.019), 0)  # Bold

    margin = int(PX * 0.08)
    max_w = PX - 2 * margin
    y = draw_wordmark(draw, int(PX * 0.078), brand, sub)
    y += int(PX * 0.014)

    rule_w = int(PX * 0.18)
    cx = PX / 2
    draw.line((cx - rule_w / 2, y, cx - 12, y), fill=RULE, width=max(2, PX // 700))
    draw.line((cx + 12, y, cx + rule_w / 2, y), fill=RULE, width=max(2, PX // 700))
    draw.ellipse((cx - 3, y - 3, cx + 3, y + 3), fill=BLACK)
    y += int(PX * 0.028)

    title = note["title"]
    tw = draw.textlength(title, font=title_f)
    heart_s = PX * 0.018
    gap = PX * 0.014
    total = heart_s * 1.6 + gap + tw
    x0 = (PX - total) / 2
    draw_heart(draw, x0 + heart_s * 0.8, y + PX * 0.016, heart_s, BLACK)
    draw.text((x0 + heart_s * 1.6 + gap, y), title, font=title_f, fill=BLACK)
    y += int(PX * 0.090)

    line_h = int(PX * 0.047)
    para_gap = int(PX * 0.020)
    for para in note["paras"]:
        for line in wrap(draw, para, body_f, max_w):
            lw = draw.textlength(line, font=body_f)
            draw.text(((PX - lw) / 2, y), line, font=body_f, fill=BLACK)
            y += line_h
        y += para_gap

    y += int(PX * 0.006)
    badge = note.get("badge") or ""
    if badge:
        try:
            bf = badge_f
            _ = draw.textlength(badge, font=bf)
        except OSError:
            bf = font(AVENIR, int(PX * 0.016), 0)
        pad_x, pad_y = int(PX * 0.022), int(PX * 0.010)
        bw = draw.textlength(badge, font=bf)
        bh = int(PX * 0.022)
        box = ((PX - bw) / 2 - pad_x, y, (PX + bw) / 2 + pad_x, y + bh + pad_y * 2)
        draw.rounded_rectangle(box, radius=int(PX * 0.008), outline=BLACK, width=max(2, PX // 700))
        draw.text(((PX - bw) / 2, y + pad_y), badge, font=bf, fill=BLACK)
        y = int(box[3]) + int(PX * 0.028)

    closing = note["closing"]
    for line in wrap(draw, closing, italic_f, max_w):
        lw = draw.textlength(line, font=italic_f)
        draw.text(((PX - lw) / 2, y), line, font=italic_f, fill=BLACK)
        y += int(PX * 0.038)

    draw_blossom(draw, PX / 2, min(y + PX * 0.012, PX * 0.915), PX * 0.016, BLACK)
    return canvas


def save_note(note: dict, doc: fitz.Document) -> None:
    img = compose(note)
    png = OUT_DIR / f"{note['slug']}.png"
    pdf = OUT_DIR / f"{note['slug']}.pdf"
    rgb = img.convert("RGB")
    rgb.save(png, "PNG", dpi=(DPI, DPI))

    page_pt = fitz.Rect(0, 0, PT_PAGE, PT_PAGE)
    one = fitz.open()
    page = one.new_page(width=PT_PAGE, height=PT_PAGE)
    page.insert_image(page_pt, filename=str(png))
    one.set_metadata({"title": note["title"], "creator": "siparis_notu_10x10.py"})
    one.save(pdf, deflate=True)
    one.close()

    # Zebra ZD220 için sürücüsüz, doğal 203 DPI çıktı. Gri ton/kenar yumuşatma
    # kullanılmaz; ZPL'de siyah pikseller 1 biti olduğundan görüntü ters çevrilir.
    thermal_master = compose(note, watermark=False)
    thermal_master.save(
        OUT_DIR / f"{note['slug']}_net_600dpi.png",
        "PNG",
        dpi=(DPI, DPI),
    )
    thermal = thermal_master.resize(
        (THERMAL_PX, THERMAL_PX), Image.Resampling.LANCZOS
    )
    # 203 DPI'da ince seriflerin ve Türkçe karakterlerin kaybolmasını önle.
    # Keskinleştirme kenarları belirginleştirir; yükseltilmiş eşik açık gri
    # kenar piksellerini korurken harflerin birbirine dolmasını engeller.
    thermal = thermal.filter(ImageFilter.UnsharpMask(radius=0.8, percent=180, threshold=2))
    thermal = thermal.point(lambda p: 0 if p < 220 else 255, mode="1")
    thermal_png = OUT_DIR / f"{note['slug']}_zebra_203dpi.png"
    thermal.save(thermal_png, "PNG", dpi=(THERMAL_DPI, THERMAL_DPI))

    zpl_bits = ImageOps.invert(thermal.convert("L")).convert("1")
    graphic = zpl_bits.tobytes()
    bytes_per_row = (THERMAL_PX + 7) // 8
    zpl = (
        f"^XA\n^PW{THERMAL_PX}\n^LL{THERMAL_PX}\n^LH0,0\n^PR2\n^SD30\n"
        f"^FO0,0^GFA,{len(graphic)},{len(graphic)},{bytes_per_row},"
        f"{graphic.hex().upper()}^FS\n^PQ1\n^XZ\n"
    )
    (OUT_DIR / f"{note['slug']}_zebra.zpl").write_text(zpl, encoding="ascii")

    sheet = doc.new_page(width=PT_PAGE, height=PT_PAGE)
    sheet.insert_image(page_pt, filename=str(png))
    print(f"{note['slug']}  {img.size[0]}x{img.size[1]} px")


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    doc = fitz.open()
    for note in NOTES:
        save_note(note, doc)
    combined = OUT_DIR / "hepsi_10x10.pdf"
    doc.set_metadata({"title": "L'Oréal Professionnel not örnekleri 10x10", "creator": "siparis_notu_10x10.py"})
    doc.save(combined, deflate=True)
    doc.close()
    print(f"PDF {combined}  {len(NOTES)} sayfa, her biri {SIZE_MM} mm kare")


if __name__ == "__main__":
    main()
