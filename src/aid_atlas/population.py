"""Population adapters (all behind ``PopulationAdapter``).

``CensusPopulation`` reads the Census Bureau's county population file
(``co-est2024-alldata.csv``: every county and state, with FIPS codes), a free public download
that needs no key or sign-in. It is fetched once (1.8 MB), cached on disk in a git-ignored
directory, and used for every state. Its ``ESTIMATESBASE2020`` column is the April 1, 2020
population base built from the 2020 Census.

``BundledPopulation`` is the offline fallback: the same figures for every Texas county and every
state total, bundled as JSON by ``scripts/build_population_table.py``.

(The Census Data API, api.census.gov, started requiring a key, so it is not used.)
"""

from __future__ import annotations

import csv
import io
import json
import logging
import threading
import time
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Protocol

import httpx

from .counties import CountyIndex, CountyInfo
from .geo import STATE_BY_FIPS, county_key

log = logging.getLogger(__name__)

CENSUS_FILE_URL = ("https://www2.census.gov/programs-surveys/popest/datasets/2020-2024/counties/totals/"
                   "co-est2024-alldata.csv")
CENSUS_FIELD = "ESTIMATESBASE2020"
CENSUS_SOURCE = "Census Bureau, April 2020 population base"


@dataclass(frozen=True)
class PopulationFigure:
    value: int
    source: str


class PopulationAdapter(Protocol):
    def county_population(self, state: str, county: str) -> PopulationFigure | None: ...
    def state_population(self, state: str) -> PopulationFigure | None: ...
    def states_for_county(self, county: str) -> list[str]: ...


def parse_census_csv(text: str) -> tuple[dict[str, int], dict[str, list[CountyInfo]]]:
    """co-est20XX-alldata.csv -> ({state: population}, {state: [CountyInfo...]})."""
    states: dict[str, int] = {}
    counties: dict[str, list[CountyInfo]] = {}
    for row in csv.DictReader(io.StringIO(text)):
        st = STATE_BY_FIPS.get(str(row.get("STATE", "")).zfill(2))
        try:
            value = int(row[CENSUS_FIELD])
        except (KeyError, TypeError, ValueError):
            continue
        if st is None:
            continue
        if row.get("SUMLEV") == "040":
            states[st] = value
        elif row.get("SUMLEV") == "050":
            fips = str(row["STATE"]).zfill(2) + str(row["COUNTY"]).zfill(3)
            counties.setdefault(st, []).append(CountyInfo(fips, row["CTYNAME"].strip(), value))
    return states, counties


class _Table:
    """State totals + county lists, with name and FIPS lookups."""

    def __init__(self, source: str, states: dict[str, int], counties: dict[str, list[CountyInfo]]) -> None:
        self.source = source
        self.states = {k.upper(): v for k, v in states.items()}
        self.indexes = {st.upper(): CountyIndex(rows) for st, rows in counties.items()}
        self.names: dict[str, list[str]] = {}
        for st, idx in self.indexes.items():
            for info in idx.by_fips.values():
                for key in {county_key(info.name), county_key(info.base)}:
                    self.names.setdefault(key, [])
                    if st not in self.names[key]:
                        self.names[key].append(st)

    def county(self, state: str, county: str) -> PopulationFigure | None:
        idx = self.indexes.get(state.upper())
        info = idx.match(county) if idx else None
        return PopulationFigure(info.population, self.source) if info and info.population else None

    def state(self, state: str) -> PopulationFigure | None:
        value = self.states.get(state.upper())
        return PopulationFigure(value, self.source) if value else None


class BundledPopulation:
    """Offline table: every Texas county and every state total (built from the Census file)."""

    def __init__(self, data: dict | None = None) -> None:
        if data is None:
            data = json.loads(resources.files("aid_atlas.data").joinpath("population_2020.json").read_text())
        self.source = data["_meta"]["source"]
        counties = {st: [CountyInfo(fips, name, int(pop)) for fips, (name, pop) in rows.items()]
                    for st, rows in data["counties"].items()}
        self._table = _Table(self.source, data["states"], counties)

    def county_population(self, state: str, county: str) -> PopulationFigure | None:
        return self._table.county(state, county)

    def state_population(self, state: str) -> PopulationFigure | None:
        return self._table.state(state)

    def states_for_county(self, county: str) -> list[str]:
        return list(self._table.names.get(county_key(county), []))

    def county_index(self, state: str) -> CountyIndex:
        return self._table.indexes.get(state.upper(), CountyIndex([]))


class CensusPopulation:
    """All states from the Census county file (downloaded once, cached); bundled table as fallback."""

    RETRY_SECONDS = 600  # after a failed download, use the fallback for this long before retrying

    def __init__(self, cache_dir: Path, *, offline: bool = False, http: httpx.Client | None = None,
                 fallback: BundledPopulation | None = None, timeout: float = 20.0) -> None:
        self.cache_file = Path(cache_dir) / "co-est2024-alldata.csv"
        self.offline = offline
        self.fallback = fallback or BundledPopulation()
        self._http = http
        self._timeout = timeout
        self._table: _Table | None = None
        self._failed_at: float | None = None
        self._lock = threading.Lock()

    # -- PopulationAdapter -----------------------------------------------------------

    def county_population(self, state: str, county: str) -> PopulationFigure | None:
        table = self._load()
        hit = table.county(state, county) if table else None
        return hit or self.fallback.county_population(state, county)

    def state_population(self, state: str) -> PopulationFigure | None:
        table = self._load()
        hit = table.state(state) if table else None
        return hit or self.fallback.state_population(state)

    def states_for_county(self, county: str) -> list[str]:
        table = self._load()
        if table:
            return list(table.names.get(county_key(county), []))
        return self.fallback.states_for_county(county)

    def county_index(self, state: str) -> CountyIndex:
        table = self._load()
        idx = table.indexes.get(state.upper()) if table else None
        return idx if idx else self.fallback.county_index(state)

    # -- loading -------------------------------------------------------------------------

    def _load(self) -> _Table | None:
        if self._table is not None:
            return self._table
        with self._lock:
            if self._table is not None:
                return self._table
            text = self._read_cache()
            if text is None and not self.offline:
                if self._failed_at and time.time() - self._failed_at < self.RETRY_SECONDS:
                    return None
                text = self._download()
            if text is None:
                return None
            states, counties = parse_census_csv(text)
            if not counties:
                return None
            self._table = _Table(CENSUS_SOURCE, states, counties)
            return self._table

    def _read_cache(self) -> str | None:
        try:
            return self.cache_file.read_text(encoding="latin-1")
        except OSError:
            return None

    def _download(self) -> str | None:
        client = self._http or httpx.Client(timeout=self._timeout, follow_redirects=False)
        try:
            resp = client.get(CENSUS_FILE_URL)
            if resp.status_code != 200 or CENSUS_FIELD.encode() not in resp.content[:2000]:
                raise httpx.HTTPError(f"HTTP {resp.status_code}")
            text = resp.content.decode("latin-1")
        except httpx.HTTPError as exc:
            log.warning("census population download failed (%s); using the bundled table", type(exc).__name__)
            self._failed_at = time.time()
            return None
        finally:
            if self._http is None:
                client.close()
        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_file.with_suffix(".tmp")
        tmp.write_text(text, encoding="latin-1")
        tmp.replace(self.cache_file)
        return text
