"""Scoring profile helpers: lazily create/seed a user's default ScoringProfile and build the
per-user ScoreContext (candidate skills + per-dimension intent text + raw structured profile)
dimension fns and the AI prompt builder read.
"""

import re
from typing import Any

from jae.core.models import CandidateProfile, ScoringDimension, ScoringProfile
from jae.extensions import db
from jae.scoring.defaults import DEFAULT_DIMENSIONS, FRAMEWORK_TIERS, LANGUAGE_TIERS
from jae.scoring.registry import ScoreContext

_MAX_SKILL_LEN = 60


def get_or_create_default_profile(user_id: int) -> ScoringProfile:
    """Return the user's single default (role_type_id NULL) ScoringProfile, creating it and
    seeding any of the 9 DEFAULT_DIMENSIONS rows that don't exist yet. Idempotent."""
    profile = (
        db.session.query(ScoringProfile).filter_by(user_id=user_id, role_type_id=None).one_or_none()
    )
    if profile is None:
        profile = ScoringProfile(user_id=user_id)
        db.session.add(profile)
        db.session.flush()

    existing_keys = {
        key
        for (key,) in db.session.query(ScoringDimension.key).filter_by(profile_id=profile.id).all()
    }
    for position, entry in enumerate(DEFAULT_DIMENSIONS):
        key = str(entry["key"])
        if key in existing_keys:
            continue
        db.session.add(
            ScoringDimension(
                profile_id=profile.id,
                key=key,
                weight=int(entry["weight"]),
                intent_text=str(entry["intent"]),
                config=dict(entry["config"]),
                position=position,
            )
        )
    db.session.commit()
    return profile


def _extract_skills(facts: str) -> list[str]:
    """Lightweight heuristic: comma/line/semicolon-separated short fragments of the user's
    free-text Facts, used as extra `skills_match` include-keywords. Fallback for candidates
    who haven't filled in a structured_profile yet."""
    fragments = re.split(r"[,\n;]+", facts)
    return [f.strip() for f in fragments if f.strip() and len(f.strip()) <= _MAX_SKILL_LEN]


def _tier_values(section: dict[str, Any], tiers: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    for tier in tiers:
        values = section.get(tier)
        if isinstance(values, list):
            out.extend(str(v) for v in values if v)
    return out


def _skills_from_structured_profile(structured: dict[str, Any]) -> list[str]:
    """Flatten languages (all 4 tiers) + frameworks_and_tools (all 3 tiers) into one skills
    list for the deterministic `skills_match` dimension."""
    languages = structured.get("languages")
    frameworks = structured.get("frameworks_and_tools")
    skills = _tier_values(languages if isinstance(languages, dict) else {}, LANGUAGE_TIERS)
    skills += _tier_values(frameworks if isinstance(frameworks, dict) else {}, FRAMEWORK_TIERS)
    return skills


def build_context(user_id: int) -> ScoreContext:
    """Build the ScoreContext dimension fns and the AI prompt builder read: the raw
    structured_profile, candidate skills derived from it (falling back to the Facts heuristic
    when no structured_profile exists yet), and each of the user's dimensions' intent_text
    keyed by dimension key. Ensures the default profile exists."""
    profile = get_or_create_default_profile(user_id)
    dims = db.session.query(ScoringDimension).filter_by(profile_id=profile.id).all()
    candidate = db.session.query(CandidateProfile).filter_by(user_id=user_id).one_or_none()
    structured = candidate.structured_profile if candidate else {}
    if structured:
        skills = _skills_from_structured_profile(structured)
    else:
        skills = _extract_skills(candidate.facts) if candidate else []
    return ScoreContext(
        skills=skills,
        profile_intents={d.key: d.intent_text for d in dims},
        profile=structured,
    )
