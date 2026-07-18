"""RemoteOK aggregator adapter: GET remoteok.com/api (array; first element is metadata).

Ported from Vialis remoteok.py; the endpoint 403s without a User-Agent header.
"""

from typing import Any

from jae.scraping.base import FetchOptions, RawJobData, SourceAdapter
from jae.scraping.html import strip_html
from jae.scraping.http import get_json
from jae.scraping.registry import register

_API = "https://remoteok.com/api"
_HEADERS = {"User-Agent": "JAE-JobSearch/1.0 (personal job-search agent)"}


@register
class RemoteOkAdapter(SourceAdapter):
    source_type = "remoteok"

    def fetch(self, source: Any, opts: FetchOptions) -> list[RawJobData]:
        out: list[RawJobData] = []
        try:
            payload = get_json(_API, headers=_HEADERS, timeout=opts.timeout)
            if not isinstance(payload, list):
                return out
            for raw in payload:
                if len(out) >= opts.max_items:
                    break
                if not isinstance(raw, dict) or "legal" in raw:
                    continue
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
        title = (raw.get("position") or "").strip()
        company = (raw.get("company") or "").strip()
        if not title or not company:
            return None
        date = raw.get("date")
        posted_date = str(date)[:10] if isinstance(date, str) and date else None
        return RawJobData(
            company=company,
            title=title,
            location=(raw.get("location") or "Remote").strip(),
            apply_url=(raw.get("url") or "").strip(),
            source_key="remoteok",
            source_job_id=str(raw.get("id") or raw.get("slug") or ""),
            description=strip_html(raw.get("description") or ""),
            posted_date=posted_date,
        )

    def health_check(self, source: Any) -> bool:
        try:
            payload = get_json(_API, headers=_HEADERS, timeout=5.0)
            return isinstance(payload, list) and len(payload) > 0
        except Exception:
            return False
