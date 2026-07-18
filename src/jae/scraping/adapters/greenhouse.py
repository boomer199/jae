"""Greenhouse ATS adapter: GET boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true.

Ported from job-scraper-main/scrapers/greenhouse.py; jobs live under payload["jobs"].
"""

from typing import Any

from jae.scraping.ats import AtsAdapter
from jae.scraping.base import RawJobData
from jae.scraping.dates import parse_iso
from jae.scraping.registry import register


@register
class GreenhouseAdapter(AtsAdapter):
    source_type = "greenhouse"

    def _board_url(self, config: dict[str, Any]) -> str:
        return f"https://boards-api.greenhouse.io/v1/boards/{config['slug']}/jobs?content=true"

    def _iter_raw(self, payload: Any) -> list[dict[str, Any]]:
        return payload.get("jobs", []) if isinstance(payload, dict) else []

    def _parse_item(self, raw: dict[str, Any], source: Any) -> RawJobData | None:
        title = (raw.get("title") or "").strip()
        if not title:
            return None
        return RawJobData(
            company=source.config.get("name") or source.key.replace("-", " ").title(),
            title=title,
            location=((raw.get("location") or {}).get("name") or "").strip(),
            apply_url=raw.get("absolute_url", ""),
            source_key="greenhouse",
            source_job_id=str(raw.get("id", "")),
            posted_date=parse_iso(raw.get("updated_at")),
        )
