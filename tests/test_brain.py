"""AI brain tests with a fake Anthropic client (no network, no API key needed)."""

import asyncio
from types import SimpleNamespace

from backend.brain import Brain


class FakeMessages:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        text, stop = self.replies.pop(0)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason=stop)


def make_brain(replies):
    brain = Brain()
    fake = FakeMessages(replies)
    brain._client = SimpleNamespace(beta=SimpleNamespace(messages=fake))
    brain.available = True
    return brain, fake


def test_request_shape_and_history():
    brain, fake = make_brain([("Paris, Boss.", "end_turn"), ("About two million people.", "end_turn")])
    assert asyncio.run(brain.ask("s1", "Capital of France?")) == "Paris, Boss."
    asyncio.run(brain.ask("s1", "How many people live there?"))

    first, second = fake.calls
    assert first["model"] == "claude-opus-5-5"
    assert first["output_config"] == {"effort": "low"}
    assert first["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in first["betas"]
    assert first["messages"][-1]["role"] == "system"  # volatile time goes last
    roles = [m["role"] for m in second["messages"]]
    assert roles == ["user", "assistant", "user", "system"]
    assert second["messages"][1]["content"] == "Paris, Boss."


def test_refusal_is_spoken_politely_and_not_stored():
    brain, fake = make_brain([("", "refusal")])
    assert "can't help" in asyncio.run(brain.ask("s2", "something"))
    assert len(brain._history["s2"]) == 0


def test_sessions_are_separate_and_resettable():
    brain, fake = make_brain([("a", "end_turn"), ("b", "end_turn")])
    asyncio.run(brain.ask("x", "hi"))
    asyncio.run(brain.ask("y", "hi"))
    assert len(fake.calls[1]["messages"]) == 2  # y sees no history from x
    brain.reset("x")
    assert "x" not in brain._history
