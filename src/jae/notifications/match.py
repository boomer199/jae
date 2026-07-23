"""Pure WORD-1 (title) / WORD-2 (description) watch-rule matcher, plus preview_count() which
runs it over a user's current active jobs for the "~N would match" UI."""

from jae.core.models import FavoriteCompany, Job, WatchRule
from jae.extensions import db


def matches(job: Job, rule: WatchRule) -> bool:
    """Case-insensitive: any WORD-1 keyword in the title AND any WORD-2 keyword in the
    description. An empty keyword set on either side makes the rule match nothing."""
    if not rule.title_keywords or not rule.description_keywords:
        return False
    title = (job.title or "").lower()
    description = (job.description or "").lower()
    title_hit = any(kw.lower() in title for kw in rule.title_keywords)
    description_hit = any(kw.lower() in description for kw in rule.description_keywords)
    return title_hit and description_hit


def in_scope(
    job: Job,
    rule: WatchRule,
    favorite_source_ids: set[int],
    favorite_companies: set[str],
) -> bool:
    """scope == "all" always matches; scope == "favorites" requires the job's source or
    company to be one of the user's favorites."""
    if rule.scope == "all":
        return True
    return job.job_source_id in favorite_source_ids or job.company.lower() in favorite_companies


def preview_count(user_id: int, rule: WatchRule) -> int:
    """How many of the user's current active jobs would match this rule right now."""
    favorites = db.session.query(FavoriteCompany).filter_by(user_id=user_id).all()
    favorite_source_ids = {f.job_source_id for f in favorites if f.job_source_id is not None}
    favorite_companies = {f.company.lower() for f in favorites}
    jobs = db.session.query(Job).filter_by(user_id=user_id, is_active=True).all()
    return sum(
        1
        for job in jobs
        if matches(job, rule) and in_scope(job, rule, favorite_source_ids, favorite_companies)
    )
