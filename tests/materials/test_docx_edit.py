"""Tests for the pure in-place DOCX rephrase engine: paragraph parsing/bullet hints, and
run-0-preserving text rewrites that leave paragraph count, styles, and formatting untouched."""

from io import BytesIO

from docx import Document
from docx.shared import Pt

from jae.materials import docx_edit


def _build_docx_bytes() -> bytes:
    document = Document()
    document.add_heading("Résumé", level=1)

    bold_lead = document.add_paragraph(style="List Bullet")
    lead_run = bold_lead.add_run("Led: ")
    lead_run.bold = True
    lead_run.font.name = "Georgia"
    lead_run.font.size = Pt(13)
    bold_lead.add_run("shipped feature X")

    document.add_paragraph("Plain bullet one", style="List Bullet")
    document.add_paragraph("Plain bullet two", style="List Bullet")

    buf = BytesIO()
    document.save(buf)
    return buf.getvalue()


def test_parse_paragraphs_returns_index_text_and_bulletish_hint() -> None:
    result = docx_edit.parse_paragraphs(_build_docx_bytes())

    assert result == [
        {"index": 0, "text": "Résumé", "is_bulletish": False},
        {"index": 1, "text": "Led: shipped feature X", "is_bulletish": True},
        {"index": 2, "text": "Plain bullet one", "is_bulletish": True},
        {"index": 3, "text": "Plain bullet two", "is_bulletish": True},
    ]


def test_apply_rephrasings_changes_only_targeted_paragraph_and_preserves_formatting() -> None:
    original_bytes = _build_docx_bytes()

    new_bytes = docx_edit.apply_rephrasings(original_bytes, {2: "New text"})
    document = Document(BytesIO(new_bytes))
    paragraphs = document.paragraphs

    # Paragraph count and heading are unchanged.
    assert len(paragraphs) == 4
    assert paragraphs[0].text == "Résumé"
    assert paragraphs[0].style is not None
    assert paragraphs[0].style.name == "Heading 1"

    # Only paragraph 2 changed.
    assert paragraphs[1].text == "Led: shipped feature X"
    assert paragraphs[2].text == "New text"
    assert paragraphs[3].text == "Plain bullet two"

    # Styles/list membership untouched.
    assert paragraphs[1].style is not None
    assert paragraphs[1].style.name == "List Bullet"
    assert paragraphs[2].style is not None
    assert paragraphs[2].style.name == "List Bullet"

    # run-0 formatting on the untouched bold-lead paragraph is preserved.
    lead_run = paragraphs[1].runs[0]
    assert lead_run.bold is True
    assert lead_run.font.name == "Georgia"
    assert lead_run.font.size is not None
    assert lead_run.font.size.pt == 13


def test_apply_rephrasings_writes_into_run_zero_and_blanks_later_runs() -> None:
    original_bytes = _build_docx_bytes()

    # Rephrase the bold-lead bullet (paragraph 1) itself: run-0's bold/font must survive.
    new_bytes = docx_edit.apply_rephrasings(original_bytes, {1: "Shipped feature X end to end"})
    document = Document(BytesIO(new_bytes))
    paragraph = document.paragraphs[1]

    assert paragraph.text == "Shipped feature X end to end"
    assert len(paragraph.runs) == 2
    assert paragraph.runs[0].text == "Shipped feature X end to end"
    assert paragraph.runs[1].text == ""
    assert paragraph.runs[0].bold is True
    assert paragraph.runs[0].font.name == "Georgia"
    assert paragraph.runs[0].font.size is not None
    assert paragraph.runs[0].font.size.pt == 13


def test_apply_rephrasings_ignores_nonexistent_index() -> None:
    original_bytes = _build_docx_bytes()

    new_bytes = docx_edit.apply_rephrasings(original_bytes, {99: "Should be ignored"})
    document = Document(BytesIO(new_bytes))
    paragraphs = document.paragraphs

    assert len(paragraphs) == 4
    assert [p.text for p in paragraphs] == [
        "Résumé",
        "Led: shipped feature X",
        "Plain bullet one",
        "Plain bullet two",
    ]


def test_apply_rephrasings_on_empty_paragraph_adds_run() -> None:
    document = Document()
    document.add_heading("Résumé", level=1)
    document.add_paragraph()  # a zero-run (empty) paragraph
    buf = BytesIO()
    document.save(buf)

    out = docx_edit.apply_rephrasings(buf.getvalue(), {1: "Now filled in"})
    result = Document(BytesIO(out))
    assert len(result.paragraphs) == 2  # paragraph count unchanged
    assert result.paragraphs[1].text == "Now filled in"
