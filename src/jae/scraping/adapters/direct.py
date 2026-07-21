"""Direct big-tech adapter: one company careers backend has no shared ATS platform.

Dispatches on `source.config["company"]` to a per-company `_fetch_<company>` function.
Amazon/Google are verified live; Microsoft/Apple/Tesla/Meta are best-effort (yield [] on failure).
"""

import json
import re
from typing import Any
from urllib.parse import urlencode

from jae.scraping.base import FetchOptions, RawJobData, SourceAdapter
from jae.scraping.dates import parse_epoch_ms, parse_iso
from jae.scraping.http import get_json, get_text, session
from jae.scraping.registry import register

_COMPANY_NAMES = {
    "amazon": "Amazon",
    "google": "Google",
    "microsoft": "Microsoft",
    "apple": "Apple",
    "tesla": "Tesla",
    "meta": "Meta",
}

# ── Amazon ───────────────────────────────────────────────────────────────────
# GET amazon.jobs/en/search.json?base_query=intern&country=USA&result_limit=100,
# paginated via offset until it exceeds the returned `hits` total.
_AMAZON_URL = "https://www.amazon.jobs/en/search.json"
_AMAZON_PAGE = 100
_AMAZON_MAX_PAGES = 10


def _fetch_amazon(source: Any, opts: FetchOptions) -> list[RawJobData]:
    out: list[RawJobData] = []
    try:
        offset = 0
        for _ in range(_AMAZON_MAX_PAGES):
            if len(out) >= opts.max_items:
                break
            params = {
                "base_query": "intern",
                "country": "USA",
                "result_limit": _AMAZON_PAGE,
                "offset": offset,
                "sort": "recent",
            }
            payload = get_json(_AMAZON_URL, params=params, timeout=opts.timeout)
            if not isinstance(payload, dict):
                break
            jobs = payload.get("jobs") or []
            if not jobs:
                break

            for raw in jobs:
                if len(out) >= opts.max_items:
                    break
                title = (raw.get("title") or "").strip()
                if not title:
                    continue
                path = raw.get("job_path") or ""
                out.append(
                    RawJobData(
                        company=_COMPANY_NAMES["amazon"],
                        title=title,
                        location=(raw.get("normalized_location") or "").strip(),
                        apply_url=f"https://www.amazon.jobs{path}"
                        if path
                        else "https://www.amazon.jobs",
                        source_key="direct",
                        source_job_id=str(raw.get("id") or ""),
                        posted_date=parse_iso(raw.get("posted_date")),
                    )
                )

            offset += _AMAZON_PAGE
            if offset >= (payload.get("hits") or 0):
                break
    except Exception:
        import structlog

        structlog.get_logger("jae.scraping").warning(
            "adapter_fetch_error", source_type="direct", company="amazon", exc_info=True
        )
    return out


# ── Google ───────────────────────────────────────────────────────────────────
# The careers results page is a client-rendered SPA (the old v3 JSON API is retired
# and the aria-label anchor markup this adapter used to regex over is populated by
# JS a bare `requests` fetch never runs). But Google server-embeds the initial search
# payload for that SPA as `AF_initDataCallback({key: 'ds:N', ...})` script blocks; the
# block whose `data[0]` is a list of job tuples carries id/title/apply-signin-url/
# locations/an updated-timestamp per posting. The chunk key isn't stable (it shifts
# with page composition), so `_google_find_jobs_chunk` scans every chunk and picks the
# one that looks job-shaped rather than hardcoding e.g. 'ds:1'.
_GOOGLE_BASE = "https://www.google.com/about/careers/applications"
_GOOGLE_URL = _GOOGLE_BASE + "/jobs/results"
_GOOGLE_QUERIES = ("software engineer intern", "software engineer")
_GOOGLE_MAX_PAGES = 10
_GOOGLE_CHUNK_RE = re.compile(
    r"AF_initDataCallback\(\{key: '[^']*', hash: '[^']*', data:(\[.*?\]), sideChannel: \{\}\}\);",
    re.DOTALL,
)


def _google_find_jobs_chunk(html: str) -> list[Any] | None:
    for raw in _GOOGLE_CHUNK_RE.findall(html):
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            continue
        jobs = data[0] if isinstance(data, list) and data else None
        if (
            isinstance(jobs, list)
            and jobs
            and isinstance(jobs[0], list)
            and len(jobs[0]) > 14
            and isinstance(jobs[0][1], str)
        ):
            return jobs
    return None


def _google_job_from_entry(entry: list[Any]) -> RawJobData | None:
    if len(entry) <= 14:
        return None
    job_id = str(entry[0] or "").strip()
    title = str(entry[1] or "").strip()
    apply_url = entry[2] if isinstance(entry[2], str) else ""
    if not job_id or not title or not apply_url.startswith("http"):
        return None

    names = [
        loc[0]
        for loc in (entry[9] if isinstance(entry[9], list) else [])
        if isinstance(loc, list) and loc and isinstance(loc[0], str)
    ]
    location = names[0] + (f" +{len(names) - 1} more" if len(names) > 1 else "") if names else ""

    posted_date = None
    ts = entry[14]
    if isinstance(ts, list) and ts and isinstance(ts[0], (int, float)):
        posted_date = parse_epoch_ms(ts[0] * 1000)

    return RawJobData(
        company=_COMPANY_NAMES["google"],
        title=title,
        location=location,
        apply_url=apply_url,
        source_key="direct",
        source_job_id=job_id,
        posted_date=posted_date,
    )


def _fetch_google(source: Any, opts: FetchOptions) -> list[RawJobData]:
    out: list[RawJobData] = []
    seen_ids: set[str] = set()

    try:
        for query in _GOOGLE_QUERIES:
            if len(out) >= opts.max_items:
                break
            for page in range(1, _GOOGLE_MAX_PAGES + 1):
                if len(out) >= opts.max_items:
                    break
                url = f"{_GOOGLE_URL}?{urlencode({'q': query, 'page': page})}"
                html = get_text(url, timeout=opts.timeout)
                if not html:
                    break

                jobs_chunk = _google_find_jobs_chunk(html)
                if not jobs_chunk:
                    break

                new_on_page = 0
                for entry in jobs_chunk:
                    if not isinstance(entry, list):
                        continue
                    job = _google_job_from_entry(entry)
                    if job is None or job.source_job_id in seen_ids:
                        continue
                    seen_ids.add(job.source_job_id)
                    new_on_page += 1
                    out.append(job)
                    if len(out) >= opts.max_items:
                        break

                # A page with no *new* postings ends this query's pagination — either
                # the live site ran out of results, or (as in the fixture-backed test,
                # which only stubs a single static get_text response) the same page
                # keeps coming back.
                if new_on_page == 0:
                    break
    except Exception:
        import structlog

        structlog.get_logger("jae.scraping").warning(
            "adapter_fetch_error", source_type="direct", company="google", exc_info=True
        )
    return out


# ── Microsoft (best-effort) ──────────────────────────────────────────────────
# GET gcsservices.careers.microsoft.com/search/api/v1/search — public JSON, no
# auth, but fronted by Azure Front Door which may bot-block some IPs.
_MS_URL = "https://gcsservices.careers.microsoft.com/search/api/v1/search"
_MS_PAGE = 20
_MS_MAX_PAGES = 10
_MS_JOB_URL = "https://jobs.careers.microsoft.com/global/en/job/{job_id}"


def _fetch_microsoft(source: Any, opts: FetchOptions) -> list[RawJobData]:
    out: list[RawJobData] = []
    try:
        for page in range(1, _MS_MAX_PAGES + 1):
            if len(out) >= opts.max_items:
                break
            params = {
                "q": "intern",
                "l": "en_us",
                "pg": page,
                "pgSz": _MS_PAGE,
                "o": "Relevance",
                "flt": "true",
            }
            payload = get_json(_MS_URL, params=params, timeout=opts.timeout)
            if not isinstance(payload, dict):
                break
            result = ((payload.get("operationResult") or {}).get("result")) or {}
            jobs = result.get("jobs") or []
            if not jobs:
                break

            for raw in jobs:
                if len(out) >= opts.max_items:
                    break
                title = (raw.get("title") or "").strip()
                job_id = raw.get("jobId")
                if not title or not job_id:
                    continue
                props = raw.get("properties") or {}
                locations = props.get("locations") or []
                location = ", ".join(locations) if isinstance(locations, list) else str(locations)
                out.append(
                    RawJobData(
                        company=_COMPANY_NAMES["microsoft"],
                        title=title,
                        location=location.strip(),
                        apply_url=_MS_JOB_URL.format(job_id=job_id),
                        source_key="direct",
                        source_job_id=str(job_id),
                        posted_date=parse_iso(props.get("postingDate")),
                    )
                )

            if page * _MS_PAGE >= (result.get("totalJobs") or 0):
                break
    except Exception:
        import structlog

        structlog.get_logger("jae.scraping").warning(
            "adapter_fetch_error", source_type="direct", company="microsoft", exc_info=True
        )
    return out


# ── Apple (best-effort) ───────────────────────────────────────────────────────
# POST jobs.apple.com/api/v1/search — requires a session cookie seeded by first
# GETting a search page. Apple's edge redirects bare/cookieless requests.
_APPLE_SEARCH_PAGE = "https://jobs.apple.com/en-us/search"
_APPLE_API = "https://jobs.apple.com/api/v1/search"
_APPLE_MAX_PAGES = 10
_APPLE_DETAILS = "https://jobs.apple.com/en-us/details/{pid}/{slug}"


def _fetch_apple(source: Any, opts: FetchOptions) -> list[RawJobData]:
    out: list[RawJobData] = []
    try:
        s = session()
        s.get(_APPLE_SEARCH_PAGE, timeout=opts.timeout)  # seed cookies

        headers = {"Content-Type": "application/json", "Referer": _APPLE_SEARCH_PAGE}
        for page in range(1, _APPLE_MAX_PAGES + 1):
            if len(out) >= opts.max_items:
                break
            body: dict[str, Any] = {
                "query": "intern",
                "page": page,
                "locale": "en-us",
                "sort": "newest",
            }
            resp = s.post(_APPLE_API, json=body, headers=headers, timeout=opts.timeout)
            payload = resp.json()
            res = payload.get("res") if isinstance(payload, dict) else None
            results = (res or {}).get("searchResults") or []
            if not results:
                break

            for raw in results:
                if len(out) >= opts.max_items:
                    break
                title = (raw.get("postingTitle") or "").strip()
                pid = raw.get("positionId") or raw.get("id")
                if not title or not pid:
                    continue
                locs = raw.get("locations") or []
                location = ", ".join(
                    loc.get("name", "") for loc in locs if isinstance(loc, dict)
                ).strip(", ")
                slug = raw.get("transformedPostingTitle") or ""
                out.append(
                    RawJobData(
                        company=_COMPANY_NAMES["apple"],
                        title=title,
                        location=location,
                        apply_url=_APPLE_DETAILS.format(pid=pid, slug=slug),
                        source_key="direct",
                        source_job_id=str(pid),
                        posted_date=parse_iso(raw.get("postingDate")),
                    )
                )

            if len(results) < 20:  # Apple returns 20/page; a short page is the last
                break
    except Exception:
        import structlog

        structlog.get_logger("jae.scraping").warning(
            "adapter_fetch_error", source_type="direct", company="apple", exc_info=True
        )
    return out


# ── Tesla (best-effort) ───────────────────────────────────────────────────────
# GET tesla.com/cua-api/apps/careers/state — the entire careers index in one
# shot. Heavily fronted by Akamai; bare requests often get an Access Denied
# interstitial, so this is expected to be the first to break.
_TESLA_URL = "https://www.tesla.com/cua-api/apps/careers/state"


def _fetch_tesla(source: Any, opts: FetchOptions) -> list[RawJobData]:
    out: list[RawJobData] = []
    try:
        headers = {"Referer": "https://www.tesla.com/careers/search/", "Accept": "application/json"}
        payload = get_json(_TESLA_URL, headers=headers, timeout=opts.timeout)
        if not isinstance(payload, dict):
            return out
        for raw in payload.get("listings") or []:
            if len(out) >= opts.max_items:
                break
            title = (raw.get("t") or raw.get("title") or "").strip()
            job_id = raw.get("id")
            if not title or not job_id:
                continue
            loc = raw.get("l") or raw.get("location") or ""
            out.append(
                RawJobData(
                    company=_COMPANY_NAMES["tesla"],
                    title=title,
                    location=str(loc).strip(),
                    apply_url=f"https://www.tesla.com/careers/search/job/{job_id}",
                    source_key="direct",
                    source_job_id=str(job_id),
                    posted_date=parse_iso(raw.get("dp") or raw.get("posted_date")),
                )
            )
    except Exception:
        import structlog

        structlog.get_logger("jae.scraping").warning(
            "adapter_fetch_error", source_type="direct", company="tesla", exc_info=True
        )
    return out


# ── Meta (best-effort) ────────────────────────────────────────────────────────
# POST metacareers.com/graphql with the careers search query, sent as full query
# text (Meta rotates the persisted-query doc_id, but still accepts raw text).
# The single most fragile scraper here — expected to be the first to break.
_META_GRAPHQL = "https://www.metacareers.com/graphql"
_META_QUERY = (
    "query CareersJobSearchResultsQuery($search_input: JobSearchInput!) {"
    " job_search(query_input: $search_input) {"
    " id title locations(name_only: true) }}"
)


def _fetch_meta(source: Any, opts: FetchOptions) -> list[RawJobData]:
    out: list[RawJobData] = []
    try:
        s = session()
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Referer": "https://www.metacareers.com/jobs",
            "X-FB-Friendly-Name": "CareersJobSearchResultsQuery",
        }
        body = {
            "doc_id": "",  # intentionally blank; rely on raw query text
            "query": _META_QUERY,
            "variables": '{"search_input":{"q":"intern","divisions":[],"offices":[]}}',
        }
        resp = s.post(_META_GRAPHQL, data=body, headers=headers, timeout=opts.timeout)
        payload = resp.json()
        data = payload.get("data") if isinstance(payload, dict) else None
        jobs = (data or {}).get("job_search")
        for raw in jobs or []:
            if len(out) >= opts.max_items:
                break
            title = (raw.get("title") or "").strip()
            job_id = raw.get("id")
            if not title or not job_id:
                continue
            locs = raw.get("locations") or []
            location = ", ".join(loc for loc in locs if isinstance(loc, str))
            out.append(
                RawJobData(
                    company=_COMPANY_NAMES["meta"],
                    title=title,
                    location=location.strip(),
                    apply_url=f"https://www.metacareers.com/jobs/{job_id}/",
                    source_key="direct",
                    source_job_id=str(job_id),
                    posted_date=None,
                )
            )
    except Exception:
        import structlog

        structlog.get_logger("jae.scraping").warning(
            "adapter_fetch_error", source_type="direct", company="meta", exc_info=True
        )
    return out


# company slug -> porter function. An unimplemented/unknown slug returns [].
_DISPATCH = {
    "amazon": _fetch_amazon,
    "google": _fetch_google,
    "microsoft": _fetch_microsoft,
    "apple": _fetch_apple,
    "tesla": _fetch_tesla,
    "meta": _fetch_meta,
}


@register
class DirectAdapter(SourceAdapter):
    source_type = "direct"

    def fetch(self, source: Any, opts: FetchOptions) -> list[RawJobData]:
        company = str((source.config or {}).get("company") or "")
        fn = _DISPATCH.get(company)
        if fn is None:
            return []
        return fn(source, opts)

    def health_check(self, source: Any) -> bool:
        company = str((source.config or {}).get("company") or "")
        fn = _DISPATCH.get(company)
        if fn is None:
            return False
        # Every porter already swallows all exceptions (never-raises contract), so a
        # try/except here would be dead code. The real connectivity signal is whether
        # the call actually yielded a job, mirroring workday.py/ats.py's `payload is
        # not None` check: an unreachable/blocked endpoint returns [] just the same as
        # a legitimately empty result set, so this can't perfectly disambiguate the
        # two, but it correctly flips a 403'd/blocked endpoint from "healthy" to
        # "unhealthy" instead of trusting a call that can never raise.
        jobs = fn(source, FetchOptions(max_items=1, timeout=5.0))
        return bool(jobs)
