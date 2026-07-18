"""HTTP helpers shared by adapters: browser-like UA, retrying GET/POST JSON and text fetch.

Ported from job-scraper-main/scrapers/__init__.py; never raises — callers get None on
failure (network error, timeout, or non-200 after retries).
"""

import os
import time
from typing import Any

import requests

# Browser-like User-Agent. Required by some ATS endpoints — Workday's CxS API
# returns 403 to a bare requests UA — and sent by the others to be safe.
# Override per-environment with the USER_AGENT env var if it ever gets blocked.
USER_AGENT = os.environ.get(
    "USER_AGENT",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
)
_RETRY_STATUS = {429, 500, 502, 503, 504}


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT})
    return s


def _request(
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    json_body: Any | None = None,
    timeout: float = 15.0,
    max_retries: int = 3,
) -> requests.Response | None:
    hdrs = {"User-Agent": USER_AGENT, **(headers or {})}
    for attempt in range(max_retries):
        try:
            resp = requests.request(
                method, url, params=params, headers=hdrs, json=json_body, timeout=timeout
            )
        except requests.RequestException:
            time.sleep(0.5 * (attempt + 1))
            continue
        if resp.status_code in _RETRY_STATUS:
            time.sleep(0.5 * (attempt + 1))
            continue
        return resp
    return None


def get_json(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
    max_retries: int = 3,
) -> Any | None:
    resp = _request(
        "GET", url, params=params, headers=headers, timeout=timeout, max_retries=max_retries
    )
    if resp is None or resp.status_code != 200:
        return None
    try:
        return resp.json()
    except ValueError:
        return None


def post_json(
    url: str,
    *,
    json_body: Any,
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
    max_retries: int = 3,
) -> Any | None:
    resp = _request(
        "POST", url, json_body=json_body, headers=headers, timeout=timeout, max_retries=max_retries
    )
    if resp is None or resp.status_code != 200:
        return None
    try:
        return resp.json()
    except ValueError:
        return None


def get_text(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
    max_retries: int = 3,
) -> str | None:
    resp = _request("GET", url, headers=headers, timeout=timeout, max_retries=max_retries)
    if resp is None or resp.status_code != 200:
        return None
    return resp.text
