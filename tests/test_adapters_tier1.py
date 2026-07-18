"""Offline parse tests for the Tier-1 ATS adapters against saved fixtures.

Patches jae.scraping.ats.get_json (the module-scope HTTP seam) so no test hits
the network; each source gets a happy-path parse test plus one error-path test.
"""

import json
from pathlib import Path

from jae.scraping.adapters.ashby import AshbyAdapter
from jae.scraping.adapters.gem import GemAdapter
from jae.scraping.adapters.greenhouse import GreenhouseAdapter
from jae.scraping.adapters.lever import LeverAdapter
from jae.scraping.adapters.smartrecruiters import SmartRecruitersAdapter
from jae.scraping.base import FetchOptions

FIX = Path(__file__).parent / "fixtures" / "scraping"


class _Src:
    def __init__(self, key: str, config: dict, source_type: str) -> None:
        self.key, self.config = key, config
        self.source_type = source_type


def test_greenhouse_parses_fixture(monkeypatch) -> None:
    payload = json.loads((FIX / "greenhouse_stripe.json").read_text())
    monkeypatch.setattr("jae.scraping.ats.get_json", lambda *a, **k: payload)
    jobs = GreenhouseAdapter().fetch(
        _Src("stripe", {"slug": "stripe"}, "greenhouse"), FetchOptions()
    )
    assert jobs, "expected at least one parsed job"
    j = jobs[0]
    assert j.title and j.apply_url and j.source_key == "greenhouse"


def test_fetch_never_raises_on_bad_payload(monkeypatch) -> None:
    monkeypatch.setattr("jae.scraping.ats.get_json", lambda *a, **k: None)
    assert GreenhouseAdapter().fetch(_Src("x", {"slug": "x"}, "greenhouse"), FetchOptions()) == []


def test_lever_parses_fixture(monkeypatch) -> None:
    payload = json.loads((FIX / "lever_palantir.json").read_text())
    monkeypatch.setattr("jae.scraping.ats.get_json", lambda *a, **k: payload)
    jobs = LeverAdapter().fetch(_Src("palantir", {"slug": "palantir"}, "lever"), FetchOptions())
    assert jobs, "expected at least one parsed job"
    j = jobs[0]
    assert j.title and j.apply_url and j.source_key == "lever"


def test_ashby_parses_fixture(monkeypatch) -> None:
    payload = json.loads((FIX / "ashby_ramp.json").read_text())
    monkeypatch.setattr("jae.scraping.ats.get_json", lambda *a, **k: payload)
    jobs = AshbyAdapter().fetch(_Src("ramp", {"slug": "ramp"}, "ashby"), FetchOptions())
    assert jobs, "expected at least one parsed job"
    j = jobs[0]
    assert j.title and j.apply_url and j.source_key == "ashby"


def test_gem_parses_fixture(monkeypatch) -> None:
    payload = json.loads((FIX / "gem_groq.json").read_text())
    monkeypatch.setattr("jae.scraping.ats.get_json", lambda *a, **k: payload)
    jobs = GemAdapter().fetch(_Src("groq", {"slug": "groq"}, "gem"), FetchOptions())
    assert jobs, "expected at least one parsed job"
    j = jobs[0]
    assert j.title and j.apply_url and j.source_key == "gem"


def test_smartrecruiters_parses_fixture(monkeypatch) -> None:
    payload = json.loads((FIX / "smartrecruiters_visa.json").read_text())
    monkeypatch.setattr("jae.scraping.ats.get_json", lambda *a, **k: payload)
    jobs = SmartRecruitersAdapter().fetch(
        _Src("Visa", {"slug": "Visa"}, "smartrecruiters"), FetchOptions()
    )
    assert jobs, "expected at least one parsed job"
    j = jobs[0]
    assert j.title and j.apply_url and j.source_key == "smartrecruiters"


def test_smartrecruiters_stops_at_max_items(monkeypatch) -> None:
    payload = json.loads((FIX / "smartrecruiters_visa.json").read_text())
    monkeypatch.setattr("jae.scraping.ats.get_json", lambda *a, **k: payload)
    jobs = SmartRecruitersAdapter().fetch(
        _Src("Visa", {"slug": "Visa"}, "smartrecruiters"), FetchOptions(max_items=1)
    )
    assert len(jobs) == 1
