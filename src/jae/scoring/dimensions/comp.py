"""`comp` dimension: compensation vs `config.comp_floor`. Present & >= floor -> 100; below ->
scaled toward 0; floor unset or compensation unparseable -> no signal (None). Spec §4; no-signal
rule per the Phase 3 scoring fix (2026-07-19 branch phase-3-scoring).
"""

import re
from typing import Any

from jae.core.models import Job
from jae.scoring import registry
from jae.scoring.dimensions._util import dimension_key
from jae.scoring.registry import ScoreContext

_AMOUNT_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(k|K)?")


def _max_amount(text: str) -> float | None:
    """Parse the largest dollar figure in a free-text compensation string (optimistic: a
    "$100k-$130k" range is read at its ceiling)."""
    amounts: list[float] = []
    for match in _AMOUNT_RE.finditer(text):
        try:
            value = float(match.group(1).replace(",", ""))
        except ValueError:
            continue
        if match.group(2):
            value *= 1000
        amounts.append(value)
    return max(amounts) if amounts else None


@registry.register
@dimension_key("comp")
def score(job: Job, config: dict[str, Any], ctx: ScoreContext) -> int | None:
    floor_raw = config.get("comp_floor")
    if floor_raw is None:
        return None
    try:
        floor = float(floor_raw)
    except (TypeError, ValueError):
        # A bad config value (e.g. a non-numeric comp_floor) must not 500 /deterministic/run —
        # treat it the same as "no floor configured" (no signal).
        return None

    comp_text = (job.compensation or "").strip()
    if not comp_text:
        return None

    amount = _max_amount(comp_text)
    if amount is None:
        return None

    if amount >= floor:
        return 100
    if floor <= 0:
        return 0
    return max(0, min(99, round(100 * amount / floor)))
