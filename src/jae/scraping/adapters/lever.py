"""Lever ATS adapter: GET api.lever.co/v0/postings/{slug}?mode=json.

Ported from job-scraper-main/scrapers/lever.py; payload is a top-level list.
"""

from typing import Any

from jae.scraping.ats import AtsAdapter
from jae.scraping.base import RawJobData
from jae.scraping.dates import parse_epoch_ms
from jae.scraping.registry import register


@register
class LeverAdapter(AtsAdapter):
    source_type = "lever"

    def _board_url(self, config: dict[str, Any]) -> str:
        return f"https://api.lever.co/v0/postings/{config['slug']}?mode=json"

    def _iter_raw(self, payload: Any) -> list[dict[str, Any]]:
        return payload if isinstance(payload, list) else []

    def _parse_item(self, raw: dict[str, Any], source: Any) -> RawJobData | None:
        title = (raw.get("text") or "").strip()
        if not title:
            return None
        categories = raw.get("categories") or {}
        return RawJobData(
            company=source.config.get("name") or source.key.replace("-", " ").title(),
            title=title,
            location=(categories.get("location") or "").strip(),
            apply_url=raw.get("hostedUrl", ""),
            source_key="lever",
            source_job_id=str(raw.get("id", "")),
            posted_date=parse_epoch_ms(raw.get("createdAt")),
        )
