from __future__ import annotations

import pytest

from aid_atlas.engine import AidAtlas
from aid_atlas.openfema import OpenFemaClient
from aid_atlas.population import BundledPopulation
from aid_atlas.sources import AidRepository


@pytest.fixture(autouse=True)
def _offline_env(monkeypatch, tmp_path):
    """Every test runs offline with an empty, throwaway cache and no LLM config."""
    monkeypatch.setenv("AID_ATLAS_OFFLINE", "1")
    monkeypatch.setenv("AID_ATLAS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("AID_ATLAS_STATE_DIR", str(tmp_path / "state"))
    for var in ("AID_ATLAS_NARRATION", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL",
                "AGENT_SEED_PHRASE", "AGENT_MAILBOX"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def offline_repo(tmp_path) -> AidRepository:
    return AidRepository(OpenFemaClient(tmp_path / "cache", offline=True))


@pytest.fixture
def atlas(offline_repo) -> AidAtlas:
    return AidAtlas(offline_repo, BundledPopulation())


TRAVIS_Q = "How much FEMA aid has Travis County TX received since 2005, and how does it compare per person vs Texas?"
