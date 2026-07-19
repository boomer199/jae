"""Importing this package registers all 9 deterministic dimension scorers with
`jae.scoring.registry` (each module's `@registry.register` runs at import time).
"""

from jae.scoring.dimensions import (  # noqa: F401
    application_friction,
    comp,
    company_fit,
    location,
    recency,
    role_match,
    seniority_fit,
    skills_match,
    source_quality,
)

__all__ = [
    "application_friction",
    "comp",
    "company_fit",
    "location",
    "recency",
    "role_match",
    "seniority_fit",
    "skills_match",
    "source_quality",
]
