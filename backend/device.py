"""Device control: apps, volume, brightness, media, screenshots, power and status.

Everything here runs on the computer that runs the backend, works offline and
supports macOS, Windows and Linux. Anything that could lose work (quitting an
app, shutting down, restarting, sleeping) is returned as a pending action that
only runs after the user says "yes".
"""

from __future__ import annotations

import datetime as dt
import glob
import os
import re
import subprocess
import sys
from pathlib import Path

from .skills import Reply, skill

MAC = sys.platform == "darwin"
WIN = sys.platform.startswith("win")
SCREENSHOT_DIR = Path(os.environ.get("JARVIS_SCREENSHOT_DIR", Path.home() / "Pictures" / "Jarvis"))


class DeviceError(Exception):
    pass


def run(cmd: list[str], timeout: float = 10) -> str:
    """Run a command and return its output. Tests replace this function."""
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        raise DeviceError(f"{cmd[0]} is not available on this computer") from exc
    except subprocess.TimeoutExpired as exc:
        raise DeviceError(f"{cmd[0]} took too long") from exc
    if done.returncode != 0:
        raise DeviceError((done.stderr or done.stdout or "command failed").strip()[:200])
    return done.stdout.strip()


def osascript(script: str) -> str:
    return run(["osascript", "-e", script])


def powershell(script: str) -> str:
    return run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout=20)


def attempt(action, ok: str, skill_name: str = "device") -> Reply:
    """Run an action and turn failures into a spoken explanation."""
    try:
        result = action()
    except DeviceError as exc:
        return Reply(f"I couldn't do that: {exc}.", skill=skill_name)
    return Reply(result if isinstance(result, str) and result else ok, skill=skill_name)


# --- Apps ---------------------------------------------------------------------

APP_ALIASES = {
    "vs code": "Visual Studio Code", "vscode": "Visual Studio Code", "code": "Visual Studio Code",
    "chrome": "Google Chrome", "google chrome": "Google Chrome",
    "pycharm": "PyCharm", "terminal": "Terminal", "settings": "System Settings",
    "system preferences": "System Settings", "calculator": "Calculator", "notes": "Notes",
    "finder": "Finder", "safari": "Safari", "spotify": "Spotify", "whatsapp": "WhatsApp",
    "word": "Microsoft Word", "excel": "Microsoft Excel", "powerpoint": "Microsoft PowerPoint",
    "notepad": "Notepad", "explorer": "File Explorer", "file explorer": "File Explorer",
}


def _app_dirs() -> list[str]:
    if MAC:
        return ["/Applications", "/System/Applications", "/System/Applications/Utilities",
                "/Applications/Utilities", str(Path.home() / "Applications")]
    if WIN:
        return [os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"),
                os.path.expandvars(r"%AppData%\Microsoft\Windows\Start Menu\Programs")]
    return ["/usr/share/applications", str(Path.home() / ".local/share/applications")]


def find_app(name: str) -> str | None:
    """Return the path (or launch name) of an installed app matching `name`."""
    wanted = APP_ALIASES.get(name.lower(), name).lower()
    if WIN and wanted in ("notepad", "calculator", "file explorer"):
        return {"notepad": "notepad", "calculator": "calc", "file explorer": "explorer"}[wanted]
    ext = {True: ".app"}.get(MAC, ".lnk" if WIN else ".desktop")
    candidates = []
    for base in _app_dirs():
        pattern = os.path.join(base, "**", "*" + ext) if WIN else os.path.join(base, "*" + ext)
        candidates += glob.glob(pattern, recursive=WIN)
    exact = [c for c in candidates if Path(c).stem.lower() == wanted]
    if exact:
        return exact[0]
    partial = [c for c in candidates if wanted in Path(c).stem.lower()]
    return min(partial, key=len) if partial else None


def launch(path: str) -> None:
    if MAC:
        run(["open", path])
    elif WIN:
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        app_id = Path(path).stem
        try:
            run(["gtk-launch", app_id])
        except DeviceError:
            subprocess.Popen([app_id])


@skill(r"^(?:open|launch|start|run) (?:the |my )?(.+?)(?: app| application)?$", first=True)
async def open_app(m, _q):
    name = m.group(1).strip()
    if "." in name or name in FOLDERS or name in ("youtube", "google", "gmail", "github", "linkedin"):
        return None  # websites are handled by the web skill
    path = find_app(name)
    if not path:
        return None  # maybe it is a website; let the next skill try
    label = Path(path).stem if os.sep in path else name.title()
    return attempt(lambda: launch(path), f"Opening {label}.", "apps")


def quit_app(name: str) -> str:
    if MAC:
        osascript(f'tell application "{name}" to quit')
    elif WIN:
        run(["taskkill", "/IM", f"{name}.exe", "/F"])
    else:
        run(["pkill", "-f", name])
    return f"Closed {name}."


@skill(r"^(?:close|quit|exit|kill) (?:the |my )?(.+?)(?: app| application)?$", first=True)
async def close_app(m, _q):
    name = m.group(1).strip()
    path = find_app(name)
    label = Path(path).stem if path and os.sep in path else APP_ALIASES.get(name.lower(), name.title())
    return Reply(
        f"Close {label}? Anything unsaved in it may be lost. Say yes to confirm.",
        skill="apps",
        pending=lambda: quit_app(label),
    )


# --- Volume -------------------------------------------------------------------

def _win_key(vk: int, times: int = 1) -> None:
    import ctypes

    for _ in range(times):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)  # type: ignore[attr-defined]
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)  # type: ignore[attr-defined]


def get_volume() -> int:
    if MAC:
        return int(osascript("output volume of (get volume settings)"))
    if WIN:
        raise DeviceError("reading the exact volume needs a helper on Windows")
    out = run(["amixer", "get", "Master"])
    return int(re.search(r"\[(\d+)%\]", out).group(1))


def set_volume(level: int) -> str:
    level = max(0, min(100, level))
    if MAC:
        osascript(f"set volume output volume {level}")
    elif WIN:
        _win_key(0xAE, 50)  # all the way down, then up in 2% steps
        _win_key(0xAF, level // 2)
    else:
        run(["amixer", "-q", "set", "Master", f"{level}%"])
    return f"Volume set to {level} percent."


def change_volume(step: int) -> str:
    if WIN:
        _win_key(0xAF if step > 0 else 0xAE, abs(step) // 2)
        return "Volume up." if step > 0 else "Volume down."
    level = max(0, min(100, get_volume() + step))
    set_volume(level)
    return f"Volume {'up' if step > 0 else 'down'} to {level} percent."


def mute(on: bool) -> str:
    if MAC:
        osascript(f"set volume output muted {'true' if on else 'false'}")
    elif WIN:
        _win_key(0xAD)
    else:
        run(["amixer", "-q", "set", "Master", "mute" if on else "unmute"])
    return "Muted." if on else "Sound is back on."


@skill(r"\b(?:set )?(?:the )?volume (?:to |at )?(\d{1,3})(?: ?%| percent)?\b", first=True)
async def volume_set(m, _q):
    return attempt(lambda: set_volume(int(m.group(1))), "Done.", "volume")


@skill(r"\b(volume up|turn (?:it|the volume|the sound) up|louder|increase (?:the )?volume)\b", first=True)
async def volume_up(_m, _q):
    return attempt(lambda: change_volume(+10), "Volume up.", "volume")


@skill(r"\b(volume down|turn (?:it|the volume|the sound) down|quieter|lower (?:the )?volume|decrease (?:the )?volume)\b", first=True)
async def volume_down(_m, _q):
    return attempt(lambda: change_volume(-10), "Volume down.", "volume")


@skill(r"^(unmute|mute)(?: the)?(?: sound| volume| audio)?$", first=True)
async def volume_mute(m, _q):
    return attempt(lambda: mute(m.group(1) == "mute"), "Done.", "volume")


@skill(r"\bwhat(?:'s| is) the volume\b|\bvolume level\b|^volume$", first=True)
async def volume_get(_m, _q):
    return attempt(lambda: f"The volume is at {get_volume()} percent.", "", "volume")


# --- Brightness ---------------------------------------------------------------

def change_brightness(up: bool) -> str:
    if MAC:
        code = 144 if up else 145
        for _ in range(3):
            osascript(f'tell application "System Events" to key code {code}')
    elif WIN:
        powershell(
            "$b=(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness;"
            f"$n=[Math]::Max(0,[Math]::Min(100,$b{'+' if up else '-'}20));"
            "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1,$n)"
        )
    else:
        run(["brightnessctl", "set", "20%+" if up else "20%-"])
    return "Brighter." if up else "Dimmer."


@skill(r"\b(?:brightness (up|down)|(increase|decrease|raise|lower) (?:the )?brightness|(brighter|dimmer)|make (?:the )?screen (brighter|darker|dimmer))\b", first=True)
async def brightness(m, q):
    up = any(w in q for w in ("up", "increase", "raise", "brighter"))
    return attempt(lambda: change_brightness(up), "Done.", "brightness")


# --- Media --------------------------------------------------------------------

def media(command: str) -> str:
    if MAC:
        player = "Spotify" if "Spotify" in run(["ps", "-axco", "command"]) else "Music"
        verb = {"playpause": "playpause", "next": "next track", "previous": "previous track"}[command]
        osascript(f'tell application "{player}" to {verb}')
    elif WIN:
        _win_key({"playpause": 0xB3, "next": 0xB0, "previous": 0xB1}[command])
    else:
        run(["playerctl", {"playpause": "play-pause", "next": "next", "previous": "previous"}[command]])
    return {"playpause": "Done.", "next": "Next track.", "previous": "Previous track."}[command]


@skill(r"^(pause|resume|play pause|pause (?:the )?(?:music|song)|resume (?:the )?(?:music|song))$", first=True)
async def media_pause(_m, _q):
    return attempt(lambda: media("playpause"), "Done.", "media")


@skill(r"^(?:next|skip)(?: (?:song|track))?$|^skip (?:this )?(?:song|track)$", first=True)
async def media_next(_m, _q):
    return attempt(lambda: media("next"), "Next track.", "media")


@skill(r"^(?:previous|last|go back)(?: (?:song|track))?$", first=True)
async def media_prev(_m, _q):
    return attempt(lambda: media("previous"), "Previous track.", "media")


# --- Screenshots and folders ----------------------------------------------------

def take_screenshot() -> str:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = SCREENSHOT_DIR / f"screenshot-{dt.datetime.now():%Y%m%d-%H%M%S}.png"
    if MAC:
        run(["screencapture", "-x", str(path)])
    elif WIN:
        powershell(
            "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
            "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds;"
            "$i=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
            "$g=[System.Drawing.Graphics]::FromImage($i);$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size);"
            f"$i.Save('{path}')"
        )
    else:
        try:
            run(["gnome-screenshot", "-f", str(path)])
        except DeviceError:
            run(["import", "-window", "root", str(path)])
    return f"Screenshot saved to {path.parent.name}/{path.name}."


@skill(r"\b(take a |take |grab a )?screenshot\b|\bscreen ?shot\b|\bcapture (?:the |my )?screen\b", first=True)
async def screenshot(_m, _q):
    return attempt(take_screenshot, "Screenshot saved.", "screenshot")


FOLDERS = {"downloads": "Downloads", "documents": "Documents", "desktop": "Desktop",
           "pictures": "Pictures", "photos": "Pictures", "music": "Music", "videos": "Videos",
           "movies": "Movies", "home": ""}


@skill(r"^(?:open|show)(?: (?:my|the))? (downloads|documents|desktop|pictures|photos|music|videos|movies|home)(?: folder)?$", first=True)
async def open_folder(m, _q):
    path = Path.home() / FOLDERS[m.group(1)]

    def go():
        if not path.exists():
            raise DeviceError(f"there is no {path.name} folder")
        launch(str(path)) if not WIN else os.startfile(str(path))  # type: ignore[attr-defined]

    return attempt(go, f"Opening {m.group(1)}.", "files")


# --- Status -------------------------------------------------------------------

def battery_status() -> str:
    try:
        import psutil
    except ImportError as exc:
        raise DeviceError("install psutil to read the battery") from exc
    b = psutil.sensors_battery()
    if b is None:
        return "This computer doesn't report a battery."
    state = "charging" if b.power_plugged else "on battery"
    left = ""
    if not b.power_plugged and b.secsleft and b.secsleft > 0:
        h, m = divmod(b.secsleft // 60, 60)
        left = f", about {h} hours {m} minutes left" if h else f", about {m} minutes left"
    return f"Battery is at {round(b.percent)} percent, {state}{left}."


def system_status() -> str:
    try:
        import psutil
    except ImportError as exc:
        raise DeviceError("install psutil to read system stats") from exc
    cpu = psutil.cpu_percent(interval=0.3)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(str(Path.home()))
    return (f"CPU is at {round(cpu)} percent, memory at {round(mem.percent)} percent, "
            f"and you have {disk.free / 1e9:.0f} gigabytes of disk space free.")


@skill(r"\bbattery\b|\bhow much charge\b", first=True)
async def battery(_m, _q):
    return attempt(battery_status, "", "status")


@skill(r"\b(system (status|stats|info)|cpu|memory usage|ram usage|how much (ram|memory)|disk space|how(?:'s| is) (?:my |the )?(?:computer|system|pc|mac)( doing)?)\b", first=True)
async def system(_m, _q):
    return attempt(system_status, "", "status")


# --- Power (always confirmed) -------------------------------------------------

def power(action: str) -> str:
    if action == "lock":
        if MAC:
            run(["pmset", "displaysleepnow"])
        elif WIN:
            run(["rundll32.exe", "user32.dll,LockWorkStation"])
        else:
            run(["loginctl", "lock-session"])
        return "Locked."
    if MAC:
        verb = {"shutdown": "shut down", "restart": "restart", "sleep": "sleep"}[action]
        osascript(f'tell application "System Events" to {verb}')
    elif WIN:
        cmd = {"shutdown": ["shutdown", "/s", "/t", "5"], "restart": ["shutdown", "/r", "/t", "5"],
               "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]}[action]
        run(cmd)
    else:
        run(["systemctl", {"shutdown": "poweroff", "restart": "reboot", "sleep": "suspend"}[action]])
    return {"shutdown": "Shutting down.", "restart": "Restarting.", "sleep": "Going to sleep."}[action]


@skill(r"\block (?:the |my )?(?:screen|computer|pc|mac|laptop)\b|^lock$", first=True)
async def lock(_m, _q):
    return attempt(lambda: power("lock"), "Locked.", "power")


@skill(r"\b(shut ?down|power off|turn off) (?:the |my )?(?:computer|pc|mac|laptop|system)\b|^shut ?down$", first=True)
async def shutdown(_m, _q):
    return Reply("Shut down the computer? Unsaved work will be lost. Say yes to confirm.",
                 skill="power", pending=lambda: power("shutdown"))


@skill(r"\b(restart|reboot) (?:the |my )?(?:computer|pc|mac|laptop|system)\b|^(restart|reboot)$", first=True)
async def restart(_m, _q):
    return Reply("Restart the computer? Unsaved work will be lost. Say yes to confirm.",
                 skill="power", pending=lambda: power("restart"))


@skill(r"\b(?:put (?:the |my )?(?:computer|pc|mac|laptop) to sleep|(?:computer|pc|mac|laptop) sleep|go to sleep)\b", first=True)
async def sleep(_m, _q):
    return Reply("Put the computer to sleep? Say yes to confirm.",
                 skill="power", pending=lambda: power("sleep"))
