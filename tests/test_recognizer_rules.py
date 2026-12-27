"""Landmark rules, checked on synthetic hands (no camera, no model)."""

from types import SimpleNamespace as P

from gesture_remote.recognizer import classify_landmarks


def hand(index, middle="fold", ring="fold", pinky="fold", thumb=(0.62, 0.62)):
    """A right-ish hand, wrist at the bottom centre, knuckles in a row above it.
    Each finger is 'up', 'fold', or ('dir', dx, dy) for a straight finger."""
    lm = [P(x=0.0, y=0.0) for _ in range(21)]
    lm[0] = P(x=0.5, y=0.8)                      # wrist
    knuckles = {"index": (5, 0.44), "middle": (9, 0.5), "ring": (13, 0.56), "pinky": (17, 0.61)}
    states = {"index": index, "middle": middle, "ring": ring, "pinky": pinky}
    for name, (mcp, kx) in knuckles.items():
        lm[mcp] = P(x=kx, y=0.6)
        s = states[name]
        if s == "up":
            s = ("dir", 0.0, -1.0)
        if s == "fold":   # curled back towards the palm
            pts = [(kx, 0.55), (kx, 0.6), (kx, 0.66)]
        else:
            _, dx, dy = s
            pts = [(kx + dx * 0.06 * k, 0.6 + dy * 0.06 * k) for k in (1, 2, 3)]
        for j, (x, y) in enumerate(pts, start=1):
            lm[mcp + j] = P(x=x, y=y)
    lm[1], lm[2], lm[3] = P(x=0.56, y=0.75), P(x=0.6, y=0.7), P(x=0.61, y=0.66)
    lm[4] = P(x=thumb[0], y=thumb[1])
    return lm


def test_point_up_right_left_down():
    assert classify_landmarks(hand("up"), aspect=1) == "pointing_up"
    assert classify_landmarks(hand(("dir", 1, 0)), aspect=1) == "point_right"
    assert classify_landmarks(hand(("dir", -1, 0)), aspect=1) == "point_left"


def test_three_fingers():
    assert classify_landmarks(hand("up", "up", "up"), aspect=1) == "three"


def test_rock_sign():
    assert classify_landmarks(hand("up", pinky="up"), aspect=1) == "rock"
    # with the thumb out too (MediaPipe's "ILoveYou") it still counts
    assert classify_landmarks(hand("up", pinky="up", thumb=(0.75, 0.65)), aspect=1) == "rock"


def test_open_palm_and_victory_defer_to_builtin():
    assert classify_landmarks(hand("up", "up", "up", "up"), aspect=1) is None
    assert classify_landmarks(hand("up", "up"), aspect=1) is None


def test_pinch_detected():
    lm = hand("fold")
    # index curved forward, tip out past the knuckle
    lm[6], lm[7], lm[8] = P(x=0.45, y=0.52), P(x=0.49, y=0.47), P(x=0.50, y=0.50)
    lm[4] = P(x=0.51, y=0.51)       # thumb tip touching it
    assert classify_landmarks(lm, aspect=1) == "pinch"


def test_straight_finger_past_thumb_is_pointing_not_pinch():
    lm = hand(("dir", 1, 0))
    lm[4] = P(x=lm[8].x, y=lm[8].y + 0.01)   # tip passes right by the thumb
    assert classify_landmarks(lm, aspect=1) == "point_right"


def test_fist_with_thumb_on_index_is_not_pinch():
    lm = hand("fold")
    lm[4] = P(x=lm[8].x + 0.02, y=lm[8].y)   # thumb right next to the curled index tip
    assert classify_landmarks(lm, aspect=1) != "pinch"
