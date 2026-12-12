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
