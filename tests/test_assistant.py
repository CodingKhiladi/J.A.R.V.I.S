import asyncio
import datetime as dt
import time

from backend import assistant, skills


def ask(text):
    return asyncio.run(skills.run_skills(text))


def test_next_clock():
    now = dt.datetime(2026, 1, 1, 10, 0)
    assert assistant.next_clock(5, 0, "pm", now).hour == 17
    assert assistant.next_clock(9, 0, "am", now).day == 2
    assert assistant.next_clock(11, 30, None, now).hour == 11
    assert assistant.next_clock(3, 0, None, now).hour == 15
    assert assistant.next_clock(13, 0, "pm", now) is None


def test_remind_in_and_due(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    r = ask("remind me to call mom in 10 minutes")
    assert r.skill == "reminder" and "call mom" in r.text
    assert assistant.due() == []
    assert assistant.due(time.time() + 700)[0]["text"] == "call mom"
    assert assistant.pending() == []


def test_remind_at_both_forms(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    assert "submit the report" in ask("remind me to submit the report at 5:30 pm").text
    assert "stretch" in ask("remind me at 7 pm to stretch").text
    assert len(assistant.pending()) == 2
    assert "2" in ask("what are my reminders").text
    assert "Cleared 2" in ask("clear my reminders").text


def test_focus_does_not_hijack_questions(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    assert ask("how do I focus better") is None or ask("how do I focus better").skill != "focus"
