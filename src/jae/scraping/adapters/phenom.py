"""Phenom People adapter: POST {host}/widgets refineSearch, paginated on from.

Ported from job-scraper-main/scrapers/phenom.py. No auth; keywords="intern" filters
server-side. Returns a ready-made applyUrl and a clean ISO postedDate.
"""

from typing import Any

from jae.scraping.base import FetchOptions, RawJobData, SourceAdapter
from jae.scraping.dates import parse_iso
from jae.scraping.http import post_json
from jae.scraping.registry import register

PAGE_SIZE = 50
MAX_PAGES = 20  # bound load: 1000 postings/source
KEYWORDS = "intern"


def _body(frm: int, size: int) -> dict[str, Any]:
    return {
        "lang": "en_us",
        "deviceType": "desktop",
        "country": "us",
        "pageName": "search-results",
        "ddoKey": "refineSearch",
        "sortBy": "",
        "subsearch": "",
        "from": frm,
        "jobs": True,
        "counts": True,
        "all_fields": ["category", "country", "state", "city"],
        "size": size,
        "keywords": KEYWORDS,
        "global": True,
    }


@register
class PhenomAdapter(SourceAdapter):
    source_type = "phenom"

    def fetch(self, source: Any, opts: FetchOptions) -> list[RawJobData]:
        out: list[RawJobData] = []
        cfg = source.config or {}
        host = cfg.get("host")
        if not host:
            return out

        url = f"https://{host}/widgets"
        try:
            frm = 0
            for _ in range(MAX_PAGES):
                if len(out) >= opts.max_items:
                    break
                payload = post_json(
                    url,
                    json_body=_body(frm, PAGE_SIZE),
                    headers={"Content-Type": "application/json", "Accept": "application/json"},
                    timeout=opts.timeout,
                )
                if not isinstance(payload, dict):
                    break
                refine = payload.get("refineSearch") or {}
                jobs = ((refine.get("data") or {}).get("jobs")) or []
                if not jobs:
                    break

                for job in jobs:
                    if len(out) >= opts.max_items:
                        break
                    title = (job.get("title") or "").strip()
                    if not title:
                        continue
                    location = (job.get("cityStateCountry") or job.get("location") or "").strip()
                    posted_date = parse_iso(job.get("postedDate") or job.get("dateCreated"))
                    company = source.config.get("name") or source.key.replace("-", " ").title()
                    out.append(
                        RawJobData(
                            company=company,
                            title=title,
                            location=location,
                            apply_url=(job.get("applyUrl") or "").strip(),
                            source_key="phenom",
                            source_job_id=str(job.get("reqId") or job.get("jobId") or ""),
                            posted_date=posted_date,
                        )
                    )

                frm += PAGE_SIZE
                if frm >= refine.get("totalHits", 0):
                    break
        except Exception:
            import structlog

            structlog.get_logger("jae.scraping").warning(
                "adapter_fetch_error", source_type=self.source_type, exc_info=True
            )
        return out

    def health_check(self, source: Any) -> bool:
        cfg = source.config or {}
        host = cfg.get("host")
        if not host:
            return False
        try:
            payload = post_json(
                f"https://{host}/widgets",
                json_body=_body(0, 1),
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                timeout=5.0,
            )
            return payload is not None
        except Exception:
            return False
