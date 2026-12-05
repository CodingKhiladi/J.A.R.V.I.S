"""Offline AI brain: a local model served by Ollama (https://ollama.com).

Install Ollama, run `ollama pull llama3.2`, and Jarvis answers open questions
without the internet. Set JARVIS_LOCAL_MODEL to use another model; if that model
isn't pulled, the first installed model is used instead.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import time
from collections import defaultdict, deque

import httpx

from .brain import MAX_TURNS, SYSTEM_PROMPT, BrainError, BrainUnavailable

log = logging.getLogger("jarvis.local")

OLLAMA_URL = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
if not OLLAMA_URL.startswith("http"):
    OLLAMA_URL = "http://" + OLLAMA_URL
PREFERRED = os.environ.get("JARVIS_LOCAL_MODEL", "llama3.2")


class LocalBrain:
    def __init__(self) -> None:
        self._history: dict[str, deque] = defaultdict(lambda: deque(maxlen=MAX_TURNS))
        self.model: str | None = None
        self._checked = 0.0

    async def refresh(self, force: bool = False) -> bool:
        """Find out whether Ollama is running and which model to use (cached for 30 s)."""
        if not force and time.monotonic() - self._checked < 30:
            return self.model is not None
        self._checked = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                tags = (await client.get(f"{OLLAMA_URL}/api/tags")).json().get("models", [])
        except (httpx.HTTPError, ValueError):
            self.model = None
            return False
        names = [m.get("name", "") for m in tags]
        match = [n for n in names if n == PREFERRED or n.split(":")[0] == PREFERRED.split(":")[0]]
        self.model = (match or names or [None])[0]
        return self.model is not None

    @property
    def available(self) -> bool:
        return self.model is not None

    def reset(self, session: str) -> None:
        self._history.pop(session, None)

    async def ask(self, session: str, text: str) -> str:
        if not await self.refresh():
            raise BrainUnavailable("Ollama isn't running, or has no model pulled.")
        history = self._history[session]
        now = dt.datetime.now().strftime("%A %d %B %Y, %H:%M")
        messages = (
            [{"role": "system", "content": f"{SYSTEM_PROMPT}\n\nThe current local time is {now}."}]
            + list(history)
            + [{"role": "user", "content": text}]
        )
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=2.0)) as client:
                resp = await client.post(
                    f"{OLLAMA_URL}/api/chat",
                    json={"model": self.model, "messages": messages, "stream": False,
                          "options": {"num_predict": 300}},
                )
                resp.raise_for_status()
                answer = resp.json()["message"]["content"].strip()
        except httpx.ConnectError as exc:
            self.model = None
            raise BrainUnavailable("Ollama stopped responding.") from exc
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            log.warning("Local model error: %s", exc)
            raise BrainError("My local brain had a problem answering that, Boss.") from exc

        history.append({"role": "user", "content": text})
        history.append({"role": "assistant", "content": answer})
        return answer or "I'm not sure, Boss."
