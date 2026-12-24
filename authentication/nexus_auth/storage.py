"""Atomic, permission-checked JSON storage and sealing (AES-256-GCM) for secrets at rest."""

from __future__ import annotations

import contextlib
import json
import os
import secrets
import tempfile
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MASTER_KEY = "master.key"


def ensure_dir(path: Path, mode: int = 0o700) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, mode)
    return path


def write_bytes(path: Path, data: bytes, mode: int = 0o600) -> None:
    """Write *data* atomically: temp file with *mode* from the start, fsync, rename."""
    if not path.parent.exists():
        ensure_dir(path.parent)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def write_json(path: Path, data: Any, mode: int = 0o600) -> None:
    write_bytes(path, (json.dumps(data, indent=1, sort_keys=True) + "\n").encode(), mode)


def read_json(path: Path, default: Any) -> Any:
    try:
        with path.open(encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default
    except (OSError, ValueError):
        return default


class Sealer:
    """Encrypts secrets at rest with a 256-bit key that only root can read.

    The key lives in the root-only state directory. AES-GCM binds each blob to its
    purpose (associated data) so a sealed proximity secret can't be passed off as a
    face template.
    """

    def __init__(self, state: Path) -> None:
        self.path = state / MASTER_KEY
        self._key: bytes | None = None

    def key(self) -> bytes:
        if self._key is None:
            try:
                data = self.path.read_bytes()
            except FileNotFoundError:
                data = secrets.token_bytes(32)
                write_bytes(self.path, data, 0o600)
            if len(data) != 32:
                raise ValueError("master key is corrupt")
            self._key = data
        return self._key

    def seal(self, plaintext: bytes, purpose: str) -> bytes:
        nonce = secrets.token_bytes(12)
        return b"NXS1" + nonce + AESGCM(self.key()).encrypt(nonce, plaintext, purpose.encode())

    def open(self, blob: bytes, purpose: str) -> bytes:
        if blob[:4] != b"NXS1":
            raise ValueError("not a sealed blob")
        return AESGCM(self.key()).decrypt(blob[4:16], blob[16:], purpose.encode())
