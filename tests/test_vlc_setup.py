from gesture_remote.vlc_setup import enable_http, is_configured


def test_is_configured_detects_first_run(tmp_path):
    rc = tmp_path / "vlcrc"
    rc.write_text(SAMPLE, encoding="utf-8")
    assert not is_configured("pw", path=rc)
    enable_http("pw", path=rc)
    assert is_configured("pw", path=rc)
    assert not is_configured("other-password", path=rc)
    assert not is_configured("pw", path=tmp_path / "missing")

SAMPLE = """\
[lua] # Lua interface
#http-password=
#http-src=

[core] # core program
#http-host=
#http-port=8080
#extraintf=
#key-play-pause=Space
"""


def test_enable_http_edits_commented_keys(tmp_path):
    rc = tmp_path / "vlcrc"
    rc.write_text(SAMPLE, encoding="utf-8")
    backup = enable_http("s3cret", path=rc)
    out = rc.read_text(encoding="utf-8")
    assert "http-password=s3cret\n" in out
    assert "extraintf=http\n" in out
    assert "http-host=127.0.0.1\n" in out
    assert "http-port=8080\n" in out
    assert "#key-play-pause=Space" in out  # untouched
    assert backup.read_text(encoding="utf-8") == SAMPLE


def test_enable_http_keeps_existing_interfaces(tmp_path):
    rc = tmp_path / "vlcrc"
    rc.write_text(SAMPLE.replace("#extraintf=", "extraintf=rc"), encoding="utf-8")
    enable_http("x", path=rc)
    assert "extraintf=rc:http\n" in rc.read_text(encoding="utf-8")
    enable_http("x", path=rc)  # running twice does not duplicate
    assert "extraintf=rc:http\n" in rc.read_text(encoding="utf-8")
