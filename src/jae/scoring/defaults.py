"""Scoring defaults: the 9 default deterministic dimensions (key/weight/intent/config per spec
§4), Anthropic model prices ($/1M tokens), and the shared `OUTPUT_BUDGET`/`NEUTRAL` constants
used by cost estimation and the dimension scorers.
"""

from typing import Any

NEUTRAL = 50
OUTPUT_BUDGET = 400

# Proficiency tiers for structured_profile.languages / .frameworks_and_tools — shared by
# profile.build_context (flattens into ScoreContext.skills) and ai.build_system_prompt
# (renders the tiered breakdown into the trusted system turn).
LANGUAGE_TIERS = ("expert", "proficient", "familiar", "learning")
FRAMEWORK_TIERS = ("expert", "proficient", "familiar")

# ($/1M input tokens, $/1M output tokens). Anthropic (Claude), then OpenAI and xAI (Grok) — the
# other BYO-key providers. Non-Anthropic prices are the providers' current public rates and are
# approximate; the run is the user's own metered spend, and this only backs the local cost
# estimate + SpendLog audit trail (a mispriced/unknown model is refused before any paid call).
MODEL_PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-4-5": (1.0, 5.0),
    "claude-sonnet-5": (3.0, 15.0),
    "claude-opus-4-8": (5.0, 25.0),
    "gpt-4o-mini": (0.15, 0.6),
    "gpt-4o": (2.5, 10.0),
    "gpt-4.1-mini": (0.4, 1.6),
    "gpt-4.1": (2.0, 8.0),
    "grok-3-mini": (0.3, 0.5),
    "grok-3": (3.0, 15.0),
    "grok-2": (2.0, 10.0),
}

DEFAULT_DIMENSIONS: list[dict[str, Any]] = [
    {
        "key": "role_match",
        "weight": 20,
        "intent": "Target roles whose title and description match your desired role.",
        "config": {"include_titles": []},
    },
    {
        "key": "seniority_fit",
        "weight": 12,
        "intent": "Match your desired seniority level.",
        "config": {"desired_levels": []},
    },
    {
        "key": "skills_match",
        "weight": 15,
        "intent": "Reward postings mentioning your key skills; penalize dealbreaker keywords.",
        "config": {"include": [], "exclude": []},
    },
    {
        "key": "location",
        "weight": 12,
        "intent": "Prefer remote and your preferred/acceptable locations.",
        "config": {"remote_ok": True, "preferred": [], "acceptable": []},
    },
    {
        "key": "comp",
        "weight": 8,
        "intent": "Reward postings that meet your compensation floor.",
        "config": {"comp_floor": None},
    },
    {
        "key": "company_fit",
        "weight": 8,
        "intent": "Favor companies matching your preferred stage/size/industry.",
        "config": {"preferred": [], "avoid_industries": []},
    },
    {
        "key": "recency",
        "weight": 10,
        "intent": "Favor freshly posted jobs over stale ones.",
        "config": {},
    },
    {
        "key": "source_quality",
        "weight": 8,
        "intent": "Favor postings with a full description over a thin stub.",
        "config": {},
    },
    {
        "key": "application_friction",
        "weight": 7,
        "intent": "Favor quick-apply postings over long application forms.",
        "config": {},
    },
]
