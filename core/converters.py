"""Conversions de documents : PDF, Word, images, PowerPoint, texte, HTML + outils PDF."""
from __future__ import annotations

import io
import os
import shutil
import zipfile
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

import pymupdf
from PIL import Image
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas

from .docx2pdf import docx_to_pdf
from .text2pdf import build_pdf, html_flowables, markdown_flowables, text_flowables

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".heic"}
PDF_EXT = {".pdf"}
DOCX_EXT = {".docx"}
TEXT_EXT = {".txt", ".md", ".markdown"}
HTML_EXT = {".html", ".htm"}


# --------------------------------------------------------------------------
# Utilitaires
# --------------------------------------------------------------------------
def parse_ranges(spec: str, total: int) -> List[int]:
    """'1-3,5,8-' -> [1,2,3,5,8,...] (indices 1-based, bornés)."""
    spec = (spec or "").strip()
    if not spec:
        return list(range(1, total + 1))
    pages: List[int] = []
    for chunk in spec.replace(";", ",").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            start_s, _, end_s = chunk.partition("-")
            try:
                start = int(start_s) if start_s.strip() else 1
                end = int(end_s) if end_s.strip() else total
            except ValueError:
                continue
            pages.extend(range(max(1, start), min(total, end) + 1))
        else:
            try:
                pages.append(int(chunk))
            except ValueError:
                continue
    seen, unique = set(), []
    for p in pages:
        if 1 <= p <= total and p not in seen:
            seen.add(p)
            unique.append(p)
    return unique or list(range(1, total + 1))


def pdf_info(path: str) -> dict:
    doc = pymupdf.open(path)
    try:
        pages = doc.page_count
        text = ""
        for i in range(min(pages, 3)):
            text += doc[i].get_text().strip()
        return {
            "pages": pages,
            "has_text": len(text.strip()) > 20,
            "encrypted": doc.is_encrypted,
            "size": os.path.getsize(path),
        }
    finally:
        doc.close()


# --------------------------------------------------------------------------
# PDF -> autres formats
# --------------------------------------------------------------------------
def pdf_to_txt(src: str, dst: str, pages: Optional[Sequence[int]] = None) -> dict:
    doc = pymupdf.open(src)
    chunks = []
    try:
        total = doc.page_count
        for number in (pages or range(1, total + 1)):
            if 1 <= number <= total:
                page = doc[number - 1]
                chunks.append(page.get_text("text"))
    finally:
        doc.close()
    text = "\n\n".join(chunks).strip()
    Path(dst).write_text(text, encoding="utf-8")
    return {"chars": len(text)}


def pdf_to_html(src: str, dst: str, pages: Optional[Sequence[int]] = None) -> dict:
    doc = pymupdf.open(src)
    try:
        total = doc.page_count
        body = []
        for number in (pages or range(1, total + 1)):
            if 1 <= number <= total:
                page = doc[number - 1]
                body.append(f'<section class="page">\n{page.get_text("html")}\n</section>')
    finally:
        doc.close()
    html = (
        "<!doctype html><html lang=\"fr\"><head><meta charset=\"utf-8\">"
        f"<title>{Path(src).stem}</title><style>"
        "body{font-family:Georgia,serif;max-width:900px;margin:2rem auto;padding:0 1rem;"
        "color:#1a2230;line-height:1.55}"
        ".page{border-bottom:1px dashed #ccd;padding-bottom:1rem;margin-bottom:2rem}"
        "img{max-width:100%}"
        "</style></head><body>"
        + "\n".join(body)
        + "</body></html>"
    )
    Path(dst).write_text(html, encoding="utf-8")
    return {"pages": len(body)}


def pdf_to_docx(src: str, dst: str) -> dict:
    """Conversion fidèle (mise en page, tableaux, images) via pdf2docx."""
    try:
        from pdf2docx import Converter

        cv = Converter(src)
        try:
            cv.convert(dst, start=0, end=None, multi_processing=False)
        finally:
            cv.close()
        return {"engine": "pdf2docx"}
    except Exception:
        # repli : reconstruction texte simple
        from docx import Document
        from docx.shared import Pt

        doc = Document()
        doc.styles["Normal"].font.size = Pt(11)
        pdf = pymupdf.open(src)
        try:
            for index in range(pdf.page_count):
                if index:
                    doc.add_page_break()
                text = pdf[index].get_text("text")
                for block in [b for b in text.split("\n\n") if b.strip()]:
                    doc.add_paragraph(block.strip())
        finally:
            pdf.close()
        doc.save(dst)
        return {"engine": "text-fallback"}


def pdf_to_images(src: str, out_dir: str, fmt: str = "png", dpi: int = 150,
                  pages: Optional[Sequence[int]] = None) -> List[str]:
    doc = pymupdf.open(src)
    out: List[str] = []
    fmt = "jpg" if fmt in ("jpg", "jpeg") else "png"
    try:
        total = doc.page_count
        zoom = dpi / 72.0
        matrix = pymupdf.Matrix(zoom, zoom)
        for number in (pages or range(1, total + 1)):
            if not (1 <= number <= total):
                continue
            pix = doc[number - 1].get_pixmap(matrix=matrix, alpha=False)
            path = os.path.join(out_dir, f"page-{number:03d}.{fmt}")
            pix.save(path)
            out.append(path)
    finally:
        doc.close()
    return out


def pdf_to_pptx(src: str, dst: str, dpi: int = 140) -> dict:
    from pptx import Presentation
    from pptx.util import Emu, Inches

    doc = pymupdf.open(src)
    try:
        prs = Presentation()
        first = doc[0].rect
        ratio = first.width / first.height if first.height else 0.7071
        slide_h = Inches(7.5)
        slide_w = Emu(int(slide_h * ratio))
        prs.slide_width = slide_w
        prs.slide_height = slide_h
        blank = prs.slide_layouts[6]
        zoom = dpi / 72.0
        for index in range(doc.page_count):
            page = doc[index]
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            slide = prs.slides.add_slide(blank)
            slide.shapes.add_picture(io.BytesIO(pix.tobytes("png")), 0, 0,
                                     width=prs.slide_width, height=prs.slide_height)
        prs.save(dst)
        return {"slides": doc.page_count}
    finally:
        doc.close()


def docx_to_txt(src: str, dst: str) -> dict:
    from docx import Document

    document = Document(src)
    lines: List[str] = []
    for par in document.paragraphs:
        lines.append(par.text)
    for table in document.tables:
        for row in table.rows:
            lines.append(" | ".join(cell.text.strip() for cell in row.cells))
    text = "\n".join(lines).strip()
    Path(dst).write_text(text, encoding="utf-8")
    return {"chars": len(text)}


def docx_to_html(src: str, dst: str) -> dict:
    from docx import Document

    document = Document(src)
    parts: List[str] = []
    for par in document.paragraphs:
        name = (par.style.name or "").lower()
        text = par.text.strip()
        if not text:
            continue
        if name.startswith("heading") or name.startswith("titre"):
            level = "".join(c for c in name if c.isdigit()) or "1"
            parts.append(f"<h{level}>{_h(text)}</h{level}>")
        elif "list" in name:
            parts.append(f"<li>{_h(text)}</li>")
        else:
            parts.append(f"<p>{_h(text)}</p>")
    for table in document.tables:
        rows = "".join(
            "<tr>" + "".join(f"<td>{_h(c.text.strip())}</td>" for c in row.cells) + "</tr>"
            for row in table.rows
        )
        parts.append(f"<table border='1' cellspacing='0' cellpadding='6'>{rows}</table>")
    html = (
        "<!doctype html><html lang=\"fr\"><head><meta charset=\"utf-8\">"
        f"<title>{Path(src).stem}</title><style>"
        "body{font-family:system-ui,Segoe UI,sans-serif;max-width:820px;margin:2rem auto;"
        "line-height:1.6;color:#182131}table{border-collapse:collapse;margin:1rem 0}"
        "td,th{border:1px solid #cfd6e2;padding:6px 10px}"
        "</style></head><body>\n" + "\n".join(parts) + "\n</body></html>"
    )
    Path(dst).write_text(html, encoding="utf-8")
    return {"blocks": len(parts)}


def _h(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# --------------------------------------------------------------------------
# Autres formats -> PDF
# --------------------------------------------------------------------------
def images_to_pdf(paths: Sequence[str], dst: str, page_size: str = "a4",
                  orientation: str = "auto", margin_mm: float = 0.0,
                  quality: int = 88) -> None:
    from .scanner import PAGE_SIZES, _to_pil
    import numpy as np

    fixed = PAGE_SIZES.get(page_size, PAGE_SIZES["a4"])
    margin = float(margin_mm) * mm
    canvas = rl_canvas.Canvas(dst, pageCompression=1)
    from reportlab.lib.utils import ImageReader

    for path in paths:
        pil = Image.open(path)
        pil = pil.convert("RGB")
        iw, ih = pil.size
        if fixed is None:
            pw, ph = iw / 150.0 * 72 + 2 * margin, ih / 150.0 * 72 + 2 * margin
        else:
            pw, ph = fixed
            if orientation == "paysage" and pw < ph:
                pw, ph = ph, pw
            elif orientation == "auto" and iw > ih:
                pw, ph = (ph, pw) if pw < ph else (pw, ph)
        canvas.setPageSize((pw, ph))
        avail_w, avail_h = pw - 2 * margin, ph - 2 * margin
        scale = min(avail_w / iw, avail_h / ih)
        dw, dh = iw * scale, ih * scale
        buffer = io.BytesIO()
        pil.save(buffer, format="JPEG", quality=int(quality))
        buffer.seek(0)
        canvas.drawImage(ImageReader(buffer), (pw - dw) / 2, (ph - dh) / 2,
                         width=dw, height=dh)
        canvas.showPage()
    canvas.save()


def images_to_pptx(paths: Sequence[str], dst: str) -> dict:
    from pptx import Presentation
    from pptx.util import Emu

    prs = Presentation()
    blank = prs.slide_layouts[6]
    for path in paths:
        with Image.open(path) as img:
            iw, ih = img.size
        ratio = iw / ih if ih else 0.75
        slide_h = prs.slide_height
        slide_w = Emu(int(slide_h * ratio))
        prs.slide_width = max(slide_w, Emu(914400))
        slide = prs.slides.add_slide(blank)
        slide.shapes.add_picture(path, 0, 0, width=prs.slide_width, height=slide_h)
    prs.save(dst)
    return {"slides": len(paths)}


def text_file_to_pdf(src: str, dst: str) -> dict:
    suffix = Path(src).suffix.lower()
    raw = Path(src).read_text(encoding="utf-8", errors="replace")
    if suffix in HTML_EXT:
        story = html_flowables(raw)
    elif suffix in TEXT_EXT and suffix in (".md", ".markdown"):
        story = markdown_flowables(raw)
    else:
        story = text_flowables(raw)
    build_pdf(story, dst, title=Path(src).stem)
    return {"chars": len(raw)}


def any_to_pdf(src: str, dst: str) -> str:
    """Routeur : envoie chaque type de fichier vers sa conversion PDF."""
    suffix = Path(src).suffix.lower()
    if suffix in PDF_EXT:
        shutil.copyfile(src, dst)
        return "copy"
    if suffix in DOCX_EXT:
        docx_to_pdf(src, dst)
        return "docx"
    if suffix in TEXT_EXT or suffix in HTML_EXT:
        text_file_to_pdf(src, dst)
        return "text"
    if suffix in IMAGE_EXT:
        images_to_pdf([src], dst, page_size="auto")
        return "image"
    raise ValueError(f"Format non pris en charge pour la conversion PDF : {suffix}")


# --------------------------------------------------------------------------
# Outils PDF
# --------------------------------------------------------------------------
def merge_pdfs(sources: Sequence[str], dst: str) -> dict:
    out = pymupdf.open()
    try:
        for src in sources:
            with pymupdf.open(src) as doc:
                out.insert_pdf(doc)
        out.save(dst, garbage=3, deflate=True)
        return {"pages": out.page_count, "files": len(sources)}
    finally:
        out.close()


def extract_pages(src: str, dst: str, spec: str) -> dict:
    doc = pymupdf.open(src)
    try:
        numbers = parse_ranges(spec, doc.page_count)
        out = pymupdf.open()
        for number in numbers:
            out.insert_pdf(doc, from_page=number - 1, to_page=number - 1)
        out.save(dst, garbage=3, deflate=True)
        out.close()
        return {"pages": len(numbers)}
    finally:
        doc.close()


def split_pdf(src: str, dst: str, spec: str = "", mode: str = "each") -> dict:
    """mode='each' -> un PDF par page ; mode='ranges' -> découpe selon spec."""
    doc = pymupdf.open(src)
    try:
        total = doc.page_count
        if mode == "ranges" and spec.strip():
            groups = [parse_ranges(part, total) for part in spec.split(";") if part.strip()]
        else:
            groups = [[n] for n in range(1, total + 1)]
        buffers = []
        for index, numbers in enumerate(groups, start=1):
            part = pymupdf.open()
            for number in numbers:
                part.insert_pdf(doc, from_page=number - 1, to_page=number - 1)
            data = part.tobytes(garbage=3, deflate=True)
            part.close()
            name = f"partie-{index:02d}.pdf"
            buffers.append((name, data))
    finally:
        doc.close()

    if len(buffers) == 1:
        with open(dst, "wb") as fh:
            fh.write(buffers[0][1])
        return {"files": 1, "zip": False}

    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in buffers:
            zf.writestr(name, data)
    return {"files": len(buffers), "zip": True}


def compress_pdf(src: str, dst: str, level: str = "moyen") -> dict:
    before = os.path.getsize(src)
    doc = pymupdf.open(src)
    try:
        if level in ("fort", "moyen"):
            # recompression des images en JPEG + nettoyage de la structure
            quality = 55 if level == "fort" else 72
            max_dim = 1400 if level == "fort" else 2000
            for page in doc:
                for img in page.get_images(full=True):
                    xref = img[0]
                    try:
                        pix = pymupdf.Pixmap(doc, xref)
                        if pix.n - pix.alpha >= 4:
                            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                        if max(pix.width, pix.height) > max_dim:
                            ratio = max_dim / max(pix.width, pix.height)
                            pix = pymupdf.Pixmap(
                                pix, int(pix.width * ratio), int(pix.height * ratio), None)
                        data = pix.tobytes("jpeg", jpg_quality=quality)
                        doc.update_stream(xref, data)
                    except Exception:
                        continue
        doc.save(dst, garbage=4, deflate=True, deflate_images=True,
                 deflate_fonts=True, clean=True)
    finally:
        doc.close()
    after = os.path.getsize(dst)
    return {"before": before, "after": after,
            "ratio": round(100 * (1 - after / max(before, 1)), 1)}


def rotate_pdf(src: str, dst: str, angle: int = 90, spec: str = "") -> dict:
    doc = pymupdf.open(src)
    try:
        numbers = set(parse_ranges(spec, doc.page_count))
        for index in range(doc.page_count):
            if index + 1 in numbers:
                page = doc[index]
                page.set_rotation((page.rotation + int(angle)) % 360)
        doc.save(dst, garbage=3, deflate=True)
        return {"pages": len(numbers)}
    finally:
        doc.close()


def watermark_pdf(src: str, dst: str, text: str, opacity: float = 0.16,
                  angle: int = 45, size: int = 52) -> dict:
    """Filigrane diagonal centré, semi-transparent, sur toutes les pages."""
    doc = pymupdf.open(src)
    try:
        for page in doc:
            rect = page.rect
            # réduit la taille si le texte est plus long que la page
            text_width = pymupdf.get_text_length(text, fontname="hebo", fontsize=size)
            max_width = (rect.width ** 2 + rect.height ** 2) ** 0.5 * 0.72
            font_size = size
            if text_width > max_width:
                font_size = max(10.0, size * max_width / text_width)
                text_width = pymupdf.get_text_length(text, fontname="hebo",
                                                     fontsize=font_size)
            pivot = pymupdf.Point(rect.width / 2, rect.height / 2)
            # le texte est déposé centré sur le pivot, puis tourné autour de lui
            start = pymupdf.Point(pivot.x - text_width / 2,
                                  pivot.y + font_size * 0.35)
            page.insert_text(
                start, text, fontsize=font_size, fontname="hebo",
                color=(0.45, 0.5, 0.6), fill_opacity=opacity,
                morph=(pivot, pymupdf.Matrix(angle)), overlay=True,
            )
        doc.save(dst, garbage=3, deflate=True)
        return {"pages": doc.page_count}
    finally:
        doc.close()


def protect_pdf(src: str, dst: str, user_pw: str, owner_pw: str = "") -> dict:
    doc = pymupdf.open(src)
    try:
        perm = int(
            pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_COPY | pymupdf.PDF_PERM_ACCESSIBILITY
        )
        doc.save(dst, encryption=pymupdf.PDF_ENCRYPT_AES_256,
                 user_pw=user_pw, owner_pw=owner_pw or user_pw, permissions=perm,
                 garbage=3, deflate=True)
        return {"encrypted": True}
    finally:
        doc.close()


def unlock_pdf(src: str, dst: str, password: str = "") -> dict:
    doc = pymupdf.open(src)
    try:
        if doc.is_encrypted and not doc.authenticate(password):
            raise ValueError("Mot de passe incorrect.")
        doc.save(dst, garbage=3, deflate=True, encryption=pymupdf.PDF_ENCRYPT_NONE)
        return {"unlocked": True}
    finally:
        doc.close()
