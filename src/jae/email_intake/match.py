"""Matches an inbound email to a user's Applications: apply_url host equals the email's
from_domain, or the linked Job's company name appears in the subject; open_apps/best_open_match
narrow that to the "exactly one open application" the auto-close guardrail requires."""

import re
from urllib.parse import urlparse

from jae.core.models import Application, Job, Stage
from jae.extensions import db

# Below this length a company name is too likely to be a common substring of unrelated words
# (and too short for a word-boundary match to meaningfully disambiguate) to use as a signal.
_MIN_COMPANY_LEN = 3


def _company_in_subject(company: str, subject: str) -> bool:
    """Whole-word, case-insensitive match of company within subject -- e.g. "Meta" matches
    "Update from Meta" but not "metadata"."""
    if len(company) < _MIN_COMPANY_LEN:
        return False
    return re.search(r"\b" + re.escape(company) + r"\b", subject, re.IGNORECASE) is not None


def _apply_url_host(apply_url: str) -> str:
    """The lowercased host of a Job's apply_url, with a leading "www." stripped so
    "www.acme.com" and "acme.com" are treated as the same sender domain. Empty for a
    malformed/missing URL."""
    host = urlparse(apply_url).hostname or ""
    host = host.lower()
    return host[4:] if host.startswith("www.") else host


def match_applications(
    user_id: int, from_domain: str, from_addr: str, subject: str
) -> list[Application]:
    """The user's Applications whose linked Job's apply_url host equals from_domain, or whose
    Job.company appears (case-insensitive) in the subject. from_addr is accepted for a future
    recruiter-address heuristic but isn't used yet. Ordered by Application.id."""
    domain = from_domain.strip().lower()
    rows = (
        db.session.query(Application, Job)
        .join(Job, Application.job_id == Job.id)
        .filter(Application.user_id == user_id)
        .order_by(Application.id)
        .all()
    )
    matched: list[Application] = []
    for application, job in rows:
        host_hit = bool(domain) and _apply_url_host(job.apply_url) == domain
        company_hit = bool(job.company) and _company_in_subject(job.company, subject)
        if host_hit or company_hit:
            matched.append(application)
    return matched


def open_apps(apps: list[Application]) -> list[Application]:
    """Filter to the apps sitting at an open-group Stage (group_ != "closed")."""
    if not apps:
        return []
    stage_ids = {a.stage_id for a in apps}
    groups = {
        stage_id: group
        for stage_id, group in db.session.query(Stage.id, Stage.group_).filter(
            Stage.id.in_(stage_ids)
        )
    }
    return [a for a in apps if groups.get(a.stage_id) != "closed"]


def best_open_match(apps: list[Application]) -> Application | None:
    """The single open-group application among apps, or None if zero or more than one --
    the "exactly one open match" gate the auto-close guardrail requires."""
    opens = open_apps(apps)
    return opens[0] if len(opens) == 1 else None
