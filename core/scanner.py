"""Traitement d'images de documents : recadrage, redressement, filtres, PDF.

Pipeline pensé pour des photos de documents prises au téléphone :
  décodage -> recadrage perspective -> redressement -> filtre -> PDF multipage.
"""
from __future__ import annotations

import io
import math
from typing import Iterable, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps
from reportlab.lib.pagesizes import A4, A5, LETTER, LEGAL
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas

cv2.setNumThreads(2)

Image.MAX_IMAGE_PIXELS = 200_000_000

FILTERS = {
    "original": "Original",
    "auto": "Auto amélioré",
    "gray": "Niveaux de gris",
    "bw": "Noir & blanc",
    "magic": "Couleur éclatante",
    "eco": "Économie d'encre",
}

PAGE_SIZES = {
    "a4": A4,
    "a5": A5,
    "letter": LETTER,
    "legal": LEGAL,
    "auto": None,
}


# --------------------------------------------------------------------------
# Chargement
# --------------------------------------------------------------------------
def load_image(data: bytes) -> np.ndarray:
    """Décode des octets en image BGR (orientation EXIF appliquée)."""
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", img.size, "white")
        img = img.convert("RGBA")
        bg.paste(img, mask=img.split()[-1])
        img = bg
    img = img.convert("RGB")
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def _downscale_if_huge(bgr: np.ndarray, max_side: int = 3200) -> np.ndarray:
    h, w = bgr.shape[:2]
    longest = max(h, w)
    if longest <= max_side:
        return bgr
    scale = max_side / float(longest)
    return cv2.resize(bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)


# --------------------------------------------------------------------------
# Détection du document (plus grand quadrilatère)
# --------------------------------------------------------------------------
def _order_points(pts: np.ndarray) -> np.ndarray:
    pts = np.asarray(pts, dtype="float32").reshape(4, 2)
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]          # haut-gauche
    rect[2] = pts[np.argmax(s)]          # bas-droit
    diff = np.diff(pts, axis=1).ravel()
    rect[1] = pts[np.argmin(diff)]       # haut-droit
    rect[3] = pts[np.argmax(diff)]       # bas-gauche
    return rect


def detect_document(bgr: np.ndarray) -> Optional[np.ndarray]:
    """Retourne les 4 coins du document détecté, ou None."""
    h, w = bgr.shape[:2]
    scale = 1000.0 / max(h, w) if max(h, w) > 1000 else 1.0
    small = cv2.resize(bgr, (int(w * scale), int(h * scale))) if scale != 1.0 else bgr
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)

    candidates: List[np.ndarray] = []
    for lo, hi in ((50, 150), (30, 90)):
        edges = cv2.Canny(gray, lo, hi)
        edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
        cnts, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            continue
        cnts = sorted(cnts, key=cv2.contourArea, reverse=True)[:8]
        for c in cnts:
            peri = cv2.arcLength(c, True)
            if peri <= 0:
                continue
            approx = cv2.approxPolyDP(c, 0.02 * peri, True)
            if len(approx) == 4 and cv2.isContourConvex(approx):
                candidates.append(approx)

    img_area = float(small.shape[0] * small.shape[1])
    for cand in candidates:
        if cv2.contourArea(cand) > 0.2 * img_area:
            return _order_points(cand) / scale
    return None


def warp_document(bgr: np.ndarray, pts: np.ndarray) -> np.ndarray:
    tl, tr, br, bl = pts
    width = max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl))
    height = max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl))
    width, height = int(width), int(height)
    if width < 40 or height < 40:
        return bgr
    dst = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], dtype="float32")
    matrix = cv2.getPerspectiveTransform(pts.astype("float32"), dst)
    return cv2.warpPerspective(bgr, matrix, (width, height), flags=cv2.INTER_CUBIC)


# --------------------------------------------------------------------------
# Redressement (deskew)
# --------------------------------------------------------------------------
def estimate_skew_angle(gray: np.ndarray) -> float:
    h, w = gray.shape[:2]
    scale = 800.0 / max(h, w) if max(h, w) > 800 else 1.0
    small = cv2.resize(gray, (int(w * scale), int(h * scale))) if scale != 1.0 else gray
    edges = cv2.Canny(cv2.GaussianBlur(small, (3, 3), 0), 50, 150)
    lines = cv2.HoughLinesP(
        edges, 1, np.pi / 180, threshold=80,
        minLineLength=int(small.shape[1] * 0.3), maxLineGap=12,
    )
    if lines is None:
        return 0.0
    angles = []
    for line in lines.reshape(-1, 4):
        x1, y1, x2, y2 = line
        if x2 == x1:
            continue
        angle = math.degrees(math.atan2(y2 - y1, x2 - x1))
        if abs(angle) <= 20:
            angles.append(angle)
    if not angles:
        return 0.0
    angle = float(np.median(angles))
    return 0.0 if abs(angle) < 0.25 else angle


def rotate_image(bgr: np.ndarray, angle: float) -> np.ndarray:
    if abs(angle) < 0.05:
        return bgr
    h, w = bgr.shape[:2]
    center = (w / 2.0, h / 2.0)
    m = cv2.getRotationMatrix2D(center, angle, 1.0)
    cos, sin = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
    m[0, 2] += nw / 2 - center[0]
    m[1, 2] += nh / 2 - center[1]
    border = (255, 255, 255) if bgr.ndim == 3 else 255
    return cv2.warpAffine(bgr, m, (nw, nh), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=border)


def deskew(bgr: np.ndarray, max_angle: float = 15.0) -> np.ndarray:
    gray = bgr if bgr.ndim == 2 else cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    angle = estimate_skew_angle(gray)
    angle = max(-max_angle, min(max_angle, angle))
    return rotate_image(bgr, angle)


# --------------------------------------------------------------------------
# Filtres
# --------------------------------------------------------------------------
def _remove_shadows(gray: np.ndarray) -> np.ndarray:
    """Normalise l'éclairage (divise par une estimation du fond)."""
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    bg = cv2.dilate(gray, kernel)
    bg = cv2.medianBlur(bg, 21)
    bg = cv2.GaussianBlur(bg, (0, 0), 11)
    norm = cv2.divide(gray, np.maximum(bg, 1), scale=255)
    return cv2.normalize(norm, None, 0, 255, cv2.NORM_MINMAX)


def _sharpen(img: np.ndarray, amount: float = 0.6) -> np.ndarray:
    blur = cv2.GaussianBlur(img, (0, 0), 2.2)
    return cv2.addWeighted(img, 1.0 + amount, blur, -amount, 0)


def _white_balance(bgr: np.ndarray) -> np.ndarray:
    result = bgr.astype(np.float32)
    means = result.reshape(-1, 3).mean(axis=0)
    target = float(means.mean())
    result *= (target / np.maximum(means, 1e-6))
    return np.clip(result, 0, 255).astype(np.uint8)


def apply_filter(bgr: np.ndarray, mode: str) -> np.ndarray:
    mode = mode if mode in FILTERS else "auto"

    if mode == "original":
        return bgr

    if mode == "gray":
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr
        gray = _remove_shadows(gray)
        return _sharpen(gray, 0.35)

    if mode in ("auto", "bw", "eco"):
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr
        gray = _remove_shadows(gray)
        if mode == "auto":
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            return clahe.apply(gray)
        if mode == "eco":
            # gris clair : moins d'encre à l'impression
            return cv2.convertScaleAbs(gray, alpha=0.75, beta=55)
        block = max(15, (min(gray.shape) // 40) | 1)
        bw = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block, 12
        )
        return cv2.medianBlur(bw, 3)

    # magic : couleur ravivée, texte net (tampons, surligneurs conservés)
    img = _white_balance(bgr)
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=2.4, tileGridSize=(8, 8)).apply(l)
    img = cv2.cvtColor(cv2.merge([l, a, b]), cv2.COLOR_LAB2BGR)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[..., 1] = np.clip(hsv[..., 1] * 1.18, 0, 255)
    img = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
    return _sharpen(img, 0.5)


def process_page(
    data: bytes,
    *,
    filter_mode: str = "auto",
    crop: bool = False,
    deskew_page: bool = True,
    rotate: int = 0,
) -> np.ndarray:
    """Pipeline complet sur une photo de page."""
    img = load_image(data)
    img = _downscale_if_huge(img)

    if crop:
        pts = detect_document(img)
        if pts is not None:
            img = warp_document(img, pts)

    if rotate:
        img = rotate_image(img, float(rotate))

    if deskew_page:
        img = deskew(img)

    img = apply_filter(img, filter_mode)
    return img


# --------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------
def _to_pil(page: np.ndarray) -> Image.Image:
    if page.ndim == 2:
        return Image.fromarray(page, mode="L").convert("RGB")
    return Image.fromarray(cv2.cvtColor(page, cv2.COLOR_BGR2RGB))


def page_geometry(page, page_size: str, orientation: str, margin_mm: float):
    """Taille de page PDF et rectangle de dessin pour une image donnée."""
    pil = _to_pil(page)
    iw, ih = pil.size
    fixed = PAGE_SIZES.get(page_size if page_size in PAGE_SIZES else "a4")
    margin = float(margin_mm) * mm
    if fixed is None:
        pw, ph = iw / 150.0 * 72.0 + 2 * margin, ih / 150.0 * 72.0 + 2 * margin
    else:
        pw, ph = fixed
        if orientation == "paysage" and pw < ph:
            pw, ph = ph, pw
        elif orientation == "portrait" and pw > ph:
            pw, ph = ph, pw
        elif orientation == "auto" and iw > ih and pw < ph:
            pw, ph = ph, pw
    avail_w, avail_h = pw - 2 * margin, ph - 2 * margin
    scale = min(avail_w / iw, avail_h / ih)
    dw, dh = iw * scale, ih * scale
    x0, y0 = (pw - dw) / 2.0, (ph - dh) / 2.0
    return pil, (pw, ph), (x0, y0, dw, dh), (iw, ih)


def pages_to_pdf(
    pages: Sequence[np.ndarray],
    out_path: str,
    *,
    page_size: str = "a4",
    orientation: str = "auto",   # auto | portrait | paysage
    margin_mm: float = 0.0,
    quality: int = 88,
) -> List[dict]:
    """Assemble des pages (numpy) en PDF multipage.

    Retourne la géométrie de chaque page pour permettre l'ajout d'une couche
    de texte OCR : [{'size': (w,h), 'rect': (x,y,w,h), 'image': (w,h)}].
    """
    import pymupdf

    if not pages:
        raise ValueError("Aucune page à assembler.")

    doc = pymupdf.open()
    geometry: List[dict] = []
    for page in pages:
        pil, (pw, ph), (x0, y0, dw, dh), (iw, ih) = page_geometry(
            page, page_size, orientation, margin_mm)
        buf = io.BytesIO()
        pil.save(buf, format="JPEG", quality=int(quality), optimize=True)
        buf.seek(0)
        pdf_page = doc.new_page(width=pw, height=ph)
        rect = pymupdf.Rect(x0, y0, x0 + dw, y0 + dh)
        pdf_page.insert_image(rect, stream=buf.getvalue(), keep_proportion=True)
        geometry.append({"size": (pw, ph), "rect": (x0, y0, dw, dh), "image": (iw, ih)})

    doc.save(out_path, garbage=3, deflate=True)
    doc.close()
    return geometry


def rotate_page(bgr: np.ndarray, degrees: int) -> np.ndarray:
    degrees = int(degrees) % 360
    if degrees == 90:
        return cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE)
    if degrees == 180:
        return cv2.rotate(bgr, cv2.ROTATE_180)
    if degrees == 270:
        return cv2.rotate(bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return rotate_image(bgr, -degrees)
