"""uAgents wrapper tests: no network, no server. The handler is driven with a fake context."""

import asyncio
import logging
import subprocess
import sys

from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    StartSessionContent,
    TextContent,
)

from aid_atlas.agent import LOCAL_DEV_SEED, build_agent, handle_chat_message

from .conftest import TRAVIS_Q


class FakeCtx:
    def __init__(self):
        self.sent = []
        self.logger = logging.getLogger("fake-ctx")

    async def send(self, to, msg):
        self.sent.append((to, msg))


def _chat(*content):
    return ChatMessage(content=list(content))


def test_chat_handler_acks_then_answers_with_memory(atlas):
    ctx = FakeCtx()
    sender = "agent1qfakeuseraddress"
    m1 = _chat(TextContent(text=TRAVIS_Q))
    asyncio.run(handle_chat_message(ctx, sender, m1, atlas))
    asyncio.run(handle_chat_message(ctx, sender, _chat(TextContent(text="compare Harris")), atlas))

    ack, reply1, ack2, reply2 = (m for _, m in ctx.sent)
    assert isinstance(ack, ChatAcknowledgement) and ack.acknowledged_msg_id == m1.msg_id
    assert isinstance(reply1, ChatMessage) and "Travis County, TX" in reply1.text()
    assert isinstance(ack2, ChatAcknowledgement)
    assert "Travis County vs Harris County" in reply2.text()
    assert all(to == sender for to, _ in ctx.sent)


def test_start_session_gets_help_and_end_session_clears_memory(atlas):
    ctx = FakeCtx()
    asyncio.run(handle_chat_message(ctx, "s", _chat(StartSessionContent()), atlas))
    assert "Aid Atlas" in ctx.sent[-1][1].text()
    asyncio.run(handle_chat_message(ctx, "s", _chat(TextContent(text=TRAVIS_Q)), atlas))
    asyncio.run(handle_chat_message(ctx, "s", _chat(EndSessionContent()), atlas))
    assert atlas.memory.get("s").county is None


def test_handler_survives_engine_errors(atlas, monkeypatch):
    monkeypatch.setattr(atlas, "answer", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    ctx = FakeCtx()
    asyncio.run(handle_chat_message(ctx, "s", _chat(TextContent(text="hi")), atlas))
    assert "something went wrong" in ctx.sent[-1][1].text()


def test_build_agent_local_mode_includes_chat_protocol(atlas):
    loop = asyncio.new_event_loop()  # uagents.Agent() binds to the current loop
    asyncio.set_event_loop(loop)
    try:
        _check_local_agent(atlas)
    finally:
        asyncio.set_event_loop(None)
        loop.close()


def _check_local_agent(atlas):
    agent = build_agent(atlas, env={"AGENT_PORT": "8765"})
    assert agent.name == "aid-atlas"
    assert agent.address.startswith("agent1")
    names = {p.name for p in agent.protocols.values()}
    assert "AgentChatProtocol" in names
    # deterministic local address from the public dev seed (not used for registration)
    again = build_agent(atlas, env={"AGENT_PORT": "8765"})
    assert again.address == agent.address
    assert LOCAL_DEV_SEED


def test_cli_demo_runs_offline_and_exits(tmp_path):
    env = {"AID_ATLAS_OFFLINE": "1", "AID_ATLAS_CACHE_DIR": str(tmp_path), "AID_ATLAS_STATE_DIR": str(tmp_path / "s"),
           "PATH": "/usr/bin:/bin"}
    proc = subprocess.run([sys.executable, "-m", "aid_atlas.cli", "--demo"], capture_output=True,
                          text=True, env=env, timeout=120)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.count("SAMPLE DATA") == 3
    assert "Winter Storm Uri (DR-4586-TX, EM-3554-TX) only" in proc.stdout
