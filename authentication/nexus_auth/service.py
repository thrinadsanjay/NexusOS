"""The authentication service behind nexus-authd: policy, devices, PAM waits, phone approvals.

Everything that decides is here and runs as root. Callers are identified by the socket's
peer credentials (see server.py); this module only receives a resolved ``Caller``.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import logging
import pwd
import queue
import secrets
import socket
import struct
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from nexus_auth import keys, paths, storage
from nexus_auth.audit import AuditLog
from nexus_auth.challenges import ChallengeBook, VerifyError
from nexus_auth.devices import Device, DeviceRegistry
from nexus_auth.pairing import Pairings, proof
from nexus_auth.policy import Enrollment, Policy, effective
from nexus_auth.ratelimit import RateLimiter

log = logging.getLogger("nexus.authd")

LOCK_WAIT = 60.0  # lock screen: a wait ends after this, the greeter starts a new one on activity
LOGIN_WAIT = 30.0  # sign-in screen: empty password -> wait this long for face or phone
REMOTE_GRANT_TTL = 30.0
PROXIMITY_FRESH = 20.0
PROXIMITY_WINDOW = 30  # seconds per rotating BLE identifier
# 12 bytes: a 128-bit service UUID plus the token must fit a 31-byte legacy BLE scan response.
PROXIMITY_TOKEN_BYTES = 12
REQUEST_SKEW = 90.0
PAM_SERVICES = {"sddm": "login", "kde-fingerprint": "lock", "nexus-auth-test": "lock"}
SERVICE_USER = "nexus-auth"


class FaceEngine(Protocol):
    def available(self, uid: int) -> bool: ...
    def samples(self, uid: int) -> int: ...
    def attempt(self, uid: int, policy: Policy, stop: threading.Event) -> tuple[bool, str]: ...


class NoFace:
    """Used until the face service is reachable: face is simply not offered."""

    def available(self, uid: int) -> bool:
        return False

    def samples(self, uid: int) -> int:
        return 0

    def attempt(self, uid: int, policy: Policy, stop: threading.Event) -> tuple[bool, str]:
        return False, "face service not running"


@dataclass(frozen=True)
class Caller:
    uid: int
    pid: int
    role: str  # "root" | "service" | "user"

    @property
    def privileged(self) -> bool:
        return self.role == "root"


class Denied(Exception):
    pass


@dataclass
class PamWait:
    id: str
    uid: int
    user: str
    service: str
    session: str
    started: float
    deadline: float
    done: threading.Event = field(default_factory=threading.Event)
    stop: threading.Event = field(default_factory=threading.Event)
    result: str = ""
    method: str = ""
    device: str = ""
    reason: str = ""
    messages: queue.Queue = field(default_factory=queue.Queue)
    challenges: dict[str, str] = field(default_factory=dict)  # challenge id -> device id

    def finish(self, result: str, method: str = "", device: str = "", reason: str = "") -> bool:
        if self.done.is_set():
            return False
        self.result, self.method, self.device, self.reason = result, method, device, reason
        self.done.set()
        self.stop.set()
        return True


def account(user: str | None = None, uid: int | None = None) -> pwd.struct_passwd:
    try:
        entry = pwd.getpwnam(user) if user is not None else pwd.getpwuid(int(uid))  # type: ignore[arg-type]
    except (KeyError, TypeError, ValueError):
        raise Denied("no such account") from None
    return entry


def human_account(entry: pwd.struct_passwd) -> bool:
    return entry.pw_uid == 0 or 1000 <= entry.pw_uid < 60000


CAMERA_TOKEN_TTL = 30  # seconds a phone has to open the camera stream
CAMERA_ALIVE = 90  # the camera service re-registers every 30 s


class AuthService:
    def __init__(
        self, state: Path | None = None, audit: AuditLog | None = None, face: FaceEngine | None = None, clock=time.time
    ) -> None:
        self.state = storage.ensure_dir(state or paths.state_dir())
        self.clock = clock
        self.sealer = storage.Sealer(self.state)
        self.devices = DeviceRegistry(self.state)
        self.challenges = ChallengeBook(clock)
        self.pairings = Pairings(clock)
        self.audit = audit or AuditLog(paths.audit_path())
        self.face: FaceEngine = face or NoFace()
        self.lock = threading.RLock()
        self.waits: dict[str, PamWait] = {}
        self.grants: dict[int, tuple[str, float]] = {}  # uid -> (device id, expiry) for remote unlock
        self.near: dict[str, tuple[float, int]] = {}  # device id -> (seen at, rssi)
        self.pc_id = ""
        self.pc_name = socket.gethostname()
        self.watchers: dict[int, list[queue.Queue]] = {}
        self.pam_limit = RateLimiter(limit=8, window=300, lockout=300)
        self.approve_limit = RateLimiter(limit=10, window=60, lockout=120)
        self.pair_limit = RateLimiter(limit=5, window=300, lockout=600)
        self.request_nonces: dict[str, float] = {}
        self.is_locked = _logind_locked
        # phone camera (nexus-phone-camera): its port while it runs, one-time tokens, the stream
        self.camera_port = 0
        self.camera_seen = 0.0
        self.camera_tokens: dict[str, tuple[str, float]] = {}  # sha256(token) -> (device id, expiry)
        self.camera_stream: dict[str, Any] | None = None
        self.camera_limit = RateLimiter(limit=10, window=60, lockout=60)

    # ------------------------------------------------------------------ policy
    def _policy_path(self, uid: int) -> Path:
        return self.state / "users" / str(int(uid)) / "policy.json"

    def policy(self, uid: int) -> Policy:
        try:
            return Policy.from_dict(storage.read_json(self._policy_path(uid), {}))
        except ValueError:
            log.warning("policy for uid %s was invalid; using defaults", uid)
            return Policy()

    def enrollment(self, uid: int) -> Enrollment:
        active = self.devices.for_user(uid, include_revoked=False)
        return Enrollment(
            face_samples=self.face.samples(uid),
            phones=len(active),
            proximity_phones=len([d for d in active if d.proximity_sealed]),
        )

    def _target(self, caller: Caller, uid: int | None) -> pwd.struct_passwd:
        """Callers act on their own account; root (the admin agent) may act on any human account."""
        entry = account(uid=caller.uid if uid is None else uid)
        if not human_account(entry):
            raise Denied("not a user account")
        if entry.pw_uid != caller.uid and not caller.privileged:
            raise Denied("you can only manage your own sign-in methods")
        return entry

    def set_policy(self, caller: Caller, changes: dict[str, Any], uid: int | None = None) -> dict[str, Any]:
        entry = self._target(caller, uid)
        if not isinstance(changes, dict) or not changes:
            raise ValueError("nothing to change")
        old = self.policy(entry.pw_uid)
        new = old.update(changes)
        enrolled = self.enrollment(entry.pw_uid)
        if new.face and not old.face and enrolled.face_samples == 0:
            raise ValueError("enroll your face before turning face unlock on")
        if new.proximity and not old.proximity and enrolled.proximity_phones == 0:
            raise ValueError("pair a phone with Bluetooth proximity first")
        if new.remote_unlock and not old.remote_unlock and enrolled.phones == 0:
            raise ValueError("pair a phone before turning remote unlock on")
        storage.ensure_dir(self._policy_path(entry.pw_uid).parent)
        storage.write_json(self._policy_path(entry.pw_uid), new.to_dict())
        diff = ", ".join(f"{k}={v}" for k, v in sorted(changes.items()) if k != "camera")
        self.audit.record(
            user=entry.pw_name,
            uid=entry.pw_uid,
            method="policy",
            result="changed",
            reason=diff[:100] + (" (by admin)" if entry.pw_uid != caller.uid else ""),
        )
        return new.to_dict()

    def status(self, caller: Caller, uid: int | None = None) -> dict[str, Any]:
        entry = self._target(caller, uid)
        policy = self.policy(entry.pw_uid)
        enrolled = self.enrollment(entry.pw_uid)
        now = self.clock()
        devices = []
        for d in self.devices.for_user(entry.pw_uid):
            item = d.public()
            seen = self.near.get(d.id)
            item["near"] = bool(seen and now - seen[0] < PROXIMITY_FRESH)
            item["rssi"] = seen[1] if item["near"] else None
            devices.append(item)
        return {
            "uid": entry.pw_uid,
            "user": entry.pw_name,
            "pc_name": self.pc_name,
            "pc_id": self.pc_id,
            "policy": policy.to_dict(),
            "enrolled": {
                "face_samples": enrolled.face_samples,
                "phones": enrolled.phones,
                "proximity_phones": enrolled.proximity_phones,
            },
            "effective": {s: effective(policy, enrolled, s) for s in ("lock", "login")},
            "devices": devices,
            "phone_key_ready": bool(self.pc_id),
        }

    def history(self, caller: Caller, uid: int | None = None, limit: int = 50) -> list[dict[str, Any]]:
        entry = self._target(caller, uid)
        return self.audit.read(uid=entry.pw_uid, limit=max(1, min(int(limit), 500)))

    # ------------------------------------------------------------------ devices
    def revoke(self, caller: Caller, device_id: str, uid: int | None = None) -> dict[str, Any]:
        entry = self._target(caller, uid)
        try:
            device = self.devices.revoke(device_id, entry.pw_uid)
        except KeyError:
            raise Denied("no such phone on this account") from None
        self._drop_device_state(device)
        self.audit.record(
            user=entry.pw_name,
            uid=entry.pw_uid,
            method="admin" if entry.pw_uid != caller.uid else "phone_key",
            result="revoked",
            device=device.name,
            reason="revoked",
        )
        if not self.devices.for_user(entry.pw_uid, include_revoked=False):
            policy = self.policy(entry.pw_uid)
            if policy.proximity or policy.remote_unlock:
                storage.write_json(
                    self._policy_path(entry.pw_uid),
                    policy.update({"proximity": False, "remote_unlock": False}).to_dict(),
                )
        return device.public()

    def rename(self, caller: Caller, device_id: str, name: str, uid: int | None = None) -> dict[str, Any]:
        entry = self._target(caller, uid)
        try:
            return self.devices.rename(device_id, entry.pw_uid, name).public()
        except KeyError:
            raise Denied("no such phone on this account") from None

    def _drop_device_state(self, device: Device) -> None:
        """Revocation is immediate: open challenges, grants and proximity for the phone go away."""
        with self.lock:
            self.near.pop(device.id, None)
            grant = self.grants.get(device.uid)
            if grant and grant[0] == device.id:
                self.grants.pop(device.uid, None)
            for wait in self.waits.values():
                for cid, did in list(wait.challenges.items()):
                    if did == device.id:
                        self.challenges.cancel(cid)
                        wait.challenges.pop(cid, None)

    # ------------------------------------------------------------------ pairing (owner side)
    def pair_start(self, caller: Caller, addresses: list[str], port: int) -> dict[str, Any]:
        entry = self._target(caller, None)
        if not self.pc_id:
            raise Denied("Phone Key service is not running")
        if not self.pair_limit.allow(f"uid:{entry.pw_uid}"):
            raise Denied("too many pairing attempts; try again later")
        sess = self.pairings.start(entry.pw_uid, entry.pw_name, self.pc_id)
        qr = {
            "v": 1,
            "id": sess.id,
            "s": keys.b64e(sess.secret),
            "fp": self.pc_id,
            "pc": self.pc_name,
            "u": entry.pw_name,
            "h": addresses[:4],
            "p": int(port),
            "e": int(sess.expires),
        }
        self.audit.record(
            user=entry.pw_name, uid=entry.pw_uid, method="pairing", result="info", reason="pairing started"
        )
        return {
            "session": sess.status(),
            "qr": "nexusos-phonekey:" + base64.urlsafe_b64encode(_json(qr)).decode().rstrip("="),
        }

    def pair_status(self, caller: Caller, session_id: str) -> dict[str, Any]:
        sess = self.pairings.get(session_id)
        if sess is None or sess.uid != caller.uid:
            raise Denied("no such pairing")
        return sess.status()

    def pair_confirm(self, caller: Caller, session_id: str, accept: bool) -> dict[str, Any]:
        sess = self.pairings.get(session_id)
        if sess is None or sess.uid != caller.uid:
            raise Denied("no such pairing")
        if sess.state != "confirm":
            raise ValueError("the phone hasn't sent its keys yet")
        if not accept:
            sess.state = "cancelled"
            self.audit.record(
                user=sess.user, uid=sess.uid, method="pairing", result="denied", reason="codes did not match"
            )
            return sess.status()
        offer = sess.offer
        sealed = ""
        if offer.get("proximity_secret"):
            secret = keys.b64d(offer["proximity_secret"])
            if len(secret) != 32:
                raise ValueError("bad proximity secret")
            sealed = base64.b64encode(self.sealer.seal(secret, f"proximity:{sess.uid}")).decode()
        try:
            device = self.devices.add(
                uid=sess.uid,
                user=sess.user,
                name=offer.get("name", ""),
                platform=offer.get("platform", ""),
                device_key=offer.get("device_key", ""),
                approval_key=offer.get("approval_key", ""),
                proximity_sealed=sealed,
                features=[f for f in offer.get("features") or [] if f in ("proximity", "remote")],
            )
        except ValueError as exc:
            sess.state, sess.error = "failed", str(exc)
            self.audit.record(user=sess.user, uid=sess.uid, method="pairing", result="denied", reason=str(exc))
            raise
        sess.state, sess.device_id = "paired", device.id
        self.pair_limit.reset(f"uid:{sess.uid}")
        self.audit.record(user=sess.user, uid=sess.uid, method="pairing", result="paired", device=device.name)
        return sess.status()

    def pair_cancel(self, caller: Caller, session_id: str) -> dict[str, Any]:
        sess = self.pairings.get(session_id)
        if sess is None or sess.uid != caller.uid:
            raise Denied("no such pairing")
        if sess.state in ("waiting", "confirm"):
            sess.state = "cancelled"
        return sess.status()

    # ------------------------------------------------------------------ phone side (via nexus-phone-key)
    def register_pc(self, caller: Caller, pc_id: str) -> None:
        if caller.role not in ("service", "root"):
            raise Denied("only the Phone Key service can do this")
        if not isinstance(pc_id, str) or len(pc_id) != 64 or any(c not in "0123456789abcdef" for c in pc_id):
            raise ValueError("bad certificate fingerprint")
        self.pc_id = pc_id

    def phone_pair(self, caller: Caller, body: dict[str, Any], address: str) -> dict[str, Any]:
        if caller.role not in ("service", "root"):
            raise Denied("only the Phone Key service can do this")
        if not self.pair_limit.allow(f"addr:{address}"):
            raise Denied("too many attempts")
        offer = {
            k: body.get(k) for k in ("name", "platform", "device_key", "approval_key", "proximity_secret", "features")
        }
        sess = self.pairings.submit(
            str(body.get("id", "")),
            offer,
            str(body.get("mac", "")),
            str(body.get("device_sig", "")),
            str(body.get("approval_sig", "")),
        )
        return {"state": sess.state, "code": sess.code, "pc_name": self.pc_name, "user": sess.user}

    def phone_pair_status(self, caller: Caller, body: dict[str, Any]) -> dict[str, Any]:
        if caller.role not in ("service", "root"):
            raise Denied("only the Phone Key service can do this")
        sess = self.pairings.phone_status(str(body.get("id", "")), str(body.get("mac", "")))
        return {"state": sess.state, "device_id": sess.device_id, "user": sess.user, "pc_name": self.pc_name}

    def authenticate_request(self, headers: dict[str, str], method: str, path: str, body: bytes) -> Device:
        """Check a phone request signed with its device key (transport identity, no user presence)."""
        device = self.devices.get(headers.get("x-nexus-device", ""))
        if device is None or not device.active:
            raise Denied("unknown or revoked phone")
        try:
            ts = float(headers.get("x-nexus-time", ""))
        except ValueError:
            raise Denied("bad timestamp") from None
        nonce = headers.get("x-nexus-nonce", "")
        if abs(self.clock() - ts) > REQUEST_SKEW:
            raise Denied("phone clock is off; check the time on both devices")
        if not (16 <= len(nonce) <= 64):
            raise Denied("bad nonce")
        message = request_message(method, path, device.id, headers.get("x-nexus-time", ""), nonce, body)
        if not keys.verify(device.device_key, message, headers.get("x-nexus-signature", "")):
            raise Denied("bad request signature")
        with self.lock:
            now = self.clock()
            for n in [n for n, t in self.request_nonces.items() if now - t > 2 * REQUEST_SKEW]:
                del self.request_nonces[n]
            key = f"{device.id}:{nonce}"
            if key in self.request_nonces:
                raise Denied("replayed request")
            self.request_nonces[key] = now
        return device

    def phone_status(self, device: Device) -> dict[str, Any]:
        policy = self.policy(device.uid)
        enrolled = self.enrollment(device.uid)
        locked = self.is_locked(device.uid)
        pending = [c.public() for c in self.challenges.pending_for(device)]
        return {
            "pc_name": self.pc_name,
            "pc_id": self.pc_id,
            "camera": self.camera_available(),
            "user": device.user,
            "device": device.name,
            "locked": locked,
            "pending": pending,
            "remote_unlock": effective(policy, enrolled, "lock")["remote_unlock"],
            "phone_key": effective(policy, enrolled, "lock")["phone_key"]
            or effective(policy, enrolled, "login")["phone_key"],
        }

    def phone_unlock_request(self, device: Device) -> dict[str, Any]:
        """Remote tap-to-unlock: a fresh challenge the phone must sign after biometric approval."""
        policy = self.policy(device.uid)
        if not effective(policy, self.enrollment(device.uid), "lock")["remote_unlock"]:
            raise Denied("remote unlock is off for this account")
        if not self.is_locked(device.uid):
            raise Denied("not locked")
        if not self.approve_limit.allow(f"dev:{device.id}"):
            raise Denied("too many requests; wait a minute")
        ch = self.challenges.issue(pc_id=self.pc_id, pc_name=self.pc_name, device=device, session="remote")
        return ch.public()

    def phone_approve(self, device: Device, challenge_id: str, signature: str) -> dict[str, Any]:
        if not self.approve_limit.allow(f"dev:{device.id}"):
            raise Denied("too many attempts; wait a minute")
        try:
            ch = self.challenges.verify(challenge_id, device, signature, pc_id=self.pc_id)
        except VerifyError as exc:
            self.audit.record(
                user=device.user,
                uid=device.uid,
                method="phone_key",
                result="denied",
                device=device.name,
                reason=str(exc),
            )
            raise Denied(str(exc)) from None
        self.devices.touch(device.id)
        if ch.session == "remote":
            if not effective(self.policy(device.uid), self.enrollment(device.uid), "lock")["remote_unlock"]:
                raise Denied("remote unlock is off for this account")
            with self.lock:
                self.grants[device.uid] = (device.id, self.clock() + REMOTE_GRANT_TTL)
            self.audit.record(
                user=device.user,
                uid=device.uid,
                method="remote_unlock",
                result="info",
                device=device.name,
                reason="approved on phone; waking lock screen",
            )
            self._notify(device.uid, {"event": "wake", "reason": "remote-unlock"})
            # A lock-screen wait may already be running: hand it the grant now.
            self._offer_grant(device.uid)
            return {"ok": True, "state": "waking"}
        with self.lock:
            wait = next((w for w in self.waits.values() if ch.id in w.challenges), None)
        if wait is None or not wait.finish("success", "phone_key", device.name):
            raise Denied("the sign-in request is no longer waiting")
        return {"ok": True, "state": "approved"}

    def phone_deny(self, device: Device, challenge_id: str) -> dict[str, Any]:
        with self.lock:
            wait = next((w for w in self.waits.values() if w.challenges.get(challenge_id) == device.id), None)
        self.challenges.cancel(challenge_id)
        if wait:
            wait.challenges.pop(challenge_id, None)
            self.audit.record(
                user=device.user,
                uid=device.uid,
                method="phone_key",
                result="denied",
                device=device.name,
                reason="declined on phone",
                service=wait.service,
            )
            wait.messages.put("Declined on " + device.name)
        return {"ok": True}

    # ------------------------------------------------------------------ phone camera
    def camera_available(self) -> bool:
        return bool(self.camera_port) and self.clock() - self.camera_seen < CAMERA_ALIVE

    def camera_register(self, caller: Caller, port: int) -> None:
        if caller.role not in ("service", "root"):
            raise Denied("only the phone camera service can do this")
        if isinstance(port, bool) or not isinstance(port, int) or not 1024 <= port <= 65535:
            raise ValueError("bad port")
        self.camera_port, self.camera_seen = port, self.clock()

    def camera_start(self, device: Device) -> dict[str, Any]:
        """A paired phone asks to stream its camera: a one-time token for the camera service."""
        if not self.camera_available():
            raise Denied("the phone camera is off on this computer; turn it on in the Command Center")
        if not self.camera_limit.allow(f"dev:{device.id}"):
            raise Denied("too many requests; wait a minute")
        token = secrets.token_urlsafe(32)
        now = self.clock()
        with self.lock:
            for k in [k for k, (_d, exp) in self.camera_tokens.items() if exp < now]:
                del self.camera_tokens[k]
            self.camera_tokens[hashlib.sha256(token.encode()).hexdigest()] = (device.id, now + CAMERA_TOKEN_TTL)
        return {"token": token, "port": self.camera_port, "expires_in": CAMERA_TOKEN_TTL}

    def camera_claim(self, caller: Caller, token: str) -> dict[str, Any]:
        """The camera service presents a token (once); who is streaming."""
        if caller.role not in ("service", "root"):
            raise Denied("only the phone camera service can do this")
        with self.lock:
            entry = self.camera_tokens.pop(hashlib.sha256(str(token).encode()).hexdigest(), None)
        if entry is None or entry[1] < self.clock():
            raise Denied("this camera request has expired; try again on the phone")
        device = self.devices.get(entry[0])
        if device is None or not device.active:
            raise Denied("unknown or revoked phone")
        self.audit.record(
            user=device.user, uid=device.uid, method="camera", result="allowed", device=device.name,
            reason="phone camera stream started",
        )  # fmt: skip
        return {"device": device.id, "name": device.name, "user": device.user}

    def camera_event(self, caller: Caller, device_id: str, streaming: bool) -> dict[str, Any]:
        """The camera service reports the stream (and asks whether it may go on)."""
        if caller.role not in ("service", "root"):
            raise Denied("only the phone camera service can do this")
        self.camera_seen = self.clock()
        device = self.devices.get(device_id)
        allowed = device is not None and device.active
        with self.lock:
            if streaming and allowed:
                since = (
                    (self.camera_stream or {}).get("since")
                    if (self.camera_stream or {}).get("device") == device_id
                    else None
                )
                self.camera_stream = {
                    "device": device_id, "name": device.name, "user": device.user, "since": since or self.clock()
                }  # fmt: skip
            else:
                self.camera_stream = None
        return {"continue": bool(streaming and allowed)}

    def camera_status(self) -> dict[str, Any]:
        stream = self.camera_stream if self.camera_available() else None
        return {
            "available": self.camera_available(),
            "port": self.camera_port,
            "streaming": {k: stream[k] for k in ("name", "user", "since")} if stream else None,
        }

    # ------------------------------------------------------------------ proximity
    def proximity_seen(self, caller: Caller, token_hex: str, rssi: int) -> str | None:
        """The proximity service saw a rotating identifier. Match it against paired phones.

        Returns the device id when it matches (for the service's own logging) or None.
        A match only marks the phone as near; it never authenticates anybody.
        """
        if caller.role not in ("service", "root"):
            raise Denied("only the proximity service can do this")
        try:
            token = bytes.fromhex(token_hex)
        except (ValueError, TypeError):
            return None
        if len(token) != PROXIMITY_TOKEN_BYTES or not isinstance(rssi, int) or not -127 <= rssi <= 20:
            return None
        window = int(self.clock() // PROXIMITY_WINDOW)
        for device in self.devices.all():
            if not device.active or not device.proximity_sealed:
                continue
            policy = self.policy(device.uid)
            if not policy.proximity:
                continue
            secret = self.sealer.open(base64.b64decode(device.proximity_sealed), f"proximity:{device.uid}")
            for w in (window - 1, window, window + 1):
                if hmac.compare_digest(proximity_token(secret, w), token):
                    with self.lock:
                        was_near = device.id in self.near and self.clock() - self.near[device.id][0] < PROXIMITY_FRESH
                        self.near[device.id] = (self.clock(), rssi)
                    if not was_near:
                        self._notify(device.uid, {"event": "near", "device": device.name, "rssi": rssi})
                    return device.id
        return None

    def face_manage(self, caller: Caller, op: str, args: dict[str, Any], uid: int | None = None) -> Any:
        """Camera list, model download, enrolment, test and removal through nexus-face-auth."""
        entry = self._target(caller, uid)
        manage = getattr(self.face, "manage", None)
        if manage is None:
            raise Denied("face service not running")
        camera = str(args.get("camera") or self.policy(entry.pw_uid).camera)
        result = manage(caller, op, {**args, "camera": camera}, entry)
        if op == "face_enroll":
            if args.get("camera"):
                self._save_policy(entry.pw_uid, self.policy(entry.pw_uid).update({"camera": camera}))
            self.audit.record(user=entry.pw_name, uid=entry.pw_uid, method="face", result="changed",
                              reason=f"enrolled; {result.get('samples', 0)} samples")  # fmt: skip
        elif op == "face_remove":
            self._save_policy(entry.pw_uid, self.policy(entry.pw_uid).update({"face": False}))
            self.audit.record(user=entry.pw_name, uid=entry.pw_uid, method="face", result="changed",
                              reason="face data removed")  # fmt: skip
        elif op == "face_test":
            outcome = "match" if result.get("match") else (result.get("reason") or "no match")
            self.audit.record(user=entry.pw_name, uid=entry.pw_uid, method="face", result="info",
                              reason=f"test: {outcome}")  # fmt: skip
        return result

    def _save_policy(self, uid: int, policy: Policy) -> None:
        storage.ensure_dir(self._policy_path(uid).parent)
        storage.write_json(self._policy_path(uid), policy.to_dict())

    def proximity_wanted(self) -> bool:
        """Scan only while at least one account opted in and has a phone that shares a secret."""
        for device in self.devices.all():
            if device.active and device.proximity_sealed and self.policy(device.uid).proximity:
                return True
        return False

    # ------------------------------------------------------------------ PAM
    def pam_begin(self, caller: Caller, user: str, service: str) -> PamWait | dict[str, Any]:
        entry = account(user=user)
        if caller.role != "root" and caller.uid != entry.pw_uid:
            raise Denied("you can only authenticate as yourself")
        session = PAM_SERVICES.get(service)
        if session is None:
            return {"result": "unavailable", "reason": "service not handled"}
        policy = self.policy(entry.pw_uid)
        methods = effective(policy, self.enrollment(entry.pw_uid), session)
        face_ok = methods["face"] and self.face.available(entry.pw_uid)
        phone_ok = methods["phone_key"] and bool(self.pc_id)
        if not (face_ok or phone_ok):
            return {"result": "unavailable", "reason": "no method set up"}
        key = f"uid:{entry.pw_uid}"
        if self.pam_limit.retry_after(key) > 0:
            return {"result": "unavailable", "reason": "too many failed attempts; use your password"}
        now = self.clock()
        wait = PamWait(
            id=keys.b64e(hashlib.sha256(f"{entry.pw_uid}{now}{id(self)}".encode()).digest()[:9]),
            uid=entry.pw_uid,
            user=entry.pw_name,
            service=service,
            session=session,
            started=now,
            deadline=now + (LOCK_WAIT if session == "lock" else LOGIN_WAIT),
        )
        with self.lock:
            for other in [w for w in self.waits.values() if w.uid == wait.uid and w.service == service]:
                other.finish("unavailable", reason="replaced")
            self.waits[wait.id] = wait
        hints = []
        if phone_ok:
            for device in self.devices.for_user(entry.pw_uid, include_revoked=False):
                ch = self.challenges.issue(pc_id=self.pc_id, pc_name=self.pc_name, device=device, session=session)
                wait.challenges[ch.id] = device.id
            hints.append("approve on your phone")
        if face_ok:
            hints.append("look at the camera")
            threading.Thread(target=self._face_loop, args=(wait, policy), daemon=True).start()
        text = " or ".join(hints)
        wait.messages.put(text[:1].upper() + text[1:])
        self._offer_grant(entry.pw_uid)
        return wait

    def pam_wait(self, wait: PamWait, tick: float = 0.25):
        """Yield info messages until the wait finishes or times out; the caller reads ``wait.result``."""
        while not wait.done.is_set():
            remaining = wait.deadline - self.clock()
            if remaining <= 0:
                wait.finish("timeout", reason="no approval in time")
                break
            try:
                yield wait.messages.get(timeout=min(tick, remaining))
            except queue.Empty:
                continue
        while not wait.messages.empty():
            yield wait.messages.get_nowait()
        self._pam_end(wait)

    def pam_cancel(self, wait: PamWait) -> None:
        wait.finish("cancelled", reason="cancelled")
        self._pam_end(wait)

    def _pam_end(self, wait: PamWait) -> None:
        with self.lock:
            if self.waits.pop(wait.id, None) is None:
                return
        for cid in wait.challenges:
            self.challenges.cancel(cid)
        key = f"uid:{wait.uid}"
        if wait.result == "success":
            self.pam_limit.reset(key)
            self.audit.record(
                user=wait.user,
                uid=wait.uid,
                method=wait.method or "pam",
                result="allowed",
                device=wait.device,
                service=wait.service,
            )
        elif wait.result in ("denied",):
            self.pam_limit.allow(key)
            self.audit.record(
                user=wait.user,
                uid=wait.uid,
                method=wait.method or "pam",
                result="denied",
                device=wait.device,
                reason=wait.reason,
                service=wait.service,
            )
        elif wait.result == "timeout":
            self.audit.record(
                user=wait.user,
                uid=wait.uid,
                method="pam",
                result="unavailable",
                reason=wait.reason,
                service=wait.service,
            )

    def _offer_grant(self, uid: int) -> None:
        with self.lock:
            grant = self.grants.get(uid)
            if not grant:
                return
            device_id, expires = grant
            if self.clock() > expires:
                self.grants.pop(uid, None)
                return
            wait = next((w for w in self.waits.values() if w.uid == uid and w.session == "lock"), None)
            if wait is None:
                return
            device = self.devices.get(device_id)
            if device is None or not device.active:
                self.grants.pop(uid, None)
                return
            self.grants.pop(uid, None)
        wait.finish("success", "remote_unlock", device.name)

    def _face_loop(self, wait: PamWait, policy: Policy) -> None:
        failures = 0
        while not wait.stop.is_set() and self.clock() < wait.deadline:
            try:
                ok, reason = self.face.attempt(wait.uid, policy, wait.stop)
            except Exception as exc:  # a broken camera must never break sign-in
                log.warning("face attempt failed: %s", exc.__class__.__name__)
                ok, reason = False, "camera error"
            if wait.stop.is_set():
                return
            if ok:
                wait.finish("success", "face", reason)
                return
            failures += 1
            if reason in ("camera error", "no camera", "face service not running"):
                wait.messages.put("Face unlock unavailable: " + reason)
                return
            if failures >= 5:
                self.audit.record(
                    user=wait.user,
                    uid=wait.uid,
                    method="face",
                    result="denied",
                    reason=reason or "no match",
                    service=wait.service,
                )
                wait.messages.put("Face not recognized. Use your password or phone.")
                return

    # ------------------------------------------------------------------ session agent
    def watch(self, caller: Caller) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=50)
        with self.lock:
            self.watchers.setdefault(caller.uid, []).append(q)
        return q

    def unwatch(self, caller: Caller, q: queue.Queue) -> None:
        with self.lock:
            lst = self.watchers.get(caller.uid, [])
            if q in lst:
                lst.remove(q)

    def _notify(self, uid: int, event: dict[str, Any]) -> None:
        with self.lock:
            targets = list(self.watchers.get(uid, []))
        for q in targets:
            with contextlib.suppress(queue.Full):
                q.put_nowait(event)


def request_message(method: str, path: str, device_id: str, ts: str, nonce: str, body: bytes) -> bytes:
    return "\n".join(
        [
            "NEXUSOS-PHONE-KEY-REQUEST-V1",
            method.upper(),
            path,
            device_id,
            ts,
            nonce,
            hashlib.sha256(body).hexdigest(),
        ]
    ).encode()


def proximity_token(secret: bytes, window: int) -> bytes:
    return hmac.new(secret, b"nexus-proximity" + struct.pack(">Q", window), hashlib.sha256).digest()[
        :PROXIMITY_TOKEN_BYTES
    ]


def _json(data: Any) -> bytes:
    import json

    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def _logind_locked(uid: int) -> bool:
    """True when the user has a graphical session and every one of them is locked."""
    import subprocess

    try:
        out = subprocess.run(
            ["/usr/bin/loginctl", "list-sessions", "--no-legend", "-o", "json"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        ).stdout
        import json

        sessions = [s for s in json.loads(out or "[]") if int(s.get("uid", -1)) == uid]
        locked = []
        for s in sessions:
            props = subprocess.run(  # noqa: S603 — loginctl with a session id that loginctl itself returned
                ["/usr/bin/loginctl", "show-session", str(s["session"]), "-p", "LockedHint", "-p", "Type"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            ).stdout
            if "Type=wayland" in props or "Type=x11" in props:
                locked.append("LockedHint=yes" in props)
        return bool(locked) and all(locked)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return False


__all__ = ["AuthService", "Caller", "Denied", "PamWait", "proof", "proximity_token", "request_message"]
