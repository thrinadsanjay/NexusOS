"""Per-user media library: resume positions, recent files, watched folders, scanned items.

One SQLite file under $XDG_DATA_HOME/nexus-media (mode 0600). Nothing here imports Qt,
so the logic is testable without a display. Folder scans read only file names and sizes;
durations, tags and thumbnails are filled in later by ``probe`` (ffprobe) in a worker.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import threading
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

VIDEO_EXT = {
    ".mp4",
    ".mkv",
    ".webm",
    ".avi",
    ".mov",
    ".m4v",
    ".mpg",
    ".mpeg",
    ".ts",
    ".m2ts",
    ".wmv",
    ".flv",
    ".ogv",
    ".3gp",
}
AUDIO_EXT = {".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".wav", ".wma", ".alac", ".ape", ".wv", ".mka"}
SUB_EXT = {".srt", ".ass", ".ssa", ".vtt", ".sub"}
MAX_SCAN = 20000  # files per folder scan: a runaway home directory must not freeze the library
RESUME_MIN_SECONDS = 60  # short clips always start from the beginning
RESUME_MIN_AUDIO_SECONDS = 1200  # songs start from the beginning; audiobooks and podcasts resume
WATCHED_FRACTION = 0.95

_SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    path TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, folder TEXT NOT NULL,
    size INTEGER NOT NULL DEFAULT 0, mtime REAL NOT NULL DEFAULT 0, added REAL NOT NULL,
    duration REAL NOT NULL DEFAULT 0, artist TEXT NOT NULL DEFAULT '', album TEXT NOT NULL DEFAULT '',
    track INTEGER NOT NULL DEFAULT 0, info TEXT NOT NULL DEFAULT '', probed INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS items_kind ON items(kind, added);
CREATE TABLE IF NOT EXISTS progress (
    path TEXT PRIMARY KEY, position REAL NOT NULL, duration REAL NOT NULL, watched INTEGER NOT NULL,
    updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS folders (path TEXT PRIMARY KEY, kind TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS favourites (path TEXT PRIMARY KEY, added REAL NOT NULL);
"""

DEFAULTS: dict[str, Any] = {
    "resume": True,
    "hwdec": True,
    "volume": 80,
    "sub_scale": 1.0,
    "sub_style": "box",  # none | box | outline
    "sub_auto": True,
    "audio_lang": "",
    "sub_lang": "",
    "eq_on": False,
    "eq_bass": 0,
    "eq_treble": 0,
    "replaygain": "album",  # no | track | album
    "screenshot_dir": "",
    "controls_hide_ms": 2000,
    "dark": None,  # None: follow the NexusOS setting
}


def data_dir() -> Path:
    base = os.environ.get("NEXUS_MEDIA_DATA") or os.path.join(
        os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "nexus-media"
    )
    path = Path(base)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def cache_dir() -> Path:
    base = os.environ.get("NEXUS_MEDIA_CACHE") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "nexus-media"
    )
    path = Path(base)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def kind_of(path: str | Path) -> str:
    ext = Path(path).suffix.lower()
    if ext in VIDEO_EXT:
        return "video"
    if ext in AUDIO_EXT:
        return "audio"
    return ""


def is_url(text: str) -> bool:
    return (
        text.split("://", 1)[0].lower() in {"http", "https", "rtsp", "rtmp", "rtmps", "mms", "srt", "udp", "ftp"}
        and "://" in text
    )


def nice_title(path: str) -> str:
    if is_url(path):
        return path.split("://", 1)[1].split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1] or path
    stem = Path(path).stem
    return stem.replace("_", " ").replace(".", " ").strip() or Path(path).name


def fmt_time(seconds: float | None) -> str:
    if seconds is None or seconds != seconds or seconds < 0:  # None, NaN or negative
        return "--:--"
    s = int(seconds)
    h, m, sec = s // 3600, s % 3600 // 60, s % 60
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


class Library:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or data_dir() / "library.db"
        new = not self.path.exists()
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None)
        if new:
            os.chmod(self.path, 0o600)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _q(self, sql: str, args: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            cur = self._db.execute(sql, tuple(args))
            cur.row_factory = sqlite3.Row
            return cur.fetchall()

    # settings ---------------------------------------------------------------------------------
    def setting(self, key: str) -> Any:
        rows = self._q("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(rows[0]["value"]) if rows else DEFAULTS.get(key)

    def set_setting(self, key: str, value: Any) -> None:
        if key not in DEFAULTS:
            raise KeyError(key)
        self._q("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, json.dumps(value)))

    def settings(self) -> dict[str, Any]:
        return {k: self.setting(k) for k in DEFAULTS}

    # progress / resume ------------------------------------------------------------------------
    def save_progress(self, path: str, position: float | None, duration: float | None) -> None:
        if not path or not duration or duration <= 0 or position is None:
            return
        watched = position >= duration * WATCHED_FRACTION or duration - position < 20
        self._q(
            "INSERT OR REPLACE INTO progress(path, position, duration, watched, updated) VALUES (?,?,?,?,?)",
            (path, 0.0 if watched else max(0.0, position), duration, int(watched), time.time()),
        )

    def resume_position(self, path: str) -> float:
        rows = self._q("SELECT position, duration, watched FROM progress WHERE path=?", (path,))
        minimum = RESUME_MIN_AUDIO_SECONDS if kind_of(path) == "audio" else RESUME_MIN_SECONDS
        if not rows or rows[0]["watched"] or rows[0]["duration"] < minimum:
            return 0.0
        pos = rows[0]["position"]
        return pos if pos >= 5 else 0.0

    def progress(self, path: str) -> dict[str, Any]:
        rows = self._q("SELECT position, duration, watched FROM progress WHERE path=?", (path,))
        if not rows:
            return {"position": 0.0, "duration": 0.0, "watched": False, "fraction": 0.0}
        r = rows[0]
        frac = 1.0 if r["watched"] else (r["position"] / r["duration"] if r["duration"] else 0.0)
        return {"position": r["position"], "duration": r["duration"], "watched": bool(r["watched"]), "fraction": frac}

    def forget_progress(self, path: str) -> None:
        self._q("DELETE FROM progress WHERE path=?", (path,))

    def continue_watching(self, limit: int = 12) -> list[dict[str, Any]]:
        rows = self._q(
            "SELECT p.path, p.position, p.duration, p.updated FROM progress p WHERE p.watched=0 AND p.position>0 "
            "ORDER BY p.updated DESC LIMIT ?",
            (limit * 2,),
        )
        out = []
        for r in rows:
            if not is_url(r["path"]) and (kind_of(r["path"]) != "video" or not os.path.exists(r["path"])):
                continue  # music is not "watching"; files that were moved or deleted drop out
            item = self.item(r["path"]) or self._bare(r["path"])
            item.update(
                position=r["position"],
                duration=r["duration"] or item["duration"],
                fraction=r["position"] / r["duration"] if r["duration"] else 0,
                left=fmt_time(r["duration"] - r["position"]),
            )
            out.append(item)
        return out[:limit]

    # recent -------------------------------------------------------------------------------------
    def touch(self, path: str) -> None:
        """Remember a file that was opened (adds it to the library when it is not in a folder)."""
        if is_url(path):
            return
        p = Path(path)
        kind = kind_of(p)
        if not kind or not p.is_file():
            return
        st = p.stat()
        self._q(
            "INSERT OR IGNORE INTO items(path, kind, title, folder, size, mtime, added) VALUES (?,?,?,?,?,?,?)",
            (str(p), kind, nice_title(str(p)), str(p.parent), st.st_size, st.st_mtime, time.time()),
        )

    # folders and scanning ------------------------------------------------------------------------
    def folders(self) -> list[dict[str, Any]]:
        out = []
        for r in self._q("SELECT path, kind FROM folders ORDER BY path"):
            counts = self._q(
                "SELECT kind, COUNT(*) n, COALESCE(SUM(size),0) s FROM items "
                "WHERE folder=? OR substr(folder, 1, ?)=? GROUP BY kind",
                (r["path"], len(r["path"].rstrip("/")) + 1, r["path"].rstrip("/") + "/"),
            )
            c = {x["kind"]: (x["n"], x["s"]) for x in counts}
            out.append(
                {
                    "path": r["path"],
                    "name": _home_short(r["path"]),
                    "kind": r["kind"],
                    "videos": c.get("video", (0, 0))[0],
                    "tracks": c.get("audio", (0, 0))[0],
                    "bytes": sum(v[1] for v in c.values()),
                    "exists": os.path.isdir(r["path"]),
                }
            )
        return out

    def add_folder(self, path: str) -> int:
        p = Path(path).expanduser().resolve()
        if not p.is_dir():
            raise ValueError(f"{p} is not a folder")
        kind = "music" if "music" in p.name.lower() else "videos"
        self._q("INSERT OR REPLACE INTO folders(path, kind) VALUES (?, ?)", (str(p), kind))
        return self.scan(str(p))

    def remove_folder(self, path: str) -> None:
        self._q("DELETE FROM folders WHERE path=?", (path,))
        self._q("DELETE FROM items WHERE folder=? OR folder LIKE ?", (path, path.rstrip("/") + "/%"))

    def scan(self, folder: str) -> int:
        """Add new media files under ``folder`` and drop ones that disappeared. Returns files seen."""
        root = Path(folder)
        seen: set[str] = set()
        rows = []
        now = time.time()
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for name in filenames:
                if name.startswith("."):
                    continue
                kind = kind_of(name)
                if not kind:
                    continue
                full = os.path.join(dirpath, name)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                seen.add(full)
                rows.append((full, kind, nice_title(full), dirpath, st.st_size, st.st_mtime, now))
                if len(seen) >= MAX_SCAN:
                    break
            if len(seen) >= MAX_SCAN:
                break
        with self._lock:
            self._db.execute("BEGIN")
            self._db.executemany(
                "INSERT OR IGNORE INTO items(path, kind, title, folder, size, mtime, added) VALUES (?,?,?,?,?,?,?)",
                rows,
            )
            known = [
                r[0]
                for r in self._db.execute(
                    "SELECT path FROM items WHERE folder=? OR folder LIKE ?", (str(root), str(root).rstrip("/") + "/%")
                )
            ]
            gone = [(p,) for p in known if p not in seen]
            self._db.executemany("DELETE FROM items WHERE path=?", gone)
            self._db.execute("COMMIT")
        return len(seen)

    def rescan_all(self) -> int:
        return sum(self.scan(f["path"]) for f in self.folders() if f["exists"])

    # items ------------------------------------------------------------------------------------
    def _bare(self, path: str) -> dict[str, Any]:
        return {
            "path": path,
            "kind": kind_of(path) or ("video" if is_url(path) else ""),
            "title": nice_title(path),
            "folder": "" if is_url(path) else str(Path(path).parent),
            "duration": 0.0,
            "artist": "",
            "album": "",
            "track": 0,
            "info": "",
            "size": 0,
        }

    def _row(self, r: sqlite3.Row) -> dict[str, Any]:
        d = dict(r)
        d.pop("probed", None)
        prog = self.progress(d["path"])
        d["fraction"] = prog["fraction"]
        d["watched"] = prog["watched"]
        d["length"] = fmt_time(d["duration"]) if d["duration"] else ""
        return d

    def item(self, path: str) -> dict[str, Any] | None:
        rows = self._q("SELECT * FROM items WHERE path=?", (path,))
        return self._row(rows[0]) if rows else None

    def items(self, kind: str = "", query: str = "", limit: int = 500, order: str = "added") -> list[dict[str, Any]]:
        sql = "SELECT * FROM items WHERE 1=1"
        args: list[Any] = []
        if kind:
            sql += " AND kind=?"
            args.append(kind)
        if query:
            sql += " AND (title LIKE ? OR artist LIKE ? OR album LIKE ?)"
            like = f"%{query}%"
            args += [like, like, like]
        sql += {
            "added": " ORDER BY added DESC, title",
            "title": " ORDER BY title COLLATE NOCASE",
            "album": " ORDER BY artist COLLATE NOCASE, album COLLATE NOCASE, track, title",
        }.get(order, " ORDER BY added DESC")
        sql += " LIMIT ?"
        args.append(limit)
        return [self._row(r) for r in self._q(sql, args)]

    def albums(self) -> list[dict[str, Any]]:
        rows = self._q(
            "SELECT album, artist, COUNT(*) n, SUM(duration) d, MIN(path) first FROM items WHERE kind='audio' "
            "GROUP BY album, artist ORDER BY artist COLLATE NOCASE, album COLLATE NOCASE"
        )
        return [
            {
                "album": r["album"] or "Unknown album",
                "artist": r["artist"] or "Unknown artist",
                "tracks": r["n"],
                "length": fmt_time(r["d"] or 0),
                "first": r["first"],
                "key": f"{r['artist']}\x1f{r['album']}",
            }
            for r in rows
        ]

    def album_tracks(self, key: str) -> list[dict[str, Any]]:
        artist, _, album = key.partition("\x1f")
        rows = self._q(
            "SELECT * FROM items WHERE kind='audio' AND artist=? AND album=? ORDER BY track, title", (artist, album)
        )
        return [self._row(r) for r in rows]

    def unprobed(self, limit: int = 50) -> list[str]:
        return [r["path"] for r in self._q("SELECT path FROM items WHERE probed=0 LIMIT ?", (limit,))]

    def set_probe(self, path: str, data: dict[str, Any]) -> None:
        self._q(
            "UPDATE items SET duration=?, artist=?, album=?, track=?, info=?, title=?, probed=1 WHERE path=?",
            (
                float(data.get("duration") or 0),
                data.get("artist", ""),
                data.get("album", ""),
                int(data.get("track") or 0),
                data.get("info", ""),
                data.get("title") or nice_title(path),
                path,
            ),
        )

    # favourites ---------------------------------------------------------------------------------
    def is_favourite(self, path: str) -> bool:
        return bool(self._q("SELECT 1 FROM favourites WHERE path=?", (path,)))

    def set_favourite(self, path: str, on: bool) -> None:
        if on:
            self._q("INSERT OR IGNORE INTO favourites(path, added) VALUES (?, ?)", (path, time.time()))
        else:
            self._q("DELETE FROM favourites WHERE path=?", (path,))


def _home_short(path: str) -> str:
    home = os.path.expanduser("~")
    return "~" + path[len(home) :] if path == home or path.startswith(home + "/") else path


def probe(path: str, timeout: float = 15) -> dict[str, Any]:
    """Duration, tags and a short format line for one file (ffprobe; {} if unavailable)."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", "--", path],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        ).stdout
        data = json.loads(out or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {}
    fmt = data.get("format", {})
    tags = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
    streams = data.get("streams", [])
    for s in streams:  # Ogg/Opus keep tags on the stream
        for k, v in (s.get("tags") or {}).items():
            tags.setdefault(k.lower(), v)
    video = next(
        (s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")),
        None,
    )
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    info = []
    if video:
        h = int(video.get("height") or 0)
        info.append(f"{h}p" if h else "")
        info.append((video.get("codec_name") or "").upper())
    elif audio:
        info.append((audio.get("codec_name") or "").upper())
        bits = audio.get("bits_per_raw_sample") or audio.get("bits_per_sample")
        if bits and str(bits) not in {"0", ""}:
            info.append(f"{bits}-bit")
    track = str(tags.get("track", "0")).split("/", 1)[0]
    return {
        "duration": float(fmt.get("duration") or 0),
        "title": tags.get("title", ""),
        "artist": tags.get("artist") or tags.get("album_artist", ""),
        "album": tags.get("album", ""),
        "track": int(track) if track.isdigit() else 0,
        "info": " · ".join(x for x in info if x),
    }


COVER_NAMES = (
    "cover.jpg",
    "cover.png",
    "folder.jpg",
    "folder.png",
    "front.jpg",
    "front.png",
    "album.jpg",
    "albumart.jpg",
)


def folder_cover(path: str) -> str:
    """cover.jpg / folder.jpg … next to a music file (case-insensitive), or ""."""
    folder = Path(path).parent
    try:
        names = {n.lower(): n for n in os.listdir(folder)}
    except OSError:
        return ""
    for want in COVER_NAMES:
        if want in names:
            return str(folder / names[want])
    return ""


def _thumb_key(path: str, st: os.stat_result, width: int) -> Path:
    import hashlib

    key = hashlib.sha1(f"{path}\0{st.st_mtime}\0{st.st_size}\0{width}".encode()).hexdigest()  # noqa: S324 - cache key
    return cache_dir() / "thumbs" / f"{key}.jpg"


def cached_thumbnail(path: str, width: int = 400) -> str:
    """The thumbnail if it was already made (never starts ffmpeg)."""
    if kind_of(path) == "audio":
        cover = folder_cover(path)
        if cover:
            return cover
    try:
        out = _thumb_key(path, os.stat(path), width)
    except OSError:
        return ""
    return str(out) if out.exists() else ""


def thumbnail(path: str, seconds: float = 0, width: int = 320, timeout: float = 20) -> str:
    """A cached JPEG frame (or the album cover) for ``path``; "" when none can be made."""
    if kind_of(path) == "audio":
        cover = folder_cover(path)
        if cover:
            return cover
    try:
        st = os.stat(path)
    except OSError:
        return ""
    out = _thumb_key(path, st, width)
    if out.exists():
        return str(out)
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.jpg")
    at = max(0.0, seconds)
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-ss",
        f"{at:.2f}",
        "-i",
        path,
        "-frames:v",
        "1",
        "-vf",
        f"scale={width}:-2",
        "-q:v",
        "4",
        str(tmp),
    ]
    try:
        subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if tmp.exists() and tmp.stat().st_size > 0:
        tmp.replace(out)
        return str(out)
    tmp.unlink(missing_ok=True)
    return ""


def preview_strip(
    path: str, duration: float, count: int = 60, width: int = 192, timeout: float = 120
) -> tuple[str, int]:
    """One image with ``count`` evenly spaced frames side by side, for seek-bar previews.

    Returns (image path, frames) or ("", 0). Decodes keyframes only (-skip_frame nokey), so a
    two-hour film takes a few seconds rather than a full decode.
    """
    import hashlib

    if not duration or duration < 10:
        return "", 0
    try:
        st = os.stat(path)
    except OSError:
        return "", 0
    key = hashlib.sha1(f"{path}\0{st.st_mtime}\0{st.st_size}\0{count}\0{width}".encode()).hexdigest()  # noqa: S324
    out = cache_dir() / "previews" / f"{key}.jpg"
    if out.exists():
        return str(out), count
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.jpg")
    rate = count / duration
    cmd = [
        "ffmpeg", "-v", "error", "-y", "-skip_frame", "nokey", "-i", path, "-an", "-sn",
        "-vf", f"fps={rate:.6f},scale={width}:-2,tile={count}x1", "-frames:v", "1", "-q:v", "5", str(tmp),
    ]  # fmt: skip
    try:
        subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        tmp.unlink(missing_ok=True)
        return "", 0
    if tmp.exists() and tmp.stat().st_size > 0:
        tmp.replace(out)
        return str(out), count
    return "", 0
