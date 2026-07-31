"""Tests for the Phase 7 DOCX->PDF render + page-count foundation: page_count always runs
against a committed fixture PDF; the real soffice conversion is skipped when LibreOffice
isn't installed on the machine.
"""

from io import BytesIO
from pathlib import Path

import pytest
from docx import Document

from jae.materials import render

FIXTURES = Path(__file__).parent / "fixtures"


def _one_page_docx_bytes() -> bytes:
    document = Document()
    document.add_paragraph("A single short paragraph -- enough for one page of résumé text.")
    buf = BytesIO()
    document.save(buf)
    return buf.getvalue()


def test_page_count_on_committed_fixture() -> None:
    pdf_bytes = (FIXTURES / "one_page.pdf").read_bytes()
    assert render.page_count(pdf_bytes) == 1


def test_soffice_available_returns_bool() -> None:
    assert isinstance(render.soffice_available(), bool)


@pytest.mark.skipif(not render.soffice_available(), reason="LibreOffice (soffice) not installed")
def test_docx_to_pdf_renders_one_page() -> None:
    pdf_bytes = render.docx_to_pdf(_one_page_docx_bytes())
    assert pdf_bytes.startswith(b"%PDF")
    assert render.page_count(pdf_bytes) == 1


@pytest.mark.skipif(not render.soffice_available(), reason="LibreOffice (soffice) not installed")
def test_docx_to_pdf_raises_render_error_on_garbage_input() -> None:
    with pytest.raises(render.RenderError):
        render.docx_to_pdf(b"not a real docx file")
