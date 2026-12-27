"""Start Gesture Remote (in watch mode) when the user logs in to Windows.

Uses a shortcut in the user's Startup folder: no admin rights, visible and
removable in Task Manager > Startup apps.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

SHORTCUT_NAME = "Gesture Remote.lnk"


def startup_dir() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def shortcut_path() -> Path:
    return startup_dir() / SHORTCUT_NAME


def supported() -> bool:
    return sys.platform == "win32"


def is_enabled() -> bool:
    return supported() and shortcut_path().exists()


def _launch_target() -> tuple[str, str]:
    """(program, arguments) that start this app in watch mode."""
    if getattr(sys, "frozen", False):
        return sys.executable, "--auto"
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    return str(exe), "-m gesture_remote --auto"


def _ps_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def enable() -> None:
    if not supported():
        raise OSError("Start with Windows is only available on Windows")
    target, args = _launch_target()
    startup_dir().mkdir(parents=True, exist_ok=True)
    script = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut(" + _ps_quote(str(shortcut_path())) + ");"
        f"$s.TargetPath={_ps_quote(target)};"
        f"$s.Arguments={_ps_quote(args)};"
        f"$s.WorkingDirectory={_ps_quote(str(Path(target).parent))};"
        "$s.Description='Gesture Remote for VLC: watches for VLC in the background';"
        "$s.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                   check=True, capture_output=True, timeout=30,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def disable() -> None:
    try:
        shortcut_path().unlink()
    except FileNotFoundError:
        pass
