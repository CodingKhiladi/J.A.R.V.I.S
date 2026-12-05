# J.A.R.V.I.S

Your own AI friend that lives on your computer and works without the internet. Say "Hey Jarvis" and talk to it like a friend: chat about your day, vent, ask anything, get roasted and roast it back. It has moods, remembers what you tell it, controls your computer and talks back, all on-device. Claude can be plugged in as an optional cloud brain.

<!-- Demo: add a screenshot or 20–30 second GIF here, e.g. ![Demo](docs/demo.gif) -->

## Features

- **Offline voice:** an always-on "Hey Jarvis" wake word ([openWakeWord](https://github.com/dscripka/openWakeWord)), speech recognition with [faster-whisper](https://github.com/SYSTRAN/faster-whisper), and a natural neural voice ([Kokoro](https://github.com/thewh1teagle/kokoro-onnx)) that starts talking within half a second. Audio never leaves the computer.
- **A real app:** Jarvis opens in its own window, not a browser tab. On a Mac, `python scripts/make_mac_app.py` installs Jarvis.app with its own icon, so you can launch it from Spotlight, Launchpad or the Dock.
- **Device control:** open and close apps, set the volume, change the brightness, pause or skip music, take screenshots, open folders, check the battery and system load, lock, sleep, restart and shut down. Anything that could lose work asks "Say yes to confirm" first.
- **A friend, not a menu:** Jarvis chats casually, matches your language (Hinglish included), teases, roasts you back and has moods that tint the core: gold when happy, blue when sad, red when annoyed, pink when affectionate. It remembers what you tell it about yourself and brings it up later. Ask "what do you know about me?" to see it, or say "forget everything about me" to wipe it.
- **It acts on what you mean:** when you phrase a command in your own words, the AI brain turns it into the command itself, so "it's way too loud in here" works, and risky actions still ask first.
- **Agent mode:** say or type "agent, fix the failing test in my project" and Jarvis works on it by himself, like a coding agent: he lists, reads and searches files, edits them, runs commands and checks the result, all with a model on your Mac (Ollama tool calling). Reading is free; writing a file or running anything that could change something asks you to say yes first, everything stays inside the workspace folder (`JARVIS_WORKSPACE`, default your home; or say "agent, in ~/project: ..."), and dangerous commands are refused outright. He ends with what he really changed, because small models sometimes claim edits that never happened. Say "stop agent" to cancel. Use a stronger model for better results: `ollama pull qwen2.5:14b` (about 9 GB), picked up automatically (`JARVIS_AGENT_MODEL` overrides).
- **Local AI brain:** open questions go to a model running on your machine through [Ollama](https://ollama.com), with memory of the conversation. Claude is an optional cloud brain, and without either, Jarvis falls back to Wikipedia.
- **Built-in skills:** these answer instantly, and most work without an API key.

  | Say | What happens |
  |---|---|
  | "What's the weather in Delhi?" | Live weather card (Open-Meteo, no key needed) |
  | "What is 18% of 2450?" | Safe maths, without `eval` |
  | "Tell me about black holes" | Wikipedia summary with an image |
  | "Open GitHub" / "Open example.com" | Opens the site |
  | "Search for Python tutorials" | Google search |
  | "Play lofi beats on YouTube" | YouTube search |
  | "Set a timer for 5 minutes" | Countdown with a sound and a notification |
  | "Remember to call mom" / "What are my notes?" | Saved notes |
  | "Play music" | Plays a random song from your music folder |
  | "What time is it?" / "What's the date?" | Time and date |
  | "Open Spotify" / "Close Safari" | Opens or quits an app (closing asks first) |
  | "Set volume to 40" / "Mute" / "Louder" | Volume |
  | "Brightness up" / "Next song" / "Pause" | Screen and media keys |
  | "Take a screenshot" / "Open downloads" | Saved to `~/Pictures/Jarvis` / opens the folder |
  | "Battery" / "How's my computer doing?" | Battery, CPU, memory and disk |
  | "Lock the screen" / "Shut down the computer" | Power (shut down, restart and sleep ask first) |
  | "Remind me to call mom at 5 pm" / "Remind me in 20 minutes to stretch" | Spoken reminders that survive a restart ("What are my reminders?", "Clear my reminders") |
  | "Focus mode for 45 minutes" / "End focus" | Mutes the sound and tells you when the time is up |
  | "Is my Mac secure?" | Reads the real state of disk encryption, firewall, SIP and Gatekeeper, and counts apps listening for outside connections (Mac only) |
  | "Tell me a joke" / "Help" | Jokes, and a list of what Jarvis can do |

- **Interface:** a dark console built around a circuit-trace sphere: a pulsing core held by two gimbal rings, instrument brackets and energy flowing through the traces. It reacts when Jarvis is listening, thinking or speaking, leans toward your cursor, glows when you hover over it and surges when clicked. Spoken commands appear live in the log, even when you talked to Jarvis from across the room. There are cards for weather, Wikipedia and notes, and the layout works on phones.

## Quick start

Requires Python 3.10+ and Chrome, Edge or Safari for voice input. Typing works in any browser.

```bash
git clone https://github.com/CodingKhiladi/J.A.R.V.I.S.git
cd J.A.R.V.I.S
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

It opens at http://localhost:8000. Typing and the browser's push-to-talk work right away. For the full offline assistant, add the voice packages and a local model below.

### Go offline: voice and a local brain

1. Install the voice packages. The first start downloads the wake word and Whisper models once (about 150 MB), and after that everything runs offline.

   ```bash
   pip install -r requirements-offline.txt
   ```

2. Install [Ollama](https://ollama.com/download), then pull a model:

   ```bash
   ollama pull llama3.1:8b
   ```

3. Run `python run.py`. Jarvis opens in its own window. To get a Mac app you can open from Spotlight or the Dock, run `python scripts/make_mac_app.py` once, using the project's Python. The top bar shows **Voice offline** and **AI local** when both are on. Say "Hey Jarvis", pause for a moment, then give the command.

Talking to it:

- **Follow-ups:** after each answer Jarvis keeps listening for 5 seconds, so you can carry on without saying "Hey Jarvis" again.
- **Interrupting:** say "Hey Jarvis" while it is talking, and it stops and listens to your new command. You can also click the core or press Space. With headphones, set `JARVIS_BARGE_IN=speech` and simply start talking over it. With speakers that would make Jarvis hear itself, so the wake word is the default.
- **Stopping:** "stop", "never mind" or "that's all".

On macOS, the first start asks for microphone access for the app that runs Python (Terminal, PyCharm or iTerm). Allow it in System Settings, Privacy & Security, Microphone, then restart Jarvis. Device control works on macOS, Windows and Linux. On Linux it uses `amixer`, `playerctl`, `brightnessctl` and `espeak`, if they are installed.

### Running in PyCharm

1. Open the project folder, the one that contains `run.py`.
2. Open the **Terminal** tab at the bottom and install the packages: `pip install -r requirements.txt`. Use the same Python interpreter PyCharm runs the project with.
3. Right-click `run.py` and choose **Run 'run'**. Don't run `backend/main.py` directly.

If something is missing, `run.py` prints what is wrong and the exact command to fix it in the Run window. The browser opens only once the server is ready.

### Add Claude as a cloud brain (optional)

Get an API key at [console.anthropic.com](https://console.anthropic.com), then either export it or put it in a `.env` file. `cp .env.example .env` creates one from the template.

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

The top bar then shows **AI cloud**. Jarvis uses `claude-opus-5-5` at low effort, which keeps replies quick. If a request is declined, it is retried on a fallback model. When both brains are available, the local one answers first. Set `JARVIS_BRAIN=claude` to prefer Claude.

### Settings

| Variable | Default | What it does |
|---|---|---|
| `JARVIS_BRAIN` | `auto` | `auto` (local first), `local` or `claude` |
| `JARVIS_LOCAL_MODEL` | `llama3.1:8b` | Ollama model for the local brain. On 8 GB Macs use `llama3.2` |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Where Ollama runs |
| `JARVIS_VOICE` | `1` | `0` turns the offline voice off |
| `JARVIS_WHISPER` | `small.en` | Whisper model: `base.en` is faster, `medium.en` more accurate |
| `JARVIS_UI` | `app` | `app` (own window), `browser` or `none` (server only) |
| `JARVIS_BARGE_IN` | `wake` | How to interrupt Jarvis: `wake` ("Hey Jarvis"), `speech` (just talk; headphones) or `off` |
| `JARVIS_FOLLOW_UP` | `5` | Seconds to keep listening after an answer; `0` turns follow-ups off |
| `JARVIS_WAKE_THRESHOLD` | `0.5` | Wake word sensitivity from 0 to 1. Lower it if Jarvis misses you |
| `JARVIS_TTS_VOICE` | `bm_george` | Kokoro voice: `bm_george`, `bm_fable`, `bm_lewis`, `am_michael`, `am_puck`, `af_heart` and more. With `JARVIS_TTS_ENGINE=system`, a system voice such as `Daniel` |
| `JARVIS_TTS_SPEED` | `1.05` | How fast the Kokoro voice talks |
| `JARVIS_SCREENSHOT_DIR` | `~/Pictures/Jarvis` | Where screenshots are saved |
| `ANTHROPIC_API_KEY` | none | Turns on Claude as the cloud brain |
| `JARVIS_MODEL` | `claude-opus-5-5` | Claude model for the brain |
| `JARVIS_CITY` | none | Default city for "what's the weather" |
| `JARVIS_MUSIC_DIR` | `~/Music` | Folder "play music" picks songs from |
| `JARVIS_HOST` / `JARVIS_PORT` | `127.0.0.1` / `8000` | Server address |
| `JARVIS_DATA_DIR` | `./data` | Where notes are saved |

## How it works

```
 microphone                                   Python (backend/)
     │        ┌───────────────────────────────────────────────────────────────┐
     └───────▶│ voice.py   openWakeWord "hey jarvis" → record → faster-whisper │
              │ main.py    FastAPI: /api/command, /ws events, confirmations    │
              │ skills.py  regex-routed skills · device.py  apps, volume, power │
              │ no match → local_brain.py (Ollama) or brain.py (Claude)        │
 speakers ◀───┤ tts.py     say / Windows speech / espeak                      │
              └──────────────┬────────────────────────────────────────────────┘
                             │ WebSocket events, JSON replies
              ┌──────────────▼────────────────────────────────────────────────┐
              │ Browser (frontend/): sphere, captions, log, cards, typing      │
              └───────────────────────────────────────────────────────────────┘
```

1. `voice.py` listens for "Hey Jarvis" in 80 ms frames. After the wake word it records until you stop talking, then Whisper turns the audio into text on the CPU.
2. `skills.py` tries each skill's pattern in order. Device control, weather, maths, timers and the other skills reply in milliseconds. Shutting down, restarting, sleeping and closing apps wait for a "yes".
3. If no skill matches, the local model in Ollama answers (or Claude, if configured), keeping the last 20 messages of the conversation for context.
4. Jarvis speaks the reply and runs the action itself, and every open browser tab shows it live over `/ws`. Typed commands still go through `/api/command`, and without the voice packages the browser's speech recognition is used instead.

### Add your own skill

```python
# backend/skills.py
@skill(r"^flip a coin$")
async def coin(_match, _query):
    return Reply(random.choice(["Heads.", "Tails."]), skill="coin")
```

### API

| Method | Path | Body | Returns |
|---|---|---|---|
| `POST` | `/api/command` | `{"text": "...", "session": "..."}` | `{"reply", "skill", "action", "card", "ms"}` |
| `GET` | `/api/status` | none | `{"online", "version", "ai", "brain", "model", "voice", "tts"}` |
| `POST` | `/api/voice/listen` | none | Starts listening now, as if "Hey Jarvis" was said |
| `WS` | `/ws` | none | Live events: `state`, `level`, `heard`, `reply`, `timer_done` |
| `GET` | `/api/notes` | none | `{"notes": [...]}` |
| `POST` | `/api/reset` | `{"session": "..."}` | Clears the AI conversation memory for that session |

Interactive docs are at http://localhost:8000/docs.

## Development

```bash
pip install -r requirements-dev.txt
pytest
JARVIS_RELOAD=1 python run.py    # auto-restart on code changes
```

The tests run offline and never touch the real computer: device commands are recorded instead of run, both brains are faked, and the voice listener is fed synthetic audio.

## Project layout

```
backend/   main.py (API, events) · skills.py · device.py · voice.py · tts.py
           persona.py (personality, moods, memory of you)
           local_brain.py (Ollama) · brain.py (Claude) · memory.py
scripts/   make_mac_app.py (builds Jarvis.app) · make_icon.py
frontend/  index.html · styles.css · app.js · sphere.js (the animated core)
tests/     test_skills.py · test_brain.py · test_offline.py · test_persona.py
run.py     starts the server and opens the browser
```

## Roadmap

- [ ] Streaming replies, so speech starts before the full answer is ready
- [ ] Let the AI brain call skills as tools ("set a timer when the pasta's done")
- [ ] Reminders at a set time, not only countdowns
- [ ] News headlines and calendar
- [ ] Desktop app packaging
- [ ] Train a custom wake word, so you can rename Jarvis

## License

MIT
