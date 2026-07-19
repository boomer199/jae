"""`location` dimension: `config.remote_ok` + `config.preferred`/`acceptable` vs job location,
falling back to the reused `jae.scraping.filters` US/remote/ambiguous geo guard when the user
hasn't configured explicit location preferences. Spec §4.
"""

from typing import Any

from jae.core.models import Job
from jae.scoring import registry
from jae.scoring.defaults import NEUTRAL
from jae.scoring.dimensions._util import dimension_key, term_hits
from jae.scoring.registry import ScoreContext
from jae.scraping.filters import is_us_or_remote_or_ambiguous


@registry.register
@dimension_key("location")
def score(job: Job, config: dict[str, Any], ctx: ScoreContext) -> int:
    location = (job.location or "").strip()
    if not location:
        return int(config.get("unknown", NEUTRAL))

    remote_ok = bool(config.get("remote_ok", True))
    preferred = [str(p) for p in config.get("preferred", []) if str(p).strip()]
    acceptable = [str(p) for p in config.get("acceptable", []) if str(p).strip()]

    if remote_ok and "remote" in location.lower():
        return 100
    if preferred and term_hits(location, preferred) > 0:
        return 100
    if acceptable and term_hits(location, acceptable) > 0:
        return 75
    if not preferred and not acceptable:
        return 65 if is_us_or_remote_or_ambiguous(location) else 20
    return 20
