"""Remotive aggregator adapter: GET remotive.com/api/remote-jobs?search=intern.

Ported from Vialis remotive.py; the API itself keyword-filters to internship-ish roles.
"""

from typing import Any

from jae.scraping.base import FetchOptions, RawJobData, SourceAdapter
from jae.scraping.html import strip_html
from jae.scraping.http import get_json
from jae.scraping.registry import register

_API = "https://remotive.com/api/remote-jobs"


@register
class RemotiveAdapter(SourceAdapter):
    source_type = "remotive"

    def fetch(self, source: Any, opts: FetchOptions) -> list[RawJobData]:
        out: list[RawJobData] = []
        try:
            payload = get_json(
                _API, params={"search": "intern", "limit": opts.max_items}, timeout=opts.timeout
            )
            if not isinstance(payload, dict):
                return out
            for raw in payload.get("jobs") or []:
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
        title = (raw.get("title") or "").strip()
        company = (raw.get("company_name") or "").strip()
        if not title or not company:
            return None
        pub = raw.get("publication_date")
        posted_date = str(pub)[:10] if isinstance(pub, str) and pub else None
        return RawJobData(
            company=company,
            title=title,
            location=(raw.get("candidate_required_location") or "Remote").strip(),
            apply_url=(raw.get("url") or "").strip(),
            source_key="remotive",
            source_job_id=str(raw.get("id") or ""),
            description=strip_html(raw.get("description") or ""),
            posted_date=posted_date,
        )

    def health_check(self, source: Any) -> bool:
        try:
            payload = get_json(_API, params={"limit": 1}, timeout=5.0)
            return isinstance(payload, dict) and "jobs" in payload
        except Exception:
            return False
