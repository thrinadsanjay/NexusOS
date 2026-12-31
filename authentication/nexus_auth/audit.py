"""Append-only authentication audit log (JSON lines, root-only).

Records: timestamp, username, method, device, result, reason, service. Values are
validated against a closed set of fields so a caller can't slip a secret into the log.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

FIELDS = ("ts", "user", "uid", "method", "device", "result", "reason", "service")
METHODS = {"password", "face", "phone_key", "remote_unlock", "proximity", "pairing", "policy", "pam", "admin", "camera"}
RESULTS = {"allowed", "denied", "unavailable", "error", "changed", "paired", "revoked", "info"}
MAX_TEXT = 120
ROTATE_BYTES = 4 * 1024 * 1024
_SECRETISH = re.compile(r"(-----BEGIN|password=|secret|private|signature=|[A-Za-z0-9_\-]{40,})", re.I)


def _clean(text: Any) -> str:
    value = re.sub(r"[\x00-\x1f\x7f]", " ", str(text or ""))[:MAX_TEXT]
    return "[redacted]" if _SECRETISH.search(value) else value


class AuditLog:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.Lock()

    def record(
        self, *, user: str, uid: int, method: str, result: str, reason: str = "", device: str = "", service: str = ""
    ) -> dict[str, Any]:
        if method not in METHODS or result not in RESULTS:
            raise ValueError("bad audit record")
        entry = {
            "ts": round(time.time(), 3),
            "user": _clean(user),
            "uid": int(uid),
            "method": method,
            "device": _clean(device),
            "result": result,
            "reason": _clean(reason),
            "service": _clean(service),
        }
        line = json.dumps(entry, sort_keys=True) + "\n"
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            os.chmod(self.path.parent, 0o750)  # noqa: S103 — adm-readable log directory, files are 0640
            if self.path.exists() and self.path.stat().st_size > ROTATE_BYTES:
                os.replace(self.path, self.path.with_suffix(".jsonl.1"))
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
            try:
                os.write(fd, line.encode())
            finally:
                os.close(fd)
        return entry

    def read(self, uid: int | None = None, limit: int = 100) -> list[dict[str, Any]]:
        """Newest first. *uid* limits to one account (None = all, for admins)."""
        out: list[dict[str, Any]] = []
        for path in (self.path, self.path.with_suffix(".jsonl.1")):
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            for line in reversed(lines):
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict) or (uid is not None and entry.get("uid") != uid):
                    continue
                out.append({k: entry.get(k) for k in FIELDS})
                if len(out) >= limit:
                    return out
        return out
