"""`company_fit` dimension: `config.preferred` company/industry terms boost, `config.avoid_
industries` terms penalize, matched against company name + description text. Spec §4.
"""

from typing import Any

from jae.core.models import Job
from jae.scoring import registry
from jae.scoring.defaults import NEUTRAL
from jae.scoring.dimensions._util import dimension_key, term_hits
from jae.scoring.registry import ScoreContext

_PREFERRED_BONUS = 25
_AVOID_PENALTY = 35


@registry.register
@dimension_key("company_fit")
def score(job: Job, config: dict[str, Any], ctx: ScoreContext) -> int:
    company = (job.company or "").strip()
    if not company:
        return int(config.get("unknown", NEUTRAL))

    preferred = [str(t) for t in config.get("preferred", []) if str(t).strip()]
    avoid = [str(t) for t in config.get("avoid_industries", []) if str(t).strip()]
    if not preferred and not avoid:
        return int(config.get("unknown", NEUTRAL))

    text = f"{company} {job.description or ''}"
    raw = NEUTRAL + term_hits(text, preferred) * _PREFERRED_BONUS
    raw -= term_hits(text, avoid) * _AVOID_PENALTY
    return max(0, min(100, raw))
