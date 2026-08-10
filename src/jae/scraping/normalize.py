"""RawJobData -> Job candidate normalizer: builds the dedup hash and applies keep().

`to_candidate` returns a plain dict of Job constructor kwargs for the shared global catalog
(no user_id, no per-user triage/score fields -- those live on JobUserState, set later, per
user); `keep` only drops structurally-empty rows — role/industry/seniority/geography relevance
is deferred to Phase-3 scoring (see jae.scraping.filters for those signals).
"""

import hashlib
from typing import Any

from jae.scraping.base import RawJobData


def _norm(s: str) -> str:
    return " ".join((s or "").lower().split())


def dedup_hash(company: str, title: str, location: str) -> str:
    key = f"{_norm(company)}|{_norm(title)}|{_norm(location)}"
    return hashlib.sha256(key.encode()).hexdigest()


def keep(raw: RawJobData) -> bool:
    return bool(raw.title.strip()) and bool(raw.company.strip())


def to_candidate(raw: RawJobData) -> dict[str, Any]:
    return {
        "dedup_hash": dedup_hash(raw.company, raw.title, raw.location),
        "company": raw.company,
        "title": raw.title,
        "location": raw.location,
        "description": raw.description,
        "requirements": {"items": raw.requirements},
        "compensation": raw.compensation,
        "apply_url": raw.apply_url,
        "source_key": raw.source_key,
        "source_job_id": raw.source_job_id,
        "date_posted": raw.posted_date,
    }
