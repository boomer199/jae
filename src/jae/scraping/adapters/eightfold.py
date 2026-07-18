"""Eightfold adapter: GET {tenant}.eightfold.ai/api/apply/v2/jobs, paginated on start.

Ported from job-scraper-main/scrapers/eightfold.py. No auth; the response carries
a ready-made canonicalPositionUrl and epoch timestamps (t_update/t_create).
"""

from datetime import UTC, datetime
from typing import Any

from jae.scraping.base import FetchOptions, RawJobData, SourceAdapter
from jae.scraping.http import get_json
from jae.scraping.registry import register

PAGE_SIZE = 10  # API hard cap
MAX_PAGES = 50  # bound load: 500 postings/source
QUERY = "intern"


def _epoch_to_iso(value: Any) -> str | None:
    try:
        return datetime.fromtimestamp(int(value), tz=UTC).date().isoformat()
    except (ValueError, TypeError, OSError):
        return None


@register
class EightfoldAdapter(SourceAdapter):
    source_type = "eightfold"

    def fetch(self, source: Any, opts: FetchOptions) -> list[RawJobData]:
        out: list[RawJobData] = []
        cfg = source.config or {}
        tenant, domain = cfg.get("tenant"), cfg.get("domain")
        if not (tenant and domain):
            return out

        url = f"https://{tenant}.eightfold.ai/api/apply/v2/jobs"
        try:
            start = 0
            for _ in range(MAX_PAGES):
                if len(out) >= opts.max_items:
                    break
                payload = get_json(
                    url,
                    params={
                        "domain": domain,
                        "start": start,
                        "num": PAGE_SIZE,
                        "query": QUERY,
                        "sort_by": "relevance",
                    },
                    headers={"Accept": "application/json"},
                    timeout=opts.timeout,
                )
                if not isinstance(payload, dict):
                    break
                positions = payload.get("positions") or []
                if not positions:
                    break

                for pos in positions:
                    if len(out) >= opts.max_items:
                        break
                    title = (pos.get("name") or "").strip()
                    if not title:
                        continue
                    location = (pos.get("location") or "").strip()
                    if not location:
                        locs = pos.get("locations") or []
                        location = ", ".join(locs) if isinstance(locs, list) else ""
                    apply_url = pos.get("canonicalPositionUrl") or (
                        f"https://{tenant}.eightfold.ai/careers/job/{pos.get('id', '')}"
                    )
                    posted_date = _epoch_to_iso(pos.get("t_update")) or _epoch_to_iso(
                        pos.get("t_create")
                    )
                    company = source.config.get("name") or source.key.replace("-", " ").title()
                    out.append(
                        RawJobData(
                            company=company,
                            title=title,
                            location=location,
                            apply_url=apply_url,
                            source_key="eightfold",
                            source_job_id=str(pos.get("id", "")),
                            posted_date=posted_date,
                        )
                    )

                start += PAGE_SIZE
                if start >= payload.get("count", 0):
                    break
        except Exception:
            import structlog

            structlog.get_logger("jae.scraping").warning(
                "adapter_fetch_error", source_type=self.source_type, exc_info=True
            )
        return out

    def health_check(self, source: Any) -> bool:
        cfg = source.config or {}
        tenant, domain = cfg.get("tenant"), cfg.get("domain")
        if not (tenant and domain):
            return False
        try:
            payload = get_json(
                f"https://{tenant}.eightfold.ai/api/apply/v2/jobs",
                params={"domain": domain, "start": 0, "num": 1, "query": QUERY},
                headers={"Accept": "application/json"},
                timeout=5.0,
            )
            return payload is not None
        except Exception:
            return False
