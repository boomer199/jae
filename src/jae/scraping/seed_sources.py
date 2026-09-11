"""Global JobSource starter catalog: idempotent seeding behind `flask seed-sources`.

Two tiers get merged at seed time. `data/companies.json` is a vendored snapshot of
job-scraper-main/companies.yaml's keyless-ATS entries (Greenhouse/Lever/Ashby/Gem/
SmartRecruiters — no API key needed, just a company slug), plus a set of prestigious
quant/consulting firms (Jump Trading, Optiver, Chicago Trading Company, AQR, PDT Partners,
Squarepoint, Tower Research, Old Mission, Flow Traders, Marshall Wace, BCG, Netflix) added
directly by name+slug and live-verified (HTTP 200 against the ATS's public API) rather than
pulled from a reference file — several of these aren't in any reference repo, or are marked
`unresponsive` there but resolve fine now. `_CATALOG` below stays hand-curated for everything
that needs more than a slug or isn't in that reference file: Workday CxS (tenant/dc/site), a
Phenom host, VC boards, direct big-tech, and the aggregators. The finance/consulting Workday
tenants (Adobe, Fidelity, Bank of America, PwC, Salesforce, Accenture) and Mastercard's Phenom
host were live-verified the same way; CrowdStrike/Zendesk/Arctic Wolf's `site` ids remain
best-effort per JAE_BUILD_PLAN.md's Appendix A, which names them as "verified tenants to seed"
without giving the exact strings — a wrong id just fails health_check honestly on the Data
Sources page rather than crashing, so correcting them later is safe. `data/workday_tenants.json`
is a large vendored tier of live-verified Workday CxS tenants (each tenant/dc/site probed to an
HTTP 200 with open postings): banks/asset managers (Morgan Stanley, Wells Fargo, Citi, Bloomberg,
Capital One, BlackRock, State Street), Bain Capital, Booz Allen, and a broad F500/defense/pharma
set. A few prestigious names still lack any public ATS (Citadel, Two Sigma, DE Shaw, Goldman
Sachs, JPMorgan, McKinsey — bespoke or iCIMS career sites) and remain uncovered.

`_full_catalog()` merges the three tiers (vendored keyless, vendored Workday, hand-curated
`_CATALOG`), keyed by (key, source_type), with `_CATALOG` winning on overlap.
"""

import json
from pathlib import Path
from typing import Any

from jae.core.models import JobSource
from jae.extensions import db

_COMPANIES_JSON = Path(__file__).parent / "data" / "companies.json"
_WORKDAY_JSON = Path(__file__).parent / "data" / "workday_tenants.json"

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
    # Finance/consulting Workday tenants below are live-verified (HTTP 200, this task):
    ("adobe", "workday", {"tenant": "adobe", "dc": "wd5", "site": "external_experienced"}),
    ("fidelity", "workday", {"tenant": "fmr", "dc": "wd1", "site": "targeted"}),
    ("bankofamerica", "workday", {"tenant": "ghr", "dc": "wd1", "site": "us-emplsv"}),
    (
        "pwc",
        "workday",
        {"tenant": "pwc", "dc": "wd3", "site": "Global_Experienced_Careers"},
    ),
    (
        "salesforce",
        "workday",
        {"tenant": "salesforce", "dc": "wd12", "site": "Futureforce_NewGradRoles"},
    ),
    ("accenture", "workday", {"tenant": "accenture", "dc": "wd103", "site": "AccentureCareers"}),
    # ── Phenom ───────────────────────────────────────────────────────────────
    ("mastercard", "phenom", {"host": "careers.mastercard.com", "name": "Mastercard"}),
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
    # Microsoft/Apple/Tesla/Meta adapters exist in adapters/direct.py (best-effort, CDN/
    # anti-bot-gated per that module's docstring) but were never added to this catalog.
    ("microsoft", "direct", {"company": "microsoft"}),
    ("apple", "direct", {"company": "apple"}),
    ("tesla", "direct", {"company": "tesla"}),
    ("meta", "direct", {"company": "meta"}),
    # ── Aggregators ────────────────────────────────────────────────────────
    ("muse", "muse", {}),
    ("remotive", "remotive", {}),
    ("remoteok", "remoteok", {}),
    ("hn", "hn", {}),
    ("simplify", "simplify", {}),
]


def _vendored_catalog() -> list[tuple[str, str, dict[str, Any]]]:
    """Load the vendored keyless-ATS companies as (key, source_type, config) tuples."""
    companies = json.loads(_COMPANIES_JSON.read_text())
    return [
        (company["slug"], company["ats"], {"slug": company["slug"], "name": company["name"]})
        for company in companies
    ]


def _workday_catalog() -> list[tuple[str, str, dict[str, Any]]]:
    """Load the vendored, live-verified Workday CxS tenants as (key, source_type, config)."""
    tenants = json.loads(_WORKDAY_JSON.read_text())
    return [
        (
            t["key"],
            "workday",
            {
                "tenant": t["tenant"],
                "dc": t["dc"],
                "site": t["site"],
                "name": t["name"],
                # Pass through an optional per-tenant Workday facet filter (e.g. scope P&G to US).
                **({"applied_facets": t["applied_facets"]} if t.get("applied_facets") else {}),
            },
        )
        for t in tenants
    ]


def _full_catalog() -> list[tuple[str, str, dict[str, Any]]]:
    """Merge the vendored keyless + Workday catalogs with `_CATALOG`, deduped by (key, source_type).

    Hand-curated `_CATALOG` entries win on overlap; insertion order is vendored keyless first,
    then vendored Workday tenants, then any hand-curated keys not already present.
    """
    merged: dict[tuple[str, str], dict[str, Any]] = {
        (key, source_type): config for key, source_type, config in _vendored_catalog()
    }
    for key, source_type, config in _workday_catalog():
        merged[(key, source_type)] = config
    for key, source_type, config in _CATALOG:
        merged[(key, source_type)] = config
    return [(key, source_type, config) for (key, source_type), config in merged.items()]


def seed_global_sources() -> int:
    """Idempotently insert the global (user_id=None) catalog. Returns the count inserted."""
    existing = {
        (key, source_type)
        for key, source_type in db.session.query(JobSource.key, JobSource.source_type).filter(
            JobSource.user_id.is_(None)
        )
    }
    inserted = 0
    for key, source_type, config in _full_catalog():
        if (key, source_type) in existing:
            continue
        db.session.add(JobSource(key=key, source_type=source_type, config=config))
        inserted += 1
    if inserted:
        db.session.commit()
    return inserted
