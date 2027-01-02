from gesture_remote.config import DEFAULT_MAPPING, DEFAULT_REPEATABLE
from gesture_remote.engine import EngineConfig, Feedback, GestureEngine

FPS = 20
DT = 1 / FPS


HOLD = EngineConfig().hold_s
CONFIRM = EngineConfig().confirm_s


def make(**cfg):
    return GestureEngine(DEFAULT_MAPPING, set(DEFAULT_REPEATABLE), EngineConfig(**cfg))


def make_legacy():
    """The pre-countdown behaviour: fire as soon as the 0.5 s hold is met."""
    return make(confirm_s=0, hold_s=0.5)


def feed(engine, label, seconds, t0, x=0.5, dx_per_s=0.0, y=0.5, dy_per_s=0.0, log=None):
    """Feed ``seconds`` of frames; ``log`` (a list) collects
    (t, action, feedback, just_cancelled) for every frame."""
    fired = []
    t = t0
    n = int(round(seconds * FPS))
    for i in range(n):
        a = engine.update(t, label, x + dx_per_s * i * DT, y + dy_per_s * i * DT)
        if a:
            fired.append((round(t, 2), a))
        if log is not None:
            log.append((round(t, 2), a, engine.feedback, engine.just_cancelled))
        t += DT
    return fired, t


def actions(fired):
    return [a for _, a in fired]


def test_open_palm_fires_once_after_hold():
    e = make_legacy()
    fired, _ = feed(e, "open_palm", 3.0, 0.0)
    assert actions(fired) == ["play_pause"]
    assert 0.35 <= fired[0][0] <= 0.7


def test_open_palm_fires_once_after_hold_and_countdown():
    e = make()
    log = []
    fired, _ = feed(e, "open_palm", 3.0, 0.0, log=log)
    assert actions(fired) == ["play_pause"]
    assert HOLD + CONFIRM - 0.1 <= fired[0][0] <= HOLD + CONFIRM + 0.1
    # nothing fired before hold + countdown
    assert all(a is None for t, a, _, _ in log if t < HOLD + CONFIRM - 0.1)


def test_brief_flash_does_not_fire():
    e = make()
    fired, t = feed(e, "none", 1.0, 0.0)
    f2, t = feed(e, "open_palm", 0.25, t)
    f3, _ = feed(e, "none", 1.0, t)
    assert fired + f2 + f3 == []


def test_palm_must_be_released_before_toggling_again():
    e = make()
    f1, t = feed(e, "open_palm", 1.5, 0.0)
    f2, t = feed(e, "none", 1.0, t)
    f3, _ = feed(e, "open_palm", 1.5, t)
    assert actions(f1 + f2 + f3) == ["play_pause", "play_pause"]


def test_resting_palm_does_not_restart_countdown():
    # A palm that already fired is latched: no new countdown while it stays up.
    e = make()
    log = []
    fired, _ = feed(e, "open_palm", 4.0, 0.0, log=log)
    assert actions(fired) == ["play_pause"]
    after = [fb.kind for t, _, fb, _ in log if t > fired[0][0]]
    assert after and set(after) == {"idle"}


def test_point_right_repeats_while_held():
    e = make()
    fired, _ = feed(e, "point_right", 3.5, 0.0)
    assert set(actions(fired)) == {"seek_forward"}
    assert len(fired) >= 3


def test_point_left_seeks_back():
    e = make()
    fired, _ = feed(e, "point_left", 1.2, 0.0)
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


def test_slow_camera_still_fires():
    # Review finding: at <= 6.5 fps the 0.3 s window never held 3 frames.
    for fps in (5, 6, 6.5, 8):
        e = make()
        dt, t, fired = 1 / fps, 0.0, []
        while t < 3.0:
            a = e.update(t, "open_palm")
            if a:
                fired.append(a)
            t += dt
        assert fired == ["play_pause"], fps


def test_flickery_detection_during_countdown_cancels():
    # Review finding: "none, none, palm" repeating must not sneak through.
    e = make()
    fired, t = feed(e, "open_palm", 0.4, 0.0)   # recognised, countdown starts
    assert fired == [] and e.feedback.kind == "pending"
    cancelled = []
    for i in range(30):
        lbl = "open_palm" if i % 3 == 2 else "none"
        if e.update(t, lbl):
            fired.append(lbl)
        if e.just_cancelled:
            cancelled.append(e.just_cancelled)
        t += DT
    assert fired == [] and cancelled == ["play_pause"]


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
    f1, t = feed(e, "victory", 1.2, 0.0)
    f2, _ = feed(e, "three", 0.6, t)  # switched quickly: inside the 1 s cooldown
    assert actions(f1) == ["next_subtitle"]
    assert f2 == []


def test_cooldown_between_different_commands_legacy():
    e = make_legacy()
    f1, t = feed(e, "victory", 0.6, 0.0)
    f2, _ = feed(e, "three", 0.6, t)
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


# --------------------------------------------------------- confirmation countdown
def kinds(log):
    return [fb.kind for _, _, fb, _ in log]


def cancelled(log):
    return [c for _, _, _, c in log if c]


def test_palm_that_leaves_mid_countdown_is_cancelled():
    e = make()
    log = []
    f1, t = feed(e, "open_palm", 0.6, 0.0, log=log)
    assert "pending" in kinds(log)
    f2, _ = feed(e, "none", 1.5, t, log=log)
    assert f1 + f2 == []
    assert cancelled(log) == ["play_pause"]  # reported exactly once
    assert e.feedback.kind == "idle" and e.just_cancelled is None


def test_single_flicker_frame_does_not_cancel():
    e = make()
    log = []
    f1, t = feed(e, "open_palm", 0.5, 0.0, log=log)
    f2, t = feed(e, "none", DT, t, log=log)          # one dropped frame
    f3, _ = feed(e, "open_palm", 1.5, t, log=log)
    assert actions(f1 + f2 + f3) == ["play_pause"]
    assert cancelled(log) == []


def test_pending_feedback_progress_rises_to_one():
    e = make()
    log = []
    fired, _ = feed(e, "open_palm", 1.5, 0.0, log=log)
    pending = [fb for _, _, fb, _ in log if fb.kind == "pending"]
    assert pending and all(fb.label == "open_palm" and fb.action == "play_pause" for fb in pending)
    progress = [fb.progress for fb in pending]
    assert progress == sorted(progress)
    assert progress[0] <= 0.1 and progress[-1] >= 0.9
    assert all(0.0 <= p <= 1.0 for p in progress)
    assert e.feedback.kind == "idle"  # fired, countdown over
    assert actions(fired) == ["play_pause"]


def test_seek_first_fire_after_countdown_then_repeats_without_one():
    e = make()
    log = []
    fired, _ = feed(e, "point_right", 3.5, 0.0, log=log)
    times = [t for t, _ in fired]
    assert set(actions(fired)) == {"seek_forward"} and len(times) >= 3
    assert HOLD + CONFIRM - 0.1 <= times[0] <= HOLD + CONFIRM + 0.1
    repeat_s = e.cfg.repeat_s
    for a, b in zip(times, times[1:]):
        assert repeat_s - 0.01 <= b - a <= repeat_s + DT + 0.01
    assert all(fb.kind != "pending" for t, _, fb, _ in log if t >= times[0])


def test_pinch_slider_ignores_countdown_and_reports_armed():
    e = make()
    log = []
    f1, t = feed(e, "pinch", 0.5, 0.0, y=0.6, log=log)
    f2, _ = feed(e, "pinch", 1.0, t, y=0.6, dy_per_s=-0.25, log=log)
    assert actions(f1 + f2) == ["volume_up"] * 3
    assert "pending" not in kinds(log)
    assert kinds(log)[-1] == "slider_armed"
    assert e.feedback == Feedback("slider_armed", "pinch")


def test_swipe_ignores_countdown_and_reports_armed():
    e = make()
    log = []
    f1, t = feed(e, "pointing_up", 0.5, 0.0, x=0.3, log=log)
    assert f1 == [] and kinds(log)[-1] == "swipe_armed"
    assert e.feedback.label == "pointing_up"
    f2, t = feed(e, "pointing_up", 0.4, t, x=0.3, dx_per_s=0.8, log=log)
    assert actions(f2) == ["next_item"]
    assert "pending" not in kinds(log)
    assert e.feedback.kind == "idle"  # swipe done: no longer armed


def test_motion_pose_cancels_static_countdown():
    e = make()
    log = []
    f1, t = feed(e, "open_palm", 0.5, 0.0, log=log)
    f2, _ = feed(e, "pointing_up", 1.5, t, log=log)
    assert f1 + f2 == []
    assert cancelled(log) == ["play_pause"]


def test_switching_pose_mid_countdown_cancels_first():
    e = make()
    log = []
    f1, t = feed(e, "open_palm", 0.5, 0.0, log=log)
    f2, _ = feed(e, "victory", 2.0, t, log=log)
    assert actions(f1 + f2) == ["next_subtitle"]
    assert cancelled(log) == ["play_pause"]
    # victory needs its own full hold and countdown after the switch
    assert f2[0][0] >= 0.5 + HOLD + CONFIRM - 0.05
    victory_pending = [tt for tt, _, fb, _ in log if fb.kind == "pending" and fb.label == "victory"]
    assert victory_pending and victory_pending[0] >= 0.5 + e.cfg.cancel_s


def test_second_countdown_waits_for_cooldown():
    e = make()
    log = []
    f1, t = feed(e, "victory", 1.2, 0.0, log=log)
    f2, _ = feed(e, "three", 3.0, t, log=log)
    assert actions(f1) == ["next_subtitle"] and actions(f2) == ["next_audio"]
    first = f1[0][0]
    three_pending = [tt for tt, _, fb, _ in log if fb.kind == "pending" and fb.label == "three"]
    assert three_pending[0] >= first + e.cfg.cooldown_s - 0.01
    assert f2[0][0] >= first + e.cfg.cooldown_s + CONFIRM - 0.01


def test_confirm_zero_reproduces_old_behaviour():
    e = make_legacy()
    log = []
    f1, t = feed(e, "open_palm", 1.0, 0.0, log=log)
    f2, t = feed(e, "none", 1.0, t, log=log)
    f3, t = feed(e, "point_left", 0.8, t, log=log)
    assert actions(f1 + f2 + f3) == ["play_pause", "seek_back"]
    assert 0.35 <= f1[0][0] <= 0.7
    assert "pending" not in kinds(log) and cancelled(log) == []


def test_reset_clears_pending():
    e = make()
    _, t = feed(e, "open_palm", 0.5, 0.0)
    assert e.feedback.kind == "pending"
    e.reset()
    assert e.feedback.kind == "idle" and e.just_cancelled is None
    fired, _ = feed(e, "open_palm", 0.3, t)
    assert fired == []
