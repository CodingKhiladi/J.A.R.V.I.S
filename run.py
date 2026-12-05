"""Start J.A.R.V.I.S: python run.py, then open http://localhost:8000

Works from a terminal or an IDE such as PyCharm. Before starting it checks the
Python version, the installed packages and the port, and it opens the browser
only once the server is answering, so the page never loads too early.
"""

import importlib.util
import os
import socket
import sys
import threading
import time
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
REQUIRED = {  # import name: pip package
    "fastapi": "fastapi",
    "uvicorn": "uvicorn[standard]",
    "httpx": "httpx",
    "anthropic": "anthropic",
    "psutil": "psutil",
}
OFFLINE = ("numpy", "sounddevice", "openwakeword", "faster_whisper")


def fail(message: str) -> None:
    print("\n" + message + "\n", file=sys.stderr)
    sys.exit(1)


def check_python() -> None:
    if sys.version_info < (3, 10):
        fail(
            f"J.A.R.V.I.S needs Python 3.10 or newer; this is Python {sys.version.split()[0]}.\n"
            "In PyCharm: Settings > Project > Python Interpreter, pick a newer Python."
        )


def check_project() -> None:
    """run.py only works from inside the project, next to backend/ and frontend/."""
    if not (os.path.isdir(os.path.join(ROOT, "backend")) and os.path.isdir(os.path.join(ROOT, "frontend"))):
        fail(
            "This file was run on its own, outside the J.A.R.V.I.S project:\n"
            f"    {os.path.abspath(__file__)}\n\n"
            "run.py needs the backend/ and frontend/ folders next to it. Don't copy it into\n"
            "another project. Open the whole J.A.R.V.I.S folder in PyCharm (File > Open)\n"
            "and run run.py from there. To get the project:\n\n"
            "    git clone https://github.com/CodingKhiladi/J.A.R.V.I.S.git"
        )


def check_packages() -> None:
    missing = [pkg for mod, pkg in REQUIRED.items() if importlib.util.find_spec(mod) is None]
    if missing:
        req = os.path.join(ROOT, "requirements.txt")
        fail(
            "Some packages J.A.R.V.I.S needs are not installed: " + ", ".join(missing) + "\n\n"
            "Install them with this command (in PyCharm, open the Terminal tab at the bottom):\n\n"
            f'    "{sys.executable}" -m pip install -r "{req}"\n\n'
            "Then run run.py again."
        )
    if any(importlib.util.find_spec(m) is None for m in OFFLINE) and os.environ.get("JARVIS_VOICE") != "0":
        req = os.path.join(ROOT, "requirements-offline.txt")
        print("Tip: for the offline \"Hey Jarvis\" voice, install the extra packages:\n"
              f'    "{sys.executable}" -m pip install -r "{req}"\n')


def load_env(path: str) -> None:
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


def port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) != 0


def open_when_ready(url: str, host: str, port: int, timeout: float = 30) -> None:
    """Wait until the server accepts connections, then open the browser."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not port_free(host, port):
            webbrowser.open(url)
            return
        time.sleep(0.25)
    print(f"The server did not start within {timeout:.0f} seconds; see the errors above.", file=sys.stderr)


def main() -> None:
    check_python()
    check_project()
    os.chdir(ROOT)  # so "backend" and .env are found whatever the working directory is
    sys.path.insert(0, ROOT)
    check_packages()
    load_env(os.path.join(ROOT, ".env"))

    host = os.environ.get("JARVIS_HOST", "127.0.0.1")
    port = int(os.environ.get("JARVIS_PORT", "8000"))
    probe = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    url = f"http://localhost:{port}"

    if not port_free(probe, port):
        fail(
            f"Port {port} is already in use, maybe by another copy of J.A.R.V.I.S.\n"
            f"Stop it, or use another port: set JARVIS_PORT=8001 and run again."
        )

    print(f"Starting J.A.R.V.I.S on {url} (press Ctrl+C to stop)")
    if os.environ.get("JARVIS_NO_BROWSER") != "1":
        threading.Thread(target=open_when_ready, args=(url, probe, port), daemon=True).start()

    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=host,
        port=port,
        reload=os.environ.get("JARVIS_RELOAD") == "1",
        app_dir=ROOT,
    )


if __name__ == "__main__":
    main()
