"""`seniority_fit` dimension: classify title level via the reused `jae.scraping.filters`
intern/exclusion term lists, then compare to `config.desired_levels`. Spec §4; no-signal rule
per the Phase 3 scoring fix (2026-07-19 branch phase-3-scoring).
"""

from typing import Any

from jae.core.models import Job
from jae.scoring import registry
from jae.scoring.dimensions._util import dimension_key
from jae.scoring.registry import ScoreContext
from jae.scraping.filters import title_is_excluded, title_is_internish


def _level(title: str) -> str:
    if title_is_internish(title):
        return "intern"
    if title_is_excluded(title):
        return "senior"
    return "mid"


@registry.register
@dimension_key("seniority_fit")
def score(job: Job, config: dict[str, Any], ctx: ScoreContext) -> int | None:
    desired = {str(level).lower() for level in config.get("desired_levels", [])}
    if not desired:
        return None

    title = (job.title or "").strip()
    level = _level(title)
    if level in desired:
        return 100
    if level == "mid":
        return 30
    return 0
