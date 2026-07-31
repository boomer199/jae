"""DOCX->PDF rendering via a headless LibreOffice subprocess, plus PDF page counting -- the
Phase 7 foundation AI-tailored résumés/cover letters get rendered through before a
page-count gate accepts them."""

import contextlib
import os
import shutil
import signal
import subprocess
import tempfile
import threading
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

_CONVERT_TIMEOUT_SECONDS = 60

# Global cap on concurrent soffice subprocesses -- many simultaneous materials generations
# (résumé + cover letter runs across users) must never spawn unbounded LibreOffice processes
# and OOM the 2GB box. Module-level so it's shared across every caller/thread in this process.
_MAX_CONCURRENT_RENDERS = 2
_render_semaphore = threading.Semaphore(_MAX_CONCURRENT_RENDERS)


class RenderError(Exception):
    """Raised when the soffice DOCX->PDF conversion fails or produces no output file."""


def soffice_available() -> bool:
    """True if a `soffice` (LibreOffice) binary is on PATH -- lets tests/callers skip the
    real render when LibreOffice isn't installed on this machine."""
    return shutil.which("soffice") is not None


def docx_to_pdf(docx_bytes: bytes) -> bytes:
    """Convert a DOCX (as bytes) to PDF (as bytes) via headless LibreOffice.

    Runs in a unique temp dir with a private -env:UserInstallation profile so concurrent
    renders don't collide over LibreOffice's shared user profile lock. soffice runs in its
    own process group (start_new_session=True) so a timeout can kill the whole group -- not
    just the direct child -- avoiding orphaned soffice.bin workers. Raises RenderError on a
    non-zero exit, a timeout, a missing/empty output file, or any OSError along the way
    (missing soffice binary, disk-full temp-file I/O). Blocks on `_render_semaphore` first so
    at most `_MAX_CONCURRENT_RENDERS` soffice processes ever run at once across this process.
    """
    with _render_semaphore:
        return _convert(docx_bytes)


def _convert(docx_bytes: bytes) -> bytes:
    """The actual soffice invocation, run while `docx_to_pdf` holds `_render_semaphore`."""
    with tempfile.TemporaryDirectory(prefix="jae-render-") as tmp_dir:
        tmp_path = Path(tmp_dir)
        docx_path = tmp_path / "input.docx"
        pdf_path = tmp_path / "input.pdf"
        profile_dir = tmp_path / "profile"

        try:
            docx_path.write_bytes(docx_bytes)
        except OSError as exc:
            raise RenderError(f"failed to write input DOCX to temp dir: {exc}") from exc

        try:
            process = subprocess.Popen(
                [
                    "soffice",
                    "--headless",
                    "--norestore",
                    f"-env:UserInstallation={profile_dir.as_uri()}",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(tmp_path),
                    str(docx_path),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
            )
        except OSError as exc:
            raise RenderError(f"failed to launch soffice: {exc}") from exc

        try:
            _stdout, stderr = process.communicate(timeout=_CONVERT_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired as exc:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            process.communicate()
            raise RenderError(
                f"soffice conversion timed out after {_CONVERT_TIMEOUT_SECONDS}s"
            ) from exc

        try:
            output_size = pdf_path.stat().st_size
        except OSError:
            output_size = 0

        if process.returncode != 0 or output_size == 0:
            stderr_text = stderr.decode("utf-8", errors="replace").strip()
            raise RenderError(
                f"soffice conversion failed (exit {process.returncode}): {stderr_text}"
            )

        try:
            return pdf_path.read_bytes()
        except OSError as exc:
            raise RenderError(f"failed to read rendered output PDF: {exc}") from exc


def page_count(pdf_bytes: bytes) -> int:
    """Number of pages in a PDF (as bytes), via pypdf. Raises RenderError on corrupt/empty
    bytes pypdf can't parse, instead of leaking a pypdf-internal exception type."""
    try:
        reader = PdfReader(BytesIO(pdf_bytes))
        return len(reader.pages)
    except PyPdfError as exc:
        raise RenderError(f"failed to read PDF for page count: {exc}") from exc
