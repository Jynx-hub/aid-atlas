from aid_atlas.parser import Intent, parse

from .conftest import TRAVIS_Q


def test_headline_question():
    q = parse(TRAVIS_Q)
    assert q.intent == Intent.SUMMARY
    assert (q.county, q.state, q.since_year) == ("Travis", "TX", 2005)
    assert q.compare_county is None  # "vs Texas" is the state comparison, not a county compare


def test_compare_bare_name():
    q = parse("compare Harris")
    assert q.intent == Intent.COMPARE
    assert q.compare_county == "Harris"
    assert q.county is None


def test_compare_variants():
    assert parse("compare it with Harris County").compare_county == "Harris"
    assert parse("vs fort bend").compare_county == "Fort Bend"
    q = parse("Compare Travis County, TX with Harris County")
    assert (q.intent, q.county, q.compare_county, q.state) == (Intent.COMPARE, "Travis", "Harris", "TX")


def test_compare_with_state_only_is_not_a_county_compare():
    assert parse("compare per person vs Texas").intent != Intent.COMPARE


def test_just_disaster_filter():
    q = parse("just Winter Storm Uri")
    assert q.intent == Intent.FILTER
    assert q.disaster_text == "Winter Storm Uri"
    assert parse("only DR-4332").disaster_text == "DR-4332"


def test_named_disaster_inline():
    q = parse("How much did Harris County TX get from Hurricane Harvey?")
    assert (q.intent, q.county, q.disaster_text) == (Intent.SUMMARY, "Harris", "Hurricane Harvey")


def test_county_name_shapes():
    assert parse("Fort Bend County, TX").county == "Fort Bend"
    assert parse("aid for fort bend county texas").county == "Fort Bend"
    assert parse("Orleans Parish, LA").state == "LA"


def test_ambiguous_state_abbreviations_ignored():
    # "IA"/"PA" are program names, "ok" is a word, "Washington County" is not WA
    assert parse("show IA and PA for Travis County TX").state == "TX"
    assert parse("ok, compare Harris").intent == Intent.COMPARE
    assert parse("Washington County").state is None


def test_misc_intents():
    assert parse("help").intent == Intent.HELP
    assert parse("").intent == Intent.HELP
    assert parse("reset").intent == Intent.RESET
    assert parse("sources").intent == Intent.SOURCES
    assert parse("all disasters").intent == Intent.CLEAR_FILTER
    assert parse("since 2015").since_year == 2015
    q = parse("what about Galveston?")
    assert (q.intent, q.county) == (Intent.SUMMARY, "Galveston")
    assert parse("banana").intent == Intent.UNKNOWN
