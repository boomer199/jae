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

    def get(self, url, timeout=15):
        raise AssertionError("session.get should not be used; get_text is the module seam")

    def post(self, url, json=None, timeout=None):
        self.post_calls += 1
        payload = self._search_payload if self.post_calls == 1 else {"jobs": [], "total": 0}
        return _FakePost(payload)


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
