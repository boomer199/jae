"""`location` dimension: `config.remote_ok` + `config.preferred`/`acceptable` vs job location.
No signal at all when the user hasn't configured any location preference — Spec §4; no-signal
rule per the Phase 3 scoring fix (2026-07-19 branch phase-3-scoring).
"""

from typing import Any

from jae.core.models import Job
from jae.scoring import registry
from jae.scoring.dimensions._util import dimension_key, term_hits
from jae.scoring.registry import ScoreContext


@registry.register
@dimension_key("location")
def score(job: Job, config: dict[str, Any], ctx: ScoreContext) -> int | None:
    preferred = [str(p) for p in config.get("preferred", []) if str(p).strip()]
    acceptable = [str(p) for p in config.get("acceptable", []) if str(p).strip()]
    if not preferred and not acceptable:
        return None

    location = (job.location or "").strip()
    remote_ok = bool(config.get("remote_ok", True))

    if remote_ok and "remote" in location.lower():
        return 100
    if preferred and term_hits(location, preferred) > 0:
        return 100
    if acceptable and term_hits(location, acceptable) > 0:
        return 75
    return 20
