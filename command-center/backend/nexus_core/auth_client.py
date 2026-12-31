"""Client for nexus-authd (NexusOS sign-in methods), used by the Users & Sign-in page.

authd identifies the caller from the socket (SO_PEERCRED): the Command Center, running as the
user, can only read and change that user's own methods; changes trigger a polkit password
prompt, and other accounts need an administrator. Nothing here runs as root.
"""

from __future__ import annotations

import json
import os
import socket
from pathlib import Path
from typing import Any

from nexus_core.errors import NexusError

SOCKET = os.environ.get("NEXUS_AUTHD_SOCKET", "/run/nexus-auth/authd.sock")
PAM_MARKER = "# BEGIN nexus-auth:"
PAM_FILES = {"sddm": Path("/etc/pam.d/sddm"), "kde-fingerprint": Path("/etc/pam.d/kde-fingerprint")}
UNITS = (
    "nexus-authd.service",
    "nexus-phone-key.service",
    "nexus-face-auth.service",
    "nexus-proximity.service",
    "nexus-phone-camera.service",
)
PHONE_KEY_PORT = 47820
PHONE_CAMERA_PORT = 47821


def installed() -> bool:
    return Path("/usr/libexec/nexus-auth/nexus-authd").exists() or Path(SOCKET).exists()


def call(op: str, args: dict[str, Any] | None = None, timeout: float = 330) -> Any:
    """One request; *timeout* covers a polkit password prompt shown by authd."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(SOCKET)
            s.sendall(json.dumps({"op": op, "args": args or {}}).encode() + b"\n")
            line = s.makefile("rb").readline(4 * 1024 * 1024)
    except FileNotFoundError:
        raise NexusError("the sign-in service is not running", hint="sudo systemctl start nexus-authd") from None
    except OSError as exc:
        raise NexusError("the sign-in service did not answer", hint=str(exc)) from None
    try:
        reply = json.loads(line)
    except ValueError:
        raise NexusError("unexpected answer from the sign-in service") from None
    if not reply.get("ok"):
        raise NexusError(str(reply.get("error") or "the sign-in service refused"))
    return reply.get("result")


def pam_state() -> dict[str, bool]:
    """Whether the NexusOS line is in each PAM stack (the files are world-readable)."""
    out = {}
    for name, path in PAM_FILES.items():
        try:
            out[name] = PAM_MARKER in path.read_text(encoding="utf-8")
        except OSError:
            out[name] = False
    return out


def qr_matrix(text: str) -> list[str]:
    """QR code rows as strings of 0/1 (python3-segno, pure Python)."""
    try:
        import segno
    except ImportError:
        raise NexusError("QR codes need python3-segno", hint="sudo apt install python3-segno") from None
    code = segno.make(text, error="m", micro=False)
    return ["".join("1" if cell else "0" for cell in row) for row in code.matrix]
