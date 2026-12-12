"""Plain data types shared across the pure-logic modules."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from .geo import is_tribal_area

Program = Literal["IA", "PA", "HM"]
PROGRAMS: tuple[Program, ...] = ("IA", "PA", "HM")
PROGRAM_LABELS: dict[str, str] = {
    "IA": "Individual Assistance (IHP approved)",
    "PA": "Public Assistance (federal share obligated)",
    "HM": "Hazard Mitigation (HMA obligated)",
}

ProvenanceKind = Literal["live", "live-cache", "sample"]
# Provenance note on sample data served while the live load is still running (reply budget hit).
WARMING_NOTE = "fetching live data in the background"


@dataclass(frozen=True)
class Declaration:
    disaster_number: int
    fema_id: str  # e.g. "DR-4586-TX"
    state: str
    county: str  # normalized, e.g. "Travis"
    declaration_type: str  # DR / EM / FM
    declaration_date: date
    incident_type: str
    title: str
    fips: str | None = None  # 5-digit state+county FIPS when the source gives one ("48453")

    @property
    def is_tribal(self) -> bool:
        """Tribal designated areas (FIPS county "000") are not counties: no county rank for them."""
        return is_tribal_area(self.county, self.fips[2:] if self.fips else None)


@dataclass(frozen=True)
class AidRecord:
    program: Program
    state: str
    county: str  # normalized; "Statewide" for non-county rows
    disaster_number: int | None
    year: int | None
    amount: float
    dataset: str  # dataset key, e.g. "pa_projects"
    fips: str | None = None  # 5-digit county FIPS when the source row carries one (PA projects)


@dataclass(frozen=True)
class DatasetProvenance:
    dataset: str
    kind: ProvenanceKind
    fetched_at: str | None = None
    query_url: str | None = None
    note: str = ""

    @property
    def is_sample(self) -> bool:
        return self.kind == "sample"

    def label(self) -> str:
        if self.kind == "sample":
            return "cached SAMPLE (illustrative, not real FEMA totals)"
        when = f", fetched {self.fetched_at[:10]}" if self.fetched_at else ""
        if self.kind == "live-cache":
            return f"live OpenFEMA (from local cache{when})"
        return f"live OpenFEMA{when}"


@dataclass
class StateData:
    state: str
    declarations: list[Declaration]
    records: list[AidRecord]
    provenance: dict[str, DatasetProvenance] = field(default_factory=dict)
    cache: dict = field(default_factory=dict, repr=False, compare=False)  # derived lookups (analysis)

    @property
    def any_sample(self) -> bool:
        return any(p.is_sample for p in self.provenance.values())

    @property
    def all_sample(self) -> bool:
        return bool(self.provenance) and all(p.is_sample for p in self.provenance.values())


@dataclass(frozen=True)
class DisasterFilter:
    label: str
    disaster_numbers: frozenset[int]


PROGRAM_NAMES: dict[str, str] = {"IA": "Individual Assistance", "PA": "Public Assistance", "HM": "Hazard Mitigation"}


@dataclass(frozen=True)
class Filters:
    since_year: int
    disaster: DisasterFilter | None = None
    program: Program | None = None  # None = all three programs

    def describe(self) -> str:
        when = f"{self.disaster.label} only" if self.disaster else f"since {self.since_year}"
        return f"{when}, {PROGRAM_NAMES[self.program]} only" if self.program else when

    def phrase(self) -> str:
        """For running text: 'since 2005' / 'for Winter Storm Uri (DR-4586-TX)'."""
        if self.disaster:
            return f"for {self.disaster.label}"
        return f"since {self.since_year}"

    def what(self) -> str:
        """What is being counted: 'FEMA aid' or one program's name."""
        return PROGRAM_NAMES[self.program] if self.program else "FEMA aid"
