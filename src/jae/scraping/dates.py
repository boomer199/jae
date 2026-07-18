"""Date normalization helpers: ISO/epoch parsing and Workday-style relative text.

parse_relative ports job-scraper-main/scrapers/workday.py's _parse_posted_on, which
approximates an ISO date from strings like "Posted Today" / "Posted 30+ Days Ago".
"""

import re
from datetime import date, timedelta
from typing import Any

from dateutil import parser as _dtp


def parse_iso(value: Any) -> str | None:
    if not value:
        return None
    try:
        return str(_dtp.parse(str(value)).date().isoformat())
    except (ValueError, TypeError, OverflowError):
        return None


def parse_epoch_ms(ms: Any) -> str | None:
    try:
        return date.fromtimestamp(int(ms) / 1000).isoformat()
    except (ValueError, TypeError, OSError, OverflowError):
        return None


def parse_relative(text: str | None) -> str | None:
    if not text:
        return None
    t = text.lower()
    today = date.today()
    if "today" in t:
        return today.isoformat()
    if "yesterday" in t:
        return (today - timedelta(days=1)).isoformat()
    m = re.search(r"(\d+)\+?\s*day", t)
    if m:
        return (today - timedelta(days=int(m.group(1)))).isoformat()
    m = re.search(r"(\d+)\+?\s*month", t)
    if m:
        return (today - timedelta(days=30 * int(m.group(1)))).isoformat()
    return None
