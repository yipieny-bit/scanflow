"""Convertit un document Word (.docx) en PDF fidèle (reportlab), sans LibreOffice.

Supporte : titres, gras/italique/souligné, couleurs, alignements, listes à puces et
numérotées, images, tableaux, sauts de page, marges et format de page.
"""
from __future__ import annotations

import io
from typing import Iterable, List, Optional

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, mm
from reportlab.platypus import (
    BaseDocTemplate, Frame, Image, KeepTogether, ListFlowable, ListItem,
    PageBreak, PageTemplate, Paragraph as RLParagraph, Spacer, Table as RLTable,
    TableStyle,
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.fonts import addMapping

import os

FONT_CANDIDATES = [
    ("DejaVuSans", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf"),
]
_FONTS_READY = False
BASE_FONT = "Helvetica"

ALIGN_MAP = {
    WD_ALIGN_PARAGRAPH.CENTER: TA_CENTER,
    WD_ALIGN_PARAGRAPH.RIGHT: TA_RIGHT,
    WD_ALIGN_PARAGRAPH.JUSTIFY: TA_JUSTIFY,
}


def _register_fonts() -> None:
    """Enregistre une police Unicode si elle est disponible (accents, € ...)."""
    global _FONTS_READY, BASE_FONT
    if _FONTS_READY:
        return
    for name, regular, bold, italic, bolditalic in FONT_CANDIDATES:
        if not all(os.path.exists(p) for p in (regular, bold, italic, bolditalic)):
            continue
        try:
            pdfmetrics.registerFont(TTFont(name, regular))
            pdfmetrics.registerFont(TTFont(f"{name}-Bold", bold))
            pdfmetrics.registerFont(TTFont(f"{name}-Italic", italic))
            pdfmetrics.registerFont(TTFont(f"{name}-BoldItalic", bolditalic))
            pdfmetrics.registerFontFamily(
                name, normal=name, bold=f"{name}-Bold",
                italic=f"{name}-Italic", boldItalic=f"{name}-BoldItalic",
            )
            addMapping(name, 0, 0, name)
            addMapping(name, 1, 0, f"{name}-Bold")
            addMapping(name, 0, 1, f"{name}-Italic")
            addMapping(name, 1, 1, f"{name}-BoldItalic")
            BASE_FONT = name
            break
        except Exception:
            continue
    _FONTS_READY = True


def _iter_blocks(parent) -> Iterable[object]:
    body = parent.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, parent)
        elif child.tag == qn("w:tbl"):
            yield Table(child, parent)


def _style_name(par: Paragraph) -> str:
    try:
        return (par.style.name or "").lower()
    except Exception:
        return ""


def _heading_level(par: Paragraph) -> int:
    name = _style_name(par)
    if name.startswith("heading") or name.startswith("titre"):
        digits = "".join(ch for ch in name if ch.isdigit())
        return int(digits) if digits else 1
    if name in ("title", "titre du document"):
        return 0
    return -1


def _is_list_item(par: Paragraph) -> Optional[str]:
    name = _style_name(par)
    num_pr = par._p.pPr.numPr if par._p.pPr is not None else None
    if num_pr is None and "list" not in name and "liste" not in name:
        return None
    if "number" in name or "numérot" in name or (num_pr is not None and _num_is_ordered(par)):
        return "number"
    return "bullet"


def _num_is_ordered(par: Paragraph) -> bool:
    """Regarde le format numFmt de la numérotation (decimal -> numéroté)."""
    try:
        num_id = par._p.pPr.numPr.numId.val
        numbering = par.part.numbering_part.element
        num = numbering.find(qn("w:num")).getparent().findall(qn("w:num"))
        target = None
        for n in num:
            if n.get(qn("w:numId")) == str(num_id):
                target = n
                break
        if target is None:
            return False
        abstract_id = target.find(qn("w:abstractNumId")).get(qn("w:val"))
        for absnum in numbering.findall(qn("w:abstractNum")):
            if absnum.get(qn("w:abstractNumId")) == abstract_id:
                lvl = absnum.find(qn("w:lvl"))
                if lvl is None:
                    return False
                fmt = lvl.find(qn("w:numFmt"))
                return fmt is not None and fmt.get(qn("w:val")) not in ("bullet", "none")
    except Exception:
        return False
    return False


def _run_color(run) -> Optional[colors.Color]:
    try:
        rgb = run.font.color.rgb
        if rgb is None:
            return None
        return colors.Color(int(str(rgb)[0:2], 16) / 255, int(str(rgb)[2:4], 16) / 255,
                            int(str(rgb)[4:6], 16) / 255)
    except Exception:
        return None


def _escape(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _run_markup(run, text: str, size_pt: float) -> str:
    chunk = _escape(text)
    if not chunk.strip():
        return chunk
    if run.bold:
        chunk = f"<b>{chunk}</b>"
    if run.italic:
        chunk = f"<i>{chunk}</i>"
    if run.underline:
        chunk = f"<u>{chunk}</u>"
    color = _run_color(run)
    if color is not None:
        hex_color = "#%02x%02x%02x" % (
            int(color.red * 255), int(color.green * 255), int(color.blue * 255))
        chunk = f'<font color="{hex_color}">{chunk}</font>'
    run_size = run.font.size.pt if run.font.size is not None else None
    if run_size and abs(run_size - size_pt) > 0.6:
        chunk = f'<font size="{run_size}">{chunk}</font>'
    return chunk


def _paragraph_images(par: Paragraph, max_width: float) -> List[Image]:
    images: List[Image] = []
    for run in par.runs:
        blips = run._element.findall(".//" + qn("a:blip"))
        for blip in blips:
            embed = blip.get(qn("r:embed"))
            if not embed:
                continue
            try:
                part = par.part.related_parts[embed]
                data = part.blob
                from PIL import Image as PILImage

                pil = PILImage.open(io.BytesIO(data))
                iw, ih = pil.size
                dpi = 96.0
                w = iw / dpi * 72.0
                h = ih / dpi * 72.0
                if w > max_width:
                    ratio = max_width / w
                    w, h = w * ratio, h * ratio
                if h > 640:
                    ratio = 640 / h
                    w, h = w * ratio, h * ratio
                images.append(Image(io.BytesIO(data), width=w, height=h))
            except Exception:
                continue
    return images


def _cell_text(cell) -> str:
    parts = []
    for p in cell.paragraphs:
        txt = "".join(r.text for r in p.runs).strip()
        if txt:
            parts.append(_escape(txt))
    return "<br/>".join(parts)


def _table_flowable(table: Table, avail_width: float) -> Optional[RLTable]:
    rows = []
    for row in table.rows:
        cells = [_cell_text(cell) for cell in row.cells]
        if any(c.strip() for c in cells):
            rows.append(cells)
    if not rows:
        return None
    ncols = max(len(r) for r in rows)
    rows = [r + [""] * (ncols - len(r)) for r in rows]
    data = [[RLParagraph(c or "", _cell_style()) for c in row] for row in rows]
    col_widths = None
    try:
        widths = []
        for col in table.columns:
            w = col.width
            if w is None:
                widths = []
                break
            widths.append(w.pt)
        if widths and len(widths) == ncols and sum(widths) > 10:
            scale = min(1.0, avail_width / sum(widths))
            col_widths = [w * scale for w in widths]
    except Exception:
        col_widths = None
    flow = RLTable(data, colWidths=col_widths, repeatRows=1 if len(rows) > 2 else 0)
    flow.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#b7bcc4")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f3f7")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return flow


def _cell_style() -> ParagraphStyle:
    return ParagraphStyle("cell", fontName=BASE_FONT, fontSize=9.5, leading=12.5)


def _build_styles() -> dict:
    styles = {}
    base = ParagraphStyle(
        "base", fontName=BASE_FONT, fontSize=10.5, leading=15,
        spaceAfter=5, textColor=colors.HexColor("#1c2330"),
    )
    styles["normal"] = base
    sizes = {0: (26, 32), 1: (19, 24), 2: (16, 21), 3: (13.5, 18), 4: (12, 16), 5: (11, 15)}
    for level, (size, leading) in sizes.items():
        styles[f"h{level}"] = ParagraphStyle(
            f"h{level}", parent=base, fontName=f"{BASE_FONT}-Bold" if BASE_FONT != "Helvetica" else "Helvetica-Bold",
            fontSize=size, leading=leading, spaceBefore=12 if level else 6, spaceAfter=6,
        )
    return styles


def docx_to_pdf(docx_path: str, pdf_path: str) -> None:
    _register_fonts()
    document = Document(docx_path)

    section = document.sections[0]
    page_w = section.page_width.pt if section.page_width else A4[0]
    page_h = section.page_height.pt if section.page_height else A4[1]
    if page_w < 100 or page_h < 100:
        page_w, page_h = A4
    left = section.left_margin.pt if section.left_margin else 2.2 * cm
    right = section.right_margin.pt if section.right_margin else 2.2 * cm
    top = section.top_margin.pt if section.top_margin else 2.0 * cm
    bottom = section.bottom_margin.pt if section.bottom_margin else 2.0 * cm
    avail_w = page_w - left - right

    styles = _build_styles()
    story: List[object] = []

    list_counters: dict = {}

    for block in _iter_blocks(document):
        if isinstance(block, Table):
            flow = _table_flowable(block, avail_w)
            if flow is not None:
                story.append(Spacer(1, 4))
                story.append(flow)
                story.append(Spacer(1, 8))
            continue

        par: Paragraph = block
        text = "".join(run.text for run in par.runs) or par.text

        # saut de page explicite
        if par._p.findall(".//" + qn("w:br")):
            for br in par._p.findall(".//" + qn("w:br")):
                if br.get(qn("w:type")) == "page":
                    story.append(PageBreak())

        images = _paragraph_images(par, avail_w)
        for img in images:
            story.append(img)
            story.append(Spacer(1, 6))

        if not text.strip():
            if images:
                continue
            story.append(Spacer(1, 6))
            continue

        level = _heading_level(par)
        style_key = f"h{min(level, 5)}" if level >= 0 else "normal"
        style = ParagraphStyle(f"p{len(story)}", parent=styles[style_key])

        align = ALIGN_MAP.get(par.alignment)
        if align:
            style.alignment = align

        # retrait / espacement
        if par.paragraph_format.left_indent is not None:
            style.leftIndent = min(par.paragraph_format.left_indent.pt, avail_w / 2)
        if par.paragraph_format.space_before is not None:
            style.spaceBefore = par.paragraph_format.space_before.pt
        if par.paragraph_format.space_after is not None:
            style.spaceAfter = par.paragraph_format.space_after.pt
        if par.paragraph_format.line_spacing and isinstance(par.paragraph_format.line_spacing, float):
            style.leading = max(style.leading, style.fontSize * 1.42 * par.paragraph_format.line_spacing)

        base_size = style.fontSize
        markup = "".join(_run_markup(run, run.text, base_size) for run in par.runs)
        markup = markup or _escape(text)
        markup = markup.replace("\t", "&nbsp;&nbsp;&nbsp;&nbsp;")

        list_kind = _is_list_item(par)
        if level >= 0:
            styles_for_heading = style
            flow = RLParagraph(markup, styles_for_heading)
            story.append(flow)
        elif list_kind == "number":
            key = id(par._p.pPr.numPr) if par._p.pPr is not None and par._p.pPr.numPr is not None else "n"
            list_counters[key] = list_counters.get(key, 0) + 1
            style.leftIndent = max(style.leftIndent, 18)
            style.bulletIndent = 8
            story.append(RLParagraph(f"{list_counters[key]}. {markup}", style))
        elif list_kind == "bullet":
            style.leftIndent = max(style.leftIndent, 18)
            story.append(RLParagraph(f"&bull;&nbsp;&nbsp;{markup}", style))
        else:
            for key in list(list_counters):
                list_counters[key] = 0
            story.append(RLParagraph(markup, style))

    doc = BaseDocTemplate(
        pdf_path, pagesize=(page_w, page_h),
        leftMargin=left, rightMargin=right, topMargin=top, bottomMargin=bottom,
        title=document.core_properties.title or "Document",
        author=document.core_properties.author or "",
    )
    frame = Frame(left, bottom, avail_w, page_h - top - bottom, id="body",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="main", frames=[frame])])

    if not story:
        story = [RLParagraph("(document vide)", styles["normal"])]
    doc.build(story)
