# AGENTS.md: house rules for AI coding agents working on Aid Atlas

## Hard rules

1. **Work only inside this project folder** (`~/aid-atlas`). Never read, write or touch files outside it.
2. **Never run git commands at all.** The parent process commits. No `git status`, no commits, no
   pushes, no branches, no GitHub repo creation.
3. **Secrets:** never print, log or write secret values. Use env vars only. **Never create `.env`
   files.** `.env.example` holds variable names with empty values and nothing else. `.env*` is git-ignored.
4. **Tests use fake keys only** (e.g. `sk-test-FAKE-not-a-real-key`) and mocked HTTP (`httpx.MockTransport`).
5. **No reuse from other projects.** Do not read or copy code or data from other projects on this
   machine, especially any earlier FEMA project. Write fresh code.
6. **No servers that outlive the run.** Tests and `make demo` must exit on their own. Use
   `make agent-smoke` (auto-stops after 8 s) to check the agent. Don't leave `make run-agent` running.
7. **Toolchain:** `uv` at `~/.local/bin/uv` manages `.venv`. Code must run on Python 3.11+.
8. **Costs money? Ask first.** OpenFEMA is free, but LLM narration calls are metered. Never enable
   narration or call an LLM in tests or demos.

## Architecture rules

- Keep pure logic (parser, engine, analysis, sources, formatter) free of `uagents` imports.
  `src/aid_atlas/agent.py` is the only uAgents module.
- The parser stays **deterministic and rule-based**. The LLM may only write narration on top of
  computed figures. It never parses and never produces numbers.
- **Provenance is mandatory:** every number shown must trace to a `DatasetProvenance` that says
  live OpenFEMA, live-from-cache, or SAMPLE. Never present sample numbers as real.
- Sample data is regenerated only via `scripts/build_sample_data.py`. Keep it labeled illustrative.

## Commands

```bash
make venv          # create .venv with uv and install
make test          # offline pytest
make demo          # offline scripted conversation
make agent-smoke   # start the uAgent locally for 8 s, then exit
```

Run `make test` and `make demo` before declaring any change done.
