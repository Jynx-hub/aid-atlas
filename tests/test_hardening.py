"""Hardening: rate limit + concurrency guard, persistent memory, usage counter, reply budget, logging."""

import asyncio
import json
import logging
import threading
import time
from datetime import datetime, timezone

import httpx
from uagents_core.contrib.protocols.chat import ChatMessage, TextContent

from aid_atlas.agent import SenderGuard, handle_chat_message
from aid_atlas.config import Settings
from aid_atlas.engine import AidAtlas, ConversationContext, ConversationMemory, Reply
from aid_atlas.formatter import WARMING_TEXT
from aid_atlas.models import WARMING_NOTE, DisasterFilter
from aid_atlas.openfema import OpenFemaClient
from aid_atlas.population import BundledPopulation
from aid_atlas.sources import AidRepository
from aid_atlas.usage import UsageCounter

from .conftest import TRAVIS_Q


class FakeCtx:
    def __init__(self):
        self.sent = []
        self.logger = logging.getLogger("fake-ctx")

    async def send(self, to, msg):
        self.sent.append((to, msg))

    def replies(self):
        return [m.text() for _, m in self.sent if isinstance(m, ChatMessage)]


def _msg(text):
    return ChatMessage(content=[TextContent(text=text)])


# -- rate limit / concurrency ----------------------------------------------------------------


def test_rate_limit_window():
    g = SenderGuard(rate_per_minute=2)
    assert g.retry_after("a", now=0) == 0 and g.retry_after("a", now=1) == 0
    assert g.retry_after("a", now=2) == 58  # third within the minute: wait for the first to age out
    assert g.retry_after("b", now=2) == 0  # other senders are unaffected
    assert g.retry_after("a", now=60) == 0


def test_handler_rate_limits_and_counts_it(atlas, tmp_path):
    ctx, guard, usage = FakeCtx(), SenderGuard(rate_per_minute=2), UsageCounter(tmp_path / "u.json")

    async def run():
        for text in ("Travis County TX", "compare Harris", "just Winter Storm Uri"):
            await handle_chat_message(ctx, "s", _msg(text), atlas, guard=guard, usage=usage)

    asyncio.run(run())
    replies = ctx.replies()
    assert len(replies) == 3 and "faster than I can answer" in replies[2]
    assert usage.summary()["intents"] == {"summary": 1, "compare": 1, "rate_limited": 1}


def test_same_sender_messages_are_answered_in_order(atlas):
    ctx, guard = FakeCtx(), SenderGuard(rate_per_minute=100)

    async def run():
        await asyncio.gather(*(handle_chat_message(ctx, "s", _msg(t), atlas, guard=guard)
                               for t in ("Travis County TX", "compare Harris", "just Winter Storm Uri")))

    asyncio.run(run())
    first, second, third = ctx.replies()
    assert first.startswith("### Travis County, TX")
    assert second.startswith("### Travis County vs Harris County")
    assert "Winter Storm Uri" in third.splitlines()[0]


def test_concurrent_lookups_are_capped(atlas, monkeypatch):
    running = {"now": 0, "max": 0}
    lock = threading.Lock()

    def slow_answer(sender, text):
        with lock:
            running["now"] += 1
            running["max"] = max(running["max"], running["now"])
        time.sleep(0.05)
        with lock:
            running["now"] -= 1
        return Reply("ok", "summary")

    monkeypatch.setattr(atlas, "answer", slow_answer)
    ctx, guard = FakeCtx(), SenderGuard(rate_per_minute=100, max_concurrent=2)

    async def run():
        await asyncio.gather(*(handle_chat_message(ctx, f"s{i}", _msg("hi"), atlas, guard=guard) for i in range(6)))

    asyncio.run(run())
    assert len(ctx.replies()) == 6 and running["max"] == 2


# -- persistent memory -------------------------------------------------------------------------


def test_memory_survives_restart_without_storing_addresses(tmp_path):
    store = tmp_path / "memory.json"
    mem = ConversationMemory(store=store)
    uri = DisasterFilter("Winter Storm Uri (DR-4586-TX)", frozenset({4586, 3554}))
    mem.put("agent1qsecretaddress", ConversationContext("Travis", "TX", ["Harris"], 2010, uri, "PA"))
    raw = store.read_text()
    assert "agent1qsecretaddress" not in raw
    again = ConversationMemory(store=store).get("agent1qsecretaddress")
    assert (again.county, again.state, again.compare, again.since_year, again.program) == \
        ("Travis", "TX", ["Harris"], 2010, "PA")
    assert again.disaster == uri
    mem.reset("agent1qsecretaddress")
    assert ConversationMemory(store=store).get("agent1qsecretaddress").county is None


def test_memory_store_drops_expired_and_ignores_corrupt_files(tmp_path):
    store = tmp_path / "memory.json"
    mem = ConversationMemory(ttl_seconds=60, store=store)
    mem.put("s", ConversationContext("Travis", "TX"))
    rows = json.loads(store.read_text())
    for row in rows.values():
        row["updated_at"] -= 3600
    store.write_text(json.dumps(rows))
    assert ConversationMemory(ttl_seconds=60, store=store).get("s").county is None
    store.write_text("{not json")
    assert ConversationMemory(store=store).get("s").county is None


def test_agent_engine_is_persistent_but_cli_engine_is_not(tmp_path, monkeypatch):
    settings = Settings.from_env()
    a = AidAtlas.from_settings(settings, persistent=True)
    a.respond("u", TRAVIS_Q)
    b = AidAtlas.from_settings(settings, persistent=True)  # "restart"
    assert b.respond("u", "compare Harris").startswith("### Travis County vs Harris County")
    assert (settings.state_dir / "memory.json").exists()
    assert "Compare with what?" in AidAtlas.from_settings(settings).respond("u", "compare Harris")


# -- usage counter ------------------------------------------------------------------------------


def test_usage_counter_counts_without_content(tmp_path):
    path = tmp_path / "usage.json"
    u = UsageCounter(path)
    d1 = datetime(2026, 12, 12, tzinfo=timezone.utc)
    d2 = datetime(2026, 12, 13, tzinfo=timezone.utc)
    u.record("agent1qalice", "summary", now=d1)
    u.record("agent1qalice", "compare", now=d1)
    u.record("agent1qbob", "summary", now=d1)
    u.record("agent1qalice", "ranking", now=d2)
    s = UsageCounter(path).summary()  # reloaded from disk
    assert s["questions"] == 4 and s["distinct_senders"] == 2
    assert s["days"] == {"2026-12-12": {"questions": 3, "distinct_senders": 2},
                         "2026-12-13": {"questions": 1, "distinct_senders": 1}}
    assert s["intents"] == {"summary": 2, "compare": 1, "ranking": 1}
    raw = path.read_text()
    assert "alice" not in raw and "bob" not in raw
    report = UsageCounter(path).report()
    assert "questions answered: 4" in report and "distinct senders:   2" in report


def test_usage_cli_report(tmp_path, monkeypatch, capsys):
    from aid_atlas import cli

    assert cli.main(["--usage"]) == 0
    assert "No questions recorded yet" in capsys.readouterr().out


# -- reply budget ---------------------------------------------------------------------------------


def _slow_client(tmp_path, delay):
    def handler(req):
        time.sleep(delay)
        return httpx.Response(200, json={"metadata": {}, req.url.path.rsplit("/", 1)[1]: []})

    return OpenFemaClient(tmp_path / "c", http=httpx.Client(transport=httpx.MockTransport(handler)))


def test_cold_cache_answers_from_sample_then_goes_live(tmp_path):
    repo = AidRepository(_slow_client(tmp_path, 0.1), reply_budget=0.05)
    started = time.monotonic()
    first = repo.load_state("TX")
    assert time.monotonic() - started < 0.4  # did not wait for all five datasets
    assert first.all_sample and all(p.note == WARMING_NOTE for p in first.provenance.values())
    second = repo.load_state("TX")  # a follow-up inside the budget window doesn't wait again
    assert second.all_sample
    repo.prefetch("TX").result(timeout=10)
    live = repo.load_state("TX")
    assert not live.any_sample


def test_warming_note_in_answers(tmp_path):
    repo = AidRepository(_slow_client(tmp_path, 0.2), reply_budget=0.01)
    atlas = AidAtlas(repo, BundledPopulation())
    out = atlas.respond("u", "Travis County TX")
    assert WARMING_TEXT in out and "SAMPLE" in out
    other = atlas.respond("v", "Orleans Parish LA")
    assert "still fetching live OpenFEMA data for Louisiana" in other


def test_warm_command_waits(tmp_path):
    repo = AidRepository(_slow_client(tmp_path, 0.02), reply_budget=0.001)
    assert not repo.load_state("TX", wait=True).any_sample


# -- logging ---------------------------------------------------------------------------------------


def test_logs_never_contain_message_text(atlas, caplog):
    caplog.set_level(logging.DEBUG)
    ctx = FakeCtx()
    secret = "my-phone-is-555-0199"
    asyncio.run(handle_chat_message(ctx, "s", _msg(f"Travis County TX {secret}"), atlas))
    asyncio.run(handle_chat_message(ctx, "s", _msg(f"compare Harris {secret}"), atlas))
    assert "intent=summary state=TX county=Travis" in caplog.text
    assert secret not in caplog.text and "compare Harris" not in caplog.text


def test_engine_errors_log_only_the_error_type(atlas, caplog, monkeypatch):
    def boom(sender, text):
        raise ValueError(f"bad input: {text}")

    monkeypatch.setattr(atlas, "answer", boom)
    caplog.set_level(logging.DEBUG)
    ctx = FakeCtx()
    asyncio.run(handle_chat_message(ctx, "s", _msg("private words here"), atlas))
    assert "failed to answer: ValueError" in caplog.text
    assert "private words" not in caplog.text
    assert "something went wrong" in ctx.replies()[0]
