"""Make Jarvis a Mac app: builds Jarvis.app so you can open it from Spotlight,
Launchpad or the Dock like any other app.

    python scripts/make_mac_app.py            # installs /Applications/Jarvis.app
    python scripts/make_mac_app.py ~/Desktop  # or somewhere else

The app runs this project folder with the Python that runs this script (use the
project's .venv), so build it again if you move the folder. Output goes to
~/Library/Logs/Jarvis.log. Opening it while Jarvis already runs just opens
another window onto it.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ICON = ROOT / "assets" / "jarvis.png"


def make_icns(png: Path, out: Path) -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "jarvis.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                px = size * scale
                name = f"icon_{size}x{size}{'@2x' if scale == 2 else ''}.png"
                subprocess.run(["sips", "-z", str(px), str(px), str(png), "--out", str(iconset / name)],
                               check=True, capture_output=True)
        result = subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(out)], capture_output=True)
        return result.returncode == 0


def main() -> None:
    if sys.platform != "darwin":
        sys.exit("This builds a macOS app. On Windows or Linux, run: python run.py")
    dest_dir = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else Path("/Applications")
    app = dest_dir / "Jarvis.app"
    python = Path(sys.executable)
    contents = app / "Contents"
    if app.exists():
        shutil.rmtree(app)
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()

    plist = {
        "CFBundleName": "Jarvis",
        "CFBundleDisplayName": "Jarvis",
        "CFBundleIdentifier": "com.codingkhiladi.jarvis",
        "CFBundleVersion": "3.0.0",
        "CFBundleShortVersionString": "3.0.0",
        "CFBundlePackageType": "APPL",
        "CFBundleExecutable": "Jarvis",
        "CFBundleIconFile": "jarvis",
        "LSMinimumSystemVersion": "11.0",
        "NSHighResolutionCapable": True,
        "LSApplicationCategoryType": "public.app-category.productivity",
        "NSMicrophoneUsageDescription": "Jarvis listens for \"Hey Jarvis\" and your voice. "
                                        "Everything stays on this Mac.",
        "NSAppleEventsUsageDescription": "Jarvis controls apps, volume and music when you ask it to.",
    }
    with open(contents / "Info.plist", "wb") as f:
        plistlib.dump(plist, f)

    launcher = contents / "MacOS" / "Jarvis"
    launcher.write_text(
        "#!/bin/bash\n"
        "# Starts Jarvis from its project folder; output goes to ~/Library/Logs/Jarvis.log\n"
        f'cd "{ROOT}" || exit 1\n'
        "export JARVIS_UI=app JARVIS_ATTACH=1\n"
        f'exec "{python}" "{ROOT / "run.py"}" >> "$HOME/Library/Logs/Jarvis.log" 2>&1\n'
    )
    launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    if ICON.exists() and not make_icns(ICON, contents / "Resources" / "jarvis.icns"):
        print("Couldn't build the icon; the app will use a generic one.")
    subprocess.run(["codesign", "--force", "--deep", "-s", "-", str(app)], capture_output=True)
    subprocess.run(["touch", str(app)])  # make Finder pick up the icon
    print(f"Made {app}\nOpen it from Spotlight (Cmd+Space, type Jarvis), Launchpad or Finder.\n"
          "Right-click its Dock icon > Options > Keep in Dock to pin it.")


if __name__ == "__main__":
    main()
