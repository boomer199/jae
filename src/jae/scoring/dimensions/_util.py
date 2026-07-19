"""Shared helpers for dimension scorers: a `dimension_key` decorator (pairs a function with the
`@registry.register` key) and a case-insensitive whole-word/phrase text-matching helper.
"""

import re
from collections.abc import Callable, Iterable

from jae.scoring.registry import DimensionFn


def dimension_key(key: str) -> Callable[[DimensionFn], DimensionFn]:
    """Stamp `fn.__dimension_key__` so `registry.register` can key the function by `key`."""

    def _wrap(fn: DimensionFn) -> DimensionFn:
        fn.__dimension_key__ = key  # type: ignore[attr-defined]
        return fn

    return _wrap


def term_hits(text: str, terms: Iterable[str]) -> int:
    """Count how many `terms` appear in lowercased `text` as whole-word/phrase matches."""
    text_lower = text.lower()
    hits = 0
    for term in terms:
        needle = term.strip().lower()
        if not needle:
            continue
        if re.search(r"\b" + re.escape(needle) + r"\b", text_lower):
            hits += 1
    return hits
