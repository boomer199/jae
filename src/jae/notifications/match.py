"""Pure WORD-1 (title) / WORD-2 (description) watch-rule matcher, plus preview_count() which
runs it over the shared catalog's current active jobs for the "~N would match" UI. Also the
lenient US-only location filter (is_us_location / is_foreign_location / location_ok)."""

import re
import unicodedata
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Query, load_only

from jae.core.models import FavoriteCompany, Job, WatchRule
from jae.extensions import db

# The catalog is global (~87K rows at prod scale; descriptions alone total ~108MB) --
# preview_count must never materialize full Job rows. This is the same field list matches()/
# in_scope()/location_ok() actually touch.
_PREVIEW_COLUMNS = (
    Job.id,
    Job.title,
    Job.description,
    Job.company,
    Job.location,
    Job.job_source_id,
    Job.location_is_us,
)

# -- US-only location filter --------------------------------------------------
#
# Lenient policy: a positive US signal always wins (even over a foreign one, e.g. ", CA" is
# read as California rather than Canada); a clearly-foreign signal with no US signal drops the
# job; anything ambiguous or blank is kept. Short/ambiguous tokens ("us", "usa", "uk", state
# codes) are matched as delimited tokens (not preceded/followed by a letter or digit) so they
# never fire on a raw substring hit inside another word (e.g. "us" inside "Austin"/"Houston",
# "usa" inside "Jerusalem"). 2-letter state abbreviations are further required to be
# comma-preceded ("Rio de Janeiro" must not read "de" as Delaware; "London or Berlin" must not
# read "or" as Oregon) -- real US locations in this data always write the state as ", XX".

_US_PHRASES = ("u.s.a", "united states")
_US_DELIMITED_TOKENS = ("us", "u.s.", "usa")

_US_STATE_FULL_NAMES = (
    "alabama",
    "alaska",
    "arizona",
    "arkansas",
    "california",
    "colorado",
    "connecticut",
    "delaware",
    "florida",
    "georgia",
    "hawaii",
    "idaho",
    "illinois",
    "indiana",
    "iowa",
    "kansas",
    "kentucky",
    "louisiana",
    "maine",
    "maryland",
    "massachusetts",
    "michigan",
    "minnesota",
    "mississippi",
    "missouri",
    "montana",
    "nebraska",
    "nevada",
    "new hampshire",
    "new jersey",
    "new mexico",
    "new york",
    "north carolina",
    "north dakota",
    "ohio",
    "oklahoma",
    "oregon",
    "pennsylvania",
    "rhode island",
    "south carolina",
    "south dakota",
    "tennessee",
    "texas",
    "utah",
    "vermont",
    "virginia",
    "washington",
    "west virginia",
    "wisconsin",
    "wyoming",
    "district of columbia",
)

_US_STATE_ABBRS = (
    "al", "ak", "az", "ar", "ca", "co", "ct", "de", "fl", "ga", "hi", "id", "il", "in", "ia",
    "ks", "ky", "la", "me", "md", "ma", "mi", "mn", "ms", "mo", "mt", "ne", "nv", "nh", "nj",
    "nm", "ny", "nc", "nd", "oh", "ok", "or", "pa", "ri", "sc", "sd", "tn", "tx", "ut", "vt",
    "va", "wa", "wv", "wi", "wy", "dc",
)  # fmt: skip

_US_CITIES = (
    "san francisco", "san jose", "palo alto", "mountain view", "sunnyvale", "new york",
    "seattle", "austin", "boston", "chicago", "los angeles", "denver", "atlanta", "miami",
    "dallas", "houston", "san diego", "washington", "bellevue", "redmond", "cupertino",
    "menlo park", "cambridge", "pittsburgh", "philadelphia", "phoenix", "portland",
    "san mateo", "santa clara", "honolulu",
)  # fmt: skip

_FOREIGN_PHRASES = (
    "canada", "toronto", "vancouver", "montreal", "ontario, canada", "united kingdom",
    "u.k.", "london", "england", "scotland", "manchester", "ireland", "dublin", "india",
    "bangalore", "bengaluru", "hyderabad", "mumbai", "pune", "gurgaon", "noida", "chennai",
    "delhi", "germany", "berlin", "munich", "france", "paris", "netherlands", "amsterdam",
    "spain", "madrid", "barcelona", "poland", "warsaw", "krakow", "singapore", "australia",
    "sydney", "melbourne", "israel", "tel aviv", "japan", "tokyo", "china", "beijing",
    "shanghai", "hong kong", "brazil", "sao paulo", "mexico", "switzerland", "zurich",
    "sweden", "stockholm", "new zealand", "philippines", "south korea", "seoul", "dubai",
    "united arab emirates",
)  # fmt: skip
_FOREIGN_DELIMITED_TOKENS = ("uk", "uae", "europe", "emea", "apac", "latam")


def _normalize(text: str) -> str:
    """Lowercase and strip accents (e.g. "São Paulo" -> "sao paulo") so plain-ASCII signal
    lists still match accented location text."""
    stripped = unicodedata.normalize("NFKD", text)
    without_accents = "".join(ch for ch in stripped if not unicodedata.combining(ch))
    return without_accents.lower()


def _has_delimited_token(text: str, token: str) -> bool:
    """True if `token` appears in `text` with no letter/digit immediately before or after --
    i.e. as its own token, not as a raw substring of a longer word."""
    return re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", text) is not None


def _has_comma_preceded_token(text: str, token: str) -> bool:
    """True if `token` appears immediately after a comma (optionally with whitespace) and is
    not itself followed by a letter/digit -- i.e. ", ca" / ",ca" but not the "de" in "Rio de
    Janeiro" or the "or" in "London or Berlin". Real US locations in this data always write
    the state as ", XX", so this is how 2-letter USPS codes are required to appear."""
    return re.search(rf",\s*{re.escape(token)}(?![a-z0-9])", text) is not None


def is_us_location(location: str) -> bool:
    """True if `location` carries a positive US signal: USA/United States, a delimited "us"/
    "u.s."/"usa" token, a US state (full name, or a comma-preceded 2-letter USPS code, e.g.
    ", CA"), or a well-known US city name."""
    loc = _normalize(location or "")
    if not loc:
        return False
    if any(phrase in loc for phrase in _US_PHRASES):
        return True
    if any(_has_delimited_token(loc, token) for token in _US_DELIMITED_TOKENS):
        return True
    if any(state in loc for state in _US_STATE_FULL_NAMES):
        return True
    if any(_has_comma_preceded_token(loc, abbr) for abbr in _US_STATE_ABBRS):
        return True
    return any(city in loc for city in _US_CITIES)


def is_foreign_location(location: str) -> bool:
    """True if `location` names a clearly non-US country/city."""
    loc = _normalize(location or "")
    if not loc:
        return False
    if any(phrase in loc for phrase in _FOREIGN_PHRASES):
        return True
    return any(_has_delimited_token(loc, token) for token in _FOREIGN_DELIMITED_TOKENS)


def location_ok(job: Job, rule: WatchRule) -> bool:
    """The lenient US-only policy: no filter always passes; a positive US signal always
    passes (even over a foreign one); a clearly-foreign location with no US signal is
    dropped; anything ambiguous or blank honors a cached `job.location_is_us` AI verdict
    (notifications.engine._notify_after_run is the only writer of that cache) if one is
    present, else is kept (lenient). This function is pure/free -- it never calls the AI
    itself, so preview_count() (used by the watch-rule UI) never spends money."""
    if rule.location_filter != "us":
        return True  # no filter
    loc = job.location or ""
    if is_us_location(loc):
        return True  # positive US signal wins
    if is_foreign_location(loc):
        return False  # clearly foreign w/ no US signal -> drop
    if job.location_is_us is not None:
        return job.location_is_us  # ambiguous, but AI-verified previously -- use the cache
    return True  # ambiguous/blank with no cached verdict -> keep (lenient)


# -- advanced condition tree ---------------------------------------------------
#
# An optional structured boolean tree (WatchRule.advanced_conditions) that overrides the
# simple title/description keyword match when present. A node is either a GROUP
# ({"op": "and"|"or", "children": [...]}) or a LEAF ({"field": <field>, "contains": <str>}),
# where field is one of title/description/company/location and the leaf is a case-insensitive
# substring test. The schema layer (api/schemas/notifications.py) enforces the op/field enums
# and the depth/leaf caps; this evaluator is pure and free (no AI, no SQL, no spend).

_ADVANCED_FIELDS = ("title", "description", "company", "location")


def evaluate_conditions(node: dict[str, Any], job: Job) -> bool:
    """Recursively evaluate a validated advanced-condition tree against a job. Pure and
    case-insensitive: an "and"/"or" group folds its children; a leaf tests whether its
    `contains` value appears (as a lowercased substring) in the named job field. Unknown
    fields read as empty text (so their leaf is False), keeping evaluation total/safe."""
    op = node.get("op")
    if op == "and":
        return all(evaluate_conditions(child, job) for child in node.get("children", ()))
    if op == "or":
        return any(evaluate_conditions(child, job) for child in node.get("children", ()))
    field = node.get("field")
    contains = (node.get("contains") or "").lower()
    text = (getattr(job, field, "") or "").lower() if field in _ADVANCED_FIELDS else ""
    return contains in text


def matches(job: Job, rule: WatchRule) -> bool:
    """When the rule carries an advanced_conditions tree, evaluate it (case-insensitive over
    title/description/company/location). Otherwise fall back to the simple keyword match:
    any WORD-1 keyword in the title AND any WORD-2 keyword in the description. An empty list
    on either side matches all on that side -- e.g. an empty title_keywords with a real
    description_keywords list matches any title, so long as the description hits."""
    if rule.advanced_conditions:
        return evaluate_conditions(rule.advanced_conditions, job)
    title = (job.title or "").lower()
    description = (job.description or "").lower()
    title_hit = (not rule.title_keywords) or any(kw.lower() in title for kw in rule.title_keywords)
    description_hit = (not rule.description_keywords) or any(
        kw.lower() in description for kw in rule.description_keywords
    )
    return title_hit and description_hit


def in_scope(
    job: Job,
    rule: WatchRule,
    favorite_source_ids: set[int],
    favorite_companies: set[str],
) -> bool:
    """scope == "all" always matches; scope == "favorites" requires the job's source or
    company to be one of the user's favorites."""
    if rule.scope == "all":
        return True
    return job.job_source_id in favorite_source_ids or job.company.lower() in favorite_companies


def _keyword_prefiltered(query: "Query[Job]", rule: WatchRule) -> "Query[Job]":
    """Coarse SQL pre-filter that shrinks the active-job candidate set before the exact
    matches() check runs in Python: keeps any row whose title OR description ILIKE-contains
    any of the rule's title OR description keywords (an OR-chain across the union of both
    keyword lists, checked against both columns). This is a deliberate superset of matches() --
    a job that matches() must contain at least one of its own title keywords in title (and one
    description keyword in description), so it necessarily also satisfies this looser OR-chain
    -- Python then does the precise AND/scope/location filtering on the now-small candidate
    set. `ilike` is portable: Postgres has it natively, SQLite maps it to a case-insensitive
    LIKE. Callers must skip this pre-filter (not call it) when either keyword list is empty,
    since matches() defines an empty list on either side as "matches nothing" -- a case this
    OR-chain can't safely represent as a superset filter."""
    keywords = [*rule.title_keywords, *rule.description_keywords]
    conditions = [
        cond
        for kw in keywords
        for cond in (Job.title.ilike(f"%{kw}%"), Job.description.ilike(f"%{kw}%"))
    ]
    return query.filter(or_(*conditions))


def preview_count(user_id: int, rule: WatchRule) -> int:
    """How many currently-active catalog jobs would match this rule right now. The catalog is
    shared across all users (see jobs/overlay.py), so only the favorites-scope lookup below is
    user-scoped -- matches()/in_scope()/location_ok() all operate on catalog-only job fields, so
    no job_user_state join is needed here. Never materializes full Job rows (the catalog is
    ~87K rows / ~108MB of descriptions at prod scale): column-selects only the fields the
    matcher touches (_PREVIEW_COLUMNS, which include company/location for advanced rules), and
    -- when a *simple* rule has keywords on both sides -- pre-filters in SQL with
    _keyword_prefiltered before the exact Python match/scope/location checks run on the (now-
    small) candidate set. Advanced rules skip the SQL pre-filter (the keyword OR-chain can't
    represent an arbitrary AND/OR tree) and are evaluated purely in Python over the same
    load_only columns."""
    favorites = db.session.query(FavoriteCompany).filter_by(user_id=user_id).all()
    favorite_source_ids = {f.job_source_id for f in favorites if f.job_source_id is not None}
    favorite_companies = {f.company.lower() for f in favorites}

    query = db.session.query(Job).filter_by(is_active=True).options(load_only(*_PREVIEW_COLUMNS))
    if not rule.advanced_conditions and rule.title_keywords and rule.description_keywords:
        query = _keyword_prefiltered(query, rule)
    jobs = query.all()
    return sum(
        1
        for job in jobs
        if matches(job, rule)
        and in_scope(job, rule, favorite_source_ids, favorite_companies)
        and location_ok(job, rule)
    )
