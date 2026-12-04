"""Tiny JSON-file storage for notes. Lives in JARVIS_DATA_DIR (default: ./data)."""

from __future__ import annotations

import datetime as dt
import json
import os
import threading
from pathlib import Path

_lock = threading.Lock()


def _path() -> Path:
    folder = Path(os.environ.get("JARVIS_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "notes.json"


def _load() -> list[dict]:
    path = _path()
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []


def _save(notes: list[dict]) -> None:
    path = _path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(notes, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def add_note(text: str) -> dict:
    note = {"text": text.strip().rstrip("."), "created": dt.datetime.now().isoformat(timespec="seconds")}
    with _lock:
        notes = _load()
        notes.append(note)
        _save(notes)
    return note


def list_notes() -> list[dict]:
    with _lock:
        return _load()


def clear_notes() -> int:
    with _lock:
        count = len(_load())
        _save([])
    return count
