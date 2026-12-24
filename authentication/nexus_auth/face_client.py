"""authd's side of nexus-face-auth: a small JSON-lines client over a root-only Unix socket.

If the face service is not running, face unlock is simply not offered; sign-in falls
back to the phone or the password.
"""

from __future__ import annotations

import json
import os
import pwd
import socket
import threading
from typing import Any

from nexus_auth import paths
from nexus_auth.policy import Policy

TIMEOUT = 10.0


def face_socket() -> str:
    return os.environ.get("NEXUS_FACE_SOCKET", str(paths._root() / "run/nexus-face-auth/face.sock"))


class FaceError(Exception):
    pass


class FaceClient:
    def __init__(self, path: str | None = None) -> None:
        self.path = path or face_socket()

    def call(self, op: str, timeout: float = TIMEOUT, **args: Any) -> dict[str, Any]:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(timeout)
                s.connect(self.path)
                s.sendall(json.dumps({"op": op, "args": args}).encode() + b"\n")
                data = s.makefile("rb").readline(1024 * 1024)
        except OSError as exc:
            raise FaceError("face service not running") from exc
        try:
            reply = json.loads(data)
        except ValueError as exc:
            raise FaceError("bad reply from face service") from exc
        if not reply.get("ok"):
            raise FaceError(str(reply.get("error", "face service error")))
        return reply.get("result") or {}

    # ---------------------------------------------------------------- FaceEngine
    def available(self, uid: int) -> bool:
        try:
            return self.samples(uid) > 0
        except FaceError:
            return False

    def samples(self, uid: int) -> int:
        try:
            return int(self.call("samples", timeout=2, uid=uid).get("samples", 0))
        except FaceError:
            return 0

    def attempt(self, uid: int, policy: Policy, stop: threading.Event) -> tuple[bool, str]:
        if stop.is_set():
            return False, "stopped"
        try:
            r = self.call(
                "match",
                timeout=12,
                uid=uid,
                camera=policy.camera,
                threshold=policy.face_threshold,
                frames=policy.face_samples_required,
                seconds=4,
            )
        except FaceError as exc:
            msg = str(exc)
            return False, "no camera" if "camera" in msg else ("face service not running" if "running" in msg else msg)
        return bool(r.get("match")), str(r.get("reason", ""))

    # ---------------------------------------------------------------- owner/admin operations
    def manage(self, caller: Any, op: str, args: dict[str, Any], entry: pwd.struct_passwd) -> Any:
        try:
            if op == "cameras":
                return self.call("cameras")
            if op == "face_enroll":
                return self.call(
                    "enroll",
                    timeout=30,
                    uid=entry.pw_uid,
                    camera=str(args.get("camera", "")),
                    replace=args.get("replace") is True,
                )
            if op == "face_preview":
                return self.call("preview", timeout=15, uid=entry.pw_uid, camera=str(args.get("camera", "")))
            if op == "face_download":
                return self.call("download_models", timeout=600)
            if op == "face_remove":
                return self.call("remove", uid=entry.pw_uid)
            if op == "face_test":
                return self.call(
                    "match",
                    timeout=15,
                    uid=entry.pw_uid,
                    camera=str(args.get("camera", "")),
                    threshold=float(args.get("threshold", 0.42)),
                    frames=1,
                    seconds=5,
                    test=True,
                )
        except FaceError as exc:
            raise ValueError(str(exc)) from None
        raise KeyError("unknown face operation")
