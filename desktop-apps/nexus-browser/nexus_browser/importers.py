"""Import bookmarks and history from Falkon, Firefox and Chromium-based browsers.

Profiles are only read: each database is copied to a temporary file first (the other browser
may be running and holding a lock). Saved passwords are encrypted with each browser's own key,
so they are imported from a CSV export instead (passwords.import_csv).
"""

from __future__ import annotations

import configparser
import json
import shutil
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from nexus_browser.store import BAR, OTHER, Store

HOME = Path.home


def _chromium_roots() -> dict[str, list[Path]]:
    h = HOME()
    return {
        "chrome": [h / ".config/google-chrome"],
        "chromium": [h / ".config/chromium", h / "snap/chromium/common/chromium"],
        "brave": [h / ".config/BraveSoftware/Brave-Browser"],
        "edge": [h / ".config/microsoft-edge"],
        "vivaldi": [h / ".config/vivaldi"],
    }


NAMES = {"falkon": "Falkon", "firefox": "Firefox", "chrome": "Google Chrome", "chromium": "Chromium",
         "brave": "Brave", "edge": "Microsoft Edge", "vivaldi": "Vivaldi"}  # fmt: skip


def firefox_profiles() -> list[Path]:
    out = []
    for base in (HOME() / ".mozilla/firefox", HOME() / "snap/firefox/common/.mozilla/firefox"):
        ini = base / "profiles.ini"
        if not ini.exists():
            continue
        cp = configparser.ConfigParser(interpolation=None)
        try:
            cp.read(ini)
        except configparser.Error:
            continue
        for sec in cp.sections():
            if not sec.startswith("Profile") or "Path" not in cp[sec]:
                continue
            rel = cp[sec].get("IsRelative", "1") == "1"
            p = base / cp[sec]["Path"] if rel else Path(cp[sec]["Path"])
            if (p / "places.sqlite").exists():
                out.append(p)
    return out


def chromium_profiles(kind: str) -> list[Path]:
    out = []
    for root in _chromium_roots().get(kind, []):
        if not root.is_dir():
            continue
        for p in sorted(root.iterdir()):
            if p.is_dir() and (p.name == "Default" or p.name.startswith("Profile ")) and (p / "History").exists():
                out.append(p)
    return out


def falkon_profiles() -> list[Path]:
    root = HOME() / ".config/falkon/profiles"
    if not root.is_dir():
        return []
    return [p for p in sorted(root.iterdir()) if (p / "bookmarks.json").exists() or (p / "browsedata.db").exists()]


def available() -> list[dict[str, Any]]:
    """Browsers with a profile on this computer."""
    found = []
    for kind, profiles in [("falkon", falkon_profiles()), ("firefox", firefox_profiles())] + [
        (k, chromium_profiles(k)) for k in _chromium_roots()
    ]:
        if profiles:
            found.append({"id": kind, "name": NAMES[kind], "profiles": len(profiles)})
    return found


@contextmanager
def _copy(db: Path) -> Iterator[sqlite3.Connection]:
    with tempfile.TemporaryDirectory(prefix="nexus-import-") as tmp:
        target = Path(tmp) / db.name
        shutil.copy2(db, target)
        for extra in ("-wal", "-shm"):
            side = db.with_name(db.name + extra)
            if side.exists():
                shutil.copy2(side, target.with_name(target.name + extra))
        con = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        try:
            yield con
        finally:
            con.close()


def _folder(store: Store, title: str) -> int:
    for f in store.folders():
        if f["title"] == title and f["parent"] == OTHER:
            return f["id"]
    return store.add_bookmark("", title, parent=OTHER, folder=True)


def _add_unique(store: Store, url: str, title: str, parent: int) -> bool:
    if not url.startswith(("http://", "https://", "file://", "ftp://")) or store.bookmark_of(url):
        return False
    store.add_bookmark(url, title or url, parent=parent)
    return True


def _visit(store: Store, url: str, title: str, visits: int, last: float) -> None:
    if not url.startswith(("http://", "https://")):
        return
    store._q(  # import keeps the other browser's visit counts and dates
        "INSERT INTO history(url, title, visits, last_visit) VALUES (?, ?, ?, ?) ON CONFLICT(url) DO UPDATE SET "
        "visits=visits+excluded.visits, last_visit=MAX(last_visit, excluded.last_visit)",
        (url, title or "", max(1, int(visits or 1)), float(last or 0)),
    )


def import_firefox(store: Store, profile: Path, history: bool = True) -> dict[str, int]:
    counts = {"bookmarks": 0, "history": 0}
    parent = _folder(store, "From Firefox")
    with _copy(profile / "places.sqlite") as con:
        for r in con.execute(
            "SELECT b.title, p.url FROM moz_bookmarks b JOIN moz_places p ON p.id=b.fk "
            "WHERE b.type=1 ORDER BY b.position"
        ):
            counts["bookmarks"] += _add_unique(store, r["url"], r["title"] or "", parent)
        if history:
            for r in con.execute(
                "SELECT url, title, visit_count, last_visit_date FROM moz_places "
                "WHERE visit_count>0 AND last_visit_date IS NOT NULL ORDER BY last_visit_date DESC LIMIT 20000"
            ):
                _visit(store, r["url"], r["title"], r["visit_count"], (r["last_visit_date"] or 0) / 1e6)
                counts["history"] += 1
    return counts


def _walk_chromium(node: dict[str, Any]) -> Iterator[tuple[str, str]]:
    if node.get("type") == "url":
        yield node.get("url", ""), node.get("name", "")
    for child in node.get("children", []) or []:
        yield from _walk_chromium(child)


def import_chromium(store: Store, profile: Path, name: str = "Chrome", history: bool = True) -> dict[str, int]:
    counts = {"bookmarks": 0, "history": 0}
    bm = profile / "Bookmarks"
    if bm.exists():
        parent = _folder(store, f"From {name}")
        try:
            roots = json.loads(bm.read_text(errors="replace")).get("roots", {})
        except ValueError:
            roots = {}
        for key in ("bookmark_bar", "other", "synced"):
            for url, title in _walk_chromium(roots.get(key, {})):
                counts["bookmarks"] += _add_unique(store, url, title, BAR if key == "bookmark_bar" else parent)
    if history and (profile / "History").exists():
        with _copy(profile / "History") as con:
            for r in con.execute(
                "SELECT url, title, visit_count, last_visit_time FROM urls ORDER BY last_visit_time DESC LIMIT 20000"
            ):
                # WebKit epoch: microseconds since 1601-01-01
                _visit(store, r["url"], r["title"], r["visit_count"], (r["last_visit_time"] or 0) / 1e6 - 11644473600)
                counts["history"] += 1
    return counts


def import_falkon(store: Store, profile: Path, history: bool = True) -> dict[str, int]:
    counts = {"bookmarks": 0, "history": 0}
    bm = profile / "bookmarks.json"
    if bm.exists():
        parent = _folder(store, "From Falkon")
        try:
            roots = json.loads(bm.read_text(errors="replace")).get("roots", {})
        except ValueError:
            roots = {}
        for key, node in roots.items():
            for url, title in _walk_chromium(node if isinstance(node, dict) else {}):
                counts["bookmarks"] += _add_unique(store, url, title, BAR if key == "bookmark_bar" else parent)
    db = profile / "browsedata.db"
    if history and db.exists():
        with _copy(db) as con:
            try:
                rows = con.execute(
                    "SELECT url, title, count, date FROM history ORDER BY date DESC LIMIT 20000"
                ).fetchall()
            except sqlite3.Error:
                rows = []
            for r in rows:
                _visit(store, r["url"], r["title"], r["count"], (r["date"] or 0) / 1000)
                counts["history"] += 1
    return counts


def import_from(store: Store, browser: str, history: bool = True) -> dict[str, int]:
    total = {"bookmarks": 0, "history": 0}
    if browser == "firefox":
        jobs = [lambda p=p: import_firefox(store, p, history) for p in firefox_profiles()]
    elif browser == "falkon":
        jobs = [lambda p=p: import_falkon(store, p, history) for p in falkon_profiles()]
    elif browser in _chromium_roots():
        jobs = [lambda p=p: import_chromium(store, p, NAMES[browser], history) for p in chromium_profiles(browser)]
    else:
        raise ValueError(browser)
    for job in jobs:
        for k, v in job().items():
            total[k] += v
    return total
