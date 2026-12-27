"""Command line entry point: ``gesture-remote`` or ``python -m gesture_remote``."""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .config import config_path, load_settings


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="gesture-remote",
                                description="Control VLC with webcam hand gestures.")
    p.add_argument("--setup-vlc", action="store_true",
                   help="turn on VLC's Web interface (edits VLC's settings; close VLC first)")
    p.add_argument("--test-vlc", action="store_true",
                   help="check that VLC answers, then exit")
    p.add_argument("--auto", action="store_true",
                   help="watch mode: stay in the system tray with the camera off, and turn the "
                        "camera on automatically while VLC has a video open")
    p.add_argument("--show", action="store_true",
                   help="with --auto: show the camera window when the camera turns on")
    p.add_argument("--autostart", choices=["on", "off"],
                   help="start watch mode when you log in to Windows (on) or stop doing so (off)")
    p.add_argument("--camera", type=int, help="camera index (default from config, usually 0)")
    p.add_argument("--no-preview", action="store_true", help="run without the camera window")
    p.add_argument("--config", action="store_true", help="print the config file location and exit")
    p.add_argument("--version", action="version", version=__version__)
    args = p.parse_args(argv)

    settings = load_settings()

    if args.config:
        print(config_path())
        return 0

    if args.setup_vlc:
        from .vlc_setup import enable_http, vlcrc_path
        backup = enable_http(settings.vlc_password, settings.vlc_port, settings.vlc_host)
        print(f"VLC Web interface enabled in {vlcrc_path()}")
        print(f"Backup of the previous VLC settings: {backup}")
        print("Start (or restart) VLC, then run gesture-remote.")
        return 0

    if args.test_vlc:
        from .vlc_client import VlcClient, VlcError
        c = VlcClient(settings.vlc_host, settings.vlc_port, settings.vlc_password)
        try:
            st = c.status()
        except VlcError as e:
            print(f"Not OK: {e}")
            print("Run 'gesture-remote --setup-vlc' with VLC closed, then start VLC.")
            return 1
        print(f"OK: VLC {st.get('version', '?')} is answering, state = {st.get('state')}")
        return 0

    if args.autostart:
        from . import autostart
        if args.autostart == "on":
            autostart.enable()
            print(f"Gesture Remote will start with Windows ({autostart.shortcut_path()})")
        else:
            autostart.disable()
            print("Gesture Remote will no longer start with Windows")
        return 0

    if args.camera is not None:
        settings.camera_index = args.camera
    if args.no_preview:
        settings.show_preview = False

    if args.auto:
        from .app import run_auto
        return run_auto(settings, show_preview=args.show)
    from .app import run
    return run(settings)


if __name__ == "__main__":
    sys.exit(main())
