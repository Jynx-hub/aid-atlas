"""Statewide rankings, "by year", "biggest disasters" and program filters."""

from datetime import date

from aid_atlas.analysis import MIN_POPULATION_PER_PERSON, rank_counties
from aid_atlas.models import AidRecord, Declaration, Filters, StateData
from aid_atlas.parser import Intent, parse
from aid_atlas.population import BundledPopulation, PopulationFigure

from .conftest import TRAVIS_Q


# -- parser -----------------------------------------------------------------------


def test_ranking_parse():
    q = parse("which Texas county got the most FEMA aid?")
    assert (q.intent, q.state, q.rank_metric, q.rank_order, q.rank_n) == (Intent.RANKING, "TX", "total", "most", 5)
    q = parse("top 10 per person since 2015")
    assert (q.intent, q.rank_n, q.rank_metric, q.since_year) == (Intent.RANKING, 10, "per_person", 2015)
    q = parse("which county in Texas got the least public assistance per capita?")
    assert (q.rank_order, q.rank_metric, q.program) == ("least", "per_person", "PA")
    assert parse("top 99 counties in Texas").rank_n == 25  # capped
    assert parse("top 5 disasters").intent == Intent.SUMMARY  # a county view, not a county ranking


def test_program_and_view_parse():
    for text, program in (("only public assistance", "PA"), ("just individual assistance", "IA"),
                          ("hazard mitigation only", "HM"), ("just PA", "PA"), ("IA only", "IA")):
        q = parse(text)
        assert (q.intent, q.program) == (Intent.SUMMARY, program), text
    assert parse("all programs").clear_program
    assert parse("Travis County TX by year").view == "by_year"
    assert parse("year by year").view == "by_year"
    q = parse("biggest disasters in Harris County")
    assert (q.view, q.county) == ("disasters", "Harris")
    # "PA" stays Pennsylvania outside "just PA"
    assert parse("Allegheny County, PA").state == "PA" and parse("Allegheny County, PA").program is None
    # a disaster filter is still a disaster filter
    assert parse("just Winter Storm Uri").intent == Intent.FILTER


# -- ranking analysis ---------------------------------------------------------------


class FakePop:
    def __init__(self, counties, state=1000):
        self.c, self.s = counties, state

    def county_population(self, state, county):
        v = self.c.get(county)
        return PopulationFigure(v, "test") if v else None

    def state_population(self, state):
        return PopulationFigure(self.s, "test")

    def states_for_county(self, county):
        return ["TX"]


def _data():
    decls = [Declaration(1, "DR-1-TX", "TX", c, "DR", date(2020, 1, 1), "Flood", "FLOODING")
             for c in ("Big", "Small", "Tiny", "NoPop", "Kickapoo Reservation")]
    recs = [AidRecord("PA", "TX", "Big", 1, 2020, 1000.0, "pa_projects"),
            AidRecord("IA", "TX", "Small", 1, 2020, 600.0, "housing_owners"),
            AidRecord("PA", "TX", "Tiny", 1, 2020, 300.0, "pa_projects"),
            AidRecord("PA", "TX", "NoPop", 1, 2020, 50.0, "pa_projects"),
            AidRecord("PA", "TX", "Kickapoo Reservation", 1, 2020, 5000.0, "pa_projects")]
    return StateData("TX", decls, recs)


def test_rank_by_total_skips_tribal_areas():
    pop = FakePop({"Big": 100_000, "Small": 20_000, "Tiny": 50})
    r = rank_counties(_data(), Filters(2005), pop)
    assert [row.county for row in r.rows] == ["Big", "Small", "Tiny", "NoPop"]
    assert r.counties_with_aid == 4 and r.state_total == 6950.0


def test_rank_per_person_skips_small_and_unknown_population():
    pop = FakePop({"Big": 100_000, "Small": 20_000, "Tiny": 50})
    r = rank_counties(_data(), Filters(2005), pop, metric="per_person")
    assert [row.county for row in r.rows] == ["Small", "Big"]  # Tiny < 10k residents, NoPop unknown
    assert (r.small_excluded, r.no_population) == (1, 1)
    assert MIN_POPULATION_PER_PERSON == 10_000


def test_rank_least_and_program_filter():
    pop = FakePop({"Big": 100_000, "Small": 20_000, "Tiny": 50})
    r = rank_counties(_data(), Filters(2005, program="PA"), pop, order="least", n=2)
    assert [row.county for row in r.rows] == ["NoPop", "Tiny"]


# -- end to end (offline sample) -------------------------------------------------------


def test_ranking_answer(atlas):
    out = atlas.respond("u", "which Texas county got the most FEMA aid?")
    assert out.startswith("### Top 5 Texas counties by FEMA aid, since 2005")
    assert "**Harris County received the most FEMA aid since 2005" in out
    assert "| 1 | Harris |" in out and "| 5 |" in out and "| 6 |" not in out
    assert "SAMPLE DATA" in out and "bundled sample" in out
    # the state is remembered for a follow-up ranking
    per = atlas.respond("u", "top 3 per person")
    assert per.startswith("### Top 3 Texas counties by FEMA aid per person")
    assert "| 3 |" in per and "| 4 |" not in per


def test_ranking_needs_a_state(atlas):
    assert "Which state" in atlas.respond("fresh", "top 5 per person")


def test_ranking_uses_conversation_filters(atlas):
    atlas.respond("u", "Travis County TX")
    atlas.respond("u", "just Winter Storm Uri")
    out = atlas.respond("u", "which county got the most?")
    assert "Winter Storm Uri" in out.splitlines()[0]


def test_by_year_answer(atlas):
    atlas.respond("u", TRAVIS_Q)
    out = atlas.respond("u", "by year")
    assert out.startswith("### Travis County, TX: FEMA aid by year, since 2005")
    assert "biggest year was" in out
    assert "| 2021 |" in out and "| Year |" in out


def test_biggest_disasters_answer_merges_named_events(atlas):
    atlas.respond("u", "Travis County TX")
    out = atlas.respond("u", "biggest disasters")
    assert "costliest disaster since 2005 was" in out
    assert "Winter Storm Uri ([DR-4586-TX]" in out
    assert "EM-3554" not in out  # Uri's emergency declaration is folded into the same row


def test_program_filter_answer_and_clear(atlas):
    atlas.respond("u", "Travis County TX")
    out = atlas.respond("u", "only public assistance")
    assert "Public Assistance only" in out.splitlines()[0]
    assert "in Public Assistance since 2005" in out
    assert "Individual Assistance" not in out
    cmp = atlas.respond("u", "compare Harris")
    assert "Public Assistance only" in cmp.splitlines()[0]
    back = atlas.respond("u", "all programs")
    assert "Individual Assistance" in back and "Public Assistance only" not in back


def test_new_county_resets_program(atlas):
    atlas.respond("u", "Travis County TX")
    atlas.respond("u", "only public assistance")
    assert "Public Assistance only" not in atlas.respond("u", "Harris County TX")
