import math

import pytest

from gesture_remote import overlay as ov
from gesture_remote.overlay import (
    POSITIONS, Overlay, OverlayModel, View, clamp01, fit_text, rounded_rect_points, window_xy,
)

AREA = (0, 0, 1920, 1040)  # work area above a 40 px taskbar


@pytest.mark.parametrize("position, expected", [
    ("top-right", (1920 - 20 - 300, 20)),
    ("top-left", (20, 20)),
    ("bottom-right", (1920 - 20 - 300, 1040 - 20 - 90)),
    ("bottom-left", (20, 1040 - 20 - 90)),
    ("top-center", ((1920 - 300) // 2, 20)),
    ("nonsense", (1920 - 20 - 300, 20)),  # falls back to top-right
])
def test_window_xy_corners(position, expected):
    assert window_xy(position, AREA, (300, 90), 20) == expected


def test_window_xy_respects_offset_work_area_and_stays_on_screen():
    area = (100, 50, 1100, 650)  # e.g. taskbar on the left/top
    assert window_xy("top-left", area, (300, 90), 24) == (124, 74)
    assert window_xy("bottom-right", area, (300, 90), 24) == (1100 - 24 - 300, 650 - 24 - 90)
    for pos in POSITIONS:  # a window bigger than the margin allows is clamped inside
        x, y = window_xy(pos, (0, 0, 320, 100), (300, 90), 24)
        assert 0 <= x <= 20 and 0 <= y <= 10


def test_clamp01():
    assert clamp01(0.4) == 0.4
    assert clamp01(-1) == 0.0
    assert clamp01(7) == 1.0
    assert clamp01(float("nan")) == 0.0
    assert clamp01(None) == 0.0
    assert clamp01("0.5") == 0.5


def test_rounded_rect_points_stay_inside_box():
    pts = rounded_rect_points(0, 0, 300, 90, 16, steps=4)
    xs, ys = pts[0::2], pts[1::2]
    assert len(xs) == 4 * 5
    assert min(xs) == pytest.approx(0) and max(xs) == pytest.approx(300)
    assert min(ys) == pytest.approx(0) and max(ys) == pytest.approx(90)
    # the radius is capped at half the shorter side
    pts = rounded_rect_points(0, 0, 100, 20, 50)
    assert all(-1e-9 <= y <= 20 + 1e-9 for y in pts[1::2])
    assert not any(math.isnan(p) for p in pts)


def test_fit_text():
    measure = lambda s: 10 * len(s)  # noqa: E731 - 10 px per character
    assert fit_text("Play", 100, measure) == "Play"
    out = fit_text("Volume: move up / down", 100, measure)
    assert out.endswith("…") and measure(out) <= 100
    assert fit_text("abc", 5, measure) == "…"


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def test_model_steady_states_and_hide():
    clock = Clock()
    m = OverlayModel(clock)
    assert m.current() is None
    m.set_steady(View("pending", "x", "Play", 0.3))
    m.set_steady(View("pending", "x", "Play", 0.6))
    assert m.current() == View("pending", "x", "Play", 0.6)
    m.set_steady(View("armed", "p", "Volume"))
    assert m.current().kind == "armed"
    m.set_steady(None)
    assert m.current() is None


def test_model_flash_has_priority_then_returns_to_latest_state():
    clock = Clock()
    m = OverlayModel(clock)
    m.set_steady(View("pending", "x", "Play", 0.99))
    m.flash(View("done", "x", "Play", 1.0), ov.DONE_S)
    m.set_steady(None)                        # caller hides on the next frame
    m.set_steady(View("armed", "p", "Volume"))
    assert m.current().kind == "done"        # armed/hide do not cut the flash
    clock.t += ov.DONE_S - 0.01
    assert m.current().kind == "done"
    clock.t += 0.02
    assert m.current() == View("armed", "p", "Volume")  # latest steady state


def test_model_flash_clears_the_countdown_it_ends():
    clock = Clock()
    m = OverlayModel(clock)
    m.set_steady(View("pending", "x", "Play", 0.5))
    m.flash(View("cancelled", "x", "Cancelled"), ov.CANCELLED_S)
    clock.t += ov.CANCELLED_S + 0.01
    assert m.current() is None


def test_model_new_countdown_may_replace_flash_after_minimum_time():
    clock = Clock()
    m = OverlayModel(clock)
    m.flash(View("cancelled", "x", "Cancelled"), ov.CANCELLED_S)
    clock.t += ov.FLASH_MIN_S / 2
    m.set_steady(View("pending", "x", "Play", 0.1))
    assert m.current().kind == "cancelled"
    clock.t += ov.FLASH_MIN_S
    m.set_steady(View("pending", "x", "Play", 0.2))
    assert m.current() == View("pending", "x", "Play", 0.2)


def test_overlay_is_a_silent_noop_when_tk_cannot_start(monkeypatch):
    def boom(self):
        raise RuntimeError("no display")

    monkeypatch.setattr(Overlay, "_init_tk", boom)
    o = Overlay("somewhere", scale="bad")
    assert o.position == "top-right" and o.scale == 1.0
    o.pending("x", "Play", 0.5)  # before start: fine
    o.start()
    o.start()  # idempotent
    assert not o.running
    o.pending("x", "Play", None)
    o.armed("x", "Volume")
    o.done("x", "Play")
    o.cancelled()
    o.hide()
    o.close()
    o.close()
