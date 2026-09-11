"""Workday CxS adapter: POST wday/cxs/{tenant}/{site}/jobs, paginated, browser UA required.

Ported from job-scraper-main/scrapers/workday.py. Handles both host layouts
(myworkdayjobs subdomain vs. myworkdaysite path-based) and Workday's relative
"Posted N Days Ago" dates via dates.parse_relative. Description is left empty;
Task 11's enrich stage fills it from the apply page's og:description meta tag.
"""

from typing import Any

from jae.scraping.base import FetchOptions, RawJobData, SourceAdapter
from jae.scraping.dates import parse_relative
from jae.scraping.http import post_json
from jae.scraping.registry import register

PAGE_SIZE = 20  # Workday API hard cap
MAX_PAGES = 25  # bound load: 500 postings/source
SEARCH_TEXT = "intern"


def _urls(tenant: str, dc: str, site: str, host: str) -> tuple[str, str]:
    """Return (list_url, apply_url_prefix) for the given host layout."""
    if host == "myworkdaysite":
        base = f"https://{dc}.myworkdaysite.com"
        job_prefix = f"{base}/recruiting/{tenant}/{site}"
    else:  # myworkdayjobs (default)
        base = f"https://{tenant}.{dc}.myworkdayjobs.com"
        job_prefix = f"{base}/{site}"
    return f"{base}/wday/cxs/{tenant}/{site}/jobs", job_prefix


@register
class WorkdayAdapter(SourceAdapter):
    source_type = "workday"

    def fetch(self, source: Any, opts: FetchOptions) -> list[RawJobData]:
        out: list[RawJobData] = []
        cfg = source.config or {}
        tenant, dc, site = cfg.get("tenant"), cfg.get("dc"), cfg.get("site")
        if not (tenant and dc and site):
            return out

        list_url, job_prefix = _urls(tenant, dc, site, cfg.get("host", "myworkdayjobs"))
        # Optional per-source Workday facet filter (e.g. {"locationCountry": ["<uuid>"]}) so a large
        # multinational tenant can be scoped -- e.g. P&G to US roles, which Workday otherwise buries
        # under its international postings. Absent/empty = no filter (default, unchanged behaviour).
        applied_facets = cfg.get("applied_facets") or {}
        try:
            offset = 0
            for _ in range(MAX_PAGES):
                if len(out) >= opts.max_items:
                    break
                body = {
                    "appliedFacets": applied_facets,
                    "limit": PAGE_SIZE,
                    "offset": offset,
                    "searchText": SEARCH_TEXT,
                }
                payload = post_json(
                    list_url,
                    json_body=body,
                    headers={"Content-Type": "application/json", "Accept": "application/json"},
                    timeout=opts.timeout,
                )
                if not isinstance(payload, dict):
                    break
                jobs = payload.get("jobPostings") or []
                if not jobs:
                    break

                for raw in jobs:
                    if len(out) >= opts.max_items:
                        break
                    title = (raw.get("title") or "").strip()
                    if not title:
                        continue
                    path = raw.get("externalPath") or ""
                    company = source.config.get("name") or source.key.replace("-", " ").title()
                    out.append(
                        RawJobData(
                            company=company,
                            title=title,
                            location=(raw.get("locationsText") or "").strip(),
                            apply_url=f"{job_prefix}{path}",
                            source_key="workday",
                            source_job_id=path,
                            posted_date=parse_relative(raw.get("postedOn")),
                        )
                    )

                offset += PAGE_SIZE
                if offset >= payload.get("total", 0):
                    break
        except Exception:
            import structlog

            structlog.get_logger("jae.scraping").warning(
                "adapter_fetch_error", source_type=self.source_type, exc_info=True
            )
        return out

    def health_check(self, source: Any) -> bool:
        cfg = source.config or {}
        tenant, dc, site = cfg.get("tenant"), cfg.get("dc"), cfg.get("site")
        if not (tenant and dc and site):
            return False
        list_url, _ = _urls(tenant, dc, site, cfg.get("host", "myworkdayjobs"))
        try:
            payload = post_json(
                list_url,
                json_body={
                    "appliedFacets": cfg.get("applied_facets") or {},
                    "limit": 1,
                    "offset": 0,
                    "searchText": SEARCH_TEXT,
                },
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                timeout=5.0,
            )
            return payload is not None
        except Exception:
            return False
