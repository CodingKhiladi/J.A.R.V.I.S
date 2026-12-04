"""Start J.A.R.V.I.S: python run.py, then open http://localhost:8000"""

import os
import webbrowser

import uvicorn


def load_env(path: str = ".env") -> None:
    """Read KEY=value lines from .env into the environment (without overriding)."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                value = value.strip().strip('"').strip("'")
                if value:
                    os.environ.setdefault(key.strip(), value)


if __name__ == "__main__":
    load_env()
    host = os.environ.get("JARVIS_HOST", "127.0.0.1")
    port = int(os.environ.get("JARVIS_PORT", "8000"))
    if os.environ.get("JARVIS_NO_BROWSER") != "1":
        webbrowser.open(f"http://localhost:{port}")
    uvicorn.run("backend.main:app", host=host, port=port, reload=os.environ.get("JARVIS_RELOAD") == "1")
