"""Registry of paired phones. Each phone belongs to exactly one Linux account."""

from __future__ import annotations

import re
import secrets
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from nexus_auth import keys, storage

NAME_RE = re.compile(r"^[^\x00-\x1f\x7f]{1,40}$")
ID_RE = re.compile(r"^[a-f0-9]{16}$")
MAX_DEVICES_PER_USER = 8


@dataclass
class Device:
    id: str
    uid: int
    user: str
    name: str
    platform: str
    device_key: str  # SPKI, signs transport requests (no user presence)
    approval_key: str  # SPKI, Keystore key that needs biometric/PIN for every signature
    paired_at: float
    last_used: float = 0.0
    revoked_at: float = 0.0
    proximity_sealed: str = ""  # sealed 32-byte proximity secret, base64
    features: list[str] = field(default_factory=list)

    @property
    def active(self) -> bool:
        return not self.revoked_at

    @property
    def approval_fingerprint(self) -> str:
        return keys.fingerprint(self.approval_key)

    def public(self) -> dict[str, Any]:
        """What the UI and the owner may see: never keys or secrets."""
        return {
            "id": self.id,
            "uid": self.uid,
            "user": self.user,
            "name": self.name,
            "platform": self.platform,
            "paired_at": self.paired_at,
            "last_used": self.last_used,
            "revoked_at": self.revoked_at,
            "active": self.active,
            "proximity": bool(self.proximity_sealed),
            "key": "P-256 · " + self.approval_fingerprint[:12],
        }


class DeviceRegistry:
    def __init__(self, state: Path) -> None:
        self.path = state / "devices.json"
        self.lock = threading.RLock()

    def _load(self) -> list[Device]:
        raw = storage.read_json(self.path, [])
        return [Device(**item) for item in raw if isinstance(item, dict)]

    def _save(self, devices: list[Device]) -> None:
        storage.write_json(self.path, [asdict(d) for d in devices])

    def all(self) -> list[Device]:
        with self.lock:
            return self._load()

    def for_user(self, uid: int, include_revoked: bool = True) -> list[Device]:
        return [d for d in self.all() if d.uid == uid and (include_revoked or d.active)]

    def get(self, device_id: str) -> Device | None:
        if not isinstance(device_id, str) or not ID_RE.match(device_id):
            return None
        return next((d for d in self.all() if d.id == device_id), None)

    def add(
        self,
        *,
        uid: int,
        user: str,
        name: str,
        platform: str,
        device_key: str,
        approval_key: str,
        proximity_sealed: str = "",
        features: list[str] | None = None,
    ) -> Device:
        if not NAME_RE.match(name or ""):
            raise ValueError("device name must be 1-40 printable characters")
        if not NAME_RE.match(platform or ""):
            raise ValueError("bad platform")
        device_key = keys.normalize_public_key(device_key)
        approval_key = keys.normalize_public_key(approval_key)
        if device_key == approval_key:
            raise ValueError("the device and approval keys must differ")
        with self.lock:
            devices = self._load()
            new_fps = {keys.fingerprint(device_key), keys.fingerprint(approval_key)}
            for d in devices:
                if not d.active:
                    continue
                if new_fps & {keys.fingerprint(d.device_key), d.approval_fingerprint}:
                    owner = "this account" if d.uid == uid else "another account"
                    raise ValueError(f"this phone is already paired with {owner}")
            if len([d for d in devices if d.uid == uid and d.active]) >= MAX_DEVICES_PER_USER:
                raise ValueError(f"at most {MAX_DEVICES_PER_USER} phones per account")
            device = Device(
                id=secrets.token_hex(8),
                uid=uid,
                user=user,
                name=name,
                platform=platform,
                device_key=device_key,
                approval_key=approval_key,
                paired_at=time.time(),
                proximity_sealed=proximity_sealed,
                features=sorted(set(features or [])),
            )
            devices.append(device)
            self._save(devices)
            return device

    def revoke(self, device_id: str, uid: int | None = None) -> Device:
        """Revoke immediately. *uid* restricts to the owner's devices (None = admin)."""
        with self.lock:
            devices = self._load()
            for d in devices:
                if d.id == device_id and (uid is None or d.uid == uid):
                    if d.active:
                        d.revoked_at = time.time()
                        d.proximity_sealed = ""
                        self._save(devices)
                    return d
        raise KeyError("no such device")

    def rename(self, device_id: str, uid: int | None, name: str) -> Device:
        if not NAME_RE.match(name or ""):
            raise ValueError("device name must be 1-40 printable characters")
        with self.lock:
            devices = self._load()
            for d in devices:
                if d.id == device_id and (uid is None or d.uid == uid) and d.active:
                    d.name = name
                    self._save(devices)
                    return d
        raise KeyError("no such device")

    def touch(self, device_id: str) -> None:
        with self.lock:
            devices = self._load()
            for d in devices:
                if d.id == device_id:
                    d.last_used = time.time()
                    self._save(devices)
                    return

    def forget_revoked(self, older_than: float = 90 * 86400) -> int:
        with self.lock:
            devices = self._load()
            keep = [d for d in devices if d.active or time.time() - d.revoked_at < older_than]
            if len(keep) != len(devices):
                self._save(keep)
            return len(devices) - len(keep)
