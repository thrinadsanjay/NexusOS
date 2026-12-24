"""Library pages for QML: Home, Videos, Music and Folders, plus a background worker that
fills in durations, tags and thumbnails (ffprobe/ffmpeg, one file at a time, low priority)."""

from __future__ import annotations

import contextlib
import os
import queue
import threading
from typing import Any

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from nexus_media import library as lib
from nexus_media.library import Library


class Browse(QObject):
    changed = Signal()
    busyChanged = Signal()
    _work_done = Signal()

    def __init__(self, library: Library, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.lib = library
        self._query = ""
        self._album = ""
        self._busy = False
        self._thumbs: dict[str, str] = {}
        self._jobs: queue.Queue[tuple[str, str]] = queue.Queue()
        self._queued: set[str] = set()
        self._worker: threading.Thread | None = None
        self._refresh = QTimer(self, singleShot=True, interval=400, timeout=self.changed.emit)
        self._work_done.connect(self._refresh.start, Qt.QueuedConnection)

    # background work -----------------------------------------------------------------------------
    def _enqueue(self, kind: str, path: str) -> None:
        key = f"{kind}:{path}"
        if key in self._queued:
            return
        self._queued.add(key)
        self._jobs.put((kind, path))
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._work, daemon=True, name="nexus-media-library")
            self._worker.start()

    def _work(self) -> None:
        with contextlib.suppress(OSError):
            os.nice(10)  # thumbnails never compete with playback
        while True:
            try:
                kind, path = self._jobs.get(timeout=2)
            except queue.Empty:
                return
            if kind == "probe":
                self.lib.set_probe(path, lib.probe(path) or {})
            else:
                item = self.lib.item(path) or {}
                at = min(30.0, (item.get("duration") or 0) * 0.2) if item.get("kind") == "video" else 0.0
                self._thumbs[path] = lib.thumbnail(path, at, 400)
            self._work_done.emit()

    def _decorate(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        unprobed = set(self.lib.unprobed(500))
        for it in items:
            p = it["path"]
            if p in unprobed:
                self._enqueue("probe", p)
            thumb = self._thumbs.get(p)
            if thumb is None and not lib.is_url(p):
                self._enqueue("thumb", p)
            it["thumb"] = ("file://" + thumb) if thumb else ""
        return items

    # pages ----------------------------------------------------------------------------------------
    @Property("QVariantList", notify=changed)
    def continueWatching(self) -> list[dict[str, Any]]:
        return self._decorate(self.lib.continue_watching())

    @Property("QVariantList", notify=changed)
    def recent(self) -> list[dict[str, Any]]:
        return self._decorate(self.lib.items(limit=12))

    @Property("QVariantList", notify=changed)
    def videos(self) -> list[dict[str, Any]]:
        return self._decorate(self.lib.items("video", self._query, limit=400, order="title"))

    @Property("QVariantList", notify=changed)
    def songs(self) -> list[dict[str, Any]]:
        return self._decorate(self.lib.items("audio", self._query, limit=1000, order="album"))

    @Property("QVariantList", notify=changed)
    def albums(self) -> list[dict[str, Any]]:
        out = self.lib.albums()
        for a in out:
            thumb = self._thumbs.get(a["first"])
            if thumb is None:
                self._enqueue("thumb", a["first"])
            a["thumb"] = ("file://" + thumb) if thumb else ""
        q = self._query.lower()
        return [a for a in out if not q or q in a["album"].lower() or q in a["artist"].lower()]

    @Property("QVariantList", notify=changed)
    def albumTracks(self) -> list[dict[str, Any]]:
        return self.lib.album_tracks(self._album) if self._album else []

    @Property("QVariantList", notify=changed)
    def folders(self) -> list[dict[str, Any]]:
        return self.lib.folders()

    @Property(bool, notify=changed)
    def empty(self) -> bool:
        return not self.lib.items(limit=1) and not self.lib.folders()

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        return self._busy

    @Slot(str)
    def setQuery(self, text: str) -> None:
        self._query = text.strip()
        self.changed.emit()

    @Slot(str)
    def openAlbum(self, key: str) -> None:
        self._album = key
        self.changed.emit()

    @Slot(str, result=str)
    def addFolder(self, target: str) -> str:
        from nexus_media.player import _local

        try:
            n = self.lib.add_folder(_local(target))
        except (ValueError, OSError) as exc:
            return str(exc)
        self.changed.emit()
        return f"{n} files found"

    @Slot(str)
    def removeFolder(self, path: str) -> None:
        self.lib.remove_folder(path)
        self.changed.emit()

    @Slot()
    def rescan(self) -> None:
        self._busy = True
        self.busyChanged.emit()

        def work() -> None:
            self.lib.rescan_all()
            self._busy = False
            self.busyChanged.emit()
            self._work_done.emit()

        threading.Thread(target=work, daemon=True).start()

    @Slot()
    def addDefaultFolders(self) -> None:
        """First run: watch ~/Videos and ~/Music when they exist."""
        if self.lib.folders():
            return
        for name in ("VIDEOS", "MUSIC"):
            path = _user_dir(name)
            if path and os.path.isdir(path):
                try:
                    self.lib.add_folder(path)
                except (ValueError, OSError):
                    continue
        self.changed.emit()

    @Slot(str)
    def forget(self, path: str) -> None:
        self.lib.forget_progress(path)
        self.changed.emit()


def _user_dir(name: str) -> str:
    import subprocess

    fallback = os.path.expanduser("~/" + name.capitalize())
    try:
        got = subprocess.run(
            ["xdg-user-dir", name], capture_output=True, text=True, timeout=3, check=False
        ).stdout.strip()
    except OSError:
        return fallback
    return got if got and got != os.path.expanduser("~") else fallback
