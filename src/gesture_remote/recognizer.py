"""Webcam frame -> one-hand pose label, using Google MediaPipe's Gesture Recognizer.

Built-in MediaPipe classes are mapped to short names. A few extra poses are
read directly from the 21 hand landmarks, and take priority over the built-in
classes:
  * "pinch"        thumb tip touching index tip (volume slider)
  * "point_left" / "point_right" / "pointing_up" / "point_down"
                   only the index finger out, by the direction it points
  * "three"        index + middle + ring up, pinky down
  * "rock"         index + pinky up, middle + ring down
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from pathlib import Path

import mediapipe as mp
from mediapipe.tasks import python as mp_tasks
from mediapipe.tasks.python import vision

BUILTIN_TO_LABEL = {
    "Open_Palm": "open_palm",
    "Closed_Fist": "fist",
    "Pointing_Up": "pointing_up",
    "Thumb_Up": "thumb_up",
    "Thumb_Down": "thumb_down",
    "Victory": "victory",
    "ILoveYou": "iloveyou",
    "None": "none",
}

# landmark indices: (tip, pip) per finger
FINGERS = {"index": (8, 6), "middle": (12, 10), "ring": (16, 14), "pinky": (20, 18)}
WRIST = 0


@dataclass
class Detection:
    label: str            # short pose name, "none" when no confident pose
    score: float          # classifier confidence (1.0 for landmark rule hits)
    x: float | None       # hand centre, 0 = left edge of (mirrored) frame
    landmarks: list | None
    y: float | None = None  # 0 = top of frame; for "pinch" it is the pinch point


def model_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent))
    candidates = [base / "gesture_remote" / "models", Path(__file__).parent / "models"]
    for c in candidates:
        p = c / "gesture_recognizer.task"
        if p.exists():
            return p
    raise FileNotFoundError("gesture_recognizer.task model file not found")


def _extended(lm, tip: int, pip: int) -> bool:
    w = lm[WRIST]
    d_tip = math.dist((lm[tip].x, lm[tip].y), (w.x, w.y))
    d_pip = math.dist((lm[pip].x, lm[pip].y), (w.x, w.y))
    return d_tip > d_pip * 1.15


def finger_states(lm) -> dict[str, bool]:
    return {name: _extended(lm, tip, pip) for name, (tip, pip) in FINGERS.items()}


def _dist(a, b) -> float:
    return math.dist((a.x, a.y), (b.x, b.y))


def hand_size(lm) -> float:
    """Wrist to middle-finger knuckle: a scale that ignores distance to the camera."""
    return max(_dist(lm[0], lm[9]), 1e-6)


def is_pinch(lm, threshold: float = 0.35) -> bool:
    touching = _dist(lm[4], lm[8]) / hand_size(lm) < threshold
    # In a fist the thumb also rests near the index finger, but the index tip is
    # curled back into the palm. In a real pinch it sits out past its knuckle.
    index_out = _dist(lm[0], lm[8]) > _dist(lm[0], lm[5]) * 1.1
    # A pinching index finger is bent; a straight one is pointing, even if the
    # tip happens to pass near the thumb.
    length = _dist(lm[5], lm[6]) + _dist(lm[6], lm[7]) + _dist(lm[7], lm[8])
    bent = _dist(lm[5], lm[8]) < 0.9 * length
    return touching and index_out and bent


def point_direction(lm, aspect: float = 4 / 3) -> str:
    """Direction of the index finger (knuckle -> tip) in the mirrored image."""
    dx = (lm[8].x - lm[5].x) * aspect   # undo the non-square normalisation
    dy = lm[8].y - lm[5].y
    if abs(dx) > abs(dy) * 1.2:
        return "point_right" if dx > 0 else "point_left"
    if abs(dy) > abs(dx) * 1.2:
        return "pointing_up" if dy < 0 else "point_down"
    return "none"  # diagonal: ambiguous, ignore


def classify_landmarks(lm, aspect: float = 4 / 3) -> str | None:
    """Landmark rules; None means 'defer to MediaPipe's built-in classifier'."""
    fs = finger_states(lm)
    if is_pinch(lm):
        return "pinch"
    if fs["index"] and not (fs["middle"] or fs["ring"] or fs["pinky"]):
        return point_direction(lm, aspect)
    if fs["index"] and fs["middle"] and fs["ring"] and not fs["pinky"]:
        return "three"
    if fs["index"] and fs["pinky"] and not (fs["middle"] or fs["ring"]):
        return "rock"  # thumb ignored, so MediaPipe's "ILoveYou" also counts
    return None


class HandPoseRecognizer:
    def __init__(self, min_score: float = 0.6):
        self.min_score = min_score
        options = vision.GestureRecognizerOptions(
            base_options=mp_tasks.BaseOptions(model_asset_buffer=model_path().read_bytes()),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=0.6,
            min_hand_presence_confidence=0.6,
            min_tracking_confidence=0.5,
        )
        self._rec = vision.GestureRecognizer.create_from_options(options)
        self._last_ts = -1

    def close(self) -> None:
        self._rec.close()

    def process(self, frame_rgb, timestamp_ms: int) -> Detection:
        if timestamp_ms <= self._last_ts:
            timestamp_ms = self._last_ts + 1
        self._last_ts = timestamp_ms
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=frame_rgb)
        result = self._rec.recognize_for_video(image, timestamp_ms)
        if not result.hand_landmarks:
            return Detection("none", 0.0, None, None)

        lm = result.hand_landmarks[0]
        x = sum(p.x for p in lm) / len(lm)
        y = sum(p.y for p in lm) / len(lm)
        h, w = frame_rgb.shape[:2]

        rule = classify_landmarks(lm, aspect=w / h)
        if rule is not None:
            if rule == "pinch":
                y = (lm[4].y + lm[8].y) / 2
            return Detection(rule, 1.0, x, lm, y)

        label, score = "none", 0.0
        if result.gestures and result.gestures[0]:
            top = result.gestures[0][0]
            label = BUILTIN_TO_LABEL.get(top.category_name, "none")
            score = top.score
        if score < self.min_score:
            label = "none"
        return Detection(label, score, x, lm, y)
