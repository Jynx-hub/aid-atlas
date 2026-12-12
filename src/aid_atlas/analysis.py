"""Pure analysis over normalized StateData: totals, rank, per-capita, declarations."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Literal

from .disasters import canonical_number
from .geo import area_name, county_key, is_tribal_area
from .models import PROGRAMS, AidRecord, Declaration, DatasetProvenance, Filters, StateData
from .population import PopulationAdapter

PROGRAM_DATASETS: dict[str, tuple[str, ...]] = {
    "IA": ("housing_owners", "housing_renters"),
    "PA": ("pa_projects",),
    "HM": ("hma_subapplications",),
}


@dataclass
class CountySummary:
    county: str
    state: str
    filters: Filters
    by_program: dict[str, float]
    declarations: list[Declaration]  # one per disaster number, newest first
    population: int | None
    state_total: float
    state_population: int | None
    rank: int | None
    rank_of: int
    population_source: str | None
    provenance: dict[str, DatasetProvenance] = field(default_factory=dict)
    undated_excluded: float = 0.0
    unmatched_excluded: float = 0.0  # rows naming places that aren't designated areas of this state

    @property
    def area(self) -> str:
        """Display name with the right area word: 'Travis County', 'Orleans Parish'."""
        return area_name(self.county, self.state)

    @property
    def total(self) -> float:
        return sum(self.by_program.values())

    @property
    def has_data(self) -> bool:
        return self.total > 0 or bool(self.declarations)

    @property
    def per_capita(self) -> float | None:
        return self.total / self.population if self.population else None

    @property
    def state_per_capita(self) -> float | None:
        return self.state_total / self.state_population if self.state_population else None

    @property
    def per_capita_ratio(self) -> float | None:
        a, b = self.per_capita, self.state_per_capita
        return a / b if a is not None and b else None

    @property
    def n_major(self) -> int:
        return sum(1 for d in self.declarations if d.declaration_type == "DR")

    @property
    def n_emergency(self) -> int:
        return sum(1 for d in self.declarations if d.declaration_type == "EM")

    @property
    def n_fire(self) -> int:
        return sum(1 for d in self.declarations if d.declaration_type == "FM")

    @property
    def latest(self) -> Declaration | None:
        return self.declarations[0] if self.declarations else None

    def program_provenance(self, program: str) -> list[DatasetProvenance]:
        return [self.provenance[d] for d in PROGRAM_DATASETS[program] if d in self.provenance]


def record_matches(r: AidRecord, f: Filters) -> bool:
    if f.program and r.program != f.program:
        return False
    if f.disaster:
        return r.disaster_number in f.disaster.disaster_numbers
    return r.year is not None and r.year >= f.since_year


def declaration_matches(d: Declaration, f: Filters) -> bool:
    if f.disaster:
        return d.disaster_number in f.disaster.disaster_numbers
    return d.declaration_date.year >= f.since_year


def valid_area_keys(data: StateData) -> set[str] | None:
    """County keys the state's own declarations designate (None if no declarations loaded).

    Live HMA rows can name benefiting counties in other states; restricting to designated
    areas keeps rank and state totals to real counties of this state.
    """
    keys = {county_key(d.county) for d in data.declarations if d.county}
    return keys or None


def tribal_keys(data: StateData) -> set[str]:
    """Designated tribal areas: real aid recipients, but not counties, so never ranked as one."""
    keys = {county_key(d.county) for d in data.declarations if d.county and d.is_tribal}
    keys |= {county_key(r.county) for r in data.records if is_tribal_area(r.county)}
    return keys


def _attributable(r: AidRecord, valid: set[str] | None) -> bool:
    return r.county == "Statewide" or valid is None or county_key(r.county) in valid


def county_totals(records: list[AidRecord], f: Filters, valid: set[str] | None = None) -> dict[str, float]:
    """Total aid per county key (statewide rows and non-designated names excluded)."""
    totals: dict[str, float] = defaultdict(float)
    for r in records:
        if r.county != "Statewide" and _attributable(r, valid) and record_matches(r, f):
            totals[county_key(r.county)] += r.amount
    return dict(totals)


def county_declarations(declarations: list[Declaration], county: str, f: Filters) -> list[Declaration]:
    key = county_key(county)
    seen: dict[int, Declaration] = {}
    for d in sorted(declarations, key=lambda d: d.declaration_date):
        if county_key(d.county) == key and declaration_matches(d, f):
            seen.setdefault(d.disaster_number, d)
    return sorted(seen.values(), key=lambda d: d.declaration_date, reverse=True)


def known_counties(data: StateData) -> dict[str, str]:
    """county key -> display name, across declarations and aid records."""
    names: dict[str, str] = {}
    for d in data.declarations:
        if d.county:
            names.setdefault(county_key(d.county), d.county)
    for r in data.records:
        if r.county and r.county != "Statewide":
            names.setdefault(county_key(r.county), r.county)
    return names


def summarize(data: StateData, county: str, f: Filters, population: PopulationAdapter) -> CountySummary:
    key = county_key(county)
    display = known_counties(data).get(key, county)

    valid = valid_area_keys(data)
    by_program = {p: 0.0 for p in PROGRAMS}
    undated = unmatched = 0.0
    state_total = 0.0
    for r in data.records:
        if r.year is None and not f.disaster and county_key(r.county) == key:
            undated += r.amount
        if not record_matches(r, f):
            continue
        if not _attributable(r, valid):
            unmatched += r.amount
            continue
        state_total += r.amount
        if county_key(r.county) == key:
            by_program[r.program] += r.amount

    tribal = tribal_keys(data)
    totals = {k: v for k, v in county_totals(data.records, f, valid).items() if k not in tribal}
    ranked = sorted((v for v in totals.values() if v > 0), reverse=True)
    mine = totals.get(key, 0.0)
    rank = (1 + sum(1 for v in ranked if v > mine)) if mine > 0 else None

    cpop = population.county_population(data.state, display)
    spop = population.state_population(data.state)
    return CountySummary(
        county=display,
        state=data.state,
        filters=f,
        by_program=by_program,
        declarations=county_declarations(data.declarations, display, f),
        population=cpop.value if cpop else None,
        state_total=state_total,
        state_population=spop.value if spop else None,
        rank=rank,
        rank_of=len(ranked),
        population_source=(cpop or spop).source if (cpop or spop) else None,
        provenance=dict(data.provenance),
        undated_excluded=undated,
        unmatched_excluded=unmatched,
    )


# -- statewide ranking ---------------------------------------------------------------

# Per-person rankings skip very small counties: a $2M grant to a county of 64 people is real,
# but it would top every per-person list and tell a reader nothing. The reply says so.
MIN_POPULATION_PER_PERSON = 10_000

RankMetric = Literal["total", "per_person"]


@dataclass(frozen=True)
class RankRow:
    county: str
    total: float
    population: int | None

    @property
    def per_capita(self) -> float | None:
        return self.total / self.population if self.population else None


@dataclass
class Ranking:
    state: str
    filters: Filters
    metric: RankMetric
    order: Literal["most", "least"]
    rows: list[RankRow]  # the top (or bottom) n
    counties_ranked: int  # how many counties were eligible for this metric
    counties_with_aid: int
    no_population: int  # counties with aid but no population figure (left out of per-person)
    small_excluded: int  # counties under MIN_POPULATION_PER_PERSON (left out of per-person)
    state_total: float
    state_population: int | None
    population_source: str | None
    provenance: dict[str, DatasetProvenance] = field(default_factory=dict)


def rank_counties(data: StateData, f: Filters, population: PopulationAdapter, *, metric: RankMetric = "total",
                  n: int = 5, order: Literal["most", "least"] = "most") -> Ranking:
    valid = valid_area_keys(data)
    tribal = tribal_keys(data)
    names = known_counties(data)
    totals = {k: v for k, v in county_totals(data.records, f, valid).items() if k not in tribal and v > 0}
    state_total = sum(r.amount for r in data.records if record_matches(r, f) and _attributable(r, valid))

    rows: list[RankRow] = []
    no_pop = small = 0
    for key, total in totals.items():
        name = names.get(key, key)
        pop = population.county_population(data.state, name)
        row = RankRow(name, total, pop.value if pop else None)
        if metric == "per_person":
            if row.population is None:
                no_pop += 1
                continue
            if row.population < MIN_POPULATION_PER_PERSON:
                small += 1
                continue
        rows.append(row)

    def value(r: RankRow) -> float:
        return (r.per_capita or 0.0) if metric == "per_person" else r.total

    rows.sort(key=lambda r: (value(r), r.county), reverse=(order == "most"))
    spop = population.state_population(data.state)
    return Ranking(data.state, f, metric, order, rows[:n], len(rows), len(totals), no_pop, small, state_total,
                   spop.value if spop else None, spop.source if spop else None, dict(data.provenance))


# -- one county over time / by disaster --------------------------------------------------


@dataclass
class Breakdown:
    """One county's dollars split by year or by disaster (key -> program -> dollars)."""

    summary: CountySummary
    rows: list[tuple[int | None, dict[str, float]]]  # (year or disaster number, by program), display order
    declarations_by_year: dict[int, int] = field(default_factory=dict)

    @staticmethod
    def total(by_program: dict[str, float]) -> float:
        return sum(by_program.values())


def _county_records(data: StateData, county: str, f: Filters) -> list[AidRecord]:
    key = county_key(county)
    valid = valid_area_keys(data)
    return [r for r in data.records
            if county_key(r.county) == key and record_matches(r, f) and _attributable(r, valid)]


def by_year(data: StateData, summary: CountySummary) -> Breakdown:
    years: dict[int, dict[str, float]] = defaultdict(lambda: {p: 0.0 for p in PROGRAMS})
    for r in _county_records(data, summary.county, summary.filters):
        if r.year is not None:
            years[r.year][r.program] += r.amount
    decls: dict[int, int] = defaultdict(int)
    for d in summary.declarations:
        decls[d.declaration_date.year] += 1
        years.setdefault(d.declaration_date.year, {p: 0.0 for p in PROGRAMS})
    return Breakdown(summary, sorted(years.items()), dict(decls))


def by_disaster(data: StateData, summary: CountySummary) -> Breakdown:
    """Biggest disasters first. Key None = mitigation grants not tied to a disaster (e.g. BRIC, FMA)."""
    groups: dict[int | None, dict[str, float]] = defaultdict(lambda: {p: 0.0 for p in PROGRAMS})
    for r in _county_records(data, summary.county, summary.filters):
        # one row per named event: Uri's DR-4586 and EM-3554 are one disaster to a reader
        key = canonical_number(r.disaster_number, data.state) if r.disaster_number is not None else None
        groups[key][r.program] += r.amount
    rows = sorted(groups.items(), key=lambda kv: Breakdown.total(kv[1]), reverse=True)
    return Breakdown(summary, [(k, v) for k, v in rows if Breakdown.total(v) > 0])
