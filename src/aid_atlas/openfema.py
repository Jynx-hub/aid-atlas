"""OpenFEMA API client with on-disk caching.

OpenFEMA (https://www.fema.gov/about/openfema/api) is public and needs no API key.
Queries use OData parameters ($filter, $select, $orderby, $top, $skip) and return
JSON shaped as ``{"metadata": {...}, "<EntityName>": [rows...]}``.

Offline mode (AID_ATLAS_OFFLINE=1) never touches the network: it serves rows from the
local cache if present and raises ``OfflineError`` otherwise, so callers can fall back
to the bundled sample.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

BASE_URL = "https://www.fema.gov/api/open"
DATA_PAGE_URL = "https://www.fema.gov/openfema-data-page/{slug}"
DISASTER_PAGE_URL = "https://www.fema.gov/disaster/{number}"


@dataclass(frozen=True)
class Endpoint:
    entity: str
    version: str
    slug: str  # OpenFEMA dataset documentation page
    title: str

    @property
    def url(self) -> str:
        return f"{BASE_URL}/{self.version}/{self.entity}"

    @property
    def docs_url(self) -> str:
        return DATA_PAGE_URL.format(slug=self.slug)


DATASETS: dict[str, Endpoint] = {
    "declarations": Endpoint(
        "DisasterDeclarationsSummaries", "v2",
        "disaster-declarations-summaries-v2", "Disaster Declarations Summaries v2",
    ),
    "housing_owners": Endpoint(
        "HousingAssistanceOwners", "v2",
        "housing-assistance-program-data-owners-v2", "Housing Assistance Program Data - Owners v2",
    ),
    "housing_renters": Endpoint(
        "HousingAssistanceRenters", "v2",
        "housing-assistance-program-data-renters-v2", "Housing Assistance Program Data - Renters v2",
    ),
    "pa_projects": Endpoint(
        "PublicAssistanceFundedProjectsDetails", "v2",
        "public-assistance-funded-projects-details-v2", "Public Assistance Funded Projects Details v2",
    ),
    "hma_subapplications": Endpoint(
        "HmaSubapplications", "v2",
        "hma-subapplications-v2", "HMA Subapplications v2",
    ),
}


class OpenFemaError(RuntimeError):
    """The API could not be reached or returned something unusable."""


class OfflineError(OpenFemaError):
    """Offline mode is on and the query is not in the local cache."""


@dataclass(frozen=True)
class FetchResult:
    rows: list[dict[str, Any]]
    from_cache: bool
    fetched_at: str
    url: str


class OpenFemaClient:
    def __init__(
        self,
        cache_dir: Path,
        *,
        offline: bool = False,
        http: httpx.Client | None = None,
        page_size: int = 10_000,
        max_pages: int = 100,
        cache_ttl_seconds: int = 7 * 24 * 3600,
        timeout: float = 60.0,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.offline = offline
        self.page_size = page_size
        self.max_pages = max_pages
        self.cache_ttl_seconds = cache_ttl_seconds
        self._http = http
        self._timeout = timeout

    # -- public -----------------------------------------------------------------

    def query(
        self,
        dataset: str,
        *,
        filter: str,
        select: list[str] | None = None,
        orderby: str | None = None,
    ) -> FetchResult:
        endpoint = DATASETS[dataset]
        params: dict[str, str] = {"$filter": filter}
        if select:
            params["$select"] = ",".join(select)
        if orderby:
            params["$orderby"] = orderby
        url = f"{endpoint.url}?{urlencode(params)}"
        cache_file = self._cache_path(endpoint, params)

        cached = self._read_cache(cache_file)
        if cached is not None:
            fresh = time.time() - cached["saved_at"] < self.cache_ttl_seconds
            if self.offline or fresh:
                return FetchResult(cached["rows"], True, cached["fetched_at"], url)
        if self.offline:
            raise OfflineError(f"offline and not cached: {endpoint.entity}")

        try:
            rows = self._fetch_all(endpoint, params)
        except OpenFemaError:
            if cached is not None:  # stale cache beats nothing
                return FetchResult(cached["rows"], True, cached["fetched_at"], url)
            raise
        fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._write_cache(cache_file, rows, fetched_at, url)
        return FetchResult(rows, False, fetched_at, url)

    # -- internals ----------------------------------------------------------------

    def _fetch_all(self, endpoint: Endpoint, params: dict[str, str]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        client = self._http or httpx.Client(timeout=self._timeout)
        try:
            for page in range(self.max_pages):
                page_params = {**params, "$top": str(self.page_size), "$skip": str(page * self.page_size)}
                try:
                    resp = client.get(endpoint.url, params=page_params)
                except httpx.HTTPError as exc:
                    raise OpenFemaError(f"{endpoint.entity}: network error: {exc}") from exc
                if resp.status_code != 200:
                    raise OpenFemaError(f"{endpoint.entity}: HTTP {resp.status_code}")
                try:
                    payload = resp.json()
                except ValueError as exc:
                    raise OpenFemaError(f"{endpoint.entity}: non-JSON response") from exc
                if "error" in payload or endpoint.entity not in payload:
                    raise OpenFemaError(f"{endpoint.entity}: API error {payload.get('error')}")
                batch = payload[endpoint.entity]
                rows.extend(batch)
                if len(batch) < self.page_size:
                    return rows
            raise OpenFemaError(f"{endpoint.entity}: exceeded {self.max_pages} pages")
        finally:
            if self._http is None:
                client.close()

    def _cache_path(self, endpoint: Endpoint, params: dict[str, str]) -> Path:
        key = json.dumps([endpoint.entity, endpoint.version, sorted(params.items())])
        digest = hashlib.sha256(key.encode()).hexdigest()[:24]
        return self.cache_dir / f"{endpoint.entity}-{endpoint.version}-{digest}.json"

    @staticmethod
    def _read_cache(path: Path) -> dict[str, Any] | None:
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict) or "rows" not in data:
            return None
        return data

    def _write_cache(self, path: Path, rows: list[dict[str, Any]], fetched_at: str, url: str) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"saved_at": time.time(), "fetched_at": fetched_at, "url": url, "rows": rows}))
        tmp.replace(path)
