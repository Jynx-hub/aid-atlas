import json

import httpx

from aid_atlas.config import Settings
from aid_atlas.engine import AidAtlas
from aid_atlas.narration import Narrator
from aid_atlas.population import BundledPopulation

from .conftest import TRAVIS_Q

FAKE_KEY = "sk-test-FAKE-not-a-real-key"
ENV_ON = {"AID_ATLAS_NARRATION": "1", "LLM_BASE_URL": "https://llm.invalid/v1",
          "LLM_API_KEY": FAKE_KEY, "LLM_MODEL": "test-model"}


def test_narration_off_by_default():
    assert not Settings.from_env({}).narration_ready
    # keys alone are not enough: it must be switched on explicitly
    env = {k: v for k, v in ENV_ON.items() if k != "AID_ATLAS_NARRATION"}
    assert not Settings.from_env(env).narration_ready
    assert Settings.from_env(ENV_ON).narration_ready


def test_settings_repr_hides_key():
    assert FAKE_KEY not in repr(Settings.from_env(ENV_ON))


def test_narrator_openai_compatible_call_with_mock():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["Authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "Travis got $133.2M."}}]})

    n = Narrator(Settings.from_env(ENV_ON), http=httpx.Client(transport=httpx.MockTransport(handler)))
    assert n.narrate("facts") == "Travis got $133.2M."
    assert seen["url"] == "https://llm.invalid/v1/chat/completions"
    assert seen["auth"] == f"Bearer {FAKE_KEY}"
    assert seen["body"]["model"] == "test-model" and "temperature" not in seen["body"]


def test_narration_failure_falls_back_to_deterministic(offline_repo):
    def handler(request):
        return httpx.Response(500)

    narrator = Narrator(Settings.from_env(ENV_ON), http=httpx.Client(transport=httpx.MockTransport(handler)))
    atlas = AidAtlas(offline_repo, BundledPopulation(), narrator=narrator)
    out = atlas.respond("u", TRAVIS_Q)
    assert out.startswith("### Travis County, TX")


def test_narration_prepends_lead(offline_repo):
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": "Lead paragraph."}}]})

    narrator = Narrator(Settings.from_env(ENV_ON), http=httpx.Client(transport=httpx.MockTransport(handler)))
    out = AidAtlas(offline_repo, BundledPopulation(), narrator=narrator).respond("u", TRAVIS_Q)
    assert out.startswith("_Summary (LLM-written from the figures below):_ Lead paragraph.")
    assert "| **Total** |" in out  # deterministic table still present
