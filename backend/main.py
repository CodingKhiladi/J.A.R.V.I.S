"""J.A.R.V.I.S web server: a FastAPI backend that also serves the frontend.

Besides the HTTP API it runs the offline voice loop (wake word, Whisper,
spoken replies) when its packages are installed, and pushes live events to the
browser over a WebSocket at /ws.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import sys
import time
import webbrowser
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import agent, assistant, device, memory, persona, skills, tts, voice  # noqa: F401 - device registers its skills
from .brain import Brain, BrainError, BrainUnavailable
from .local_brain import LocalBrain

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("jarvis")

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
QUESTION = re.compile(r"^(who|what|when|where|why|how|tell me about|explain|define)\b", re.I)
YES = re.compile(r"^(yes|yeah|yep|yup|sure|do it|go ahead|confirm(ed)?|ok(ay)?|affirmative)\b", re.I)
NO = re.compile(r"^(no|nope|nah|cancel|stop|don'?t|never ?mind|abort)\b", re.I)
VERSION = "3.0.0"
BRAIN_MODE = os.environ.get("JARVIS_BRAIN", "auto").lower()  # auto, local or claude
CONFIRM_SECONDS = 30
VOICE_SESSION = "voice"
AGENT = re.compile(r"^(?:agent(?: mode)?|work on this|get to work)\b[:,]?\s*(?P<task>.*)$", re.I)
AGENT_IN = re.compile(r"^(?:in|inside)\s+(?P<dir>\S+?)\s*[:,]\s*(?P<task>.+)$", re.I)
AGENT_STOP = re.compile(r"^(?:stop|cancel|abort) (?:the )?(?:agent|task|work)$", re.I)
CHAT_SKILLS = {"greeting", "joke"}  # canned replies the AI friend handles better when it's on


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    await startup()
    yield
    await shutdown()


app = FastAPI(title="J.A.R.V.I.S", version=VERSION, lifespan=lifespan)

brain = Brain()
local_brain = LocalBrain()
pending: dict[str, tuple[skills.Reply, float]] = {}
clients: set[WebSocket] = set()
voice_loop: voice.VoiceLoop | None = None
voice_note = "off"
mood = "calm"
_loop: asyncio.AbstractEventLoop | None = None
agent_task: asyncio.Task | None = None
agent_approval: asyncio.Future | None = None


class Command(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    session: str = Field(default="default", max_length=64)
    speak: bool = False  # say the reply with the server's (neural) voice


# --- Live events --------------------------------------------------------------

async def _broadcast(event: dict) -> None:
    for ws in list(clients):
        try:
            await ws.send_json(event)
        except Exception:  # noqa: BLE001 - a closed tab shouldn't break the others
            clients.discard(ws)


def emit(event: dict) -> None:
    """Send an event to every open browser tab. Safe to call from any thread."""
    if _loop is not None and clients:
        _loop.call_soon_threadsafe(lambda: asyncio.ensure_future(_broadcast(event)))


@app.websocket("/ws")
async def events(ws: WebSocket):
    await ws.accept()
    clients.add(ws)
    if voice_loop:
        await ws.send_json({"type": "state", "state": voice_loop.state, "source": "voice"})
    try:
        while True:
            await ws.receive_text()  # the browser doesn't send anything; this waits for close
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(ws)


# --- Startup: the offline voice loop ------------------------------------------

async def startup() -> None:
    global _loop, voice_loop, voice_note
    _loop = asyncio.get_running_loop()
    await local_brain.refresh(force=True)
    asyncio.ensure_future(asyncio.to_thread(tts.warm))
    if local_brain.available:
        log.info("Local brain: Ollama model %s", local_brain.model)
        asyncio.ensure_future(local_brain.warm())
    asyncio.ensure_future(_reminder_loop())
    if os.environ.get("JARVIS_VOICE", "1") == "0":
        voice_note = "turned off with JARVIS_VOICE=0"
        return
    missing = voice.missing_packages()
    if missing:
        voice_note = "install requirements-offline.txt to talk offline"
        log.info("Offline voice is off: %s not installed. Run: pip install -r requirements-offline.txt",
                 ", ".join(missing))
        return
    voice_loop = voice.VoiceLoop(_loop, handle_voice, emit)
    voice_loop.start()


async def shutdown() -> None:
    if voice_loop:
        voice_loop.stop()
    tts.stop()


# --- HTTP API -----------------------------------------------------------------

def brain_info() -> tuple[str | None, str | None]:
    """Which brain answers open questions right now, and with which model."""
    from .brain import MODEL

    if BRAIN_MODE != "claude" and local_brain.available:
        return "local", local_brain.model
    if BRAIN_MODE != "local" and brain.available:
        return "claude", MODEL
    return None, None


@app.get("/api/status")
async def status():
    await local_brain.refresh()
    kind, model = brain_info()
    voice_status = voice_loop.status() if voice_loop else {"enabled": False, "state": "off", "error": voice_note}
    return {"online": True, "version": VERSION, "ai": kind is not None, "brain": kind,
            "model": model, "voice": voice_status, "tts": tts.available(), "mood": mood,
            "tts_engine": "kokoro" if tts._kokoro is not None else "system"}


@app.post("/api/command")
async def command(cmd: Command):
    started = time.perf_counter()
    reply = await handle(cmd.text, cmd.session)
    result = reply.to_dict()
    result["ms"] = round((time.perf_counter() - started) * 1000)
    log.info("%-9s %4dms  %r", reply.skill, result["ms"], cmd.text[:80])
    if cmd.speak and reply.text:
        asyncio.ensure_future(_say(reply.text))
    return result


async def _say(text: str) -> None:
    """Speak a typed command's reply with the server voice, showing it on the core."""
    tts.stop()
    await asyncio.sleep(0.05)
    tts.on_level = tts.on_level or (lambda lv: emit({"type": "level", "level": round(lv, 3)}))
    emit({"type": "state", "state": "speaking", "source": "typed"})
    await asyncio.to_thread(tts.speak, text)
    emit({"type": "state", "state": "idle", "source": "typed"})


@app.post("/api/voice/listen")
async def voice_listen():
    """Start listening right away, as if the wake word had been said."""
    if not voice_loop or not voice_loop.status()["enabled"]:
        return {"ok": False, "error": voice_loop.error if voice_loop else voice_note}
    tts.stop()
    voice_loop.listen_now()
    return {"ok": True}


@app.post("/api/stop")
async def stop_speaking():
    """Stop talking right now."""
    tts.stop()
    return {"ok": True}


@app.post("/api/reset")
async def reset(cmd: Command):
    brain.reset(cmd.session)
    local_brain.reset(cmd.session)
    pending.pop(cmd.session, None)
    return {"ok": True}


@app.get("/api/notes")
async def notes():
    return {"notes": memory.list_notes()}


# --- Answering ----------------------------------------------------------------

async def handle(text: str, session: str) -> skills.Reply:
    global agent_approval, agent_task
    # The agent is waiting for a yes or no
    if agent_approval is not None and not agent_approval.done():
        answer = skills.normalize(text)
        if YES.match(answer) or NO.match(answer):
            agent_approval.set_result(bool(YES.match(answer)))
            return skills.Reply("Right away, Boss." if YES.match(answer) else "Understood, I won't.", skill="agent")
    query = skills.normalize(text)
    if AGENT_STOP.match(query):
        if agent_task and not agent_task.done():
            agent_task.cancel()
            return skills.Reply("Agent stopped, Boss.", skill="agent")
        return skills.Reply("There's no task running.", skill="agent")
    found = AGENT.match(query)
    if found:
        return await start_agent(found.group("task").strip())
    # A risky action ("shut down") waits for a yes or no
    waiting = pending.pop(session, None)
    if waiting and time.monotonic() - waiting[1] < CONFIRM_SECONDS:
        answer = skills.normalize(text)
        if YES.match(answer):
            try:
                message = await asyncio.to_thread(waiting[0].pending) or "Done, Boss."
            except Exception as exc:  # noqa: BLE001 - DeviceError or an OS failure
                message = f"I couldn't do that: {exc}."
            return skills.Reply(message, skill=waiting[0].skill)
        if NO.match(answer):
            return skills.Reply("Cancelled, Boss.", skill=waiting[0].skill)

    reply = await skills.run_skills(text)
    if reply is not None and reply.skill in CHAT_SKILLS and brain_info()[0]:
        reply = None  # "hey, guess what happened today" is a conversation, not a greeting
    if reply is not None:
        if reply.pending is not None:
            pending[session] = (reply, time.monotonic())
        return reply
    return await ask_brain(text, session)


async def start_agent(task: str) -> skills.Reply:
    """Give Jarvis a job to work on by himself, in the background."""
    global agent_task
    if agent_task and not agent_task.done():
        return skills.Reply("I'm still on a task, Boss. Say \"stop agent\" to cancel it first.", skill="agent")
    if not task:
        return skills.Reply("Tell me the job, like: agent, find the bug in my login code.", skill="agent")
    root = os.environ.get("JARVIS_WORKSPACE", str(Path.home()))
    where = AGENT_IN.match(task)
    if where:
        root, task = where.group("dir"), where.group("task")
    workspace = agent.Workspace(root)
    if not workspace.root.is_dir():
        return skills.Reply(f"I can't find the folder {root}, Boss.", skill="agent")
    model = await agent.ollama_model()
    if not model:
        return skills.Reply("I need Ollama running with a model to work on my own, Boss.", skill="agent")
    agent_task = asyncio.ensure_future(_run_agent(task, workspace, model))
    return skills.Reply(f"On it, Boss. Working in {workspace.root.name or 'your home folder'}, "
                        f"and I'll ask before I change anything.", skill="agent")


async def _agent_say(text: str, heard: str = "") -> None:
    emit({"type": "reply", "source": "agent", "heard": heard, "reply": text, "skill": "agent", "action": None, "mood": mood})
    await asyncio.to_thread(tts.speak, text)


async def _run_agent(task: str, workspace: agent.Workspace, model: str) -> None:
    global agent_approval
    async def approve(what: str) -> bool:
        global agent_approval
        agent_approval = asyncio.get_running_loop().create_future()
        await _agent_say(f"I want to {what}. Say yes or no.")
        try:
            return await asyncio.wait_for(agent_approval, timeout=120)
        except asyncio.TimeoutError:
            return False
        finally:
            agent_approval = None

    def progress(step: str) -> None:
        log.info("agent: %s", step)
        emit({"type": "agent", "text": step})

    try:
        result = await agent.run(task, workspace, agent.ollama_chat(model), approve, progress)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - tell the user instead of dying silently
        log.warning("Agent failed: %s", exc)
        result = f"That task hit a snag, Boss: {exc}"
    await _agent_say(result, heard=task)


async def ask_brain(text: str, session: str) -> skills.Reply:
    query = skills.normalize(text)
    kind, _ = brain_info()
    brains = [local_brain, brain] if kind == "local" else [brain, local_brain]
    if BRAIN_MODE == "local":
        brains = [local_brain]
    elif BRAIN_MODE == "claude":
        brains = [brain]
    global mood
    for current in brains:
        try:
            raw = await current.ask(session, text)
            said, felt, facts = persona.parse(raw)
            ran = await _run_actions(persona.actions(raw), session)
            if facts:
                persona.remember(facts)
            elif current is local_brain:
                asyncio.ensure_future(_learn(text))
            mood = felt or mood
            reply = skills.Reply(said or "Hmm.", skill="ai", extra={"mood": mood, "learned": facts})
            if ran is not None:  # the model did something for them; keep its action and any confirmation
                reply.action, reply.pending = ran.action, ran.pending
                if ran.pending is not None:
                    pending[session] = (ran, time.monotonic())
            return reply
        except BrainUnavailable:
            continue
        except BrainError as exc:
            return skills.Reply(str(exc), skill="error")

    if QUESTION.match(query):
        topic = re.sub(QUESTION, "", query).strip()
        topic = re.sub(r"^(is|are|was|were|did|does|do)\s+(a |an |the )?", "", topic)
        if topic:
            return await skills.wikipedia_summary(topic)
    return skills.Reply(
        "I don't know that one yet, Boss. Say \"help\" to hear what I can do, or start "
        "Ollama (offline) or add an Anthropic API key to give me a brain.",
        skill="unknown",
    )


async def _run_actions(commands: list[str], session: str) -> skills.Reply | None:
    """Run commands the AI chose through the normal skills, so risky ones still ask first."""
    last = None
    for command in commands:
        try:
            result = await skills.run_skills(command)
        except Exception as exc:  # noqa: BLE001 - the chat answer still goes out
            log.warning("Action %r failed: %s", command, exc)
            continue
        if result is not None and result.skill not in CHAT_SKILLS:
            log.info("AI action %r -> %s", command, result.skill)
            last = result
    return last


async def _learn(text: str) -> None:
    """Remember facts from what the user said, in the background."""
    try:
        facts = await local_brain.extract_facts(text, persona.facts())
        added = persona.remember(facts)
        if added:
            log.info("Learned: %s", "; ".join(added))
            emit({"type": "learned", "facts": added})
    except Exception as exc:  # noqa: BLE001 - memory is best effort
        log.debug("Couldn't learn from %r: %s", text, exc)


async def _timer(seconds: int, label: str) -> None:
    await asyncio.sleep(seconds)
    message = f"Boss, your {label} timer is done."
    emit({"type": "timer_done", "text": message})
    await asyncio.to_thread(tts.speak, message)


async def _reminder_loop() -> None:
    """Speak reminders when their time comes."""
    while True:
        await asyncio.sleep(5)
        for item in await asyncio.to_thread(assistant.due):
            if item.get("kind") == "focus":
                await asyncio.to_thread(device.run, ["osascript", "-e", "set volume without output muted"]) if sys.platform == "darwin" else None
                message = item["text"]
            else:
                message = f"Boss, reminder: {item['text']}."
            emit({"type": "timer_done", "text": message})
            await asyncio.to_thread(tts.speak, message)


async def handle_voice(text: str) -> dict:
    """Answer a spoken command. The server runs the action itself, so it works
    even with no browser open; the browser only shows what happened."""
    started = time.perf_counter()
    reply = await handle(text, VOICE_SESSION)
    result = reply.to_dict()
    result["ms"] = round((time.perf_counter() - started) * 1000)
    log.info("voice %-9s %4dms  %r", reply.skill, result["ms"], text[:80])
    action = reply.action or {}
    if action.get("type") == "open_url":
        webbrowser.open(action["url"])
    elif action.get("type") == "timer":
        asyncio.ensure_future(_timer(int(action["seconds"]), action.get("label", "")))
    emit({"type": "reply", "source": "voice", "heard": text, **result})
    return result


@app.get("/")
async def index():
    return FileResponse(FRONTEND / "index.html")


app.mount("/", StaticFiles(directory=FRONTEND), name="frontend")
