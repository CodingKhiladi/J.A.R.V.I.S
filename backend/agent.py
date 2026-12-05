"""Agent mode: Jarvis works on a task by himself, step by step, the way a coding
agent does. He keeps calling tools (read, search, edit files, run commands) and
looking at the results until the job is done, all with a model on this Mac.

Safety: every tool stays inside the workspace folder. Reading and searching are
free. Writing a file or running a command that could change anything asks you
first ("say yes"), and obviously destructive commands are refused outright.

Settings: JARVIS_WORKSPACE (default: your home folder), JARVIS_AGENT_MODEL
(default: the best tool-calling model installed, then Jarvis's usual model),
JARVIS_AGENT_STEPS (default 15).
"""

from __future__ import annotations

import asyncio
import fnmatch
import json
import logging
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Awaitable, Callable

import httpx

from .local_brain import OLLAMA_URL

log = logging.getLogger("jarvis.agent")

MAX_STEPS = int(os.environ.get("JARVIS_AGENT_STEPS", "15"))
MODEL_PREFERENCE = ("qwen3", "qwen2.5:32b", "qwen2.5:14b", "qwen2.5-coder", "qwen2.5", "llama3.1", "llama3.2")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".idea", "dist", "build", ".cache"}
MAX_OUT = 6000

SYSTEM = """You are Jarvis in agent mode: a capable, careful software and computer assistant working \
inside the folder {root}. Do the task yourself with your tools, step by step: look before you \
change anything, make small precise edits, and check your work (run the tests or the code when \
you can). Never guess file contents. Prefer edit_file over rewriting a whole file. When you are \
done, reply with a short plain summary of what you did and anything the user must know. No \
markdown, because your answer is read aloud. If a tool returns an error, say so honestly and never claim \
something worked when it did not. Keep the dry, friendly Jarvis voice, calling the \
user Boss now and then, but stay brief."""

BLOCKED = re.compile(
    r"\bsudo\b|\brm\s+(-\w*[rf]\w*\s+)+(/|~|\$HOME|\*)(\s|$)|\bmkfs\b|\bdd\s+if=|:\(\)\s*\{|"
    r"\b(shutdown|reboot|halt)\b|\bdiskutil\s+(erase|partition)|>\s*/dev/(sd|disk)|\bchmod\s+-R\s+\d+\s+/|"
    r"\bcurl\b[^|]*\|\s*(ba|z)?sh\b|\bwget\b[^|]*\|\s*(ba|z)?sh\b", re.I)
SAFE_COMMANDS = {"ls", "cat", "head", "tail", "wc", "pwd", "echo", "grep", "rg", "which", "date", "whoami",
                 "file", "stat", "du", "df", "tree", "sort", "uniq", "diff", "basename", "dirname"}
SAFE_GIT = {"status", "log", "diff", "show", "branch", "remote", "rev-parse", "ls-files"}
UNSAFE_SHELL_CHARS = re.compile(r"[;&|`$<>(){}\n]")

TOOLS = [
    {"type": "function", "function": {
        "name": "list_dir", "description": "List the files and folders in a directory.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "Folder, relative to the workspace. Default: the workspace."}}}}},
    {"type": "function", "function": {
        "name": "read_file", "description": "Read a text file, optionally a line range.",
        "parameters": {"type": "object", "required": ["path"], "properties": {
            "path": {"type": "string"}, "start": {"type": "integer", "description": "First line (1-based)"},
            "end": {"type": "integer", "description": "Last line"}}}}},
    {"type": "function", "function": {
        "name": "search", "description": "Search file contents for a text or regex pattern. Returns file:line: match.",
        "parameters": {"type": "object", "required": ["pattern"], "properties": {
            "pattern": {"type": "string"}, "path": {"type": "string"}, "glob": {"type": "string", "description": "File name filter such as *.py"}}}}},
    {"type": "function", "function": {
        "name": "find_files", "description": "Find files by name pattern such as *.md or test_*.py.",
        "parameters": {"type": "object", "required": ["glob"], "properties": {"glob": {"type": "string"}, "path": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "write_file", "description": "Create or overwrite a file with the given content. Asks the user first.",
        "parameters": {"type": "object", "required": ["path", "content"], "properties": {"path": {"type": "string"}, "content": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "edit_file", "description": "Replace one exact piece of text in a file with new text. old_text must appear exactly once. Asks the user first.",
        "parameters": {"type": "object", "required": ["path", "old_text", "new_text"], "properties": {
            "path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "run_shell", "description": "Run a shell command in the workspace and get its output. Read-only commands run at once; anything else asks the user first.",
        "parameters": {"type": "object", "required": ["command"], "properties": {"command": {"type": "string"}}}}},
]


class AgentError(Exception):
    pass


class Workspace:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()

    def path(self, rel: str | None) -> Path:
        p = Path(rel or ".").expanduser()
        p = (p if p.is_absolute() else self.root / p).resolve()
        if p != self.root and self.root not in p.parents:
            raise AgentError(f"{rel} is outside the workspace")
        return p

    # --- tools that only read -------------------------------------------------

    def list_dir(self, path: str = ".") -> str:
        p = self.path(path)
        if not p.is_dir():
            raise AgentError(f"{path} is not a folder")
        rows = sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name.lower()))
        rows = [r for r in rows if r.name not in SKIP_DIRS and not r.name.startswith(".DS_")]
        return "\n".join(f"{r.name}{'/' if r.is_dir() else ''}" for r in rows[:200]) or "(empty)"

    def read_file(self, path: str, start: int | None = None, end: int | None = None) -> str:
        p = self.path(path)
        if not p.is_file():
            raise AgentError(f"{path} is not a file")
        if p.stat().st_size > 2_000_000:
            raise AgentError(f"{path} is too big to read whole; use search or a line range")
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError as exc:
            raise AgentError(f"{path} isn't a text file") from exc
        a, b = max(1, int(start or 1)), int(end or len(lines))
        out = "\n".join(f"{i}: {line}" for i, line in enumerate(lines[a - 1:b], a))
        return out[:MAX_OUT] + ("\n...(cut)" if len(out) > MAX_OUT else "")

    def _walk(self, base: Path, glob: str | None):
        for dirpath, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for name in files:
                if not glob or fnmatch.fnmatch(name, glob):
                    yield Path(dirpath) / name

    def search(self, pattern: str, path: str = ".", glob: str | None = None) -> str:
        try:
            rx = re.compile(pattern)
        except re.error:
            rx = re.compile(re.escape(pattern))
        hits = []
        for f in self._walk(self.path(path), glob):
            try:
                if f.stat().st_size > 1_000_000:
                    continue
                for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                    if rx.search(line):
                        hits.append(f"{f.relative_to(self.root)}:{n}: {line.strip()[:160]}")
                        if len(hits) >= 60:
                            return "\n".join(hits) + "\n...(more matches)"
            except (UnicodeDecodeError, OSError):
                continue
        return "\n".join(hits) or "no matches"

    def find_files(self, glob: str, path: str = ".") -> str:
        found = [str(f.relative_to(self.root)) for f in self._walk(self.path(path), glob)]
        return "\n".join(sorted(found)[:100]) or "no files"

    # --- tools that change things ------------------------------------------------

    def write_file(self, path: str, content: str) -> str:
        p = self.path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"wrote {len(content)} characters to {p.relative_to(self.root)}"

    def edit_file(self, path: str, old_text: str, new_text: str) -> str:
        p = self.path(path)
        text = p.read_text(encoding="utf-8")
        count = text.count(old_text)
        if count != 1:
            raise AgentError(f"old_text appears {count} times in {path}; it must appear exactly once")
        p.write_text(text.replace(old_text, new_text), encoding="utf-8")
        return f"edited {p.relative_to(self.root)}"

    def run_shell(self, command: str) -> str:
        if BLOCKED.search(command):
            raise AgentError("that command is too dangerous, so I won't run it")
        try:
            done = subprocess.run(command, shell=True, cwd=self.root, capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired as exc:
            raise AgentError("the command took longer than 60 seconds") from exc
        out = (done.stdout + (("\n" + done.stderr) if done.stderr else "")).strip()
        out = out[-MAX_OUT:] if len(out) > MAX_OUT else out
        return f"exit {done.returncode}\n{out}" if out else f"exit {done.returncode}"


def is_read_only_command(command: str) -> bool:
    """True for commands that only look, never change anything."""
    if UNSAFE_SHELL_CHARS.search(command):
        return False
    try:
        parts = shlex.split(command)
    except ValueError:
        return False
    if not parts:
        return False
    if parts[0] == "git":
        return len(parts) > 1 and parts[1] in SAFE_GIT
    return parts[0] in SAFE_COMMANDS


def describe(name: str, args: dict) -> str:
    """What a gated tool call will do, in words you can hear and answer yes or no to."""
    if name == "run_shell":
        return f"run the command: {args.get('command', '')}"
    if name == "write_file":
        return f"write the file {args.get('path', '')} ({len(str(args.get('content', '')))} characters)"
    if name == "edit_file":
        return f"edit the file {args.get('path', '')}"
    return name


def needs_approval(name: str, args: dict) -> bool:
    if name in ("write_file", "edit_file"):
        return True
    return name == "run_shell" and not is_read_only_command(str(args.get("command", "")))


Chat = Callable[[list, list], Awaitable[dict]]
Approve = Callable[[str], Awaitable[bool]]
Progress = Callable[[str], None]


async def ollama_model() -> str | None:
    override = os.environ.get("JARVIS_AGENT_MODEL")
    if override:
        return override
    try:
        async with httpx.AsyncClient(timeout=2) as client:
            names = [m["name"] for m in (await client.get(f"{OLLAMA_URL}/api/tags")).json().get("models", [])]
    except (httpx.HTTPError, ValueError, KeyError):
        return None
    for want in MODEL_PREFERENCE:
        for n in names:
            if n.startswith(want):
                return n
    return names[0] if names else None


def ollama_chat(model: str) -> Chat:
    async def chat(messages: list, tools: list) -> dict:
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=3.0)) as client:
            resp = await client.post(f"{OLLAMA_URL}/api/chat", json={
                "model": model, "messages": messages, "tools": tools, "stream": False,
                "options": {"temperature": 0.2, "num_ctx": 8192}, "keep_alive": "30m"})
            resp.raise_for_status()
            return resp.json()["message"]
    return chat


async def run(task: str, workspace: Workspace, chat: Chat, approve: Approve,
              progress: Progress = lambda _m: None, max_steps: int = MAX_STEPS) -> str:
    """Work on `task` until the model stops calling tools. Returns its final answer."""
    messages = [{"role": "system", "content": SYSTEM.format(root=workspace.root)},
                {"role": "user", "content": task}]
    changed: list[str] = []
    failed = 0
    for _ in range(max_steps):
        msg = await chat(messages, TOOLS)
        messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
        calls = msg.get("tool_calls") or []
        if not calls:
            return _with_facts((msg.get("content") or "").strip() or "Done, Boss.", changed, failed)
        for call in calls:
            fn = call.get("function", {})
            name, args = fn.get("name", ""), fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            result = await _use_tool(workspace, name, args, approve, progress)
            if name in ("write_file", "edit_file") and result.startswith(("wrote", "edited", "error")):
                if result.startswith("error"):
                    failed += 1
                elif str(args.get("path")) not in changed:
                    changed.append(str(args.get("path")))
            messages.append({"role": "tool", "tool_name": name, "content": result})
    return "I ran out of steps before finishing, Boss. Ask me to carry on and I'll pick it up."


def _with_facts(answer: str, changed: list[str], failed: int) -> str:
    """Small models sometimes claim edits that never happened, so end with what really did."""
    if changed:
        answer += f" For the record, I really changed: {', '.join(changed)}."
    if failed:
        answer += f" Heads up: {failed} of my edit attempts failed, so check the result."
    return answer


async def _use_tool(ws: Workspace, name: str, args: dict, approve: Approve, progress: Progress) -> str:
    method = getattr(ws, name, None)
    if name not in {t["function"]["name"] for t in TOOLS} or method is None:
        return f"error: unknown tool {name}"
    if name == "run_shell" and BLOCKED.search(str(args.get("command", ""))):
        return "error: that command is blocked for safety"
    if needs_approval(name, args):
        if not await approve(describe(name, args)):
            return "The user said no. Do not do this; try another way or stop and explain."
    progress(describe(name, args) if name in ("run_shell", "write_file", "edit_file") else f"{name} {args.get('path') or args.get('pattern') or args.get('glob') or ''}".strip())
    try:
        return await asyncio.to_thread(lambda: method(**args))
    except (AgentError, OSError, TypeError) as exc:
        return f"error: {exc}"
