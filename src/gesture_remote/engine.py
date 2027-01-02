"""Turns a noisy per-frame stream of hand-pose labels into deliberate commands.

This module is pure Python (no camera, no ML, no network) so it can be unit
tested and reused by any front end: the desktop webcam app today, a phone
camera client later.

Defences against accidental triggers:
  * a pose must be held for ``hold_s`` with ``agreement`` of frames agreeing;
  * it then enters a visible, cancellable countdown of ``confirm_s`` (see
    ``GestureEngine.feedback``); dropping or changing the pose for ``cancel_s``
    cancels it, so a passing hand never fires anything;
  * a fired pose is "latched": it must be released before it fires again
    (so a resting open palm cannot toggle play/pause over and over);
  * a global ``cooldown_s`` between different commands;
  * swipes only count when they start from a deliberate, still pointing pose;
  * the pinch slider (volume) arms only after the pinch is held still, and
    ignores fast movements such as lifting a hand to the mouth.
"""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass

NONE = "none"
POINT = "pointing_up"
PINCH = "pinch"
MOTION_ONLY = {POINT, PINCH}  # poses that only act through movement


@dataclass(frozen=True)
class Feedback:
    """What the engine is doing right now, for an on-screen overlay."""
    kind: str                   # "idle" | "pending" | "swipe_armed" | "slider_armed"
    label: str | None = None    # pose label, e.g. "open_palm", "pointing_up", "pinch"
    action: str | None = None   # action that will fire, for "pending"
    progress: float = 0.0       # 0..1 countdown progress for "pending", else 0


IDLE = Feedback("idle")


@dataclass
class EngineConfig:
    hold_s: float = 0.3          # how long a pose must be held to be recognised
    confirm_s: float = 0.7       # visible countdown after recognition; 0 = fire at once
    cancel_s: float = 0.15       # a different pose / no hand this long cancels the countdown
    agreement: float = 0.75      # share of frames in the hold window that must agree
    cooldown_s: float = 1.0      # minimum gap between two different commands
    repeat_s: float = 0.8        # repeat interval for repeatable poses (seek)
    release_s: float = 0.3       # how long a pose must be gone to count as released
    swipe_arm_s: float = 0.3     # pointing finger must be still this long before a swipe
    swipe_min_dx: float = 0.15   # horizontal travel (fraction of frame width) for a swipe
    swipe_window_s: float = 0.9  # a swipe must complete within this time after arming
    swipe_gap_s: float = 0.25    # tolerated label flicker while the finger moves
    slider_arm_s: float = 0.4    # pinch must be held still this long before it adjusts
    slider_step: float = 0.06    # vertical travel (fraction of frame height) per volume step
    slider_max_speed: float = 0.9  # faster than this (frame heights/s) is not a slider move


class GestureEngine:
    def __init__(self, mapping: dict[str, str], repeatable: set[str] | None = None,
                 config: EngineConfig | None = None):
        self.mapping = dict(mapping)
        self.repeatable = set(repeatable or ())
        self.cfg = config or EngineConfig()
        self._window: deque[tuple[float, str]] = deque()
        self._last_fire_t = float("-inf")
        self._latched: str | None = None
        self._latched_seen_t = float("-inf")
        self._last_t = float("-inf")
        # countdown state: (label, action, start t) and when the pose was last missing
        self._pending: tuple[str, str, float] | None = None
        self._pending_off_t: float | None = None
        # frames seen during the countdown, and how many showed the pending pose
        self._pending_seen = 0
        self._pending_match = 0
        self.just_cancelled: str | None = None  # action cancelled in the last update()
        # swipe state
        self._point_start_t: float | None = None
        self._point_last_t = float("-inf")
        self._anchor: tuple[float, float] | None = None  # (t, x)
        self._swipe_done = False
        # pinch slider state
        self._pinch_start_t: float | None = None
        self._pinch_last: tuple[float, float] | None = None  # (t, y) of previous frame
        self._slider_anchor: float | None = None

    def reset(self) -> None:
        self.__init__(self.mapping, self.repeatable, self.cfg)

    # ------------------------------------------------------------------ public
    def update(self, t: float, label: str | None, x: float | None = None,
               y: float | None = None) -> str | None:
        """Feed one frame. ``t`` in seconds, ``x``/``y`` = hand position
        (0..1, origin top-left of the mirrored frame).

        Returns an action name (a value from ``mapping``) or None. Afterwards
        ``feedback`` and ``just_cancelled`` describe the new state.
        """
        label = label or NONE
        self._last_t = t
        self.just_cancelled = None
        moved = self._update_swipe(t, label, x) or self._update_slider(t, label, y)
        if moved:
            # A deliberate movement won; a countdown still running is stale.
            if self._pending is not None:
                self._cancel_pending()
            return moved
        return self._update_static(t, label)

    @property
    def armed_label(self) -> str | None:
        """The pose currently being held (for UI feedback), if any."""
        stable, _ = self._majority()
        return stable

    @property
    def feedback(self) -> Feedback:
        """Current state for the overlay. Priority: pending > slider > swipe > idle."""
        if self._pending is not None:
            label, action, start = self._pending
            cs = self.cfg.confirm_s
            progress = min(max((self._last_t - start) / cs, 0.0), 1.0) if cs > 0 else 1.0
            return Feedback("pending", label, action, progress)
        if self.slider_armed:
            return Feedback("slider_armed", PINCH)
        if self._anchor is not None and not self._swipe_done:
            return Feedback("swipe_armed", POINT)
        return IDLE

    # ---------------------------------------------------------------- internal
    def _fire(self, t: float, label: str, action: str) -> str:
        self._last_fire_t = t
        self._latched = label
        self._latched_seen_t = t
        return action

    def _majority(self) -> tuple[str | None, float]:
        # Duration is enforced by the time-span check in _update_static, so two
        # frames are enough here; a frame-count minimum would lock out slow cameras.
        if len(self._window) < 2:
            return None, 0.0
        counts = Counter(lbl for _, lbl in self._window)
        label, n = counts.most_common(1)[0]
        return label, n / len(self._window)

    def _update_static(self, t: float, label: str) -> str | None:
        cfg = self.cfg
        self._window.append((t, label))
        # Keep one frame at or beyond the hold boundary, so the window spans the
        # whole hold time even when frames are far apart (slow camera / CPU).
        while len(self._window) >= 2 and self._window[1][0] <= t - cfg.hold_s:
            self._window.popleft()

        if self._latched is not None:
            if label == self._latched:
                self._latched_seen_t = t
            elif t - self._latched_seen_t >= cfg.release_s:
                self._latched = None

        if self._pending is not None:
            return self._update_pending(t, label)

        # Need a (nearly) full hold window of history.
        if t - self._window[0][0] < cfg.hold_s * 0.8:
            return None
        stable, share = self._majority()
        if stable is None or share < cfg.agreement or stable in MOTION_ONLY:
            return None
        action = self.mapping.get(stable)
        if action is None:
            return None
        since = t - self._last_fire_t

        if stable == self._latched:
            # Repeats of a pose that already passed its countdown fire directly.
            if stable in self.repeatable and since >= cfg.repeat_s:
                return self._fire(t, stable, action)
            return None
        if since >= cfg.cooldown_s:
            # Cooldown is checked here, so a countdown only starts if it can fire.
            if cfg.confirm_s > 0:
                self._pending, self._pending_off_t = (stable, action, t), None
                self._pending_seen = self._pending_match = 1
                return None
            return self._fire(t, stable, action)
        return None

    def _update_pending(self, t: float, label: str) -> str | None:
        cfg = self.cfg
        p_label, p_action, start = self._pending
        self._pending_seen += 1
        self._pending_match += label == p_label
        # The pose must stay the clear majority during the countdown: a flickery
        # detection (e.g. a casually moving hand seen 1 frame in 3) cancels it.
        share = self._pending_match / self._pending_seen
        if self._pending_seen >= 4 and share < cfg.agreement:
            self._cancel_pending()
            self._window.append((t, label))
            return None
        if label == p_label:
            self._pending_off_t = None
            if t - start >= cfg.confirm_s:
                self._pending = None
                return self._fire(t, p_label, p_action)
            return None
        # Only a sustained change cancels: one or two flickery frames are tolerated.
        if self._pending_off_t is None:
            self._pending_off_t = t
        if t - self._pending_off_t >= cfg.cancel_s:
            self._cancel_pending()
            self._window.append((t, label))  # the new pose's hold starts now
        return None

    def _cancel_pending(self) -> None:
        self.just_cancelled = self._pending[1]
        self._pending = self._pending_off_t = None
        # Forget the old frames so the next countdown needs a fresh, full hold.
        self._window.clear()

    def _update_swipe(self, t: float, label: str, x: float | None) -> str | None:
        cfg = self.cfg
        if "swipe_left" not in self.mapping and "swipe_right" not in self.mapping:
            return None
        if label == POINT and x is not None:
            if self._point_start_t is None or t - self._point_last_t > cfg.swipe_gap_s:
                self._point_start_t, self._anchor, self._swipe_done = t, None, False
            self._point_last_t = t
            if self._swipe_done:
                return None
            if self._anchor is None:
                if t - self._point_start_t >= cfg.swipe_arm_s:
                    self._anchor = (t, x)
                return None
            t0, x0 = self._anchor
            dx = x - x0
            if abs(dx) >= cfg.swipe_min_dx and t - self._last_fire_t >= cfg.cooldown_s:
                self._swipe_done = True
                key = "swipe_right" if dx > 0 else "swipe_left"
                action = self.mapping.get(key)
                if action:
                    return self._fire(t, POINT, action)
                return None
            if t - t0 > cfg.swipe_window_s:
                # Slow drift is not a swipe: re-anchor where the finger is now.
                self._anchor = (t, x)
        elif t - self._point_last_t > cfg.swipe_gap_s:
            self._point_start_t, self._anchor = None, None
        return None

    def _update_slider(self, t: float, label: str, y: float | None) -> str | None:
        cfg = self.cfg
        if "pinch_up" not in self.mapping and "pinch_down" not in self.mapping:
            return None
        if label != PINCH or y is None:
            if self._pinch_last and t - self._pinch_last[0] > cfg.swipe_gap_s:
                self._pinch_start_t = self._pinch_last = self._slider_anchor = None
            return None

        prev = self._pinch_last
        if prev is None or t - prev[0] > cfg.swipe_gap_s:
            self._pinch_start_t, self._slider_anchor = t, None
            self._pinch_last = (t, y)
            return None
        self._pinch_last = (t, y)
        speed = abs(y - prev[1]) / max(t - prev[0], 1e-3)
        if speed > cfg.slider_max_speed:
            # A quick jerk (e.g. hand to mouth): must hold still again to re-arm.
            self._pinch_start_t, self._slider_anchor = t, None
            return None
        if self._slider_anchor is None:
            if t - self._pinch_start_t >= cfg.slider_arm_s:
                self._slider_anchor = y
            return None
        dy = self._slider_anchor - y  # positive = moved up
        if abs(dy) < cfg.slider_step:
            return None
        step = cfg.slider_step if dy > 0 else -cfg.slider_step
        self._slider_anchor -= step
        action = self.mapping.get("pinch_up" if dy > 0 else "pinch_down")
        if action:
            return self._fire(t, PINCH, action)
        return None

    @property
    def slider_armed(self) -> bool:
        return self._slider_anchor is not None
