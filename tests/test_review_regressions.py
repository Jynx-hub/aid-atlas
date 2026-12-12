"""Regression tests for bugs found in the Dec 12 review (docs/REVIEW.md, bugs table)."""

import asyncio
import logging

import httpx
from uagents_core.contrib.protocols.chat import ChatMessage, EndSessionContent, TextContent

from aid_atlas.agent import handle_chat_message
from aid_atlas.openfema import OpenFemaClient
from aid_atlas.parser import Intent, parse
from aid_atlas.sources import AidRepository


class FakeCtx:
    def __init__(self):
        self.sent = []
        self.logger = logging.getLogger("fake-ctx")

    async def send(self, to, msg):
        self.sent.append((to, msg))

    def replies(self):
        return [m.text() for _, m in self.sent if isinstance(m, ChatMessage)]


# B-01: a lowercase / comma state after the county word was ignored -> Texas numbers shown
def test_lowercase_state_after_county_is_used():
    assert parse("jefferson county, al").state == "AL"
    assert parse("jefferson county al").state == "AL"
    assert parse("harris county ga").state == "GA"
    assert parse("montgomery county md since 2010").state == "MD"
    assert parse("Washington County, wa").state == "WA"
    assert parse("travis county, ok").state == "OK"
    # ordinary words without a comma are still not states
    assert parse("travis county in 2021").state is None
    assert parse("Travis County or Harris County").state is None


def test_lowercase_state_does_not_fall_back_to_texas(atlas):
    reply = atlas.respond("u", "jefferson county, al")
    assert "Jefferson County, AL" in reply
    assert "Jefferson County, TX" not in reply


# B-02: an online load that fell back to the sample was memoized forever
def test_degraded_state_load_is_retried(tmp_path, monkeypatch):
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] <= 5:  # every dataset fails on the first load
            return httpx.Response(503)
        return httpx.Response(200, json={"metadata": {}, req.url.path.rsplit("/", 1)[1]: []})

    client = OpenFemaClient(tmp_path / "c", http=httpx.Client(transport=httpx.MockTransport(handler)))
    repo = AidRepository(client)
    assert repo.load_state("TX").any_sample
    assert repo.load_state("TX").any_sample  # within the retry window: memoized, no new calls
    assert calls["n"] == 5
    monkeypatch.setattr(AidRepository, "DEGRADED_RETRY_SECONDS", 0)
    repo._memo.clear()
    repo.load_state("TX")
    assert not repo.load_state("TX").any_sample  # API healthy again -> live data
    assert calls["n"] == 10


# B-03: "compare Travis and Harris" became one county named "Travis Harris"
def test_compare_two_bare_names_in_one_message():
    q = parse("compare Travis and Harris")
    assert (q.intent, q.county, q.compare_county) == (Intent.COMPARE, "Travis", "Harris")
    q = parse("compare Bexar & Dallas TX since 2010")
    assert (q.county, q.compare_county, q.state, q.since_year) == ("Bexar", "Dallas", "TX", 2010)


def test_compare_two_bare_names_answers(atlas):
    assert "Travis County vs Harris County" in atlas.respond("u", "compare Travis and Harris")


# B-04: ranking questions produced "Which state is which Texas County in?"
def test_ranking_question_gets_a_clear_reply(atlas):
    for text in ("which Texas county got the most FEMA aid?",
                 "Which county in Texas received the most aid per person?",
                 "top 5 counties in Texas"):
        assert parse(text).intent == Intent.RANKING, text
        reply = atlas.respond("u", text)
        assert "Which County" not in reply and "which Texas County" not in reply
        assert "| 1 | Harris |" in reply or "| 1 | Galveston |" in reply  # a real ranking now


# B-05 / B-06: blank text got a silent ack; EndSession wiped memory before the text was answered
def test_blank_text_gets_a_reply(atlas):
    ctx = FakeCtx()
    asyncio.run(handle_chat_message(ctx, "s", ChatMessage(content=[TextContent(text="   ")]), atlas))
    assert ctx.replies() and "Aid Atlas" in ctx.replies()[0]


def test_end_session_applies_after_answering(atlas):
    ctx = FakeCtx()
    asyncio.run(handle_chat_message(ctx, "s", ChatMessage(content=[TextContent(text="Travis County TX")]), atlas))
    msg = ChatMessage(content=[TextContent(text="compare Harris"), EndSessionContent()])
    asyncio.run(handle_chat_message(ctx, "s", msg, atlas))
    assert "Travis County vs Harris County" in ctx.replies()[-1]
    assert atlas.memory.get("s").county is None


# B-07: a comparison collapsed to "no records" when only the first county had none
def test_comparison_kept_when_one_county_has_no_data_for_filter(atlas):
    atlas.respond("u", "Travis County TX")
    atlas.respond("u", "compare Harris")
    reply = atlas.respond("u", "just Hurricane Harvey")  # sample: Harris has Harvey rows, Travis none
    assert "Travis County vs Harris County" in reply
    assert "I found no FEMA aid records" not in reply
    # an unknown county (typo) in a comparison is still reported, not shown as $0
    atlas.respond("v", "Travis County TX")
    assert "I found no FEMA aid records" in atlas.respond("v", "compare Foobar")


# B-08: a future year produced a misleading "the sample only covers ..." message
def test_future_year_is_rejected(atlas):
    atlas.respond("u", "Travis County TX")
    assert "in the future" in atlas.respond("u", "since 2099")
    assert "since 2005" in atlas.respond("u", "Travis County TX")  # context unchanged


# B-09: raw user text was echoed into markdown (links/HTML, unbounded length)
def test_echoed_user_text_is_sanitized(atlas):
    atlas.respond("u", "Travis County TX")
    reply = atlas.respond("u", "just [click me](http://evil.example) <script>x</script>")
    assert "](" not in reply.split("Try a name")[0]
    assert "<script>" not in reply
    reply = atlas.respond("u", "just " + "z" * 5000)
    assert len(reply) < 400
