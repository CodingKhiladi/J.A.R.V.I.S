"""Offline tests for the skills engine and API (network skills are not called)."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from backend import skills


def run(text):
    return asyncio.run(skills.run_skills(text))


@pytest.fixture(autouse=True)
def temp_data(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))


@pytest.mark.parametrize(
    "spoken, expected",
    [
        ("2 + 2", 4),
        ("what is 12 times 7", 84),
        ("calculate 100 divided by 8", 12.5),
        ("what is 18% of 2450", 441),
        ("what's 2 to the power of 10", 1024),
        ("how much is 1,200 minus 450", 750),
        ("what is 9 squared", 81),
    ],
)
def test_safe_eval(spoken, expected):
    expr = spoken.split(" ", 2)[-1] if not spoken[0].isdigit() else spoken
    for prefix in ("what is ", "what's ", "calculate ", "how much is "):
        if spoken.startswith(prefix):
            expr = spoken[len(prefix):]
    assert skills.safe_eval(expr) == pytest.approx(expected)


@pytest.mark.parametrize("bad", ["__import__('os')", "2 ** 1000", "the capital of france", "", "x"])
def test_safe_eval_rejects(bad):
    with pytest.raises((ValueError, SyntaxError)):
        skills.safe_eval(bad)


def test_normalize_strips_wake_word():
    assert skills.normalize("Hey Jarvis, can you open YouTube?") == "open youtube"


def test_math_skill():
    reply = run("Jarvis what is 18% of 2450")
    assert reply.skill == "math" and "441" in reply.text


def test_time_and_date():
    assert run("what's the time").skill == "time"
    assert run("what is the date today").skill == "date"


def test_open_site():
    reply = run("open github")
    assert reply.action == {"type": "open_url", "url": "https://github.com"}
    assert run("open example.com").action["url"] == "https://example.com"


def test_unknown_site_falls_through():
    assert run("open the pod bay doors") is None


def test_youtube_and_google():
    assert "youtube.com/results?search_query=lofi+beats" in run("play lofi beats on youtube").action["url"]
    assert "google.com/search?q=python+tutorials" in run("search for python tutorials").action["url"]


def test_timer():
    reply = run("set a timer for 5 minutes")
    assert reply.action == {"type": "timer", "seconds": 300, "label": "5 minutes"}
    assert run("remind me in 1 hour").action["seconds"] == 3600


def test_notes_roundtrip():
    assert run("remember to call mom").skill == "notes"
    listed = run("what are my notes")
    assert "call mom" in listed.text
    assert run("clear my notes").text.startswith("Cleared 1")
    assert "don't have any notes" in run("read my notes").text


def test_joke_and_help():
    assert run("tell me a joke").skill == "joke"
    assert run("what can you do").skill == "help"


def test_weather_asks_for_city(monkeypatch):
    monkeypatch.delenv("JARVIS_CITY", raising=False)
    assert "Which city" in run("what's the weather").text


def test_unmatched_goes_to_brain():
    assert run("write me a poem about rain") is None


def test_api(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from backend import main

    main.brain.available = False
    client = TestClient(main.app)
    assert client.get("/api/status").json()["online"] is True
    data = client.post("/api/command", json={"text": "what is 6 times 7"}).json()
    assert data["reply"] == "That's 42." and data["skill"] == "math"
    data = client.post("/api/command", json={"text": "write me a poem"}).json()
    assert data["skill"] == "unknown"
    assert client.get("/").status_code == 200
    assert client.get("/app.js").status_code == 200
    assert client.post("/api/command", json={"text": ""}).status_code == 422
