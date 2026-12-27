# Gesture Remote for VLC

Webcam hand gestures → VLC commands. Python, Windows-first.

## Pipeline
`recognizer.py` (MediaPipe pose label + landmark rules) → `engine.py` (pure logic: hold, latch, cooldown, swipe, pinch slider) → `vlc_client.py` (VLC HTTP API at 127.0.0.1:8080, sends `command=key&val=<hotkey-action>`).
- `app.py`: camera loop, preview window, tray watch mode (`--auto`).
- `config.py`: defaults and the JSON config in `%APPDATA%\GestureRemote`.
- `vlc_setup.py`: turns on the HTTP interface in `vlcrc`.
- `autostart.py`: Startup-folder shortcut.
- `single_instance.py`: localhost port 48231 lock.

## Add or change a gesture
1. **New pose:** add a rule in `recognizer.classify_landmarks` and return a short label. Built-in MediaPipe labels are in `BUILTIN_TO_LABEL`.
2. **New action:** add it to `HOTKEY_ACTIONS` and `ACTION_LABELS` in `vlc_client.py`. Use a VLC hotkey name from `vlcrc` with `key-` dropped, e.g. `key-toggle-fullscreen` → `toggle-fullscreen`.
3. **Map pose → action:** edit `DEFAULT_MAPPING` in `config.py`, then bump `MAPPING_VERSION` so saved configs get the new entry. Add the pose to `DEFAULT_REPEATABLE` if it should repeat while held.
4. **Motion-only poses:** `pointing_up` (swipe) and `pinch` (slider) belong in `engine.MOTION_ONLY`.
5. **Help text:** update `HELP_LINES` in `app.py` and the gesture table in `README.md`.
6. **Tests:** add them under `tests/` (engine, recognizer rules, config migration).

## Rules
- Avoid poses that happen while eating; the fist is deliberately unmapped.
- Keep `engine.py` free of camera, ML and network code.
- Run tests: `python -m pytest`.
- Build: `packaging\build.ps1`, which produces `dist\GestureRemote-windows.zip` for a GitHub Release; it is not committed.
