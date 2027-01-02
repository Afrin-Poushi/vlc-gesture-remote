"""Small on-screen card that shows what a gesture is about to do.

It floats over VLC (fullscreen too) near a screen corner: always on top,
semi-transparent, click-through, never takes the keyboard focus and is not in
the taskbar or Alt+Tab.

Thread model: tkinter lives in its own daemon thread with its own mainloop and
every tk call happens there. The public methods only store the latest state
under a lock (cheap, safe from any thread, ~20 calls/s is fine); the tk thread
polls that state with ``after()``. If tkinter or a display is missing, the
overlay silently does nothing.

Try it: ``python -m gesture_remote.overlay [position] [scale]``
"""

from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

POSITIONS = ("top-right", "top-left", "bottom-right", "bottom-left", "top-center")

BASE_W, BASE_H = 300, 90   # card size at scale 1 and 96 dpi
BASE_MARGIN = 24           # gap to the screen edge
BASE_RADIUS = 16           # card corner radius

DONE_S = 0.8               # how long "done" stays on screen
CANCELLED_S = 0.6          # how long "cancelled" stays on screen
FLASH_MIN_S = 0.3          # a new countdown may replace a flash after this long
TOPMOST_EVERY_S = 0.7      # re-assert "always on top" this often while visible
POLL_VISIBLE_MS = 30
POLL_HIDDEN_MS = 80

CANCEL_HINT = "move hand away to cancel"
WARM_ICONS = "✋🖐👉👈☝👆🤏✌🤟🤘👍👎✓✕"  # glyphs the app is likely to use
ALPHA = 0.92
KEY_COLOR = "#ff00fe"      # transparent colour key (never used in the card)
CARD = "#1d1e23"
CARD_EDGE = "#3b3d45"
RING_BG = "#43454e"
RING_PENDING = "#4ea1ff"
OK_GREEN = "#3ecf6e"
CANCEL_RED = "#ff7a70"
TEXT = "#f4f4f6"
SUBTEXT = "#a3a5ad"


# ------------------------------------------------------------- pure helpers
@dataclass(frozen=True)
class View:
    """One thing the card can show. kind: pending, armed, done or cancelled."""
    kind: str
    icon: str = ""
    text: str = ""
    progress: float = 0.0


def clamp01(value) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    if v != v:  # NaN
        return 0.0
    return min(1.0, max(0.0, v))


def window_xy(position: str, work_area: tuple[int, int, int, int],
              size: tuple[int, int], margin: int) -> tuple[int, int]:
    """Top-left corner of a ``size`` window placed at ``position`` inside the
    ``work_area`` (left, top, right, bottom). Unknown positions mean top-right."""
    left, top, right, bottom = work_area
    w, h = size
    if position not in POSITIONS:
        position = "top-right"
    if position == "top-center":
        x = left + (right - left - w) // 2
    elif position.endswith("left"):
        x = left + margin
    else:
        x = right - margin - w
    y = top + margin if position.startswith("top") else bottom - margin - h
    # keep it on screen even when the work area is tiny
    x = max(left, min(x, right - w))
    y = max(top, min(y, bottom - h))
    return x, y


def rounded_rect_points(x0: float, y0: float, x1: float, y1: float, r: float,
                        steps: int = 6) -> list[float]:
    """Flat [x, y, x, y, ...] outline of a rounded rectangle for a canvas polygon."""
    import math
    r = max(0.0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    corners = ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0),
               (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180))
    pts: list[float] = []
    for cx, cy, start in corners:
        for i in range(steps + 1):
            a = math.radians(start + 90 * i / steps)
            pts += [cx + r * math.cos(a), cy + r * math.sin(a)]
    return pts


def fit_text(text: str, max_px: int, measure: Callable[[str], int]) -> str:
    """``text`` cut with an ellipsis so that ``measure(result) <= max_px``."""
    if measure(text) <= max_px:
        return text
    lo, hi = 0, len(text)
    while lo < hi:  # longest prefix that still fits with the ellipsis
        mid = (lo + hi + 1) // 2
        if measure(text[:mid].rstrip() + "…") <= max_px:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "…"


class OverlayModel:
    """Thread-safe "what should be on screen now" logic, free of any GUI.

    * steady state: the latest pending / armed view, or None (hidden);
    * flash: done / cancelled, shown for a fixed time with priority, after
      which the steady state shows again. A flash clears the steady state
      (the countdown it ends is over). Only a new pending countdown that
      arrives after FLASH_MIN_S may cut a flash short, so a quickly retried
      gesture still shows its ring.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._steady: Optional[View] = None
        self._flash: Optional[View] = None
        self._flash_t0 = 0.0
        self._flash_until = 0.0

    def set_steady(self, view: Optional[View]) -> None:
        with self._lock:
            self._steady = view
            if (view is not None and view.kind == "pending" and self._flash is not None
                    and self._clock() - self._flash_t0 >= FLASH_MIN_S):
                self._flash = None

    def flash(self, view: View, duration: float) -> None:
        with self._lock:
            now = self._clock()
            self._steady = None
            self._flash = view
            self._flash_t0 = now
            self._flash_until = now + duration

    def current(self) -> Optional[View]:
        with self._lock:
            if self._flash is not None:
                if self._clock() < self._flash_until:
                    return self._flash
                self._flash = None
            return self._steady


# ---------------------------------------------------------- Windows plumbing
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
OVERLAY_EX = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x2, 0x10, 0x40
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
SPI_GETWORKAREA = 0x30
MONITOR_DEFAULTTOPRIMARY = 1


class _Win32:
    """The few user32 calls we need, on a private WinDLL so argtypes set here
    never affect other ctypes users (pystray, etc.)."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ctypes, self.wintypes = ctypes, wintypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        H = wintypes.HWND
        u.GetForegroundWindow.restype = H
        u.GetForegroundWindow.argtypes = []
        u.SetForegroundWindow.argtypes = [H]
        u.GetParent.restype = H
        u.GetParent.argtypes = [H]
        u.GetWindowLongW.restype = ctypes.c_long
        u.GetWindowLongW.argtypes = [H, ctypes.c_int]
        u.SetWindowLongW.restype = ctypes.c_long
        u.SetWindowLongW.argtypes = [H, ctypes.c_int, ctypes.c_long]
        u.SetWindowPos.argtypes = [H, H, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_uint]
        u.ShowWindow.argtypes = [H, ctypes.c_int]
        u.IsWindow.argtypes = [H]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.GetWindowThreadProcessId.argtypes = [H, ctypes.POINTER(wintypes.DWORD)]
        u.SystemParametersInfoW.argtypes = [ctypes.c_uint, ctypes.c_uint,
                                            ctypes.c_void_p, ctypes.c_uint]
        self.u = u

    def set_thread_dpi_aware(self) -> None:
        """Per-monitor DPI awareness for this thread only (Windows 10 1607+), so
        the card is sharp without changing the rest of the app; older Windows
        falls back to process-wide awareness."""
        ctypes = self.ctypes
        try:
            f = self.u.SetThreadDpiAwarenessContext
            f.restype = ctypes.c_void_p
            f.argtypes = [ctypes.c_void_p]
            for ctx in (-4, -3):  # PER_MONITOR_AWARE_V2, PER_MONITOR_AWARE
                if f(ctypes.c_void_p(ctx)):
                    return
        except (AttributeError, OSError):
            pass
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
            return
        except (AttributeError, OSError):
            pass
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass

    def foreground(self):
        return self.u.GetForegroundWindow()

    def owned_by_us(self, hwnd) -> bool:
        import os
        if not hwnd:
            return False
        pid = self.wintypes.DWORD(0)
        self.u.GetWindowThreadProcessId(hwnd, self.ctypes.byref(pid))
        return pid.value == os.getpid()

    def restore_foreground(self, previous) -> None:
        """Tk activates its first window while it initialises; hand the focus
        straight back to whatever had it (e.g. VLC)."""
        now = self.foreground()
        if previous and now != previous and self.owned_by_us(now) and self.u.IsWindow(previous):
            self.u.SetForegroundWindow(previous)

    def work_area(self) -> Optional[tuple[int, int, int, int]]:
        """Work area (no taskbar) of the monitor showing the foreground window,
        e.g. VLC on a second screen; the primary monitor when there is none."""
        ctypes, wt = self.ctypes, self.wintypes

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT),
                        ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]
        try:
            f = self.u.MonitorFromWindow
            f.restype, f.argtypes = wt.HMONITOR, [wt.HWND, wt.DWORD]
            g = self.u.GetMonitorInfoW
            g.argtypes = [wt.HMONITOR, ctypes.POINTER(MONITORINFO)]
            mon = f(self.foreground(), MONITOR_DEFAULTTOPRIMARY)
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(MONITORINFO)
            if mon and g(mon, ctypes.byref(info)):
                r = info.rcWork
                return r.left, r.top, r.right, r.bottom
        except (AttributeError, OSError):
            pass
        r = wt.RECT()
        if self.u.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(r), 0):
            return r.left, r.top, r.right, r.bottom
        return None

    def ex_style(self, hwnd) -> int:
        return self.u.GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF

    def make_overlay(self, hwnd) -> None:
        ex = (self.ex_style(hwnd) | OVERLAY_EX) & ~WS_EX_APPWINDOW
        if ex >= 0x80000000:  # SetWindowLongW takes a signed LONG
            ex -= 0x100000000
        self.u.SetWindowLongW(hwnd, GWL_EXSTYLE, ex)

    def topmost(self, hwnd, show: bool = False) -> None:
        flags = SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE | (SWP_SHOWWINDOW if show else 0)
        self.u.SetWindowPos(hwnd, self.wintypes.HWND(-1), 0, 0, 0, 0, flags)  # HWND_TOPMOST

    def show(self, hwnd) -> None:
        self.u.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        self.topmost(hwnd, show=True)

    def hide(self, hwnd) -> None:
        self.u.ShowWindow(hwnd, SW_HIDE)


# ------------------------------------------------------------------ overlay
class Overlay:
    """Thread-safe facade; see the module docstring. Starts hidden."""

    def __init__(self, position: str = "top-right", scale: float = 1.0):
        self.position = position if position in POSITIONS else "top-right"
        try:
            self.scale = min(4.0, max(0.5, float(scale)))
        except (TypeError, ValueError):
            self.scale = 1.0
        self._model = OverlayModel()
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._start_lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._running = False
        # tk-thread-only state
        self._root = None
        self._canvas = None
        self._items: dict = {}
        self._win: Optional[_Win32] = None
        self._hwnd = None
        self._bbox: Optional[tuple[int, int, int, int]] = None  # x, y, w, h on screen
        self._k = 1.0
        self._shown: Optional[View] = None
        self._visible = False
        self._next_topmost = 0.0

    # ---- public API (any thread, never raises)
    @property
    def running(self) -> bool:
        """True while the tk thread is up and drawing."""
        return self._running

    def start(self) -> None:
        """Start the overlay thread (idempotent). Waits up to ~2 s for it to be
        ready; on failure the overlay stays a silent no-op."""
        try:
            with self._start_lock:
                if self._thread is not None or self._stop.is_set():
                    return
                self._thread = threading.Thread(target=self._run, name="GestureOverlay",
                                                daemon=True)
                self._thread.start()
                import atexit
                atexit.register(self.close)
            self._ready.wait(2.0)
        except Exception:  # noqa: BLE001 - an overlay must never break the app
            self._running = False

    def pending(self, icon: str, text: str, progress: float) -> None:
        self._model.set_steady(View("pending", str(icon), str(text), clamp01(progress)))

    def armed(self, icon: str, text: str) -> None:
        self._model.set_steady(View("armed", str(icon), str(text)))

    def done(self, icon: str, text: str) -> None:
        self._model.flash(View("done", str(icon), str(text), 1.0), DONE_S)

    def cancelled(self, text: str = "Cancelled") -> None:
        self._model.flash(View("cancelled", "✕", str(text)), CANCELLED_S)

    def hide(self) -> None:
        self._model.set_steady(None)

    def close(self) -> None:
        """Stop the tk thread and wait briefly for it to finish."""
        self._stop.set()
        t = self._thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)

    # ---- tk thread
    def _run(self) -> None:
        try:
            self._init_tk()
        except Exception:  # noqa: BLE001 - no display, no tkinter, ...
            self._teardown()
            self._ready.set()
            return
        self._running = True
        self._ready.set()
        try:
            self._root.after(POLL_HIDDEN_MS, self._tick)
            self._root.mainloop()
        except Exception:  # noqa: BLE001
            pass
        finally:
            self._running = False
            self._teardown()

    def _init_tk(self) -> None:
        import tkinter as tk

        win = _Win32() if sys.platform == "win32" else None
        previous_fg = None
        if win is not None:
            win.set_thread_dpi_aware()
            previous_fg = win.foreground()
        root = tk.Tk()
        self._root = root
        try:
            root.withdraw()
            root.overrideredirect(True)
            root.title("Gesture Remote overlay")
            k = self.scale * root.winfo_fpixels("1i") / 96.0
            self._k = k
            w, h = round(BASE_W * k), round(BASE_H * k)

            transparent_key = False
            try:
                root.attributes("-transparentcolor", KEY_COLOR)
                transparent_key = True
            except tk.TclError:
                pass
            try:
                root.attributes("-alpha", ALPHA)
            except tk.TclError:
                pass
            if win is None:  # on Windows topmost is set below without activating
                try:
                    root.attributes("-topmost", True)
                except tk.TclError:
                    pass

            bg = KEY_COLOR if transparent_key else CARD
            canvas = tk.Canvas(root, width=w, height=h, bg=bg, highlightthickness=0, bd=0)
            canvas.pack()
            self._canvas = canvas
            self._build_items(w, h)
            # Tk looks up a fallback font the first time it meets a glyph, which
            # can take a few hundred ms; do it now rather than mid-countdown.
            call = root.tk.call
            call("font", "measure", self._fonts["icon"], WARM_ICONS)
            call("font", "measure", self._fonts["title"], WARM_ICONS + "✓✕…")

            self._win = win
            self._place(w, h)
            root.update_idletasks()

            if win is not None:
                hwnd = None
                try:
                    hwnd = int(root.wm_frame(), 16)
                except (tk.TclError, ValueError):
                    pass
                if not hwnd:
                    hwnd = win.u.GetParent(root.winfo_id())
                if not hwnd:
                    raise RuntimeError("overlay window handle not found")
                self._hwnd = hwnd
                win.make_overlay(hwnd)
                win.hide(hwnd)
                win.restore_foreground(previous_fg)
        except Exception:
            self._win = None
            if win is not None:
                try:
                    win.restore_foreground(previous_fg)
                except Exception:  # noqa: BLE001
                    pass
            raise

    def _build_items(self, w: int, h: int) -> None:
        c, k = self._canvas, self._k
        edge = max(1, round(k))
        pts = rounded_rect_points(edge, edge, w - 1 - edge, h - 1 - edge, BASE_RADIUS * k)
        cx, cy, r = 45 * k, h / 2, 27 * k
        ring_w = max(2, round(5 * k))
        box = (cx - r, cy - r, cx + r, cy + r)
        self._text_x = round(86 * k)
        self._text_max = w - self._text_x - round(14 * k)
        self._fonts = {
            "title": ("Segoe UI Semibold", -round(17 * k)),
            "sub": ("Segoe UI", -round(12 * k)),
            "icon": ("Segoe UI Emoji", -round(24 * k)),
        }
        self._items = {
            "card": c.create_polygon(pts, fill=CARD, outline=CARD_EDGE, width=edge),
            "ring_bg": c.create_oval(*box, outline=RING_BG, width=ring_w),
            "ring": c.create_arc(*box, start=90, extent=0, style="arc",
                                 outline=RING_PENDING, width=ring_w),
            "icon": c.create_text(cx, cy, text="", fill=TEXT, font=self._fonts["icon"]),
            "title": c.create_text(self._text_x, 0, text="", anchor="w", fill=TEXT,
                                   font=self._fonts["title"]),
            "sub": c.create_text(self._text_x, round(60 * k), text="", anchor="w",
                                 fill=SUBTEXT, font=self._fonts["sub"]),
        }

    def _measure(self, font) -> Callable[[str], int]:
        call = self._root.tk.call
        return lambda s: int(call("font", "measure", font, s))

    def _tick(self) -> None:
        root = self._root
        if self._stop.is_set():
            root.quit()
            return
        try:
            view = self._model.current()
            if view != self._shown:
                self._render(view)
                self._shown = view
            if self._visible and self._win is not None:
                now = time.monotonic()
                if now >= self._next_topmost:
                    self._next_topmost = now + TOPMOST_EVERY_S
                    if self._win.ex_style(self._hwnd) & OVERLAY_EX != OVERLAY_EX:
                        self._win.make_overlay(self._hwnd)
                    self._win.topmost(self._hwnd)
        except Exception:  # noqa: BLE001 - keep polling whatever happens
            pass
        root.after(POLL_VISIBLE_MS if self._visible else POLL_HIDDEN_MS, self._tick)

    def _render(self, view: Optional[View]) -> None:
        if view is None:
            self._set_visible(False)
            return
        c, it, k = self._canvas, self._items, self._k
        ring_state, ring_color, extent = "hidden", RING_PENDING, 0.0
        ring_bg_state = "normal"
        title, title_color, sub = view.text, TEXT, ""
        icon, icon_color = view.icon, TEXT
        if view.kind == "pending":
            p = clamp01(view.progress)
            ring_state = "normal" if p > 0.004 else "hidden"
            extent = -359.9 * p
            sub = CANCEL_HINT
        elif view.kind == "armed":
            ring_bg_state = "hidden"
        elif view.kind == "done":
            ring_state, ring_color, extent = "normal", OK_GREEN, -359.9
            title, title_color = "✓ " + view.text, OK_GREEN
        else:  # cancelled
            title_color, icon_color = CANCEL_RED, CANCEL_RED
        title = fit_text(title, self._text_max, self._measure(self._fonts["title"]))
        c.itemconfigure(it["ring_bg"], state=ring_bg_state)
        c.itemconfigure(it["ring"], state=ring_state, outline=ring_color, extent=extent)
        c.itemconfigure(it["icon"], text=icon, fill=icon_color)
        c.itemconfigure(it["title"], text=title, fill=title_color)
        c.itemconfigure(it["sub"], text=sub)
        c.coords(it["title"], self._text_x, round((33 if sub else 45) * k))
        self._set_visible(True)

    def _place(self, w: int = 0, h: int = 0) -> None:
        """Move the card to its corner of the current monitor's work area."""
        root = self._root
        if not w:
            _, _, w, h = self._bbox
        area = self._win.work_area() if self._win is not None else None
        if area is None:
            area = (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
        x, y = window_xy(self.position, area, (w, h), round(BASE_MARGIN * self._k))
        if self._bbox != (x, y, w, h):
            root.geometry(f"{w}x{h}+{x}+{y}")
            self._bbox = (x, y, w, h)

    def _set_visible(self, visible: bool) -> None:
        if visible == self._visible:
            return
        self._visible = visible
        root = self._root
        if self._win is not None:
            if visible:
                self._place()            # follow VLC to another monitor
                root.update_idletasks()  # draw first, then show: no flicker
                self._win.show(self._hwnd)
                self._next_topmost = time.monotonic() + TOPMOST_EVERY_S
            else:
                self._win.hide(self._hwnd)
        elif visible:
            root.update_idletasks()
            root.deiconify()
            root.lift()
        else:
            root.withdraw()

    def _teardown(self) -> None:
        root, self._root = self._root, None
        self._canvas, self._items = None, {}
        if root is not None:
            try:
                root.destroy()
            except Exception:  # noqa: BLE001
                pass
        del root  # the Tcl interpreter must die in the thread that made it


# -------------------------------------------------------------------- demo
def _demo(position: str = "top-right", scale: float = 1.0) -> int:
    ov = Overlay(position, scale)
    ov.start()
    if not ov.running:
        print("Overlay not available (no display or tkinter).")
        return 1

    def countdown(icon: str, text: str, cancel_at: Optional[float] = None) -> None:
        t0 = time.monotonic()
        while True:
            p = (time.monotonic() - t0) / 0.7
            if cancel_at is not None and p >= cancel_at:
                ov.cancelled()
                return
            if p >= 1.0:
                ov.done(icon, text)
                return
            ov.pending(icon, text, p)
            time.sleep(0.05)

    print("countdown -> done")
    countdown("✋", "Play / Pause")
    time.sleep(1.2)
    print("countdown -> cancelled at 50%")
    countdown("👉", "Forward 10 s", cancel_at=0.5)
    time.sleep(1.0)
    print("armed hint")
    ov.armed("🤏", "Volume: move up / down")
    time.sleep(1.5)
    ov.hide()
    time.sleep(0.4)
    ov.close()
    print("done")
    return 0


if __name__ == "__main__":
    _args = sys.argv[1:]
    raise SystemExit(_demo(_args[0] if _args else "top-right",
                           float(_args[1]) if len(_args) > 1 else 1.0))
