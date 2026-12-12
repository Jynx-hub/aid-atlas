"""Data sources: live OpenFEMA (with disk cache) and the bundled SAMPLE dataset.

``AidRepository`` loads a whole state at once (so it can rank counties and compute
state per-capita), trying live OpenFEMA per dataset and falling back to the bundled
sample per dataset. Every dataset carries a ``DatasetProvenance`` so the answer can
say exactly which numbers are live and which are sample.
"""

from __future__ import annotations

import json
import math
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from functools import cache
from importlib import resources
from typing import Any

from .models import WARMING_NOTE, DatasetProvenance, StateData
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

    def __init__(self, client: OpenFemaClient | None, *, reply_budget: float | None = None) -> None:
        """``client=None`` means sample-only (no live attempts at all).

        ``reply_budget`` (seconds): a chat reply waits at most this long for a state that isn't
        loaded yet. After that it gets the bundled sample (provenance note ``WARMING_NOTE``)
        while the live load keeps going in the background; the next question gets live data.
        """
        self.client = client
        self.reply_budget = reply_budget
        self._memo: dict[str, tuple[StateData, float]] = {}
        self._inflight: dict[str, Future[StateData]] = {}
        self._waited: dict[str, float] = {}  # state -> when a reply last gave up waiting on it
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="aid-atlas-load")

    @property
    def online(self) -> bool:
        return self.client is not None and not self.client.offline

    def load_state(self, state: str, *, wait: bool = False) -> StateData:
        """The state's data. ``wait=True`` blocks until the live load finishes (used by ``--warm``)."""
        state = state.upper()
        with self._lock:
            hit = self._memo.get(state)
        if hit is not None and time.time() < hit[1]:
            return hit[0]
        if wait or not self.online or not self.reply_budget:
            return self._load_and_memo(state)
        future = self.prefetch(state)
        with self._lock:  # a reply already waited a full budget just now: don't stack another wait
            recently = time.time() - self._waited.get(state, 0.0) < self.reply_budget
        try:
            return future.result(timeout=0 if recently else self.reply_budget)
        except FutureTimeout:
            with self._lock:
                self._waited[state] = time.time()
            if hit is not None:  # an expired degraded load still beats nothing
                return hit[0]
            return self._sample_state(state, WARMING_NOTE)

    def prefetch(self, state: str) -> Future[StateData]:
        """Start loading a state in the background (no-op if loaded or already loading)."""
        state = state.upper()
        with self._lock:
            hit = self._memo.get(state)
            if hit is not None and time.time() < hit[1]:
                done: Future[StateData] = Future()
                done.set_result(hit[0])
                return done
            future = self._inflight.get(state)
            if future is None:
                future = self._inflight[state] = self._pool.submit(self._load_and_memo, state)
            return future

    def _load_and_memo(self, state: str) -> StateData:
        try:
            data = self._load(state)
            expires = time.time() + self.DEGRADED_RETRY_SECONDS if self.online and data.any_sample else math.inf
            with self._lock:
                self._memo[state] = (data, expires)
            return data
        finally:
            with self._lock:
                self._inflight.pop(state, None)

    def _sample_state(self, state: str, note: str) -> StateData:
        raw = {dataset: sample_rows(dataset, state) for dataset in DATASET_ORDER}
        prov = {dataset: DatasetProvenance(dataset, "sample", note=note) for dataset in DATASET_ORDER}
        return build_state_data(state, raw, prov)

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
