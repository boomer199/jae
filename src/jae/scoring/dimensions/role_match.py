"""`role_match` dimension: best-match overlap of job title (and, at a discount, description)
against `config.include_titles` and words parsed from the user's `role_match` intent text.
Rewards the single best-matching target term instead of requiring every configured term to
appear -- spec §4; the "required-dimension gate" fix (2026-07-19 branch phase-3-scoring).
"""

import re
from typing import Any

from jae.core.models import Job
from jae.scoring import registry
from jae.scoring.dimensions._util import dimension_key
from jae.scoring.registry import ScoreContext

# Boilerplate words from the default intent text and generic English stopwords — excluded so an
# unedited default profile (no keywords configured) falls through to no signal (None).
_STOPWORDS = {
    "a", "an", "and", "are", "desired", "description", "for", "is", "match", "matches",
    "of", "over", "prefer", "role", "roles", "target", "that", "the", "title", "titles",
    "to", "whose", "with", "your", "you",
}  # fmt: skip

_WORD_RE = re.compile(r"[a-z][a-z\-]{2,}")
_TOKEN_RE = re.compile(r"[a-z0-9]+")

# A description-only match counts for less than a title match -- the title is the strongest
# signal of what the role actually is.
_DESCRIPTION_WEIGHT = 0.6


def _intent_terms(intent: str) -> list[str]:
    return [w for w in _WORD_RE.findall(intent.lower()) if w not in _STOPWORDS]


def _term_words(term: str) -> list[str]:
    return _TOKEN_RE.findall(term.lower())


def _match_fraction(term: str, text: str) -> float:
    """Fraction of `term`'s significant words found as whole words in `text`."""
    words = _term_words(term)
    if not words:
        return 0.0
    text_lower = text.lower()
    hits = sum(1 for w in words if re.search(r"\b" + re.escape(w) + r"\b", text_lower))
    return hits / len(words)


@registry.register
@dimension_key("role_match")
def score(job: Job, config: dict[str, Any], ctx: ScoreContext) -> int | None:
    include_titles = [str(t) for t in config.get("include_titles", []) if str(t).strip()]
    terms = include_titles + _intent_terms(ctx.profile_intents.get("role_match", ""))
    if not terms:
        return None

    title = job.title or ""
    description = job.description or ""
    best_title_fraction = max((_match_fraction(t, title) for t in terms), default=0.0)
    best_desc_fraction = max((_match_fraction(t, description) for t in terms), default=0.0)
    raw = max(best_title_fraction * 100, best_desc_fraction * 100 * _DESCRIPTION_WEIGHT)
    return round(raw)
