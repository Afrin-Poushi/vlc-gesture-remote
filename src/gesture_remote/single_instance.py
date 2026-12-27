"""Make sure only one Gesture Remote owns the camera.

The first instance listens on a fixed localhost port. A second launch (for
example the desktop shortcut while the background copy is running) sends
"show" to it, so the running copy opens its camera window, and then exits.
"""

from __future__ import annotations

import socket
import threading
from typing import Callable

PORT = 48231  # localhost only


class InstanceLock:
    def __init__(self, on_message: Callable[[str], None]):
        self._on_message = on_message
        self._sock: socket.socket | None = None

    def acquire(self) -> bool:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind(("127.0.0.1", PORT))
        except OSError:
            s.close()
            return False
        s.listen(4)
        self._sock = s
        threading.Thread(target=self._serve, daemon=True).start()
        return True

    def _serve(self) -> None:
        while self._sock is not None:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            with conn:
                conn.settimeout(2)
                try:
                    msg = conn.recv(64).decode("ascii", "ignore").strip()
                except OSError:
                    continue
            if msg:
                self._on_message(msg)

    def release(self) -> None:
        if self._sock is not None:
            s, self._sock = self._sock, None
            s.close()


def notify_running(message: str = "show") -> bool:
    """Send a message to the running instance. True if one answered."""
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=2) as c:
            c.sendall(message.encode("ascii"))
        return True
    except OSError:
        return False
