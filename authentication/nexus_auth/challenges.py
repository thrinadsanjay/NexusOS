"""Short-lived, single-use challenges that a phone signs after the user approves.

A challenge binds the computer (its TLS certificate fingerprint), the Linux account (uid
and name), the session type, the device it was issued to and an expiry. The phone signs
the canonical bytes with its approval key, which needs a biometric or PIN for each use.
Verification checks all bindings, the expiry, and that the challenge was never used.
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import asdict, dataclass
from typing import Any

from nexus_auth import keys
from nexus_auth.devices import Device

DOMAIN = b"NEXUSOS-PHONE-KEY-CHALLENGE-V1\n"
TTL = 60.0
MAX_TTL = 120.0
SESSIONS = ("lock", "login", "remote")


@dataclass(frozen=True)
class Challenge:
    id: str
    pc_id: str
    pc_name: str
    uid: int
    user: str
    device_id: str
    session: str
    nonce: str
    issued_at: float
    expires_at: float

    def canonical(self) -> bytes:
        return DOMAIN + json.dumps(asdict(self), sort_keys=True, separators=(",", ":")).encode()

    def public(self) -> dict[str, Any]:
        out = asdict(self)
        out["payload"] = keys.b64e(self.canonical())
        return out


class VerifyError(Exception):
    """Reason the approval was rejected; safe to show and to audit."""


class ChallengeBook:
    def __init__(self, clock=time.time) -> None:
        self.clock = clock
        self.lock = threading.Lock()
        self.open: dict[str, Challenge] = {}
        self.used: dict[str, float] = {}  # id -> expiry, kept until it has expired

    def issue(self, *, pc_id: str, pc_name: str, device: Device, session: str, ttl: float = TTL) -> Challenge:
        if session not in SESSIONS:
            raise ValueError("unknown session type")
        if not device.active:
            raise ValueError("device revoked")
        now = self.clock()
        ch = Challenge(
            id=secrets.token_urlsafe(18),
            pc_id=pc_id,
            pc_name=pc_name,
            uid=device.uid,
            user=device.user,
            device_id=device.id,
            session=session,
            nonce=secrets.token_urlsafe(24),
            issued_at=round(now, 3),
            expires_at=round(now + min(ttl, MAX_TTL), 3),
        )
        with self.lock:
            self._gc(now)
            self.open[ch.id] = ch
        return ch

    def pending_for(self, device: Device) -> list[Challenge]:
        now = self.clock()
        with self.lock:
            self._gc(now)
            return [c for c in self.open.values() if c.device_id == device.id and c.uid == device.uid]

    def cancel(self, challenge_id: str) -> None:
        with self.lock:
            ch = self.open.pop(challenge_id, None)
            if ch:
                self.used[ch.id] = ch.expires_at

    def verify(self, challenge_id: str, device: Device | None, signature: str, *, pc_id: str) -> Challenge:
        """Consume the challenge if the signature and every binding check out."""
        now = self.clock()
        with self.lock:
            if challenge_id in self.used:
                raise VerifyError("challenge already used")
            ch = self.open.get(challenge_id)
            if ch is None:
                raise VerifyError("unknown or expired challenge")
            if device is None or device.id != ch.device_id:
                raise VerifyError("challenge was issued to another device")
            if not device.active:
                raise VerifyError("device revoked")
            if device.uid != ch.uid or device.user != ch.user:
                raise VerifyError("device belongs to another account")
            if ch.pc_id != pc_id:
                raise VerifyError("challenge is for another computer")
            if now > ch.expires_at:
                self.open.pop(ch.id, None)
                self.used[ch.id] = ch.expires_at
                raise VerifyError("challenge expired")
            if not keys.verify(device.approval_key, ch.canonical(), signature):
                raise VerifyError("bad signature")
            self.open.pop(ch.id, None)
            self.used[ch.id] = ch.expires_at
            return ch

    def _gc(self, now: float) -> None:
        for cid in [c for c, ch in self.open.items() if now > ch.expires_at + 5]:
            ch = self.open.pop(cid)
            self.used[cid] = ch.expires_at
        for cid in [c for c, exp in self.used.items() if now > exp + MAX_TTL]:
            del self.used[cid]
