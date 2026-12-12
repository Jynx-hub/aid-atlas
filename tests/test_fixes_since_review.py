"""Regression tests for review bugs B-11..B-14 (docs/REVIEW.md, logged as not fixed at review time)."""

import asyncio
import logging
from datetime import date

from uagents_core.contrib.protocols.chat import ChatAcknowledgement, ChatMessage, TextContent

from aid_atlas.agent import SeenMessages, handle_chat_message
from aid_atlas.analysis import summarize
from aid_atlas.geo import area_name, county_key, fold_accents, is_tribal_area
from aid_atlas.models import AidRecord, Declaration, Filters, StateData
from aid_atlas.normalize import declarations_from_rows
from aid_atlas.parser import parse
from aid_atlas.population import BundledPopulation


class FakeCtx:
    def __init__(self):
        self.sent = []
        self.logger = logging.getLogger("fake-ctx")

    async def send(self, to, msg):
        self.sent.append((to, msg))


# B-11: "Orleans Parish LA" was labelled "Orleans County, LA"
def test_area_word_follows_the_state():
    assert area_name("Orleans", "LA") == "Orleans Parish"
    assert area_name("Anchorage", "AK") == "Anchorage Borough"
    assert area_name("Travis", "TX") == "Travis County"
    assert area_name("Fairfax city", "VA") == "Fairfax city"


def test_parish_reply_says_parish(atlas):
    reply = atlas.respond("u", "Orleans Parish LA")
    assert "Orleans Parish, LA" in reply
    assert "Orleans County" not in reply


# B-12: accented letters were dropped ("Tr vis")
def test_accented_names_are_kept_and_matched(atlas):
    assert parse("Trávis County TX").county == "Trávis"
    assert parse("Doña Ana County NM").county == "Doña Ana"
    assert county_key("Doña Ana") == county_key("Dona Ana") == "donaana"
    assert fold_accents("Trávis") == "Travis"
    reply = atlas.respond("u", "Trávis County TX")
    assert reply.startswith("### Travis County, TX")


def test_saint_and_sainte_match():
    assert county_key("St. Louis") == county_key("Saint Louis")
    assert county_key("Ste. Genevieve") == county_key("Sainte Genevieve")


# B-13: tribal designated areas were counted as counties in the rank ("of 255 Texas counties")
def test_tribal_areas_detected_by_fips_and_name():
    assert is_tribal_area("Ysleta del Sur Pueblo (Indian Reservation)")
    assert is_tribal_area("Alabama Coushatta Tribe of Texas")
    assert is_tribal_area("Kickapoo Reservation")
    assert is_tribal_area("Anything", "000")
    assert not is_tribal_area("Indian River")  # a real Florida county
    rows = [{"disasterNumber": 1, "declarationDate": "2020-01-01", "state": "TX", "declarationType": "DR",
             "designatedArea": "Kickapoo Reservation", "fipsStateCode": "48", "fipsCountyCode": "000"}]
    d = declarations_from_rows(rows)[0]
    assert d.fips == "48000" and d.is_tribal


def test_rank_excludes_tribal_areas():
    decls = [Declaration(1, "DR-1-TX", "TX", c, "DR", date(2020, 1, 1), "Flood", "FLOODING", fips)
             for c, fips in (("Travis", "48453"), ("Harris", "48201"),
                             ("Alabama Coushatta Tribe of Texas", "48000"))]
    recs = [AidRecord("PA", "TX", "Travis", 1, 2020, 100.0, "pa_projects"),
            AidRecord("PA", "TX", "Harris", 1, 2020, 50.0, "pa_projects"),
            AidRecord("PA", "TX", "Alabama Coushatta Tribe of Texas", 1, 2020, 500.0, "pa_projects")]
    data = StateData("TX", decls, recs)
    s = summarize(data, "Travis", Filters(2005), BundledPopulation())
    assert (s.rank, s.rank_of) == (1, 2)  # the tribe's larger total is not a "county" above Travis
    assert s.state_total == 650.0  # but its aid still counts toward Texas


# B-14: the same ChatMessage delivered twice was answered twice
def test_redelivered_message_is_answered_once(atlas):
    ctx, seen = FakeCtx(), SeenMessages()
    msg = ChatMessage(content=[TextContent(text="Travis County TX")])
    asyncio.run(handle_chat_message(ctx, "s", msg, atlas, seen))
    asyncio.run(handle_chat_message(ctx, "s", msg, atlas, seen))
    kinds = [type(m) for _, m in ctx.sent]
    assert kinds == [ChatAcknowledgement, ChatMessage, ChatAcknowledgement]
    # a different sender reusing the id is a different message
    asyncio.run(handle_chat_message(ctx, "t", msg, atlas, seen))
    assert isinstance(ctx.sent[-1][1], ChatMessage)


def test_seen_messages_is_bounded():
    seen = SeenMessages(max_size=3)
    for i in range(5):
        assert seen.first_time("s", i)
    assert seen.first_time("s", 0)  # evicted long ago, so it counts as new
    assert not seen.first_time("s", 4)
