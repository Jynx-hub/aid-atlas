"""Runtime settings, read from environment variables only.

Secret values (LLM_API_KEY, AGENT_SEED_PHRASE) are never logged or printed; the
``Settings`` repr hides them.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_DIR = PROJECT_ROOT / ".cache" / "openfema"
DEFAULT_SINCE_YEAR = 2005

_TRUTHY = {"1", "true", "yes", "on"}


def _flag(env: Mapping[str, str], name: str) -> bool:
    return env.get(name, "").strip().lower() in _TRUTHY


@dataclass(frozen=True)
class Settings:
    offline: bool = False
    cache_dir: Path = DEFAULT_CACHE_DIR
    narration_enabled: bool = False
    llm_base_url: str = ""
    llm_model: str = ""
    llm_api_key: str = field(default="", repr=False)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        cache_dir = env.get("AID_ATLAS_CACHE_DIR", "").strip()
        return cls(
            offline=_flag(env, "AID_ATLAS_OFFLINE"),
            cache_dir=Path(cache_dir) if cache_dir else DEFAULT_CACHE_DIR,
            narration_enabled=_flag(env, "AID_ATLAS_NARRATION"),
            llm_base_url=env.get("LLM_BASE_URL", "").strip(),
            llm_model=env.get("LLM_MODEL", "").strip(),
            llm_api_key=env.get("LLM_API_KEY", "").strip(),
        )

    @property
    def census_cache_dir(self) -> Path:
        """Census population file cache (inside the git-ignored cache dir)."""
        return self.cache_dir / "census"

    @property
    def narration_ready(self) -> bool:
        """Narration runs only when explicitly enabled AND fully configured."""
        return bool(
            self.narration_enabled
            and self.llm_base_url
            and self.llm_model
            and self.llm_api_key
        )
