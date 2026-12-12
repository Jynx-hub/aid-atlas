"""Pure analysis over normalized StateData: totals, rank, per-capita, declarations."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Literal

from .counties import AreaKeys
from .disasters import canonical_number
from .geo import area_name, is_tribal_area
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
    area_label: str | None = None  # official name when matched by FIPS: "Orleans Parish", "Fairfax city"
    key: str = ""  # AreaKeys key ("fips:48453" or a name key)

    @property
    def area(self) -> str:
        """Display name with the right area word: 'Travis County', 'Orleans Parish'."""
        return self.area_label or area_name(self.county, self.state)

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


def area_keys(data: StateData, population: PopulationAdapter | None = None) -> AreaKeys:
    """County keys for this state's data: FIPS-based when the population adapter has the
    state's county list, plain name keys otherwise. Cached on the StateData."""
    get_index = getattr(population, "county_index", None)
    index = get_index(data.state) if get_index else None
    cache_key = ("area_keys", id(index) if index else None)
    keys = data.cache.get(cache_key)
    if keys is None:
        keys = data.cache[cache_key] = AreaKeys(index)
    return keys


def valid_area_keys(data: StateData, keys: AreaKeys | None = None) -> set[str] | None:
    """Keys of real areas of this state: designated in its declarations, or on its official
    county list (None if neither is loaded).

    Live HMA rows can name benefiting counties in other states; restricting to known areas
    keeps rank and state totals to this state.
    """
    keys = keys or AreaKeys()
    valid = {keys.decl(d) for d in data.declarations if d.county}
    valid |= {f"fips:{fips}" for fips in keys.index.by_fips}
    return valid or None


def tribal_keys(data: StateData, keys: AreaKeys | None = None) -> set[str]:
    """Designated tribal areas: real aid recipients, but not counties, so never ranked as one."""
    keys = keys or AreaKeys()
    found = {keys.decl(d) for d in data.declarations if d.county and d.is_tribal}
    found |= {keys.record(r) for r in data.records if is_tribal_area(r.county)}
    return found


def _attributable(r: AidRecord, valid: set[str] | None, keys: AreaKeys) -> bool:
    return r.county == "Statewide" or valid is None or keys.record(r) in valid


def county_totals(records: list[AidRecord], f: Filters, valid: set[str] | None = None,
                  keys: AreaKeys | None = None) -> dict[str, float]:
    """Total aid per county key (statewide rows and non-designated names excluded)."""
    keys = keys or AreaKeys()
    totals: dict[str, float] = defaultdict(float)
    for r in records:
        if r.county != "Statewide" and _attributable(r, valid, keys) and record_matches(r, f):
            totals[keys.record(r)] += r.amount
    return dict(totals)


def county_declarations(declarations: list[Declaration], key: str, f: Filters,
                        keys: AreaKeys | None = None) -> list[Declaration]:
    keys = keys or AreaKeys()
    seen: dict[int, Declaration] = {}
    for d in sorted(declarations, key=lambda d: d.declaration_date):
        if keys.decl(d) == key and declaration_matches(d, f):
            seen.setdefault(d.disaster_number, d)
    return sorted(seen.values(), key=lambda d: d.declaration_date, reverse=True)


def known_counties(data: StateData, keys: AreaKeys | None = None) -> dict[str, str]:
    """county key -> display name ('Travis', 'Doña Ana'), across declarations and aid records."""
    keys = keys or AreaKeys()
    names: dict[str, str] = {}
    for d in data.declarations:
        if d.county:
            k = keys.decl(d)
            info = keys.info(k)
            names.setdefault(k, info.base if info else d.county)
    for r in data.records:
        if r.county and r.county != "Statewide":
            k = keys.record(r)
            info = keys.info(k)
            names.setdefault(k, info.base if info else r.county)
    return names


def find_county(data: StateData, name: str, population: PopulationAdapter | None = None) -> tuple[str, str] | None:
    """(key, display name) of a county present in the data, or None."""
    keys = area_keys(data, population)
    key = keys.query(name)
    display = known_counties(data, keys).get(key)
    return (key, display) if display else None


def _population(keys: AreaKeys, key: str, state: str, display: str,
                population: PopulationAdapter) -> int | None:
    info = keys.info(key)
    if info and info.population:
        return info.population
    fig = population.county_population(state, display)
    return fig.value if fig else None


def summarize(data: StateData, county: str, f: Filters, population: PopulationAdapter) -> CountySummary:
    keys = area_keys(data, population)
    key = keys.query(county)
    info = keys.info(key)
    display = known_counties(data, keys).get(key) or (info.base if info else county)

    valid = valid_area_keys(data, keys)
    by_program = {p: 0.0 for p in PROGRAMS}
    undated = unmatched = 0.0
    state_total = 0.0
    for r in data.records:
        mine = keys.record(r) == key
        if r.year is None and not f.disaster and mine:
            undated += r.amount
        if not record_matches(r, f):
            continue
        if not _attributable(r, valid, keys):
            unmatched += r.amount
            continue
        state_total += r.amount
        if mine:
            by_program[r.program] += r.amount

    tribal = tribal_keys(data, keys)
    totals = {k: v for k, v in county_totals(data.records, f, valid, keys).items() if k not in tribal}
    ranked = sorted((v for v in totals.values() if v > 0), reverse=True)
    mine_total = totals.get(key, 0.0)
    rank = (1 + sum(1 for v in ranked if v > mine_total)) if mine_total > 0 else None

    cpop = _population(keys, key, data.state, display, population)
    spop = population.state_population(data.state)
    return CountySummary(
        county=display,
        state=data.state,
        filters=f,
        by_program=by_program,
        declarations=county_declarations(data.declarations, key, f, keys),
        population=cpop,
        state_total=state_total,
        state_population=spop.value if spop else None,
        rank=rank,
        rank_of=len(ranked),
        population_source=spop.source if spop else None,
        provenance=dict(data.provenance),
        undated_excluded=undated,
        unmatched_excluded=unmatched,
        area_label=info.name if info else None,
        key=key,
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
    area: str = ""  # "Harris County", "Orleans Parish"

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
    keys = area_keys(data, population)
    valid = valid_area_keys(data, keys)
    tribal = tribal_keys(data, keys)
    names = known_counties(data, keys)
    totals = {k: v for k, v in county_totals(data.records, f, valid, keys).items() if k not in tribal and v > 0}
    state_total = sum(r.amount for r in data.records if record_matches(r, f) and _attributable(r, valid, keys))

    rows: list[RankRow] = []
    no_pop = small = 0
    for key, total in totals.items():
        name = names.get(key, key)
        info = keys.info(key)
        row = RankRow(name, total, _population(keys, key, data.state, name, population),
                      info.name if info else area_name(name, data.state))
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


def _county_records(data: StateData, key: str, f: Filters, population: PopulationAdapter | None) -> list[AidRecord]:
    keys = area_keys(data, population)
    valid = valid_area_keys(data, keys)
    return [r for r in data.records
            if keys.record(r) == key and record_matches(r, f) and _attributable(r, valid, keys)]


def by_year(data: StateData, summary: CountySummary, population: PopulationAdapter | None = None) -> Breakdown:
    years: dict[int, dict[str, float]] = defaultdict(lambda: {p: 0.0 for p in PROGRAMS})
    for r in _county_records(data, summary.key, summary.filters, population):
        if r.year is not None:
            years[r.year][r.program] += r.amount
    decls: dict[int, int] = defaultdict(int)
    for d in summary.declarations:
        decls[d.declaration_date.year] += 1
        years.setdefault(d.declaration_date.year, {p: 0.0 for p in PROGRAMS})
    return Breakdown(summary, sorted(years.items()), dict(decls))


def by_disaster(data: StateData, summary: CountySummary,
                population: PopulationAdapter | None = None) -> Breakdown:
    """Biggest disasters first. Key None = mitigation grants not tied to a disaster (e.g. BRIC, FMA)."""
    groups: dict[int | None, dict[str, float]] = defaultdict(lambda: {p: 0.0 for p in PROGRAMS})
    for r in _county_records(data, summary.key, summary.filters, population):
        # one row per named event: Uri's DR-4586 and EM-3554 are one disaster to a reader
        key = canonical_number(r.disaster_number, data.state) if r.disaster_number is not None else None
        groups[key][r.program] += r.amount
    rows = sorted(groups.items(), key=lambda kv: Breakdown.total(kv[1]), reverse=True)
    return Breakdown(summary, [(k, v) for k, v in rows if Breakdown.total(v) > 0])
