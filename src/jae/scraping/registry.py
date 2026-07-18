"""Adapter registry: a @register decorator and get()/all_types() lookups by source_type.

Adapters register themselves at import time; callers resolve a fresh instance by
source_type string (e.g. "greenhouse", "workday") without importing the adapter directly.
"""

from jae.scraping.base import SourceAdapter

_REGISTRY: dict[str, type[SourceAdapter]] = {}


def register(cls: type[SourceAdapter]) -> type[SourceAdapter]:
    _REGISTRY[cls.source_type] = cls
    return cls


def get(source_type: str) -> SourceAdapter:
    return _REGISTRY[source_type]()


def all_types() -> list[str]:
    return sorted(_REGISTRY)
