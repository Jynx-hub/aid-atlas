"""State lookups and county-name normalization.

OpenFEMA datasets spell county names differently:
  DisasterDeclarationsSummaries  -> "Travis County"
  PublicAssistanceFundedProjects -> "Travis County"
  HousingAssistanceOwners/Renters-> "Travis (County)"
  HmaSubapplications             -> "Travis" (and sometimes "Harris, Fort Bend")
Everything is normalized to a bare display name ("Travis") and a match key ("travis").
"""

from __future__ import annotations

import re
import unicodedata

STATES: dict[str, str] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii",
    "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "PR": "Puerto Rico", "VI": "U.S. Virgin Islands",
}
STATE_FIPS: dict[str, str] = {
    "AL": "01", "AK": "02", "AZ": "04", "AR": "05", "CA": "06", "CO": "08", "CT": "09", "DE": "10",
    "DC": "11", "FL": "12", "GA": "13", "HI": "15", "ID": "16", "IL": "17", "IN": "18", "IA": "19",
    "KS": "20", "KY": "21", "LA": "22", "ME": "23", "MD": "24", "MA": "25", "MI": "26", "MN": "27",
    "MS": "28", "MO": "29", "MT": "30", "NE": "31", "NV": "32", "NH": "33", "NJ": "34", "NM": "35",
    "NY": "36", "NC": "37", "ND": "38", "OH": "39", "OK": "40", "OR": "41", "PA": "42", "RI": "44",
    "SC": "45", "SD": "46", "TN": "47", "TX": "48", "UT": "49", "VT": "50", "VA": "51", "WA": "53",
    "WV": "54", "WI": "55", "WY": "56", "PR": "72", "VI": "78",
}
STATE_BY_FIPS: dict[str, str] = {v: k for k, v in STATE_FIPS.items()}
STATE_BY_NAME: dict[str, str] = {name.lower(): abbr for abbr, name in STATES.items()}

# Rows that are not attributable to a single county.
NON_COUNTY_AREAS = {"statewide", "", "unknown", "multiple", "multi-county"}

_SUFFIX_RE = re.compile(
    r"\s*(\((county|parish|borough|census area|municipality)\)"
    r"|\b(county|parish|borough|census area|municipio|municipality))\s*$",
    re.IGNORECASE,
)


def state_name(abbr: str) -> str:
    return STATES.get(abbr.upper(), abbr.upper())


def state_abbr(text: str) -> str | None:
    """Resolve 'TX', 'tx' or 'Texas' to 'TX'."""
    t = text.strip().rstrip(".").lower()
    if t.upper() in STATES and len(t) == 2:
        return t.upper()
    return STATE_BY_NAME.get(t)


def clean_county(raw: str | None) -> str:
    """'Travis (County)' / 'Travis County' / ' travis ' -> 'Travis'."""
    if not raw:
        return ""
    name = _SUFFIX_RE.sub("", raw.strip())
    name = re.sub(r"\s+", " ", name).strip(" ,.")
    if name.islower() or name.isupper():
        name = " ".join(_cap(w) for w in name.split(" "))
    return name


def _cap(word: str) -> str:
    low = word.lower()
    if low.startswith("mc") and len(low) > 2:
        return "Mc" + low[2:].capitalize()
    if "-" in low:
        return "-".join(p.capitalize() for p in low.split("-"))
    return low.capitalize()


def fold_accents(text: str) -> str:
    """'Doña Ana' -> 'Dona Ana', 'Trávis' -> 'Travis'."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def county_key(raw: str | None) -> str:
    """Match key: case/accent/punctuation-insensitive, 'St.' == 'Saint'."""
    name = fold_accents(clean_county(raw)).lower()
    name = re.sub(r"\bsainte\b", "ste", name)
    name = re.sub(r"\bsaint\b", "st", name)
    return re.sub(r"[^a-z0-9]", "", name)


# What each state calls its county-level areas when no better source says otherwise.
AREA_WORDS: dict[str, str] = {"LA": "Parish", "AK": "Borough", "PR": "Municipio"}
_HAS_AREA_WORD_RE = re.compile(
    r"\b(county|parish|borough|census area|municipality|municipio|city)\b\)?\s*$", re.IGNORECASE
)


def area_name(county: str, state: str) -> str:
    """'Orleans', 'LA' -> 'Orleans Parish'; 'Travis', 'TX' -> 'Travis County'."""
    if _HAS_AREA_WORD_RE.search(county):
        return county
    return f"{county} {AREA_WORDS.get(state.upper(), 'County')}"


# Tribal designated areas appear in FEMA declarations next to counties (fipsCountyCode "000").
_TRIBAL_RE = re.compile(r"\b(tribes?|tribal|pueblo|reservation|rancheria|band of)\b", re.IGNORECASE)


def is_tribal_area(raw: str | None, fips_county: str | None = None) -> bool:
    """'Alabama Coushatta Tribe of Texas', 'Kickapoo Reservation', or any area with county FIPS 000."""
    if fips_county is not None and fips_county.strip() in {"0", "00", "000"}:
        return True
    return bool(raw and _TRIBAL_RE.search(raw))


def is_county_area(raw: str | None) -> bool:
    return county_key(raw) not in {county_key(x) for x in NON_COUNTY_AREAS}


def split_counties(raw: str | None) -> list[str]:
    """HMA 'benefitingCounties' may hold several counties: 'Harris, Fort Bend'."""
    if not raw:
        return []
    parts = re.split(r"\s*(?:,|;|/|\band\b)\s*", raw)
    return [clean_county(p) for p in parts if clean_county(p)]
