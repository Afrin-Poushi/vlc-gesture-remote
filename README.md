# Gesture Remote for VLC

Control VLC with hand gestures in front of your webcam: no keyboard, no mouse.
Made for watching while eating.

## Install (Windows)

1. Install [VLC](https://www.videolan.org/vlc/) if you don't have it. Open it once, then close it.
2. Download **GestureRemote-windows.zip** from the [latest release](../../releases/latest) and unzip it.
3. Double-click **Install.cmd**.
4. Open any video in VLC. The webcam turns on by itself and gestures work.

To remove it, run `Uninstall.cmd` in `%LOCALAPPDATA%\Programs\GestureRemote`.

## Gestures (one hand)

Hold a gesture and a small card appears in the corner of the screen with a filling ring. When the ring is full (about 1 second) the command runs. **Move your hand away before then to cancel**, so a casual hand movement does nothing.

| Gesture | Action |
|---|---|
| ✋ Open palm | Play / pause |
| 👉 Point right / 👈 point left | Forward / back 10 s (keep holding to repeat) |
| 🤏 Pinch, hold still, then move up / down | Volume up / down |
| ✌️ Two fingers | Next subtitle |
| Three fingers (pinky down) | Next audio track |
| 🤘 Rock sign (index + pinky) | Fullscreen on / off |
| ☝️ Point up, hold still, then move left / right | Previous / next video |
| ✊ Fist | Nothing (so holding food is safe) |

## How it behaves

- It runs in the system tray (a hand icon near the clock) and starts with Windows.
- The camera is **off** until a video is open in VLC, and turns off again when VLC closes.
- Icon colours: grey means waiting, green means the camera is on, orange means paused.
- Right-click the icon to show the camera window, pause gestures, turn start-with-Windows on or off, or quit.
- The **Gesture Remote** desktop shortcut opens the camera window, so you can see what it sees.
- On first start it switches on VLC's Web interface (localhost only) and backs up VLC's settings first.

## For developers

```
pip install -e .[dev]          # Python 3.9+
python -m pytest               # tests
gesture-remote                 # camera window now
gesture-remote --auto          # tray / watch mode
powershell -ExecutionPolicy Bypass -File packaging\build.ps1   # build dist\GestureRemote-windows.zip
```

- **Settings file:** `%APPDATA%\GestureRemote\config.json` holds:
  - the gesture-to-action mapping and the camera;
  - timings: `engine.confirm_s` is the countdown length (0 turns it off) and `engine.hold_s` is the recognition time;
  - the on-screen card: `overlay` (on/off), `overlay_position` and `overlay_scale`.
- **Log file:** `gesture_remote.log`, in the same folder.

How it works:
- `webcam → recognizer.py (MediaPipe) → engine.py (hold, cooldown, swipe, slider) → vlc_client.py → VLC Web interface on 127.0.0.1:8080`
- It is a separate app rather than a VLC extension because VLC extensions cannot use a camera.

## License

[MIT](LICENSE). The bundled hand model (`src/gesture_remote/models/gesture_recognizer.task`) is from [Google MediaPipe](https://github.com/google-ai-edge/mediapipe) and is licensed under Apache 2.0.
