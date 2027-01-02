"""The engine -> overlay wiring, with a fake overlay (no window needed)."""

from gesture_remote.app import update_overlay
from gesture_remote.config import DEFAULT_MAPPING, DEFAULT_REPEATABLE
from gesture_remote.engine import EngineConfig, GestureEngine

DT = 1 / 20


class FakeOverlay:
    def __init__(self):
        self.calls = []

    def pending(self, icon, text, progress):
        self.calls.append(("pending", text, round(progress, 2)))

    def armed(self, icon, text):
        self.calls.append(("armed", text))

    def done(self, icon, text):
        self.calls.append(("done", text))

    def cancelled(self, text="Cancelled"):
        self.calls.append(("cancelled", text))

    def hide(self):
        self.calls.append(("hide",))


def run(frames):
    e = GestureEngine(DEFAULT_MAPPING, set(DEFAULT_REPEATABLE), EngineConfig())
    ov = FakeOverlay()
    t = 0.0
    for label, n, y in frames:
        for _ in range(n):
            a = e.update(t, label, 0.5, y)
            update_overlay(ov, e, a)
            t += DT
    return ov.calls


def kinds(calls):
    out = []
    for c in calls:
        if not out or out[-1] != c[0]:
            out.append(c[0])
    return out


def test_palm_shows_countdown_then_done():
    calls = run([("open_palm", 30, 0.5)])
    assert kinds(calls) == ["hide", "pending", "done", "hide"]
    assert ("done", "Play / Pause") in calls
    progress = [c[2] for c in calls if c[0] == "pending"]
    assert progress == sorted(progress) and progress[-1] >= 0.9


def test_palm_removed_mid_countdown_shows_cancelled():
    calls = run([("open_palm", 12, 0.5), ("none", 10, 0.5)])
    assert ("cancelled", "Cancelled: Play / Pause") in calls
    assert not any(c[0] == "done" for c in calls)


def test_pinch_shows_volume_hint():
    calls = run([("pinch", 12, 0.5)])
    assert ("armed", "Volume: move up / down") in calls


def test_no_overlay_is_fine():
    e = GestureEngine(DEFAULT_MAPPING, set(DEFAULT_REPEATABLE), EngineConfig())
    update_overlay(None, e, e.update(0.0, "open_palm"))
