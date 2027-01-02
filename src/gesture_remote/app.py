"""Desktop app: webcam -> pose recognizer -> gesture engine -> VLC.

Two ways to run:
  * manual (``run``): camera on straight away, preview window, quit with q.
  * watch mode (``run_auto``, ``--auto``): lives in the system tray with the
    camera off; turns the camera on while VLC has a video open and off again
    when VLC closes. This is what starts with Windows.
"""

from __future__ import annotations

import queue
import sys
import threading
import time

import cv2

from . import autostart, vlc_setup
from .config import Settings, config_dir
from .engine import GestureEngine
from .single_instance import InstanceLock, notify_running
from .vlc_client import ACTION_LABELS, VlcClient, VlcError

WINDOW = "Gesture Remote for VLC  (q = hide/quit, space = pause)"
VLC_GONE_GRACE_S = 8.0  # keep the camera on this long after VLC stops/closes

HELP_LINES = [
    "Open palm ............ play / pause",
    "Point right / left ... +10 s / -10 s (hold to repeat)",
    "Pinch + move up/down . volume",
    "Two fingers (V) ...... next subtitle",
    "Three fingers ........ next audio track",
    "Rock sign ............ fullscreen",
    "Point up + move L/R .. previous / next file",
]


def log(msg: str) -> None:
    """Print when there is a console; always append to a log file
    (the packaged app has no console window)."""
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    if sys.stdout is not None:
        try:
            print(line, flush=True)
        except OSError:
            pass
    try:
        d = config_dir()
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "gesture_remote.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def show_error(msg: str) -> None:
    log(f"ERROR: {msg}")
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, "Gesture Remote", 0x10)
    elif sys.stderr is not None:
        print(msg, file=sys.stderr)


def ensure_vlc_setup(settings: Settings) -> str:
    """Turn on VLC's Web interface the first time the app runs on a computer.
    Returns a message to show the user, or "" when everything is ready."""
    try:
        if vlc_setup.is_configured(settings.vlc_password, settings.vlc_port):
            return ""
        if vlc_setup.vlc_running():
            return "First-time setup: close VLC, then restart Gesture Remote"
        backup = vlc_setup.enable_http(settings.vlc_password, settings.vlc_port, settings.vlc_host)
        log(f"Enabled VLC Web interface (backup of VLC settings: {backup})")
        return ""
    except FileNotFoundError:
        return "First-time setup: open VLC once, close it, then restart Gesture Remote"
    except OSError as e:
        return f"Could not set up VLC automatically: {e}"


class VlcWorker(threading.Thread):
    """Sends commands off the camera thread so a slow VLC never stalls tracking,
    and polls VLC's state every couple of seconds."""

    PROBE_S = 2.0

    def __init__(self, client: VlcClient):
        super().__init__(daemon=True)
        self.client = client
        self.jobs: queue.Queue[str] = queue.Queue(maxsize=4)
        self.reachable = False
        self.state = ""          # "playing", "paused", "stopped" or "" when unreachable
        self.last_error = ""
        self.last_media_t = float("-inf")  # last time VLC had a video open

    def submit(self, action: str) -> None:
        try:
            self.jobs.put_nowait(action)
        except queue.Full:
            pass

    @property
    def has_media(self) -> bool:
        return self.reachable and self.state in ("playing", "paused")

    def _record(self, status: dict) -> None:
        self.reachable, self.last_error = True, ""
        if status.get("state"):
            self.state = status["state"]
        if self.has_media:
            self.last_media_t = time.monotonic()

    def run(self) -> None:
        next_probe = 0.0
        while True:
            try:
                action = self.jobs.get(timeout=0.5)
            except queue.Empty:
                action = None
            try:
                if action:
                    self.client.perform(action)
                    self.reachable, self.last_error = True, ""
                elif time.monotonic() >= next_probe:
                    self._record(self.client.status())
                    next_probe = time.monotonic() + self.PROBE_S
            except VlcError as e:
                self.reachable, self.state, self.last_error = False, "", str(e)
                next_probe = time.monotonic() + self.PROBE_S


class Controller:
    """State shared by the camera thread, the tray menu and the instance lock."""

    def __init__(self, show_preview: bool):
        self.show_preview = show_preview
        self.paused = False
        self.camera_on = False
        self.quit = threading.Event()
        self.on_change = lambda: None  # tray refresh hook

    def changed(self) -> None:
        try:
            self.on_change()
        except Exception:  # never let a UI refresh kill the camera loop
            pass


def _open_camera(index: int, width: int):
    backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
    cap = cv2.VideoCapture(index, backend)
    if not cap.isOpened():
        cap = cv2.VideoCapture(index)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(width * 3 / 4))
    return cap


def _draw(frame, det_label, held, last_action, worker: VlcWorker, paused: bool, lm,
          setup_note: str = ""):
    h, w = frame.shape[:2]
    if lm:
        for p in lm:
            cv2.circle(frame, (int(p.x * w), int(p.y * h)), 3, (0, 220, 255), -1)
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 0), (w, 120), (0, 0, 0), -1)
    cv2.rectangle(overlay, (0, h - 22 - 20 * len(HELP_LINES)), (w, h), (0, 0, 0), -1)
    cv2.addWeighted(overlay, 0.55, frame, 0.45, 0, frame)

    if setup_note and not worker.reachable:
        vlc_txt, ok = setup_note, False
    elif worker.reachable:
        vlc_txt, ok = f"VLC: connected ({worker.state or '...'})", True
    else:
        vlc_txt, ok = f"VLC: {worker.last_error or 'connecting...'}", False
    cv2.putText(frame, vlc_txt[:80], (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                (90, 230, 90) if ok else (80, 80, 255), 1, cv2.LINE_AA)
    state = "DETECTION PAUSED (space to resume)" if paused else f"Seeing: {det_label}   Holding: {held or '-'}"
    cv2.putText(frame, state, (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
    if last_action:
        txt, t = last_action
        if time.monotonic() - t < 2.0:
            cv2.putText(frame, f">> {txt}", (10, 92), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                        (0, 255, 255), 2, cv2.LINE_AA)
    for i, line in enumerate(HELP_LINES):
        cv2.putText(frame, line, (10, h - 12 - 20 * (len(HELP_LINES) - 1 - i)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)


POSE_ICONS = {
    "open_palm": "✋", "point_right": "👉", "point_left": "👈", "victory": "✌",
    "three": "3", "rock": "🤘", "pinch": "🤏", "pointing_up": "☝",
    "swipe_left": "☝", "swipe_right": "☝", "pinch_up": "🤏", "pinch_down": "🤏",
}


def _icon_for_action(engine: GestureEngine, action: str) -> str:
    """Icon of the gesture mapped to ``action`` (the overlay adds its own ✓)."""
    for pose, act in engine.mapping.items():
        if act == action and pose in POSE_ICONS:
            return POSE_ICONS[pose]
    return "✋"


def update_overlay(overlay, engine: GestureEngine, action: str | None) -> None:
    """Show the engine's state on the overlay card drawn over VLC:
    a filling ring while a command is pending, a flash when it runs or is
    cancelled, a hint while a swipe/slider is armed, nothing otherwise."""
    if overlay is None:
        return
    fb = engine.feedback
    if action:
        overlay.done(_icon_for_action(engine, action), ACTION_LABELS.get(action, action))
    elif engine.just_cancelled:
        overlay.cancelled(f"Cancelled: {ACTION_LABELS.get(engine.just_cancelled, engine.just_cancelled)}")
    elif fb.kind == "pending":
        overlay.pending(POSE_ICONS.get(fb.label, "✋"), ACTION_LABELS.get(fb.action, fb.action or ""),
                        fb.progress)
    elif fb.kind == "slider_armed":
        overlay.armed(POSE_ICONS["pinch"], "Volume: move up / down")
    elif fb.kind == "swipe_armed":
        overlay.armed(POSE_ICONS["pointing_up"], "Move left / right: previous / next video")
    else:
        overlay.hide()


def _held_text(engine: GestureEngine) -> str | None:
    fb = engine.feedback
    if fb.kind == "pending":
        return f"{fb.label} -> {ACTION_LABELS.get(fb.action, fb.action)} {int(fb.progress * 100)}%"
    if fb.kind == "slider_armed":
        return "volume slider (move up/down)"
    if fb.kind == "swipe_armed":
        return "swipe armed (move left/right)"
    return engine.armed_label


def make_overlay(settings: Settings):
    """The countdown card, or None when turned off in the settings."""
    if not settings.overlay:
        return None
    try:
        from .overlay import Overlay
        ov = Overlay(position=settings.overlay_position, scale=settings.overlay_scale)
        ov.start()
        return ov
    except Exception as e:  # noqa: BLE001 - the overlay is optional
        log(f"Overlay unavailable: {e!r}")
        return None


def camera_session(settings: Settings, worker: VlcWorker, ctl: Controller,
                   auto: bool, setup_note: str = "", overlay=None) -> bool:
    """Run the camera until told to stop. In watch mode it also stops when VLC
    has had no video open for a few seconds, or when gestures are paused.
    Returns False if the camera could not be opened."""
    from .recognizer import HandPoseRecognizer  # heavy: load only when needed

    cap = _open_camera(settings.camera_index, settings.frame_width)
    if not cap.isOpened():
        cap.release()
        return False
    engine = GestureEngine(settings.mapping, set(settings.repeatable), settings.engine_config())
    recognizer = HandPoseRecognizer(min_score=settings.min_score)
    ctl.camera_on = True
    ctl.changed()
    log("Camera on: gestures active")

    frame_gap = 1.0 / max(1, settings.max_fps)
    t0 = time.monotonic()
    last_action = None
    window_open = False
    try:
        while not ctl.quit.is_set():
            if auto and (ctl.paused or
                         time.monotonic() - worker.last_media_t > VLC_GONE_GRACE_S):
                break
            loop_start = time.monotonic()
            ok, frame = cap.read()
            if not ok:
                time.sleep(0.05)
                continue
            frame = cv2.flip(frame, 1)  # mirror: moving your hand right moves it right on screen
            now = time.monotonic()
            det_label, held, lm = "-", None, None

            if not ctl.paused:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                det = recognizer.process(rgb, int((now - t0) * 1000))
                det_label, lm = det.label, det.landmarks
                action = engine.update(now, det.label, det.x, det.y)
                held = _held_text(engine)
                update_overlay(overlay, engine, action)
                if action:
                    worker.submit(action)
                    label = ACTION_LABELS.get(action, action)
                    last_action = (label, now)
                    log(label)
                elif engine.just_cancelled:
                    log(f"Cancelled: {ACTION_LABELS.get(engine.just_cancelled, engine.just_cancelled)}")
            elif overlay is not None:
                overlay.hide()

            if ctl.show_preview:
                _draw(frame, det_label, held, last_action, worker, ctl.paused, lm, setup_note)
                cv2.imshow(WINDOW, frame)
                window_open = True
                key = cv2.waitKey(1) & 0xFF
                closed = cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1
                if key in (ord("q"), 27) or closed:
                    if auto:          # in watch mode q / X only hides the window
                        ctl.show_preview = False
                        ctl.changed()
                    else:
                        break
                elif key == ord(" "):
                    ctl.paused = not ctl.paused
                    engine.reset()
                    ctl.changed()
            elif window_open:
                cv2.destroyWindow(WINDOW)
                cv2.waitKey(1)
                window_open = False

            spare = frame_gap - (time.monotonic() - loop_start)
            if spare > 0:
                time.sleep(spare)
    finally:
        cap.release()
        recognizer.close()
        if overlay is not None:
            overlay.hide()
        if window_open:
            cv2.destroyWindow(WINDOW)
            cv2.waitKey(1)
        ctl.camera_on = False
        ctl.changed()
        log("Camera off")
    return True


def _start_worker(settings: Settings) -> VlcWorker:
    worker = VlcWorker(VlcClient(settings.vlc_host, settings.vlc_port, settings.vlc_password))
    worker.start()
    return worker


# ---------------------------------------------------------------- manual mode
def run(settings: Settings) -> int:
    ctl = Controller(show_preview=settings.show_preview)
    lock = InstanceLock(lambda msg: setattr(ctl, "show_preview", True))
    if not lock.acquire():
        notify_running("show")  # the background copy opens its window instead
        return 0
    setup_note = ensure_vlc_setup(settings)
    if setup_note:
        log(setup_note)
    worker = _start_worker(settings)
    overlay = make_overlay(settings)
    log("Gesture Remote running. Press q in the preview window to quit.")
    try:
        if not camera_session(settings, worker, ctl, auto=False, setup_note=setup_note,
                              overlay=overlay):
            show_error(f"Could not open the camera (number {settings.camera_index}).\n"
                       "Check that no other app is using it and that camera access is allowed "
                       "in Windows Settings > Privacy > Camera.")
            return 2
    except KeyboardInterrupt:
        pass
    finally:
        lock.release()
        if overlay is not None:
            overlay.close()
        cv2.destroyAllWindows()
    return 0


# ----------------------------------------------------------------- watch mode
def _tray_image(color: tuple[int, int, int]):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, 62, 62), fill=color + (255,))
    # a simple raised hand: palm + four fingers + thumb
    d.rounded_rectangle((20, 30, 44, 52), radius=6, fill="white")
    for i, top in enumerate((14, 10, 12, 17)):
        x = 20 + i * 6
        d.rounded_rectangle((x, top, x + 5, 36), radius=2, fill="white")
    d.rounded_rectangle((42, 30, 52, 36), radius=3, fill="white")
    return img


COLORS = {"waiting": (120, 120, 120), "active": (40, 160, 80), "paused": (220, 140, 30)}


def run_auto(settings: Settings, show_preview: bool = False) -> int:
    import pystray

    ctl = Controller(show_preview=show_preview)
    icon_ref: dict = {}

    def on_message(msg: str) -> None:
        if msg == "show":
            ctl.show_preview = True
            ctl.changed()
            if not ctl.camera_on and "icon" in icon_ref:
                icon_ref["icon"].notify(
                    "The camera turns on when a video is open in VLC.", "Gesture Remote")

    lock = InstanceLock(on_message)
    if not lock.acquire():
        notify_running("show")
        return 0

    setup_note = ensure_vlc_setup(settings)
    if setup_note:
        log(setup_note)
    worker = _start_worker(settings)
    overlay = make_overlay(settings)

    def status_text(_item=None) -> str:
        if setup_note and not worker.reachable:
            return setup_note
        if ctl.paused:
            return "Paused (camera off)"
        if ctl.camera_on:
            return "Active: camera on"
        return "Waiting for a video in VLC (camera off)"

    def toggle_preview(icon, item):
        ctl.show_preview = not ctl.show_preview
        ctl.changed()

    def toggle_pause(icon, item):
        ctl.paused = not ctl.paused
        ctl.changed()

    def toggle_autostart(icon, item):
        try:
            if autostart.is_enabled():
                autostart.disable()
            else:
                autostart.enable()
        except Exception as e:  # noqa: BLE001 - report anything to the user
            log(f"Could not change 'Start with Windows': {e}")
        ctl.changed()

    def quit_app(icon, item):
        ctl.quit.set()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem(status_text, None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Show camera window", toggle_preview,
                         checked=lambda item: ctl.show_preview, default=True),
        pystray.MenuItem("Pause gestures", toggle_pause, checked=lambda item: ctl.paused),
        pystray.MenuItem("Start with Windows", toggle_autostart,
                         checked=lambda item: autostart.is_enabled(),
                         visible=autostart.supported()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit Gesture Remote", quit_app),
    )
    icon = pystray.Icon("GestureRemote", _tray_image(COLORS["waiting"]),
                        "Gesture Remote: waiting for VLC", menu)
    icon_ref["icon"] = icon

    def refresh() -> None:
        key = "paused" if ctl.paused else "active" if ctl.camera_on else "waiting"
        icon.icon = _tray_image(COLORS[key])
        icon.title = "Gesture Remote: " + status_text()
        icon.update_menu()

    ctl.on_change = refresh

    def watcher() -> None:
        camera_failed_t = float("-inf")
        while not ctl.quit.is_set():
            want = (not ctl.paused and worker.has_media
                    and time.monotonic() - camera_failed_t > 30)
            if not want:
                time.sleep(0.5)
                continue
            try:
                icon.notify("Camera on: show a gesture to control VLC.", "Gesture Remote")
            except Exception:
                pass
            try:
                opened = camera_session(settings, worker, ctl, auto=True, setup_note=setup_note,
                                        overlay=overlay)
            except Exception as e:  # keep watching even if one session crashes
                log(f"ERROR in camera session: {e!r}")
                opened = True
                time.sleep(3)
            if not opened:
                log("Could not open the camera; will retry in 30 s")
                camera_failed_t = time.monotonic()
                try:
                    icon.notify("Could not open the camera. Is another app using it?",
                                "Gesture Remote")
                except Exception:
                    pass

    def setup(ic) -> None:
        ic.visible = True
        threading.Thread(target=watcher, daemon=True).start()
        log("Watch mode: waiting for a video in VLC")

    try:
        icon.run(setup=setup)
    finally:
        ctl.quit.set()
        lock.release()
        if overlay is not None:
            overlay.close()
    return 0
