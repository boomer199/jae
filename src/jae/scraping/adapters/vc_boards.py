"""VC board adapter: a16z/Sequoia (Consider platform CSRF flow) and YC (WAAS, discovery-only).

Ported from job-scraper-main/scrapers/vc_boards.py. GET the board page, regex out
window.serverInitialData for the CSRF token, then POST /api-boards/search-jobs with
that token in the same session, paginating on meta.from until fewer jobs than
requested come back. A missing/na CSRF token means the page shape drifted — fetch()
returns [] rather than guessing at a broken flow.
"""

import json
import re
from typing import Any

from jae.scraping.base import FetchOptions, RawJobData, SourceAdapter
from jae.scraping.dates import parse_iso
from jae.scraping.http import get_text, session
from jae.scraping.registry import register

PAGE_SIZE = 100
_SERVER_DATA_RE = re.compile(r"window\.serverInitialData = ({.*?});\s*\n", re.DOTALL)


def _api_base(page_url: str) -> str:
    return "/".join(page_url.split("/")[:3])


@register
class VcBoardAdapter(SourceAdapter):
    source_type = "vc_board"

    def fetch(self, source: Any, opts: FetchOptions) -> list[RawJobData]:
        out: list[RawJobData] = []
        cfg = source.config or {}
        page_url = cfg.get("url")
        board_id = cfg.get("board")
        if not (page_url and board_id):
            return out

        try:
            html = get_text(page_url, timeout=opts.timeout)
            if not html:
                return out

            m = _SERVER_DATA_RE.search(html)
            if not m:
                return out
            try:
                page_data = json.loads(m.group(1))
            except ValueError:
                return out

            csrf = page_data.get("csrfToken", "")
            if not csrf:
                return out

            api_base = _api_base(page_url)
            s = session()
            s.headers.update(
                {
                    "X-CSRF-Token": csrf,
                    "Accept": "application/json",
                    "Origin": api_base,
                    "Referer": page_url,
                }
            )

            from_idx = 0
            while len(out) < opts.max_items:
                body: dict[str, Any] = {
                    "meta": {"size": PAGE_SIZE, "from": from_idx},
                    "board": {"id": board_id, "isParent": True},
                    "query": {"internshipOnly": True},
                    "grouped": False,
                }
                resp = s.post(f"{api_base}/api-boards/search-jobs", json=body, timeout=opts.timeout)
                payload = resp.json()
                if not isinstance(payload, dict):
                    break

                jobs = payload.get("jobs") or []
                total = payload.get("total", 0)
                for raw in jobs:
                    if len(out) >= opts.max_items:
                        break
                    item = self._parse_item(raw, source)
                    if item is not None:
                        out.append(item)

                from_idx += len(jobs)
                if not jobs or from_idx >= total:
                    break
        except Exception:
            import structlog

            structlog.get_logger("jae.scraping").warning(
                "adapter_fetch_error", source_type=self.source_type, exc_info=True
            )
        return out

    def _parse_item(self, raw: dict[str, Any], source: Any) -> RawJobData | None:
        title = (raw.get("title") or "").strip()
        if not title:
            return None

        locations = raw.get("locations") or []
        location = locations[0] if locations else ""

        return RawJobData(
            company=(raw.get("companyName") or "").strip(),
            title=title,
            location=location,
            apply_url=raw.get("url") or raw.get("applyUrl") or "",
            source_key="vc_board",
            source_job_id=str(raw.get("id") or ""),
            posted_date=parse_iso(raw.get("timeStamp")),
        )

    def health_check(self, source: Any) -> bool:
        cfg = source.config or {}
        page_url = cfg.get("url")
        if not page_url:
            return False
        try:
            html = get_text(page_url, timeout=5.0)
            return bool(html and _SERVER_DATA_RE.search(html))
        except Exception:
            return False
