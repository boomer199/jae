"""`seniority_fit` dimension: classify title level via the reused `jae.scraping.filters`
intern/exclusion term lists, then compare to `config.desired_levels`. Spec §4.
"""

from typing import Any

from jae.core.models import Job
from jae.scoring import registry
from jae.scoring.defaults import NEUTRAL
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
def score(job: Job, config: dict[str, Any], ctx: ScoreContext) -> int:
    desired = {str(level).lower() for level in config.get("desired_levels", [])}
    if not desired:
        return int(config.get("unknown", NEUTRAL))

    title = (job.title or "").strip()
    if not title:
        return int(config.get("unknown", NEUTRAL))

    level = _level(title)
    if level in desired:
        return 100
    if level == "mid":
        return 30
    return 0
