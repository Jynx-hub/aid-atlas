"""Regenerate src/aid_atlas/data/sample_openfema_tx.json.

The SAMPLE dataset is ILLUSTRATIVE. Disaster numbers, titles and dates are real
Texas declarations, but every DOLLAR AMOUNT below is a hand-picked round number,
not a real FEMA total. Rows use real OpenFEMA field names so the same normalization
code runs on live and sample data. Each county/disaster pair is one aggregate row
(the real datasets have one row per ZIP / project / subapplication).

Run: .venv/bin/python scripts/build_sample_data.py
"""

from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "aid_atlas" / "data" / "sample_openfema_tx.json"
M = 1_000_000

# disasterNumber: (declarationType, declarationDate, incidentType, declarationTitle)
DISASTERS = {
    1379: ("DR", "2001-06-09", "Coastal Storm", "TROPICAL STORM ALLISON"),
    1606: ("DR", "2005-09-24", "Hurricane", "HURRICANE RITA"),
    1791: ("DR", "2008-09-13", "Hurricane", "HURRICANE IKE"),
    4029: ("DR", "2011-09-09", "Fire", "WILDFIRES"),
    4223: ("DR", "2015-05-29", "Severe Storm", "SEVERE STORMS, TORNADOES, STRAIGHT-LINE WINDS, AND FLOODING"),
    4245: ("DR", "2015-11-25", "Severe Storm", "SEVERE STORMS, TORNADOES, STRAIGHT-LINE WINDS, AND FLOODING"),
    4269: ("DR", "2016-04-25", "Flood", "SEVERE STORMS AND FLOODING"),
    4332: ("DR", "2017-08-25", "Hurricane", "HURRICANE HARVEY"),
    4466: ("DR", "2019-09-28", "Severe Storm", "TROPICAL STORM IMELDA"),
    4485: ("DR", "2020-03-25", "Biological", "COVID-19 PANDEMIC"),
    3554: ("EM", "2021-02-14", "Severe Ice Storm", "SEVERE WINTER STORM"),
    4586: ("DR", "2021-02-19", "Severe Ice Storm", "SEVERE WINTER STORMS"),
    4705: ("DR", "2023-04-21", "Severe Ice Storm", "SEVERE WINTER STORM"),
    4798: ("DR", "2024-07-09", "Hurricane", "HURRICANE BERYL"),
}

# county: {disasterNumber: (IA owners, IA renters, PA federal share, HM obligated)}  -- ILLUSTRATIVE $
AMOUNTS: dict[str, dict[int, tuple[float, float, float, float]]] = {
    "Travis": {
        4029: (1.15 * M, 0.31 * M, 2.48 * M, 1.76 * M),
        4223: (4.12 * M, 1.04 * M, 9.63 * M, 6.21 * M),
        4245: (2.98 * M, 0.87 * M, 5.41 * M, 2.09 * M),
        4485: (0, 0, 47.9 * M, 0),
        3554: (0, 0, 1.85 * M, 0),
        4586: (6.84 * M, 2.31 * M, 22.46 * M, 3.38 * M),
        4705: (0, 0, 8.92 * M, 0),
    },
    "Harris": {
        1379: (180 * M, 70 * M, 450 * M, 60 * M),
        1606: (8.9 * M, 4.1 * M, 34.7 * M, 5.2 * M),
        1791: (212 * M, 94.5 * M, 608 * M, 118 * M),
        4269: (27.8 * M, 12.3 * M, 39.6 * M, 17.9 * M),
        4332: (905 * M, 418 * M, 1452 * M, 309 * M),
        4466: (34.6 * M, 13.9 * M, 21.8 * M, 4.1 * M),
        4485: (0, 0, 381 * M, 0),
        3554: (0, 0, 6.2 * M, 0),
        4586: (24.7 * M, 9.8 * M, 60.3 * M, 8.9 * M),
        4798: (121 * M, 54.6 * M, 94.8 * M, 0),
    },
    # Context counties (coarse, for ranking and state totals only)
    "Galveston": {1791: (310 * M, 120 * M, 690 * M, 140 * M), 4332: (85 * M, 30 * M, 120 * M, 25 * M)},
    "Jefferson": {1606: (60 * M, 22 * M, 140 * M, 30 * M), 4332: (140 * M, 45 * M, 160 * M, 40 * M)},
    "Fort Bend": {4332: (160 * M, 55 * M, 95 * M, 45 * M), 4269: (8 * M, 3 * M, 10 * M, 4 * M)},
    "Nueces": {4332: (40 * M, 15 * M, 55 * M, 12 * M)},
    "Bexar": {4485: (0, 0, 210 * M, 0), 4586: (10 * M, 4 * M, 28 * M, 3 * M)},
    "Dallas": {4485: (0, 0, 190 * M, 0), 4586: (12 * M, 5 * M, 30 * M, 4 * M)},
    "Montgomery": {4332: (95 * M, 30 * M, 70 * M, 30 * M), 4466: (10 * M, 3 * M, 6 * M, 1 * M)},
    "Brazoria": {4332: (60 * M, 20 * M, 50 * M, 18 * M), 1791: (20 * M, 8 * M, 40 * M, 10 * M)},
}
STATEWIDE_PA = {4485: 2400 * M, 4586: 410 * M, 4332: 1100 * M, 1791: 300 * M}
STATEWIDE_HM = {4332: 150 * M}
FIPS = {"Travis": "453", "Harris": "201", "Galveston": "167", "Jefferson": "245", "Fort Bend": "157",
        "Nueces": "355", "Bexar": "029", "Dallas": "113", "Montgomery": "339", "Brazoria": "039"}

# Edge cases the normalizer must handle, also illustrative.
EXTRA_HMA = [
    # multi-county subapplication: split evenly between Harris and Fort Bend
    {"program": "Hazard Mitigation Grant Program", "fiscalYear": 2018, "benefitingCounties": "Harris, Fort Bend",
     "disasterNumber": "4332", "status": "Closed", "totalObligatedAmount": 20 * M, "federalShareAmount": 20 * M,
     "subapplicantStateAbbreviation": "TX"},
    # pending: must be excluded
    {"program": "Hazard Mitigation Grant Program", "fiscalYear": 2021, "benefitingCounties": "Harris",
     "disasterNumber": "4586", "status": "Pending", "totalObligatedAmount": None, "federalShareAmount": 5 * M,
     "subapplicantStateAbbreviation": "TX"},
    # non-disaster Flood Mitigation Assistance grant (no disasterNumber): dated by fiscalYear
    {"program": "Flood Mitigation Assistance", "fiscalYear": 2019, "benefitingCounties": "Travis",
     "disasterNumber": None, "status": "Closed", "totalObligatedAmount": None, "federalShareAmount": 1.48 * M,
     "subapplicantStateAbbreviation": "TX"},
]


def main() -> None:
    declarations, owners, renters, pa, hma = [], [], [], [], []
    for county, per_disaster in AMOUNTS.items():
        for number, (own, rent, pa_amt, hm_amt) in per_disaster.items():
            dtype, when, incident, title = DISASTERS[number]
            declarations.append({
                "femaDeclarationString": f"{dtype}-{number}-TX", "disasterNumber": number, "state": "TX",
                "declarationType": dtype, "declarationDate": f"{when}T00:00:00.000Z", "incidentType": incident,
                "declarationTitle": title, "designatedArea": f"{county} County",
                "fipsStateCode": "48", "fipsCountyCode": FIPS[county],
            })
            if own:
                owners.append({"disasterNumber": number, "state": "TX", "county": f"{county} (County)",
                               "city": "(sample aggregate)", "zipCode": "00000", "totalApprovedIhpAmount": own})
            if rent:
                renters.append({"disasterNumber": number, "state": "TX", "county": f"{county} (County)",
                                "city": "(sample aggregate)", "zipCode": "00000", "totalApprovedIhpAmount": rent})
            if pa_amt:
                pa.append({"disasterNumber": number, "declarationDate": f"{when}T00:00:00.000Z",
                           "county": f"{county} County", "stateAbbreviation": "TX",
                           "federalShareObligated": pa_amt})
            if hm_amt:
                hma.append({"program": "Hazard Mitigation Grant Program", "fiscalYear": int(when[:4]),
                            "benefitingCounties": county, "disasterNumber": str(number), "status": "Closed",
                            "totalObligatedAmount": hm_amt, "federalShareAmount": hm_amt,
                            "subapplicantStateAbbreviation": "TX"})
    for number, amt in STATEWIDE_PA.items():
        pa.append({"disasterNumber": number, "declarationDate": f"{DISASTERS[number][1]}T00:00:00.000Z",
                   "county": "Statewide", "stateAbbreviation": "TX", "federalShareObligated": amt})
    for number, amt in STATEWIDE_HM.items():
        hma.append({"program": "Hazard Mitigation Grant Program", "fiscalYear": int(DISASTERS[number][1][:4]),
                    "benefitingCounties": "Statewide", "disasterNumber": str(number), "status": "Closed",
                    "totalObligatedAmount": amt, "federalShareAmount": amt, "subapplicantStateAbbreviation": "TX"})
    hma.extend(EXTRA_HMA)

    data = {
        "_meta": {
            "label": "SAMPLE / ILLUSTRATIVE",
            "description": (
                "Bundled sample for offline demos and tests. Disaster numbers, titles and dates are real "
                "Texas declarations; DOLLAR AMOUNTS ARE ILLUSTRATIVE, NOT REAL FEMA TOTALS. Detailed for "
                "Travis and Harris counties; a few other Texas counties are included coarsely so ranking "
                "and state per-capita can be demonstrated. Fetch live OpenFEMA data for real numbers."
            ),
            "generated_by": "scripts/build_sample_data.py",
            "covered_counties": list(AMOUNTS),
        },
        "datasets": {
            "declarations": declarations,
            "housing_owners": owners,
            "housing_renters": renters,
            "pa_projects": pa,
            "hma_subapplications": hma,
        },
    }
    OUT.write_text(json.dumps(data, indent=1) + "\n")
    print(f"wrote {OUT.relative_to(OUT.parents[3])}: "
          + ", ".join(f"{k}={len(v)}" for k, v in data["datasets"].items()))


if __name__ == "__main__":
    main()
