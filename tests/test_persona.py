"""The friend personality: mood tags, learned facts, and chat going to the AI."""

import asyncio

import pytest

from backend import main, persona


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))


def test_parse_mood_and_facts():
    text, mood, facts = persona.parse(
        "[mood: amused] Bro, you burnt Maggi? Legend. [remember: They can't cook]")
    assert text == "Bro, you burnt Maggi? Legend."
    assert mood == "amused"
    assert facts == ["They can't cook"]


def test_parse_without_tags_and_unknown_mood():
    assert persona.parse("Just text.") == ("Just text.", None, [])
    assert persona.parse("[mood: hangry] Feed me.")[1] is None


def test_remember_skips_duplicates_and_forget():
    assert persona.remember(["Their name is Dev", "They like anime."]) == ["Their name is Dev", "They like anime"]
    assert persona.remember(["their name is dev"]) == []
    assert persona.facts() == ["Their name is Dev", "They like anime"]
    assert "Their name is Dev" in persona.context()
    assert persona.forget() == 2
    assert persona.facts() == []


class Friend:
    model = "llama3.1:8b"
    available = True

    def __init__(self, raw):
        self.raw, self.asked = raw, []

    async def refresh(self, force=False):
        return True

    async def ask(self, session, text):
        self.asked.append(text)
        return self.raw

    def reset(self, session):
        pass


def test_chat_goes_to_the_friend_and_learns(monkeypatch):
    friend = Friend("[mood: excited] No way, congrats! [remember: They got an internship]")
    monkeypatch.setattr(main, "local_brain", friend)
    reply = asyncio.run(main.handle("hey guess what, I got the internship", "s"))
    assert friend.asked == ["hey guess what, I got the internship"]  # not the canned greeting
    assert reply.text == "No way, congrats!"
    assert reply.extra["mood"] == "excited"
    assert persona.facts() == ["They got an internship"]


def test_commands_still_beat_the_friend(monkeypatch):
    friend = Friend("[mood: calm] hi")
    monkeypatch.setattr(main, "local_brain", friend)
    assert asyncio.run(main.handle("what is 2 + 2", "s")).skill == "math"
    assert friend.asked == []


def test_what_do_you_know_about_me():
    persona.remember(["They love biryani"])
    reply = asyncio.run(main.handle("what do you know about me", "s"))
    assert "biryani" in reply.text


def test_do_tags_are_stripped_and_listed():
    raw = "[mood: calm] On it, Boss. [do: set volume to 40] [do: take a screenshot] [do: a] [remember: Likes quiet]"
    text, mood, facts = persona.parse(raw)
    assert text == "On it, Boss." and facts == ["Likes quiet"]
    assert persona.actions(raw) == ["set volume to 40", "take a screenshot"]
