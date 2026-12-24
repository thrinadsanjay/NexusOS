"""QR pairing: a one-time secret shown only on the owner's screen, proof of possession for
both phone keys, and a 6-digit confirmation code compared on both screens."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from nexus_auth import keys

TTL = 300.0
DOMAIN = b"NEXUSOS-PHONE-KEY-PAIR-V1\n"


@dataclass
class PairingSession:
    id: str
    uid: int
    user: str
    secret: bytes
    pc_id: str
    created: float
    expires: float
    state: str = "waiting"  # waiting -> confirm -> paired | cancelled | expired | failed
    code: str = ""
    offer: dict[str, Any] = field(default_factory=dict)  # what the phone sent (public keys, name)
    device_id: str = ""
    error: str = ""

    def status(self) -> dict[str, Any]:
        """For the owner's UI: never the secret."""
        return {
            "id": self.id,
            "state": self.state,
            "code": self.code if self.state == "confirm" else "",
            "expires": self.expires,
            "device_name": self.offer.get("name", ""),
            "platform": self.offer.get("platform", ""),
            "device_id": self.device_id,
            "error": self.error,
        }


def transcript(session_id: str, pc_id: str, offer: dict[str, Any]) -> bytes:
    body = {
        "id": session_id,
        "pc_id": pc_id,
        "name": offer.get("name", ""),
        "platform": offer.get("platform", ""),
        "device_key": offer.get("device_key", ""),
        "approval_key": offer.get("approval_key", ""),
        "proximity": bool(offer.get("proximity_secret")),
        "features": sorted(offer.get("features") or []),
    }
    return DOMAIN + json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def proof(secret: bytes, data: bytes) -> str:
    return keys.b64e(hmac.new(secret, data, hashlib.sha256).digest())


def confirm_code(secret: bytes, data: bytes) -> str:
    digest = hmac.new(secret, b"confirm-code\n" + data, hashlib.sha256).digest()
    return f"{int.from_bytes(digest[:8], 'big') % 1_000_000:06d}"


class Pairings:
    def __init__(self, clock=time.time) -> None:
        self.clock = clock
        self.lock = threading.Lock()
        self.sessions: dict[str, PairingSession] = {}

    def start(self, uid: int, user: str, pc_id: str) -> PairingSession:
        now = self.clock()
        with self.lock:
            # One pairing at a time per account.
            for s in self.sessions.values():
                if s.uid == uid and s.state in ("waiting", "confirm"):
                    s.state = "cancelled"
            sess = PairingSession(
                id=secrets.token_urlsafe(12),
                uid=uid,
                user=user,
                secret=secrets.token_bytes(32),
                pc_id=pc_id,
                created=now,
                expires=now + TTL,
            )
            self.sessions[sess.id] = sess
            self._gc(now)
            return sess

    def get(self, session_id: str) -> PairingSession | None:
        with self.lock:
            sess = self.sessions.get(session_id) if isinstance(session_id, str) else None
            if sess and sess.state in ("waiting", "confirm") and self.clock() > sess.expires:
                sess.state = "expired"
            return sess

    def submit(
        self, session_id: str, offer: dict[str, Any], mac: str, device_sig: str, approval_sig: str
    ) -> PairingSession:
        """The phone's offer. Checks the one-time secret (HMAC) and possession of both keys."""
        sess = self.get(session_id)
        if sess is None or sess.state != "waiting":
            raise ValueError("pairing is not open")
        data = transcript(sess.id, sess.pc_id, offer)
        if not hmac.compare_digest(proof(sess.secret, data), str(mac)):
            sess.state, sess.error = "failed", "wrong pairing code"
            raise ValueError("pairing proof did not match")
        for key_name, sig in (("device_key", device_sig), ("approval_key", approval_sig)):
            if not keys.verify(offer.get(key_name, ""), data, sig):
                sess.state, sess.error = "failed", "key check failed"
                raise ValueError(f"{key_name} signature did not verify")
        with self.lock:
            sess.offer = dict(offer)
            sess.code = confirm_code(sess.secret, data)
            sess.state = "confirm"
        return sess

    def phone_status(self, session_id: str, mac: str) -> PairingSession:
        sess = self.get(session_id)
        if sess is None or not hmac.compare_digest(proof(sess.secret, b"status\n" + sess.id.encode()), str(mac)):
            raise ValueError("unknown pairing")
        return sess

    def _gc(self, now: float) -> None:
        for sid in [k for k, s in self.sessions.items() if now > s.expires + 600]:
            del self.sessions[sid]
