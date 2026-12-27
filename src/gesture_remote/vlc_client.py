"""Talks to VLC through its built-in HTTP ("Web") interface.

Works whether or not VLC has keyboard focus. Commands are sent as VLC hotkey
actions where possible, so VLC shows its own on-screen feedback (e.g. the
"Subtitle track: English" text), which is useful when the video is fullscreen.
"""

from __future__ import annotations

import requests

# action name -> VLC hotkey action ("key-" + this name is the VLC option name)
HOTKEY_ACTIONS = {
    "play_pause": "play-pause",
    "seek_forward": "jump+short",     # VLC "short jump" (10 s by default)
    "seek_back": "jump-short",
    "next_subtitle": "subtitle-track",
    "next_audio": "audio-track",
    "next_item": "next",
    "prev_item": "prev",
    "volume_up": "vol-up",
    "volume_down": "vol-down",
    "mute": "vol-mute",
    "fullscreen": "toggle-fullscreen",
}

# Fallbacks using plain HTTP commands, in case a hotkey action is rejected.
COMMAND_FALLBACKS = {
    "play_pause": ("pl_pause", None),
    "seek_forward": ("seek", "+10"),
    "seek_back": ("seek", "-10"),
    "next_item": ("pl_next", None),
    "prev_item": ("pl_previous", None),
    "volume_up": ("volume", "+13"),
    "volume_down": ("volume", "-13"),
    "fullscreen": ("fullscreen", None),
}

ACTION_LABELS = {
    "play_pause": "Play / Pause",
    "seek_forward": "Forward 10 s",
    "seek_back": "Back 10 s",
    "next_subtitle": "Next subtitle",
    "next_audio": "Next audio track",
    "next_item": "Next file",
    "prev_item": "Previous file",
    "volume_up": "Volume up",
    "volume_down": "Volume down",
    "mute": "Mute",
    "fullscreen": "Fullscreen",
}


class VlcError(RuntimeError):
    pass


class VlcClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 8080, password: str = "",
                 timeout: float = 1.5, use_hotkeys: bool = True):
        self.base = f"http://{host}:{port}/requests/status.json"
        self.auth = ("", password)
        self.timeout = timeout
        self.use_hotkeys = use_hotkeys
        self.session = requests.Session()

    def _get(self, params: dict | None = None) -> dict:
        try:
            r = self.session.get(self.base, params=params, auth=self.auth, timeout=self.timeout)
        except requests.RequestException as e:
            raise VlcError(f"VLC not reachable at {self.base} ({e.__class__.__name__})") from e
        if r.status_code == 401:
            raise VlcError("VLC rejected the password (HTTP 401)")
        if r.status_code != 200:
            raise VlcError(f"VLC returned HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError:
            # VLC sometimes answers a command with an empty or truncated body
            # even though the command ran; that is not a connection failure.
            return {}

    def status(self) -> dict:
        return self._get()

    def is_reachable(self) -> bool:
        try:
            self.status()
            return True
        except VlcError:
            return False

    def command(self, command: str, val: str | None = None) -> dict:
        params = {"command": command}
        if val is not None:
            params["val"] = val
        return self._get(params)

    def hotkey(self, action: str) -> dict:
        # VLC's httprequests.lua prepends "key-" itself.
        return self.command("key", action)

    def perform(self, action: str) -> None:
        if action not in HOTKEY_ACTIONS:
            raise VlcError(f"unknown action {action!r}")
        if self.use_hotkeys:
            self.hotkey(HOTKEY_ACTIONS[action])
        else:
            cmd, val = COMMAND_FALLBACKS.get(action, ("key", HOTKEY_ACTIONS[action]))
            self.command(cmd, val)
