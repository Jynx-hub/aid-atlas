import pytest

from aid_atlas.analysis import summarize
from aid_atlas.geo import clean_county, county_key, split_counties
from aid_atlas.models import DisasterFilter, Filters
from aid_atlas.normalize import hma_records
from aid_atlas.population import BundledPopulation
from aid_atlas.sources import AidRepository

M = 1_000_000


def test_county_name_normalization():
    assert clean_county("Travis (County)") == "Travis"
    assert clean_county("Travis County") == "Travis"
    assert clean_county("FORT BEND") == "Fort Bend"
    assert clean_county("mclennan county") == "McLennan"
    assert county_key("St. Charles Parish") == county_key("Saint Charles")
    assert split_counties("Harris, Fort Bend") == ["Harris", "Fort Bend"]


def test_hma_status_and_split():
    rows = [
        {"benefitingCounties": "Harris, Fort Bend", "status": "Closed", "totalObligatedAmount": 10,
         "federalShareAmount": 99, "disasterNumber": "4332", "fiscalYear": 2018, "subapplicantStateAbbreviation": "TX"},
        {"benefitingCounties": "Harris", "status": "Pending", "totalObligatedAmount": None,
         "federalShareAmount": 50, "disasterNumber": "4586", "fiscalYear": 2021, "subapplicantStateAbbreviation": "TX"},
        {"benefitingCounties": "Statewide", "status": "Closed", "totalObligatedAmount": None,
         "federalShareAmount": 7, "disasterNumber": None, "fiscalYear": 2019, "subapplicantStateAbbreviation": "TX"},
    ]
    recs = hma_records(rows, "hma_subapplications", {})
    assert [(r.county, r.amount) for r in recs] == [("Harris", 5), ("Fort Bend", 5), ("Statewide", 7)]
    assert recs[0].disaster_number == 4332 and recs[0].year == 2018


def test_sample_travis_totals():
    data = AidRepository(None).load_state("TX")
    s = summarize(data, "Travis", Filters(2005), BundledPopulation())
    # IA = owners + renters across the sample's Travis disasters
    assert s.by_program["IA"] == pytest.approx((1.15 + 0.31 + 4.12 + 1.04 + 2.98 + 0.87 + 6.84 + 2.31) * M)
    assert s.by_program["PA"] == pytest.approx((2.48 + 9.63 + 5.41 + 47.9 + 1.85 + 22.46 + 8.92) * M)
    # HMGP rows + the FY2019 non-disaster FMA grant (no disasterNumber, dated by fiscalYear)
    assert s.by_program["HM"] == pytest.approx((1.76 + 6.21 + 2.09 + 3.38 + 1.48) * M)
    assert (len(s.declarations), s.n_major, s.n_emergency) == (7, 6, 1)
    assert s.latest.fema_id == "DR-4705-TX"
    assert s.population == 1_290_188
    assert s.per_capita == pytest.approx(s.total / 1_290_188)
    assert s.rank is not None and 1 <= s.rank <= s.rank_of
    assert all(p.is_sample for p in s.provenance.values())


def test_since_year_excludes_older_disasters():
    data = AidRepository(None).load_state("TX")
    pop = BundledPopulation()
    since_2005 = summarize(data, "Harris", Filters(2005), pop)
    since_2000 = summarize(data, "Harris", Filters(2000), pop)
    assert since_2000.total - since_2005.total == pytest.approx((180 + 70 + 450 + 60) * M)  # Allison 2001
    assert all(d.declaration_date.year >= 2005 for d in since_2005.declarations)


def test_disaster_filter_and_pending_excluded():
    data = AidRepository(None).load_state("TX")
    uri = Filters(2005, DisasterFilter("Uri", frozenset({4586, 3554})))
    s = summarize(data, "Harris", uri, BundledPopulation())
    assert s.by_program["HM"] == pytest.approx(8.9 * M)  # the $5M pending subapplication is excluded
    assert {d.disaster_number for d in s.declarations} == {4586, 3554}


def test_harris_outranks_travis_and_state_total_includes_statewide():
    data = AidRepository(None).load_state("TX")
    pop = BundledPopulation()
    t = summarize(data, "Travis", Filters(2005), pop)
    h = summarize(data, "Harris", Filters(2005), pop)
    assert h.rank < t.rank
    assert t.state_total == h.state_total
    county_sum = sum(r.amount for r in data.records if r.county != "Statewide" and r.year and r.year >= 2005)
    assert t.state_total > county_sum  # statewide PA/HM rows count toward the state only


def test_non_designated_places_excluded_from_rank_and_state_total():
    """Live HMA rows can name counties in other states (or just 'Texas'); keep them out."""
    from aid_atlas.models import AidRecord, Declaration, StateData
    from datetime import date

    decl = [Declaration(1, "DR-1-TX", "TX", c, "DR", date(2020, 1, 1), "Flood", "FLOOD") for c in ("Travis", "Harris")]
    recs = [AidRecord("PA", "TX", "Travis", 1, 2020, 10.0, "pa_projects"),
            AidRecord("PA", "TX", "Harris", 1, 2020, 30.0, "pa_projects"),
            AidRecord("HM", "TX", "Riverside", 1, 2020, 1000.0, "hma_subapplications"),
            AidRecord("PA", "TX", "Statewide", 1, 2020, 5.0, "pa_projects")]
    s = summarize(StateData("TX", decl, recs), "Travis", Filters(2005), BundledPopulation())
    assert (s.rank, s.rank_of) == (2, 2)
    assert s.state_total == 45.0 and s.unmatched_excluded == 1000.0
    hm = hma_records([{"benefitingCounties": "Texas", "status": "Closed", "totalObligatedAmount": 9,
                       "disasterNumber": "1", "fiscalYear": 2020, "subapplicantStateAbbreviation": "TX"}],
                     "hma_subapplications", {})
    assert hm[0].county == "Statewide"
