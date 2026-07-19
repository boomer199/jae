"""`skills_match` dimension: reward overlap with the candidate's skills + `config.include`
keywords, penalize `config.exclude` (dealbreaker) hits. Spec §4; no-signal rule per the Phase 3
scoring fix (2026-07-19 branch phase-3-scoring).
"""

from typing import Any

from jae.core.models import Job
from jae.scoring import registry
from jae.scoring.dimensions._util import dimension_key, term_hits
from jae.scoring.registry import ScoreContext

_EXCLUDE_PENALTY = 20


@registry.register
@dimension_key("skills_match")
def score(job: Job, config: dict[str, Any], ctx: ScoreContext) -> int | None:
    include = [str(t) for t in config.get("include", []) if str(t).strip()] + list(ctx.skills)
    exclude = [str(t) for t in config.get("exclude", []) if str(t).strip()]
    if not include:
        return None

    text = f"{job.title or ''} {job.description or ''}".strip()
    unique_include = {t.lower() for t in include}
    base = round(100 * term_hits(text, unique_include) / len(unique_include))
    penalty = term_hits(text, exclude) * _EXCLUDE_PENALTY
    return max(0, min(100, base - penalty))
