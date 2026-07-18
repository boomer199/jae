"""HTML helpers for adapters: tag stripping and og:description extraction from raw pages.

Used when an ATS's JSON payload lacks a plain-text description and the adapter falls
back to scraping the job's HTML page directly.
"""

import html as _html
import re

_TAG_RE = re.compile(r"<[^>]+>")
_OG_RE = re.compile(
    r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\'](.*?)["\']',
    re.IGNORECASE | re.DOTALL,
)


def strip_html(s: str) -> str:
    if not s:
        return ""
    return _html.unescape(_TAG_RE.sub("", s)).replace("\xa0", " ").strip()


def extract_og_description(page_html: str) -> str:
    if not page_html:
        return ""
    m = _OG_RE.search(page_html)
    return _html.unescape(m.group(1)).strip() if m else ""
