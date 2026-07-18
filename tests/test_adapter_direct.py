"""Tests for the direct big-tech adapter: Amazon/Google (verified against real fixtures)
plus best-effort MS/Apple/Tesla/Meta parsing and the unknown-company guard.
"""

import json
from pathlib import Path

from jae.scraping.adapters.direct import DirectAdapter
from jae.scraping.base import FetchOptions

FIX = Path(__file__).parent / "fixtures" / "scraping"


class _Src:
    def __init__(self, company: str) -> None:
        self.key = company
        self.config = {"company": company}
        self.source_type = "direct"


def test_amazon_parses_fixture(monkeypatch) -> None:
    payload = json.loads((FIX / "direct_amazon.json").read_text())
    monkeypatch.setattr("jae.scraping.adapters.direct.get_json", lambda *a, **k: payload)

    jobs = DirectAdapter().fetch(_Src("amazon"), FetchOptions())

    assert len(jobs) == len(payload["jobs"])
    j = jobs[0]
    assert j.source_key == "direct"
    assert j.company and j.title and j.apply_url
    assert j.apply_url.startswith("https://www.amazon.jobs")
    assert j.posted_date is not None


def test_google_parses_fixture(monkeypatch) -> None:
    html = (FIX / "direct_google.html").read_text()
    monkeypatch.setattr("jae.scraping.adapters.direct.get_text", lambda *a, **k: html)

    jobs = DirectAdapter().fetch(_Src("google"), FetchOptions())

    # fixture has 4 anchors but one path is a duplicate -> 3 unique jobs
    assert len(jobs) == 3
    j = jobs[0]
    assert j.source_key == "direct"
    assert j.company == "Google"
    assert j.title == "Student Researcher, PhD, Winter/Summer 2026"
    assert j.apply_url.startswith("https://www.google.com/about/careers/applications/jobs/results/")


def test_microsoft_parses_fixture(monkeypatch) -> None:
    payload = json.loads((FIX / "direct_microsoft.json").read_text())
    monkeypatch.setattr("jae.scraping.adapters.direct.get_json", lambda *a, **k: payload)

    jobs = DirectAdapter().fetch(_Src("microsoft"), FetchOptions())

    assert len(jobs) == 2
    assert jobs[0].source_key == "direct"
    assert jobs[0].title == "Software Engineer Intern"


def test_tesla_parses_fixture(monkeypatch) -> None:
    payload = json.loads((FIX / "direct_tesla.json").read_text())
    monkeypatch.setattr("jae.scraping.adapters.direct.get_json", lambda *a, **k: payload)

    jobs = DirectAdapter().fetch(_Src("tesla"), FetchOptions())

    assert len(jobs) == 2
    assert jobs[0].title == "Manufacturing Intern"


def test_unknown_company_returns_empty() -> None:
    jobs = DirectAdapter().fetch(_Src("ibm"), FetchOptions())
    assert jobs == []


def test_missing_company_config_returns_empty() -> None:
    class _NoCompany:
        config: dict = {}
        source_type = "direct"

    jobs = DirectAdapter().fetch(_NoCompany(), FetchOptions())
    assert jobs == []


def test_amazon_no_payload_returns_empty(monkeypatch) -> None:
    monkeypatch.setattr("jae.scraping.adapters.direct.get_json", lambda *a, **k: None)
    jobs = DirectAdapter().fetch(_Src("amazon"), FetchOptions())
    assert jobs == []


def test_apple_and_meta_best_effort_never_raise(monkeypatch) -> None:
    """Apple/Meta use session-based flows (cookie bootstrap / form POST) — a hard
    network failure in either must still yield [] rather than propagate."""

    def _boom(*a, **k):
        raise RuntimeError("simulated network failure")

    monkeypatch.setattr("jae.scraping.adapters.direct.get_text", _boom)
    monkeypatch.setattr("jae.scraping.adapters.direct.session", _boom)

    assert DirectAdapter().fetch(_Src("apple"), FetchOptions()) == []
    assert DirectAdapter().fetch(_Src("meta"), FetchOptions()) == []
