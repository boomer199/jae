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
