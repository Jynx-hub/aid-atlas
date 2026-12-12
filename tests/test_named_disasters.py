"""Named disasters across states, matched only to declaration numbers checked on OpenFEMA."""

from datetime import date

from aid_atlas.disasters import NAMED_DISASTERS, declaration_prefix, find_named, name_for, resolve_disaster
from aid_atlas.geo import STATES
from aid_atlas.models import Declaration, DisasterFilter
from aid_atlas.parser import Intent, parse


def test_new_events_resolve_per_state():
    cases = {
        ("just Katrina", "LA"): {1603, 3212},
        ("hurricane katrina", "MS"): {1604, 3213},
        ("Katrina", "TX"): {3216},  # the Katrina evacuation emergency in Texas
        ("superstorm sandy", "NY"): {4085, 3351},
        ("sandy", "NJ"): {4086, 3354},
        ("hurricane maria", "PR"): {4339, 3391},
        ("Ian", "FL"): {4673, 4675, 3584},
        ("helene", "NC"): {4827, 3617},
        ("Hurricane Milton", "FL"): {4834, 4844, 3622, 3623},
        ("2025 Hill Country floods", "TX"): {4879},
        ("Kerr County floods", "TX"): {4879},
    }
    for (text, state), numbers in cases.items():
        f = resolve_disaster(text, state, [])
        assert isinstance(f, DisasterFilter), (text, state)
        assert f.disaster_numbers == frozenset(numbers), (text, state)


def test_labels_use_declaration_ids_even_without_loaded_declarations():
    f = resolve_disaster("katrina", "LA", [])
    assert f.label == "Hurricane Katrina (DR-1603-LA, EM-3212-LA)"
    assert (declaration_prefix(4879), declaration_prefix(3216), declaration_prefix(5180)) == ("DR", "EM", "FM")
    decl = Declaration(4879, "DR-4879-TX", "TX", "Kerr", "DR", date(2025, 7, 6), "Flood", "SEVERE STORMS")
    assert resolve_disaster("hill country floods", "TX", [decl]).label == "2025 Hill Country floods (DR-4879-TX)"


def test_event_not_declared_in_state_is_not_matched_there():
    assert find_named("sandy", "TX") is None
    assert find_named("milton", "GA") is None
    assert name_for(4085, "NY") == "Hurricane Sandy" and name_for(4085, "NJ") is None


def test_table_is_well_formed():
    seen: dict[tuple[str, int], str] = {}
    for nd in NAMED_DISASTERS:
        assert nd.aliases and nd.numbers_by_state
        for state, numbers in nd.numbers_by_state.items():
            assert state in STATES, (nd.name, state)
            for n in numbers:
                assert (state, n) not in seen, f"{n} in {state} listed twice"
                seen[(state, n)] = nd.name


def test_parser_and_engine(atlas):
    q = parse("Orleans Parish LA just Katrina")
    assert (q.intent, q.county, q.state, q.disaster_text) == (Intent.SUMMARY, "Orleans", "LA", "Hurricane Katrina")
    atlas.respond("u", "Harris County TX")
    reply = atlas.respond("u", "just Hurricane Sandy")
    assert "no FEMA declaration in Texas" in reply and "NY" in reply and "NJ" in reply
    assert "Katrina (EM-3216-TX) only" in atlas.respond("u", "just Katrina")
