"""Rebuild src/aid_atlas/data/population_2020.json (the offline population fallback).

Source: the Census Bureau's county population file (free public download, no key):
  https://www2.census.gov/programs-surveys/popest/datasets/2020-2024/counties/totals/co-est2024-alldata.csv
Column ESTIMATESBASE2020 = the April 1, 2020 population base built from the 2020 Census.

Bundles every state total plus every county of the states listed in BUNDLED_STATES.

  python scripts/build_population_table.py                 # downloads the file once
  python scripts/build_population_table.py path/to/file.csv
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import httpx

from aid_atlas.population import CENSUS_FIELD, CENSUS_FILE_URL, CENSUS_SOURCE, parse_census_csv

BUNDLED_STATES = ("TX",)
OUT = Path(__file__).resolve().parents[1] / "src" / "aid_atlas" / "data" / "population_2020.json"


def main(argv: list[str]) -> int:
    if argv:
        text = Path(argv[0]).read_text(encoding="latin-1")
    else:
        resp = httpx.get(CENSUS_FILE_URL, timeout=60)
        resp.raise_for_status()
        text = resp.content.decode("latin-1")
    states, counties = parse_census_csv(text)
    out = {
        "_meta": {
            "source": CENSUS_SOURCE,
            "url": CENSUS_FILE_URL,
            "field": CENSUS_FIELD,
            "built": date.today().isoformat(),
            "note": f"Every state total, plus every county of: {', '.join(BUNDLED_STATES)}. "
                    "Real Census figures (not sample). Other states' counties come from the same "
                    "file at runtime (CensusPopulation).",
        },
        "states": dict(sorted(states.items())),
        "counties": {st: {c.fips: [c.name, c.population] for c in sorted(counties[st], key=lambda c: c.fips)}
                     for st in BUNDLED_STATES},
    }
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    n = sum(len(v) for v in out["counties"].values())
    print(f"wrote {OUT.name}: {len(states)} states, {n} counties")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
