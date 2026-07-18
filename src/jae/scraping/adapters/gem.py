"""Gem Job Board ATS adapter: GET api.gem.com/job_board/v0/{slug}/job_posts/.

Ported from job-scraper-main/scrapers/gem.py; payload is a top-level list.
"""

from typing import Any

from jae.scraping.ats import AtsAdapter
from jae.scraping.base import RawJobData
from jae.scraping.dates import parse_iso
from jae.scraping.registry import register


@register
class GemAdapter(AtsAdapter):
    source_type = "gem"

    def _board_url(self, config: dict[str, Any]) -> str:
        return f"https://api.gem.com/job_board/v0/{config['slug']}/job_posts/"

    def _iter_raw(self, payload: Any) -> list[dict[str, Any]]:
        return payload if isinstance(payload, list) else []

    def _parse_item(self, raw: dict[str, Any], source: Any) -> RawJobData | None:
        title = (raw.get("title") or "").strip()
        if not title:
            return None
        location = ((raw.get("location") or {}).get("name") or "").strip()
        posted_date = None
        for date_field in ("first_published_at", "updated_at", "created_at"):
            if raw.get(date_field):
                posted_date = parse_iso(raw[date_field])
                if posted_date:
                    break
        return RawJobData(
            company=source.config.get("name") or source.key.replace("-", " ").title(),
            title=title,
            location=location,
            apply_url=raw.get("absolute_url", ""),
            source_key="gem",
            source_job_id=str(raw.get("id", "")),
            posted_date=posted_date,
        )
