"""Offline voice: an always-on "Hey Jarvis" wake word, on-device speech
recognition with Whisper, and spoken replies.

Pipeline (all on this computer, no internet):

    microphone -> openWakeWord ("hey jarvis") -> record until you stop talking
               -> faster-whisper (speech to text) -> Jarvis -> text to speech

Install the extra packages with `pip install -r requirements-offline.txt`.
Settings: JARVIS_VOICE=0 turns it off, JARVIS_WHISPER picks the Whisper model
(tiny.en, base.en, small.en; default base.en), JARVIS_WAKE_THRESHOLD sets the
wake word sensitivity (0 to 1, default 0.5).
"""

from __future__ import annotations

import asyncio
import logging
import os
import queue
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable

log = logging.getLogger("jarvis.voice")

RATE = 16000
FRAME = 1280  # 80 ms, the frame size openWakeWord expects
WHISPER_MODEL = os.environ.get("JARVIS_WHISPER", "base.en")
WAKE_THRESHOLD = float(os.environ.get("JARVIS_WAKE_THRESHOLD", "0.5"))
PACKAGES = ("numpy", "sounddevice", "openwakeword", "faster_whisper")


def missing_packages() -> list[str]:
    import importlib.util

    return [p for p in PACKAGES if importlib.util.find_spec(p) is None]


# --- Listening logic (no microphone needed, so it can be tested) ---------------

@dataclass
class Listener:
    """Turns a stream of 80 ms audio frames into wake / utterance events.

    `wake_score(frame)` returns the wake word probability for a frame. After the
    wake word, audio is collected until the speaker has been quiet for
    `end_silence` seconds. The wake word fires as "Jarvis" ends, so recording
    starts there and the name itself stays out of the command.
    """

    wake_score: Callable[[object], float]
    threshold: float = WAKE_THRESHOLD
    end_silence: float = 0.9
    no_speech_timeout: float = 5.0
    max_seconds: float = 12.0
    state: str = "idle"  # idle -> recording
    _buf: list = field(default_factory=list)
    _noise: float = 200.0
    _speech_started: bool = False
    _quiet_frames: int = 0
    _frames: int = 0

    def listen_now(self) -> None:
        """Start recording without waiting for the wake word."""
        self.state = "recording"
        self._buf, self._speech_started, self._quiet_frames, self._frames = [], False, 0, 0

    def feed(self, frame) -> tuple[str, object] | None:
        """Process one frame. Returns ("wake", None), ("utterance", audio),
        ("timeout", None) or None."""
        import numpy as np

        rms = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))
        if self.state == "idle":
            self._noise = 0.95 * self._noise + 0.05 * min(rms, 3000)
            if self.wake_score(frame) >= self.threshold:
                self.listen_now()
                return ("wake", None)
            return None

        # recording
        self._buf.append(frame)
        self._frames += 1
        loud = rms > max(self._noise * 2.5, 350)
        if loud:
            self._speech_started = True
            self._quiet_frames = 0
        else:
            self._quiet_frames += 1
        seconds = self._frames * FRAME / RATE
        quiet_for = self._quiet_frames * FRAME / RATE
        if (self._speech_started and quiet_for >= self.end_silence) or seconds >= self.max_seconds:
            audio = np.concatenate(self._buf)
            self.state = "idle"
            return ("utterance", audio)
        if not self._speech_started and seconds >= self.no_speech_timeout:
            self.state = "idle"
            return ("timeout", None)
        return None


_WAKE_PREFIX = re.compile(r"^\W*(?:(?:hey|hi|ok|okay|a)\W+)?(?:jarvis|jarvi|travis|service)\W*", re.I)


def clean_transcript(text: str) -> str:
    """Drop the wake word and filler Whisper sometimes adds."""
    text = text.strip()
    if text.lower().strip(" .") in ("", "you", "thank you", "thanks for watching", "bye"):
        return ""
    return _WAKE_PREFIX.sub("", text).strip()


# --- The always-on loop ---------------------------------------------------------

Handler = Callable[[str], Awaitable[dict]]
Emit = Callable[[dict], None]


class VoiceLoop:
    def __init__(self, loop: asyncio.AbstractEventLoop, handler: Handler, emit: Emit) -> None:
        self.loop = loop
        self.handler = handler
        self.emit = emit
        self.state = "off"
        self.error: str | None = None
        self._frames: queue.Queue = queue.Queue(maxsize=200)
        self._listen_now = threading.Event()
        self._stop = threading.Event()
        self._whisper = None
        self._wake = None

    # Public API -----------------------------------------------------------------

    def start(self) -> None:
        threading.Thread(target=self._run, name="jarvis-voice", daemon=True).start()

    def listen_now(self) -> None:
        self._listen_now.set()

    def stop(self) -> None:
        self._stop.set()

    def status(self) -> dict:
        return {"enabled": self.state not in ("off", "error"), "state": self.state,
                "error": self.error, "whisper": WHISPER_MODEL}

    # Internals ------------------------------------------------------------------

    def _set(self, state: str, **extra) -> None:
        self.state = state
        self.emit({"type": "state", "state": state, "source": "voice", **extra})

    def _load(self) -> None:
        self._set("loading")
        import openwakeword.utils
        from faster_whisper import WhisperModel
        from openwakeword.model import Model

        openwakeword.utils.download_models(model_names=["hey_jarvis"])  # no-op once cached
        self._wake = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
        log.info("Loading Whisper %s (first run downloads it once)", WHISPER_MODEL)
        self._whisper = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")

    def transcribe(self, audio) -> str:
        import numpy as np

        samples = audio.astype(np.float32) / 32768.0
        segments, _ = self._whisper.transcribe(
            samples, language="en", beam_size=1, condition_on_previous_text=False,
            initial_prompt="Jarvis, open Spotify. Set volume to 40. Take a screenshot.",
        )
        return " ".join(s.text for s in segments).strip()

    def _wake_score(self, frame) -> float:
        return float(self._wake.predict(frame).get("hey_jarvis", 0.0))

    def _run(self) -> None:
        try:
            self._load()
            import numpy as np
            import sounddevice as sd
        except Exception as exc:  # noqa: BLE001 - report any setup failure to the UI
            self.error = f"Offline voice couldn't start: {exc}"
            log.warning(self.error)
            self._set("error", error=self.error)
            return

        def on_audio(indata, _frames, _time, status):
            if status:
                log.debug("audio: %s", status)
            try:
                self._frames.put_nowait(indata[:, 0].copy())
            except queue.Full:
                pass

        listener = Listener(self._wake_score)
        try:
            stream = sd.InputStream(samplerate=RATE, channels=1, dtype="int16",
                                    blocksize=FRAME, callback=on_audio)
            stream.start()
        except Exception as exc:  # noqa: BLE001
            self.error = f"No microphone available: {exc}"
            log.warning(self.error)
            self._set("error", error=self.error)
            return

        log.info('Offline voice ready. Say "Hey Jarvis".')
        self._set("idle")
        last_level = 0.0
        while not self._stop.is_set():
            if self._listen_now.is_set():
                self._listen_now.clear()
                listener.listen_now()
                self._set("listening")
            try:
                frame = self._frames.get(timeout=0.5)
            except queue.Empty:
                continue

            if listener.state == "recording" and time.monotonic() - last_level > 0.08:
                level = min(1.0, float(np.sqrt(np.mean(frame.astype(np.float32) ** 2))) / 4000)
                self.emit({"type": "level", "level": round(level, 3)})
                last_level = time.monotonic()

            event = listener.feed(frame)
            if event is None:
                continue
            kind, audio = event
            if kind == "wake":
                self._set("listening")
            elif kind == "timeout":
                self._set("idle")
            elif kind == "utterance":
                follow_up = self._respond(audio)
                self._wake.reset()
                self._drain()
                if follow_up:
                    listener.listen_now()
                    self._set("listening")
                else:
                    self._set("idle")
        stream.stop()

    def _drain(self) -> None:
        """Throw away audio captured while Jarvis was busy or talking."""
        while not self._frames.empty():
            try:
                self._frames.get_nowait()
            except queue.Empty:
                break

    def _respond(self, audio) -> bool:
        """Transcribe, answer and speak. Returns True if Jarvis expects an answer."""
        from . import tts

        self._set("thinking")
        text = clean_transcript(self.transcribe(audio))
        if not text:
            return False
        self.emit({"type": "heard", "text": text})
        future = asyncio.run_coroutine_threadsafe(self.handler(text), self.loop)
        try:
            result = future.result(timeout=150)
        except Exception as exc:  # noqa: BLE001
            log.warning("Voice command failed: %s", exc)
            result = {"reply": "Something went wrong there, Boss.", "skill": "error"}
        self._set("speaking", text=result.get("reply", ""))
        tts.speak(result.get("reply", ""))
        return bool(result.get("confirm"))
