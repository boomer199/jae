"""Hacker News "Who is Hiring" adapter: Algolia search, monthly top-level comments.

Ported from Vialis hn_whos_hiring.py. Config {item_id} optional; default discovers the
latest thread via search_by_date. Each top-level comment becomes one RawJobData.
"""

import html as _html
import re
from typing import Any

from jae.scraping.base import FetchOptions, RawJobData, SourceAdapter
from jae.scraping.http import get_json
from jae.scraping.registry import register

_ALGOLIA = "https://hn.algolia.com/api/v1"
_ITEM_URL = "https://news.ycombinator.com/item?id={}"
_MIN_DESC_LEN = 80
_COMP_RE = re.compile(
    r"\$[\d,]+k?(?:\s*[-–]\s*\$[\d,]+k?)?(?:\s*/\s*(?:yr|year|hr|hour|mo|month))?",
    re.IGNORECASE,
)


def _strip_html(raw: str) -> str:
    text = _html.unescape(raw)
    text = re.sub(r"<p\b[^>]*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</p>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _parse_first_line(line: str) -> tuple[str, str, str]:
    parts = [p.strip() for p in line.split("|") if p.strip()]
    company = parts[0] if parts else ""
    title = parts[1] if len(parts) > 1 else ""
    location = parts[2] if len(parts) > 2 else ""
    return company, title, location


@register
class HnAdapter(SourceAdapter):
    source_type = "hn"

    def fetch(self, source: Any, opts: FetchOptions) -> list[RawJobData]:
        out: list[RawJobData] = []
        try:
            cfg = source.config or {}
            story_id = cfg.get("item_id") or self._find_thread_id(opts)
            if not story_id:
                return out
            page = 0
            while len(out) < opts.max_items:
                payload = get_json(
                    f"{_ALGOLIA}/search",
                    params={
                        "tags": f"comment,story_{story_id}",
                        "hitsPerPage": 1000,
                        "page": page,
                    },
                    timeout=opts.timeout,
                )
                if not isinstance(payload, dict):
                    break
                hits = payload.get("hits") or []
                if not hits:
                    break
                for hit in hits:
                    if len(out) >= opts.max_items:
                        break
                    if hit.get("parent_id") != int(story_id):
                        continue
                    item = self._parse_comment(hit)
                    if item is not None:
                        out.append(item)
                nb_pages = payload.get("nbPages", 1)
                page += 1
                if page >= nb_pages:
                    break
        except Exception:
            import structlog

            structlog.get_logger("jae.scraping").warning(
                "adapter_fetch_error", source_type=self.source_type, exc_info=True
            )
        return out

    def _find_thread_id(self, opts: FetchOptions) -> str | None:
        payload = get_json(
            f"{_ALGOLIA}/search_by_date",
            params={
                "tags": "ask_hn,author_whoishiring",
                "query": "who is hiring",
                "hitsPerPage": 5,
            },
            timeout=opts.timeout,
        )
        if not isinstance(payload, dict):
            return None
        hits = payload.get("hits") or []
        for hit in hits:
            if "hiring" in (hit.get("title") or "").lower():
                return str(hit["objectID"])
        return str(hits[0]["objectID"]) if hits else None

    def _parse_comment(self, hit: dict[str, Any]) -> RawJobData | None:
        raw_html = hit.get("comment_text") or ""
        if not raw_html:
            return None
        description = _strip_html(raw_html)
        if len(description) < _MIN_DESC_LEN:
            return None
        lines = [ln.strip() for ln in description.split("\n") if ln.strip()]
        first_line = lines[0] if lines else description[:200]
        company, title, location = _parse_first_line(first_line)
        # "Who is hiring" job posts follow "Company | Role | Location | ..."; a first line without
        # that pipe structure is not a job (tool ads, "seeking work" posts, meta replies) -- skip it
        # rather than emit a title-less "Unknown Role" row whose company is the raw comment text,
        # which pollutes the catalog and company search.
        if not company or not title:
            return None
        comp_match = _COMP_RE.search(description)
        created_at = hit.get("created_at") or ""
        return RawJobData(
            company=company,
            title=title,
            location=location,
            apply_url=_ITEM_URL.format(hit["objectID"]),
            source_key="hn",
            source_job_id=str(hit["objectID"]),
            description=description,
            compensation=comp_match.group(0).strip() if comp_match else "",
            posted_date=created_at[:10] or None,
        )

    def health_check(self, source: Any) -> bool:
        try:
            payload = get_json(
                f"{_ALGOLIA}/search", params={"query": "ping", "hitsPerPage": 1}, timeout=5.0
            )
            return payload is not None
        except Exception:
            return False
