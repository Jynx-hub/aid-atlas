"""Census population adapter (mocked HTTP) and county FIPS matching."""

from datetime import date

import httpx

from aid_atlas.analysis import rank_counties, summarize
from aid_atlas.counties import AreaKeys, CountyIndex, CountyInfo, split_name
from aid_atlas.models import AidRecord, Declaration, Filters, StateData
from aid_atlas.population import CENSUS_FILE_URL, BundledPopulation, CensusPopulation, parse_census_csv

CSV = (
    "SUMLEV,REGION,DIVISION,STATE,COUNTY,STNAME,CTYNAME,ESTIMATESBASE2020,POPESTIMATE2020\n"
    "040,3,5,51,000,Virginia,Virginia,8631384,8636471\n"
    "050,3,5,51,059,Virginia,Fairfax County,1150309,1148433\n"
    "050,3,5,51,600,Virginia,Fairfax city,24147,24194\n"
    "040,3,7,22,000,Louisiana,Louisiana,4657749,4652581\n"
    "050,3,7,22,071,Louisiana,Orleans Parish,384130,383997\n"
    "040,2,4,29,000,Missouri,Missouri,6154920,6153998\n"
    "050,2,4,29,189,Missouri,St. Louis County,1004126,1002537\n"
    "050,2,4,29,510,Missouri,St. Louis city,301571,300528\n"
    "040,4,8,35,000,New Mexico,New Mexico,2117527,2118390\n"
    "050,4,8,35,013,New Mexico,Do\xf1a Ana County,219566,219898\n"
)


def _census(tmp_path, handler=None, offline=False):
    calls = []

    def default(req):
        calls.append(str(req.url))
        return httpx.Response(200, content=CSV.encode("latin-1"))

    client = httpx.Client(transport=httpx.MockTransport(handler or default))
    return CensusPopulation(tmp_path / "census", offline=offline, http=client), calls


# -- name splitting / index ------------------------------------------------------------


def test_split_name_reads_area_markers():
    assert split_name("Fairfax, City of") == ("fairfax", "city")
    assert split_name("Fairfax (city)") == ("fairfax", "city")
    assert split_name("Richmond (Independent City)") == ("richmond", "city")
    assert split_name("Fairfax (County)") == ("fairfax", "county")
    assert split_name("Orleans Parish") == ("orleans", "county")
    assert split_name("Juneau City and Borough") == ("juneau", "county")
    assert split_name("James City County") == ("jamescity", "county")
    assert split_name("Travis") == ("travis", None)
    assert split_name("St. Louis city") == split_name("Saint Louis City")


def test_index_resolves_shared_names_by_marker_or_dataset_default():
    idx = CountyIndex([CountyInfo("51059", "Fairfax County"), CountyInfo("51600", "Fairfax city"),
                       CountyInfo("48453", "Travis County")])
    assert idx.match("Fairfax County").fips == "51059"
    assert idx.match("Fairfax, City of").fips == "51600"
    assert idx.match("Fairfax").fips == "51059"  # bare name: county by default
    assert idx.match("Fairfax", prefer="city").fips == "51600"
    assert idx.match("travis").fips == "48453"
    assert idx.match("Nowhere") is None


# -- FIPS-keyed analysis --------------------------------------------------------------------


def _virginia():
    d = date(2012, 11, 26)
    decls = [Declaration(4092, "DR-4092-VA", "VA", "Fairfax", "DR", d, "Hurricane", "HURRICANE SANDY", "51600"),
             Declaration(4092, "DR-4092-VA", "VA", "Fairfax", "DR", d, "Hurricane", "HURRICANE SANDY", "51059")]
    recs = [  # exactly how each dataset names the two places (seen live)
        AidRecord("IA", "VA", "Fairfax", 4092, 2012, 1.0, "housing_owners"),  # bare = the city
        AidRecord("IA", "VA", "Fairfax (County)", 4092, 2012, 10.0, "housing_owners"),
        AidRecord("HM", "VA", "Fairfax", 4092, 2012, 100.0, "hma_subapplications"),  # bare = the county
        AidRecord("HM", "VA", "Fairfax (city)", 4092, 2012, 1000.0, "hma_subapplications"),
        AidRecord("PA", "VA", "Fairfax County", 4092, 2012, 10000.0, "pa_projects", "51059"),
        AidRecord("PA", "VA", "Fairfax, City of", 4092, 2012, 100000.0, "pa_projects", "51600"),
    ]
    return StateData("VA", decls, recs)


def test_fairfax_county_and_city_are_kept_apart(tmp_path):
    pop, _ = _census(tmp_path)
    data = _virginia()
    county = summarize(data, "Fairfax County", Filters(2005), pop)
    city = summarize(data, "Fairfax city", Filters(2005), pop)
    assert county.total == 10110.0 and county.area == "Fairfax County"
    assert city.total == 101001.0 and city.area == "Fairfax city"
    assert county.population == 1150309 and city.population == 24147
    assert (city.rank, county.rank, city.rank_of) == (1, 2, 2)
    assert len(county.declarations) == 1 and len(city.declarations) == 1


def test_without_a_county_list_names_still_work():
    data = _virginia()
    s = summarize(data, "Fairfax", Filters(2005), BundledPopulation())  # no VA counties bundled
    assert s.total > 0 and s.key == "fairfax"


def test_parish_label_and_accents_come_from_the_census_list(tmp_path):
    pop, _ = _census(tmp_path)
    la = StateData("LA", [Declaration(1603, "DR-1603-LA", "LA", "Orleans", "DR", date(2005, 8, 29), "Hurricane",
                                      "HURRICANE KATRINA", "22071")],
                   [AidRecord("PA", "LA", "Orleans", 1603, 2005, 5.0, "pa_projects")])
    s = summarize(la, "Orleans", Filters(2005), pop)
    assert s.area == "Orleans Parish" and s.population == 384130
    nm = StateData("NM", [], [AidRecord("PA", "NM", "Dona Ana", 1, 2020, 7.0, "pa_projects")])
    s = summarize(nm, "Doña Ana County", Filters(2005), pop)
    assert s.total == 7.0 and s.county == "Doña Ana" and s.population == 219566


def test_st_louis_city_vs_county(tmp_path):
    pop, _ = _census(tmp_path)
    keys = AreaKeys(pop.county_index("MO"))
    assert keys.query("St. Louis city") == "fips:29510"
    assert keys.query("Saint Louis County") == "fips:29189"


# -- Census adapter -----------------------------------------------------------------------


def test_census_adapter_downloads_once_and_caches(tmp_path):
    pop, calls = _census(tmp_path)
    assert pop.county_population("VA", "Fairfax County").value == 1150309
    assert pop.state_population("LA").value == 4657749
    assert pop.county_population("NM", "Dona Ana").value == 219566
    assert calls == [CENSUS_FILE_URL]
    assert (tmp_path / "census" / "co-est2024-alldata.csv").exists()
    again, calls2 = _census(tmp_path, offline=True)  # offline: served from the cache file
    assert again.county_population("MO", "St. Louis city").value == 301571 and calls2 == []
    assert sorted(again.states_for_county("St. Louis")) == ["MO"]


def test_census_adapter_falls_back_to_the_bundled_table(tmp_path):
    pop, _ = _census(tmp_path, handler=lambda req: httpx.Response(302, headers={"location": "x"}))
    assert pop.county_population("TX", "Kerr").value == 52598
    assert pop.county_population("VA", "Fairfax County") is None
    off, calls = _census(tmp_path / "other", offline=True)
    assert off.county_population("TX", "Loving").value == 65 and calls == []


def test_parse_census_csv():
    states, counties = parse_census_csv(CSV)
    assert states["VA"] == 8631384
    assert [c.fips for c in counties["VA"]] == ["51059", "51600"]
    assert counties["NM"][0].name == "Doña Ana County"


# -- bundled table: every Texas county ----------------------------------------------------


def test_bundled_table_covers_all_texas_counties_and_states():
    pop = BundledPopulation()
    idx = pop.county_index("TX")
    assert len(idx) == 254
    assert pop.county_population("TX", "Kerr").value == 52598
    assert pop.county_population("TX", "De Witt") == pop.county_population("TX", "DeWitt County")
    assert pop.state_population("TX").value == 29149458
    assert all(pop.state_population(st) for st in ("CA", "NY", "LA", "DC", "WY"))
    assert "Census" in pop.source and "SAMPLE" not in pop.source.upper()


def test_per_person_ranking_now_covers_small_texas_counties():
    decls = [Declaration(4879, "DR-4879-TX", "TX", c, "DR", date(2025, 7, 6), "Flood", "FLOODING")
             for c in ("Kerr", "Kendall", "Travis")]
    recs = [AidRecord("IA", "TX", "Kerr", 4879, 2025, 9.7e6, "housing_owners"),
            AidRecord("IA", "TX", "Kendall", 4879, 2025, 1.0e6, "housing_owners"),
            AidRecord("IA", "TX", "Travis", 4879, 2025, 2.0e6, "housing_owners")]
    r = rank_counties(StateData("TX", decls, recs), Filters(2005), BundledPopulation(), metric="per_person")
    assert [row.county for row in r.rows] == ["Kerr", "Kendall", "Travis"]
    assert r.no_population == 0


def test_statewide_rows_never_count_for_the_capital_county(tmp_path):
    """Live PA 'Statewide' rows carry Travis's county code (48453); they must not land on Travis."""
    from aid_atlas.normalize import pa_records

    rows = [{"disasterNumber": 4485, "declarationDate": "2020-03-25", "county": "Statewide",
             "countyCode": "453", "stateNumberCode": "48", "stateAbbreviation": "TX", "federalShareObligated": 9e9},
            {"disasterNumber": 4485, "declarationDate": "2020-03-25", "county": "Travis",
             "countyCode": "453", "stateNumberCode": "48", "stateAbbreviation": "TX", "federalShareObligated": 5.0}]
    recs = pa_records(rows, "pa_projects", {})
    assert [r.fips for r in recs] == [None, "48453"]
    decl = Declaration(4485, "DR-4485-TX", "TX", "Travis", "DR", date(2020, 3, 25), "Biological", "COVID-19", "48453")
    s = summarize(StateData("TX", [decl], recs), "Travis", Filters(2005), BundledPopulation())
    assert s.total == 5.0 and s.state_total == 9e9 + 5.0
    # even a Statewide record that somehow has a FIPS is not keyed to a county
    keys = AreaKeys(BundledPopulation().county_index("TX"))
    assert keys.record(AidRecord("PA", "TX", "Statewide", 1, 2020, 1.0, "pa_projects", "48453")) == "statewide"
