# TASKS: Merry Shipmas 2026 hackathon week (7 days)

Track: Fetch.ai "Get your agent hired" (ASI:One). Status as of day 0: local MVP works offline
(parser, memory, analysis, sample data, chat-protocol wrapper, tests, demo).

## Day 1: Get listed (start the 8-24 h clock)
- [ ] Steven: sign in at agentverse.ai and asi1.ai.
- [ ] Generate a long random `AGENT_SEED_PHRASE`; store it in a password manager; export it in the shell only.
- [ ] `AGENT_MAILBOX=1 make run-agent` → inspector link → Connect → Mailbox.
- [ ] Fill in the Agentverse profile (name, description, keywords, avatar); confirm the AgentChatProtocol manifest.
      Text is ready to paste: README › "Agentverse profile (copy-paste)"; the published readme is `docs/AGENT_PROFILE.md`.
- [ ] Record the agent address here: `agent1...`
- [ ] Message it from Agentverse chat; confirm the reply and follow-up memory.

## Day 2: Real data
- [ ] `make warm STATE=TX` on the agent host; time it; check per-dataset provenance says live.
- [ ] Spot-check Travis/Harris totals against OpenFEMA's own dashboards; write findings in README caveats.
- [ ] Check HmaSubapplications status values seen live; adjust the excluded-status list if needed.
- [x] Add a progress log and a per-request timeout budget so a cold cache doesn't stall a chat reply
      (answer from sample with a "fetching live data" note, finish warming in the background).
      (`make warm` prints per-dataset provenance; agent logs intent/state/county/ms per answer.)

## Day 3: Coverage
- [x] Census population adapter (all counties, all states) behind `PopulationAdapter`; keep the bundled table as fallback.
- [ ] Cross-state comparisons ("compare Orleans Parish, LA").
- [x] More named disasters (Katrina, Sandy, Maria, Ian, Helene, Milton, 2025 Hill Country floods DR-4879).
- [x] County FIPS matching to remove name-matching edge cases (St./Saint, Doña Ana, independent cities).

## Day 4: Answer quality
- [x] Year-by-year breakdown ("by year"), top disasters for a county ("biggest disasters").
- [ ] Inflation-adjusted option (CPI) clearly labeled.
- [x] Short "how to cite" line for reporters (dataset, retrieval date, query URL).
- [ ] Optional narration: test against a cheap OpenAI-compatible model (ask Steven before any paid call).

## Day 5: Hardening
- [x] Rate limiting / concurrency guard in the agent; per-sender memory persistence (agent storage) across restarts.
- [x] Privacy-safe usage counter (questions, distinct hashed senders, intents; no content) + `make usage` report.
- [ ] Parser fuzz tests from real phrasing (ask 3 friends for 20 questions each).
      Fuzz harness + 52-phrase corpus done (`tests/test_parser_fuzz.py`); still needs the real questions from people.
- [x] Logging that never includes message content beyond county/intent.

## Day 6: Demo assets
- [ ] 2-minute video: ASI:One search → hire Aid Atlas → Travis question → compare Harris → just Uri.
- [ ] Screenshots of the live answer (with live provenance) for the submission.
- [ ] Fallback: `make demo` recording in case of listing lag.

## Day 7: Submit
- [ ] Final README pass (badges, agent address, example chats, limitations).
- [ ] Confirm ASI:One listing is searchable; submit the form with agent address + repo + video.

## Known limitations (be upfront with judges)
- Bundled sample dollar amounts are illustrative. Real numbers need live mode.
- IA = IHP only; rank is among counties with matching records; per-capita uses the April 2020 population base.
- First live query for a big state downloads statewide datasets (minutes); cached for 7 days afterwards.
