# PyInstaller recipe. Easiest: run packaging/build.ps1 from the gesture_remote folder.
import os

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

datas = collect_data_files("mediapipe") + [
    (os.path.join(ROOT, "src", "gesture_remote", "models", "gesture_recognizer.task"),
     "gesture_remote/models"),
]
binaries = collect_dynamic_libs("mediapipe")

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[os.path.join(ROOT, "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=["mediapipe.tasks.python.vision", "pystray._win32"],
    # Do not exclude matplotlib: mediapipe.tasks.python.vision imports it on load.
    excludes=["pytest"],
)
pyz = PYZ(a.pure)
# console=False: double-clicking opens only the camera window, no black console.
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="GestureRemote", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="GestureRemote")
