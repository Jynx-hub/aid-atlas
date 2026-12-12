"""Fetch.ai uAgents wrapper: exposes AidAtlas over the ASI:One-compatible chat protocol.

This is the only module that imports ``uagents``. All answers come from
``AidAtlas.respond(sender, text)``; the sender's agent address is the key for
per-sender conversation memory.

Modes
  Local (default):      no Agentverse/Almanac registration, HTTP endpoint on 127.0.0.1.
  Agentverse (mailbox): set AGENT_SEED_PHRASE and AGENT_MAILBOX=1, then connect the
                        mailbox from the agent inspector link printed at startup.
                        See README "Registering on Agentverse / ASI:One".

Run: python -m aid_atlas.agent   (or: make run-agent)
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from uagents import Agent, Context, Protocol
from uagents.registration import AgentRegistrationPolicy
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    StartSessionContent,
    TextContent,
    chat_protocol_spec,
)

from . import profile
from .config import PROJECT_ROOT, Settings
from .engine import AidAtlas

log = logging.getLogger("aid_atlas.agent")

AGENT_NAME = "aid-atlas"
# Public, NON-SECRET seed used only for local runs so the address is stable between
# restarts. Never use it for an Agentverse listing: anyone could impersonate the agent.
LOCAL_DEV_SEED = "aid-atlas local development seed - not for registration"
# The user-facing profile doc is what Agentverse shows on the agent page (not the developer README).
README_PATH = PROJECT_ROOT / "docs" / "AGENT_PROFILE.md"


class LocalOnlyRegistration(AgentRegistrationPolicy):
    """No-op registration: local mode never registers with the Almanac or Agentverse."""

    async def register(self, *args: Any, **kwargs: Any) -> None:  # noqa: D401
        return None


class SeenMessages:
    """Small LRU of (sender, msg_id): a redelivered ChatMessage is acked again but answered once."""

    def __init__(self, max_size: int = 4096) -> None:
        self.max_size = max_size
        self._seen: OrderedDict[tuple[str, str], None] = OrderedDict()
        self._lock = threading.Lock()

    def first_time(self, sender: str, msg_id: Any) -> bool:
        key = (sender, str(msg_id))
        with self._lock:
            if key in self._seen:
                self._seen.move_to_end(key)
                return False
            self._seen[key] = None
            while len(self._seen) > self.max_size:
                self._seen.popitem(last=False)
            return True


SEEN = SeenMessages()


def make_reply(text: str) -> ChatMessage:
    return ChatMessage(
        timestamp=datetime.now(timezone.utc),
        msg_id=uuid4(),
        content=[TextContent(type="text", text=text)],
    )


async def handle_chat_message(ctx: Any, sender: str, msg: ChatMessage, engine: AidAtlas,
                              seen: SeenMessages | None = None) -> None:
    """Ack, answer each text item, and end the session if the client asked to.

    ``ctx`` only needs ``send`` and ``logger``, so tests pass a fake context. A message
    redelivered with the same ``msg_id`` is acknowledged again but not answered twice.
    """
    await ctx.send(sender, ChatAcknowledgement(timestamp=datetime.now(timezone.utc),
                                               acknowledged_msg_id=msg.msg_id))
    if not (seen or SEEN).first_time(sender, msg.msg_id):
        return
    texts: list[str] = []
    end_session = False
    for item in msg.content:
        if isinstance(item, StartSessionContent) and not any(isinstance(c, TextContent) for c in msg.content):
            texts.append("hello")  # greeting with example prompts
        elif isinstance(item, TextContent) and item.text.strip():
            texts.append(item.text)
        elif isinstance(item, EndSessionContent):
            end_session = True
    if not texts and not end_session and any(isinstance(c, TextContent) for c in msg.content):
        texts.append("help")  # blank text: answer with help instead of a silent ack
    for text in texts:
        try:
            reply = await asyncio.to_thread(engine.respond, sender, text)
        except Exception:  # never leave the user hanging
            ctx.logger.exception("aid-atlas failed to answer")
            reply = "Sorry, something went wrong while looking that up. Please try again in a moment."
        await ctx.send(sender, make_reply(reply))
    if end_session:  # after answering, so "compare Harris" + EndSession still uses the context
        engine.memory.reset(sender)


def build_protocol(engine: AidAtlas) -> Protocol:
    proto = Protocol(spec=chat_protocol_spec)

    @proto.on_message(ChatMessage)
    async def on_chat(ctx: Context, sender: str, msg: ChatMessage) -> None:
        await handle_chat_message(ctx, sender, msg, engine)

    @proto.on_message(ChatAcknowledgement)
    async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement) -> None:
        ctx.logger.debug(f"ack from {sender} for {msg.acknowledged_msg_id}")

    return proto


def build_agent(engine: AidAtlas | None = None, env: dict[str, str] | None = None) -> Agent:
    env = dict(os.environ) if env is None else env
    engine = engine or AidAtlas.from_settings(Settings.from_env(env))
    port = int(env.get("AGENT_PORT", "8001"))
    seed = env.get("AGENT_SEED_PHRASE", "").strip()
    mailbox = bool(seed) and env.get("AGENT_MAILBOX", "").strip().lower() in {"1", "true", "yes", "on"}

    common: dict[str, Any] = dict(
        name=AGENT_NAME,
        port=port,
        description=profile.DESCRIPTION,
        readme_path=str(README_PATH) if Path(README_PATH).exists() else None,
        metadata={"display_name": profile.DISPLAY_NAME, "keywords": list(profile.KEYWORDS),
                  "example_prompts": list(profile.EXAMPLE_PROMPTS)},
    )
    if mailbox:
        agent = Agent(seed=seed, mailbox=True, publish_agent_details=True, **common)
    else:
        agent = Agent(
            seed=seed or LOCAL_DEV_SEED,
            endpoint=[f"http://127.0.0.1:{port}/submit"],
            registration_policy=LocalOnlyRegistration(),
            publish_agent_details=False,
            report_events=False,
            mark_inactive_on_shutdown=False,
            **common,
        )
    agent.include(build_protocol(engine), publish_manifest=mailbox)

    @agent.on_event("startup")
    async def announce(ctx: Context) -> None:
        mode = "Agentverse mailbox" if mailbox else "LOCAL (not registered)"
        ctx.logger.info(f"Aid Atlas up | mode={mode} | address={agent.address} | port={port}")
        if not mailbox:
            ctx.logger.info("Local mode: chat with `python -m aid_atlas.cli`, or set AGENT_SEED_PHRASE + "
                            "AGENT_MAILBOX=1 to connect to Agentverse (see README).")

    return agent


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    agent = build_agent()
    max_seconds = float(os.environ.get("AID_ATLAS_RUN_SECONDS", "0") or 0)
    if max_seconds > 0:  # used for smoke tests: run, then exit cleanly

        @agent.on_event("startup")
        async def schedule_stop(ctx: Context) -> None:
            async def stop() -> None:
                await asyncio.sleep(max_seconds)
                ctx.logger.info(f"AID_ATLAS_RUN_SECONDS={max_seconds:g} reached, stopping.")
                for task in asyncio.all_tasks():
                    if task is not asyncio.current_task():
                        task.cancel()

            asyncio.get_running_loop().create_task(stop())

    agent.run()


if __name__ == "__main__":
    main()
