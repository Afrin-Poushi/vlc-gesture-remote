import json

from gesture_remote.config import DEFAULT_MAPPING, MAPPING_VERSION, load_settings


def test_v1_thumbs_config_is_replaced(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"vlc_password": "pw", "mapping": {"thumb_up": "seek_forward"}}))
    s = load_settings(p)
    assert s.mapping == DEFAULT_MAPPING and s.vlc_password == "pw"
    assert json.loads(p.read_text())["mapping_version"] == MAPPING_VERSION


def test_v2_config_keeps_user_edits_and_gains_fullscreen(tmp_path):
    p = tmp_path / "config.json"
    mapping = {k: v for k, v in DEFAULT_MAPPING.items() if k != "rock"}
    mapping["victory"] = "mute"  # a user customisation
    p.write_text(json.dumps({"mapping": mapping, "mapping_version": 2}))
    s = load_settings(p)
    assert s.mapping["victory"] == "mute"
    assert s.mapping["rock"] == "fullscreen"


def test_old_default_hold_moves_to_new_default_but_custom_hold_is_kept(tmp_path):
    from gesture_remote.engine import EngineConfig
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"mapping_version": MAPPING_VERSION, "engine": {"hold_s": 0.5}}))
    s = load_settings(p)
    assert s.engine["hold_s"] == EngineConfig().hold_s
    assert "confirm_s" in s.engine            # new knob merged in
    q = tmp_path / "custom.json"
    q.write_text(json.dumps({"mapping_version": MAPPING_VERSION, "engine": {"hold_s": 0.9}}))
    assert load_settings(q).engine["hold_s"] == 0.9
    # already migrated: not touched again
    again = json.loads(p.read_text())
    again["engine"]["hold_s"] = 0.5
    p.write_text(json.dumps(again))
    assert load_settings(p).engine["hold_s"] == 0.5


def test_overlay_settings_default_on(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"mapping_version": MAPPING_VERSION}))
    s = load_settings(p)
    assert s.overlay is True and s.overlay_position == "top-right"


def test_new_default_not_added_if_user_already_uses_that_action(tmp_path):
    p = tmp_path / "config.json"
    mapping = {k: v for k, v in DEFAULT_MAPPING.items() if k != "rock"}
    mapping["three"] = "fullscreen"
    p.write_text(json.dumps({"mapping": mapping, "mapping_version": 2}))
    s = load_settings(p)
    assert "rock" not in s.mapping
