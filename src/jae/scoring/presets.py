"""Named deterministic-scoring presets — one-tap starting points for the scoring profile, shared
by the Scoring settings page and the onboarding wizard. A preset is a per-dimension set of weight /
gate (must-have) / config overrides; applying one resets every dimension to the preset's stance
while keeping the user's own keyword lists, then they fine-tune from there."""

from typing import Any

from jae.core.models import ScoringDimension, ScoringProfile
from jae.extensions import db
from jae.scoring.defaults import DEFAULT_DIMENSIONS

_DEFAULT_WEIGHTS: dict[str, int] = {str(d["key"]): int(d["weight"]) for d in DEFAULT_DIMENSIONS}

# Each preset: label + one-line description + per-dimension overrides. An override may set `weight`,
# mark the dimension a must-have (`required` + optional `min_raw`, default 50), and/or seed `config`
# keys (e.g. include_titles). A dimension absent from a preset resets to its default weight with no
# gate. `balanced` has no overrides, so it restores the plain default weights and clears all gates.
PRESETS: dict[str, dict[str, Any]] = {
    "balanced": {
        "label": "Balanced",
        "description": "Weighs every signal fairly. A solid starting point.",
        "dimensions": {},
    },
    "swe_new_grad": {
        "label": "SWE — New Grad",
        "description": "Entry-level software roles, ranked by title and skills match.",
        "dimensions": {
            "role_match": {
                "weight": 26,
                "config": {
                    "include_titles": [
                        "software engineer",
                        "software developer",
                        "swe",
                        "sde",
                        "new grad",
                    ]
                },
            },
            "seniority_fit": {"weight": 14, "config": {"desired_levels": ["mid"]}},
            "skills_match": {"weight": 20},
            "recency": {"weight": 12},
            "location": {"weight": 10},
            "comp": {"weight": 6},
            "company_fit": {"weight": 6},
            "source_quality": {"weight": 4},
            "application_friction": {"weight": 2},
        },
    },
    "swe_intern": {
        "label": "SWE — Internship",
        "description": "Requires the posting to be an internship, then ranks by title + skills.",
        "dimensions": {
            "seniority_fit": {
                "required": True,
                "min_raw": 50,
                "config": {"desired_levels": ["intern"]},
            },
            "role_match": {
                "weight": 28,
                "config": {
                    "include_titles": [
                        "software engineer intern",
                        "software engineering intern",
                        "swe intern",
                        "engineering intern",
                    ]
                },
            },
            "skills_match": {"weight": 22},
            "recency": {"weight": 16},
            "location": {"weight": 12},
            "comp": {"weight": 0},
            "company_fit": {"weight": 8},
            "source_quality": {"weight": 8},
            "application_friction": {"weight": 6},
        },
    },
    "data_ml": {
        "label": "Data / ML",
        "description": "Data science, analytics, and machine-learning engineering roles.",
        "dimensions": {
            "role_match": {
                "weight": 26,
                "config": {
                    "include_titles": [
                        "data scientist",
                        "data analyst",
                        "data engineer",
                        "machine learning engineer",
                        "ml engineer",
                    ]
                },
            },
            "skills_match": {"weight": 22},
            "seniority_fit": {"weight": 12},
            "recency": {"weight": 12},
            "location": {"weight": 10},
            "comp": {"weight": 6},
            "company_fit": {"weight": 6},
            "source_quality": {"weight": 4},
            "application_friction": {"weight": 2},
        },
    },
    "skills_first": {
        "label": "Skills-first",
        "description": "Prioritizes postings that match your skills above everything else.",
        "dimensions": {
            "skills_match": {"weight": 34},
            "role_match": {"weight": 22},
            "seniority_fit": {"weight": 10},
            "recency": {"weight": 10},
            "location": {"weight": 10},
            "comp": {"weight": 6},
            "company_fit": {"weight": 4},
            "source_quality": {"weight": 2},
            "application_friction": {"weight": 2},
        },
    },
}


def list_presets() -> list[dict[str, str]]:
    """The preset menu for the UI: key/label/description per preset, in declaration order."""
    return [
        {"key": key, "label": p["label"], "description": p["description"]}
        for key, p in PRESETS.items()
    ]


def apply_preset(profile: ScoringProfile, preset_key: str) -> None:
    """Rewrite `profile`'s dimensions to the named preset's stance: set each dimension's weight
    (preset override or the built-in default), clear any existing must-have gate, then re-apply the
    preset's gate + seed its config keys. The user's own keyword lists on dimensions the preset
    doesn't touch are preserved. Commits. Raises KeyError for an unknown preset."""
    preset = PRESETS[preset_key]
    overrides: dict[str, dict[str, Any]] = preset["dimensions"]
    dims = db.session.query(ScoringDimension).filter_by(profile_id=profile.id).all()
    for dim in dims:
        ov = overrides.get(dim.key, {})
        config = dict(dim.config or {})
        # Clear the gate first so switching presets never leaves a stale must-have behind.
        config.pop("required", None)
        config.pop("min_raw", None)
        if ov.get("required"):
            config["required"] = True
            config["min_raw"] = int(ov.get("min_raw", 50))
        if "config" in ov:
            config.update(ov["config"])
        dim.weight = int(ov.get("weight", _DEFAULT_WEIGHTS.get(dim.key, dim.weight)))
        dim.config = config
    db.session.commit()
