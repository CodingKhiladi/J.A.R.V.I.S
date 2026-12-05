"""Things a good assistant does without being asked twice: reminders at a
clock time, focus sessions, and an honest security check of this Mac.

Reminders are saved in JARVIS_DATA_DIR/reminders.json, so they survive a restart.
main.py checks `due()` every few seconds and speaks whatever is due.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
import time
from pathlib import Path

from . import device
from .skills import Reply, format_number, skill

_lock = threading.Lock()
_UNIT = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}
CLOCK = r"(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?"


def _path() -> Path:
    folder = Path(os.environ.get("JARVIS_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "reminders.json"


def _load() -> list[dict]:
    try:
        return json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save(items: list[dict]) -> None:
    tmp = _path().with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2), encoding="utf-8")
    tmp.replace(_path())


def add(at: float, text: str, kind: str = "reminder") -> None:
    with _lock:
        _save(sorted(_load() + [{"at": at, "text": text, "kind": kind}], key=lambda r: r["at"]))


def pending() -> list[dict]:
    with _lock:
        return _load()


def clear(kind: str | None = None) -> int:
    with _lock:
        items = _load()
        keep = [r for r in items if kind and r.get("kind") != kind]
        _save(keep)
        return len(items) - len(keep)


def due(now: float | None = None) -> list[dict]:
    """Pop and return reminders whose time has come."""
    now = time.time() if now is None else now
    with _lock:
        items = _load()
        ready = [r for r in items if r["at"] <= now]
        if ready:
            _save([r for r in items if r["at"] > now])
        return ready


def next_clock(hour: int, minute: int, meridiem: str | None, now: dt.datetime | None = None) -> dt.datetime | None:
    """The next time the clock shows this time. "5" with no am/pm means the next 5 o'clock."""
    now = now or dt.datetime.now()
    if minute > 59 or hour > 24:
        return None
    meridiem = (meridiem or "").replace(".", "").lower()
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem == "pm" else 0)
        options = [hour]
    else:
        options = [hour] if hour >= 13 or hour == 0 else [hour % 12, hour % 12 + 12]
    for day in (0, 1):
        for h in sorted(options):
            t = (now + dt.timedelta(days=day)).replace(hour=h % 24, minute=minute, second=0, microsecond=0)
            if t > now:
                return t
    return None


def _say_time(t: dt.datetime) -> str:
    today = dt.datetime.now().date()
    when = t.strftime("%I:%M %p").lstrip("0")
    if t.date() == today:
        return f"at {when}"
    return f"tomorrow at {when}" if (t.date() - today).days == 1 else f"on {t:%A} at {when}"


def _clean(task: str) -> str:
    task = re.sub(r"^(to|that|about)\s+", "", task.strip(" ,.")).strip()
    task = re.sub(r"\b(my)\b", "your", task)
    return task


# --- Reminders ----------------------------------------------------------------

@skill(rf"^remind me (?:to |about |that )?(?P<task>.+?)\s+in (?P<n>\d+(?:\.\d+)?) ?(?P<u>seconds?|secs?|minutes?|mins?|hours?|hrs?)$"
       rf"|^remind me in (?P<n2>\d+(?:\.\d+)?) ?(?P<u2>seconds?|secs?|minutes?|mins?|hours?|hrs?) (?:to |about |that )(?P<task2>.+)$", first=True)
async def remind_in(m, _q):
    n = float(m.group("n") or m.group("n2"))
    unit = (m.group("u") or m.group("u2")).rstrip("s")
    task = _clean(m.group("task") or m.group("task2"))
    seconds = int(n * _UNIT[unit])
    if not 0 < seconds <= 7 * 86400:
        return Reply("I can remind you from one second up to a week ahead, Boss.", skill="reminder")
    add(time.time() + seconds, task)
    label = f"{format_number(n)} {unit}{'' if n == 1 else 's'}"
    return Reply(f"Done. I'll remind you to {task} in {label}.", skill="reminder")


@skill(rf"^remind me (?:to |about |that )?(?P<task>.+?)\s+(?:at|by) {CLOCK}$"
       rf"|^remind me (?:at|by) {CLOCK}\s+(?:to |about |that )(?P<task2>.+)$", first=True)
async def remind_at(m, _q):
    g = m.groupdict()
    # the two forms number their groups differently
    if g.get("task"):
        task, h, mi, ap = g["task"], m.group(2), m.group(3), m.group(4)
    else:
        h, mi, ap, task = m.group(5), m.group(6), m.group(7), g["task2"]
    when = next_clock(int(h), int(mi or 0), ap)
    if when is None:
        return Reply("That doesn't look like a time I can set, Boss.", skill="reminder")
    task = _clean(task)
    add(when.timestamp(), task)
    return Reply(f"Done. I'll remind you to {task} {_say_time(when)}.", skill="reminder")


@skill(r"\b(?:cancel|clear|delete) (?:all )?(?:my )?reminders\b", first=True)
async def cancel_reminders(_m, _q):
    n = clear("reminder")
    return Reply(f"Cleared {n} reminder{'' if n == 1 else 's'}." if n else "There was nothing to clear.", skill="reminder")


@skill(r"\b^(?:what(?:'s| are) my reminders|list (?:my )?reminders|my reminders|any reminders)$\b", first=True)
async def list_reminders(_m, _q):
    items = [r for r in pending() if r.get("kind") == "reminder"]
    if not items:
        return Reply("You have no reminders, Boss. Shocking, for you.", skill="reminder")
    parts = [f"{r['text']} {_say_time(dt.datetime.fromtimestamp(r['at']))}" for r in items[:5]]
    return Reply("You have " + str(len(items)) + ": " + "; ".join(parts) + ".", skill="reminder")



# --- Focus --------------------------------------------------------------------

@skill(r"\b(?:start |begin |enter |turn on )?focus(?: mode| session| time)?(?: for (?P<n>\d+) ?(?P<u>minutes?|mins?|hours?|hrs?))?\b", first=True)
async def focus(m, q):
    if re.search(r"\b(end|stop|exit|turn off|finish)\b", q):
        clear("focus")
        return device.attempt(lambda: device.mute(False) and "Focus mode is off. Welcome back, Boss.", "Focus mode is off.", "focus")
    if not re.search(r"\bfocus\b", q) or re.search(r"\b(what|how|why|can i|help)\b.*\bfocus\b", q):
        return None
    n = int(m.group("n") or 25)
    minutes = n * 60 if (m.group("u") or "min").startswith("h") else n
    if not 1 <= minutes <= 480:
        return Reply("Focus sessions can run from one minute to eight hours.", skill="focus")
    clear("focus")
    add(time.time() + minutes * 60, f"Focus session finished. {minutes} minutes done, Boss. Stretch.", "focus")
    muted = device.attempt(lambda: device.mute(True), "", "focus")
    note = " I've muted the sound." if "couldn't" not in muted.text else ""
    return Reply(f"Focus mode on for {minutes} minutes.{note} I'll shout when time's up. Go be productive.", skill="focus")


# --- Security check -------------------------------------------------------------

def _tool(cmd: list[str], timeout: float = 8) -> str:
    try:
        return device.run(cmd, timeout)
    except device.DeviceError:
        return ""


def security_report() -> str:
    """Real findings from this Mac, never guesses. macOS only."""
    import sys

    if sys.platform != "darwin":
        raise device.DeviceError("the security check only knows how to read a Mac")
    good, bad, unknown = [], [], []

    fv = _tool(["fdesetup", "status"])
    (good if "On" in fv else bad if "Off" in fv else unknown).append("disk encryption")
    fw = _tool(["/usr/libexec/ApplicationFirewall/socketfilterfw", "--getglobalstate"])
    (good if "enabled" in fw.lower() else bad if "disabled" in fw.lower() else unknown).append("the firewall")
    sip = _tool(["csrutil", "status"])
    (good if "enabled" in sip.lower() else bad if "disabled" in sip.lower() else unknown).append("system integrity protection")
    gk = _tool(["spctl", "--status"])
    (good if "enabled" in gk.lower() else bad if "disabled" in gk.lower() else unknown).append("Gatekeeper")

    ports = set()
    for line in _tool(["lsof", "-iTCP", "-sTCP:LISTEN", "-n", "-P"], 10).splitlines()[1:]:
        cols = line.split()
        if len(cols) >= 9 and not cols[8].startswith(("127.0.0.1", "[::1]", "localhost")):
            ports.add(cols[0])
    shown = sorted(ports)[:4]

    parts = []
    if bad:
        parts.append("Not good: " + ", ".join(bad) + (" is off." if len(bad) == 1 else " are off."))
    if good:
        parts.append("On and fine: " + ", ".join(good) + ".")
    if unknown:
        parts.append("I couldn't read: " + ", ".join(unknown) + ".")
    parts.append(f"{len(ports)} app{'' if len(ports) == 1 else 's'} listening for outside connections"
                 + (f", including {', '.join(shown)}." if shown else "."))
    return " ".join(parts)


@skill(r"\b(security (?:check|scan|status|report)|is my (?:mac|laptop|computer) (?:safe|secure)|check (?:my )?security|am i (?:safe|secure))\b", first=True)
async def security(_m, _q):
    import asyncio

    try:
        text = await asyncio.to_thread(security_report)
    except device.DeviceError as exc:
        return Reply(f"I couldn't run the check: {exc}.", skill="security")
    return Reply(text, skill="security")
