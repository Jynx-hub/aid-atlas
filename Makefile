UV      ?= $(HOME)/.local/bin/uv
PY      := .venv/bin/python
STATE   ?= TX

.PHONY: venv test demo chat run-agent agent-smoke warm usage sample-data population-data clean

venv: .venv/.installed

.venv/.installed: pyproject.toml
	@test -x $(PY) || $(UV) venv --python 3.11 .venv
	$(UV) pip install --python $(PY) -e ".[dev]"
	@touch $@

## Offline test suite (no network, throwaway cache, fake keys only)
test: venv
	AID_ATLAS_OFFLINE=1 $(PY) -m pytest

## Scripted offline conversation: Travis -> compare Harris -> just Winter Storm Uri
demo: venv
	AID_ATLAS_OFFLINE=1 $(PY) -m aid_atlas.cli --demo

## Interactive local chat
chat: venv
	$(PY) -m aid_atlas.cli

## Start the uAgent locally (no Agentverse registration). Ctrl-C to stop.
## For Agentverse: export AGENT_SEED_PHRASE=... AGENT_MAILBOX=1 first (see README).
run-agent: venv
	$(PY) -m aid_atlas.agent

## Start the local agent for 8 seconds, then exit (CI-style smoke check)
agent-smoke: venv
	AID_ATLAS_OFFLINE=1 AID_ATLAS_RUN_SECONDS=8 $(PY) -m aid_atlas.agent

## Fetch + cache live OpenFEMA data for a state (free public API; can take minutes)
warm: venv
	$(PY) -m aid_atlas.cli --warm $(STATE)

## Usage counts recorded by the agent: questions, distinct senders, intents (no message content)
usage: venv
	$(PY) -m aid_atlas.cli --usage

## Rebuild the bundled illustrative sample dataset
sample-data: venv
	$(PY) scripts/build_sample_data.py

## Rebuild the bundled population fallback from the Census county file (free download, no key)
population-data: venv
	$(PY) scripts/build_population_table.py

clean:
	rm -rf .pytest_cache build dist src/*.egg-info
	find . -name __pycache__ -type d -not -path "./.venv/*" -exec rm -rf {} +
