"""Compact reply format: headline first, one Data line, one How-to-cite line."""

from dataclasses import replace

from aid_atlas.analysis import summarize
from aid_atlas.formatter import cite_line, data_line, render_comparison, render_summary, times
from aid_atlas.models import DatasetProvenance, Filters
from aid_atlas.population import BundledPopulation
from aid_atlas.sources import AidRepository

DATASETS = ("declarations", "housing_owners", "housing_renters", "pa_projects", "hma_subapplications")


def _live(fetched="2026-12-12T10:00:00+00:00"):
    return {k: DatasetProvenance(k, "live-cache", fetched, f"https://www.fema.gov/api/open/v2/{k}?q") for k in DATASETS}


def _summary(provenance):
    data = AidRepository(None).load_state("TX")
    data = replace(data, provenance=provenance)
    return summarize(data, "Travis", Filters(2005), BundledPopulation())


def test_live_reply_is_short_with_cite_line():
    out = render_summary(_summary(_live()))
    assert "SAMPLE" not in out and "(sample)" not in out
    assert "_Data: live OpenFEMA (from local cache, fetched 2026-12-12)" in out
    cite = out.splitlines()[-1]
    assert cite.startswith("_How to cite: FEMA, OpenFEMA [Disaster Declarations Summaries v2](")
    assert "Housing Assistance Owners & Renters v2" in cite and "HMA Subapplications v2" in cite
    assert "retrieved 2026-12-12" in cite and "analysis by Aid Atlas" in cite
    assert "Texas counties with aid" in out
    # visible text (link targets aside) stays short
    visible = out.replace("https://www.fema.gov/openfema-data-page/", "")
    assert len(visible) < 1200


def test_mixed_provenance_tags_only_sample_rows():
    prov = _live()
    prov["pa_projects"] = DatasetProvenance("pa_projects", "sample", note="HTTP 503")
    out = render_summary(_summary(prov))
    assert "Public Assistance (federal share obligated) _(sample)_" in out
    assert "Individual Assistance (IHP approved) |" in out  # live row: no tag
    assert "SAMPLE DATA in rows tagged (sample)" in out
    assert "cached SAMPLE for Public Assistance Funded Projects Details v2" in data_line(prov, None)
    assert "do not cite those" in cite_line(prov)


def test_retrieval_date_is_the_oldest_live_fetch():
    prov = _live()
    prov["declarations"] = DatasetProvenance("declarations", "live-cache", "2026-12-08T00:00:00+00:00")
    assert "retrieved 2026-12-08" in cite_line(prov)


def test_comparison_headline_and_big_ratios():
    data = AidRepository(None).load_state("TX")
    pop = BundledPopulation()
    a, b = (summarize(data, c, Filters(2005), pop) for c in ("Travis", "Harris"))
    out = render_comparison([a, b])
    assert out.splitlines()[2].startswith("**Harris received ")
    assert times(1227.7) == "over 100x" and times(3.04) == "3.0x"


def test_sources_reply_lists_query_urls_for_current_state(atlas):
    plain = atlas.respond("u", "sources")
    assert "**Sources**" in plain and "API query used" not in plain
    atlas.respond("u", "Travis County TX")
    after = atlas.respond("u", "sources")
    assert "Disaster Declarations Summaries v2](" in after and ": cached SAMPLE" in after
