"""SmartRecruiters ATS adapter: GET api.smartrecruiters.com/v1/companies/{slug}/postings.

Ported from job-scraper-main/scrapers/smartrecruiters.py. Public, no auth, paginated
on `offset` up to `totalFound`, capped at MAX_PAGES; overrides fetch() to walk pages.
"""

from typing import Any

from jae.scraping import ats
from jae.scraping.ats import AtsAdapter
from jae.scraping.base import FetchOptions, RawJobData
from jae.scraping.dates import parse_iso
from jae.scraping.registry import register

PAGE_SIZE = 100
MAX_PAGES = 30


@register
class SmartRecruitersAdapter(AtsAdapter):
    source_type = "smartrecruiters"

    def _board_url(self, config: dict[str, Any]) -> str:
        return f"https://api.smartrecruiters.com/v1/companies/{config['slug']}/postings"

    def _iter_raw(self, payload: Any) -> list[dict[str, Any]]:
        return payload.get("content", []) if isinstance(payload, dict) else []

    def fetch(self, source: Any, opts: FetchOptions) -> list[RawJobData]:
        out: list[RawJobData] = []
        try:
            url = self._board_url(source.config)
            offset = 0
            for _ in range(MAX_PAGES):
                if len(out) >= opts.max_items:
                    break
                payload = ats.get_json(
                    url,
                    params={"limit": PAGE_SIZE, "offset": offset},
                    timeout=opts.timeout,
                )
                if payload is None:
                    break
                content = self._iter_raw(payload)
                if not content:
                    break
                for raw in content:
                    if len(out) >= opts.max_items:
                        break
                    item = self._parse_item(raw, source)
                    if item is not None:
                        out.append(item)
                offset += PAGE_SIZE
                if offset >= payload.get("totalFound", 0):
                    break
        except Exception:
            import structlog

            structlog.get_logger("jae.scraping").warning(
                "adapter_fetch_error", source_type=self.source_type, exc_info=True
            )
        return out

    def _parse_item(self, raw: dict[str, Any], source: Any) -> RawJobData | None:
        title = (raw.get("name") or "").strip()
        if not title:
            return None
        loc = raw.get("location") or {}
        location = (loc.get("fullLocation") or "").strip()
        if not location:
            parts = [loc.get("city"), loc.get("region"), loc.get("country")]
            location = ", ".join(p for p in parts if p)
        if loc.get("remote"):
            location = f"{location} (Remote)".strip() if location else "Remote"
        job_id = raw.get("id", "")
        slug = source.config["slug"]
        return RawJobData(
            company=source.config.get("name") or source.key.replace("-", " ").title(),
            title=title,
            location=location,
            apply_url=f"https://jobs.smartrecruiters.com/{slug}/{job_id}",
            source_key="smartrecruiters",
            source_job_id=str(job_id),
            posted_date=parse_iso(raw.get("releasedDate")),
        )
