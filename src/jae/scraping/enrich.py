"""Thin-stub enrichment: backfills empty/short descriptions from the apply page's
og:description meta tag (notably Workday, which withholds descriptions from its API).

get_text is imported at module scope so tests can monkeypatch jae.scraping.enrich.get_text;
enrich_job_dict looks it up as a free variable (resolved fresh at call time, never frozen
into a stale default), and it never raises.
"""

from collections.abc import Callable
from typing import Any

from jae.scraping.html import extract_og_description
from jae.scraping.http import get_text as get_text

__all__ = ["enrich_job_dict", "get_text", "needs_enrichment"]

_THIN_DESC_LEN = 50


def needs_enrichment(candidate: dict[str, Any]) -> bool:
    """True if *candidate*'s description is thin enough (and it has an apply_url to fetch)
    that enrich_job_dict would attempt a network fetch for it. Exposed so callers (the
    runner's per-source _ENRICH_CAP) can pick which candidates to spend network calls on
    without duplicating this threshold check."""
    description = (candidate.get("description") or "").strip()
    apply_url = candidate.get("apply_url") or ""
    return len(description) < _THIN_DESC_LEN and bool(apply_url)


def enrich_job_dict(
    candidate: dict[str, Any], *, fetch_html: Callable[..., str | None] | None = None
) -> dict[str, Any]:
    if not needs_enrichment(candidate):
        return candidate

    apply_url = candidate.get("apply_url") or ""
    fetcher = fetch_html if fetch_html is not None else get_text
    try:
        page_html = fetcher(apply_url, timeout=10.0)
    except Exception:
        return candidate

    if not page_html:
        return candidate

    og_description = extract_og_description(page_html)
    if not og_description:
        return candidate

    enriched = dict(candidate)
    enriched["description"] = og_description
    return enriched
