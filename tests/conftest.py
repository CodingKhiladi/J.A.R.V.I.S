"""Keep tests away from the real microphone, Ollama and Claude."""

import os

os.environ["JARVIS_VOICE"] = "0"
os.environ["OLLAMA_HOST"] = "http://127.0.0.1:9"  # nothing listens here
os.environ.pop("ANTHROPIC_API_KEY", None)
