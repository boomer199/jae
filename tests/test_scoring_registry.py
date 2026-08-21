"""Tests for the Phase 3 dimension registry and scoring defaults (Task 2)."""

from typing import Any


def test_register_get_all_keys_roundtrip() -> None:
    from jae.scoring import registry
    from jae.scoring.registry import ScoreContext

    def dummy(job: Any, config: dict[str, Any], ctx: ScoreContext) -> int:
        return 42

    dummy.__dimension_key__ = "x"
    registered = registry.register(dummy)

    assert registered is dummy
    assert registry.get("x") is dummy
    assert "x" in registry.all_keys()


def test_score_context_defaults() -> None:
    from jae.scoring.registry import ScoreContext

    ctx = ScoreContext()
    assert ctx.skills == []
    assert ctx.profile_intents == {}

    ctx2 = ScoreContext(skills=["python"], profile_intents={"role_match": "backend"})
    assert ctx2.skills == ["python"]
    assert ctx2.profile_intents == {"role_match": "backend"}


def test_default_dimensions_has_nine_unique_keys_matching_spec_weights() -> None:
    from jae.scoring import defaults

    expected_weights = {
        "role_match": 20,
        "seniority_fit": 12,
        "skills_match": 15,
        "location": 12,
        "comp": 8,
        "company_fit": 8,
        "recency": 10,
        "source_quality": 8,
        "application_friction": 7,
    }

    assert len(defaults.DEFAULT_DIMENSIONS) == 9
    keys = [entry["key"] for entry in defaults.DEFAULT_DIMENSIONS]
    assert len(set(keys)) == 9
    assert set(keys) == set(expected_weights)

    for entry in defaults.DEFAULT_DIMENSIONS:
        assert entry["weight"] == expected_weights[entry["key"]]
        assert isinstance(entry["intent"], str) and entry["intent"]
        assert isinstance(entry["config"], dict)

    assert sum(expected_weights.values()) == 100


def test_model_prices_table() -> None:
    from jae.scoring import defaults

    assert defaults.MODEL_PRICES["claude-haiku-4-5"] == (1.0, 5.0)
    assert defaults.MODEL_PRICES["claude-sonnet-5"] == (2.0, 10.0)
    assert defaults.MODEL_PRICES["claude-opus-5"] == (5.0, 25.0)
    assert defaults.MODEL_PRICES["claude-fable-5"] == (10.0, 50.0)
    # OpenAI-compatible providers added alongside Anthropic.
    assert defaults.MODEL_PRICES["gpt-5.6-luna"] == (0.2, 1.2)
    assert defaults.MODEL_PRICES["gemini-2.5-flash"] == (0.3, 2.5)
    assert defaults.MODEL_PRICES["deepseek-chat"] == (0.28, 0.88)


def test_output_budget_and_neutral_constants() -> None:
    from jae.scoring import defaults

    assert defaults.OUTPUT_BUDGET == 400
    assert defaults.NEUTRAL == 50
