"""Tests for the first-run setup flow's backend surface: résumé-text paste, about-you capture,
`---`-delimited cover-letter import, and the role-type setup gate exposed via /api/auth/me."""

from flask.testing import FlaskClient

from jae.api.settings_config import split_cover_letters


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


# --------------------------------------------------------------------------- resume paste


def test_resume_paste_saves_resume_text(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put(
        "/api/settings/profile",
        headers=h,
        json={"facts": "", "resume_text": "Jane Doe — full resume body", "structured_profile": {}},
    )
    assert resp.status_code == 200
    got = client.get("/api/settings/profile", headers=h).get_json()
    assert got["resume_text"] == "Jane Doe — full resume body"


# --------------------------------------------------------------------------- about you


def test_about_you_saves_to_structured_profile(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put(
        "/api/settings/profile",
        headers=h,
        json={
            "facts": "",
            "resume_text": "keep me",
            "structured_profile": {
                "identity": {
                    "university": "State U",
                    "degree": "bachelor",
                    "graduation_date": "2026",
                    "experience_level": "student",
                }
            },
        },
    )
    assert resp.status_code == 200
    got = client.get("/api/settings/profile", headers=h).get_json()
    identity = got["structured_profile"]["identity"]
    assert identity["university"] == "State U"
    assert identity["degree"] == "bachelor"
    assert identity["graduation_date"] == "2026"
    assert identity["experience_level"] == "student"
    # About-you must not clobber the résumé text saved in the previous step.
    assert got["resume_text"] == "keep me"


# --------------------------------------------------------------------------- cover letters


def test_split_cover_letters_splits_on_dash_line() -> None:
    text = "Letter one\nbody\n---\nLetter two\n---\nLetter three"
    assert split_cover_letters(text) == ["Letter one\nbody", "Letter two", "Letter three"]


def test_split_cover_letters_drops_blank_and_padded_delimiters() -> None:
    # Leading/trailing/duplicate delimiters and surrounding whitespace never yield blank samples.
    text = "---\n  ---  \nOnly one letter\n---\n\n---"
    assert split_cover_letters(text) == ["Only one letter"]


def test_import_cover_letters_creates_one_sample_each(client: FlaskClient) -> None:
    h = _auth(client)
    blob = "First cover letter\n---\nSecond cover letter\n---\nThird cover letter"
    resp = client.post(
        "/api/settings/writing-samples/import-cover-letters", headers=h, json={"text": blob}
    )
    assert resp.status_code == 201, resp.get_json()
    created = resp.get_json()
    assert len(created) == 3
    assert all(s["kind"] == "cover_letter" for s in created)
    assert created[0]["body"] == "First cover letter"

    listed = client.get("/api/settings/writing-samples", headers=h).get_json()
    assert len(listed) == 3


def test_import_cover_letters_empty_text_creates_none(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/settings/writing-samples/import-cover-letters",
        headers=h,
        json={"text": "   \n---\n "},
    )
    assert resp.status_code == 201
    assert resp.get_json() == []
    assert client.get("/api/settings/writing-samples", headers=h).get_json() == []


# --------------------------------------------------------------------------- setup gate


def test_setup_gate_flips_once_a_role_type_exists(client: FlaskClient) -> None:
    h = _auth(client)
    before = client.get("/api/auth/me", headers=h).get_json()
    assert before["setup"]["role_type_count"] == 0

    client.post(
        "/api/settings/role-types",
        headers=h,
        json={"key": "swe_intern", "display_name": "SWE Internship"},
    )
    after = client.get("/api/auth/me", headers=h).get_json()
    assert after["setup"]["role_type_count"] == 1
