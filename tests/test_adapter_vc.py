"""Tests for the VC board adapter: CSRF extraction, paginated search, missing-token guard."""

import json
from pathlib import Path

from jae.scraping.adapters.vc_boards import VcBoardAdapter
from jae.scraping.base import FetchOptions

FIX = Path(__file__).parent / "fixtures" / "scraping"


class _Src:
    def __init__(self) -> None:
        self.key = "a16z"
        self.config = {
            "board": "a16z",
            "url": "https://jobs.a16z.com/jobs?internshipOnly=true",
        }
        self.source_type = "vc_board"


class _FakePost:
    def __init__(self, payload) -> None:
        self._payload = payload

    def json(self):
        return self._payload


class _FakeSession:
    def __init__(self, search_payload) -> None:
        self.headers: dict = {}
        self._search_payload = search_payload
        self.post_calls = 0
        self.post_bodies: list = []

    def get(self, url, timeout=15):
        raise AssertionError("session.get should not be used; get_text is the module seam")

    def post(self, url, json=None, timeout=None):
        self.post_calls += 1
        self.post_bodies.append(json)
        payload = self._search_payload if self.post_calls == 1 else {"jobs": [], "total": 0}
        return _FakePost(payload)


class _YcSrc:
    def __init__(self) -> None:
        self.key = "yc"
        self.config = {
            "board": "yc",
            "url": "https://www.workatastartup.com/jobs",
        }
        self.source_type = "vc_board"


class _FakeGet:
    def __init__(self, payload) -> None:
        self._payload = payload

    def json(self):
        return self._payload


class _FakeYcSession:
    def __init__(self, search_payload) -> None:
        self.headers: dict = {}
        self._search_payload = search_payload
        self.get_calls = 0
        self.get_urls: list = []

    def get(self, url, params=None, timeout=None):
        self.get_calls += 1
        self.get_urls.append(url)
        return _FakeGet(self._search_payload)

    def post(self, url, json=None, timeout=None):
        raise AssertionError("session.post should not be used for the YC/WAAS flow")


def test_vc_board_parses_fixture_and_stops_at_total(monkeypatch) -> None:
    html = (FIX / "vc_board_page.html").read_text()
    payload = json.loads((FIX / "vc_board_search.json").read_text())
    fake_session = _FakeSession(payload)

    monkeypatch.setattr("jae.scraping.adapters.vc_boards.get_text", lambda *a, **k: html)
    monkeypatch.setattr("jae.scraping.adapters.vc_boards.session", lambda: fake_session)

    jobs = VcBoardAdapter().fetch(_Src(), FetchOptions())

    assert jobs, "expected at least one parsed job"
    j = jobs[0]
    assert j.title and j.apply_url and j.company
    assert j.source_key == "vc_board"
    # payload's total (213) is far larger than the trimmed 3-job fixture, so the
    # adapter should stop once search returns fewer jobs than requested rather
    # than looping forever.
    assert fake_session.post_calls >= 1
    # source_job_id must come from the payload's "jobId" key (the real Consider job
    # identifier) — not a nonexistent "id" key, which would silently produce "".
    assert j.source_job_id == payload["jobs"][0]["jobId"]
    assert j.source_job_id != ""


def test_vc_board_maps_short_name_to_real_consider_board_id(monkeypatch) -> None:
    """config.board="a16z" must be translated to the real Consider board.id
    ("andreessen-horowitz") before being POSTed — sending the short name verbatim
    live-returns zero jobs even with a valid CSRF token/session."""
    html = (FIX / "vc_board_page.html").read_text()
    payload = json.loads((FIX / "vc_board_search.json").read_text())
    fake_session = _FakeSession(payload)

    monkeypatch.setattr("jae.scraping.adapters.vc_boards.get_text", lambda *a, **k: html)
    monkeypatch.setattr("jae.scraping.adapters.vc_boards.session", lambda: fake_session)

    VcBoardAdapter().fetch(_Src(), FetchOptions())

    assert fake_session.post_bodies, "expected at least one POST"
    sent_board_id = fake_session.post_bodies[0]["board"]["id"]
    assert sent_board_id == "andreessen-horowitz"
    assert sent_board_id != "a16z"


def test_vc_board_unsupported_board_returns_empty(monkeypatch) -> None:
    class _UnknownSrc:
        config = {"board": "khosla", "url": "https://jobs.khoslaventures.com/jobs"}
        source_type = "vc_board"

    monkeypatch.setattr(
        "jae.scraping.adapters.vc_boards.get_text",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not fetch")),
    )
    jobs = VcBoardAdapter().fetch(_UnknownSrc(), FetchOptions())
    assert jobs == []


def test_vc_board_no_csrf_returns_empty(monkeypatch) -> None:
    monkeypatch.setattr(
        "jae.scraping.adapters.vc_boards.get_text",
        lambda *a, **k: "<html><body>no serverInitialData here</body></html>",
    )
    jobs = VcBoardAdapter().fetch(_Src(), FetchOptions())
    assert jobs == []


def test_vc_board_missing_get_text_returns_empty(monkeypatch) -> None:
    monkeypatch.setattr("jae.scraping.adapters.vc_boards.get_text", lambda *a, **k: None)
    jobs = VcBoardAdapter().fetch(_Src(), FetchOptions())
    assert jobs == []


def test_vc_board_yc_parses_fixture_via_get_search(monkeypatch) -> None:
    """YC/WAAS uses a different page (workatastartup.com), a different CSRF marker
    (<meta name="csrf-token">, not window.serverInitialData), and a GET-based search
    endpoint — none of which the Consider POST flow above exercises."""
    html = (FIX / "yc_board_page.html").read_text()
    payload = json.loads((FIX / "yc_board_search.json").read_text())
    fake_session = _FakeYcSession(payload)

    monkeypatch.setattr("jae.scraping.adapters.vc_boards.get_text", lambda *a, **k: html)
    monkeypatch.setattr("jae.scraping.adapters.vc_boards.session", lambda: fake_session)

    jobs = VcBoardAdapter().fetch(_YcSrc(), FetchOptions())

    assert jobs, "expected at least one parsed job from the YC fixture"
    j = jobs[0]
    assert j.title and j.apply_url and j.company
    assert j.source_key == "vc_board"
    assert j.source_job_id == str(payload["jobs"][0]["id"])
    assert fake_session.get_calls == 1
    assert fake_session.get_urls[0].endswith("/jobs/search")


def test_vc_board_yc_no_csrf_returns_empty(monkeypatch) -> None:
    monkeypatch.setattr(
        "jae.scraping.adapters.vc_boards.get_text",
        lambda *a, **k: "<html><body>no csrf meta tag here</body></html>",
    )
    jobs = VcBoardAdapter().fetch(_YcSrc(), FetchOptions())
    assert jobs == []
