# Gesture Remote for VLC

Webcam hand gestures → VLC commands. Python, Windows-first.

## Pipeline
`recognizer.py` (MediaPipe pose label + landmark rules) → `engine.py` (pure logic: hold, confirm countdown, latch, cooldown, swipe, pinch slider) → `vlc_client.py` (VLC HTTP API at 127.0.0.1:8080, sends `command=key&val=<hotkey-action>`).
- **Countdown:** a static pose is recognised after `hold_s`, then `confirm_s` counts down. Any other pose lasting `cancel_s` cancels it. `engine.feedback` and `just_cancelled` expose the state.
- `overlay.py`: always-on-top, click-through, no-focus tkinter card over VLC, running in its own thread. Its methods are safe to call from any thread. `app.update_overlay` maps the engine's feedback onto it.
- `app.py`: camera loop, preview window, tray watch mode (`--auto`). Pose icons are in `POSE_ICONS`.
- `config.py`: defaults and the JSON config in `%APPDATA%\GestureRemote`. This includes `overlay`, `overlay_position` and `overlay_scale`. Bump `ENGINE_VERSION` when an engine default needs migrating.
- `vlc_setup.py`: turns on the HTTP interface in `vlcrc`.
- `autostart.py`: Startup-folder shortcut.
- `single_instance.py`: localhost port 48231 lock.

## Add or change a gesture
1. **New pose:** add a rule in `recognizer.classify_landmarks` and return a short label. Built-in MediaPipe labels are in `BUILTIN_TO_LABEL`.
2. **New action:** add it to `HOTKEY_ACTIONS` and `ACTION_LABELS` in `vlc_client.py`. Use a VLC hotkey name from `vlcrc` with `key-` dropped, e.g. `key-toggle-fullscreen` → `toggle-fullscreen`.
3. **Map pose → action:** edit `DEFAULT_MAPPING` in `config.py`, then bump `MAPPING_VERSION` so saved configs get the new entry. Add the pose to `DEFAULT_REPEATABLE` if it should repeat while held.
4. **Motion-only poses:** `pointing_up` (swipe) and `pinch` (slider) belong in `engine.MOTION_ONLY`.
5. **Help text:** update `HELP_LINES` and `POSE_ICONS` in `app.py`, and the gesture table in `README.md`.
6. **Tests:** add them under `tests/` (engine, recognizer rules, config migration).

## Rules
- Avoid poses that happen while eating; the fist is deliberately unmapped.
- Keep `engine.py` free of camera, ML and network code.
- Run tests: `python -m pytest`.
- Build: `packaging\build.ps1`, which produces `dist\GestureRemote-windows.zip` for a GitHub Release; it is not committed.

## Versioning (MAJOR.MINOR.PATCH)
Set the same number in `pyproject.toml` (`version`) and `src/gesture_remote/__init__.py` (`__version__`), commit, then build. Tag the release `v<number>`.
- **PATCH** (1.1.0 → 1.1.1): bug fix only, no behaviour change.
- **MINOR** (1.1.0 → 1.2.0): new gesture, action, setting or feature; old configs still work.
- **MAJOR** (1.1.0 → 2.0.0): breaking change, e.g. default gestures remapped or old configs need resetting.
- Check with `python -m gesture_remote --version`.
