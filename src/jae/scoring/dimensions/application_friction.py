"""`application_friction` dimension: quick-apply patterns in the apply URL/description score
high, long-form-application patterns score low, undetectable -> no signal (None). Spec §4;
no-signal rule per the Phase 3 scoring fix (2026-07-19 branch phase-3-scoring).
"""

from typing import Any

from jae.core.models import Job
from jae.scoring import registry
from jae.scoring.dimensions._util import dimension_key
from jae.scoring.registry import ScoreContext

_QUICK_PATTERNS = [
    "greenhouse.io",
    "lever.co",
    "ashbyhq.com",
    "smartrecruiters.com",
    "easy apply",
    "one-click apply",
    "quick apply",
]
_FRICTION_PATTERNS = [
    "cover letter required",
    "multiple rounds",
    "writing sample",
    "portfolio required",
    "mail your resume",
    "apply by email",
    "printed application",
]

_QUICK_SCORE = 90
_FRICTION_SCORE = 25
_MIXED_SCORE = 55


@registry.register
@dimension_key("application_friction")
def score(job: Job, config: dict[str, Any], ctx: ScoreContext) -> int | None:
    apply_url = (job.apply_url or "").lower()
    desc = (job.description or "").lower()

    quick_hit = any(p in apply_url or p in desc for p in _QUICK_PATTERNS)
    friction_hit = any(p in desc for p in _FRICTION_PATTERNS)

    if quick_hit and friction_hit:
        return _MIXED_SCORE
    if quick_hit:
        return _QUICK_SCORE
    if friction_hit:
        return _FRICTION_SCORE
    return None
