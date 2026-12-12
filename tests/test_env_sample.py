"""env.sample: every variable the code reads is listed, with no values (B-10)."""

import re

from aid_atlas.config import PROJECT_ROOT


def test_env_sample_lists_every_variable_with_empty_values():
    sample = (PROJECT_ROOT / "env.sample").read_text()
    entries = dict(line.split("=", 1) for line in sample.splitlines() if line and not line.startswith("#"))
    assert all(value == "" for value in entries.values()), "env.sample must hold names only"
    used = set()
    for path in (PROJECT_ROOT / "src" / "aid_atlas").glob("*.py"):
        used |= set(re.findall(r'"((?:AID_ATLAS|LLM|AGENT)_[A-Z_]+)"', path.read_text()))
    assert used and used <= set(entries), f"missing from env.sample: {sorted(used - set(entries))}"


def test_no_dotenv_files_in_the_repo():
    assert not list(PROJECT_ROOT.glob(".env*"))
