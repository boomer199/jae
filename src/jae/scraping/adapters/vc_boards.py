"""VC board adapter: a16z/Sequoia (Consider platform CSRF flow) and YC (WAAS, discovery-only).

Ported from job-scraper-main/scrapers/vc_boards.py. Consider boards (a16z, sequoia): GET
the board page, regex out window.serverInitialData for the CSRF token, then POST
/api-boards/search-jobs with that token in the same session, paginating on meta.from
until fewer jobs than requested come back. YC/WAAS: GET the jobs page, regex out the
<meta name="csrf-token"> tag, then GET /jobs/search with that token. A missing/na CSRF
token means the page shape drifted — fetch() returns [] rather than guessing at a broken
flow.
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
_YC_CSRF_RE = re.compile(r'name="csrf-token"\s+content="([^"]+)"')

# The config's "board" value is a short discriminator, not the Consider platform's real
# board.id — the reference hardcodes the two separately per VC (fetch_a16z/fetch_sequoia),
# since the API host (api_base) can also differ from the page's own host (Sequoia's page
# is on www.sequoiacap.com but its API is on jobs.sequoiacap.com). Sending the short name
# straight through as board.id silently returns zero results (live-verified against the
# Consider API).
_CONSIDER_BOARDS: dict[str, dict[str, str]] = {
    "a16z": {"board_id": "andreessen-horowitz", "api_base": "https://jobs.a16z.com"},
    "sequoia": {"board_id": "sequoia-capital", "api_base": "https://jobs.sequoiacap.com"},
}


def _api_base(page_url: str) -> str:
    return "/".join(page_url.split("/")[:3])


@register
class VcBoardAdapter(SourceAdapter):
    source_type = "vc_board"

    def fetch(self, source: Any, opts: FetchOptions) -> list[RawJobData]:
        out: list[RawJobData] = []
        cfg = source.config or {}
        page_url = cfg.get("url")
        board = cfg.get("board")
        if not (page_url and board):
            return out

        if board == "yc":
            return self._fetch_yc(source, page_url, opts)

        consider_board = _CONSIDER_BOARDS.get(board)
        if consider_board is None:
            return out
        board_id = consider_board["board_id"]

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

            api_base = consider_board.get("api_base") or _api_base(page_url)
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
            source_job_id=str(raw.get("jobId") or ""),
            posted_date=parse_iso(raw.get("timeStamp")),
        )

    def _fetch_yc(self, source: Any, page_url: str, opts: FetchOptions) -> list[RawJobData]:
        """WAAS discovery flow: GET the jobs page, extract the meta csrf-token, GET
        /jobs/search with it. Apply URLs point at accounts gated behind login — this
        board is discovery-only, per the brief."""
        out: list[RawJobData] = []
        try:
            html = get_text(page_url, timeout=opts.timeout)
            if not html:
                return out

            m = _YC_CSRF_RE.search(html)
            if not m:
                return out
            csrf = m.group(1)
            if not csrf:
                return out

            api_base = _api_base(page_url)
            search_url = f"{api_base}/jobs/search"
            s = session()
            s.headers.update(
                {
                    "X-CSRF-Token": csrf,
                    "Accept": "application/json, text/plain, */*",
                    "X-Requested-With": "XMLHttpRequest",
                    "Referer": page_url,
                }
            )

            resp = s.get(
                search_url,
                params={"q": "intern", "type": "internship"},
                timeout=opts.timeout,
            )
            payload = resp.json()
            if not isinstance(payload, dict):
                return out

            for raw in payload.get("jobs") or []:
                if len(out) >= opts.max_items:
                    break
                item = self._parse_yc_item(raw)
                if item is not None:
                    out.append(item)
        except Exception:
            import structlog

            structlog.get_logger("jae.scraping").warning(
                "adapter_fetch_error", source_type=self.source_type, exc_info=True
            )
        return out

    def _parse_yc_item(self, raw: dict[str, Any]) -> RawJobData | None:
        title = (raw.get("title") or "").strip()
        if not title:
            return None

        return RawJobData(
            company=(raw.get("companyName") or "").strip(),
            title=title,
            location=(raw.get("location") or "").strip(),
            apply_url=raw.get("applyUrl") or "",
            source_key="vc_board",
            source_job_id=str(raw.get("id") or raw.get("jobId") or ""),
            posted_date=None,
        )

    def health_check(self, source: Any) -> bool:
        cfg = source.config or {}
        page_url = cfg.get("url")
        board = cfg.get("board")
        if not page_url:
            return False
        try:
            html = get_text(page_url, timeout=5.0)
            if not html:
                return False
            if board == "yc":
                return bool(_YC_CSRF_RE.search(html))
            return bool(_SERVER_DATA_RE.search(html))
        except Exception:
            return False
