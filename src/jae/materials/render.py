"""DOCX->PDF rendering via a headless LibreOffice subprocess, plus PDF page counting -- the
Phase 7 foundation AI-tailored résumés/cover letters get rendered through before a
page-count gate accepts them.
"""

import shutil
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader

_CONVERT_TIMEOUT_SECONDS = 60


class RenderError(Exception):
    """Raised when the soffice DOCX->PDF conversion fails or produces no output file."""


def soffice_available() -> bool:
    """True if a `soffice` (LibreOffice) binary is on PATH -- lets tests/callers skip the
    real render when LibreOffice isn't installed on this machine."""
    return shutil.which("soffice") is not None


def docx_to_pdf(docx_bytes: bytes) -> bytes:
    """Convert a DOCX (as bytes) to PDF (as bytes) via headless LibreOffice.

    Runs in a unique temp dir with a private -env:UserInstallation profile so concurrent
    renders don't collide over LibreOffice's shared user profile lock. Raises RenderError
    on a non-zero exit, a timeout, or a missing output file.
    """
    with tempfile.TemporaryDirectory(prefix="jae-render-") as tmp_dir:
        tmp_path = Path(tmp_dir)
        docx_path = tmp_path / "input.docx"
        docx_path.write_bytes(docx_bytes)
        profile_dir = tmp_path / "profile"

        try:
            result = subprocess.run(
                [
                    "soffice",
                    "--headless",
                    "--norestore",
                    f"-env:UserInstallation=file://{profile_dir}",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(tmp_path),
                    str(docx_path),
                ],
                capture_output=True,
                timeout=_CONVERT_TIMEOUT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RenderError(
                f"soffice conversion timed out after {_CONVERT_TIMEOUT_SECONDS}s"
            ) from exc

        pdf_path = tmp_path / "input.pdf"
        if result.returncode != 0 or not pdf_path.exists():
            stderr = result.stderr.decode("utf-8", errors="replace").strip()
            raise RenderError(f"soffice conversion failed (exit {result.returncode}): {stderr}")
        return pdf_path.read_bytes()


def page_count(pdf_bytes: bytes) -> int:
    """Number of pages in a PDF (as bytes), via pypdf."""
    reader = PdfReader(BytesIO(pdf_bytes))
    return len(reader.pages)
