#!/usr/bin/env python3
"""Photo-to-scan: crop paper, deskew, whiten, export A4 PDFs."""

from __future__ import annotations

from pathlib import Path

import cv2
import fitz
import numpy as np

ASSETS = Path(
    "/Users/tameratalan/.cursor/projects/Users-tameratalan-Desktop-ffff/assets"
)
OUT = Path("/Users/tameratalan/Desktop/ffff/taranmis_belgeler")
DEBUG = OUT / "_debug"

SOURCES = [
    (
        "01_durum_bildirir_raporu",
        "WhatsApp_Image_2026-08-26_at_17.21.05-0e593a52-2945-49f0-9ffc-dbaeb4d526da.jpg",
        0,
    ),
    (
        "02_acil_lomber_bt",
        "WhatsApp_Image_2026-08-26_at_17.21.06-2988747b-c2b5-4da4-b31e-b4329b9b84cd.jpg",
        90,
    ),
    (
        "03_tedavi_order_sayfa2",
        "WhatsApp_Image_2026-08-26_at_17.21.07-b847bd92-5491-4cec-8a8f-304c1e245e8f.jpg",
        0,
    ),
    (
        "04_ayaktan_epikriz",
        "WhatsApp_Image_2026-08-26_at_17.21.06__1_-22c9fac3-893b-4606-b579-b2776caa057a.jpg",
        90,
    ),
    (
        "05_taburcu_cikis_formu",
        "WhatsApp_Image_2026-08-26_at_17.21.06__2_-d29da535-a5ab-4507-8a8b-51a134424836.jpg",
        90,
    ),
    (
        "06_adli_kontrol_bildirimi",
        "WhatsApp_Image_2026-08-26_at_17.21.06__3_-0e392f6d-32ac-48f3-9af0-c2c40740fad6.jpg",
        90,
    ),
    (
        "07_imza_yukumlulugu",
        "WhatsApp_Image_2026-08-26_at_17.21.07__2_-c61bd9c2-d504-4ed8-9339-666597205239.jpg",
        0,
    ),
    (
        "08_epikriz_raporu_sayfa1",
        "WhatsApp_Image_2026-08-26_at_17.21.07__1_-106a9903-e789-4752-b6cc-d0092409a830.jpg",
        0,
    ),
    (
        "09_epikriz_raporu_sayfa3",
        "WhatsApp_Image_2026-08-26_at_17.21.06__4_-1180c7ae-a8cb-47bf-ac81-19bbdc24088e.jpg",
        90,
    ),
]


def order_points(pts: np.ndarray) -> np.ndarray:
    pts = pts.reshape(4, 2).astype(np.float32)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).reshape(4)
    return np.array(
        [pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]],
        dtype=np.float32,
    )


def inset_quad(quad: np.ndarray, frac: float) -> np.ndarray:
    c = quad.mean(axis=0)
    return c + (quad - c) * (1.0 - frac)


def paper_mask(bgr: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    # Real orange backdrop is highly saturated; warm paper is not.
    orange = ((h <= 25) | (h >= 160)) & (s >= 85) & (v >= 70)
    dark = v < 55
    bright_fabric = (s < 18) & (v > 188)
    paper = ~(orange | dark | bright_fabric) & (v > 80)
    mask = paper.astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))
    mask = cv2.medianBlur(mask, 9)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k, iterations=3)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8), iterations=1)
    return mask


def contour_to_quad(c: np.ndarray) -> np.ndarray | None:
    peri = cv2.arcLength(c, True)
    for eps in (0.012, 0.018, 0.025, 0.035, 0.05, 0.07):
        approx = cv2.approxPolyDP(c, eps * peri, True)
        if len(approx) == 4 and cv2.isContourConvex(approx):
            return order_points(approx)
    hull = cv2.convexHull(c)
    peri_h = cv2.arcLength(hull, True)
    approx = cv2.approxPolyDP(hull, 0.03 * peri_h, True)
    if len(approx) == 4 and cv2.isContourConvex(approx):
        return order_points(approx)
    return order_points(cv2.boxPoints(cv2.minAreaRect(c)))


def find_document_quad(bgr: np.ndarray) -> np.ndarray:
    h0, w0 = bgr.shape[:2]
    scale = 1000.0 / max(h0, w0)
    small = cv2.resize(bgr, (int(w0 * scale), int(h0 * scale)), interpolation=cv2.INTER_AREA)
    sh, sw = small.shape[:2]
    mask = paper_mask(small)
    img_area = float(sh * sw)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    quad = None
    if contours:
        c = max(contours, key=cv2.contourArea)
        if cv2.contourArea(c) > img_area * 0.28:
            quad = contour_to_quad(c)

    if quad is None or abs(cv2.contourArea(quad.reshape(-1, 1, 2))) < img_area * 0.40:
        m = int(min(sh, sw) * 0.02)
        quad = np.array([[m, m], [sw - 1 - m, m], [sw - 1 - m, sh - 1 - m], [m, sh - 1 - m]], np.float32)

    quad = inset_quad(quad, 0.008)
    return quad / scale


def warp_document(bgr: np.ndarray, quad: np.ndarray) -> np.ndarray:
    tl, tr, br, bl = quad
    width = int(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
    height = int(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
    width, height = max(width, 400), max(height, 400)
    dst = np.array(
        [[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], np.float32
    )
    m = cv2.getPerspectiveTransform(quad, dst)
    return cv2.warpPerspective(
        bgr, m, (width, height), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255)
    )


def rotate_k(img: np.ndarray, k: int) -> np.ndarray:
    k %= 4
    if k == 0:
        return img
    if k == 1:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    if k == 2:
        return cv2.rotate(img, cv2.ROTATE_180)
    return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)


def trim_nonpaper_border(bgr: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    orange = ((h <= 25) | (h >= 160)) & (s >= 85) & (v >= 70)
    paper = ~orange & (v > 50)
    rows = paper.mean(axis=1)
    cols = paper.mean(axis=0)
    r_idx = np.where(rows > 0.72)[0]
    c_idx = np.where(cols > 0.72)[0]
    if len(r_idx) < 30 or len(c_idx) < 30:
        return bgr
    y0, y1 = int(r_idx[0]), int(r_idx[-1]) + 1
    x0, x1 = int(c_idx[0]), int(c_idx[-1]) + 1
    if y1 - y0 < bgr.shape[0] * 0.75 or x1 - x0 < bgr.shape[1] * 0.75:
        return bgr
    return bgr[y0:y1, x0:x1]


def force_orientation(img: np.ndarray, mode: str) -> np.ndarray:
    h, w = img.shape[:2]
    if mode == "portrait" and w > h:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    if mode == "landscape" and h > w:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    return img


def upscale_color(bgr: np.ndarray) -> np.ndarray:
    """Keep original colors; only enlarge so the A4 page is not tiny."""
    h, w = bgr.shape[:2]
    target = 2000
    if max(h, w) < target:
        s = target / max(h, w)
        bgr = cv2.resize(bgr, (int(w * s), int(h * s)), interpolation=cv2.INTER_CUBIC)
    return bgr


def fit_to_a4_rgb(rgb: np.ndarray, landscape: bool) -> np.ndarray:
    if landscape:
        page_w, page_h = 2339, 1654
    else:
        page_w, page_h = 1654, 2339
    h, w = rgb.shape[:2]
    scale = min(page_w / w, page_h / h) * 0.97
    nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
    resized = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA)
    canvas = np.full((page_h, page_w, 3), 255, dtype=np.uint8)
    x0 = (page_w - nw) // 2
    y0 = (page_h - nh) // 2
    canvas[y0 : y0 + nh, x0 : x0 + nw] = resized
    return canvas


def save_pdf(rgb: np.ndarray, path: Path, landscape: bool) -> None:
    page = fit_to_a4_rgb(rgb, landscape)
    jpg_path = path.with_suffix(".page.jpg")
    cv2.imwrite(
        str(jpg_path),
        cv2.cvtColor(page, cv2.COLOR_RGB2BGR),
        [cv2.IMWRITE_JPEG_QUALITY, 93],
    )
    doc = fitz.open()
    if landscape:
        rect = fitz.Rect(0, 0, 841.89, 595.28)
    else:
        rect = fitz.Rect(0, 0, 595.28, 841.89)
    page_pdf = doc.new_page(width=rect.width, height=rect.height)
    page_pdf.insert_image(rect, filename=str(jpg_path))
    doc.save(str(path), deflate=True)
    doc.close()
    jpg_path.unlink(missing_ok=True)


ORIENT = {
    "01_durum_bildirir_raporu": "portrait",
    "02_acil_lomber_bt": "portrait",
    "03_tedavi_order_sayfa2": "landscape",
    "04_ayaktan_epikriz": "portrait",
    "05_taburcu_cikis_formu": "portrait",
    "06_adli_kontrol_bildirimi": "portrait",
    "07_imza_yukumlulugu": "portrait",
    "08_epikriz_raporu_sayfa1": "portrait",
    "09_epikriz_raporu_sayfa3": "portrait",
}


def process_one(stem: str, filename: str, rotate_deg: int) -> tuple[np.ndarray, bool]:
    src = ASSETS / filename
    bgr = cv2.imread(str(src), cv2.IMREAD_COLOR)
    if bgr is None:
        raise FileNotFoundError(src)

    quad = find_document_quad(bgr)
    overlay = bgr.copy()
    cv2.polylines(overlay, [quad.astype(np.int32)], True, (0, 220, 0), 3)
    cv2.imwrite(str(DEBUG / f"{stem}_quad.jpg"), overlay)

    warped = warp_document(bgr, quad)
    warped = rotate_k(warped, rotate_deg // 90)
    warped = force_orientation(warped, ORIENT[stem])
    warped = trim_nonpaper_border(warped)
    warped = force_orientation(warped, ORIENT[stem])
    warped = upscale_color(warped)
    cv2.imwrite(str(DEBUG / f"{stem}_color.jpg"), warped, [cv2.IMWRITE_JPEG_QUALITY, 93])

    h, w = warped.shape[:2]
    landscape = w > h * 1.05
    return cv2.cvtColor(warped, cv2.COLOR_BGR2RGB), landscape


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    DEBUG.mkdir(parents=True, exist_ok=True)
    pdf_paths: list[Path] = []
    for stem, filename, rot in SOURCES:
        print(f"processing {stem} rot={rot}")
        rgb, landscape = process_one(stem, filename, rot)
        g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        pdf = OUT / f"{stem}.pdf"
        save_pdf(rgb, pdf, landscape)
        pdf_paths.append(pdf)
        print(
            f"  -> {pdf.name} landscape={landscape} mean={g.mean():.0f} med={np.median(g):.0f} {rgb.shape}"
        )

    combined = fitz.open()
    for p in pdf_paths:
        with fitz.open(str(p)) as src:
            combined.insert_pdf(src)
    combined_path = OUT / "tum_belgeler_taranmis.pdf"
    combined.save(str(combined_path), deflate=True)
    combined.close()
    print(f"combined -> {combined_path}")


if __name__ == "__main__":
    main()
