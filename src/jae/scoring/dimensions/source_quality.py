"""`source_quality` dimension: a full description outranks a thin stub. Length-based (chars),
thresholds configurable via `config.min_full`/`min_stub`. Always has signal — presence/absence
of a description is itself the measurement, so this is the one dimension that never returns
None (Spec §4; no-signal rule per the Phase 3 scoring fix, 2026-07-19 branch phase-3-scoring).
"""

from typing import Any

from jae.core.models import Job
from jae.scoring import registry
from jae.scoring.dimensions._util import dimension_key
from jae.scoring.registry import ScoreContext

_MIN_FULL_DEFAULT = 400
_MIN_STUB_DEFAULT = 100
_STUB_SCORE = 20


@registry.register
@dimension_key("source_quality")
def score(job: Job, config: dict[str, Any], ctx: ScoreContext) -> int | None:
    desc = (job.description or "").strip()
    min_full = int(config.get("min_full", _MIN_FULL_DEFAULT))
    min_stub = int(config.get("min_stub", _MIN_STUB_DEFAULT))
    length = len(desc)

    if length >= min_full:
        return 100
    if length <= min_stub or min_full <= min_stub:
        return _STUB_SCORE
    span = min_full - min_stub
    return round(_STUB_SCORE + (100 - _STUB_SCORE) * (length - min_stub) / span)
