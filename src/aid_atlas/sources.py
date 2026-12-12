"""Data sources: live OpenFEMA (with disk cache) and the bundled SAMPLE dataset.

``AidRepository`` loads a whole state at once (so it can rank counties and compute
state per-capita), trying live OpenFEMA per dataset and falling back to the bundled
sample per dataset. Every dataset carries a ``DatasetProvenance`` so the answer can
say exactly which numbers are live and which are sample.
"""

from __future__ import annotations

import json
import math
import time
from functools import cache
from importlib import resources
from typing import Any

from .models import DatasetProvenance, StateData
from .normalize import declarations_from_rows, disaster_years, hma_records, housing_records, pa_records
from .openfema import OpenFemaClient, OpenFemaError

DECLARATIONS_SINCE = "2000-01-01T00:00:00.000Z"

# (dataset key, filter template, selected fields)
LIVE_QUERIES: dict[str, tuple[str, list[str]]] = {
    "declarations": (
        "state eq '{st}' and declarationDate ge '" + DECLARATIONS_SINCE + "'",
        ["femaDeclarationString", "disasterNumber", "state", "declarationType", "declarationDate",
         "incidentType", "declarationTitle", "designatedArea", "fipsStateCode", "fipsCountyCode"],
    ),
    "housing_owners": ("state eq '{st}'", ["disasterNumber", "state", "county", "totalApprovedIhpAmount"]),
    "housing_renters": ("state eq '{st}'", ["disasterNumber", "state", "county", "totalApprovedIhpAmount"]),
    "pa_projects": (
        "stateAbbreviation eq '{st}'",
        ["disasterNumber", "declarationDate", "county", "countyCode", "stateNumberCode", "stateAbbreviation",
         "federalShareObligated"],
    ),
    "hma_subapplications": (
        "subapplicantStateAbbreviation eq '{st}'",
        ["program", "fiscalYear", "benefitingCounties", "disasterNumber", "status",
         "totalObligatedAmount", "federalShareAmount", "subapplicantStateAbbreviation"],
    ),
}
DATASET_ORDER = list(LIVE_QUERIES)


@cache
def load_sample() -> dict[str, Any]:
    text = resources.files("aid_atlas.data").joinpath("sample_openfema_tx.json").read_text()
    return json.loads(text)


def sample_rows(dataset: str, state: str) -> list[dict[str, Any]]:
    data = load_sample()
    state = state.upper()
    rows = data.get("datasets", {}).get(dataset, [])
    keys = ("state", "stateAbbreviation", "subapplicantStateAbbreviation")
    return [r for r in rows if any(str(r.get(k, "")).upper() == state for k in keys)]


def build_state_data(state: str, raw: dict[str, list[dict[str, Any]]],
                     provenance: dict[str, DatasetProvenance]) -> StateData:
    """Pure: raw rows per dataset -> normalized StateData."""
    declarations = declarations_from_rows(raw.get("declarations", []))
    years = disaster_years(declarations)
    records = (
        housing_records(raw.get("housing_owners", []), "housing_owners", years)
        + housing_records(raw.get("housing_renters", []), "housing_renters", years)
        + pa_records(raw.get("pa_projects", []), "pa_projects", years)
        + hma_records(raw.get("hma_subapplications", []), "hma_subapplications", years)
    )
    return StateData(state=state.upper(), declarations=declarations, records=records, provenance=provenance)


class AidRepository:
    # An online load that fell back to the sample is retried after this long, so one
    # OpenFEMA blip doesn't pin a long-running agent to sample numbers until restart.
    DEGRADED_RETRY_SECONDS = 300

    def __init__(self, client: OpenFemaClient | None) -> None:
        """``client=None`` means sample-only (no live attempts at all)."""
        self.client = client
        self._memo: dict[str, tuple[StateData, float]] = {}

    def load_state(self, state: str) -> StateData:
        state = state.upper()
        hit = self._memo.get(state)
        if hit is None or time.time() >= hit[1]:
            data = self._load(state)
            online = self.client is not None and not self.client.offline
            expires = time.time() + self.DEGRADED_RETRY_SECONDS if online and data.any_sample else math.inf
            hit = self._memo[state] = (data, expires)
        return hit[0]

    def _load(self, state: str) -> StateData:
        raw: dict[str, list[dict[str, Any]]] = {}
        prov: dict[str, DatasetProvenance] = {}
        for dataset in DATASET_ORDER:
            rows, p = self._load_dataset(dataset, state)
            raw[dataset] = rows
            prov[dataset] = p
        return build_state_data(state, raw, prov)

    def _load_dataset(self, dataset: str, state: str) -> tuple[list[dict[str, Any]], DatasetProvenance]:
        note = "sample-only mode"
        if self.client is not None:
            template, select = LIVE_QUERIES[dataset]
            try:
                res = self.client.query(dataset, filter=template.format(st=state), select=select)
                kind = "live-cache" if res.from_cache else "live"
                return res.rows, DatasetProvenance(dataset, kind, res.fetched_at, res.url)
            except OpenFemaError as exc:
                note = str(exc)
        return sample_rows(dataset, state), DatasetProvenance(dataset, "sample", note=note)
