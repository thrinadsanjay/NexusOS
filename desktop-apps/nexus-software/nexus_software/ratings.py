"""Star ratings from the Open Desktop Ratings Service (aggregate counts only).

One anonymous GET for the whole table, cached for a week. No user id, no reviews are sent.
Turned off together with screenshots by Settings → "Load screenshots and ratings".
"""

from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

from nexus_software.appstream import app_key, cache_dir

URL = "https://odrs.gnome.org/1.0/reviews/api/ratings"
MAX_AGE = 7 * 24 * 3600
MAX_BYTES = 32 * 1024 * 1024


def _file() -> Path:
    return cache_dir() / "ratings.json"


def summarize(raw: dict) -> dict[str, dict]:
    """{app key: {"stars": 4.4, "count": 1284}} from ODRS star1..star5 counts."""
    out: dict[str, dict] = {}
    for app_id, r in raw.items():
        if not isinstance(r, dict):
            continue
        counts = [int(r.get(f"star{i}", 0) or 0) for i in range(1, 6)]
        total = sum(counts)
        if total < 3:  # too few votes to mean anything
            continue
        stars = sum((i + 1) * c for i, c in enumerate(counts)) / total
        out[app_key(app_id)] = {"stars": round(stars, 1), "count": total}
    return out


def load(fetch: bool = True, now: float | None = None) -> dict[str, dict]:
    now = time.time() if now is None else now
    path = _file()
    cached: dict = {}
    try:
        cached = json.loads(path.read_text())
        if now - cached.get("time", 0) < MAX_AGE:
            return cached.get("ratings", {})
    except (OSError, ValueError):
        pass
    if not fetch:
        return cached.get("ratings", {})
    try:
        req = urllib.request.Request(URL, headers={"User-Agent": "nexus-software"})
        with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310
            ratings = summarize(json.loads(resp.read(MAX_BYTES)))
    except (OSError, ValueError):
        return cached.get("ratings", {})
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"time": now, "ratings": ratings}))
    except OSError:
        pass
    return ratings
