"""Dimension registry: a @register decorator and get()/all_keys() lookups by dimension key.

Dimension scorers (src/jae/scoring/dimensions/*) register themselves at import time; callers
resolve a scorer by key string without importing the dimension module directly — mirrors
jae.scraping.registry.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

DimensionFn = Callable[[Any, dict[str, Any], "ScoreContext"], int | None]

_REGISTRY: dict[str, DimensionFn] = {}


@dataclass
class ScoreContext:
    """Candidate-derived context passed to every dimension scorer at run time."""

    skills: list[str] = field(default_factory=list)
    profile_intents: dict[str, str] = field(default_factory=dict)
    # Raw CandidateProfile.structured_profile dict (vialis-style shape); empty when the
    # candidate hasn't filled one in yet. Dimension scorers may ignore it — build_system_prompt
    # (jae.scoring.ai) is the primary consumer, rendering it into the trusted system turn.
    profile: dict[str, Any] = field(default_factory=dict)


def register(fn: DimensionFn) -> DimensionFn:
    key: str = fn.__dimension_key__  # type: ignore[attr-defined]
    _REGISTRY[key] = fn
    return fn


def get(key: str) -> DimensionFn:
    return _REGISTRY[key]


def all_keys() -> list[str]:
    return sorted(_REGISTRY)
