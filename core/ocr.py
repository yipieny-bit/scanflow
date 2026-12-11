"""OCR local (RapidOCR / ONNX) : reconnaissance de texte, PDF interrogeable, DOCX."""
from __future__ import annotations

import io
import threading
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import numpy as np

_engine = None
_engine_lock = threading.Lock()


def engine_available() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def get_engine():
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                from rapidocr_onnxruntime import RapidOCR

                _engine = RapidOCR()
    return _engine


@dataclass
class OcrLine:
    text: str
    box: Tuple[float, float, float, float]  # x, y, w, h
    score: float

    @property
    def top(self) -> float:
        return self.box[1]

    @property
    def bottom(self) -> float:
        return self.box[1] + self.box[3]

    @property
    def left(self) -> float:
        return self.box[0]

    @property
    def height(self) -> float:
        return self.box[3]


def _poly_to_box(poly: Sequence[Sequence[float]]) -> Tuple[float, float, float, float]:
    xs = [float(p[0]) for p in poly]
    ys = [float(p[1]) for p in poly]
    return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def run_ocr(image: np.ndarray) -> List[OcrLine]:
    """OCR sur une image BGR ou en niveaux de gris."""
    if image.ndim == 2:
        import cv2

        image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    eng = get_engine()
    result, _ = eng(image)
    lines: List[OcrLine] = []
    for item in result or []:
        poly, text, score = item
        text = (text or "").strip()
        if not text:
            continue
        lines.append(OcrLine(text=text, box=_poly_to_box(poly), score=float(score)))
    return lines


def group_lines(lines: List[OcrLine], tolerance: float = 0.6) -> List[List[OcrLine]]:
    """Regroupe les fragments d'une même ligne visuelle, puis trie en lecture."""
    if not lines:
        return []
    ordered = sorted(lines, key=lambda ln: (ln.top, ln.left))
    rows: List[List[OcrLine]] = []
    for ln in ordered:
        placed = False
        for row in rows:
            ref = row[0]
            if abs(ln.top - ref.top) <= max(ref.height, ln.height) * tolerance:
                row.append(ln)
                placed = True
                break
        if not placed:
            rows.append([ln])
    rows.sort(key=lambda r: min(x.top for x in r))
    for row in rows:
        row.sort(key=lambda x: x.left)
    return rows


def text_from_lines(lines: List[OcrLine]) -> str:
    rows = group_lines(lines)
    out = []
    prev_bottom: Optional[float] = None
    for row in rows:
        parts = [x.text for x in row]
        # jonction des fragments d'une même ligne
        line = ""
        for part in parts:
            if not line:
                line = part
            elif line.endswith(("-", "/", "'")) or part.startswith((",", ".", ";", ":", ")", "%")):
                line += part
            else:
                line += " " + part
        if prev_bottom is not None:
            gap = row[0].top - prev_bottom
            if gap > row[0].height * 1.1:
                out.append("")
        out.append(line)
        prev_bottom = max(x.bottom for x in row)
    return "\n".join(out).strip()


def build_docx_from_lines(pages: List[List[OcrLine]], out_path: str, title: str = "") -> None:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    if title:
        doc.add_heading(title, level=1)

    for index, lines in enumerate(pages):
        if index:
            doc.add_page_break()
        rows = group_lines(lines)
        paragraph_buf: List[str] = []
        last_bottom: Optional[float] = None

        def flush():
            nonlocal paragraph_buf
            if paragraph_buf:
                doc.add_paragraph(" ".join(paragraph_buf))
                paragraph_buf = []

        for row in rows:
            line = " ".join(x.text for x in row)
            if last_bottom is not None and row[0].top - last_bottom > row[0].height * 1.6:
                flush()
            paragraph_buf.append(line)
            last_bottom = max(x.bottom for x in row)
        flush()
    doc.save(out_path)


def add_text_layer_to_pdf(pdf_in: str, pages_lines: List[List[OcrLine]],
                          geometry: List[dict], pdf_out: str) -> None:
    """Ajoute une couche de texte invisible (PDF interrogeable / copiable).

    geometry[i] décrit le placement de l'image de la page i :
      {"rect": (x0, y0, draw_w, draw_h), "image": (img_w, img_h)}
    Les coordonnées OCR (pixels de l'image) sont projetées en points PDF.
    """
    import pymupdf

    doc = pymupdf.open(pdf_in)
    try:
        for page_index, lines in enumerate(pages_lines):
            if page_index >= len(doc) or page_index >= len(geometry):
                break
            if not lines:
                continue
            page = doc[page_index]
            x0, y0, draw_w, draw_h = geometry[page_index]["rect"]
            img_w, img_h = geometry[page_index]["image"]
            if img_w <= 0 or img_h <= 0:
                continue
            sx, sy = draw_w / img_w, draw_h / img_h
            for ln in lines:
                size = max(4.0, ln.height * sy * 0.9)
                x = x0 + ln.left * sx
                y = y0 + (ln.top + ln.height * 0.78) * sy
                try:
                    page.insert_text((x, y), ln.text, fontsize=size,
                                     fontname="helv", render_mode=3)
                except Exception:
                    continue
        doc.save(pdf_out, garbage=3, deflate=True)
    finally:
        doc.close()
