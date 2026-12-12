import time

from aid_atlas.engine import ConversationContext, ConversationMemory

from .conftest import TRAVIS_Q


def test_headline_answer_has_everything(atlas):
    out = atlas.respond("u1", TRAVIS_Q)
    assert "Travis County, TX" in out and "since 2005" in out
    # one bold headline sentence first: total, per person vs state, rank
    head = out.splitlines()[2]
    assert head.startswith("**Travis County received $") and "per person vs $" in head and "for Texas" in head
    assert "#9 of 10 counties in the sample" in head
    for label in ("Individual Assistance", "Public Assistance", "Hazard Mitigation", "**Total**"):
        assert label in out
    assert "Declarations:** 7 declarations (6 major disasters, 1 emergency)" in out
    assert "**latest** [DR-4705-TX](https://www.fema.gov/disaster/4705)" in out
    # provenance must say this is sample data, not live, and not offer a citation
    assert "SAMPLE DATA" in out and "Amount (sample)" in out and "_Data: bundled SAMPLE" in out
    assert "not citable" in out
    assert "live OpenFEMA (" not in out and "live OpenFEMA, fetched" not in out
    # compact: provenance + sources are two lines, not two blocks
    assert "**Data provenance**" not in out and "**Sources**" not in out
    assert len(out) < 1300


def test_demo_conversation_follow_ups(atlas):
    atlas.respond("u1", TRAVIS_Q)
    cmp = atlas.respond("u1", "compare Harris")
    assert "Travis County vs Harris County, TX" in cmp
    assert "as much per person as" in cmp.splitlines()[2]
    uri = atlas.respond("u1", "just Winter Storm Uri")
    assert "Travis County vs Harris County" in uri  # comparison is remembered
    assert "Winter Storm Uri (DR-4586-TX, EM-3554-TX) only" in uri
    back = atlas.respond("u1", "all disasters")
    assert "since 2005" in back and "Winter Storm Uri" not in back


def test_memory_is_per_sender(atlas):
    atlas.respond("alice", TRAVIS_Q)
    atlas.respond("bob", "How much FEMA aid has Harris County TX received?")
    alice = atlas.respond("alice", "just Winter Storm Uri")
    bob = atlas.respond("bob", "just Winter Storm Uri")
    assert alice.startswith("### Travis County, TX")
    assert bob.startswith("### Harris County, TX")
    carol = atlas.respond("carol", "compare Harris")
    assert "Compare with what?" in carol


def test_switch_county_and_since(atlas):
    atlas.respond("u", TRAVIS_Q)
    out = atlas.respond("u", "what about Galveston?")
    assert out.startswith("### Galveston County, TX")
    out = atlas.respond("u", "since 2010")
    assert "Galveston County, TX: FEMA aid since 2010" in out


def test_unknown_county_and_disaster(atlas):
    out = atlas.respond("u", "How much FEMA aid has Lubbock County TX received?")
    assert "no FEMA aid records" in out and "only covers Texas" in out
    atlas.respond("u2", TRAVIS_Q)
    out = atlas.respond("u2", "just the zombie apocalypse")
    assert "couldn't match" in out


def test_ambiguous_disaster_lists_options(atlas):
    atlas.respond("u", TRAVIS_Q)
    out = atlas.respond("u", "just severe winter storm")
    assert "Which one?" in out and "DR-4705-TX" in out and "DR-4586-TX" in out


def test_help_reset_sources(atlas):
    assert "Aid Atlas" in atlas.respond("u", "help")
    atlas.respond("u", TRAVIS_Q)
    assert "cleared" in atlas.respond("u", "reset")
    assert "Which county?" in atlas.respond("u", "just Winter Storm Uri")
    assert "totalApprovedIhpAmount" in atlas.respond("u", "sources")


def test_memory_ttl_and_lru():
    mem = ConversationMemory(ttl_seconds=60, max_senders=2)
    mem.put("a", ConversationContext(county="Travis", state="TX"))
    mem.put("b", ConversationContext(county="Harris", state="TX"))
    mem.put("c", ConversationContext(county="Bexar", state="TX"))
    assert mem.get("a").county is None  # evicted
    assert mem.get("c").county == "Bexar"
    stale = ConversationContext(county="Dallas", state="TX")
    mem.put("d", stale)
    stale.updated_at = time.time() - 3600
    assert mem.get("d").county is None  # expired
