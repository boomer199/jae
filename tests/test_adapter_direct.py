"""Tests for the direct big-tech adapter: Amazon/Google (verified against real fixtures)
plus best-effort MS/Apple/Tesla/Meta parsing and the unknown-company guard.
"""

import json
import re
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
    """The careers results page is client-rendered; Google server-embeds the initial
    search payload as an AF_initDataCallback({key: 'ds:N', ...}) script chunk instead
    (see the fixture's header comment). The fixture has 2 chunks (a non-job 'ds:0'
    company list plus the job-shaped 'ds:1' with 3 postings) -- the adapter must pick
    the job-shaped one and stop paginating once every entry it sees is a repeat."""
    html = (FIX / "direct_google.html").read_text()
    monkeypatch.setattr("jae.scraping.adapters.direct.get_text", lambda *a, **k: html)

    jobs = DirectAdapter().fetch(_Src("google"), FetchOptions())

    assert len(jobs) == 3
    by_id = {j.source_job_id: j for j in jobs}

    single_loc = by_id["85564713261245126"]
    assert single_loc.source_key == "direct"
    assert single_loc.company == "Google"
    assert single_loc.title == "Software Engineering Intern, BS, Summer 2027"
    assert single_loc.location == "Mountain View, CA, USA"
    assert single_loc.apply_url.startswith(
        "https://www.google.com/about/careers/applications/signin?jobId="
    )
    assert single_loc.posted_date is not None
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", single_loc.posted_date)

    multi_loc = by_id["95423484271698630"]
    assert multi_loc.title == "Software Developer Intern, MS, Summer 2027"
    assert multi_loc.location == "Waterloo, ON, Canada +2 more"


def test_google_no_jobs_chunk_returns_empty(monkeypatch) -> None:
    """A page with no job-shaped AF_initDataCallback chunk (e.g. Google reworks the
    SPA's markup again) must yield [] gracefully, not raise."""
    monkeypatch.setattr(
        "jae.scraping.adapters.direct.get_text", lambda *a, **k: "<html>no data here</html>"
    )

    assert DirectAdapter().fetch(_Src("google"), FetchOptions()) == []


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


def test_amazon_returns_partial_results_on_mid_pagination_error(monkeypatch) -> None:
    """A page-1 success followed by a page-2 exception must return the page-1 job,
    not discard it — the adapter contract is 'catch all, log, return partial'."""
    page1 = {
        "hits": 200,  # more than one page's worth, so the loop pages again
        "jobs": [
            {
                "id": "AMZ1",
                "title": "SWE Intern",
                "normalized_location": "Seattle, WA",
                "job_path": "/en/jobs/AMZ1",
                "posted_date": "2026-07-01",
            }
        ],
    }
    calls = {"n": 0}

    def _get_json(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            return page1
        raise RuntimeError("simulated network failure on page 2")

    monkeypatch.setattr("jae.scraping.adapters.direct.get_json", _get_json)

    jobs = DirectAdapter().fetch(_Src("amazon"), FetchOptions())

    assert calls["n"] == 2  # confirms the second page really was attempted and failed
    assert len(jobs) == 1
    assert jobs[0].source_job_id == "AMZ1"


def test_health_check_reflects_actual_fetch_success(monkeypatch) -> None:
    payload = json.loads((FIX / "direct_amazon.json").read_text())
    monkeypatch.setattr("jae.scraping.adapters.direct.get_json", lambda *a, **k: payload)

    assert DirectAdapter().health_check(_Src("amazon")) is True


def test_health_check_reflects_actual_fetch_failure(monkeypatch) -> None:
    """A porter that swallows its exception and returns [] (e.g. a fully blocked
    endpoint) must report unhealthy, not healthy — health_check must not just check
    that fetch() didn't raise, since it never raises by contract."""
    monkeypatch.setattr(
        "jae.scraping.adapters.direct.get_json",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("simulated 403")),
    )

    assert DirectAdapter().health_check(_Src("amazon")) is False
