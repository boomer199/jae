"""SimplifyJobs aggregator adapter: GET the community internship-cycle listings.json.

Ported from job-scraper-main/scrapers/simplifyjobs.py; this is the big-tech backstop
since it covers companies not yet in the ATS/direct catalog.
"""

from datetime import UTC, date, datetime
from typing import Any

from jae.scraping.base import FetchOptions, RawJobData, SourceAdapter
from jae.scraping.http import get_json
from jae.scraping.registry import register

_LISTINGS_URL = (
    "https://raw.githubusercontent.com/SimplifyJobs/"
    "Summer2026-Internships/refs/heads/dev/.github/scripts/listings.json"
)


def _current_cycle_years() -> set[int]:
    year = date.today().year
    return {year, year + 1}


def _term_is_current(term: str) -> bool:
    if not term or term == "N/A":
        return True
    return any(str(y) in term for y in _current_cycle_years())


@register
class SimplifyAdapter(SourceAdapter):
    source_type = "simplify"

    def fetch(self, source: Any, opts: FetchOptions) -> list[RawJobData]:
        out: list[RawJobData] = []
        try:
            cfg = source.config or {}
            url = cfg.get("url") or _LISTINGS_URL
            payload = get_json(url, timeout=opts.timeout)
            if not isinstance(payload, list):
                return out
            for raw in payload:
                if len(out) >= opts.max_items:
                    break
                item = self._parse_item(raw)
                if item is not None:
                    out.append(item)
        except Exception:
            import structlog

            structlog.get_logger("jae.scraping").warning(
                "adapter_fetch_error", source_type=self.source_type, exc_info=True
            )
        return out

    def _parse_item(self, raw: dict[str, Any]) -> RawJobData | None:
        if not raw.get("active"):
            return None
        if not raw.get("is_visible", True):
            return None
        terms = raw.get("terms") or []
        if terms and not any(_term_is_current(t) for t in terms):
            return None
        title = (raw.get("title") or "").strip()
        if not title:
            return None
        locations = raw.get("locations") or []
        posted_date = None
        epoch = raw.get("date_posted")
        if epoch:
            try:
                posted_date = datetime.fromtimestamp(int(epoch), tz=UTC).date().isoformat()
            except (ValueError, OSError, OverflowError):
                posted_date = None
        return RawJobData(
            company=(raw.get("company_name") or "").strip(),
            title=title,
            location=locations[0] if locations else "",
            apply_url=raw.get("url") or "",
            source_key="simplify",
            source_job_id=str(raw.get("id") or ""),
            posted_date=posted_date,
        )

    def health_check(self, source: Any) -> bool:
        try:
            cfg = source.config or {}
            url = cfg.get("url") or _LISTINGS_URL
            payload = get_json(url, timeout=5.0)
            return isinstance(payload, list)
        except Exception:
            return False
