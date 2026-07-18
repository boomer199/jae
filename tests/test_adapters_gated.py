"""Offline parse tests for the gated-enterprise adapters (Eightfold, Phenom).

Patches each adapter's module-scope HTTP seam (get_json/post_json) so no test
hits the network; each source gets a happy-path parse test plus an error-path test.
"""

import json
from pathlib import Path

from jae.scraping.adapters.eightfold import EightfoldAdapter
from jae.scraping.adapters.phenom import PhenomAdapter
from jae.scraping.base import FetchOptions

FIX = Path(__file__).parent / "fixtures" / "scraping"


class _Src:
    def __init__(self, key: str, config: dict, source_type: str) -> None:
        self.key, self.config = key, config
        self.source_type = source_type


def test_eightfold_parses_fixture(monkeypatch) -> None:
    payload = json.loads((FIX / "eightfold_netapp.json").read_text())
    monkeypatch.setattr("jae.scraping.adapters.eightfold.get_json", lambda *a, **k: payload)
    jobs = EightfoldAdapter().fetch(
        _Src("netapp", {"tenant": "netapp", "domain": "netapp.com"}, "eightfold"),
        FetchOptions(),
    )
    assert jobs, "expected at least one parsed job"
    j = jobs[0]
    assert j.title and j.apply_url and j.source_key == "eightfold"


def test_eightfold_returns_empty_on_none(monkeypatch) -> None:
    monkeypatch.setattr("jae.scraping.adapters.eightfold.get_json", lambda *a, **k: None)
    jobs = EightfoldAdapter().fetch(
        _Src("netapp", {"tenant": "netapp", "domain": "netapp.com"}, "eightfold"),
        FetchOptions(),
    )
    assert jobs == []


def test_phenom_parses_fixture(monkeypatch) -> None:
    payload = json.loads((FIX / "phenom_hpe.json").read_text())
    monkeypatch.setattr("jae.scraping.adapters.phenom.post_json", lambda *a, **k: payload)
    jobs = PhenomAdapter().fetch(_Src("hpe", {"host": "careers.hpe.com"}, "phenom"), FetchOptions())
    assert jobs, "expected at least one parsed job"
    j = jobs[0]
    assert j.title and j.apply_url and j.source_key == "phenom"


def test_phenom_returns_empty_on_none(monkeypatch) -> None:
    monkeypatch.setattr("jae.scraping.adapters.phenom.post_json", lambda *a, **k: None)
    jobs = PhenomAdapter().fetch(_Src("hpe", {"host": "careers.hpe.com"}, "phenom"), FetchOptions())
    assert jobs == []
