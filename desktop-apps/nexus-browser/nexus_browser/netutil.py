"""Helpers without Qt dependencies: local-host detection and unique download names."""

from __future__ import annotations

import time
from pathlib import Path

_LOCAL_SUFFIXES = (".local", ".lan", ".home.arpa", ".internal", ".test", ".localhost")


def is_local_host(host: str) -> bool:
    if host in ("localhost", "") or host.endswith(_LOCAL_SUFFIXES):
        return True
    parts = host.split(".")
    if len(parts) == 4 and all(p.isdigit() for p in parts):
        a, b = int(parts[0]), int(parts[1])
        return a in (10, 127) or (a == 192 and b == 168) or (a == 172 and 16 <= b <= 31) or (a == 169 and b == 254)
    return ":" in host  # IPv6 literal: leave alone


def _unique(folder: Path, name: str) -> Path:
    name = Path(name).name or "download"
    p = folder / name
    if not p.exists() and not (folder / (name + ".held")).exists():
        return p
    stem, _, suffix = name.partition(".")
    ext = f".{suffix}" if suffix else ""
    for i in range(2, 1000):
        cand = folder / f"{stem} ({i}){ext}"
        if not cand.exists() and not (folder / (cand.name + ".held")).exists():
            return cand
    return folder / f"{stem}-{int(time.time())}{ext}"
