"""Global JobSource starter catalog: idempotent seeding behind `flask seed-sources`.

_CATALOG lists (key, source_type, config) for every global (user_id=None) source across
tiers: Workday CxS, keyless ATS (Greenhouse/Lever/Ashby), VC boards, direct big-tech, and
the aggregators. Slugs are real, spot-checked values pulled from
job-scraper-main/companies.yaml (Greenhouse/Lever/Ashby) and JAE_BUILD_PLAN.md's Appendix A
(Workday). CrowdStrike/Zendesk/Arctic Wolf's Workday `site` ids are best-effort — Appendix A
names them as "verified tenants to seed" but doesn't give their tenant/dc/site strings, and
this task runs with no live network to confirm them; a wrong id just fails health_check
honestly on the Data Sources page rather than crashing, so correcting them later is safe.
"""

from typing import Any

from jae.core.models import JobSource
from jae.extensions import db

_CATALOG: list[tuple[str, str, dict[str, Any]]] = [
    # ── Workday CxS (Appendix A) ────────────────────────────────────────────
    ("nvidia", "workday", {"tenant": "nvidia", "dc": "wd5", "site": "NVIDIAExternalCareerSite"}),
    ("micron", "workday", {"tenant": "micron", "dc": "wd1", "site": "External"}),
    (
        "paloaltonetworks",
        "workday",
        {"tenant": "paloaltonetworks", "dc": "wd5", "site": "panwexternalcareers"},
    ),
    (
        "snap",
        "workday",
        {"tenant": "snapchat", "dc": "wd1", "site": "snap", "host": "myworkdaysite"},
    ),
    (
        "crowdstrike",
        "workday",
        {"tenant": "crowdstrike", "dc": "wd5", "site": "crowdstrikecareers"},
    ),
    ("zendesk", "workday", {"tenant": "zendesk", "dc": "wd1", "site": "zendesk"}),
    ("arcticwolf", "workday", {"tenant": "arcticwolf", "dc": "wd1", "site": "arcticwolfcareers"}),
    # ── Greenhouse ───────────────────────────────────────────────────────────
    ("cloudflare", "greenhouse", {"slug": "cloudflare"}),
    ("fastly", "greenhouse", {"slug": "fastly"}),
    ("coreweave", "greenhouse", {"slug": "coreweave"}),
    ("zscaler", "greenhouse", {"slug": "zscaler"}),
    ("togetherai", "greenhouse", {"slug": "togetherai"}),
    ("lattice", "greenhouse", {"slug": "lattice"}),
    ("tenstorrent", "greenhouse", {"slug": "tenstorrent"}),
    ("datadog", "greenhouse", {"slug": "datadog"}),
    ("grafanalabs", "greenhouse", {"slug": "grafanalabs"}),
    # ── Lever ────────────────────────────────────────────────────────────────
    ("mistral", "lever", {"slug": "mistral"}),
    ("belvederetrading", "lever", {"slug": "belvederetrading"}),
    ("anchorage", "lever", {"slug": "anchorage"}),
    ("spotify", "lever", {"slug": "spotify"}),
    ("palantir", "lever", {"slug": "palantir"}),
    ("shieldai", "lever", {"slug": "shieldai"}),
    ("zoox", "lever", {"slug": "zoox"}),
    ("veeva", "lever", {"slug": "veeva"}),
    # ── Ashby ────────────────────────────────────────────────────────────────
    ("railway", "ashby", {"slug": "railway"}),
    ("render", "ashby", {"slug": "render"}),
    ("modal", "ashby", {"slug": "modal"}),
    ("anyscale", "ashby", {"slug": "anyscale"}),
    ("lambdalabs", "ashby", {"slug": "lambda"}),
    ("illumio", "ashby", {"slug": "illumio"}),
    ("etched", "ashby", {"slug": "etched"}),
    ("sentry", "ashby", {"slug": "sentry"}),
    ("doppler", "ashby", {"slug": "doppler"}),
    ("temporal", "ashby", {"slug": "temporal"}),
    # ── VC boards ────────────────────────────────────────────────────────────
    (
        "a16z",
        "vc_board",
        {"board": "a16z", "url": "https://jobs.a16z.com/jobs?internshipOnly=true"},
    ),
    ("sequoia", "vc_board", {"board": "sequoia", "url": "https://www.sequoiacap.com/jobs/"}),
    ("yc", "vc_board", {"board": "yc", "url": "https://www.workatastartup.com/jobs"}),
    # ── Direct big-tech ──────────────────────────────────────────────────────
    ("amazon", "direct", {"company": "amazon"}),
    ("google", "direct", {"company": "google"}),
    # ── Aggregators ────────────────────────────────────────────────────────
    ("muse", "muse", {}),
    ("remotive", "remotive", {}),
    ("remoteok", "remoteok", {}),
    ("hn", "hn", {}),
    ("simplify", "simplify", {}),
]


def seed_global_sources() -> int:
    """Idempotently insert the global (user_id=None) catalog. Returns the count inserted."""
    existing = {
        (key, source_type)
        for key, source_type in db.session.query(JobSource.key, JobSource.source_type).filter(
            JobSource.user_id.is_(None)
        )
    }
    inserted = 0
    for key, source_type, config in _CATALOG:
        if (key, source_type) in existing:
            continue
        db.session.add(JobSource(key=key, source_type=source_type, config=config))
        inserted += 1
    if inserted:
        db.session.commit()
    return inserted
