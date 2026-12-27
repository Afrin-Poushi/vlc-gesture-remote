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


def test_new_default_not_added_if_user_already_uses_that_action(tmp_path):
    p = tmp_path / "config.json"
    mapping = {k: v for k, v in DEFAULT_MAPPING.items() if k != "rock"}
    mapping["three"] = "fullscreen"
    p.write_text(json.dumps({"mapping": mapping, "mapping_version": 2}))
    s = load_settings(p)
    assert "rock" not in s.mapping
