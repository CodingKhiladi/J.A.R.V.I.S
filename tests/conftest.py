"""Keep the real microphone and voice loop out of tests."""

import os

os.environ["JARVIS_VOICE"] = "0"
