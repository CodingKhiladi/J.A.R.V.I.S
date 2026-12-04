# J.A.R.V.I.S

A voice assistant you talk to in the browser. A Python (FastAPI) backend handles the skills, and Claude handles open questions. Say "Jarvis", ask for anything, and it answers out loud.

<!-- Demo: add a screenshot or 20–30 second GIF here, e.g. ![Demo](docs/demo.gif) -->

## Features

- **Voice in and out:** push-to-talk (click the core or press Space), or a hands-free "Jarvis" wake word. Replies are spoken with your system's voices.
- **AI brain:** questions the built-in skills can't answer go to Claude, with memory of the conversation. This is optional: without an API key, Jarvis falls back to Wikipedia.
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
  | "Tell me a joke" / "Help" | Jokes, and a list of what Jarvis can do |

- **Interface:** a dark console built around a circuit-trace sphere: a pulsing core held by two gimbal rings, instrument brackets and energy flowing through the traces. It reacts when Jarvis is listening, thinking or speaking. There are cards for weather, Wikipedia and notes, and the layout works on phones.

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

It opens at http://localhost:8000. Allow microphone access when the browser asks.

### Running in PyCharm

1. Open the project folder, the one that contains `run.py`.
2. Open the **Terminal** tab at the bottom and install the packages: `pip install -r requirements.txt`. Use the same Python interpreter PyCharm runs the project with.
3. Right-click `run.py` and choose **Run 'run'**. Don't run `backend/main.py` directly.

If something is missing, `run.py` prints what is wrong and the exact command to fix it in the Run window. The browser opens only once the server is ready.

### Turn on the AI brain (optional)

Get an API key at [console.anthropic.com](https://console.anthropic.com), then either export it or put it in a `.env` file. `cp .env.example .env` creates one from the template.

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

When the AI pill in the top bar turns green, the brain is on. Jarvis uses `claude-opus-5-5` at low effort, which keeps replies quick. If a request is declined, it is retried on a fallback model.

### Settings

| Variable | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | Turns on the AI brain |
| `JARVIS_MODEL` | `claude-opus-5-5` | Claude model for the brain |
| `JARVIS_CITY` | none | Default city for "what's the weather" |
| `JARVIS_MUSIC_DIR` | `~/Music` | Folder "play music" picks songs from |
| `JARVIS_HOST` / `JARVIS_PORT` | `127.0.0.1` / `8000` | Server address |
| `JARVIS_DATA_DIR` | `./data` | Where notes are saved |

## How it works

```
Browser (frontend/)                      Python (backend/)
┌──────────────────────────────┐        ┌──────────────────────────────────┐
│ Web Speech API → text        │  POST  │ main.py   FastAPI: /api/command    │
│ text → /api/command ─────────┼───────▶│ skills.py regex-routed skills      │
│ reply ← speechSynthesis      │◀───────┤   no match? → brain.py (Claude)    │
│ actions: open URL, timers    │  JSON  │ memory.py notes in a JSON file     │
└──────────────────────────────┘        └──────────────────────────────────┘
```

1. The browser turns your speech into text and sends it to `/api/command`.
2. `skills.py` tries each skill's pattern in order. Weather, maths, timers and the other skills reply in milliseconds.
3. If no skill matches, `brain.py` asks Claude, keeping the last 20 messages of the conversation for context.
4. The reply comes back as JSON, with optional `action` and `card` fields. The browser speaks the reply, runs the action (open a tab, start a timer) and draws the card.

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
| `GET` | `/api/status` | none | `{"online", "version", "ai", "model"}` |
| `GET` | `/api/notes` | none | `{"notes": [...]}` |
| `POST` | `/api/reset` | `{"session": "..."}` | Clears the AI conversation memory for that session |

Interactive docs are at http://localhost:8000/docs.

## Development

```bash
pip install -r requirements-dev.txt
pytest
JARVIS_RELOAD=1 python run.py    # auto-restart on code changes
```

The tests run offline. The AI brain is tested with a fake client, so no API key is needed.

## Project layout

```
backend/   main.py (API) · skills.py · brain.py (Claude) · memory.py
frontend/  index.html · styles.css · app.js · sphere.js (the animated core)
tests/     test_skills.py · test_brain.py
run.py     starts the server and opens the browser
```

## Roadmap

- [ ] Streaming replies, so speech starts before the full answer is ready
- [ ] Let the AI brain call skills as tools ("set a timer when the pasta's done")
- [ ] Reminders at a set time, not only countdowns
- [ ] News headlines and calendar
- [ ] Desktop app packaging

## License

MIT
