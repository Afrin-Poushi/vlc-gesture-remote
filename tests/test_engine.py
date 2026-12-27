from gesture_remote.config import DEFAULT_MAPPING, DEFAULT_REPEATABLE
from gesture_remote.engine import EngineConfig, GestureEngine

FPS = 20
DT = 1 / FPS


def make():
    return GestureEngine(DEFAULT_MAPPING, set(DEFAULT_REPEATABLE), EngineConfig())


def feed(engine, label, seconds, t0, x=0.5, dx_per_s=0.0, y=0.5, dy_per_s=0.0):
    fired = []
    t = t0
    n = int(round(seconds * FPS))
    for i in range(n):
        a = engine.update(t, label, x + dx_per_s * i * DT, y + dy_per_s * i * DT)
        if a:
            fired.append((round(t, 2), a))
        t += DT
    return fired, t


def actions(fired):
    return [a for _, a in fired]


def test_open_palm_fires_once_after_hold():
    e = make()
    fired, _ = feed(e, "open_palm", 3.0, 0.0)
    assert actions(fired) == ["play_pause"]
    assert 0.35 <= fired[0][0] <= 0.7


def test_brief_flash_does_not_fire():
    e = make()
    fired, t = feed(e, "none", 1.0, 0.0)
    f2, t = feed(e, "open_palm", 0.25, t)
    f3, _ = feed(e, "none", 1.0, t)
    assert fired + f2 + f3 == []


def test_palm_must_be_released_before_toggling_again():
    e = make()
    f1, t = feed(e, "open_palm", 1.0, 0.0)
    f2, t = feed(e, "none", 1.0, t)
    f3, _ = feed(e, "open_palm", 1.0, t)
    assert actions(f1 + f2 + f3) == ["play_pause", "play_pause"]


def test_point_right_repeats_while_held():
    e = make()
    fired, _ = feed(e, "point_right", 3.0, 0.0)
    assert set(actions(fired)) == {"seek_forward"}
    assert len(fired) >= 3


def test_point_left_seeks_back():
    e = make()
    fired, _ = feed(e, "point_left", 0.8, 0.0)
    assert actions(fired) == ["seek_back"]


def test_thumbs_no_longer_mapped():
    e = make()
    fired, t = feed(e, "thumb_up", 2.0, 0.0)
    f2, _ = feed(e, "thumb_down", 2.0, t)
    assert fired + f2 == []


def test_pinch_held_still_does_nothing():
    e = make()
    fired, _ = feed(e, "pinch", 3.0, 0.0)
    assert fired == []


def test_pinch_slide_up_and_down_changes_volume():
    e = make()
    f1, t = feed(e, "pinch", 0.5, 0.0, y=0.6)                    # arm
    f2, t = feed(e, "pinch", 1.0, t, y=0.6, dy_per_s=-0.25)      # slide up ~0.24
    assert actions(f1) == []
    assert actions(f2) == ["volume_up"] * 3                      # one step per 0.06
    f3, _ = feed(e, "pinch", 1.0, t, y=0.6 - 0.25 * 19 / 20, dy_per_s=0.2)  # slide down 0.2
    assert set(actions(f3)) == {"volume_down"} and len(f3) >= 2


def test_fast_hand_to_mouth_pinch_is_ignored():
    e = make()
    _, t = feed(e, "pinch", 0.5, 0.0, y=0.8)
    fired, _ = feed(e, "pinch", 0.3, t, y=0.8, dy_per_s=-2.0)    # quick lift
    assert fired == []


def test_rock_toggles_fullscreen_once_per_hold():
    e = make()
    fired, _ = feed(e, "rock", 3.0, 0.0)
    assert actions(fired) == ["fullscreen"]


def test_fist_is_ignored():
    e = make()
    fired, _ = feed(e, "fist", 3.0, 0.0)
    assert fired == []


def test_flickery_noise_does_not_fire():
    e = make()
    labels = ["open_palm", "none", "victory", "fist", "point_right"] * 20
    fired = [e.update(i * DT, lbl) for i, lbl in enumerate(labels)]
    assert not any(fired)


def test_cooldown_between_different_commands():
    e = make()
    f1, t = feed(e, "victory", 0.6, 0.0)
    f2, _ = feed(e, "three", 0.6, t)  # switched quickly: inside the 1 s cooldown
    assert actions(f1) == ["next_subtitle"]
    assert f2 == []


def test_swipe_right_and_left():
    e = make()
    # hold the pointing finger still, then move it right
    f1, t = feed(e, "pointing_up", 0.5, 0.0, x=0.3)
    f2, t = feed(e, "pointing_up", 0.4, t, x=0.3, dx_per_s=0.8)
    assert actions(f1 + f2) == ["next_item"]
    f3, t = feed(e, "none", 1.5, t)
    f4, t = feed(e, "pointing_up", 0.5, t, x=0.7)
    f5, _ = feed(e, "pointing_up", 0.4, t, x=0.7, dx_per_s=-0.8)
    assert actions(f3 + f4 + f5) == ["prev_item"]


def test_slow_drift_is_not_a_swipe():
    e = make()
    fired, _ = feed(e, "pointing_up", 4.0, 0.0, x=0.3, dx_per_s=0.05)
    assert fired == []


def test_pointing_without_moving_does_nothing():
    e = make()
    fired, _ = feed(e, "pointing_up", 3.0, 0.0)
    assert fired == []
