"""User settings, stored as JSON in the per-user app data folder."""

from __future__ import annotations

import json
import os
import secrets
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .engine import EngineConfig

APP_NAME = "GestureRemote"

DEFAULT_MAPPING = {
    "open_palm": "play_pause",
    "point_right": "seek_forward",
    "point_left": "seek_back",
    "pinch_up": "volume_up",
    "pinch_down": "volume_down",
    "victory": "next_subtitle",
    "three": "next_audio",
    "rock": "fullscreen",
    "swipe_right": "next_item",   # point up, then move right
    "swipe_left": "prev_item",    # point up, then move left
    # "fist" is deliberately unmapped: it looks like a hand holding food.
}
DEFAULT_REPEATABLE = ["point_right", "point_left"]
MAPPING_VERSION = 3  # bump when DEFAULT_MAPPING changes so saved configs pick it up
# v2: a confirmation countdown was added after recognition, so the recognition
# hold shrank 0.5 s -> 0.3 s. Saved configs still on the old default are moved.
ENGINE_VERSION = 2
OLD_HOLD_S = 0.5


def config_dir() -> Path:
    if sys.platform == "win32":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return root / APP_NAME


def config_path() -> Path:
    return config_dir() / "config.json"


@dataclass
class Settings:
    vlc_host: str = "127.0.0.1"
    vlc_port: int = 8080
    vlc_password: str = field(default_factory=lambda: secrets.token_urlsafe(12))
    camera_index: int = 0
    frame_width: int = 640
    max_fps: int = 20
    show_preview: bool = True
    min_score: float = 0.6
    mapping: dict = field(default_factory=lambda: dict(DEFAULT_MAPPING))
    repeatable: list = field(default_factory=lambda: list(DEFAULT_REPEATABLE))
    engine: dict = field(default_factory=lambda: asdict(EngineConfig()))
    mapping_version: int = MAPPING_VERSION
    engine_version: int = ENGINE_VERSION
    # Countdown card drawn over VLC before a command runs (see overlay.py).
    overlay: bool = True
    overlay_position: str = "top-right"  # top-right, top-left, bottom-right, bottom-left, top-center
    overlay_scale: float = 1.0

    def engine_config(self) -> EngineConfig:
        known = EngineConfig.__dataclass_fields__
        return EngineConfig(**{k: v for k, v in self.engine.items() if k in known})

    def save(self, path: Path | None = None) -> Path:
        path = path or config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        return path


def load_settings(path: Path | None = None) -> Settings:
    path = path or config_path()
    if not path.exists():
        s = Settings()
        s.save(path)
        return s
    data = json.loads(path.read_text(encoding="utf-8"))
    known = Settings.__dataclass_fields__
    data.setdefault("mapping_version", 1)
    data.setdefault("engine_version", 1)
    s = Settings(**{k: v for k, v in data.items() if k in known})
    changed = False
    if s.mapping_version < 2:
        # v1 used thumbs for seeking: replace the whole mapping.
        s.mapping, s.repeatable = dict(DEFAULT_MAPPING), list(DEFAULT_REPEATABLE)
    elif s.mapping_version < MAPPING_VERSION:
        # Later versions only add gestures: keep the user's edits and add new
        # defaults whose gesture and action are both still unused.
        used = set(s.mapping.values())
        for gesture, action in DEFAULT_MAPPING.items():
            if gesture not in s.mapping and action not in used:
                s.mapping[gesture] = action
    if s.mapping_version < MAPPING_VERSION:
        s.mapping_version = MAPPING_VERSION
        changed = True
    # Pick up engine knobs added in newer versions.
    defaults = asdict(EngineConfig())
    merged = dict(defaults)
    merged.update(s.engine)
    if s.engine_version < ENGINE_VERSION:
        # Only replace the old default; a hold time the user chose is kept.
        if merged.get("hold_s") == OLD_HOLD_S:
            merged["hold_s"] = defaults["hold_s"]
        s.engine_version = ENGINE_VERSION
        changed = True
    if merged != s.engine:
        s.engine, changed = merged, True
    if changed:
        s.save(path)
    return s
