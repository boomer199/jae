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

# ($/1M input tokens, $/1M output tokens). Anthropic (Claude), then the OpenAI-compatible BYO-key
# providers: OpenAI, xAI (Grok), Google (Gemini), DeepSeek. Non-Anthropic prices are the providers'
# current public rates and are approximate; the run is the user's own metered spend, and this only
# backs the local cost estimate + SpendLog audit trail (a mispriced/unknown model is refused before
# any paid call). Legacy ids (gpt-4o, grok-2…) are kept so a user who selected one before still
# prices/runs, even though they're no longer offered in the dropdowns.
MODEL_PRICES: dict[str, tuple[float, float]] = {
    # Anthropic
    "claude-haiku-4-5": (1.0, 5.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-fable-5": (10.0, 50.0),
    "claude-opus-4-8": (5.0, 25.0),  # legacy
    # OpenAI
    "gpt-5.6-luna": (0.2, 1.2),
    "gpt-5.6-terra": (2.0, 12.0),
    "gpt-5.6-sol": (5.0, 30.0),
    "gpt-5.1": (1.25, 10.0),
    "gpt-4o-mini": (0.15, 0.6),  # legacy
    "gpt-4o": (2.5, 10.0),  # legacy
    "gpt-4.1-mini": (0.4, 1.6),  # legacy
    "gpt-4.1": (2.0, 8.0),  # legacy
    # xAI (Grok)
    "grok-4-fast": (0.2, 0.5),
    "grok-4": (3.0, 15.0),
    "grok-3": (3.0, 15.0),
    "grok-3-mini": (0.3, 0.5),  # legacy
    "grok-2": (2.0, 10.0),  # legacy
    # Google (Gemini)
    "gemini-2.5-flash-lite": (0.1, 0.4),
    "gemini-2.5-flash": (0.3, 2.5),
    "gemini-2.5-pro": (1.25, 10.0),
    # DeepSeek
    "deepseek-chat": (0.28, 0.88),
    "deepseek-reasoner": (0.55, 2.19),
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
