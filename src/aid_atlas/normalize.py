"""Turn raw OpenFEMA rows (live or sample) into Declarations and AidRecords.

The same functions handle live API rows and the bundled sample rows, which share
the OpenFEMA field names.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from typing import Any

from .geo import clean_county, is_county_area, split_counties, state_name
from .models import AidRecord, Declaration

# HMA subapplication statuses that do not represent money actually going out.
_HMA_EXCLUDED_STATUS_WORDS = ("pending", "withdrawn", "denied", "not selected", "void", "ineligible", "rejected")


def _to_date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _to_int(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _to_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def declarations_from_rows(rows: Iterable[dict[str, Any]]) -> list[Declaration]:
    out: list[Declaration] = []
    for r in rows:
        number = _to_int(r.get("disasterNumber"))
        when = _to_date(r.get("declarationDate"))
        if number is None or when is None:
            continue
        state = str(r.get("state", "")).upper()
        dtype = str(r.get("declarationType", "")).upper()
        fs, fc = str(r.get("fipsStateCode") or "").strip(), str(r.get("fipsCountyCode") or "").strip()
        fips = f"{fs.zfill(2)}{fc.zfill(3)}" if fs.isdigit() and fc.isdigit() else None
        out.append(
            Declaration(
                disaster_number=number,
                fema_id=r.get("femaDeclarationString") or f"{dtype}-{number}-{state}",
                state=state,
                county=clean_county(r.get("designatedArea")),
                declaration_type=dtype,
                declaration_date=when,
                incident_type=str(r.get("incidentType", "")),
                title=str(r.get("declarationTitle", "")).strip(),
                fips=fips,
            )
        )
    return out


def disaster_years(declarations: Iterable[Declaration]) -> dict[int, int]:
    """Earliest declaration year per disaster number (used to date housing rows)."""
    years: dict[int, int] = {}
    for d in declarations:
        y = d.declaration_date.year
        years[d.disaster_number] = min(y, years.get(d.disaster_number, y))
    return years


def housing_records(
    rows: Iterable[dict[str, Any]], dataset: str, years: dict[int, int]
) -> list[AidRecord]:
    """HousingAssistanceOwners/Renters: IHP approved dollars, rolled up per county."""
    out: list[AidRecord] = []
    for r in rows:
        number = _to_int(r.get("disasterNumber"))
        county = clean_county(r.get("county"))
        out.append(
            AidRecord(
                program="IA",
                state=str(r.get("state", "")).upper(),
                county=county if is_county_area(county) else "Statewide",
                disaster_number=number,
                year=years.get(number) if number is not None else None,
                amount=_to_float(r.get("totalApprovedIhpAmount")),
                dataset=dataset,
            )
        )
    return out


def pa_records(rows: Iterable[dict[str, Any]], dataset: str, years: dict[int, int]) -> list[AidRecord]:
    """PublicAssistanceFundedProjectsDetails: federal share obligated per project."""
    out: list[AidRecord] = []
    for r in rows:
        number = _to_int(r.get("disasterNumber"))
        when = _to_date(r.get("declarationDate"))
        county = clean_county(r.get("county"))
        year = when.year if when else (years.get(number) if number is not None else None)
        st, co = str(r.get("stateNumberCode") or "").strip(), str(r.get("countyCode") or "").strip()
        # "Statewide" projects carry the capital's county code (Travis for Texas): never a county FIPS
        fips = (f"{st.zfill(2)}{co.zfill(3)}" if is_county_area(county) and st.isdigit() and co.isdigit()
                and int(co) > 0 else None)
        out.append(
            AidRecord(
                program="PA",
                state=str(r.get("stateAbbreviation", "")).upper(),
                county=county if is_county_area(county) else "Statewide",
                disaster_number=number,
                year=year,
                amount=_to_float(r.get("federalShareObligated")),
                dataset=dataset,
                fips=fips,
            )
        )
    return out


def hma_records(rows: Iterable[dict[str, Any]], dataset: str, years: dict[int, int]) -> list[AidRecord]:
    """HmaSubapplications: obligated dollars; multi-county rows are split evenly.

    Uses totalObligatedAmount when present, otherwise federalShareAmount. Rows whose
    status means no money went out (pending, withdrawn, ...) are skipped.
    """
    out: list[AidRecord] = []
    for r in rows:
        status = str(r.get("status") or "").lower()
        if any(word in status for word in _HMA_EXCLUDED_STATUS_WORDS):
            continue
        obligated = r.get("totalObligatedAmount")
        amount = _to_float(obligated if obligated is not None else r.get("federalShareAmount"))
        number = _to_int(r.get("disasterNumber"))
        year = _to_int(r.get("fiscalYear"))
        if year is None and number is not None:
            year = years.get(number)
        state = str(r.get("subapplicantStateAbbreviation", "")).upper()
        named = split_counties(r.get("benefitingCounties"))
        counties = [c for c in named if is_county_area(c) and c.lower() != state_name(state).lower()] or ["Statewide"]
        share = amount / len(counties)
        for county in counties:
            out.append(AidRecord("HM", state, county, number, year, share, dataset))
    return out
