"""Offline AI brain: a local model served by Ollama (https://ollama.com).

Install Ollama, run `ollama pull llama3.1:8b`, and Jarvis answers open questions
without the internet. Set JARVIS_LOCAL_MODEL to use another model; if that model
isn't pulled, the first installed model is used instead.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections import defaultdict, deque

import httpx

from . import persona
from .brain import MAX_TURNS, BrainError, BrainUnavailable

log = logging.getLogger("jarvis.local")

OLLAMA_URL = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
if not OLLAMA_URL.startswith("http"):
    OLLAMA_URL = "http://" + OLLAMA_URL
PREFERRED = os.environ.get("JARVIS_LOCAL_MODEL", "llama3.1:8b")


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

    async def warm(self) -> None:
        """Load the model into memory now, so the first real reply is quick."""
        if not await self.refresh(force=True):
            return
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=2.0)) as client:
                await client.post(f"{OLLAMA_URL}/api/generate",
                                  json={"model": self.model, "prompt": "", "keep_alive": "30m"})
        except httpx.HTTPError:
            pass

    async def extract_facts(self, said: str, known: list[str]) -> list[str]:
        """Pick out long-term facts about the user from something they said.
        Small local models don't reliably tag facts in their replies, so this
        is a separate, focused request."""
        if not await self.refresh():
            return []
        prompt = (
            "You maintain a memory of durable facts about a user. From the user's message below, "
            "extract facts worth remembering long-term: their name, people in their life, likes and "
            "dislikes, studies or work, plans and goals, ongoing situations, how they've been feeling. "
            "Skip small talk, questions, requests, commands and anything temporary. Write each fact "
            "as a short sentence about them in third person, such as \"Their name is Riya\". "
            "Do not repeat known facts. Reply as JSON: {\"facts\": [...]}, an empty list if none.\n\n"
            "Known facts:\n" + ("\n".join(f"- {k}" for k in known) or "(none)") +
            f"\n\nUser's message: {said}"
        )
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=2.0)) as client:
                resp = await client.post(f"{OLLAMA_URL}/api/generate", json={
                    "model": self.model, "prompt": prompt, "format": "json", "stream": False,
                    "options": {"temperature": 0, "num_predict": 200}, "keep_alive": "30m"})
                facts = json.loads(resp.json()["response"]).get("facts", [])
        except (httpx.HTTPError, KeyError, ValueError, AttributeError):
            return []
        return [f.strip() for f in facts if isinstance(f, str) and 3 < len(f.strip()) < 160][:5]

    @property
    def available(self) -> bool:
        return self.model is not None

    def reset(self, session: str) -> None:
        self._history.pop(session, None)

    async def ask(self, session: str, text: str) -> str:
        if not await self.refresh():
            raise BrainUnavailable("Ollama isn't running, or has no model pulled.")
        history = self._history[session]
        messages = (
            [{"role": "system", "content": persona.system_prompt()}]
            + list(history)
            + [{"role": "user", "content": text}]
        )
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=2.0)) as client:
                resp = await client.post(
                    f"{OLLAMA_URL}/api/chat",
                    json={"model": self.model, "messages": messages, "stream": False,
                          "options": {"num_predict": 350, "temperature": 0.85}, "keep_alive": "30m"},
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
