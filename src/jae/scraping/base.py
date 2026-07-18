"""Adapter contract: RawJobData/FetchOptions dataclasses and the SourceAdapter ABC.

Every ATS-specific adapter subclasses SourceAdapter and returns a list of RawJobData;
fetch() must never raise (adapters catch internally and return what they have).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

# Firehose baseline; per-source config can override (see runner._run_one_source).
DEFAULT_MAX_ITEMS = 1500


@dataclass
class RawJobData:
    company: str
    title: str
    location: str
    apply_url: str
    source_key: str
    source_job_id: str = ""
    description: str = ""
    posted_date: str | None = None
    compensation: str = ""
    requirements: list[str] = field(default_factory=list)


@dataclass
class FetchOptions:
    max_items: int = DEFAULT_MAX_ITEMS
    timeout: float = 15.0


class SourceAdapter(ABC):
    source_type: str = ""

    @abstractmethod
    def fetch(self, source: object, opts: FetchOptions) -> list[RawJobData]: ...

    @abstractmethod
    def health_check(self, source: object) -> bool: ...
