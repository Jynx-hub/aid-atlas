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
import time
from collections import OrderedDict, deque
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
from .engine import AidAtlas, Reply
from .usage import UsageCounter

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


class SenderGuard:
    """Per-sender rate limit and one-at-a-time answering, plus a cap on concurrent engine calls.

    One sender's messages are answered in order (so two quick follow-ups can't race on the same
    conversation memory), at most ``rate_per_minute`` per sender per minute, and at most
    ``max_concurrent`` lookups run at once across all senders.
    """

    MAX_TRACKED = 10_000

    def __init__(self, rate_per_minute: int = 12, max_concurrent: int = 4, window: float = 60.0) -> None:
        self.rate_per_minute = rate_per_minute
        self.max_concurrent = max_concurrent
        self.window = window
        self._hits: dict[str, deque[float]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._slots: asyncio.Semaphore | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def retry_after(self, sender: str, now: float | None = None) -> float:
        """0 if this message may be answered (and counts it), else seconds until it may."""
        now = time.monotonic() if now is None else now
        hits = self._hits.setdefault(sender, deque())
        while hits and now - hits[0] >= self.window:
            hits.popleft()
        if len(hits) >= self.rate_per_minute:
            return self.window - (now - hits[0])
        hits.append(now)
        if len(self._hits) > self.MAX_TRACKED:  # forget idle senders
            for key in [k for k, v in self._hits.items() if not v or now - v[-1] >= self.window]:
                del self._hits[key]
        return 0.0

    def _bind(self) -> None:
        loop = asyncio.get_running_loop()
        if loop is not self._loop:  # asyncio primitives belong to one event loop
            self._loop, self._locks = loop, {}
            self._slots = asyncio.Semaphore(self.max_concurrent)

    def sender_lock(self, sender: str) -> asyncio.Lock:
        self._bind()
        if len(self._locks) > self.MAX_TRACKED:
            self._locks = {k: v for k, v in self._locks.items() if v.locked()}
        return self._locks.setdefault(sender, asyncio.Lock())

    def slot(self) -> asyncio.Semaphore:
        self._bind()
        assert self._slots is not None
        return self._slots


def rate_limited_text(seconds: float) -> str:
    return (f"You're sending questions faster than I can answer them well. Please wait about "
            f"{max(1, round(seconds))} seconds and ask again.")


def make_reply(text: str) -> ChatMessage:
    return ChatMessage(
        timestamp=datetime.now(timezone.utc),
        msg_id=uuid4(),
        content=[TextContent(type="text", text=text)],
    )


async def handle_chat_message(ctx: Any, sender: str, msg: ChatMessage, engine: AidAtlas,
                              seen: SeenMessages | None = None, guard: SenderGuard | None = None,
                              usage: UsageCounter | None = None) -> None:
    """Ack, answer each text item, and end the session if the client asked to.

    ``ctx`` only needs ``send`` and ``logger``, so tests pass a fake context. A message
    redelivered with the same ``msg_id`` is acknowledged again but not answered twice.
    Logs carry the intent, state and county only, never the message text.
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
    if texts and guard is not None:
        wait = guard.retry_after(sender)
        if wait > 0:
            ctx.logger.info("rate-limited a sender")
            if usage is not None:
                usage.record(sender, "rate_limited")
            await ctx.send(sender, make_reply(rate_limited_text(wait)))
            return
    if guard is None:
        await _answer_all(ctx, sender, texts, end_session, engine, usage)
        return
    async with guard.sender_lock(sender):  # one sender's messages are answered in order
        async with guard.slot():  # and only so many lookups run at once
            await _answer_all(ctx, sender, texts, end_session, engine, usage)


async def _answer_all(ctx: Any, sender: str, texts: list[str], end_session: bool, engine: AidAtlas,
                      usage: UsageCounter | None) -> None:
    for text in texts:
        started = time.monotonic()
        try:
            result = await asyncio.to_thread(engine.answer, sender, text)
        except Exception as exc:  # never leave the user hanging; log the error type, not the text
            ctx.logger.error(f"aid-atlas failed to answer: {type(exc).__name__}")
            result = Reply("Sorry, something went wrong while looking that up. Please try again in a moment.",
                           "error")
        ms = (time.monotonic() - started) * 1000
        ctx.logger.info(f"answered intent={result.intent} state={result.state or '-'} "
                        f"county={result.county or '-'} ms={ms:.0f}")
        if usage is not None:
            usage.record(sender, result.intent)
        await ctx.send(sender, make_reply(result.text))
    if end_session:  # after answering, so "compare Harris" + EndSession still uses the context
        engine.memory.reset(sender)


def build_protocol(engine: AidAtlas, guard: SenderGuard | None = None,
                   usage: UsageCounter | None = None) -> Protocol:
    proto = Protocol(spec=chat_protocol_spec)

    @proto.on_message(ChatMessage)
    async def on_chat(ctx: Context, sender: str, msg: ChatMessage) -> None:
        await handle_chat_message(ctx, sender, msg, engine, guard=guard, usage=usage)

    @proto.on_message(ChatAcknowledgement)
    async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement) -> None:
        ctx.logger.debug(f"ack from {sender} for {msg.acknowledged_msg_id}")

    return proto


def build_agent(engine: AidAtlas | None = None, env: dict[str, str] | None = None) -> Agent:
    env = dict(os.environ) if env is None else env
    settings = Settings.from_env(env)
    engine = engine or AidAtlas.from_settings(settings, persistent=True)
    guard = SenderGuard(settings.rate_per_minute, settings.max_concurrent)
    usage = UsageCounter(settings.state_dir / "usage.json")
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
    agent.include(build_protocol(engine, guard, usage), publish_manifest=mailbox)

    @agent.on_event("startup")
    async def announce(ctx: Context) -> None:
        mode = "Agentverse mailbox" if mailbox else "LOCAL (not registered)"
        ctx.logger.info(f"Aid Atlas up | mode={mode} | address={agent.address} | port={port}")
        if not mailbox:
            ctx.logger.info("Local mode: chat with `python -m aid_atlas.cli`, or set AGENT_SEED_PHRASE + "
                            "AGENT_MAILBOX=1 to connect to Agentverse (see README).")
        if engine.repo.online:  # warm the cache so the first real question is answered from live data
            for state in settings.prewarm_states:
                engine.repo.prefetch(state)
            ctx.logger.info(f"pre-warming live data for: {', '.join(settings.prewarm_states) or 'none'}")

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
