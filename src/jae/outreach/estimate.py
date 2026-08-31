"""Local (no paid call) cost estimate for one outreach draft at the user's configured drafting
model — one structured call at a fixed per-call token budget (mirrors materials/estimate)."""

import math
from typing import Any

from jae.drafting.estimate import DEFAULT_MODEL, resolve_model
from jae.scoring.defaults import MODEL_PRICES

_EST_INPUT_TOKENS = 1500
_EST_OUTPUT_TOKENS = 600


def estimate_outreach(user_id: int) -> dict[str, Any]:
    model = resolve_model(user_id)
    in_price, out_price = MODEL_PRICES.get(model, MODEL_PRICES[DEFAULT_MODEL])
    cost = (_EST_INPUT_TOKENS / 1_000_000) * in_price + (_EST_OUTPUT_TOKENS / 1_000_000) * out_price
    return {"model": model, "est_cost_usd": math.ceil(cost * 100) / 100}
