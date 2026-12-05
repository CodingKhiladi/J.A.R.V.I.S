"""The AI brain: answers anything the built-in skills can't, using Claude.

Optional. Without Anthropic credentials Jarvis still runs all built-in skills
and falls back to Wikipedia for questions.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
from collections import defaultdict, deque

import anthropic

log = logging.getLogger("jarvis.brain")

MODEL = os.environ.get("JARVIS_MODEL", "claude-opus-5-5")
MAX_TURNS = 20  # messages of history kept per session

SYSTEM_PROMPT = """You are J.A.R.V.I.S, a voice assistant running on the user's computer. \
You address the user as "Boss" now and then, with dry, understated wit.

Your replies are read aloud by a text-to-speech engine, so:
- Answer in one to three short sentences unless the user asks for detail.
- Use plain spoken English: no markdown, bullet points, code blocks, tables, URLs or emoji.
- Write numbers and units the way a person would say them.

The app itself handles time, date, weather, timers, notes, music, maths, opening websites and \
controlling the computer: opening and closing apps, volume, brightness, media playback, \
screenshots, battery and system status, locking, sleep and shutdown. If the user asks for one of \
those in words the app didn't recognise, suggest the exact command, such as "open Spotify", \
"set volume to 40" or "take a screenshot". Never claim you performed an action yourself."""


class Brain:
    def __init__(self) -> None:
        self._client: anthropic.AsyncAnthropic | None = None
        self._history: dict[str, deque] = defaultdict(lambda: deque(maxlen=MAX_TURNS))
        self.available = False
        try:
            self._client = anthropic.AsyncAnthropic()
            # The SDK resolves credentials lazily; check there is something to use.
            self.available = bool(
                os.environ.get("ANTHROPIC_API_KEY")
                or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                or os.environ.get("ANTHROPIC_PROFILE")
                or os.path.isdir(os.path.expanduser("~/.config/anthropic"))
            )
        except anthropic.AnthropicError as exc:
            log.info("AI brain disabled: %s", exc)

    def reset(self, session: str) -> None:
        self._history.pop(session, None)

    async def ask(self, session: str, text: str) -> str:
        if not (self.available and self._client):
            raise BrainUnavailable("No Anthropic credentials configured.")

        history = self._history[session]
        messages = list(history) + [{"role": "user", "content": text}]
        now = dt.datetime.now().strftime("%A %d %B %Y, %H:%M")

        try:
            response = await self._client.beta.messages.create(
                model=MODEL,
                max_tokens=16000,
                system=SYSTEM_PROMPT,
                # Volatile context goes after the cached prefix, as a mid-conversation system message.
                messages=messages + [{"role": "system", "content": f"Current local time: {now}."}],
                output_config={"effort": "low"},  # quick conversational answers
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # retry on a fallback model if a safety classifier declines
            )
        except anthropic.AuthenticationError as exc:
            self.available = False
            raise BrainUnavailable("The Anthropic API key was rejected.") from exc
        except anthropic.RateLimitError as exc:
            raise BrainError("I'm being rate limited. Give me a moment, Boss.") from exc
        except anthropic.APIStatusError as exc:
            log.warning("Claude API error %s: %s", exc.status_code, exc.message)
            raise BrainError("My AI core returned an error. Try again shortly.") from exc
        except anthropic.APIConnectionError as exc:
            raise BrainError("I can't reach my AI core. Check the internet connection.") from exc

        if response.stop_reason == "refusal":
            return "I'm afraid I can't help with that one, Boss."

        reply = " ".join(b.text for b in response.content if b.type == "text").strip()
        if not reply:
            reply = "I'm not sure how to answer that."
        history.append({"role": "user", "content": text})
        history.append({"role": "assistant", "content": reply})
        return reply


class BrainError(Exception):
    """A temporary failure; the message is safe to speak to the user."""


class BrainUnavailable(BrainError):
    """No credentials, so the brain is off."""
