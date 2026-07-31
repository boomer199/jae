"""Tests for the Phase 7 DOCX->PDF render + page-count foundation: page_count always runs
against a committed fixture PDF; the real soffice conversion is skipped when LibreOffice
isn't installed on the machine."""

import subprocess
import threading
import time
from io import BytesIO
from pathlib import Path
from typing import Any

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


def _outdir_from_cmd(cmd: list[str]) -> Path:
    return Path(cmd[cmd.index("--outdir") + 1])


class _FakePopen:
    """Stand-in for subprocess.Popen that mimics a completed soffice run: optionally writes
    an output PDF, then returns a fixed exit code from communicate()."""

    def __init__(
        self,
        cmd: list[str],
        *,
        returncode: int = 0,
        stderr_bytes: bytes = b"",
        write_pdf: bool = True,
        pdf_bytes: bytes = b"%PDF-1.4 fake rendered pdf",
    ) -> None:
        self.cmd = cmd
        self.pid = 4242
        self.returncode = returncode
        self._stderr = stderr_bytes
        if write_pdf:
            (_outdir_from_cmd(cmd) / "input.pdf").write_bytes(pdf_bytes)

    def communicate(self, timeout: float | None = None) -> tuple[bytes, bytes]:
        return (b"", self._stderr)


def _fake_popen_factory(
    *,
    returncode: int = 0,
    stderr_bytes: bytes = b"",
    write_pdf: bool = True,
    pdf_bytes: bytes = b"%PDF-1.4 fake rendered pdf",
    on_call: Any = None,
) -> Any:
    """Builds a `subprocess.Popen`-shaped callable backed by `_FakePopen`, keeping the real
    Popen kwargs (stdin/stdout/stderr=PIPE/DEVNULL, start_new_session) separate from the
    fake's own behavior config -- forwarding them all through would collide on `stderr`."""

    def _popen(cmd: list[str], **real_kwargs: Any) -> _FakePopen:
        if on_call is not None:
            on_call(cmd, real_kwargs)
        return _FakePopen(
            cmd,
            returncode=returncode,
            stderr_bytes=stderr_bytes,
            write_pdf=write_pdf,
            pdf_bytes=pdf_bytes,
        )

    return _popen


def test_docx_to_pdf_caps_concurrent_soffice_processes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """5 renders fired at once must never have more than `_MAX_CONCURRENT_RENDERS` soffice
    subprocesses live at the same time -- the module-level semaphore serializes the rest."""
    lock = threading.Lock()
    counters = {"active": 0, "max_active": 0}

    class _SlowFakePopen(_FakePopen):
        def communicate(self, timeout: float | None = None) -> tuple[bytes, bytes]:
            time.sleep(0.05)
            with lock:
                counters["active"] -= 1
            return super().communicate(timeout)

    def _popen(cmd: list[str], **real_kwargs: Any) -> _SlowFakePopen:
        with lock:
            counters["active"] += 1
            counters["max_active"] = max(counters["max_active"], counters["active"])
        return _SlowFakePopen(cmd)

    monkeypatch.setattr(render.subprocess, "Popen", _popen)

    threads = [
        threading.Thread(target=lambda: render.docx_to_pdf(_one_page_docx_bytes()))
        for _ in range(5)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert counters["max_active"] <= render._MAX_CONCURRENT_RENDERS


def test_page_count_on_committed_fixture() -> None:
    pdf_bytes = (FIXTURES / "one_page.pdf").read_bytes()
    assert render.page_count(pdf_bytes) == 1


def test_soffice_available_true_when_which_finds_binary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(render.shutil, "which", lambda name: "/usr/bin/soffice")
    assert render.soffice_available() is True


def test_soffice_available_false_when_which_finds_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(render.shutil, "which", lambda name: None)
    assert render.soffice_available() is False


def test_docx_to_pdf_success_launches_with_process_group_and_safe_stdin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def _on_call(cmd: list[str], real_kwargs: dict[str, Any]) -> None:
        captured["cmd"] = cmd
        captured["kwargs"] = real_kwargs

    monkeypatch.setattr(render.subprocess, "Popen", _fake_popen_factory(on_call=_on_call))
    result = render.docx_to_pdf(_one_page_docx_bytes())

    assert result == b"%PDF-1.4 fake rendered pdf"
    assert captured["kwargs"]["start_new_session"] is True
    assert captured["kwargs"]["stdin"] == subprocess.DEVNULL
    profile_arg = next(a for a in captured["cmd"] if a.startswith("-env:UserInstallation="))
    expected_profile_dir = Path(captured["cmd"][-1]).parent / "profile"
    assert profile_arg == f"-env:UserInstallation={expected_profile_dir.as_uri()}"


def test_docx_to_pdf_raises_render_error_on_timeout_and_kills_process_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    killed: dict[str, Any] = {}

    class _FakeTimeoutPopen:
        def __init__(self, cmd: list[str], **kwargs: Any) -> None:
            self.pid = 9999
            self._calls = 0

        def communicate(self, timeout: float | None = None) -> tuple[bytes, bytes]:
            self._calls += 1
            if self._calls == 1:
                raise subprocess.TimeoutExpired(cmd="soffice", timeout=timeout)
            return (b"", b"")

    def _fake_getpgid(pid: int) -> int:
        killed["getpgid_pid"] = pid
        return pid

    def _fake_killpg(pgid: int, sig: int) -> None:
        killed["killpg_pgid"] = pgid
        killed["killpg_sig"] = sig

    monkeypatch.setattr(render.subprocess, "Popen", _FakeTimeoutPopen)
    monkeypatch.setattr(render.os, "getpgid", _fake_getpgid)
    monkeypatch.setattr(render.os, "killpg", _fake_killpg)

    with pytest.raises(render.RenderError, match="timed out"):
        render.docx_to_pdf(_one_page_docx_bytes())

    assert killed["getpgid_pid"] == 9999
    assert killed["killpg_pgid"] == 9999
    assert killed["killpg_sig"] == render.signal.SIGKILL


def test_docx_to_pdf_raises_render_error_when_soffice_binary_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _raise_not_found(cmd: list[str], **kwargs: Any) -> None:
        raise FileNotFoundError("soffice: no such file or directory")

    monkeypatch.setattr(render.subprocess, "Popen", _raise_not_found)

    with pytest.raises(render.RenderError):
        render.docx_to_pdf(_one_page_docx_bytes())


def test_docx_to_pdf_raises_render_error_on_nonzero_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        render.subprocess,
        "Popen",
        _fake_popen_factory(returncode=1, stderr_bytes=b"conversion failed"),
    )

    with pytest.raises(render.RenderError, match="exit 1"):
        render.docx_to_pdf(_one_page_docx_bytes())


def test_docx_to_pdf_raises_render_error_on_missing_output_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        render.subprocess, "Popen", _fake_popen_factory(returncode=0, write_pdf=False)
    )

    with pytest.raises(render.RenderError):
        render.docx_to_pdf(_one_page_docx_bytes())


def test_docx_to_pdf_raises_render_error_on_zero_byte_output_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        render.subprocess,
        "Popen",
        _fake_popen_factory(returncode=0, write_pdf=True, pdf_bytes=b""),
    )

    with pytest.raises(render.RenderError):
        render.docx_to_pdf(_one_page_docx_bytes())


def test_docx_to_pdf_raises_render_error_when_write_bytes_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _boom(self: Path, data: bytes) -> int:
        raise OSError("disk full")

    monkeypatch.setattr(render.Path, "write_bytes", _boom)

    with pytest.raises(render.RenderError):
        render.docx_to_pdf(_one_page_docx_bytes())


def test_docx_to_pdf_raises_render_error_when_read_bytes_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(render.subprocess, "Popen", _fake_popen_factory())

    real_read_bytes = Path.read_bytes

    def _boom(self: Path) -> bytes:
        if self.name == "input.pdf":
            raise OSError("disk full")
        return real_read_bytes(self)

    monkeypatch.setattr(render.Path, "read_bytes", _boom)

    with pytest.raises(render.RenderError):
        render.docx_to_pdf(_one_page_docx_bytes())


def test_page_count_raises_render_error_on_empty_bytes() -> None:
    with pytest.raises(render.RenderError):
        render.page_count(b"")


def test_page_count_raises_render_error_on_corrupt_bytes() -> None:
    with pytest.raises(render.RenderError):
        render.page_count(b"this is not a pdf at all, just garbage bytes")


@pytest.mark.skipif(not render.soffice_available(), reason="LibreOffice (soffice) not installed")
def test_docx_to_pdf_renders_one_page() -> None:
    pdf_bytes = render.docx_to_pdf(_one_page_docx_bytes())
    assert pdf_bytes.startswith(b"%PDF")
    assert render.page_count(pdf_bytes) == 1


@pytest.mark.skipif(not render.soffice_available(), reason="LibreOffice (soffice) not installed")
def test_docx_to_pdf_raises_render_error_on_garbage_input() -> None:
    with pytest.raises(render.RenderError):
        render.docx_to_pdf(b"not a real docx file")
