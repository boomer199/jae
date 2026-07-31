"""Tests for the Phase 7 materials API: upload/download the base résumé and
cover-letter-template DOCX (multipart upload, binary download), user-scoped, and
non-DOCX uploads rejected with 422."""

import zipfile
from io import BytesIO
from typing import Any

import docx
from flask.testing import FlaskClient

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _make_docx_bytes(text: str = "Jane Doe -- Software Engineer") -> bytes:
    document = docx.Document()
    document.add_paragraph(text)
    buf = BytesIO()
    document.save(buf)
    return buf.getvalue()


def _pdf_bytes() -> bytes:
    return b"%PDF-1.4 not actually a docx, just PDF-ish bytes\n%%EOF"


def _upload(
    client: FlaskClient,
    headers: dict[str, str],
    path: str,
    data: bytes,
    filename: str = "resume.docx",
) -> Any:
    return client.post(
        path,
        headers=headers,
        data={"file": (BytesIO(data), filename)},
        content_type="multipart/form-data",
    )


# ---------------------------------------------------------------------------
# resume
# ---------------------------------------------------------------------------


def test_upload_resume_returns_metadata(client: FlaskClient) -> None:
    h = _auth(client)
    resp = _upload(client, h, "/api/materials/resume", _make_docx_bytes(), "my-resume.docx")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["filename"] == "my-resume.docx"
    assert body["uploaded_at"] is not None


def test_get_resume_metadata_before_upload_404(client: FlaskClient) -> None:
    h = _auth(client)
    assert client.get("/api/materials/resume", headers=h).status_code == 404


def test_get_resume_metadata_after_upload(client: FlaskClient) -> None:
    h = _auth(client)
    _upload(client, h, "/api/materials/resume", _make_docx_bytes(), "my-resume.docx")
    resp = client.get("/api/materials/resume", headers=h)
    assert resp.status_code == 200
    assert resp.get_json()["filename"] == "my-resume.docx"


def test_download_resume_returns_exact_bytes_and_headers(client: FlaskClient) -> None:
    h = _auth(client)
    docx_bytes = _make_docx_bytes()
    _upload(client, h, "/api/materials/resume", docx_bytes, "my-resume.docx")

    resp = client.get("/api/materials/resume/download", headers=h)
    assert resp.status_code == 200
    assert resp.data == docx_bytes
    assert resp.headers["Content-Type"].startswith(DOCX_MIME)
    disposition = resp.headers["Content-Disposition"]
    assert "attachment" in disposition
    assert "my-resume.docx" in disposition


def test_download_resume_before_upload_404(client: FlaskClient) -> None:
    h = _auth(client)
    assert client.get("/api/materials/resume/download", headers=h).status_code == 404


def test_upload_resume_pdf_rejected_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = _upload(client, h, "/api/materials/resume", _pdf_bytes(), "resume.pdf")
    assert resp.status_code == 422
    body = resp.get_json()
    assert "docx" in body["message"].lower()


def test_upload_resume_replaces_existing(client: FlaskClient) -> None:
    h = _auth(client)
    _upload(client, h, "/api/materials/resume", _make_docx_bytes("v1"), "v1.docx")
    second_bytes = _make_docx_bytes("v2")
    _upload(client, h, "/api/materials/resume", second_bytes, "v2.docx")

    meta = client.get("/api/materials/resume", headers=h).get_json()
    assert meta["filename"] == "v2.docx"

    download = client.get("/api/materials/resume/download", headers=h)
    assert download.data == second_bytes


def test_second_user_cannot_read_or_download_first_users_resume(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    _upload(client, ha, "/api/materials/resume", _make_docx_bytes(), "a-resume.docx")

    assert client.get("/api/materials/resume", headers=hb).status_code == 404
    assert client.get("/api/materials/resume/download", headers=hb).status_code == 404


# ---------------------------------------------------------------------------
# cover-letter-template
# ---------------------------------------------------------------------------


def test_upload_cover_letter_template_returns_metadata(client: FlaskClient) -> None:
    h = _auth(client)
    resp = _upload(
        client, h, "/api/materials/cover-letter-template", _make_docx_bytes(), "template.docx"
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["uploaded_at"] is not None
    assert "filename" not in body


def test_get_cover_letter_template_metadata_before_upload_404(client: FlaskClient) -> None:
    h = _auth(client)
    assert client.get("/api/materials/cover-letter-template", headers=h).status_code == 404


def test_download_cover_letter_template_returns_exact_bytes_and_headers(
    client: FlaskClient,
) -> None:
    h = _auth(client)
    docx_bytes = _make_docx_bytes()
    _upload(client, h, "/api/materials/cover-letter-template", docx_bytes, "template.docx")

    resp = client.get("/api/materials/cover-letter-template/download", headers=h)
    assert resp.status_code == 200
    assert resp.data == docx_bytes
    assert resp.headers["Content-Type"].startswith(DOCX_MIME)
    assert "attachment" in resp.headers["Content-Disposition"]


def test_upload_cover_letter_template_pdf_rejected_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = _upload(client, h, "/api/materials/cover-letter-template", _pdf_bytes(), "template.pdf")
    assert resp.status_code == 422
    body = resp.get_json()
    assert "docx" in body["message"].lower()


def test_second_user_cannot_read_or_download_first_users_cover_letter_template(
    client: FlaskClient,
) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    _upload(client, ha, "/api/materials/cover-letter-template", _make_docx_bytes(), "t.docx")

    assert client.get("/api/materials/cover-letter-template", headers=hb).status_code == 404
    assert (
        client.get("/api/materials/cover-letter-template/download", headers=hb).status_code == 404
    )


# ---------------------------------------------------------------------------
# security + coverage (zip bomb, filename sanitization, missing file, replace)
# ---------------------------------------------------------------------------


def _zip_with_document(payload: bytes) -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", payload)
    return buf.getvalue()


def test_upload_rejects_zip_bomb(client: FlaskClient, monkeypatch: Any) -> None:
    # A zip whose central-directory uncompressed size exceeds the cap is rejected before parsing.
    monkeypatch.setattr("jae.api.materials._MAX_UNCOMPRESSED_BYTES", 1024)
    h = _auth(client)
    bomb = _zip_with_document(b"A" * 4096)
    resp = _upload(client, h, "/api/materials/resume", bomb, "bomb.docx")
    assert resp.status_code == 422


def test_safe_filename_strips_control_chars_and_caps_length() -> None:
    from jae.api.materials import _safe_filename

    # CR/LF/tab (which would break the Content-Disposition header) are stripped.
    assert _safe_filename("a\r\nb\tx.docx", "resume.docx") == "abx.docx"
    # Nothing usable left -> fall back to the default.
    assert _safe_filename("\r\n\t", "resume.docx") == "resume.docx"
    # Over-long names are capped to fit the String(255) column.
    assert _safe_filename("x" * 400, "resume.docx") == "x" * 255


def test_upload_missing_file_part_returns_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/materials/resume", headers=h, data={}, content_type="multipart/form-data"
    )
    assert resp.status_code == 422


def test_cover_letter_template_replaces_existing(client: FlaskClient) -> None:
    h = _auth(client)
    _upload(client, h, "/api/materials/cover-letter-template", _make_docx_bytes("v1"), "t1.docx")
    v2 = _make_docx_bytes("v2 distinct content")
    _upload(client, h, "/api/materials/cover-letter-template", v2, "t2.docx")
    dl = client.get("/api/materials/cover-letter-template/download", headers=h)
    assert dl.status_code == 200
    assert dl.data == v2
