# Changelog

Progress log for the Merry Shipmas 2026 build week. One entry per shipped item, newest first.

**Declared starting point (prior work, not part of this week's progress):**

- `d68449e` *Initial scaffold* (2026-12-12): the whole local MVP already existed at this commit:
  rule-based parser, per-sender memory, 5-dataset OpenFEMA client with disk cache, the bundled
  illustrative sample, analysis (program totals, rank, per-capita, declarations), the markdown
  formatter with provenance, the uAgents chat-protocol wrapper, the CLI demo, and 38 tests.
- `ad5e4b5` review bug fixes B-01..B-09, and `bbcae80` the independent review (`docs/REVIEW.md`).
- The idea of county-level FEMA aid analysis and the author's domain knowledge come from an earlier,
  separate project (*FEMA Money Atlas*). No code or data from it is reused here.

Everything below was built after that starting point.

## 2026-12-12

### env.sample (review bug B-10)
- `env.sample` lists every environment variable the code reads, with empty values only (named
  so because `.env*` files are git-ignored and blocked in this environment). README and AGENTS.md
  point to it; the `.env.example` exception was removed from `.gitignore`. A test keeps the list
  in sync with the code and checks no `.env*` file exists.

### Hardening: reply budget, rate limit, persistent memory, usage counter, quiet logs, fuzz tests
- **Reply time budget:** a question about a state that isn't cached waits at most 10 s
  (`AID_ATLAS_REPLY_BUDGET_SECONDS`), then answers from the sample with a clear "fetching live
  OpenFEMA data in the background, ask again in a minute" note while the live load finishes in
  a background thread. Follow-ups don't stack another wait. The agent pre-warms Texas at startup.
  `--warm` still blocks until done.
- **Rate limit + concurrency guard** (`SenderGuard`): 12 questions per sender per minute, one
  sender's messages answered in order (fixes the get/put race on memory the review noted), max 4
  lookups at once. Over the limit, the sender gets a polite "wait N seconds" reply.
- **Per-sender memory survives restarts** (agent only): `.state/memory.json`, keyed by a SHA-256
  hash of the sender address, storing only county/state/comparison/year/disaster/program.
- **Usage counter** (`usage.py`, `make usage`): per-day questions, distinct senders (salted
  hashes) and intents. No message text, counties or addresses are stored. Counts only agent
  traffic, not the CLI or demo.
- **Logging:** one line per answer with intent, state, county and ms; errors log the exception
  type only. A test checks that message text never reaches the logs.
- **Parser fuzz tests:** a 52-phrase corpus of realistic questions with expected intents,
  10 mutations each (case, spacing, emoji, typos, dropped letters, long padding) and 300 random
  junk inputs through the full engine. It caught one bug, fixed here: *what about the 2021
  freeze?* was read as a county named "Freeze".
- Fixed: an empty `ConversationMemory` passed to `AidAtlas` was silently replaced (it is falsy
  because it has `__len__`).
- Tests: `tests/test_hardening.py`, `tests/test_parser_fuzz.py`.

### Findability and trust: Agentverse profile, greeting, limitations
- **Agentverse profile text** in one place (`profile.py`): display name, a user-facing
  description, 16 keywords and 5 example prompts. The agent now publishes that description,
  sends keywords/example prompts as metadata, and publishes **`docs/AGENT_PROFILE.md`** as its
  readme: a page written for ASI:One users (what it does, prompts, a real answer, sources,
  limits) instead of the developer README. The README has a copy-paste block for the profile
  form. (Registering and filling in the form itself still needs Steven's Agentverse sign-in.)
- **Greeting:** a new chat session (or *hi*, *who are you?*) gets a short intro with the 5
  example prompts; *thanks* gets a short reply instead of "Which county?".
- **Limitations reply:** *what can't you do?* / *limitations* / *is this accurate?* explains the
  limits in plain words (counties only, which programs, no SBA/NFIP/CDBG-DR, no inflation
  adjustment, time filters, sample mode, no eligibility advice with the FEMA helpline, privacy).
- **Help** rewritten around everything the agent now understands.
- Tests: `tests/test_profile_and_greeting.py` (also checks every example prompt gets a real answer
  and that the profile doc and README list the same prompts).

### Per-person for every county (Census adapter) and FIPS county matching
- **`CensusPopulation`** (behind `PopulationAdapter`): reads the Census Bureau's county population
  file `co-est2024-alldata.csv` (free public download, no key; 1.8 MB, fetched once and cached in
  the git-ignored `.cache/openfema/census/`). Column `ESTIMATESBASE2020`, the April 1, 2020 base
  built from the 2020 Census. Covers every county in all 50 states + DC. If the download fails it
  falls back to the bundled table and retries after 10 minutes. Offline mode never downloads.
  (Planned on the Census Data API, but `api.census.gov` now redirects keyless requests to a
  "missing key" page, so the static file is used instead.)
- **Bundled fallback** regenerated from that file (`scripts/build_population_table.py`):
  **all 254 Texas counties** (was 12) and every state total. Real Census figures, not sample.
  Kerr County (2025 floods) now gets a per-person figure offline too.
- **FIPS matching** (`counties.py`): declaration and Public Assistance rows carry county FIPS
  codes (the live queries now select them); Housing and HMA rows are matched by name against the
  Census county list, using each dataset's own markers for independent cities (seen live:
  Housing writes `Fairfax` for the city and `Fairfax (County)`, HMA writes `Fairfax (city)` and
  `Fairfax`, PA writes `Fairfax, City of`). Fairfax city and Fairfax County, St. Louis city and
  St. Louis County are now separate. Official names give the area word (`Orleans Parish`).
- Fixed on the way (found in a live check): "Statewide" Public Assistance rows carry the capital's
  county code, so with FIPS keys they briefly counted for Travis County ($15B). Rows that aren't a
  county never get a county key now; Travis is back to $286.1M live, rank #10 of 254.
- Tests: `tests/test_population_and_fips.py`.

### More named disasters, across states
- New: **Hurricane Katrina** (LA, MS, AL, FL, plus the evacuation emergencies in 43 other states
  incl. Texas EM-3216), **Hurricane Sandy** (13 states + DC), **Hurricane Maria** 2017 (PR, USVI),
  **Hurricane Ian** (FL incl. the Seminole Tribe declaration, SC, NC), **Hurricane Helene** (9
  states), **Hurricane Milton** (FL), and the **2025 Texas Hill Country floods** (DR-4879-TX;
  *Kerr County floods* works too).
- Every number was checked against OpenFEMA `FemaWebDisasterDeclarations` on 2026-12-12 (a
  handful of free GETs), including the 14 Texas numbers that were already in the table.
- The table is now per state, so "Katrina" means DR-1603 in Louisiana and EM-3216 in Texas.
  Asking for an event in a state where it wasn't declared says where it was declared.
- Labels show proper IDs even before declarations load (`EM-3216-TX`, not `#3216-TX`).
- U.S. Virgin Islands added to the state list.
- Tests: `tests/test_named_disasters.py`.

### Rankings, "by year", "biggest disasters" and program filters
- **Real statewide ranking** (`analysis.rank_counties`): *which Texas county got the most FEMA aid?*,
  *top 10 per person since 2015*, *which county got the least public assistance per capita?*.
  Top/bottom N (default 5, max 25), by total or per person. Tribal areas are not ranked; per-person
  rankings leave out counties under 10,000 residents or with no population figure, and say so.
  A ranking reuses the conversation's year/disaster/program filters and remembers the state, so
  *top 5 per person* works as a follow-up.
- **By year** (*Travis County TX by year*, or *by year* as a follow-up): a year table by program
  with declaration counts, headed by the county's biggest year.
- **Biggest disasters** (*biggest disasters*): the county's top 5 disasters by dollars, linked to
  their FEMA pages, with a named event's declarations merged into one row (Uri = DR-4586 + EM-3554).
- **Program filters**: *only public assistance*, *just individual assistance*, *hazard mitigation
  only*, *just PA* / *IA only* (bare "PA" still means Pennsylvania elsewhere); *all programs* clears
  it. Filters carry through comparisons, rankings and per-person figures.
- Tests: `tests/test_rankings_and_views.py`.

### Shorter, punchier answers with a how-to-cite line
- Every answer now opens with one bold headline sentence: "Travis County received $X in FEMA aid
  since 2005: $Y per person vs $Z for Texas (0.2x), #N of M Texas counties with aid."
- The provenance block and the five-bullet source list collapsed into one **Data** line and one
  **How to cite** line (dataset names linked to their OpenFEMA pages + retrieval date). The full
  method and the exact API query links moved to the `sources` reply, which now uses the current
  conversation's state.
- The SAMPLE DATA banner is now one italic line under the headline plus `Amount (sample)` in the
  table header; sample answers say "not citable". Mixed answers tag only the sample rows.
- Comparisons lead with the per-person multiple; huge ratios read "over 100x" instead of "1227.7x".
- The "left out of state totals" note no longer repeats on every answer (it is in `sources`).
- Tests: `tests/test_formatter_compact.py`.

### Fixed: the four review bugs still open (B-11..B-14)
- **B-11** Louisiana parishes, Alaska boroughs and Puerto Rico municipios are now named as such
  ("Orleans Parish, LA", not "Orleans County, LA"). New `geo.area_name`.
- **B-12** Accented names are kept and matched: "Trávis County TX" answers for Travis, and
  "Doña Ana" == "Dona Ana" (`geo.fold_accents`, Unicode-aware parser word regex).
  "Sainte"/"Ste." now match the way "Saint"/"St." already did.
- **B-13** Tribal designated areas (FEMA county FIPS `000`, e.g. Alabama-Coushatta Tribe of Texas,
  Kickapoo Reservation, Ysleta del Sur Pueblo) no longer count as counties in the rank. Their aid
  still counts toward the state total. The live declarations query now also selects
  `fipsStateCode`/`fipsCountyCode`.
- **B-14** A chat message redelivered with the same `msg_id` is acknowledged again but answered
  only once (small per-sender LRU in the chat handler).
- Tests: `tests/test_fixes_since_review.py`.
