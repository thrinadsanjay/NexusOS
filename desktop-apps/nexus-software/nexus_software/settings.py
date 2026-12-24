"""Nexus Software preferences (~/.config/nexusos/software.json).

APT is always the source. Flathub and the Snap Store stay off until the user turns them on in
Sources; online extras (screenshots, ratings) can be turned off.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "flathub": False,
    "snap": False,
    "online_extras": True,  # screenshots and ODRS ratings
    "nexus_apps": True,
}


def path() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "nexusos" / "software.json"


def load() -> dict[str, Any]:
    data = dict(DEFAULTS)
    try:
        stored = json.loads(path().read_text())
        if isinstance(stored, dict):
            data.update({k: stored[k] for k in DEFAULTS if k in stored and isinstance(stored[k], type(DEFAULTS[k]))})
    except (OSError, ValueError):
        pass
    return data


def save(values: dict[str, Any]) -> dict[str, Any]:
    data = load()
    data.update({k: v for k, v in values.items() if k in DEFAULTS and isinstance(v, type(DEFAULTS[k]))})
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(p)
    return data
