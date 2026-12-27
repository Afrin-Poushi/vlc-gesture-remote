"""Enable VLC's Web (HTTP) interface by editing VLC's own config file (vlcrc).

Same effect as Tools > Preferences > All > Interface > Main interfaces > "Web"
plus setting the Lua HTTP password. A timestamped backup is written first.
VLC must be closed while this runs, or it may overwrite the change on exit.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path


def vlcrc_path() -> Path:
    if sys.platform == "win32":
        return Path(os.environ["APPDATA"]) / "vlc" / "vlcrc"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Preferences" / "org.videolan.vlc" / "vlcrc"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "vlc" / "vlcrc"


def _set_key(lines: list[str], key: str, value: str, section: str) -> None:
    pat = re.compile(rf"^#?{re.escape(key)}=")
    for i, line in enumerate(lines):
        if pat.match(line):
            lines[i] = f"{key}={value}\n"
            return
    header = f"[{section}]"
    for i, line in enumerate(lines):
        if line.strip().startswith(header):
            lines.insert(i + 1, f"{key}={value}\n")
            return
    lines.append(f"\n{header}\n{key}={value}\n")


def _current(lines: list[str], key: str) -> str | None:
    for line in lines:
        if line.startswith(f"{key}="):
            return line.split("=", 1)[1].strip()
    return None


def is_configured(password: str, port: int = 8080, path: Path | None = None) -> bool:
    """True if vlcrc already has the Web interface on with our password and port."""
    path = path or vlcrc_path()
    if not path.exists():
        return False
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines(keepends=True)
    intfs = (_current(lines, "extraintf") or "").split(":")
    return ("http" in intfs and _current(lines, "http-password") == password
            and (_current(lines, "http-port") or "8080") == str(port))


def vlc_running() -> bool:
    try:
        if sys.platform == "win32":
            out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq vlc.exe", "/NH"],
                                 capture_output=True, text=True, timeout=5,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            return "vlc.exe" in out.lower()
        return subprocess.run(["pgrep", "-xi", "vlc"], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def enable_http(password: str, port: int = 8080, host: str = "127.0.0.1",
                path: Path | None = None) -> Path:
    """Returns the backup file path."""
    path = path or vlcrc_path()
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Open VLC once, then close it, and run this again.")
    backup = path.with_name(f"vlcrc.backup-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(path, backup)

    # vlcrc is written by VLC as UTF-8 (sometimes with a BOM).
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    lines = text.splitlines(keepends=True)

    intfs = [i for i in (_current(lines, "extraintf") or "").split(":") if i]
    if "http" not in intfs:
        intfs.append("http")
    _set_key(lines, "extraintf", ":".join(intfs), "core")
    _set_key(lines, "http-host", host, "core")
    _set_key(lines, "http-port", str(port), "core")
    _set_key(lines, "http-password", password, "lua")

    path.write_text("".join(lines), encoding="utf-8")
    return backup
