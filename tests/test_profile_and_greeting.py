"""Agentverse profile text, greeting, help and limitations reply."""

import asyncio
import logging

from uagents_core.contrib.protocols.chat import ChatMessage, StartSessionContent

from aid_atlas import profile
from aid_atlas.agent import README_PATH, build_agent, handle_chat_message
from aid_atlas.config import PROJECT_ROOT
from aid_atlas.parser import Intent, parse


class FakeCtx:
    def __init__(self):
        self.sent = []
        self.logger = logging.getLogger("fake-ctx")

    async def send(self, to, msg):
        self.sent.append((to, msg))


def test_profile_text_is_complete_and_in_sync_with_docs():
    assert len(profile.EXAMPLE_PROMPTS) == 5
    assert 60 < len(profile.DESCRIPTION) <= 300
    assert {"FEMA", "OpenFEMA", "county"} <= set(profile.KEYWORDS)
    page = README_PATH.read_text()
    readme = (PROJECT_ROOT / "README.md").read_text()
    assert README_PATH.name == "AGENT_PROFILE.md"
    for prompt in profile.EXAMPLE_PROMPTS:
        assert prompt in page, prompt
        assert prompt in readme, prompt
        assert prompt in profile.GREETING
    assert "Steven" not in page  # user-facing: no setup chores
    assert "AGENT_SEED_PHRASE" not in page


def test_every_example_prompt_gets_a_real_answer(atlas):
    for prompt in profile.EXAMPLE_PROMPTS:
        reply = atlas.respond(f"s-{prompt[:10]}", prompt)
        assert reply.startswith("###") or "I found no FEMA aid records" in reply, (prompt, reply[:200])


def test_greeting_intents():
    for text in ("hi", "Hello!", "hey there", "who are you?", "what is Aid Atlas"):
        assert parse(text).intent == Intent.GREETING, text
    for text in ("thanks!", "thank you so much", "ok"):
        assert parse(text).intent == Intent.THANKS, text
    # a greeting followed by a real question is the question
    assert parse("hi, how much aid did Travis County TX get?").intent == Intent.SUMMARY


def test_greeting_and_limits_replies(atlas):
    hello = atlas.respond("u", "hi")
    assert hello.startswith("Hi, I'm **Aid Atlas**") and hello.count("\n- *") == 5
    for text in ("what can't you do?", "What can’t you do", "limitations", "is this accurate?"):
        assert parse(text).intent == Intent.LIMITS, text
    limits = atlas.respond("u", "what can't you do?")
    for phrase in ("Counties only", "SBA", "inflation", "1-800-621-3362", "never your message text"):
        assert phrase in limits
    assert "Glad to help" in atlas.respond("u", "thanks")
    assert "what can't you do?" in atlas.respond("u", "help")


def test_start_session_greets_with_example_prompts(atlas):
    ctx = FakeCtx()
    asyncio.run(handle_chat_message(ctx, "s", ChatMessage(content=[StartSessionContent()]), atlas))
    reply = ctx.sent[-1][1].text()
    assert reply.startswith("Hi, I'm **Aid Atlas**") and profile.EXAMPLE_PROMPTS[1] in reply


def test_agent_publishes_profile_fields(atlas):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        agent = build_agent(atlas, env={"AGENT_PORT": "8766"})
        assert agent._description == profile.DESCRIPTION
        assert agent._readme and "## Try it" in agent._readme
        assert agent.metadata["keywords"] == list(profile.KEYWORDS)
        assert agent.metadata["example_prompts"] == list(profile.EXAMPLE_PROMPTS)
    finally:
        asyncio.set_event_loop(None)
        loop.close()
