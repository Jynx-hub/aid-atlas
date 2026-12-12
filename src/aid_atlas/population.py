"""Population adapter.

``BundledPopulation`` ships a small table of 2020 Census counts (a sample: Texas plus
the counties in the bundled aid sample). Swap in a Census API adapter later by
implementing the same two methods.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib import resources
from typing import Protocol

from .geo import county_key


@dataclass(frozen=True)
class PopulationFigure:
    value: int
    source: str


class PopulationAdapter(Protocol):
    def county_population(self, state: str, county: str) -> PopulationFigure | None: ...
    def state_population(self, state: str) -> PopulationFigure | None: ...
    def states_for_county(self, county: str) -> list[str]: ...


class BundledPopulation:
    def __init__(self, data: dict | None = None) -> None:
        if data is None:
            text = resources.files("aid_atlas.data").joinpath("population_sample.json").read_text()
            data = json.loads(text)
        self.source = data["_meta"]["source"]
        self._states: dict[str, int] = {k.upper(): int(v) for k, v in data["states"].items()}
        self._counties: dict[tuple[str, str], int] = {}
        self._names: dict[str, list[str]] = {}
        for st, counties in data["counties"].items():
            for name, value in counties.items():
                self._counties[(st.upper(), county_key(name))] = int(value)
                self._names.setdefault(county_key(name), []).append(st.upper())

    def county_population(self, state: str, county: str) -> PopulationFigure | None:
        value = self._counties.get((state.upper(), county_key(county)))
        return PopulationFigure(value, self.source) if value else None

    def state_population(self, state: str) -> PopulationFigure | None:
        value = self._states.get(state.upper())
        return PopulationFigure(value, self.source) if value else None

    def states_for_county(self, county: str) -> list[str]:
        return list(self._names.get(county_key(county), []))
