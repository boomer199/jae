"""Materials cost estimator: a local (no-Anthropic-call) dry-run estimate for generating one
application material -- résumé tailoring is ~1 AI call, cover-letter/Q&A generation is ~2
(draft + grounding map) -- priced via the same MODEL_PRICES table drafting/estimate.py uses.
"""

import math
from typing import Any

from jae.core.models import UserSettings
from jae.extensions import db
from jae.scoring.defaults import MODEL_PRICES

# UserSettings.default_model_drafting already carries this as its column default; materials
# generation reuses the drafting model setting (there's no separate materials model column).
DEFAULT_MODEL = "claude-sonnet-5"

# Résumé tailoring makes one structured AI call (rephrase); cover-letter/QA generation makes
# two (draft pass + sentence-grounding map pass) -- see materials/resume.py and materials/
# letter.py.
CALLS_PER_KIND: dict[str, int] = {
    "tailored_resume": 1,
    "cover_letter": 2,
    "qa": 2,
}

# Rough per-call token budget used only for this dry-run estimate -- the run itself bills and
# logs the pipeline's actual reported usage, never this estimate.
_EST_INPUT_TOKENS_PER_CALL = 1500
_EST_OUTPUT_TOKENS_PER_CALL = 600


def resolve_model(user_id: int) -> str:
    """The user's configured drafting model, falling back to DEFAULT_MODEL if no settings row
    exists yet (e.g. before the user has ever visited Settings) -- mirrors
    drafting/estimate.py's resolve_model."""
    configured = (
        db.session.query(UserSettings.default_model_drafting).filter_by(user_id=user_id).scalar()
    )
    return configured or DEFAULT_MODEL


def estimate_material(user_id: int, kind: str) -> dict[str, Any]:
    """Local cost estimate for generating one material of `kind` at the user's configured
    model: `CALLS_PER_KIND[kind]` calls, each priced at a fixed per-call token budget."""
    model = resolve_model(user_id)
    calls = CALLS_PER_KIND.get(kind, 1)
    in_price, out_price = MODEL_PRICES.get(model, MODEL_PRICES[DEFAULT_MODEL])
    cost = calls * (
        (_EST_INPUT_TOKENS_PER_CALL / 1_000_000) * in_price
        + (_EST_OUTPUT_TOKENS_PER_CALL / 1_000_000) * out_price
    )
    return {
        "kind": kind,
        "model": model,
        "est_cost_usd": math.ceil(cost * 100) / 100,
    }
