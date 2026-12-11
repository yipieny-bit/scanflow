"""Rend PDF depuis du texte brut, du Markdown ou du HTML (sans dépendance externe)."""
from __future__ import annotations

import html as html_lib
import re
from html.parser import HTMLParser
from typing import List, Tuple

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (BaseDocTemplate, Frame, PageBreak, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

from .docx2pdf import BASE_FONT, _escape, _register_fonts

BODY_FONT = "Helvetica"


def _fonts() -> Tuple[str, str]:
    _register_fonts()
    if BASE_FONT != "Helvetica":
        return BASE_FONT, f"{BASE_FONT}-Bold"
    return "Helvetica", "Helvetica-Bold"


def _styles() -> dict:
    normal_font, bold_font = _fonts()
    base = ParagraphStyle("tbase", fontName=normal_font, fontSize=10.8, leading=15.6,
                          spaceAfter=6, textColor=colors.HexColor("#16202f"))
    styles = {"normal": base, "code": ParagraphStyle(
        "code", parent=base, fontName="Courier", fontSize=9, leading=12.5,
        backColor=colors.HexColor("#f4f5f7"), borderPadding=5, leftIndent=8),
        "quote": ParagraphStyle("quote", parent=base, leftIndent=16,
                                textColor=colors.HexColor("#4a5261"))}
    sizes = {1: 24, 2: 19, 3: 15.5, 4: 13, 5: 12, 6: 11}
    for level, size in sizes.items():
        styles[f"h{level}"] = ParagraphStyle(
            f"th{level}", parent=base, fontName=bold_font, fontSize=size,
            leading=size * 1.32, spaceBefore=12, spaceAfter=7,
        )
    return styles


def _inline_md(text: str) -> str:
    out = _escape(text)
    out = re.sub(r"`([^`]+)`", r'<font face="Courier" backColor="#f2f3f5">\1</font>', out)
    out = re.sub(r"\*\*\*(.+?)\*\*\*", r"<b><i>\1</i></b>", out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", out)
    out = re.sub(r"__(.+?)__", r"<b>\1</b>", out)
    out = re.sub(r"~~(.+?)~~", r"<strike>\1</strike>", out)
    out = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<link href="\2" color="#2b5cff">\1</link>', out)
    return out


def markdown_flowables(text: str) -> List[object]:
    styles = _styles()
    story: List[object] = []
    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            i += 1
            block = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1
            for chunk in block:
                story.append(Paragraph(_escape(chunk).replace(" ", "&nbsp;") or "&nbsp;",
                                       styles["code"]))
            story.append(Spacer(1, 6))
            continue

        if re.match(r"^(\*\s*){3,}$|^(-\s*){3,}$|^(_\s*){3,}$", stripped):
            story.append(Spacer(1, 6))
            i += 1
            continue

        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            level = len(m.group(1))
            story.append(Paragraph(_inline_md(m.group(2).strip()), styles[f"h{level}"]))
            i += 1
            continue

        if stripped.startswith(">"):
            story.append(Paragraph(_inline_md(stripped.lstrip("> ")), styles["quote"]))
            i += 1
            continue

        m = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", line)
        if m:
            indent = len(m.group(1))
            marker = m.group(2)
            bullet = "&bull;" if marker in "-*+" else marker
            style = Paragraph(
                f"{bullet}&nbsp;&nbsp;{_inline_md(m.group(3))}",
                ParagraphStyle(
                    "li", parent=styles["normal"], leftIndent=14 + indent * 12,
                    bulletIndent=indent, spaceAfter=3,
                ),
            )
            story.append(style)
            i += 1
            continue

        if stripped.startswith("|") and stripped.count("|") >= 2:
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                raw = lines[i].strip().strip("|")
                if not re.match(r"^[\s:\-|]+$", raw):
                    rows.append([Paragraph(_inline_md(c.strip()), styles["normal"])
                                 for c in raw.split("|")])
                i += 1
            if rows:
                ncols = max(len(r) for r in rows)
                rows = [r + [Paragraph("", styles["normal"])] * (ncols - len(r)) for r in rows]
                table = Table(rows, repeatRows=1)
                table.setStyle(TableStyle([
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#c6cad2")),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eff1f5")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]))
                story.append(table)
                story.append(Spacer(1, 8))
            continue

        if not stripped:
            i += 1
            continue

        # paragraphe : regroupement des lignes consécutives
        buffer = [stripped]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(
                r"^(#{1,6}\s|\s*([-*+]|\d+[.)])\s|>|\||```)", lines[i].strip()):
            buffer.append(lines[i].strip())
            i += 1
        story.append(Paragraph(_inline_md(" ".join(buffer)), styles["normal"]))
    return story


class _HTMLFlowParser(HTMLParser):
    """Convertit un HTML simple en flux reportlab."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.styles = _styles()
        self.story: List[object] = []
        self.buffer: List[str] = []
        self.mode: str = "p"
        self.list_stack: List[str] = []

    def _flush(self) -> None:
        text = "".join(self.buffer)
        self.buffer = []
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return
        if self.mode in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.story.append(Paragraph(_escape(text), self.styles[self.mode]))
        elif self.mode == "li":
            prefix = "&bull;" if (self.list_stack and self.list_stack[-1] == "ul") else "1."
            self.story.append(Paragraph(f"{prefix}&nbsp;&nbsp;{_escape(text)}", self.styles["normal"]))
        elif self.mode == "pre":
            self.story.append(Paragraph(_escape(text).replace(" ", "&nbsp;"), self.styles["code"]))
        else:
            self.story.append(Paragraph(_escape(text), self.styles["normal"]))

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "pre", "blockquote"):
            self._flush()
            self.mode = tag if tag != "blockquote" else "p"
            if tag in ("ul", "ol"):
                self.list_stack.append(tag)
        elif tag in ("ul", "ol"):
            self.list_stack.append(tag)
        elif tag == "br":
            self.buffer.append(" ")
        elif tag in ("strong", "b"):
            self.buffer.append("<b>")
        elif tag in ("em", "i"):
            self.buffer.append("<i>")

    def handle_endtag(self, tag):
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "pre"):
            self._flush()
            self.mode = "p"
        elif tag in ("ul", "ol") and self.list_stack:
            self.list_stack.pop()
        elif tag in ("strong", "b"):
            self.buffer.append("</b>")
        elif tag in ("em", "i"):
            self.buffer.append("</i>")

    def handle_data(self, data):
        self.buffer.append(data)

    def result(self) -> List[object]:
        self._flush()
        return self.story


def html_flowables(text: str) -> List[object]:
    parser = _HTMLFlowParser()
    parser.feed(text)
    story = parser.result()
    for _ in range(0, len(story)):
        break
    return story


def text_flowables(text: str) -> List[object]:
    styles = _styles()
    story: List[object] = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        if block.strip():
            lines = [line for line in block.split("\n")]
            joined = "<br/>".join(_escape(line) for line in lines)
            story.append(Paragraph(joined, styles["normal"]))
    return story


def build_pdf(story: List[object], out_path: str, title: str = "Document") -> None:
    if not story:
        story = [Paragraph("(document vide)", _styles()["normal"])]
    doc = BaseDocTemplate(
        out_path, pagesize=A4, leftMargin=2.2 * cm, rightMargin=2.2 * cm,
        topMargin=2.0 * cm, bottomMargin=2.0 * cm, title=title,
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="body",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="main", frames=[frame])])
    doc.build(story)
