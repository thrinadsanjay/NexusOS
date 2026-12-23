"""Browser data that is not the web engine's own: settings, bookmarks, history, site permissions,
downloads, pinned sites, protection statistics and the last session.

One SQLite file under $XDG_DATA_HOME/nexus-browser (mode 0600). Passwords are never stored
here: they live in KDE Wallet through the Secret Service (see passwords.py). Nothing here
imports Qt, so it is tested on its own.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

DEFAULTS: dict[str, Any] = {
    "search_engine": "duckduckgo",
    "startup": "restore",  # restore | newtab
    "theme": "system",  # system | dark | light | contrast
    "accent": "#31C6BD",
    "tab_layout": "horizontal",  # horizontal | vertical
    "bookmarks_bar": "newtab",  # never | newtab | always
    "zoom": 1.0,
    "dark_pages": False,
    "compact": False,
    "block_trackers": True,
    "https_upgrade": True,
    "do_not_track": True,
    "third_party_cookies": False,
    "save_passwords": True,
    "download_dir": "",
    "ask_download": False,
    "clear_on_exit": False,
    "javascript": True,
    "pdf_viewer": True,
    "show_nexus_apps": True,
    "spellcheck": True,
    "languages": "en-US,en",
    "adblock_updated": 0.0,
}
PERMISSIONS = ("camera", "microphone", "location", "notifications", "popups", "screen", "clipboard")
PERMISSION_VALUES = ("ask", "allow", "block")
BAR, OTHER = 1, 2  # bookmark folders that always exist

_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bookmarks (
    id INTEGER PRIMARY KEY, parent INTEGER NOT NULL, folder INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL, url TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL DEFAULT 0, added REAL NOT NULL);
CREATE INDEX IF NOT EXISTS bookmarks_url ON bookmarks(url);
CREATE TABLE IF NOT EXISTS history (
    url TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', visits INTEGER NOT NULL DEFAULT 1, last_visit REAL NOT NULL);
CREATE INDEX IF NOT EXISTS history_last ON history(last_visit);
CREATE TABLE IF NOT EXISTS site_settings (host TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
    PRIMARY KEY(host, key));
CREATE TABLE IF NOT EXISTS downloads (
    id INTEGER PRIMARY KEY, url TEXT NOT NULL, path TEXT NOT NULL, state TEXT NOT NULL, size INTEGER NOT NULL DEFAULT 0,
    started REAL NOT NULL, risk TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS pinned (url TEXT PRIMARY KEY, title TEXT NOT NULL, position INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS stats (day TEXT PRIMARY KEY, blocked INTEGER NOT NULL DEFAULT 0,
    pages INTEGER NOT NULL DEFAULT 0, https INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS session (id INTEGER PRIMARY KEY CHECK (id = 1), data TEXT NOT NULL);
"""


def data_dir() -> Path:
    base = os.environ.get("NEXUS_BROWSER_DATA") or os.path.join(
        os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "nexus-browser"
    )
    path = Path(base)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def cache_dir() -> Path:
    base = os.environ.get("NEXUS_BROWSER_CACHE") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "nexus-browser"
    )
    path = Path(base)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def host_of(url: str) -> str:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _today() -> str:
    return time.strftime("%Y-%m-%d")


class Store:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else data_dir() / "browser.db"
        new = not self.path.exists()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None)
        if new:
            os.chmod(self.path, 0o600)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(_SCHEMA)
        for fid, title in ((BAR, "Bookmarks bar"), (OTHER, "Other bookmarks")):
            self._db.execute(
                "INSERT OR IGNORE INTO bookmarks(id, parent, folder, title, added) VALUES (?, 0, 1, ?, ?)",
                (fid, title, time.time()),
            )

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _q(self, sql: str, args: tuple | list = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, tuple(args)).fetchall()

    # settings -----------------------------------------------------------------------------
    def setting(self, key: str) -> Any:
        rows = self._q("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(rows[0]["value"]) if rows else DEFAULTS.get(key)

    def set_setting(self, key: str, value: Any) -> None:
        if key not in DEFAULTS:
            raise KeyError(key)
        self._q("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, json.dumps(value)))

    def settings(self) -> dict[str, Any]:
        out = dict(DEFAULTS)
        for r in self._q("SELECT key, value FROM settings"):
            if r["key"] in DEFAULTS:
                out[r["key"]] = json.loads(r["value"])
        return out

    # history ------------------------------------------------------------------------------
    def add_visit(self, url: str, title: str = "") -> None:
        if not url or url.startswith(("nexus:", "about:", "data:", "view-source:", "chrome:", "devtools:")):
            return
        now = time.time()
        self._q(
            "INSERT INTO history(url, title, visits, last_visit) VALUES (?, ?, 1, ?) "
            "ON CONFLICT(url) DO UPDATE SET visits=visits+1, last_visit=excluded.last_visit, "
            "title=CASE WHEN excluded.title<>'' THEN excluded.title ELSE title END",
            (url, title, now),
        )
        self._q(
            "INSERT INTO stats(day, pages, https) VALUES (?, 1, ?) "
            "ON CONFLICT(day) DO UPDATE SET pages=pages+1, https=https+excluded.https",
            (_today(), 1 if url.startswith("https://") else 0),
        )

    def set_title(self, url: str, title: str) -> None:
        if title:
            self._q("UPDATE history SET title=? WHERE url=?", (title, url))

    def history(self, query: str = "", limit: int = 300) -> list[dict[str, Any]]:
        if query:
            like = f"%{query}%"
            rows = self._q(
                "SELECT * FROM history WHERE url LIKE ? OR title LIKE ? ORDER BY last_visit DESC LIMIT ?",
                (like, like, limit),
            )
        else:
            rows = self._q("SELECT * FROM history ORDER BY last_visit DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def suggest(self, text: str, limit: int = 6) -> list[dict[str, Any]]:
        """Address-bar completions: bookmarks first, then often and recently visited pages."""
        if not text.strip():
            return []
        like = f"%{text.strip()}%"
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for r in self._q(
            "SELECT title, url FROM bookmarks WHERE folder=0 AND (url LIKE ? OR title LIKE ?) LIMIT ?",
            (like, like, limit),
        ):
            seen.add(r["url"])
            out.append({"title": r["title"], "url": r["url"], "kind": "bookmark"})
        for r in self._q(
            "SELECT title, url FROM history WHERE url LIKE ? OR title LIKE ? "
            "ORDER BY visits * 2 + (last_visit > ?) * 10 DESC, last_visit DESC LIMIT ?",
            (like, like, time.time() - 7 * 86400, limit * 2),
        ):
            if r["url"] not in seen:
                seen.add(r["url"])
                out.append({"title": r["title"], "url": r["url"], "kind": "history"})
        return out[:limit]

    def delete_history(self, url: str = "", since: float | None = None) -> int:
        """One page, everything since ``since`` (epoch seconds), or all history."""
        with self._lock:
            if url:
                cur = self._db.execute("DELETE FROM history WHERE url=?", (url,))
            elif since is not None:
                cur = self._db.execute("DELETE FROM history WHERE last_visit>=?", (since,))
            else:
                cur = self._db.execute("DELETE FROM history")
            return cur.rowcount

    def top_sites(self, limit: int = 8) -> list[dict[str, Any]]:
        pinned = [dict(r) | {"pinned": True} for r in self._q("SELECT url, title FROM pinned ORDER BY position")]
        hosts = {host_of(p["url"]) for p in pinned}
        for r in self._q("SELECT url, title, visits FROM history ORDER BY visits DESC, last_visit DESC LIMIT 200"):
            if len(pinned) >= limit:
                break
            h = host_of(r["url"])
            if h and h not in hosts:
                hosts.add(h)
                pinned.append({"url": r["url"], "title": r["title"] or h, "pinned": False})
        return pinned[:limit]

    def pin(self, url: str, title: str) -> None:
        n = self._q("SELECT COALESCE(MAX(position), -1) + 1 n FROM pinned")[0]["n"]
        self._q("INSERT OR REPLACE INTO pinned(url, title, position) VALUES (?, ?, ?)", (url, title, n))

    def unpin(self, url: str) -> None:
        self._q("DELETE FROM pinned WHERE url=?", (url,))

    # bookmarks ----------------------------------------------------------------------------
    def bookmark_of(self, url: str) -> int:
        rows = self._q("SELECT id FROM bookmarks WHERE folder=0 AND url=? LIMIT 1", (url,))
        return rows[0]["id"] if rows else 0

    def add_bookmark(self, url: str, title: str, parent: int = BAR, folder: bool = False) -> int:
        if not folder and not url:
            raise ValueError("a bookmark needs a URL")
        n = self._q("SELECT COALESCE(MAX(position), -1) + 1 n FROM bookmarks WHERE parent=?", (parent,))[0]["n"]
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO bookmarks(parent, folder, title, url, position, added) VALUES (?, ?, ?, ?, ?, ?)",
                (parent, 1 if folder else 0, title or url, url, n, time.time()),
            )
            return int(cur.lastrowid or 0)

    def update_bookmark(self, bid: int, title: str | None = None, url: str | None = None, parent: int | None = None):
        if title is not None:
            self._q("UPDATE bookmarks SET title=? WHERE id=?", (title, bid))
        if url is not None:
            self._q("UPDATE bookmarks SET url=? WHERE id=? AND folder=0", (url, bid))
        if parent is not None and parent != bid:
            self._q("UPDATE bookmarks SET parent=? WHERE id=?", (parent, bid))

    def remove_bookmark(self, bid: int) -> None:
        if bid in (BAR, OTHER):
            return
        children = [r["id"] for r in self._q("SELECT id FROM bookmarks WHERE parent=?", (bid,))]
        for child in children:
            self.remove_bookmark(child)
        self._q("DELETE FROM bookmarks WHERE id=?", (bid,))

    def bookmarks(self, parent: int = BAR) -> list[dict[str, Any]]:
        rows = self._q("SELECT * FROM bookmarks WHERE parent=? ORDER BY position, id", (parent,))
        return [dict(r) | {"folder": bool(r["folder"])} for r in rows]

    def all_bookmarks(self, query: str = "") -> list[dict[str, Any]]:
        like = f"%{query}%"
        rows = self._q(
            "SELECT b.*, p.title AS folder_title FROM bookmarks b LEFT JOIN bookmarks p ON p.id=b.parent "
            "WHERE b.folder=0 AND (b.title LIKE ? OR b.url LIKE ?) ORDER BY b.added DESC",
            (like, like),
        )
        return [dict(r) for r in rows]

    def folders(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self._q("SELECT id, title, parent FROM bookmarks WHERE folder=1 ORDER BY id")]

    # site settings ------------------------------------------------------------------------
    def site_setting(self, host: str, key: str, default: str = "ask") -> str:
        rows = self._q("SELECT value FROM site_settings WHERE host=? AND key=?", (host, key))
        return rows[0]["value"] if rows else default

    def set_site_setting(self, host: str, key: str, value: str) -> None:
        if not host:
            return
        if key in PERMISSIONS and value not in PERMISSION_VALUES:
            raise ValueError(value)
        if value in ("", "ask") and key in PERMISSIONS:
            self._q("DELETE FROM site_settings WHERE host=? AND key=?", (host, key))
        else:
            self._q("INSERT OR REPLACE INTO site_settings(host, key, value) VALUES (?, ?, ?)", (host, key, value))

    def site_settings(self, host: str) -> dict[str, str]:
        out = dict.fromkeys(PERMISSIONS, "ask")
        out.update(
            {r["key"]: r["value"] for r in self._q("SELECT key, value FROM site_settings WHERE host=?", (host,))}
        )
        return out

    def sites_with_settings(self) -> list[dict[str, Any]]:
        rows = self._q("SELECT host, key, value FROM site_settings ORDER BY host, key")
        sites: dict[str, dict[str, str]] = {}
        for r in rows:
            sites.setdefault(r["host"], {})[r["key"]] = r["value"]
        return [{"host": h, "settings": s} for h, s in sites.items()]

    def forget_site(self, host: str) -> None:
        self._q("DELETE FROM site_settings WHERE host=?", (host,))

    # downloads ----------------------------------------------------------------------------
    def add_download(self, url: str, path: str, risk: str = "") -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO downloads(url, path, state, started, risk) VALUES (?, ?, 'progress', ?, ?)",
                (url, path, time.time(), risk),
            )
            return int(cur.lastrowid or 0)

    def finish_download(self, did: int, state: str, size: int = 0) -> None:
        self._q("UPDATE downloads SET state=?, size=? WHERE id=?", (state, size, did))

    def downloads(self, limit: int = 100) -> list[dict[str, Any]]:
        return [dict(r) for r in self._q("SELECT * FROM downloads ORDER BY started DESC LIMIT ?", (limit,))]

    def clear_downloads(self) -> None:
        self._q("DELETE FROM downloads WHERE state<>'progress'")

    # protection statistics ----------------------------------------------------------------
    def count_blocked(self, n: int = 1) -> None:
        self._q(
            "INSERT INTO stats(day, blocked) VALUES (?, ?) "
            "ON CONFLICT(day) DO UPDATE SET blocked=blocked+excluded.blocked",
            (_today(), n),
        )

    def week_stats(self) -> dict[str, int]:
        since = time.strftime("%Y-%m-%d", time.localtime(time.time() - 6 * 86400))
        r = self._q(
            "SELECT COALESCE(SUM(blocked),0) b, COALESCE(SUM(pages),0) p, COALESCE(SUM(https),0) h "
            "FROM stats WHERE day>=?",
            (since,),
        )[0]
        return {"blocked": r["b"], "pages": r["p"], "https_percent": round(100 * r["h"] / r["p"]) if r["p"] else 100}

    # session ------------------------------------------------------------------------------
    def save_session(self, tabs: list[dict[str, Any]]) -> None:
        clean = [
            {k: t.get(k) for k in ("url", "title", "pinned", "group")}
            for t in tabs
            if t.get("url") and not str(t.get("url")).startswith(("data:", "view-source:"))
        ]
        self._q("INSERT OR REPLACE INTO session(id, data) VALUES (1, ?)", (json.dumps(clean),))

    def session(self) -> list[dict[str, Any]]:
        rows = self._q("SELECT data FROM session WHERE id=1")
        try:
            data = json.loads(rows[0]["data"]) if rows else []
        except ValueError:
            return []
        return [t for t in data if isinstance(t, dict) and isinstance(t.get("url"), str)]

    def clear_browsing_data(self, history: bool = True, downloads: bool = True) -> None:
        if history:
            self.delete_history()
            self._q("DELETE FROM session")
        if downloads:
            self.clear_downloads()
