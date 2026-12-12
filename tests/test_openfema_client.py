import json

import httpx
import pytest

from aid_atlas.openfema import OfflineError, OpenFemaClient, OpenFemaError
from aid_atlas.sources import AidRepository


def _paged_transport(total_rows: int, calls: list):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert request.url.host == "www.fema.gov"
        assert request.url.path == "/api/open/v2/PublicAssistanceFundedProjectsDetails"
        top = int(request.url.params["$top"])
        skip = int(request.url.params["$skip"])
        rows = [{"n": i} for i in range(skip, min(skip + top, total_rows))]
        return httpx.Response(200, json={"metadata": {}, "PublicAssistanceFundedProjectsDetails": rows})

    return httpx.MockTransport(handler)


def test_paging_and_disk_cache(tmp_path):
    calls: list = []
    http = httpx.Client(transport=_paged_transport(25, calls))
    client = OpenFemaClient(tmp_path, http=http, page_size=10)
    res = client.query("pa_projects", filter="stateAbbreviation eq 'TX'", select=["n"])
    assert [r["n"] for r in res.rows] == list(range(25))
    assert not res.from_cache and len(calls) == 3
    assert calls[0].url.params["$filter"] == "stateAbbreviation eq 'TX'"

    again = client.query("pa_projects", filter="stateAbbreviation eq 'TX'", select=["n"])
    assert again.from_cache and len(calls) == 3  # served from disk, no new request
    cached = list(tmp_path.glob("PublicAssistanceFundedProjectsDetails-v2-*.json"))
    assert len(cached) == 1 and len(json.loads(cached[0].read_text())["rows"]) == 25

    # offline mode still serves what's cached
    offline = OpenFemaClient(tmp_path, offline=True)
    assert offline.query("pa_projects", filter="stateAbbreviation eq 'TX'", select=["n"]).from_cache


def test_offline_cache_miss_raises_without_network(tmp_path):
    def boom(request):  # pragma: no cover - must never be called
        raise AssertionError("network used in offline mode")

    client = OpenFemaClient(tmp_path, offline=True, http=httpx.Client(transport=httpx.MockTransport(boom)))
    with pytest.raises(OfflineError):
        client.query("declarations", filter="state eq 'TX'")


def test_api_error_payload(tmp_path):
    def handler(request):
        return httpx.Response(200, json={"error": [{"message": "Field not found"}]})

    client = OpenFemaClient(tmp_path, http=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(OpenFemaError):
        client.query("declarations", filter="state eq 'TX'")


def test_repository_falls_back_to_sample_per_dataset(tmp_path):
    """Live declarations succeed (mock), every other dataset errors -> sample, labeled per dataset."""
    def handler(request):
        if "DisasterDeclarationsSummaries" in request.url.path:
            return httpx.Response(200, json={"DisasterDeclarationsSummaries": [{
                "femaDeclarationString": "DR-4586-TX", "disasterNumber": 4586, "state": "TX",
                "declarationType": "DR", "declarationDate": "2021-02-19T00:00:00.000Z",
                "incidentType": "Severe Ice Storm", "declarationTitle": "SEVERE WINTER STORMS",
                "designatedArea": "Travis County"}]})
        return httpx.Response(503)

    client = OpenFemaClient(tmp_path, http=httpx.Client(transport=httpx.MockTransport(handler)))
    data = AidRepository(client).load_state("TX")
    assert data.provenance["declarations"].kind == "live"
    assert data.provenance["declarations"].query_url.startswith("https://www.fema.gov/api/open/v2/")
    assert all(data.provenance[k].is_sample for k in ("housing_owners", "pa_projects", "hma_subapplications"))
    assert len(data.declarations) == 1
    assert any(r.dataset == "pa_projects" for r in data.records)
