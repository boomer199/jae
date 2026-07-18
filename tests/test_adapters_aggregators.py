"""Offline parse tests for the aggregator adapters (Muse/Remotive/RemoteOK/HN/Simplify)
against hand-authored fixtures. Patches each module's HTTP seam so no test hits the network.
"""

import json
from pathlib import Path
from typing import Any

from jae.scraping.adapters.hn import HnAdapter
from jae.scraping.adapters.muse import MuseAdapter
from jae.scraping.adapters.remoteok import RemoteOkAdapter
from jae.scraping.adapters.remotive import RemotiveAdapter
from jae.scraping.adapters.simplify import SimplifyAdapter
from jae.scraping.base import FetchOptions

FIX = Path(__file__).parent / "fixtures" / "scraping"


class _Src:
    def __init__(self, key: str, config: dict[str, Any], source_type: str) -> None:
        self.key, self.config = key, config
        self.source_type = source_type


def test_muse_parses_fixture(monkeypatch: Any) -> None:
    payload = json.loads((FIX / "muse_jobs.json").read_text())
    monkeypatch.setattr("jae.scraping.adapters.muse.get_json", lambda *a, **k: payload)
    jobs = MuseAdapter().fetch(_Src("muse", {}, "muse"), FetchOptions())
    assert jobs, "expected at least one parsed job"
    j = jobs[0]
    assert j.title and j.apply_url and j.source_key == "muse"


def test_muse_returns_empty_on_none(monkeypatch: Any) -> None:
    monkeypatch.setattr("jae.scraping.adapters.muse.get_json", lambda *a, **k: None)
    assert MuseAdapter().fetch(_Src("muse", {}, "muse"), FetchOptions()) == []


def test_remotive_parses_fixture(monkeypatch: Any) -> None:
    payload = json.loads((FIX / "remotive_jobs.json").read_text())
    monkeypatch.setattr("jae.scraping.adapters.remotive.get_json", lambda *a, **k: payload)
    jobs = RemotiveAdapter().fetch(_Src("remotive", {}, "remotive"), FetchOptions())
    assert jobs, "expected at least one parsed job"
    j = jobs[0]
    assert j.title and j.apply_url and j.source_key == "remotive"


def test_remoteok_parses_fixture(monkeypatch: Any) -> None:
    payload = json.loads((FIX / "remoteok_jobs.json").read_text())
    monkeypatch.setattr("jae.scraping.adapters.remoteok.get_json", lambda *a, **k: payload)
    jobs = RemoteOkAdapter().fetch(_Src("remoteok", {}, "remoteok"), FetchOptions())
    assert len(jobs) == 2  # leading metadata element ("legal" key) skipped
    assert all(j.source_key == "remoteok" for j in jobs)


def test_hn_parses_fixture(monkeypatch: Any) -> None:
    fixture = json.loads((FIX / "hn_thread.json").read_text())

    def fake_get_json(url: str, *, params: Any = None, timeout: float = 15.0, **k: Any) -> Any:
        return fixture["story"] if "search_by_date" in url else fixture["comments"]

    monkeypatch.setattr("jae.scraping.adapters.hn.get_json", fake_get_json)
    jobs = HnAdapter().fetch(_Src("hn", {}, "hn"), FetchOptions())
    assert len(jobs) == 2  # third comment is a reply (parent_id mismatch) -> excluded
    assert jobs[0].company == "Acme Corp"
    assert jobs[0].title == "Software Engineering Intern"
    assert jobs[0].source_key == "hn"


def test_hn_returns_empty_on_none(monkeypatch: Any) -> None:
    monkeypatch.setattr("jae.scraping.adapters.hn.get_json", lambda *a, **k: None)
    assert HnAdapter().fetch(_Src("hn", {}, "hn"), FetchOptions()) == []


def test_simplify_parses_fixture(monkeypatch: Any) -> None:
    payload = json.loads((FIX / "simplify_listings.json").read_text())
    monkeypatch.setattr("jae.scraping.adapters.simplify.get_json", lambda *a, **k: payload)
    jobs = SimplifyAdapter().fetch(_Src("simplify", {}, "simplify"), FetchOptions())
    assert len(jobs) == 2  # inactive listing excluded
    assert all(j.source_key == "simplify" for j in jobs)
