"""J.A.R.V.I.S web server: a FastAPI backend that also serves the frontend."""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import memory, skills
from .brain import Brain, BrainError, BrainUnavailable

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("jarvis")

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
QUESTION = re.compile(r"^(who|what|when|where|why|how|tell me about|explain|define)\b", re.I)
VERSION = "2.0.0"

app = FastAPI(title="J.A.R.V.I.S", version=VERSION)
brain = Brain()


class Command(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    session: str = Field(default="default", max_length=64)


@app.get("/api/status")
async def status():
    return {"online": True, "version": VERSION, "ai": brain.available, "model": brain_model()}


def brain_model() -> str | None:
    from .brain import MODEL

    return MODEL if brain.available else None


@app.post("/api/command")
async def command(cmd: Command):
    started = time.perf_counter()
    reply = await handle(cmd.text, cmd.session)
    result = reply.to_dict()
    result["ms"] = round((time.perf_counter() - started) * 1000)
    log.info("%-9s %4dms  %r", reply.skill, result["ms"], cmd.text[:80])
    return result


@app.post("/api/reset")
async def reset(cmd: Command):
    brain.reset(cmd.session)
    return {"ok": True}


@app.get("/api/notes")
async def notes():
    return {"notes": memory.list_notes()}


async def handle(text: str, session: str) -> skills.Reply:
    reply = await skills.run_skills(text)
    if reply is not None:
        return reply

    query = skills.normalize(text)
    try:
        return skills.Reply(await brain.ask(session, text), skill="ai")
    except BrainUnavailable:
        if QUESTION.match(query):
            topic = re.sub(QUESTION, "", query).strip()
            topic = re.sub(r"^(is|are|was|were|did|does|do)\s+(a |an |the )?", "", topic)
            if topic:
                return await skills.wikipedia_summary(topic)
        return skills.Reply(
            "I don't know that one yet, Boss. Say \"help\" to hear what I can do, "
            "or add an Anthropic API key to give me a brain.",
            skill="unknown",
        )
    except BrainError as exc:
        return skills.Reply(str(exc), skill="error")


@app.get("/")
async def index():
    return FileResponse(FRONTEND / "index.html")


app.mount("/", StaticFiles(directory=FRONTEND), name="frontend")
