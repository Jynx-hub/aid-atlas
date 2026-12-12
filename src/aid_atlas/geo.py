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
    "WI": "Wisconsin", "WY": "Wyoming", "PR": "Puerto Rico",
}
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


def county_key(raw: str | None) -> str:
    """Match key: case/punctuation-insensitive, 'St.' == 'Saint'."""
    name = clean_county(raw).lower()
    name = re.sub(r"\bsaint\b", "st", name)
    return re.sub(r"[^a-z0-9]", "", name)


def is_county_area(raw: str | None) -> bool:
    return county_key(raw) not in {county_key(x) for x in NON_COUNTY_AREAS}


def split_counties(raw: str | None) -> list[str]:
    """HMA 'benefitingCounties' may hold several counties: 'Harris, Fort Bend'."""
    if not raw:
        return []
    parts = re.split(r"\s*(?:,|;|/|\band\b)\s*", raw)
    return [clean_county(p) for p in parts if clean_county(p)]
