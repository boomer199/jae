"""3-gate dedup engine: exact hash first, then fuzzy company+title+description match.

Ported from Vialis's Deduplicator to operate on normalize.to_candidate() dicts instead of
a JobPosting dataclass. The title gate is the critical one — company similarity plus
description overlap alone would wrongly merge distinct roles at the same company (e.g.
"Backend Intern" collapsing into "Research Intern"); title-token Jaccard keeps them apart.

RunDeduper carries dedup state across an entire discovery run (all sources), company-blocked
so near-duplicates posted to two different sources (e.g. Greenhouse vs Simplify) collapse.
Note: if a source's DB transaction rolls back on error, its candidates stay in RunDeduper's
in-memory blocks/seen set for the rest of the run — an accepted, low-impact run-local
limitation (exact DB dedup via seen_hashes remains the durable layer across runs).
"""

import re
from difflib import SequenceMatcher
from typing import Any

COMPANY_SIM = 0.85
TITLE_JACCARD = 0.6
DESC_JACCARD = 0.30
MIN_DESC_LEN = 150

# Caps how many representative candidates a single company block accumulates for the
# run-level fuzzy pass (see RunDeduper.add_source_batch). Without a cap, one big
# single-company source (a Workday/Greenhouse feed with 1000+ postings) drives the whole
# block to grow unbounded, and every new candidate gets fuzzy-compared against all of it --
# O(n^2) on that one source alone. Capped, each candidate is compared against at most
# _BLOCK_CAP reps, so a company's total fuzzy work across a run is O(n * _BLOCK_CAP) instead.
# 200 is comfortably above how many genuinely distinct concurrent openings one company
# realistically has in a block (title/description gates already separate real roles), while
# keeping the worst-case per-source compare count (1500 candidates * 200 reps = 300k) well
# under a second.
_BLOCK_CAP = 200

_LEGAL_SUFFIX_RE = re.compile(
    r"\b(inc\.?|llc\.?|ltd\.?|corp\.?|co\.?|gmbh|s\.a\.?|plc\.?)\s*$", re.IGNORECASE
)

_STOP_WORDS = {
    "the", "and", "for", "are", "that", "this", "with", "you", "our",
    "your", "have", "will", "from", "they", "more", "what", "into",
    "has", "not", "but", "can", "all", "we're", "we", "its", "their",
    "work", "team", "role", "job", "hire", "hiring", "looking",
}  # fmt: skip


def _normalize_company(name: str) -> str:
    """Lowercase, strip legal suffixes and punctuation for comparison."""
    s = (name or "").lower().strip()
    while True:
        stripped = _LEGAL_SUFFIX_RE.sub("", s).strip()
        if stripped == s:
            break
        s = stripped
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _company_block_key(name: str) -> str:
    """First token of the normalized company name, used to bucket candidates for the
    run-level fuzzy pass. Coarse on purpose: near-name variants (e.g. "Stripe Inc." and
    "Stripe") land in the same block, then the full COMPANY_SIM gate in _is_fuzzy_dup
    adjudicates. Keeps the run-level fuzzy pass bounded instead of a global O(n^2) scan.
    """
    normalized = _normalize_company(name)
    if not normalized:
        return ""
    return normalized.split(" ", 1)[0]


def _company_similarity(a: str, b: str) -> float:
    na, nb = _normalize_company(a), _normalize_company(b)
    if not na or not nb:
        return 0.0
    return SequenceMatcher(None, na, nb).ratio()


def _word_set(text: str) -> set[str]:
    words = re.findall(r"[a-z]{3,}", (text or "").lower())
    return {w for w in words if w not in _STOP_WORDS}


def _jaccard(a: str, b: str) -> float:
    sa, sb = _word_set(a), _word_set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _title_tokens(title: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{2,}", (title or "").lower()))


def _title_similarity(a: str, b: str) -> float:
    ta, tb = _title_tokens(a), _title_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _completeness(c: dict[str, Any]) -> int:
    return (
        len(c.get("description") or "")
        + (50 if c.get("compensation") else 0)
        + (30 if c.get("location") else 0)
        + (20 if c.get("date_posted") else 0)
        + (10 * len((c.get("requirements") or {}).get("items") or []))
    )


def _more_complete(a: dict[str, Any], b: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (keep, drop) — keep is the more complete of the two candidates."""
    return (a, b) if _completeness(a) >= _completeness(b) else (b, a)


def _is_fuzzy_dup(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if _company_similarity(a.get("company", ""), b.get("company", "")) < COMPANY_SIM:
        return False
    if _title_similarity(a.get("title", ""), b.get("title", "")) < TITLE_JACCARD:
        return False
    desc_a, desc_b = a.get("description") or "", b.get("description") or ""
    if len(desc_a) < MIN_DESC_LEN or len(desc_b) < MIN_DESC_LEN:
        return False
    return _jaccard(desc_a, desc_b) >= DESC_JACCARD


def _exact_dedup(candidates: list[dict[str, Any]], seen: set[str]) -> list[dict[str, Any]]:
    """Drop any candidate whose dedup_hash is in *seen*, or seen twice within the batch
    (keep the more-complete row)."""
    by_hash: dict[str, dict[str, Any]] = {}
    for cand in candidates:
        h = cand["dedup_hash"]
        if h in seen:
            continue
        if h in by_hash:
            keep, _drop = _more_complete(cand, by_hash[h])
            by_hash[h] = keep
        else:
            by_hash[h] = cand
    return list(by_hash.values())


def _fuzzy_dedup(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """O(n^2) fuzzy pass — acceptable for the per-run batch sizes Phase 2 expects."""
    kept: list[dict[str, Any]] = []
    dropped_idx: set[int] = set()

    for i, candidate in enumerate(candidates):
        if i in dropped_idx:
            continue
        for j in range(i + 1, len(candidates)):
            if j in dropped_idx:
                continue
            other = candidates[j]
            if not _is_fuzzy_dup(candidate, other):
                continue
            keep, drop = _more_complete(candidate, other)
            drop_idx = j if drop is other else i
            dropped_idx.add(drop_idx)
            if drop_idx == i:
                candidate = keep
                break
        if i not in dropped_idx:
            kept.append(candidate)

    return kept


def dedupe(candidates: list[dict[str, Any]], seen_hashes: set[str]) -> list[dict[str, Any]]:
    """Deduplicate a batch of to_candidate() dicts.

    Stage 1 drops exact dedup_hash matches (against *seen_hashes* or within the batch,
    keeping the more-complete row). Stage 2 drops fuzzy matches among survivors that pass
    all three gates: company similarity, title-token Jaccard, description Jaccard.
    Survivors keep insertion order.
    """
    stage1 = _exact_dedup(candidates, seen_hashes)
    return _fuzzy_dedup(stage1)


class RunDeduper:
    """Dedup state spanning an entire discovery run, across all sources.

    Exact matching still goes through the same *seen_hashes* set the caller seeds from the
    user's existing Jobs (so it keeps spanning sources, as it always did). Fuzzy matching is
    now ALSO cross-source: survivors of each source's batch are compared against every
    previously-kept candidate that shares a coarse company block key, using the same
    conservative 3-gate _is_fuzzy_dup used within a batch.

    add_source_batch folds the intra-batch fuzzy pass INTO this same incremental,
    capped block loop rather than running a separate O(n^2) _fuzzy_dedup(stage1) pass first:
    each survivor is checked against (and, while the block is under _BLOCK_CAP, added to) its
    company block as it's processed, so within-batch duplicates are caught by the exact same
    capped check that catches cross-source ones. That makes one source's own dedup work
    O(n * _BLOCK_CAP) instead of O(n^2), which matters because a single big single-company
    source (1000+ Workday/Greenhouse postings) used to be the whole run's tail latency.
    A candidate that loses the fuzzy check keeps the earlier (already-blocked) candidate,
    matching the prior cross-source tie-break; _more_complete is only consulted for exact
    hash collisions (_exact_dedup), unchanged.
    """

    def __init__(self, seen_hashes: set[str]) -> None:
        self._seen = seen_hashes
        self._blocks: dict[str, list[dict[str, Any]]] = {}

    def add_source_batch(self, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        stage1 = _exact_dedup(candidates, self._seen)

        kept: list[dict[str, Any]] = []
        for cand in stage1:
            key = _company_block_key(cand.get("company", ""))
            block = self._blocks.setdefault(key, [])
            if any(_is_fuzzy_dup(cand, other) for other in block):
                continue  # fuzzy duplicate of an earlier candidate (this batch or a prior source)
            kept.append(cand)
            if len(block) < _BLOCK_CAP:
                block.append(cand)
            self._seen.add(cand["dedup_hash"])
        return kept
