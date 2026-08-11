"""Read-only insights aggregation service: pure functions that turn existing operational tables
into the /api/insights dashboard sections. Plain data in/out (no ORM objects escape); no writes."""

import statistics
from datetime import UTC, datetime, timedelta
from typing import Any, TypedDict

from sqlalchemy.orm import Session

from jae.core.models import (
    Application,
    EmailMessage,
    Job,
    JobUserState,
    ScoringProfile,
    Stage,
    StageTransition,
)

RANGE_KEYS: tuple[str, ...] = ("30d", "90d", "12mo", "all")
_RANGE_DAYS: dict[str, int | None] = {"30d": 30, "90d": 90, "12mo": 365, "all": None}
_MIN_RATE_N = 5
_STUCK_DAYS = 14
_SUBSTANTIVE_TYPES = frozenset({"interview_invite", "rejection", "offer", "request_info"})


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def range_start(range_key: str, now: datetime) -> datetime | None:
    days = _RANGE_DAYS[range_key]
    return None if days is None else now - timedelta(days=days)


def _rate(numer: int, denom: int) -> float | None:
    return round(numer / denom, 4) if denom >= _MIN_RATE_N else None


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 2) if len(values) >= _MIN_RATE_N else None


def _week_key(dt: datetime) -> str:
    iso = _aware(dt).isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _week_series(start: datetime, end: datetime) -> list[str]:
    keys: list[str] = []
    seen: set[str] = set()
    cur = start
    while cur.date() <= end.date():
        key = _week_key(cur)
        if key not in seen:
            seen.add(key)
            keys.append(key)
        cur += timedelta(days=1)
    return keys


class StageFacts(TypedDict):
    app: Application
    max_open_order: int | None
    closed_reasons: set[str]
    days_in_stage: int


def _application_stage_facts(
    session: Session, user_id: int, range_start: datetime | None
) -> dict[int, StageFacts]:
    """Per application (tracked within range): the farthest OPEN stage order it ever reached and
    the set of closed_reasons it ever hit, derived from its full StageTransition history + current
    stage. This is the load-bearing derivation for funnel + outcome rates."""
    query = session.query(Application).filter(Application.user_id == user_id)
    if range_start is not None:
        query = query.filter(Application.created_at >= range_start)
    apps = query.all()
    if not apps:
        return {}
    stages = {s.id: s for s in session.query(Stage).filter(Stage.user_id == user_id).all()}
    reached: dict[int, set[int]] = {a.id: {a.stage_id} for a in apps}
    app_ids = list(reached)
    for t in session.query(StageTransition).filter(StageTransition.application_id.in_(app_ids)):
        for sid in (t.from_stage_id, t.to_stage_id):
            if sid is not None:
                reached[t.application_id].add(sid)
    now = datetime.now(UTC)
    facts: dict[int, StageFacts] = {}
    for a in apps:
        seen = [stages[sid] for sid in reached[a.id] if sid in stages]
        open_orders = [s.order for s in seen if s.group_ == "open"]
        closed = {s.closed_reason for s in seen if s.group_ == "closed" and s.closed_reason}
        facts[a.id] = {
            "app": a,
            "max_open_order": max(open_orders) if open_orders else None,
            "closed_reasons": closed,
            "days_in_stage": (now - _aware(a.stage_entered_at)).days,
        }
    return facts


def _open_stages(session: Session, user_id: int) -> list[Stage]:
    """The user's open-group stages, ordered — the milestone lookup basis for several sections."""
    return (
        session.query(Stage).filter_by(user_id=user_id, group_="open").order_by(Stage.order).all()
    )


def _milestone_stage(open_stages: list[Stage], key: str, index: int) -> Stage | None:
    """Identify an interview/offer milestone: prefer the seeded key, fall back to position (the
    open stages are an ordered progression). None if the user has too few open stages."""
    for s in open_stages:
        if s.key == key:
            return s
    return open_stages[index] if 0 <= index < len(open_stages) else None


def _substantive_responder_ids(session: Session, app_ids: list[int]) -> set[int]:
    if not app_ids:
        return set()
    rows = (
        session.query(EmailMessage.matched_application_id, EmailMessage.classification)
        .filter(EmailMessage.matched_application_id.in_(app_ids))
        .all()
    )
    out: set[int] = set()
    for app_id, classification in rows:
        kind = (classification or {}).get("type")
        if kind in _SUBSTANTIVE_TYPES:
            out.add(app_id)
    return out


def _velocity(
    session: Session, facts: dict[int, StageFacts], interview: Stage | None
) -> dict[str, Any]:
    """Median days from track-in to first substantive email, and to first interview transition;
    plus median dwell per stage from consecutive transition gaps."""
    app_ids = list(facts)
    to_first_response: list[float] = []
    if app_ids:
        first_email: dict[int, datetime] = {}
        for app_id, classification, received_at in session.query(
            EmailMessage.matched_application_id,
            EmailMessage.classification,
            EmailMessage.received_at,
        ).filter(EmailMessage.matched_application_id.in_(app_ids)):
            if (classification or {}).get("type") in _SUBSTANTIVE_TYPES:
                cur = first_email.get(app_id)
                if cur is None or _aware(received_at) < cur:
                    first_email[app_id] = _aware(received_at)
        for app_id, when in first_email.items():
            created = _aware(facts[app_id]["app"].created_at)
            to_first_response.append((when - created).total_seconds() / 86400.0)

    to_interview: list[float] = []
    if interview is not None and app_ids:
        first_iv: dict[int, datetime] = {}
        for t in (
            session.query(StageTransition)
            .join(Stage, Stage.id == StageTransition.to_stage_id)
            .filter(
                StageTransition.application_id.in_(app_ids),
                Stage.order >= interview.order,
                Stage.group_ == "open",
            )
        ):
            cur = first_iv.get(t.application_id)
            when = _aware(t.created_at)
            if cur is None or when < cur:
                first_iv[t.application_id] = when
        for app_id, when in first_iv.items():
            created = _aware(facts[app_id]["app"].created_at)
            to_interview.append((when - created).total_seconds() / 86400.0)

    return {
        "median_days_to_first_response": _median(to_first_response),
        "median_days_to_interview": _median(to_interview),
        "dwell_by_stage": [],  # populated in a later refinement; empty is a valid contract value
    }


def funnel_section(
    session: Session, user_id: int, range_start: datetime | None, now: datetime
) -> dict[str, Any]:
    facts = _application_stage_facts(session, user_id, range_start)
    total = len(facts)
    all_stages = session.query(Stage).filter_by(user_id=user_id).order_by(Stage.order).all()
    open_stages = [s for s in all_stages if s.group_ == "open"]
    accepted = next((s for s in all_stages if s.closed_reason == "accepted"), None)

    stages_out: list[dict[str, Any]] = []
    prev: int | None = None
    for s in open_stages:
        reached = sum(
            1
            for f in facts.values()
            if f["max_open_order"] is not None and f["max_open_order"] >= s.order
        )
        stages_out.append(
            {
                "key": s.key,
                "name": s.display_name,
                "reached_count": reached,
                "conversion_from_prev_pct": _rate(reached, prev) if prev is not None else None,
            }
        )
        prev = reached
    if accepted is not None:
        reached = sum(1 for f in facts.values() if "accepted" in f["closed_reasons"])
        stages_out.append(
            {
                "key": accepted.key,
                "name": accepted.display_name,
                "reached_count": reached,
                "conversion_from_prev_pct": _rate(reached, prev) if prev is not None else None,
            }
        )

    interview = _milestone_stage(open_stages, "interview", 2)
    offer = _milestone_stage(open_stages, "offer", 3)
    responders = _substantive_responder_ids(session, list(facts))

    def reached_count(milestone: Stage | None) -> int:
        if milestone is None:
            return 0
        return sum(
            1
            for f in facts.values()
            if f["max_open_order"] is not None and f["max_open_order"] >= milestone.order
        )

    rejected_count = sum(1 for f in facts.values() if "rejected" in f["closed_reasons"])
    accepted_count = sum(1 for f in facts.values() if "accepted" in f["closed_reasons"])
    outcomes = {
        "denominator": total,
        "response_rate": _rate(len(responders & set(facts)), total),
        "interview_rate": _rate(reached_count(interview), total),
        "offer_rate": _rate(reached_count(offer), total),
        "rejection_rate": _rate(rejected_count, total),
        "acceptance_rate": _rate(accepted_count, total),
    }

    velocity = _velocity(session, facts, interview)
    stage_by_id = {s.id: s for s in all_stages}
    stuck_candidates: list[dict[str, Any]] = [
        {
            "application_id": f["app"].id,
            "job_id": f["app"].job_id,
            "stage_name": stage_by_id[f["app"].stage_id].display_name,
            "days_in_stage": f["days_in_stage"],
        }
        for f in facts.values()
        if f["max_open_order"] is not None
        and stage_by_id.get(f["app"].stage_id) is not None
        and stage_by_id[f["app"].stage_id].group_ == "open"
        and f["days_in_stage"] > _STUCK_DAYS
    ]
    stuck_candidates.sort(key=lambda r: int(r["days_in_stage"]), reverse=True)
    stuck_candidates = stuck_candidates[:10]
    # Batch-fetch company/title for just the ≤10 stuck rows, instead of a per-row query.
    stuck_job_ids = [r["job_id"] for r in stuck_candidates]
    job_fields: dict[int, tuple[str, str]] = (
        {
            job_id: (company, title)
            for job_id, company, title in session.query(Job.id, Job.company, Job.title).filter(
                Job.id.in_(stuck_job_ids)
            )
        }
        if stuck_job_ids
        else {}
    )
    stuck = [
        {
            "application_id": r["application_id"],
            "company": job_fields.get(r["job_id"], ("", ""))[0],
            "title": job_fields.get(r["job_id"], ("", ""))[1],
            "stage_name": r["stage_name"],
            "days_in_stage": r["days_in_stage"],
        }
        for r in stuck_candidates
    ]

    return {
        "total_applications": total,
        "stages": stages_out,
        "outcomes": outcomes,
        "velocity": velocity,
        "stuck": stuck,
    }


def activity_section(
    session: Session, user_id: int, range_start: datetime | None, now: datetime
) -> dict[str, Any]:
    # Range-filter in SQL (not just in Python later): the discovered-dates query alone spans the
    # user's whole job corpus (tens of thousands of rows in production), so bounding it to the
    # window keeps the common 30d/90d views cheap. "The user's" corpus is now every catalog job
    # with a job_user_state row for this user (an inner join reproduces the old per-user filter,
    # since a row exists for every job that has entered this user's scored/triaged view).
    disc_q = session.query(Job.discovered_at).join(
        JobUserState, (JobUserState.job_id == Job.id) & (JobUserState.user_id == user_id)
    )
    trk_q = session.query(Application.created_at).filter(Application.user_id == user_id)
    em_q = session.query(EmailMessage.received_at, EmailMessage.classification).filter(
        EmailMessage.user_id == user_id
    )
    tr_q = (
        session.query(StageTransition)
        .join(Application, Application.id == StageTransition.application_id)
        .filter(Application.user_id == user_id)
    )
    if range_start is not None:
        disc_q = disc_q.filter(Job.discovered_at >= range_start)
        trk_q = trk_q.filter(Application.created_at >= range_start)
        em_q = em_q.filter(EmailMessage.received_at >= range_start)
        tr_q = tr_q.filter(StageTransition.created_at >= range_start)
    discovered = [d for (d,) in disc_q]
    tracked = [d for (d,) in trk_q]
    responses = [_aware(r) for (r, c) in em_q if (c or {}).get("type") in _SUBSTANTIVE_TYPES]
    # "Advanced" = transitions where the destination stage's order is greater than the source
    # stage's order. Scoped to open-group orders (matching _application_stage_facts' progress
    # convention elsewhere in this module): the track-in transition (from_stage_id IS NULL) and
    # any move into/out of a closed stage (rejected/withdrawn/accepted — offset past every open
    # order so it isn't a meaningful "advance") are excluded, along with lateral/backward moves.
    open_order_by_stage_id = {s.id: s.order for s in _open_stages(session, user_id)}
    advanced: list[datetime] = []
    for t in tr_q:
        if t.from_stage_id is None:
            continue
        from_order = open_order_by_stage_id.get(t.from_stage_id)
        to_order = open_order_by_stage_id.get(t.to_stage_id)
        if from_order is not None and to_order is not None and to_order > from_order:
            advanced.append(_aware(t.created_at))

    anchors = [_aware(d) for d in discovered + tracked] + responses + advanced
    if range_start is not None:
        anchors = [a for a in anchors if a >= range_start]
    start = range_start if range_start is not None else (min(anchors) if anchors else now)
    weeks = _week_series(start, now)
    index = {w: i for i, w in enumerate(weeks)}

    def bucketize(values: list[datetime]) -> list[int]:
        counts = [0] * len(weeks)
        for v in values:
            av = _aware(v)
            if range_start is not None and av < range_start:
                continue
            key = _week_key(av)
            if key in index:
                counts[index[key]] += 1
        return counts

    return {
        "weeks": weeks,
        "discovered": bucketize([_aware(d) for d in discovered]),
        "tracked": bucketize([_aware(d) for d in tracked]),
        "advanced": bucketize(advanced),
        "responses": bucketize(responses),
    }


_AI_BUCKETS = [
    (0, 9),
    (10, 19),
    (20, 29),
    (30, 39),
    (40, 49),
    (50, 59),
    (60, 69),
    (70, 79),
    (80, 89),
    (90, 100),
]
_CALIB_BUCKETS = [("<60", 0, 59), ("60-74", 60, 74), ("75-84", 75, 84), ("85-100", 85, 100)]


def _histogram(scores: list[int]) -> list[dict[str, Any]]:
    out = []
    for lo, hi in _AI_BUCKETS:
        out.append({"bucket": f"{lo}-{hi}", "count": sum(1 for s in scores if lo <= s <= hi)})
    return out


def scoring_section(
    session: Session, user_id: int, range_start: datetime | None, now: datetime
) -> dict[str, Any]:
    # Column-selected, NOT full Job/JobUserState ORM objects: this scans the user's entire job
    # corpus (tens of thousands of rows in production), and materializing full rows (description
    # text + JSON columns) is what times out the request. Only four scalar columns are needed
    # here. ai_score/deterministic_score/review_status are per-user, so they now live on the
    # job_user_state overlay -- the inner join scopes the catalog down to "this user's" jobs
    # (every job with an overlay row), matching the old Job.user_id filter.
    jobs_q = session.query(
        Job.id, JobUserState.ai_score, JobUserState.deterministic_score, JobUserState.review_status
    ).join(JobUserState, (JobUserState.job_id == Job.id) & (JobUserState.user_id == user_id))
    if range_start is not None:
        jobs_q = jobs_q.filter(Job.discovered_at >= range_start)
    jobs = jobs_q.all()
    ai_scores = [ai for (_id, ai, _det, _rs) in jobs if ai is not None]
    det_scores = [det for (_id, _ai, det, _rs) in jobs if det is not None]

    profile = (
        session.query(ScoringProfile).filter_by(user_id=user_id, role_type_id=None).first()
        or session.query(ScoringProfile).filter_by(user_id=user_id).first()
    )
    threshold = profile.ai_threshold if profile is not None else 70

    # calibration: bucket apps by their job's ai_score, compute interview/response rates
    facts = _application_stage_facts(session, user_id, range_start)
    interview = _milestone_stage(_open_stages(session, user_id), "interview", 2)
    responders = _substantive_responder_ids(session, list(facts))
    # Calibration buckets apps by their job's score, so the lookup must cover every job behind an
    # in-range application (facts, filtered by Application.created_at) — not just jobs that also
    # pass the discovered_at range filter (jobs above), or apps whose job predates the range would
    # be silently dropped from every bucket.
    facts_job_ids = {f["app"].job_id for f in facts.values()}
    job_score: dict[int, int | None] = (
        {
            job_id: score
            for job_id, score in session.query(JobUserState.job_id, JobUserState.ai_score).filter(
                JobUserState.user_id == user_id, JobUserState.job_id.in_(facts_job_ids)
            )
        }
        if facts_job_ids
        else {}
    )
    calibration = []
    for label, lo, hi in _CALIB_BUCKETS:
        in_bucket = [
            f
            for f in facts.values()
            if (sc := job_score.get(f["app"].job_id)) is not None and lo <= sc <= hi
        ]
        n = len(in_bucket)
        iv = sum(
            1
            for f in in_bucket
            if interview is not None
            and f["max_open_order"] is not None
            and f["max_open_order"] >= interview.order
        )
        resp = sum(1 for f in in_bucket if f["app"].id in responders)
        calibration.append(
            {
                "bucket": label,
                "applications": n,
                "interview_rate": _rate(iv, n),
                "response_rate": _rate(resp, n),
            }
        )

    tracked_job_ids = {jid for (jid, _ai, _det, rs) in jobs if rs == "tracked"}
    return {
        "ai_distribution": _histogram(ai_scores),
        "deterministic_distribution": _histogram(det_scores),
        "threshold": threshold,
        "scored_count": len(ai_scores),
        "above_threshold_count": sum(1 for s in ai_scores if s >= threshold),
        "discovery_funnel": {
            "discovered": len(jobs),
            "scored": len(ai_scores),
            "tracked": len(tracked_job_ids),
        },
        "calibration": calibration,
    }


def sources_section(
    session: Session, user_id: int, range_start: datetime | None, now: datetime
) -> dict[str, Any]:
    from jae.core.models import ImportRun, ImportRunSource, Job, JobSource

    # Column-selected, NOT full Job/JobUserState objects (same production-scale concern as
    # scoring_section). source_key stays a catalog column; ai_score is per-user (job_user_state).
    jobs_q = session.query(Job.id, Job.source_key, JobUserState.ai_score).join(
        JobUserState, (JobUserState.job_id == Job.id) & (JobUserState.user_id == user_id)
    )
    if range_start is not None:
        jobs_q = jobs_q.filter(Job.discovered_at >= range_start)
    jobs = jobs_q.all()
    tracked_job_ids = {
        j for (j,) in session.query(Application.job_id).filter(Application.user_id == user_id)
    }
    facts = _application_stage_facts(session, user_id, range_start)
    interview = _milestone_stage(_open_stages(session, user_id), "interview", 2)
    reached_interview_jobs = {
        f["app"].job_id
        for f in facts.values()
        if interview is not None
        and f["max_open_order"] is not None
        and f["max_open_order"] >= interview.order
    }

    per_source: dict[str, dict[str, Any]] = {}
    for jid, source_key, ai_score in jobs:
        row = per_source.setdefault(
            source_key or "unknown",
            {
                "source": source_key or "unknown",
                "jobs": 0,
                "_scores": [],
                "tracked": 0,
                "applied": 0,
                "reached_interview": 0,
                "fetched": 0,
                "added": 0,
                "duplicates": 0,
                "errors": 0,
            },
        )
        row["jobs"] += 1
        if ai_score is not None:
            row["_scores"].append(ai_score)
        if jid in tracked_job_ids:
            row["tracked"] += 1
            row["applied"] += 1
        if jid in reached_interview_jobs:
            row["reached_interview"] += 1

    # ImportRun is global (one shared crawl for every user -- no user_id column); yield stats are
    # global too, only range-scoped.
    runs_q = session.query(ImportRunSource).join(ImportRun)
    if range_start is not None:
        runs_q = runs_q.filter(ImportRun.started_at >= range_start)
    source_type_by_id = {s.id: s.source_type for s in session.query(JobSource)}
    for irs in runs_q:
        key = source_type_by_id.get(irs.job_source_id, "unknown")
        row = per_source.setdefault(
            key,
            {
                "source": key,
                "jobs": 0,
                "_scores": [],
                "tracked": 0,
                "applied": 0,
                "reached_interview": 0,
                "fetched": 0,
                "added": 0,
                "duplicates": 0,
                "errors": 0,
            },
        )
        row["fetched"] += irs.fetched or 0
        row["added"] += irs.added or 0
        row["duplicates"] += irs.duplicates or 0
        row["errors"] += irs.errors or 0

    rows = []
    for row in per_source.values():
        scores = row.pop("_scores")
        row["avg_ai_score"] = round(sum(scores) / len(scores), 1) if scores else None
        rows.append(row)
    rows.sort(key=lambda r: (r["applied"], r["jobs"]), reverse=True)
    return {"sources": rows}


# The `tracked` and `applied` per-source counts are intentionally equal — track-in creates the
# application, so "applied" mirrors "tracked" here; kept as separate columns for the frontend table.


def companies_section(
    session: Session, user_id: int, range_start: datetime | None, now: datetime
) -> dict[str, Any]:
    from jae.core.models import FavoriteCompany, Job, RoleType

    facts = _application_stage_facts(session, user_id, range_start)
    open_stages = _open_stages(session, user_id)
    interview = _milestone_stage(open_stages, "interview", 2)
    offer = _milestone_stage(open_stages, "offer", 3)
    job_ids = [f["app"].job_id for f in facts.values()]
    # Bounded by this user's application count (not the whole catalog), so full Job objects are
    # fine here for company -- a catalog column. role_type_id is per-user (job_user_state), so
    # it needs its own small lookup rather than an attribute on the Job object.
    jobs = {j.id: j for j in session.query(Job).filter(Job.id.in_(job_ids))} if job_ids else {}
    role_type_by_job_id: dict[int, int | None] = (
        {
            job_id: role_type_id
            for job_id, role_type_id in session.query(
                JobUserState.job_id, JobUserState.role_type_id
            ).filter(JobUserState.user_id == user_id, JobUserState.job_id.in_(job_ids))
        }
        if job_ids
        else {}
    )

    by_company: dict[str, dict[str, int]] = {}
    for f in facts.values():
        job = jobs.get(f["app"].job_id)
        if job is None:
            continue
        row = by_company.setdefault(job.company, {"applications": 0, "reached_interview": 0})
        row["applications"] += 1
        if (
            interview is not None
            and f["max_open_order"] is not None
            and f["max_open_order"] >= interview.order
        ):
            row["reached_interview"] += 1
    top_rows: list[dict[str, Any]] = [{"company": c, **v} for c, v in by_company.items()]
    top = sorted(top_rows, key=lambda r: r["applications"], reverse=True)[:10]

    favorites = session.query(FavoriteCompany).filter_by(user_id=user_id).all()
    tracked_companies = {
        jobs[f["app"].job_id].company for f in facts.values() if f["app"].job_id in jobs
    }
    favorites_converted = sum(1 for fav in favorites if fav.company in tracked_companies)

    roles = {r.id: r.display_name for r in session.query(RoleType).filter_by(user_id=user_id)}
    by_role: dict[int, dict[str, int]] = {}
    for f in facts.values():
        role_type_id = role_type_by_job_id.get(f["app"].job_id)
        if role_type_id is None:
            continue
        row = by_role.setdefault(role_type_id, {"applied": 0, "interview": 0, "offer": 0})
        row["applied"] += 1
        if (
            interview is not None
            and f["max_open_order"] is not None
            and f["max_open_order"] >= interview.order
        ):
            row["interview"] += 1
        if (
            offer is not None
            and f["max_open_order"] is not None
            and f["max_open_order"] >= offer.order
        ):
            row["offer"] += 1

    return {
        "top": top,
        "favorites_total": len(favorites),
        "favorites_converted": favorites_converted,
        "by_role": [{"role": roles.get(rid, "Unknown"), **v} for rid, v in by_role.items()],
    }


_SPEND_SOURCES = ("ai_scoring", "drafting", "materials", "email_classify", "location_verify")


def spend_section(
    session: Session, user_id: int, range_start: datetime | None, now: datetime
) -> dict[str, Any]:
    from jae.budget import month_to_date_spend
    from jae.core.models import BudgetSettings, PreparedMaterial, SpendLog

    logs_q = session.query(SpendLog).filter(SpendLog.user_id == user_id)
    if range_start is not None:
        logs_q = logs_q.filter(SpendLog.created_at >= range_start)
    logs = logs_q.all()

    anchors = [_aware(row.created_at) for row in logs]
    start = range_start if range_start is not None else (min(anchors) if anchors else now)
    weeks = _week_series(start, now)
    index = {w: i for i, w in enumerate(weeks)}
    sources_present = sorted({row.source for row in logs} | set(_SPEND_SOURCES))
    by_source_series = {src: [0.0] * len(weeks) for src in sources_present}
    by_source: dict[str, float] = {s: 0.0 for s in sources_present}
    by_model: dict[str, float] = {}
    total = 0.0
    for row in logs:
        total += row.cost_usd
        by_source[row.source] = by_source.get(row.source, 0.0) + row.cost_usd
        by_model[row.model] = by_model.get(row.model, 0.0) + row.cost_usd
        key = _week_key(_aware(row.created_at))
        if key in index:
            by_source_series[row.source][index[key]] += row.cost_usd

    # job_count on ai_scoring logs (a batch call can score many jobs) is the denominator here,
    # not a count of Job rows — the cost is amortized per job within the scoring batch.
    n_scored = sum(row.job_count for row in logs if row.source == "ai_scoring")
    n_apps_q = session.query(Application).filter(Application.user_id == user_id)
    if range_start is not None:
        n_apps_q = n_apps_q.filter(Application.created_at >= range_start)
    n_apps = n_apps_q.count()
    materials_q = session.query(PreparedMaterial).filter(PreparedMaterial.user_id == user_id)
    if range_start is not None:
        materials_q = materials_q.filter(PreparedMaterial.generated_at >= range_start)
    materials = materials_q.all()
    n_materials = len(materials)
    scoring_cost = by_source.get("ai_scoring", 0.0)
    materials_cost = by_source.get("materials", 0.0)

    by_kind: dict[str, int] = {}
    edited = 0
    for m in materials:
        by_kind[m.kind] = by_kind.get(m.kind, 0) + 1
        if m.user_edited:
            edited += 1

    budget = session.query(BudgetSettings).filter_by(user_id=user_id).first()
    return {
        "weeks": weeks,
        "by_source_series": by_source_series,
        "total_usd": round(total, 4),
        "by_source": sorted(
            ({"source": s, "usd": round(v, 4)} for s, v in by_source.items() if v > 0),
            key=lambda r: r["usd"],
            reverse=True,
        ),
        "by_model": sorted(
            ({"model": m, "usd": round(v, 4)} for m, v in by_model.items()),
            key=lambda r: r["usd"],
            reverse=True,
        ),
        "mtd_usd": round(month_to_date_spend(user_id), 4),
        "budget_usd": budget.monthly_budget_usd if budget is not None else 0.0,
        "efficiency": {
            "cost_per_job_scored": round(scoring_cost / n_scored, 4) if n_scored else None,
            "cost_per_application": round((materials_cost) / n_apps, 4) if n_apps else None,
            "cost_per_material": round(materials_cost / n_materials, 4) if n_materials else None,
        },
        "materials": {
            "by_kind": [{"kind": k, "count": v} for k, v in sorted(by_kind.items())],
            "edited_rate": round(edited / n_materials, 4) if n_materials else None,
        },
    }


def build_insights(
    session: Session, user_id: int, range_key: str, now: datetime | None = None
) -> dict[str, Any]:
    moment = now or datetime.now(UTC)
    start = range_start(range_key, moment)
    return {
        "range": range_key,
        "funnel": funnel_section(session, user_id, start, moment),
        "activity": activity_section(session, user_id, start, moment),
        "scoring": scoring_section(session, user_id, start, moment),
        "sources": sources_section(session, user_id, start, moment)["sources"],
        "companies": companies_section(session, user_id, start, moment),
        "spend": spend_section(session, user_id, start, moment),
    }
