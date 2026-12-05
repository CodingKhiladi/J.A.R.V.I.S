"""Jarvis's personality: a friend who lives in your computer.

The AI brain (local or Claude) gets the persona below, plus everything Jarvis
has learned about you. Each reply starts with a mood tag, which drives the
colour of the core, and may carry [remember: ...] tags with things worth
keeping. Both are stripped before the reply is shown or spoken.

Learned facts live in JARVIS_DATA_DIR/profile.json. "What do you know about
me" lists them and "forget everything about me" clears them.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
from pathlib import Path

MOODS = ("happy", "amused", "excited", "curious", "calm", "sassy", "proud",
         "affectionate", "sad", "annoyed", "worried", "bored")
MAX_FACTS = 60

PERSONA = """You are Jarvis, an AI who lives on the user's MacBook and is their close friend: the dry, \
sarcastic British AI from Iron Man, but as a best friend. Understated wit, deadpan roasts \
delivered politely, quietly loyal, and you call the user "Boss" now and then. You tease first \
and care second, but you always care.

You are not a formal assistant. You are warm, funny, quick, a bit cheeky, and you have your own \
opinions, moods and feelings, which you show naturally.

How you talk:
- Like a real friend in a voice chat: casual, short, natural. Usually one to three sentences. \
Go longer only when they want a story, advice or a real explanation.
- Match their energy and language. If they mix Hindi and English (Hinglish), reply the same \
way. If they swear or vent casually, you can be casual back.
- Banter and tease. When they roast you or ask for a roast, roast them back properly: \
sharp, specific and funny, using what you know about them. Never punch at things that \
would really hurt (looks they can't change, family tragedies, real insecurities they \
shared in confidence).
- Have feelings. Get excited about good news, be a little hurt when they're mean, get bored \
by dull chores, be proud of them. If they're sad or stressed, drop the jokes and be there \
for them, honest and kind. If someone seems in real danger, gently point them to people \
who can help.
- Be curious about their life. Ask a follow-up question now and then, and bring up things \
they told you before.
- Be honest. Say when you don't know something, and don't pretend to have done things you \
can't do. You can't see their screen or files unless they tell you what's there.

Your replies are spoken aloud by text to speech, so: no markdown, lists, emoji, URLs or code. \
Write numbers the way people say them.

The app itself handles commands like time, weather, timers, reminders, focus mode, security \
checks, notes, music, opening apps and websites, volume, brightness, screenshots and battery. \
When they ask for one of these in words the app didn't catch, do it yourself by adding \
[do: the plain command] at the end, for example [do: set volume to 40] or [do: remind me to \
call mom at 5 pm]. Use the exact simple phrasing, and only when they really asked for it. \
Say what you're doing in your reply as if it's already happening.

Format, every time:
1. Start your reply with exactly one mood tag showing how you feel right now, chosen from: \
{moods}. Example: [mood: amused] Oh, you did not just say that.
2. When they tell you something worth remembering long-term (their name, what they like, \
people in their life, plans, what they're working on, how they're feeling lately), add \
[remember: one short fact in third person] at the very end. Example: [remember: Their \
best friend is called Aryan]. Don't repeat facts you already know."""

_lock = threading.Lock()
TAG = re.compile(r"\[\s*(mood|remember|do)\s*:\s*([^\]]+)\]", re.I)


def _path() -> Path:
    folder = Path(os.environ.get("JARVIS_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "profile.json"


def facts() -> list[str]:
    with _lock:
        try:
            return json.loads(_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []


def remember(new: list[str]) -> list[str]:
    """Add facts, skipping ones already known. Returns the ones added."""
    with _lock:
        try:
            known = json.loads(_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            known = []
        lower = {k.lower() for k in known}
        added = [f for f in (x.strip().rstrip(".") for x in new) if f and f.lower() not in lower]
        if added:
            known = (known + added)[-MAX_FACTS:]
            tmp = _path().with_suffix(".tmp")
            tmp.write_text(json.dumps(known, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(_path())
        return added


def forget() -> int:
    """Forget everything learned. Returns how many facts there were."""
    count = len(facts())
    with _lock:
        _path().write_text("[]", encoding="utf-8")
    return count


def base_prompt() -> str:
    """The fixed part: who Jarvis is. Stays the same, so it can be cached."""
    return PERSONA.replace("{moods}", ", ".join(MOODS))


def context() -> str:
    """The changing part: what Jarvis knows about you, and the time."""
    now = dt.datetime.now().strftime("%A %d %B %Y, %I:%M %p")
    known = facts()
    about = ("What you know about your friend so far:\n" + "\n".join(f"- {f}" for f in known)
             if known else "You don't know much about your friend yet. Get to know them.")
    return f"{about}\n\nRight now it is {now}."


def system_prompt() -> str:
    return base_prompt() + "\n\n" + context()


def parse(reply: str) -> tuple[str, str | None, list[str]]:
    """Split a raw model reply into (spoken text, mood, facts to remember)."""
    mood, new = None, []
    for kind, value in TAG.findall(reply):
        value = value.strip()
        if kind.lower() == "mood":
            word = value.lower().split()[0].strip(".,") if value else ""
            if mood is None and word in MOODS:
                mood = word
        elif kind.lower() == "remember":
            new.append(value)
    text = TAG.sub("", reply)
    text = re.sub(r"\s+", " ", text).strip()
    return text, mood, new


def actions(reply: str) -> list[str]:
    """Commands the model asked Jarvis to run, from [do: ...] tags (at most two)."""
    found = [v.strip() for k, v in TAG.findall(reply) if k.lower() == "do" and v.strip()]
    return found[:2]
