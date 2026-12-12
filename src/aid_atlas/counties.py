"""County FIPS matching.

FEMA datasets name the same place differently, and some names are shared by two areas
of one state (Virginia's Fairfax County, FIPS 51059, and the independent city of Fairfax,
51600). Seen live on 2026-12-12:

  Declarations   "Fairfax County" / "Fairfax"            (+ fipsCountyCode 059 / 600)
  PA projects    "Fairfax County" / "Fairfax, City of"   (+ countyCode 59 / 600)
  Housing (IA)   "Fairfax (County)" / "Fairfax"
  HMA            "Fairfax" / "Fairfax (city)"

``CountyIndex`` holds a state's official county list (Census names + FIPS) and resolves a
raw name to one county, using an explicit "city"/"county" marker when the name has one and a
per-dataset default when it doesn't. ``AreaKeys`` turns declarations, aid records and user
input into one key per county: ``"fips:51600"`` when matched, else the plain name key, so
everything still works for states with no county list loaded.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from .geo import county_key, is_county_area, is_tribal_area
from .models import AidRecord, Declaration

Kind = Literal["county", "city"]

_MARKER_RE = re.compile(
    r"(?:\s*\((?P<paren>[^)]*)\)"
    r"|,\s*(?P<of>city|town)\s+of"
    r"|\s+(?P<word>city and borough|census area|municipality|municipio|borough|parish|county|city))\s*$",
    re.IGNORECASE,
)

# When a bare name could be either the county or the independent city, which one a dataset means.
DATASET_DEFAULT_KIND: dict[str, Kind] = {
    "housing_owners": "city",  # counties are written "X (County)"
    "housing_renters": "city",
    "declarations": "city",  # counties are written "X County"
    "hma_subapplications": "county",  # cities are written "X (city)"
}


def split_name(raw: str) -> tuple[str, Kind | None]:
    """'Fairfax, City of' -> ('fairfax', 'city'); 'Orleans Parish' -> ('orleans', 'county');
    'Travis' -> ('travis', None)."""
    text = (raw or "").strip()
    kind: Kind | None = None
    m = _MARKER_RE.search(text)
    if m:
        marker = (m.group("paren") or m.group("of") or m.group("word") or "").lower()
        if "city" in marker and "borough" not in marker or marker == "town":
            kind = "city"
        elif marker.startswith("independent"):
            kind = "city"
        elif marker:
            kind = "county"
        text = text[: m.start()]
    return county_key(text), kind


@dataclass(frozen=True)
class CountyInfo:
    fips: str  # 5 digits, e.g. "48453"
    name: str  # official name without the state: "Travis County", "Orleans Parish", "Fairfax city"
    population: int | None = None

    @property
    def kind(self) -> Kind:
        return split_name(self.name)[1] or "county"

    @property
    def base(self) -> str:
        """Display name without the area word: 'Travis', 'Doña Ana', 'Fairfax'."""
        m = _MARKER_RE.search(self.name)
        return self.name[: m.start()].strip() if m else self.name


class CountyIndex:
    def __init__(self, counties: list[CountyInfo]) -> None:
        self.by_fips: dict[str, CountyInfo] = {c.fips: c for c in counties}
        self._by_key: dict[str, list[CountyInfo]] = {}
        for c in counties:
            self._by_key.setdefault(split_name(c.name)[0], []).append(c)

    def __bool__(self) -> bool:
        return bool(self.by_fips)

    def __len__(self) -> int:
        return len(self.by_fips)

    def match(self, raw: str | None, prefer: Kind = "county") -> CountyInfo | None:
        if not raw:
            return None
        key, kind = split_name(raw)
        found = self._by_key.get(key, [])
        if len(found) <= 1:
            return found[0] if found else None
        want = kind or prefer
        exact = [c for c in found if c.kind == want]
        return exact[0] if len(exact) == 1 else None


class AreaKeys:
    """One key per county for a state's data: 'fips:48453' when the county list knows it."""

    def __init__(self, index: CountyIndex | None = None) -> None:
        self.index = index or CountyIndex([])
        self._memo: dict[tuple[str, str, str | None], str] = {}

    def _key(self, name: str, dataset: str, fips: str | None) -> str:
        memo_key = (name, dataset, fips)
        hit = self._memo.get(memo_key)
        if hit is not None:
            return hit
        key = county_key(name)
        if self.index and is_county_area(name) and not is_tribal_area(name, fips[2:] if fips else None):
            info = self.index.by_fips.get(fips) if fips else None
            info = info or self.index.match(name, DATASET_DEFAULT_KIND.get(dataset, "county"))
            if info:
                key = f"fips:{info.fips}"
        self._memo[memo_key] = key
        return key

    def decl(self, d: Declaration) -> str:
        return self._key(d.county, "declarations", d.fips)

    def record(self, r: AidRecord) -> str:
        return self._key(r.county, r.dataset, r.fips)

    def query(self, name: str) -> str:
        """User input: 'Fairfax' means the county unless they say 'Fairfax city'."""
        return self._key(name, "user", None)

    def info(self, key: str) -> CountyInfo | None:
        return self.index.by_fips.get(key[5:]) if key.startswith("fips:") else None
