"""The Muse aggregator adapter: GET themuse.com/api/public/jobs, paginated by page/page_count.

Ported from Vialis themuse.py; category/level filters are configurable via source.config.
"""

from typing import Any

from jae.scraping.base import FetchOptions, RawJobData, SourceAdapter
from jae.scraping.dates import parse_iso
from jae.scraping.html import strip_html
from jae.scraping.http import get_json
from jae.scraping.registry import register

_API = "https://www.themuse.com/api/public/jobs"
_MAX_PAGES = 10
_DEFAULT_CATEGORIES = ["Software Engineering", "Data Science", "Engineering", "IT"]


@register
class MuseAdapter(SourceAdapter):
    source_type = "muse"

    def fetch(self, source: Any, opts: FetchOptions) -> list[RawJobData]:
        out: list[RawJobData] = []
        cfg = source.config or {}
        categories = cfg.get("categories") or _DEFAULT_CATEGORIES
        level = cfg.get("level", "Internship")
        try:
            page = 0
            page_count = 1
            while page < page_count and page < _MAX_PAGES and len(out) < opts.max_items:
                payload = get_json(
                    _API,
                    params={"page": page, "category": categories, "level": level},
                    timeout=opts.timeout,
                )
                if not isinstance(payload, dict):
                    break
                page_count = int(payload.get("page_count") or 1)
                results = payload.get("results") or []
                if not results:
                    break
                for raw in results:
                    if len(out) >= opts.max_items:
                        break
                    item = self._parse_item(raw)
                    if item is not None:
                        out.append(item)
                page += 1
        except Exception:
            import structlog

            structlog.get_logger("jae.scraping").warning(
                "adapter_fetch_error", source_type=self.source_type, exc_info=True
            )
        return out

    def _parse_item(self, raw: dict[str, Any]) -> RawJobData | None:
        title = (raw.get("name") or "").strip()
        company = ((raw.get("company") or {}).get("name") or "").strip()
        if not title or not company:
            return None
        locations = [
            loc.get("name", "").strip() for loc in (raw.get("locations") or []) if loc.get("name")
        ]
        return RawJobData(
            company=company,
            title=title,
            location=", ".join(locations),
            apply_url=((raw.get("refs") or {}).get("landing_page") or "").strip(),
            source_key="muse",
            source_job_id=str(raw.get("id") or ""),
            description=strip_html(raw.get("contents") or ""),
            posted_date=parse_iso(raw.get("publication_date")),
        )

    def health_check(self, source: Any) -> bool:
        try:
            payload = get_json(_API, params={"page": 0}, timeout=5.0)
            return isinstance(payload, dict) and "results" in payload
        except Exception:
            return False
