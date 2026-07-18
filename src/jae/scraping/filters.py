"""Score-independent title/geo filters: word-boundary intern detection, exclusion terms,
and a US/remote/ambiguous geo guard. Ported verbatim from job-scraper-main/filters.py.
"""

import re

# Matched on WORD BOUNDARIES via a compiled regex (not naive substring `in`) so the stem
# "intern" does not fire on "International", "Internal", "Internet", etc.
_INTERN_PATTERNS = [
    r"interns?",
    r"internships?",
    r"co-?op",
    r"co op",
    r"students?",
    r"undergrad(?:uate)?s?",
    r"summer associates?",
    r"new grad(?:uate)?s?",
]
_INTERN_RE = re.compile(r"\b(?:" + "|".join(_INTERN_PATTERNS) + r")\b", re.IGNORECASE)

EXCLUDE_TITLE_TERMS = [
    "senior",
    "staff",
    "principal",
    "lead",
    "manager",
    "director",
    "vp ",
    "vice president",
    "head of",
    "marketing",
    "sales",
    "recruiter",
    "hr ",
    "legal",
    "finance",
    "accounting",
    "counsel",
    "executive",
]

US_STATE_NAMES = [
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
    "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho",
    "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana",
    "maine", "maryland", "massachusetts", "michigan", "minnesota",
    "mississippi", "missouri", "montana", "nebraska", "nevada",
    "new hampshire", "new jersey", "new mexico", "new york",
    "north carolina", "north dakota", "ohio", "oklahoma", "oregon",
    "pennsylvania", "rhode island", "south carolina", "south dakota",
    "tennessee", "texas", "utah", "vermont", "virginia", "washington",
    "west virginia", "wisconsin", "wyoming",
]  # fmt: skip

US_STATE_ABBREVS = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID",
    "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS",
    "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK",
    "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV",
    "WI", "WY", "DC",
}  # fmt: skip

NON_US_COUNTRY_TERMS = [
    "canada", "united kingdom", "england", "scotland", "wales",
    "ireland", "australia", "new zealand", "india", "singapore",
    "germany", "france", "netherlands", "spain", "italy", "portugal",
    "switzerland", "sweden", "norway", "denmark", "finland", "poland",
    "japan", "china", "hong kong", "taiwan", "south korea", "korea",
    "brazil", "mexico", "argentina", "chile", "colombia", "israel",
    "united arab emirates", "philippines", "vietnam", "indonesia",
    "malaysia", "thailand", "south africa", "egypt", "romania",
    "czech republic", "austria", "belgium", "greece", "turkey",
    "pakistan", "bangladesh", "nigeria", "kenya",
]  # fmt: skip

NON_US_CITY_TERMS = [
    "toronto", "vancouver", "montreal", "ottawa", "calgary", "waterloo",
    "london", "manchester", "dublin", "cork", "belfast",
    "sydney", "melbourne", "brisbane", "auckland", "wellington",
    "bengaluru", "bangalore", "hyderabad", "mumbai", "pune", "delhi",
    "gurgaon", "gurugram", "chennai", "noida",
    "tokyo", "osaka", "beijing", "shanghai", "shenzhen",
    "seoul", "taipei", "berlin", "munich", "amsterdam", "paris",
    "madrid", "barcelona", "milan", "zurich", "geneva", "stockholm",
    "oslo", "copenhagen", "helsinki", "warsaw", "prague", "vienna",
    "brussels", "athens", "lisbon", "tel aviv", "dubai", "manila",
    "jakarta", "kuala lumpur", "bangkok", "sao paulo", "mexico city",
]  # fmt: skip

NON_US_TERMS = NON_US_COUNTRY_TERMS + NON_US_CITY_TERMS

NON_US_COUNTRY_CODES = {
    "can", "aus", "gbr", "uk", "ind", "sgp", "deu", "fra", "nld", "esp",
    "ita", "jpn", "chn", "kor", "bra", "mex", "isr", "are", "phl", "vnm",
    "idn", "mys", "tha", "zaf", "irl", "nzl", "col", "chl", "arg", "twn",
    "hkg",
}  # fmt: skip

CANADIAN_PROVINCE_ABBREVS = {
    "AB", "BC", "MB", "NB", "NL", "NS", "ON", "PE", "QC", "SK", "YT", "NT", "NU",
}  # fmt: skip

_US_STATE_ABBREV_RE = re.compile(r",\s*(" + "|".join(sorted(US_STATE_ABBREVS)) + r")\b")
_CA_PROVINCE_ABBREV_RE = re.compile(r",\s*(" + "|".join(sorted(CANADIAN_PROVINCE_ABBREVS)) + r")\b")
_US_TOKEN_RE = re.compile(r"\bu\.?s\.?a?\.?\b", re.IGNORECASE)
_NON_US_CODE_RE = re.compile(
    r"\b(" + "|".join(sorted(NON_US_COUNTRY_CODES)) + r")\b", re.IGNORECASE
)


def title_is_internish(title: str) -> bool:
    """True if the title carries an intern/co-op/new-grad signal on a word boundary."""
    return _INTERN_RE.search(title or "") is not None


def title_is_excluded(title: str) -> bool:
    """True if the title contains a seniority/non-engineering exclusion term."""
    title_lower = (title or "").lower()
    return any(t in title_lower for t in EXCLUDE_TITLE_TERMS)


def is_us_or_remote_or_ambiguous(location: str) -> bool:
    """True if location is US-based, remote, or gives no clear country signal.

    Only returns False when the location clearly indicates a non-US country or city.
    Ambiguous values like "In-Office", "Remote", or "" are kept.
    """
    if not location:
        return True

    loc_lower = location.lower()

    has_us_signal = (
        any(term in loc_lower for term in US_STATE_NAMES)
        or _US_STATE_ABBREV_RE.search(location) is not None
        or _US_TOKEN_RE.search(location) is not None
        or "united states" in loc_lower
    )
    if has_us_signal:
        return True

    has_non_us_signal = (
        any(term in loc_lower for term in NON_US_TERMS)
        or _CA_PROVINCE_ABBREV_RE.search(location) is not None
        or _NON_US_CODE_RE.search(location) is not None
    )
    return not has_non_us_signal


def location_ok(location: str) -> bool:
    """Alias for is_us_or_remote_or_ambiguous — the geo guard used by normalize.keep()."""
    return is_us_or_remote_or_ambiguous(location)
