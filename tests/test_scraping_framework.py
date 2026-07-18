"""Tests for the adapter framework: RawJobData/FetchOptions, dates/html helpers, registry.

Covers the ABC contract, relative-date parsing, HTML stripping/OG extraction, and
register/get roundtrip — the pieces shared by every ATS-specific adapter.
"""

from jae.scraping import dates, html
from jae.scraping.base import DEFAULT_MAX_ITEMS, FetchOptions, RawJobData, SourceAdapter
from jae.scraping.registry import get, register


def test_rawjobdata_defaults() -> None:
    r = RawJobData(company="C", title="T", location="L", apply_url="u", source_key="greenhouse")
    assert r.description == "" and r.posted_date is None and r.requirements == []


def test_fetch_options_defaults_to_firehose_cap() -> None:
    assert DEFAULT_MAX_ITEMS == 1500
    assert FetchOptions().max_items == DEFAULT_MAX_ITEMS


def test_dates_relative() -> None:
    assert dates.parse_relative("Posted Today")
    assert dates.parse_relative("Posted 30+ Days Ago")
    assert dates.parse_relative("nonsense") is None


def test_strip_and_og() -> None:
    assert html.strip_html("<p>Hi&amp;bye</p>") == "Hi&bye"
    page = '<meta property="og:description" content="Full &amp; rich body">'
    assert html.extract_og_description(page) == "Full & rich body"
    assert html.extract_og_description("<html></html>") == ""


def test_registry_roundtrip() -> None:
    @register
    class _Fake(SourceAdapter):
        source_type = "_fake"

        def fetch(self, source, opts):  # noqa: ANN001
            return [
                RawJobData(company="C", title="T", location="", apply_url="", source_key="_fake")
            ]

        def health_check(self, source):  # noqa: ANN001
            return True

    adapter = get("_fake")
    assert adapter.source_type == "_fake"
    assert adapter.fetch(None, FetchOptions())[0].company == "C"


def test_fetch_never_raises_contract() -> None:
    # An adapter whose body raises must still not propagate (subclasses guard internally).
    # Here we assert the base leaves fetch abstract (cannot instantiate incomplete subclass).
    import pytest

    with pytest.raises(TypeError):
        SourceAdapter()  # abstract
