"""Ashby ATS adapter: GET api.ashbyhq.com/posting-api/job-board/{slug}.

Ported from job-scraper-main/scrapers/ashby.py. The reference's scraper_spec.md
describes a POST with a JSON body, but the live API rejects that with 401 —
it's a plain GET (confirmed against the live API), matching this adapter.
"""

from typing import Any

from jae.scraping.ats import AtsAdapter
from jae.scraping.base import RawJobData
from jae.scraping.dates import parse_iso
from jae.scraping.registry import register


@register
class AshbyAdapter(AtsAdapter):
    source_type = "ashby"

    def _board_url(self, config: dict[str, Any]) -> str:
        return f"https://api.ashbyhq.com/posting-api/job-board/{config['slug']}"

    def _iter_raw(self, payload: Any) -> list[dict[str, Any]]:
        return payload.get("jobs", []) if isinstance(payload, dict) else []

    def _parse_item(self, raw: dict[str, Any], source: Any) -> RawJobData | None:
        title = (raw.get("title") or "").strip()
        if not title:
            return None
        return RawJobData(
            company=source.config.get("name") or source.key.replace("-", " ").title(),
            title=title,
            location=(raw.get("location") or "").strip(),
            apply_url=raw.get("jobUrl", ""),
            source_key="ashby",
            source_job_id=str(raw.get("id", "")),
            posted_date=parse_iso(raw.get("publishedAt")),
        )
