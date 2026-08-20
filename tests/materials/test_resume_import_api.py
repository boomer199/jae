"""Tests for the setup-flow résumé import endpoint (POST /api/materials/resume/import): a .docx is
kept as the base résumé AND its text returned; a PDF yields text only; junk is rejected 422."""

from io import BytesIO
from typing import Any

import docx
from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _make_docx_bytes(text: str = "Jane Doe\nSoftware Engineer\nBuilt things") -> bytes:
    document = docx.Document()
    for line in text.split("\n"):
        document.add_paragraph(line)
    buf = BytesIO()
    document.save(buf)
    return buf.getvalue()


def _make_pdf_bytes(text: str = "Hello Resume") -> bytes:
    literal = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    content = f"BT /F1 24 Tf 72 700 Td ({literal}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_pos = len(buf)
    buf += f"xref\n0 {len(objects) + 1}\n".encode() + b"0000000000 65535 f \n"
    for off in offsets:
        buf += f"{off:010d} 00000 n \n".encode()
    buf += b"trailer\n" + f"<< /Size {len(objects) + 1} /Root 1 0 R >>\n".encode()
    buf += b"startxref\n" + f"{xref_pos}\n".encode() + b"%%EOF"
    return bytes(buf)


def _import(client: FlaskClient, headers: dict[str, str], data: bytes, filename: str) -> Any:
    return client.post(
        "/api/materials/resume/import",
        headers=headers,
        data={"file": (BytesIO(data), filename)},
        content_type="multipart/form-data",
    )


def test_import_docx_returns_text_and_stores_base_resume(client: FlaskClient) -> None:
    h = _auth(client)
    resp = _import(client, h, _make_docx_bytes(), "resume.docx")
    assert resp.status_code == 200, resp.get_json()
    body = resp.get_json()
    assert body["stored_docx"] is True
    assert body["filename"] == "resume.docx"
    assert "Jane Doe" in body["text"]
    assert "Software Engineer" in body["text"]
    # Stored as the base résumé, so materials tailoring can later download the real DOCX.
    assert client.get("/api/materials/resume", headers=h).status_code == 200


def test_import_pdf_returns_text_only(client: FlaskClient) -> None:
    h = _auth(client)
    resp = _import(client, h, _make_pdf_bytes("Hello Resume"), "resume.pdf")
    assert resp.status_code == 200, resp.get_json()
    body = resp.get_json()
    assert body["stored_docx"] is False
    assert "Hello Resume" in body["text"]
    # A PDF is not stored as the base résumé (tailoring needs a real DOCX).
    assert client.get("/api/materials/resume", headers=h).status_code == 404


def test_import_missing_file_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/materials/resume/import", headers=h, data={}, content_type="multipart/form-data"
    )
    assert resp.status_code == 422


def test_import_junk_bytes_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = _import(client, h, b"not a document at all", "resume.txt")
    assert resp.status_code == 422


def test_import_requires_auth(client: FlaskClient) -> None:
    resp = _import(client, {}, _make_docx_bytes(), "resume.docx")
    assert resp.status_code == 401
