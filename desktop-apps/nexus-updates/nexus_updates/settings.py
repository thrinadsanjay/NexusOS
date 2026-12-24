"""Per-user preferences (~/.config/nexusos/updates.json). System-wide automatic security updates
(unattended-upgrades) are not stored here: they are read from APT's configuration."""

from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULTS: dict[str, object] = {
    "notify": True,  # a desktop notification when updates are available
    "snapshot": True,  # a system snapshot before large APT upgrades (when a tool is set up)
    "snapshot_threshold": 20,  # packages; a new kernel always counts as large
    "flatpak": True,
    "snap": True,
    "firmware": True,
    "nexus_apps": True,
    "notified": "",  # signature of the updates last notified about (no repeat notifications)
}


def path() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "nexusos" / "updates.json"


def load() -> dict:
    out = dict(DEFAULTS)
    try:
        data = json.loads(path().read_text())
    except (OSError, ValueError):
        return out
    if isinstance(data, dict):
        for key, default in DEFAULTS.items():
            value = data.get(key)
            if type(value) is type(default):
                out[key] = value
    out["snapshot_threshold"] = max(1, min(1000, int(out["snapshot_threshold"])))
    return out


def save(changes: dict) -> dict:
    current = load()
    for key, value in changes.items():
        if key in DEFAULTS and type(value) is type(DEFAULTS[key]):
            current[key] = value
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(current, indent=2))
    tmp.replace(p)
    return load()
