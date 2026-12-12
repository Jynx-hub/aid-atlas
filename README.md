# Aid Atlas

![tag:innovationlab](https://img.shields.io/badge/innovationlab-3D8BD3)
![tag:hackathon](https://img.shields.io/badge/hackathon-5F43F1)

**A county-level FEMA aid analyst you can hire in ASI:One**, for reporters, students and
local officials. Built for **Merry Shipmas 2026**, Fetch.ai track *"Get your agent hired"* (ASI:One).

Ask it:

> How much FEMA aid has Travis County TX received since 2005, and how does it compare per person vs Texas?

It answers with:

- a **one-sentence headline**: total dollars, per person vs the state, rank among the state's counties
- a small table of dollars by program: **Individual Assistance**, **Public Assistance**, **Hazard Mitigation**
- the **number of disaster declarations** and the **latest one**, linked to its FEMA disaster page
- one **Data** line saying whether the numbers are *live OpenFEMA* or the *bundled SAMPLE*
- one **How to cite** line with the OpenFEMA dataset names (linked) and the retrieval date;
  `sources` gives the full method and the exact API queries

Then keep going. Each sender gets their own conversation memory:

> compare Harris
> just Winter Storm Uri
> by year · biggest disasters · only public assistance · all programs
> which Texas county got the most FEMA aid? · top 5 per person
> all disasters · since 2015 · what about Galveston? · sources · reset
> hi · help · what can't you do?

## Quick start

```bash
make venv        # uv creates .venv (Python 3.11+) and installs deps
make test        # pytest, fully offline
make demo        # scripted offline conversation: Travis -> compare Harris -> just Winter Storm Uri
make chat        # interactive local chat (python -m aid_atlas.cli)
make run-agent   # start the uAgent locally (no Agentverse registration); Ctrl-C to stop
make usage       # usage counts the agent recorded (no message content)
```

`make warm STATE=TX` fetches and caches live OpenFEMA data for a state, so later questions
(and offline runs) use real numbers.

## Live vs sample data

| Mode | How | What you get |
|---|---|---|
| **Online** (default) | nothing set | Live OpenFEMA queries, cached on disk in `.cache/openfema/` (git-ignored, 7-day TTL; a stale cache is used if the API is down). |
| **Offline** | `AID_ATLAS_OFFLINE=1` | No network at all. Uses whatever live data is already in the disk cache, otherwise the **bundled SAMPLE**. Tests and `make demo` run this way. |

The **bundled SAMPLE** (`src/aid_atlas/data/sample_openfema_tx.json`, built by
`scripts/build_sample_data.py`) covers **Travis and Harris counties, TX** in detail, plus a few
other Texas counties at a coarse level so rank and state per-capita can be shown. Disaster
numbers, titles and dates are real Texas declarations. **The dollar amounts are illustrative
round numbers, not real FEMA totals.** Every answer that touches sample data says so in one
italic `SAMPLE DATA` line under the headline, labels the table `Amount (sample)` (or tags just the
sample rows when live and sample are mixed), and replaces the cite line with "not citable".

Each dataset falls back to the sample on its own, so one answer can mix live and sample
numbers. The Data line says which is which.

## Data sources (OpenFEMA, public, no key)

| Program / fact | OpenFEMA dataset | Field used |
|---|---|---|
| Declarations, latest declaration | `v2/DisasterDeclarationsSummaries` | one row per designated county; counted once per `disasterNumber` |
| Individual Assistance | `v2/HousingAssistanceOwners` + `v2/HousingAssistanceRenters` | `totalApprovedIhpAmount` |
| Public Assistance | `v2/PublicAssistanceFundedProjectsDetails` | `federalShareObligated` ("Statewide" rows count toward the state only) |
| Hazard Mitigation | `v2/HmaSubapplications` | `totalObligatedAmount`, else `federalShareAmount`; pending/withdrawn/denied/not-selected rows are excluded; multi-county rows are split evenly |
| Population | Census Bureau county file `co-est2024-alldata.csv` (`CensusPopulation`; free download, no key, cached in `.cache/openfema/census/`); bundled fallback with all 254 Texas counties + every state total | `ESTIMATESBASE2020` (April 1, 2020 base) |

The endpoint names and fields were checked against the live API on 2026-12-12. The older
`HazardMitigationAssistanceProjects` dataset no longer resolves, so Hazard Mitigation uses
`HmaSubapplications`. County names differ by dataset (`Travis County`, `Travis (County)`,
`Travis`), and `geo.clean_county` normalizes them.

Caveats worth saying out loud in a story: IA here is IHP dollars only (no SBA loans).
Rank is among counties that have matching aid records. Per-capita uses the April 2020
population for every year.

**County matching uses FIPS codes.** Declarations and Public Assistance rows carry a county
FIPS code; Housing and HMA rows are matched by name against the Census county list, using the
markers each dataset uses for independent cities (`Fairfax` vs `Fairfax (County)` in Housing,
`Fairfax (city)` vs `Fairfax` in HMA). Accents, St./Saint, and Parish/Borough/Census Area
suffixes are normalized. "Statewide" projects carry the capital's county code, so they are never
assigned to a county. The Census Data API (`api.census.gov`) now requires a key, so Aid Atlas
uses the Census Bureau's static county file instead.

## Architecture

```
src/aid_atlas/
  parser.py      deterministic rule-based parser (no LLM): intent, county, state, since-year, disaster
  engine.py      AidAtlas.respond(sender, text): per-sender ConversationMemory (TTL + LRU), follow-ups
  disasters.py   named events per state ("Winter Storm Uri" -> DR-4586-TX + EM-3554-TX, Katrina, Sandy,
                 Maria, Ian, Helene, Milton, 2025 Hill Country floods), DR numbers, title search
  openfema.py    OpenFemaClient: OData paging, on-disk cache, offline mode
  sources.py     AidRepository: live per dataset, falls back to bundled sample, records provenance
  normalize.py   raw OpenFEMA rows -> Declaration / AidRecord (same code for live + sample)
  analysis.py    totals by program, rank, per-capita vs state, declarations
  formatter.py   markdown answer, provenance + source links
  population.py  PopulationAdapter: CensusPopulation (Census county file, cached) + BundledPopulation fallback
  counties.py    county FIPS matching: CountyIndex (official names + FIPS), AreaKeys (one key per county)
  narration.py   optional provider-agnostic LLM lead paragraph (OFF by default)
  profile.py     user-facing words: Agentverse description, keywords, example prompts, greeting, help, limits
  usage.py       privacy-safe usage counter (questions, distinct hashed senders, intents; no content)
  agent.py       uAgents wrapper + chat protocol (the only module importing uagents): dedupe,
                 per-sender rate limit + ordering, concurrency cap, content-free logs, usage counts
  cli.py         local chat / demo / cache warm-up / usage report
```

Everything except `agent.py` is plain Python, so it is testable offline.

### Reliability and privacy (agent)

- **Reply budget:** a question about a state that isn't cached yet waits at most 10 s. After that it
  is answered from the bundled sample with a "fetching live data in the background" note, while
  the live load finishes in a background thread; the next question gets live numbers. The agent
  also pre-warms Texas at startup.
- **Rate limit and ordering:** each sender gets up to 12 questions a minute, answered one at a time
  in order (so quick follow-ups can't race on the same memory); at most 4 lookups run at once.
  A redelivered message (same `msg_id`) is answered once.
- **Memory across restarts:** the agent saves each sender's current county and filters to
  `.state/memory.json`, keyed by a SHA-256 hash of the sender address (1-hour TTL). Never message text.
- **Usage counter:** `.state/usage.json` holds per-day counts of questions, distinct senders (salted
  hashes) and intents, nothing else. `make usage` prints a report, so real usage can be shown
  without storing what anyone asked.
- **Logs** carry only the intent, state, county and timing (`answered intent=summary state=TX
  county=Travis ms=4`). Errors log the exception type, never the message.

### Optional LLM narration (off by default)

Narration runs only when **all four** of these are set:

```bash
export AID_ATLAS_NARRATION=1
export LLM_BASE_URL=...   # any OpenAI-compatible /chat/completions base URL
export LLM_API_KEY=...
export LLM_MODEL=...      # e.g. gpt-5.4-mini
```

The LLM writes only a 2-3 sentence lead. The figures table is always the deterministic one.
Any error falls back to the plain answer. Each narrated reply is one metered LLM call.

## Registering on Agentverse / ASI:One

Local mode (`make run-agent`) runs **without** registration: it uses a public dev seed, a no-op
registration policy and an advertised endpoint of `http://127.0.0.1:8001/submit`. The uAgents
server itself binds `0.0.0.0:8001`, and the framework still sends a signed "agent active" status
ping to the Fetch.ai Almanac API at startup. That ping is free and registers nothing.
`make agent-smoke` starts the agent for 8 seconds and exits. To get hired in ASI:One:

**What's needed (Steven):**

1. **Agentverse account:** sign in at <https://agentverse.ai>.
2. **ASI:One account:** sign in at <https://asi1.ai>, to test the agent the way users will find it.
3. **`AGENT_SEED_PHRASE`:** a long random secret phrase, exported in your shell (never committed,
   never in a file in this repo). It fixes the agent's address, so keep it stable: a new seed
   means a new agent and a new listing.
4. **Mailbox:** run with `AGENT_SEED_PHRASE=... AGENT_MAILBOX=1 make run-agent`, open the
   *Agent inspector* link printed in the logs, and choose **Connect → Mailbox**. The mailbox
   lets Agentverse/ASI:One reach a laptop agent with no public endpoint.

**Then, in Agentverse:**

- Check that the agent shows the **AgentChatProtocol** manifest (published automatically in mailbox mode).
- Fill in the profile from the copy-paste block below. In mailbox mode the description and the
  user-facing readme [`docs/AGENT_PROFILE.md`](docs/AGENT_PROFILE.md) are published
  automatically (`profile.py` and `agent.py`); keywords and example prompts are sent as agent
  metadata, but paste them into the profile form too.
- Send a test message from the Agentverse chat/inspector and confirm a reply (a new chat
  session gets the greeting with example prompts).

### Agentverse profile (copy-paste)

Single source: `src/aid_atlas/profile.py`.

- **Name:** Aid Atlas
- **Description:** FEMA disaster aid for any US county, in one chat: dollars by program, per
  person vs the state, rank, biggest disasters and year-by-year, with OpenFEMA citations. For
  reporters, students and local officials.
- **Keywords:** FEMA, disaster aid, disaster relief, OpenFEMA, county, per capita, Public
  Assistance, Individual Assistance, Hazard Mitigation, hurricane, flood, Texas, journalism,
  data journalism, emergency management, government data
- **Example prompts:**
  1. How much FEMA aid has Travis County TX received since 2005, and how does it compare per person vs Texas?
  2. Which Texas county got the most FEMA aid?
  3. Kerr County TX: biggest disasters
  4. Orleans Parish LA just Hurricane Katrina
  5. Harris County TX by year, only public assistance
- **Readme:** [`docs/AGENT_PROFILE.md`](docs/AGENT_PROFILE.md) (what it does, example prompts,
  a sample answer, data sources, limits). The developer README stays here.

### Checklist for the 8-24 hour ASI:One listing delay

New agents can take **8-24 hours** to show up in ASI:One search. Register early and use the
wait well:

- [ ] Register **on day 1**, not demo day. Note the agent address in TASKS.md.
- [ ] Keep the agent **running** (or at least reconnecting to its mailbox) during the window,
      so it is seen as active.
- [ ] **Don't change** `AGENT_SEED_PHRASE`, the agent name, or the protocol during the window.
      A new address restarts the clock.
- [ ] Confirm the **chat protocol manifest** is published and the profile, README and keywords are filled in.
- [ ] Test directly by address from Agentverse chat while waiting. Search isn't needed for that.
- [ ] Run `make warm STATE=TX` on the machine that runs the agent, so first answers are live and fast.
- [ ] After 8 h, search ASI:One for "FEMA aid county" and "Aid Atlas". Re-check at 24 h.
- [ ] If it isn't listed after 24 h, recheck the mailbox connection and agent status in
      Agentverse, then ask in the hackathon support channel.
- [ ] Record a fallback demo (`make demo` + Agentverse chat) in case the listing lags on judging day.

## Configuration (env vars only; names listed in [`env.sample`](env.sample))

| Var | Purpose |
|---|---|
| `AID_ATLAS_OFFLINE` | `1` = no network (cache, then sample) |
| `AID_ATLAS_CACHE_DIR` | override the cache dir (default `.cache/openfema`) |
| `AGENT_SEED_PHRASE` | secret seed for the registered agent (unset = local dev seed) |
| `AGENT_MAILBOX` | `1` = connect to Agentverse via mailbox (requires the seed) |
| `AGENT_PORT` | agent HTTP port (default 8001) |
| `AID_ATLAS_NARRATION`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | optional narration |
| `AID_ATLAS_STATE_DIR` | agent memory + usage counts (default `.state/`, git-ignored; no message text) |
| `AID_ATLAS_REPLY_BUDGET_SECONDS` | max wait for a state's live data before answering from the sample with a "fetching live data" note (default 10; `0` = always wait) |
| `AID_ATLAS_RATE_PER_MINUTE` | per-sender message limit in the agent (default 12) |
| `AID_ATLAS_MAX_CONCURRENT` | lookups running at once in the agent (default 4) |
| `AID_ATLAS_PREWARM` | states fetched in the background at agent startup (default `TX`; empty = none) |

There is no `.env` loading on purpose. Export the variables in your shell or your process manager.
`env.sample` lists every variable name with an empty value; it never holds real values.

## Prior work

The author previously built a separate project, **FEMA Money Atlas**. **No code and no data
from FEMA Money Atlas were reused in Aid Atlas.** Everything here was written fresh for
this hackathon.

**Reused from prior work (the only item):** the general idea of county-level FEMA aid
analysis, together with the author's domain knowledge of FEMA programs and OpenFEMA.
