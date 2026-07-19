"""`recency` dimension: freshness from `Job.date_posted`. <=3 days old -> 100, decays linearly
to 0 by ~30 days, unparseable/missing -> no signal (None). Spec §4; no-signal rule per the
Phase 3 scoring fix (2026-07-19 branch phase-3-scoring).
"""

from datetime import date
from typing import Any

from jae.core.models import Job
from jae.scoring import registry
from jae.scoring.dimensions._util import dimension_key
from jae.scoring.registry import ScoreContext

_FRESH_DAYS = 3
_STALE_DAYS = 30


@registry.register
@dimension_key("recency")
def score(job: Job, config: dict[str, Any], ctx: ScoreContext) -> int | None:
    if not job.date_posted:
        return None
    try:
        posted = date.fromisoformat(job.date_posted)
    except ValueError:
        return None

    age_days = (date.today() - posted).days
    if age_days <= _FRESH_DAYS:
        return 100
    if age_days >= _STALE_DAYS:
        return 0
    span = _STALE_DAYS - _FRESH_DAYS
    return round(100 * (_STALE_DAYS - age_days) / span)
