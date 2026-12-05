"""Offline text to speech with the voices built into the operating system.

macOS uses `say`, Windows uses the built-in speech synthesizer through
PowerShell, and Linux uses espeak-ng, espeak or spd-say. Set JARVIS_TTS_VOICE
to pick a voice (for example "Daniel" on macOS, "Microsoft David" on Windows).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading

VOICE = os.environ.get("JARVIS_TTS_VOICE", "")
RATE = os.environ.get("JARVIS_TTS_RATE", "")  # words per minute, e.g. 190

_lock = threading.Lock()
_proc: subprocess.Popen | None = None


def clean(text: str) -> str:
    """Make text pleasant to hear: drop markdown, URLs and emoji."""
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*_`#>|~]", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _command(text: str) -> list[str] | None:
    if sys.platform == "darwin":
        cmd = ["say"]
        if VOICE:
            cmd += ["-v", VOICE]
        if RATE:
            cmd += ["-r", RATE]
        return cmd + [text]
    if sys.platform.startswith("win"):
        safe = text.replace("'", "''")
        voice = f"$s.SelectVoice('{VOICE}');" if VOICE else ""
        rate = f"$s.Rate={max(-10, min(10, (int(RATE) - 180) // 15))};" if RATE else ""
        return ["powershell", "-NoProfile", "-Command",
                f"Add-Type -AssemblyName System.Speech;$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                f"{voice}{rate}$s.Speak('{safe}')"]
    for tool in ("espeak-ng", "espeak", "spd-say"):
        if shutil.which(tool):
            cmd = [tool]
            if VOICE and tool != "spd-say":
                cmd += ["-v", VOICE]
            return cmd + [text]
    return None


def available() -> bool:
    return _command("test") is not None


def speak(text: str) -> None:
    """Say `text` out loud and return when finished (or when stopped)."""
    global _proc
    text = clean(text)
    cmd = _command(text) if text else None
    if not cmd:
        return
    with _lock:
        _proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        _proc.wait(timeout=120)
    except subprocess.TimeoutExpired:
        stop()


def stop() -> None:
    """Cut off whatever is being said."""
    with _lock:
        if _proc and _proc.poll() is None:
            _proc.terminate()
