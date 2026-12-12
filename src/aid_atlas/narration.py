"""Optional, provider-agnostic LLM narration. OFF by default.

Enabled only when AID_ATLAS_NARRATION=1 AND LLM_BASE_URL, LLM_API_KEY and LLM_MODEL
are all set. It speaks the OpenAI-compatible ``POST {base}/chat/completions`` shape
that most providers and local servers accept. The LLM only writes a short lead
paragraph from the deterministic answer; the numbers table is always shown as computed.
Any failure falls back silently to the deterministic answer. The API key is sent only
in the Authorization header and is never logged.
"""

from __future__ import annotations

import logging

import httpx

from .config import Settings

log = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You write a 2-3 sentence plain-English lead for a reporter, based ONLY on the FEMA aid "
    "facts provided. Use only numbers that appear in the facts, do not invent or round "
    "differently, and if the facts say SAMPLE data, say the figures are illustrative."
)


class Narrator:
    def __init__(self, settings: Settings, http: httpx.Client | None = None, timeout: float = 30.0) -> None:
        self._settings = settings
        self._http = http
        self._timeout = timeout

    @property
    def enabled(self) -> bool:
        return self._settings.narration_ready

    def narrate(self, facts_markdown: str) -> str | None:
        if not self.enabled:
            return None
        s = self._settings
        url = s.llm_base_url.rstrip("/") + "/chat/completions"
        body = {
            "model": s.llm_model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": facts_markdown},
            ],
        }
        headers = {"Authorization": f"Bearer {s.llm_api_key}"}
        client = self._http or httpx.Client(timeout=self._timeout)
        try:
            resp = client.post(url, json=body, headers=headers)
            resp.raise_for_status()
            text = resp.json()["choices"][0]["message"]["content"]
            return text.strip() or None
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            log.warning("narration skipped: %s", type(exc).__name__)
            return None
        finally:
            if self._http is None:
                client.close()
