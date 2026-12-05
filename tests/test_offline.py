"""Tests for the offline features: device control, confirmations, the local
brain and the voice listener. Nothing here touches the real computer: device
commands are recorded instead of run, and audio is synthesised."""

import asyncio

import pytest

from backend import device, local_brain, main, skills, voice
from backend.brain import BrainUnavailable


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(device, "SCREENSHOT_DIR", tmp_path / "shots")
    monkeypatch.setattr(device, "MAC", True)
    monkeypatch.setattr(device, "WIN", False)
    main.pending.clear()


@pytest.fixture
def commands(monkeypatch):
    """Record every command a device skill would run."""
    ran = []

    def fake_run(cmd, timeout=10):
        ran.append(cmd)
        if cmd[:1] == ["osascript"] and "output volume of" in cmd[-1]:
            return "50"
        return ""

    monkeypatch.setattr(device, "run", fake_run)
    return ran


def say(text, session="test"):
    return asyncio.run(main.handle(text, session))


# --- Device control ---------------------------------------------------------------

def test_set_volume(commands):
    reply = say("set volume to 40")
    assert reply.skill == "volume"
    assert "40" in reply.text
    assert commands[-1][-1] == "set volume output volume 40"


def test_volume_up_reads_then_sets(commands):
    reply = say("turn the volume up")
    assert "60" in reply.text
    assert commands[-1][-1] == "set volume output volume 60"


def test_screenshot_saved(commands, tmp_path):
    reply = say("take a screenshot")
    assert reply.skill == "screenshot"
    assert commands[-1][0] == "screencapture"
    assert str(tmp_path / "shots") in commands[-1][-1]


def test_media_next(commands):
    assert say("next song").skill == "media"
    assert "next track" in commands[-1][-1]


def test_device_failure_is_explained(monkeypatch):
    def broken(cmd, timeout=10):
        raise device.DeviceError("osascript is not available on this computer")

    monkeypatch.setattr(device, "run", broken)
    reply = say("set volume to 10")
    assert reply.text.startswith("I couldn't do that")


def test_device_skills_win_over_web_search(commands):
    # "volume" must not be treated as a search or an AI question
    assert say("what's the volume").skill == "volume"


# --- Confirmation for risky actions -------------------------------------------------

def test_shutdown_needs_yes(commands):
    reply = say("shut down the computer")
    assert reply.to_dict()["confirm"] is True
    assert commands == []  # nothing happens yet
    done = say("yes")
    assert done.text == "Shutting down."
    assert "shut down" in commands[-1][-1]


def test_shutdown_cancelled(commands):
    say("restart the computer")
    assert say("no").text.startswith("Cancelled")
    assert commands == []


def test_confirmation_is_per_session(commands):
    say("shut down the computer", session="a")
    say("yes", session="b")
    assert commands == []


def test_something_else_drops_the_confirmation(commands):
    say("shut down the computer")
    say("set volume to 20")
    say("yes")
    assert not any("shut down" in c[-1] for c in commands)


# --- Local brain (Ollama) --------------------------------------------------------------

class FakeLocal:
    model = "llama3.2:latest"
    available = True

    def __init__(self):
        self.asked = []

    async def refresh(self, force=False):
        return True

    async def ask(self, session, text):
        self.asked.append(text)
        return "Offline answer."

    def reset(self, session):
        pass


class NoClaude:
    available = False

    async def ask(self, session, text):
        raise BrainUnavailable("no key")

    def reset(self, session):
        pass


def test_local_brain_answers_open_questions(monkeypatch):
    fake = FakeLocal()
    monkeypatch.setattr(main, "local_brain", fake)
    monkeypatch.setattr(main, "brain", NoClaude())
    reply = say("write me a haiku about rain")
    assert reply.skill == "ai" and reply.text == "Offline answer."
    assert main.brain_info() == ("local", "llama3.2:latest")


def test_no_ollama_reports_unavailable(monkeypatch):
    lb = local_brain.LocalBrain()
    monkeypatch.setattr(local_brain, "OLLAMA_URL", "http://127.0.0.1:9")  # nothing listens here
    with pytest.raises(BrainUnavailable):
        asyncio.run(lb.ask("s", "hello"))


# --- Voice listener -------------------------------------------------------------------

np = pytest.importorskip("numpy")


def frames(seconds, amplitude):
    n = int(seconds * voice.RATE / voice.FRAME)
    rng = np.random.default_rng(0)
    return [(rng.standard_normal(voice.FRAME) * amplitude).astype(np.int16) for _ in range(n)]


def test_listener_wake_then_utterance():
    wake_at = {"frame": 5}
    count = {"n": 0}

    def score(_frame):
        count["n"] += 1
        return 0.9 if count["n"] == wake_at["frame"] else 0.0

    lis = voice.Listener(score)
    events = [lis.feed(f) for f in frames(0.8, 50)]  # quiet room, wake on frame 5
    assert ("wake", None) in events
    events = [lis.feed(f) for f in frames(1.5, 3000) + frames(1.2, 50)]  # speech, then quiet
    kinds = [e[0] for e in events if e]
    assert kinds == ["utterance"]
    audio = next(e[1] for e in events if e)
    assert len(audio) / voice.RATE > 1.5
    assert lis.state == "idle"


def test_follow_up_listen_uses_its_own_timeout():
    lis = voice.Listener(lambda f: 0.0, no_speech_timeout=5.0)
    lis.listen_now(timeout=0.5)
    kinds = [e[0] for e in (lis.feed(f) for f in frames(1.0, 50)) if e]
    assert kinds == ["timeout"]


@pytest.mark.parametrize("said", ["stop", "never mind", "Stop."])
def test_stop_command(said):
    assert say(said).skill == "stop"


def test_listener_times_out_without_speech():
    lis = voice.Listener(lambda f: 0.0, no_speech_timeout=1.0)
    lis.listen_now()
    kinds = [e[0] for e in (lis.feed(f) for f in frames(1.5, 50)) if e]
    assert kinds == ["timeout"]


@pytest.mark.parametrize(
    "heard, expected",
    [
        ("Hey Jarvis, what time is it?", "what time is it?"),
        ("Jarvis open Spotify.", "open Spotify."),
        ("set volume to 40", "set volume to 40"),
        (" Thank you.", ""),
        ("you", ""),
    ],
)
def test_clean_transcript(heard, expected):
    assert voice.clean_transcript(heard) == expected


def test_voice_command_runs_action_on_server(commands, monkeypatch):
    opened = []
    monkeypatch.setattr(main.webbrowser, "open", opened.append)
    result = asyncio.run(main.handle_voice("search for offline speech recognition"))
    assert result["skill"] == "web"
    assert opened and "google.com/search" in opened[0]
