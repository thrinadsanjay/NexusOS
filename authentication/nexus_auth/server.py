"""nexus-authd: JSON-lines protocol on a Unix socket.

Who is calling comes from SO_PEERCRED, never from the request:
- uid 0 (SDDM's PAM stack, the admin helper) is "root";
- the ``nexus-auth`` system user (Phone Key, face and proximity services) is "service";
- anyone else is a "user" and can only see and change their own account. Changes need
  polkit (``org.nexusos.auth.manage-self``: the user's own password); acting on another
  account needs ``org.nexusos.auth.manage-others`` (an administrator).
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import json
import logging
import os
import pwd
import queue
import select
import shutil
import socket
import struct
import subprocess
import threading
from typing import Any

from nexus_auth import paths
from nexus_auth.service import AuthService, Caller, Denied, PamWait

log = logging.getLogger("nexus.authd")
MAX_LINE = 64 * 1024
SD_LISTEN_FDS_START = 3
ACTION_SELF = "org.nexusos.auth.manage-self"
ACTION_OTHERS = "org.nexusos.auth.manage-others"

# op -> (roles allowed, needs polkit for a user caller)
READ_OPS = {"status", "history", "pair_status", "ping", "services", "cameras", "camera_status"}
WRITE_OPS = {
    "set_policy",
    "revoke",
    "rename",
    "pair_start",
    "pair_confirm",
    "pair_cancel",
    "face_enroll",
    "face_remove",
    "face_test",
    "face_download",
    "face_preview",
}
SERVICE_OPS = {
    "register_pc", "phone", "proximity_seen", "proximity_wanted", "camera_register", "camera_claim", "camera_event",
}  # fmt: skip


def peer_creds(conn: socket.socket) -> tuple[int, int, int]:
    data = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    return struct.unpack("3i", data)


def role_for(uid: int) -> str:
    if uid == 0:
        return "root"
    try:
        if pwd.getpwnam("nexus-auth").pw_uid == uid:
            return "service"
    except KeyError:
        pass
    return "user"


def polkit_allows(pid: int, uid: int, action: str) -> bool:
    pkcheck = shutil.which("pkcheck") or "/usr/bin/pkcheck"
    if not os.path.exists(pkcheck):
        return False
    try:
        stat = open(f"/proc/{pid}/stat", encoding="utf-8").read()  # noqa: SIM115
        start = stat.rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return False
    try:
        proc = subprocess.run(  # noqa: S603 — pkcheck path resolved at start; fixed action ids; subject from SO_PEERCRED
            [pkcheck, "--action-id", action, "--process", f"{pid},{start},{uid}", "--allow-user-interaction"],
            capture_output=True,
            timeout=300,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


class Server:
    def __init__(self, service: AuthService, sock: socket.socket, authorize=polkit_allows) -> None:
        self.service = service
        self.sock = sock
        self.authorize = authorize
        self.stopping = threading.Event()

    def serve(self) -> None:
        self.sock.settimeout(1.0)
        while not self.stopping.is_set():
            try:
                conn, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                if self.stopping.is_set():
                    return
                raise
            threading.Thread(target=self.handle, args=(conn,), daemon=True).start()

    # ------------------------------------------------------------------ connection
    def handle(self, conn: socket.socket) -> None:
        with conn:
            try:
                pid, uid, _gid = peer_creds(conn)
            except OSError:
                return
            caller = Caller(uid=uid, pid=pid, role=role_for(uid))
            reader = conn.makefile("rb")
            while True:
                line = reader.readline(MAX_LINE + 1)
                if not line:
                    return
                if len(line) > MAX_LINE:
                    self._send(conn, {"ok": False, "error": "request too large"})
                    return
                try:
                    request = json.loads(line)
                    if not isinstance(request, dict):
                        raise ValueError
                except ValueError:
                    self._send(conn, {"ok": False, "error": "bad request"})
                    return
                op = request.get("op")
                if op == "pam":
                    self._pam(conn, caller, request)
                    return
                if op == "watch":
                    self._watch(conn, caller)
                    return
                self._send(conn, self.dispatch(caller, request))

    def _send(self, conn: socket.socket, message: dict[str, Any]) -> bool:
        try:
            conn.sendall(json.dumps(message, separators=(",", ":")).encode() + b"\n")
            return True
        except OSError:
            return False

    # ------------------------------------------------------------------ request/response ops
    def dispatch(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        op = request.get("op")
        args = request.get("args") or {}
        if not isinstance(args, dict):
            return {"ok": False, "error": "bad arguments"}
        try:
            if op in SERVICE_OPS:
                if caller.role not in ("service", "root"):
                    raise Denied("not allowed")
                return {"ok": True, "result": self._service_op(caller, op, args, request)}
            if op not in READ_OPS | WRITE_OPS:
                return {"ok": False, "error": "unknown operation"}
            target = args.get("uid")
            if target is not None and (isinstance(target, bool) or not isinstance(target, int)):
                raise ValueError("uid must be a number")
            effective_caller = caller
            if target is not None and target != caller.uid and caller.role != "root":
                if not self.authorize(caller.pid, caller.uid, ACTION_OTHERS):
                    raise Denied("an administrator must approve this")
                effective_caller = Caller(uid=caller.uid, pid=caller.pid, role="root")
            elif op in WRITE_OPS and caller.role == "user" and not self.authorize(caller.pid, caller.uid, ACTION_SELF):
                raise Denied("not authorized")
            return {"ok": True, "result": self._user_op(effective_caller, op, args)}
        except Denied as exc:
            return {"ok": False, "error": str(exc), "denied": True}
        except (ValueError, KeyError) as exc:
            return {"ok": False, "error": str(exc).strip("'\"")[:200]}
        except Exception:
            log.exception("operation %s failed", op)
            return {"ok": False, "error": "internal error"}

    def _user_op(self, caller: Caller, op: str, a: dict[str, Any]) -> Any:
        s = self.service
        uid = a.get("uid")
        if op == "ping":
            return {"pong": True, "role": caller.role}
        if op == "status":
            return s.status(caller, uid)
        if op == "history":
            return s.history(caller, uid, int(a.get("limit", 50)))
        if op == "set_policy":
            return s.set_policy(caller, a.get("changes") or {}, uid)
        if op == "revoke":
            return s.revoke(caller, str(a.get("device", "")), uid)
        if op == "rename":
            return s.rename(caller, str(a.get("device", "")), str(a.get("name", "")), uid)
        if op == "pair_start":
            return s.pair_start(caller, *self._phone_key_endpoint())
        if op == "pair_status":
            return s.pair_status(caller, str(a.get("session", "")))
        if op == "pair_confirm":
            return s.pair_confirm(caller, str(a.get("session", "")), a.get("accept") is True)
        if op == "pair_cancel":
            return s.pair_cancel(caller, str(a.get("session", "")))
        if op == "services":
            return service_health()
        if op == "camera_status":
            return s.camera_status()
        return s.face_manage(caller, op, a, uid)

    def _phone_key_endpoint(self) -> tuple[list[str], int]:
        """Addresses the phone can reach: this computer's private IPv4 addresses."""
        from nexus_auth.netinfo import private_addresses

        return private_addresses(), int(os.environ.get("NEXUS_PHONE_KEY_PORT", "47820"))

    def _service_op(self, caller: Caller, op: str, a: dict[str, Any], request: dict[str, Any]) -> Any:
        s = self.service
        if op == "register_pc":
            s.register_pc(caller, str(a.get("pc_id", "")))
            return {"pc_name": s.pc_name}
        if op == "proximity_wanted":
            return {"wanted": s.proximity_wanted()}
        if op == "camera_register":
            s.camera_register(caller, a.get("port"))
            return {}
        if op == "camera_claim":
            return s.camera_claim(caller, str(a.get("token", "")))
        if op == "camera_event":
            return s.camera_event(caller, str(a.get("device", "")), a.get("streaming") is True)
        if op == "proximity_seen":
            return {"device": s.proximity_seen(caller, str(a.get("token", "")), a.get("rssi"))}
        # op == "phone": an HTTPS request relayed by nexus-phone-key
        method = str(a.get("method", "")).upper()
        path = str(a.get("path", ""))
        headers = {str(k).lower(): str(v) for k, v in (a.get("headers") or {}).items()}
        body = base64.b64decode(str(a.get("body", "")) or b"")
        if len(body) > 16 * 1024:
            raise ValueError("request too large")
        data = json.loads(body or b"{}")
        if not isinstance(data, dict):
            raise ValueError("bad body")
        if (method, path) == ("POST", "/v1/pair"):
            return s.phone_pair(caller, data, str(a.get("address", "")))
        if (method, path) == ("POST", "/v1/pair/status"):
            return s.phone_pair_status(caller, data)
        device = s.authenticate_request(headers, method, path, body)
        if (method, path) == ("GET", "/v1/status"):
            return s.phone_status(device)
        if (method, path) == ("POST", "/v1/unlock"):
            return s.phone_unlock_request(device)
        if (method, path) == ("POST", "/v1/approve"):
            return s.phone_approve(device, str(data.get("challenge", "")), str(data.get("signature", "")))
        if (method, path) == ("POST", "/v1/deny"):
            return s.phone_deny(device, str(data.get("challenge", "")))
        if (method, path) == ("POST", "/v1/camera/start"):
            return s.camera_start(device)
        raise KeyError("not found")

    # ------------------------------------------------------------------ streaming ops
    def _pam(self, conn: socket.socket, caller: Caller, request: dict[str, Any]) -> None:
        try:
            begun = self.service.pam_begin(caller, str(request.get("user", "")), str(request.get("service", "")))
        except Denied as exc:
            self._send(conn, {"result": "unavailable", "reason": str(exc)})
            return
        except Exception:
            log.exception("pam_begin failed")
            self._send(conn, {"result": "unavailable", "reason": "internal error"})
            return
        if not isinstance(begun, PamWait):
            self._send(conn, begun)
            return
        wait = begun
        gone = threading.Event()

        def watch_peer() -> None:
            # The PAM module closes the socket when the greeter cancels: stop the wait then.
            while not wait.done.is_set():
                ready, _, _ = select.select([conn], [], [], 0.5)
                if ready:
                    try:
                        if not conn.recv(1, socket.MSG_PEEK):
                            gone.set()
                            self.service.pam_cancel(wait)
                            return
                    except OSError:
                        gone.set()
                        self.service.pam_cancel(wait)
                        return

        threading.Thread(target=watch_peer, daemon=True).start()
        for message in self.service.pam_wait(wait):
            if not self._send(conn, {"info": str(message)[:200]}):
                self.service.pam_cancel(wait)
                return
        if not gone.is_set():
            # Only "no method set up" maps to unavailable (kscreenlocker then stops asking for the
            # rest of this lock); a timeout is a plain failure so the next wake starts a new wait.
            result = wait.result if wait.result in ("success", "denied") else "failed"
            self._send(conn, {"result": result, "method": wait.method})

    def _watch(self, conn: socket.socket, caller: Caller) -> None:
        q = self.service.watch(caller)
        try:
            self._send(conn, {"event": "hello"})
            while True:
                try:
                    event = q.get(timeout=30)
                except queue.Empty:
                    event = {"event": "ping"}
                if not self._send(conn, event):
                    return
        finally:
            self.service.unwatch(caller, q)


def service_health() -> list[dict[str, Any]]:
    """Health of the services, for the Security & Authentication page."""
    out = []
    for unit in (
        "nexus-authd.service",
        "nexus-phone-key.service",
        "nexus-face-auth.service",
        "nexus-proximity.service",
        "nexus-phone-camera.service",
    ):
        state = {"unit": unit, "active": "unknown", "sub": "", "result": ""}
        try:
            props = subprocess.run(  # noqa: S603 — systemctl show for fixed unit names
                [
                    "/usr/bin/systemctl",
                    "show",
                    unit,
                    "-p",
                    "ActiveState",
                    "-p",
                    "SubState",
                    "-p",
                    "Result",
                    "-p",
                    "StatusText",
                ],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            ).stdout
            for line in props.splitlines():
                key, _, value = line.partition("=")
                state[
                    {"ActiveState": "active", "SubState": "sub", "Result": "result", "StatusText": "status"}.get(
                        key, key
                    )
                ] = value
        except (OSError, subprocess.TimeoutExpired):
            pass
        out.append(state)
    return out


def listening_socket(path: str) -> socket.socket:
    if os.environ.get("LISTEN_PID") == str(os.getpid()) and int(os.environ.get("LISTEN_FDS", "0")) >= 1:
        return socket.socket(fileno=SD_LISTEN_FDS_START)
    with contextlib.suppress(FileNotFoundError):
        os.unlink(path)
    os.makedirs(os.path.dirname(path), mode=0o755, exist_ok=True)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.bind(path)
    os.chmod(path, 0o666)  # noqa: S103 — anyone may connect; every op checks SO_PEERCRED
    sock.listen(64)
    return sock


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexus-authd", description=__doc__)
    parser.add_argument("--socket", default=str(paths.socket_path()))
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format="%(name)s: %(message)s")
    from nexus_auth.face_client import FaceClient

    service = AuthService(face=FaceClient())
    server = Server(service, listening_socket(args.socket))
    _notify_ready()
    server.serve()
    return 0


def _notify_ready() -> None:
    target = os.environ.get("NOTIFY_SOCKET")
    if not target:
        return
    addr = "\0" + target[1:] if target.startswith("@") else target
    with contextlib.suppress(OSError), socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
        s.sendto(b"READY=1\nSTATUS=ready", addr)


if __name__ == "__main__":
    raise SystemExit(main())
