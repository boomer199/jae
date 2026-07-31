"""Pure in-place DOCX rephrase engine (no AI, no DB): parses paragraph text with a bullet
hint, then rewrites approved paragraphs into run-0 -- preserving its formatting and leaving
every other property untouched -- for pixel-identical résumés. v1-simplified: a bold
lead-in split across runs collapses onto run-0's formatting; the AI folds any label in."""

from io import BytesIO
from typing import TypedDict

from docx import Document
from docx.text.paragraph import Paragraph as _DocxParagraph

_BULLET_GLYPHS = ("•", "◦", "▪", "‣", "-", "*")


class Paragraph(TypedDict):
    index: int
    text: str
    is_bulletish: bool


def _is_bulletish(paragraph: _DocxParagraph) -> bool:
    """List style (built-in or custom "List"/"Bullet" style) or a leading bullet glyph --
    a conservative hint only; python-docx exposes no reliable "is this a list item" flag."""
    style_name = paragraph.style.name if paragraph.style is not None else None
    if style_name and ("list" in style_name.lower() or "bullet" in style_name.lower()):
        return True
    p_pr = paragraph._p.pPr
    if p_pr is not None and p_pr.numPr is not None:
        return True
    return paragraph.text.lstrip().startswith(_BULLET_GLYPHS)


def parse_paragraphs(docx_bytes: bytes) -> list[Paragraph]:
    """Every top-level body paragraph, in order, with its index/text/bullet hint. python-docx's
    `document.paragraphs` excludes paragraphs inside tables/headers/footers, so a table-based
    (multi-column) résumé's cells aren't covered -- fine for the supported single-column layout."""
    document = Document(BytesIO(docx_bytes))
    return [
        {"index": index, "text": paragraph.text, "is_bulletish": _is_bulletish(paragraph)}
        for index, paragraph in enumerate(document.paragraphs)
    ]


def apply_rephrasings(docx_bytes: bytes, rephrasings: dict[int, str]) -> bytes:
    """Set each targeted paragraph's text to its new value, writing it into run-0 (keeping
    run-0's font/bold/size/etc.) and blanking any later runs' text -- runs are never added
    or removed, and paragraph/section properties (style, indent, numbering, margins) are
    never touched. Indices absent from the document are ignored."""
    document = Document(BytesIO(docx_bytes))
    paragraphs = document.paragraphs
    for index, new_text in rephrasings.items():
        if not (0 <= index < len(paragraphs)):
            continue
        runs = paragraphs[index].runs
        if not runs:
            paragraphs[index].add_run(new_text)
            continue
        runs[0].text = new_text
        for run in runs[1:]:
            run.text = ""
    buf = BytesIO()
    document.save(buf)
    return buf.getvalue()
