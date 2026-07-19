"""`role_match` dimension: overlap of job title+description with `config.include_titles` and
words parsed from the user's `role_match` intent text. Spec §4.
"""

import re
from typing import Any

from jae.core.models import Job
from jae.scoring import registry
from jae.scoring.defaults import NEUTRAL
from jae.scoring.dimensions._util import dimension_key, term_hits
from jae.scoring.registry import ScoreContext

# Boilerplate words from the default intent text and generic English stopwords — excluded so an
# unedited default profile (no keywords configured) falls through to the neutral score.
_STOPWORDS = {
    "a", "an", "and", "are", "desired", "description", "for", "is", "match", "matches",
    "of", "over", "prefer", "role", "roles", "target", "that", "the", "title", "titles",
    "to", "whose", "with", "your", "you",
}  # fmt: skip

_WORD_RE = re.compile(r"[a-z][a-z\-]{2,}")


def _intent_terms(intent: str) -> list[str]:
    return [w for w in _WORD_RE.findall(intent.lower()) if w not in _STOPWORDS]


@registry.register
@dimension_key("role_match")
def score(job: Job, config: dict[str, Any], ctx: ScoreContext) -> int:
    include_titles = [str(t) for t in config.get("include_titles", []) if str(t).strip()]
    terms = include_titles + _intent_terms(ctx.profile_intents.get("role_match", ""))
    if not terms:
        return int(config.get("unknown", NEUTRAL))

    text = f"{job.title or ''} {job.description or ''}".strip()
    if not text:
        return int(config.get("unknown", NEUTRAL))

    hits = term_hits(text, terms)
    return round(100 * hits / len(terms))
