"""Fixtures for nexus_auth tests: fake accounts, a temp state dir and phones with real P-256 keys."""

from __future__ import annotations

import hashlib
import json
import pwd
import secrets
import sys
import time
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from nexus_auth import keys, pairing
from nexus_auth.audit import AuditLog
from nexus_auth.service import AuthService, Caller, request_message

ACCOUNTS = {
    "alice": pwd.struct_passwd(("alice", "x", 1001, 1001, "Alice", "/home/alice", "/bin/bash")),
    "bob": pwd.struct_passwd(("bob", "x", 1002, 1002, "Bob", "/home/bob", "/bin/bash")),
    "daemon": pwd.struct_passwd(("daemon", "x", 1, 1, "daemon", "/", "/usr/sbin/nologin")),
}


class FakePwd:
    struct_passwd = pwd.struct_passwd

    @staticmethod
    def getpwnam(name):
        return ACCOUNTS[name]

    @staticmethod
    def getpwuid(uid):
        for entry in ACCOUNTS.values():
            if entry.pw_uid == uid:
                return entry
        raise KeyError(uid)


class Phone:
    """A phone as the Android app behaves: two Keystore-like keys, signed requests."""

    def __init__(self, name: str = "Pixel 8") -> None:
        self.name = name
        self.device = ec.generate_private_key(ec.SECP256R1())
        self.approval = ec.generate_private_key(ec.SECP256R1())
        self.proximity_secret = secrets.token_bytes(32)
        self.device_id = ""

    @staticmethod
    def spki(key) -> str:
        der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        return keys.b64e(der)

    @staticmethod
    def sign(key, data: bytes) -> str:
        return keys.b64e(key.sign(data, ec.ECDSA(hashes.SHA256())))

    def offer(self, proximity: bool = True) -> dict:
        return {
            "name": self.name,
            "platform": "Android 16",
            "device_key": self.spki(self.device),
            "approval_key": self.spki(self.approval),
            "proximity_secret": keys.b64e(self.proximity_secret) if proximity else "",
            "features": ["proximity", "remote"],
        }

    def pair_body(self, qr: dict, proximity: bool = True) -> dict:
        offer = self.offer(proximity)
        data = pairing.transcript(qr["id"], qr["fp"], offer)
        secret = keys.b64d(qr["s"])
        return {
            "id": qr["id"],
            **offer,
            "mac": pairing.proof(secret, data),
            "device_sig": self.sign(self.device, data),
            "approval_sig": self.sign(self.approval, data),
        }

    def headers(self, method: str, path: str, body: bytes = b"", ts: float | None = None, nonce: str | None = None):
        ts_text = f"{time.time() if ts is None else ts:.3f}"
        nonce = nonce or secrets.token_urlsafe(18)
        msg = request_message(method, path, self.device_id, ts_text, nonce, body)
        return {
            "x-nexus-device": self.device_id,
            "x-nexus-time": ts_text,
            "x-nexus-nonce": nonce,
            "x-nexus-signature": self.sign(self.device, msg),
        }

    def approve(self, challenge: dict) -> str:
        return self.sign(self.approval, keys.b64d(challenge["payload"]))


def decode_qr(qr: str) -> dict:
    payload = qr.split(":", 1)[1]
    return json.loads(keys.b64d(payload))


@pytest.fixture
def svc(tmp_path, monkeypatch):
    import nexus_auth.service as service_mod

    monkeypatch.setattr(service_mod, "pwd", FakePwd)
    s = AuthService(state=tmp_path / "state", audit=AuditLog(tmp_path / "log" / "audit.jsonl"))
    s.register_pc(Caller(0, 1, "root"), hashlib.sha256(b"cert").hexdigest())
    s.is_locked = lambda uid: True
    return s


ALICE = Caller(uid=1001, pid=100, role="user")
BOB = Caller(uid=1002, pid=101, role="user")
SERVICE = Caller(uid=999, pid=102, role="service")
ROOT = Caller(uid=0, pid=1, role="root")


def pair(svc, caller, phone: Phone, proximity: bool = True) -> str:
    started = svc.pair_start(caller, ["192.168.1.10"], 47820)
    qr = decode_qr(started["qr"])
    reply = svc.phone_pair(SERVICE, phone.pair_body(qr, proximity), "192.168.1.20")
    assert reply["state"] == "confirm"
    status = svc.pair_status(caller, qr["id"])
    assert status["code"] == reply["code"]
    done = svc.pair_confirm(caller, qr["id"], True)
    phone.device_id = done["device_id"]
    return done["device_id"]
