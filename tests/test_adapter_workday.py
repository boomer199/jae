"""Tests for the Workday CxS adapter: pagination, apply-URL layout, missing config."""

import json
from pathlib import Path

from jae.scraping.adapters.workday import WorkdayAdapter
from jae.scraping.base import FetchOptions

FIX = Path(__file__).parent / "fixtures" / "scraping"


class _Src:
    def __init__(self) -> None:
        self.key = "nvidia"
        self.config = {"tenant": "nvidia", "dc": "wd5", "site": "NVIDIAExternalCareerSite"}
        self.source_type = "workday"


def test_workday_parses_and_builds_apply_url(monkeypatch) -> None:
    payload = json.loads((FIX / "workday_nvidia.json").read_text())
    calls = {"n": 0}

    def fake_post(url, *, json_body, **k):
        calls["n"] += 1
        return payload if calls["n"] == 1 else {"total": 0, "jobPostings": []}

    monkeypatch.setattr("jae.scraping.adapters.workday.post_json", fake_post)
    jobs = WorkdayAdapter().fetch(_Src(), FetchOptions())
    assert jobs
    assert jobs[0].apply_url.startswith(
        "https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite"
    )
    assert jobs[0].source_key == "workday"


def test_workday_missing_config_returns_empty() -> None:
    class Bad:
        key = "x"
        config = {}
        source_type = "workday"

    assert WorkdayAdapter().fetch(Bad(), FetchOptions()) == []


def test_workday_applies_configured_facets(monkeypatch) -> None:
    """A source with config `applied_facets` sends them as the request's appliedFacets; a source
    without one sends {} (default, unchanged) -- lets a tenant like P&G be scoped to US roles."""
    seen: list[dict] = []

    def fake_post(url, *, json_body, **k):
        seen.append(json_body)
        return {"total": 0, "jobPostings": []}

    monkeypatch.setattr("jae.scraping.adapters.workday.post_json", fake_post)

    facets = {"locationCountry": ["bc33aa3152ec42d4995f4791a106ed09"]}
    scoped = _Src()
    scoped.config = {**scoped.config, "applied_facets": facets}
    WorkdayAdapter().fetch(scoped, FetchOptions())
    assert seen and seen[0]["appliedFacets"] == facets

    seen.clear()
    WorkdayAdapter().fetch(_Src(), FetchOptions())
    assert seen and seen[0]["appliedFacets"] == {}


def test_workday_seed_passes_through_pg_facets() -> None:
    """The vendored P&G tenant carries its US locationCountry facet through into the seed config."""
    from jae.scraping.seed_sources import _workday_catalog

    pg = next(cfg for key, _stype, cfg in _workday_catalog() if key == "pg")
    assert pg["applied_facets"] == {"locationCountry": ["bc33aa3152ec42d4995f4791a106ed09"]}
    # Every other vendored tenant stays unchanged (no applied_facets emitted).
    others = [cfg for key, _stype, cfg in _workday_catalog() if key != "pg"]
    assert others and all("applied_facets" not in cfg for cfg in others)
