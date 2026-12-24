"""App history: CPU time and disk traffic per app, counted while Nexus Tasks runs.

Kept in ``~/.local/share/nexus-tasks/app-history.json`` (written atomically, 0600). Only totals
per desktop app are stored: no command lines, file names or arguments.
"""

from __future__ import annotations

import contextlib
import json
import os
import time
from pathlib import Path


def history_path() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return base / "nexus-tasks" / "app-history.json"


class AppHistory:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or history_path()
        self.since = time.time()
        self.apps: dict[str, dict] = {}
        self._last: dict[tuple[int, float], tuple[float, int]] = {}
        self._dirty = False
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text())
            self.since = float(data.get("since", self.since))
            self.apps = {k: {"name": str(v.get("name", k)), "icon": str(v.get("icon", "")),
                             "cpu": float(v.get("cpu", 0)), "disk": int(v.get("disk", 0))}
                         for k, v in data.get("apps", {}).items() if isinstance(v, dict)}  # fmt: skip
        except (OSError, ValueError, TypeError, AttributeError):
            self.apps = {}

    def save(self) -> None:
        if not self._dirty:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"since": self.since, "apps": self.apps}, f)
        os.replace(tmp, self.path)
        self._dirty = False

    def add(self, procs: dict, names: dict[str, tuple[str, str]]) -> None:
        """Count what each app's processes used since the last call (CPU seconds, disk bytes)."""
        seen = set()
        for p in procs.values():
            key = (p.pid, p.started)
            seen.add(key)
            last = self._last.get(key)
            self._last[key] = (p.cpu_time, p.disk_total)
            if not p.app or last is None:
                continue
            cpu = max(0.0, p.cpu_time - last[0])
            disk = max(0, p.disk_total - last[1])
            if cpu <= 0 and disk <= 0:
                continue
            name, icon = names.get(p.app, (p.app, ""))
            entry = self.apps.setdefault(p.app, {"name": name, "icon": icon, "cpu": 0.0, "disk": 0})
            entry["name"], entry["icon"] = name, icon
            entry["cpu"] += cpu
            entry["disk"] += disk
            self._dirty = True
        for key in list(self._last):
            if key not in seen:
                del self._last[key]

    def clear(self) -> None:
        self.apps = {}
        self.since = time.time()
        self._dirty = True
        with contextlib.suppress(OSError):
            self.save()

    def rows(self) -> list[dict]:
        return sorted(({"id": k, **v} for k, v in self.apps.items()), key=lambda r: -r["cpu"])
