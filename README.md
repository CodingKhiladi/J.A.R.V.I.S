# J.A.R.V.I.S

A voice-controlled desktop assistant written in Python. Talk to it and it answers out loud, looks things up on Wikipedia, opens websites, plays your music and tells you the time.

<!-- Demo: add a 20–30 second GIF of it working here, e.g. ![Demo](demo.gif) -->

## Features
- 🎙️ Speech-to-text with Google Speech Recognition (Indian English by default)
- 🔊 Spoken replies with `pyttsx3`, which works offline on Windows, macOS and Linux
- 📖 Two-sentence Wikipedia summaries, with handling for ambiguous topics
- 🌐 Voice shortcuts for YouTube, Google and web searches
- 🎵 Plays a random song from your music folder
- 🕒 Tells the time, plus the odd programming joke

## Commands
| Say | What happens |
|---|---|
| "Wikipedia Albert Einstein" | Reads a short summary |
| "Open YouTube" / "Open Google" | Opens the site |
| "Search for python tutorials" | Runs a Google search |
| "Play music" | Plays a random song |
| "What's the time" | Tells you the time |
| "Tell me a joke" | Tells you a joke |
| "Exit" / "Goodbye" | Quits |

## Setup
Requires Python 3.9+ and a microphone.

```bash
git clone https://github.com/CodingKhiladi/J.A.R.V.I.S.git
cd J.A.R.V.I.S
pip install -r requirements.txt
python main.py
```

**If PyAudio fails to install:**
- macOS: run `brew install portaudio` first
- Linux: run `sudo apt install portaudio19-dev espeak` first

**Music folder:** the default is `~/Music`. To use a different folder:

```bash
JARVIS_MUSIC_DIR="/path/to/songs" python main.py
```

## How it works
`listen()` records from the microphone and sends the audio to Google's speech API. `handle()` matches keywords in the text and runs the right action. `speak()` reads the reply aloud using your system's text-to-speech engine.

## Roadmap
- [ ] Wake word ("Hey Jarvis") instead of always listening
- [ ] Weather and news
- [ ] Open local apps by name
- [ ] Smarter answers using an LLM API

## Contributing
Issues and pull requests are welcome. Pick something from the roadmap or suggest a new command.

## License
MIT
