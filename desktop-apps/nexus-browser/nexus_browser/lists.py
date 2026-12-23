"""Download and cache the EasyList and EasyPrivacy filter lists (weekly)."""

from __future__ import annotations

import os
import time
import urllib.request
from pathlib import Path

from nexus_browser.adblock import BUILTIN, Blocker
from nexus_browser.store import cache_dir

LISTS = {
    "easylist.txt": "https://easylist.to/easylist/easylist.txt",
    "easyprivacy.txt": "https://easylist.to/easylist/easyprivacy.txt",
}
MAX_AGE = 7 * 86400
MAX_BYTES = 8 * 1024 * 1024


def list_dir() -> Path:
    path = cache_dir() / "filters"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def stale(now: float | None = None) -> bool:
    now = time.time() if now is None else now
    for name in LISTS:
        p = list_dir() / name
        if not p.exists() or now - p.stat().st_mtime > MAX_AGE:
            return True
    return False


def update(timeout: float = 30, opener=urllib.request.urlopen) -> int:
    """Fetch every list; returns how many were updated. A failed fetch keeps the old copy."""
    done = 0
    for name, url in LISTS.items():
        try:
            with opener(url, timeout=timeout) as resp:
                data = resp.read(MAX_BYTES + 1)
        except OSError:
            continue
        if len(data) > MAX_BYTES or not data.lstrip().startswith(b"[Adblock"):
            continue  # not a filter list (captive portal, error page)
        tmp = list_dir() / (name + ".part")
        tmp.write_bytes(data)
        os.replace(tmp, list_dir() / name)
        done += 1
    return done


def load() -> Blocker:
    texts = [BUILTIN]
    for name in LISTS:
        p = list_dir() / name
        if p.exists():
            texts.append(p.read_text(errors="replace"))
    return Blocker.from_text(*texts)
