"""nexus-auth-agent: a small per-user helper that runs inside the Plasma session.

It listens to nexus-authd for events about *this* user only (authd filters by the socket's
peer uid) and turns them into harmless session actions:

- ``near``  (Bluetooth proximity saw your phone): wake the display;
- ``wake``  (you approved a remote unlock on your phone): wake the lock screen so its PAM
  stack runs and consumes the one-time grant.

It never unlocks anything itself and has no privileges.
"""

from __future__ import annotations

import json
import logging
import shutil
import socket
import subprocess
import time

from nexus_auth import paths

log = logging.getLogger("nexus.auth-agent")


def wake_screen() -> bool:
    """Ask the session's screen saver (kscreenlocker) to treat this as user activity."""
    tool = shutil.which("busctl") or "/usr/bin/busctl"
    try:
        r = subprocess.run(  # noqa: S603 — fixed D-Bus call on the user's own session bus
            [tool, "--user", "call", "org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver",
             "SimulateUserActivity"],
            capture_output=True, timeout=5, check=False,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def handle(event: dict) -> str | None:
    kind = event.get("event")
    if kind in ("near", "wake"):
        wake_screen()
        return kind
    return None


def run(path: str | None = None, once: bool = False) -> None:
    path = path or str(paths.socket_path())
    delay = 2.0
    while True:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.connect(path)
                s.sendall(b'{"op":"watch"}\n')
                delay = 2.0
                for line in s.makefile("rb"):
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(event, dict) and handle(event):
                        log.info("handled %s", event.get("event"))
        except OSError:
            pass
        if once:
            return
        time.sleep(delay)
        delay = min(delay * 2, 60.0)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
