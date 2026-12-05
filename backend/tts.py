"""Offline text to speech.

Jarvis uses Kokoro (https://github.com/thewh1teagle/kokoro-onnx), a small
neural voice that sounds natural and runs on the CPU, when `kokoro-onnx` is
installed. Its model (about 340 MB) is downloaded once to ~/.cache/jarvis.
Speech is made a sentence at a time, so Jarvis starts talking almost at once.

Without Kokoro it falls back to the voices built into the operating system:
`say` on macOS, the speech synthesizer on Windows, espeak on Linux.

Settings: JARVIS_TTS_VOICE picks the voice (Kokoro: bm_george, bm_fable,
am_michael, af_heart and others; macOS: e.g. "Daniel"), JARVIS_TTS_SPEED the
Kokoro speed (default 1.05), JARVIS_TTS_ENGINE=system forces the OS voices.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

log = logging.getLogger("jarvis.tts")

VOICE = os.environ.get("JARVIS_TTS_VOICE", "")
RATE = os.environ.get("JARVIS_TTS_RATE", "")  # words per minute, OS voices only
SPEED = float(os.environ.get("JARVIS_TTS_SPEED", "1.05"))
ENGINE = os.environ.get("JARVIS_TTS_ENGINE", "auto").lower()  # auto, kokoro or system
KOKORO_DIR = Path(os.environ.get("JARVIS_KOKORO_DIR", Path.home() / ".cache" / "jarvis" / "kokoro"))
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KOKORO_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
DEFAULT_KOKORO_VOICE = "bm_george"  # British, calm, a little dry

_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_cancel = threading.Event()
_kokoro = None
_kokoro_failed = False
on_level = None  # optional callback(level 0..1) while speaking, for the sphere


def clean(text: str) -> str:
    """Make text pleasant to hear: drop markdown, URLs and emoji."""
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*_`#>|~]", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])", text)
    out: list[str] = []
    for p in parts:  # merge very short bits so the voice doesn't sound choppy
        if out and len(out[-1]) < 25:
            out[-1] += " " + p
        else:
            out.append(p)
    return [p for p in out if p.strip()]


# --- Kokoro (neural, offline) -----------------------------------------------------

def _download_kokoro() -> bool:
    KOKORO_DIR.mkdir(parents=True, exist_ok=True)
    for name in KOKORO_FILES:
        target = KOKORO_DIR / name
        if target.exists() and target.stat().st_size > 1_000_000:
            continue
        log.info("Downloading the Kokoro voice (%s), once", name)
        tmp = target.with_suffix(".part")
        try:
            urllib.request.urlretrieve(KOKORO_URL + name, tmp)
            tmp.replace(target)
        except OSError as exc:
            log.warning("Couldn't download %s: %s", name, exc)
            return False
    return True


def _espeak_config():
    """espeak-ng (used to turn words into sounds) can't read its data from a path
    with spaces, so copy it somewhere safe when needed."""
    import espeakng_loader
    from kokoro_onnx.config import EspeakConfig

    data = espeakng_loader.get_data_path()
    if " " in data:
        safe = Path.home() / ".cache" / "jarvis" / "espeak-ng-data"
        if " " in str(safe):
            return None
        if not (safe / "phontab").exists():
            shutil.copytree(data, safe, dirs_exist_ok=True)
        data = str(safe)
    return EspeakConfig(lib_path=espeakng_loader.get_library_path(), data_path=data)


def _load_kokoro():
    global _kokoro, _kokoro_failed
    if _kokoro is not None or _kokoro_failed or ENGINE == "system":
        return _kokoro
    try:
        from kokoro_onnx import Kokoro

        if not _download_kokoro():
            raise RuntimeError("model files missing")
        _kokoro = Kokoro(str(KOKORO_DIR / KOKORO_FILES[0]), str(KOKORO_DIR / KOKORO_FILES[1]),
                         espeak_config=_espeak_config())
        _kokoro.create("Ready.", voice=kokoro_voice(), speed=SPEED, lang=_lang())  # warm up
        log.info("Voice: Kokoro %s", kokoro_voice())
    except Exception as exc:  # noqa: BLE001 - any failure means "use the OS voice"
        _kokoro_failed = True
        log.info("Kokoro voice unavailable (%s); using the system voice", exc)
    return _kokoro


_form_voice = ""


def set_voice(voice: str) -> None:
    """Use this Kokoro voice for the current form (Jarvis, Alfred, ...). JARVIS_TTS_VOICE still wins."""
    global _form_voice
    _form_voice = voice


def kokoro_voice() -> str:
    for v in (VOICE, _form_voice):
        if re.match(r"^[a-z]{2}_\w+$", v or ""):
            return v
    return DEFAULT_KOKORO_VOICE


def _lang() -> str:
    return "en-gb" if kokoro_voice()[0] == "b" else "en-us"


def _speak_kokoro(text: str) -> None:
    import numpy as np
    import sounddevice as sd

    queue: list = []
    ready = threading.Condition()
    done = {"made": False}

    def make():
        for part in sentences(text):
            if _cancel.is_set():
                break
            samples, rate = _kokoro.create(part, voice=kokoro_voice(), speed=SPEED, lang=_lang())
            with ready:
                queue.append((samples, rate))
                ready.notify()
        with ready:
            done["made"] = True
            ready.notify()

    threading.Thread(target=make, daemon=True).start()
    while not _cancel.is_set():
        with ready:
            while not queue and not done["made"] and not _cancel.is_set():
                ready.wait(0.1)
            if not queue:
                break
            samples, rate = queue.pop(0)
        if on_level:
            # 50 ms loudness steps, sent while the audio plays
            step = rate // 20
            levels = [float(np.sqrt(np.mean(samples[i:i + step] ** 2))) * 5 for i in range(0, len(samples), step)]
            threading.Thread(target=_send_levels, args=(levels,), daemon=True).start()
        sd.play(samples, rate)
        while sd.get_stream().active and not _cancel.is_set():
            sd.sleep(30)
        if _cancel.is_set():
            sd.stop()
    if on_level:
        on_level(0.0)


def _send_levels(levels: list[float]) -> None:
    import time

    for lv in levels:
        if _cancel.is_set():
            break
        on_level(min(1.0, lv))
        time.sleep(0.05)


# --- Operating system voices ------------------------------------------------------

def _command(text: str) -> list[str] | None:
    if sys.platform == "darwin":
        cmd = ["say"]
        if VOICE and "_" not in VOICE:
            cmd += ["-v", VOICE]
        if RATE:
            cmd += ["-r", RATE]
        return cmd + [text]
    if sys.platform.startswith("win"):
        safe = text.replace("'", "''")
        voice = f"$s.SelectVoice('{VOICE}');" if VOICE and "_" not in VOICE else ""
        rate = f"$s.Rate={max(-10, min(10, (int(RATE) - 180) // 15))};" if RATE else ""
        return ["powershell", "-NoProfile", "-Command",
                f"Add-Type -AssemblyName System.Speech;$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                f"{voice}{rate}$s.Speak('{safe}')"]
    for tool in ("espeak-ng", "espeak", "spd-say"):
        if shutil.which(tool):
            cmd = [tool]
            if VOICE and tool != "spd-say" and "_" not in VOICE:
                cmd += ["-v", VOICE]
            return cmd + [text]
    return None


def _speak_system(text: str) -> None:
    global _proc
    cmd = _command(text)
    if not cmd:
        return
    with _lock:
        if _cancel.is_set():
            return
        _proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        _proc.wait(timeout=120)
    except subprocess.TimeoutExpired:
        stop()


# --- Public API ---------------------------------------------------------------------

def warm() -> None:
    """Load the neural voice ahead of time (it takes a second)."""
    _load_kokoro()


def engine() -> str:
    return "kokoro" if _load_kokoro() is not None else ("system" if _command("x") else "none")


def available() -> bool:
    return _kokoro is not None or _command("test") is not None


def speak(text: str) -> None:
    """Say `text` out loud and return when finished (or when stopped)."""
    text = clean(text)
    if not text:
        return
    _cancel.clear()
    if _load_kokoro() is not None:
        try:
            _speak_kokoro(text)
            return
        except Exception as exc:  # noqa: BLE001 - e.g. no audio output device
            log.warning("Kokoro playback failed (%s); using the system voice", exc)
    _speak_system(text)


def stop() -> None:
    """Cut off whatever is being said."""
    _cancel.set()
    with _lock:
        if _proc and _proc.poll() is None:
            _proc.terminate()
