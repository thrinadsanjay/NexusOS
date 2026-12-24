"""The Qt side of Files: the folder model, the shared ``Files`` object and image providers.

``FolderModel`` (one per tab) lists a folder, the trash or search results, keeps the selection,
sorts and filters, and reloads itself when the folder changes on disk. ``Files`` (one per
process) holds places, the clipboard, apps and the background jobs (copy, move, delete,
compress, extract) with their progress and "it already exists" questions.
"""

from __future__ import annotations

import contextlib
import functools
import locale
import mimetypes
import os
import re
import stat
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QByteArray,
    QFileSystemWatcher,
    QMimeData,
    QModelIndex,
    QObject,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtCore import QMimeDatabase as _MimeDb
from PySide6.QtGui import QGuiApplication

from nexus_files import apps, archive, fsops, places, previews, trash
from nexus_files.fsops import FileOpError

TRASH = "trash:///"
PSEUDO = ("home:", "computer:", "network:", TRASH)
_mimedb = _MimeDb()


# ------------------------------------------------------------------ formatting
def human_size(n: int) -> str:
    if n < 1000:
        return f"{n} bytes" if n != 1 else "1 byte"
    value = float(n)
    for unit in ("KB", "MB", "GB", "TB", "PB"):
        value /= 1000
        if value < 1000 or unit == "PB":
            return f"{value:.0f} {unit}" if value >= 100 else f"{value:.1f} {unit}"
    return ""


def human_date(t: float, now: float | None = None) -> str:
    if not t:
        return ""
    d = datetime.fromtimestamp(t)
    today = datetime.fromtimestamp(now or time.time()).date()
    if d.date() == today:
        return "Today " + d.strftime("%H:%M")
    if (today - d.date()).days == 1:
        return "Yesterday " + d.strftime("%H:%M")
    if d.year == today.year:
        return d.strftime("%-d %b %H:%M")
    return d.strftime("%-d %b %Y")


_natural = re.compile(r"(\d+)")


def natural_key(name: str) -> tuple:
    return tuple(int(p) if p.isdigit() else locale.strxfrm(p.casefold()) for p in _natural.split(name))


@functools.lru_cache(maxsize=4096)
def mime_info(name: str, is_dir: bool) -> tuple[str, str, str, str]:
    """(mime type, description, icon name, generic icon name) from the file name only."""
    if is_dir:
        return "inode/directory", "Folder", "folder", "folder"
    m = _mimedb.mimeTypeForFile(name, _MimeDb.MatchMode.MatchExtension)
    if m.isDefault():
        guess = mimetypes.guess_type(name)[0]
        if guess:
            m2 = _mimedb.mimeTypeForName(guess)
            if m2.isValid():
                m = m2
    comment = m.comment() or "File"
    if m.isDefault():
        ext = os.path.splitext(name)[1][1:].upper()
        comment = f"{ext} file" if ext else "File"
    return m.name(), comment, m.iconName(), m.genericIconName()


def parent_mimes(mime: str) -> list[str]:
    m = _mimedb.mimeTypeForName(mime)
    out = [mime]
    if m.isValid():
        out += [p for p in m.allAncestors() if p not in out]
    if mime.startswith("text/") and "text/plain" not in out:
        out.append("text/plain")
    return out


def to_uri_list(paths: list[str]) -> list[QUrl]:
    return [QUrl.fromLocalFile(p) for p in paths]


# ------------------------------------------------------------------ folder model
class FolderModel(QAbstractListModel):
    ROLES = (
        "name",
        "path",
        "isDir",
        "isLink",
        "size",
        "sizeText",
        "mtime",
        "dateText",
        "kind",
        "mime",
        "icon",
        "genericIcon",
        "hidden",
        "selected",
        "thumb",
        "location",
        "original",
        "deletedText",
    )
    pathChanged = Signal()
    listingChanged = Signal()
    selectionChanged = Signal()
    errorChanged = Signal()
    sortChanged = Signal()
    busyChanged = Signal()
    _searchBatch = Signal(int, list, bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = ""
        self._rows: list[dict[str, Any]] = []
        self._all: list[dict[str, Any]] = []
        self._selected: set[str] = set()
        self._anchor = -1
        self._show_hidden = False
        self._sort_key = "name"
        self._sort_desc = False
        self._filter = ""
        self._error = ""
        self._busy = False
        self._search = ""
        self._search_gen = 0
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(lambda _p: self._reload_timer.start())
        self._reload_timer = QTimer(self, singleShot=True, interval=250)
        self._reload_timer.timeout.connect(self.reload)
        self._searchBatch.connect(self._on_search_batch)
        Files.instance().trashChanged.connect(self._trash_changed)

    # -------------------------------------------------- Qt model plumbing
    def roleNames(self) -> dict[int, QByteArray]:
        return {Qt.ItemDataRole.UserRole + i: QByteArray(r.encode()) for i, r in enumerate(self.ROLES)}

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008 — Qt's signature
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        row = self._rows[index.row()]
        key = self.ROLES[role - Qt.ItemDataRole.UserRole] if role >= Qt.ItemDataRole.UserRole else "name"
        if key == "selected":
            return row["path"] in self._selected
        return row.get(key)

    # -------------------------------------------------- properties
    def _set_path(self, path: str) -> None:
        self.go(path)

    path = Property(str, lambda self: self._path, _set_path, notify=pathChanged)
    count = Property(int, lambda self: len(self._rows), notify=listingChanged)
    totalCount = Property(int, lambda self: len(self._all), notify=listingChanged)
    error = Property(str, lambda self: self._error, notify=errorChanged)
    busy = Property(bool, lambda self: self._busy, notify=busyChanged)
    searching = Property(str, lambda self: self._search, notify=listingChanged)
    isTrash = Property(bool, lambda self: self._path == TRASH, notify=pathChanged)
    writable = Property(
        bool,
        lambda self: (
            bool(self._path) and not self._path.endswith(":") and os.access(self._path, os.W_OK)
            if self._path != TRASH
            else False
        ),
        notify=pathChanged,
    )

    def _set_hidden(self, on: bool) -> None:
        if on != self._show_hidden:
            self._show_hidden = on
            self.reload()
            self.sortChanged.emit()

    showHidden = Property(bool, lambda self: self._show_hidden, _set_hidden, notify=sortChanged)

    def _set_filter(self, text: str) -> None:
        if text != self._filter:
            self._filter = text
            self._apply()

    filter = Property(str, lambda self: self._filter, _set_filter, notify=sortChanged)
    sortKey = Property(str, lambda self: self._sort_key, notify=sortChanged)
    sortDescending = Property(bool, lambda self: self._sort_desc, notify=sortChanged)

    @Slot(str)
    def sortBy(self, key: str) -> None:
        if key == self._sort_key:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_key, self._sort_desc = key, key in ("mtime", "size")
        self.sortChanged.emit()
        self._apply()

    @Slot(str, bool)
    def setSort(self, key: str, descending: bool) -> None:
        self._sort_key, self._sort_desc = key, descending
        self.sortChanged.emit()
        self._apply()

    def _selection_paths(self) -> list[str]:
        return [r["path"] for r in self._rows if r["path"] in self._selected]

    selectedPaths = Property(list, _selection_paths, notify=selectionChanged)
    selectionCount = Property(int, lambda self: len(self._selected), notify=selectionChanged)

    def _selection_size(self) -> str:
        rows = [r for r in self._rows if r["path"] in self._selected]
        if not rows or any(r["isDir"] for r in rows):
            return ""
        return human_size(sum(r["size"] for r in rows))

    selectionSize = Property(str, _selection_size, notify=selectionChanged)

    # -------------------------------------------------- loading
    @Slot(str)
    def go(self, path: str) -> None:
        path = path.strip()
        if path.startswith("file://"):
            path = QUrl(path).toLocalFile()
        if path.startswith("~"):
            path = os.path.expanduser(path)
        if not path.endswith(":") and path != TRASH:
            path = os.path.normpath(path) if path else str(Path.home())
        changed = path != self._path
        self._path = path
        self._search = ""
        self._search_gen += 1
        if changed:
            self._selected.clear()
            self._anchor = -1
        for p in self._watcher.directories():
            self._watcher.removePath(p)
        if os.path.isdir(path):
            self._watcher.addPath(path)
        self.pathChanged.emit()
        self.reload()
        if changed:
            self.selectionChanged.emit()

    @Slot()
    def reload(self) -> None:
        if self._search:
            return
        self._set_error("")
        if self._path == TRASH:
            rows = [self._trash_row(i) for i in trash.items()]
        elif self._path in PSEUDO:
            rows = []
        else:
            try:
                entries = fsops.list_dir(self._path, self._show_hidden, count_children=False)
            except FileOpError as exc:
                entries = []
                self._set_error(str(exc))
            rows = [self._row(e) for e in entries]
        self._all = rows
        self._selected &= {r["path"] for r in rows}
        self._apply()

    def _trash_changed(self) -> None:
        if self._path == TRASH:
            self.reload()

    @staticmethod
    def _row(e: fsops.Entry, location: str = "") -> dict[str, Any]:
        mime, kind, icon, generic = mime_info(e.name, e.is_dir)
        return {
            "name": e.name,
            "path": e.path,
            "isDir": e.is_dir,
            "isLink": e.is_link,
            "size": e.size,
            "sizeText": "" if e.is_dir else human_size(e.size),
            "mtime": e.mtime,
            "dateText": human_date(e.mtime),
            "kind": kind,
            "mime": mime,
            "icon": icon,
            "genericIcon": generic,
            "hidden": e.hidden,
            "thumb": previews.can_thumbnail(mime, e.path, e.size),
            "location": location,
            "original": "",
            "deletedText": "",
        }

    @staticmethod
    def _trash_row(item: trash.Item) -> dict[str, Any]:
        mime, kind, icon, generic = mime_info(item.name, item.is_dir)
        return {
            "name": item.name,
            "path": item.id,
            "isDir": item.is_dir,
            "isLink": False,
            "size": item.size,
            "sizeText": "" if item.is_dir else human_size(item.size),
            "mtime": item.deleted,
            "dateText": human_date(item.deleted),
            "kind": kind,
            "mime": mime,
            "icon": icon,
            "genericIcon": generic,
            "hidden": False,
            "thumb": False,
            "location": os.path.dirname(item.original),
            "original": item.original,
            "deletedText": human_date(item.deleted),
        }

    def _set_error(self, text: str) -> None:
        if text != self._error:
            self._error = text
            self.errorChanged.emit()

    def _sort_rows(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        key = self._sort_key
        if key == "size":
            k = lambda r: (r["size"], natural_key(r["name"]))  # noqa: E731
        elif key == "mtime":
            k = lambda r: (r["mtime"], natural_key(r["name"]))  # noqa: E731
        elif key == "kind":
            k = lambda r: (r["kind"].casefold(), natural_key(r["name"]))  # noqa: E731
        else:
            k = lambda r: natural_key(r["name"])  # noqa: E731
        folders = sorted((r for r in rows if r["isDir"]), key=k, reverse=self._sort_desc)
        files = sorted((r for r in rows if not r["isDir"]), key=k, reverse=self._sort_desc)
        return folders + files

    def _apply(self) -> None:
        rows = self._all
        if self._filter:
            needle = self._filter.casefold()
            rows = [r for r in rows if needle in r["name"].casefold()]
        self.beginResetModel()
        self._rows = self._sort_rows(rows)
        self.endResetModel()
        self.listingChanged.emit()
        self.selectionChanged.emit()

    # -------------------------------------------------- search (in this folder and below)
    @Slot(str)
    def search(self, query: str) -> None:
        query = query.strip()
        self._search_gen += 1
        if not query:
            self._search = ""
            self.reload()
            return
        if self._path in PSEUDO or not os.path.isdir(self._path):
            return
        self._search = query
        gen = self._search_gen
        self._all = []
        self._selected.clear()
        self._apply()
        self._busy = True
        self.busyChanged.emit()
        root, hidden = self._path, self._show_hidden
        threading.Thread(target=self._search_worker, args=(gen, root, query, hidden), daemon=True).start()

    def _search_worker(self, gen: int, root: str, query: str, hidden: bool) -> None:
        needle = query.casefold()
        batch: list[dict[str, Any]] = []
        found, last = 0, time.monotonic()
        for folder, dirs, names in os.walk(root, onerror=lambda e: None):
            if gen != self._search_gen:
                return
            if not hidden:
                dirs[:] = [d for d in dirs if not d.startswith(".")]
            for n in dirs + names:
                if needle in n.casefold() and (hidden or not n.startswith(".")):
                    with contextlib.suppress(OSError):
                        batch.append(self._row(fsops.entry(os.path.join(folder, n)), os.path.relpath(folder, root)))
                        found += 1
            if batch and time.monotonic() - last > 0.25:
                self._searchBatch.emit(gen, batch, False)
                batch, last = [], time.monotonic()
            if found >= 5000:
                break
        self._searchBatch.emit(gen, batch, True)

    def _on_search_batch(self, gen: int, rows: list, done: bool) -> None:
        if gen != self._search_gen:
            return
        self._all = self._all + rows
        self._apply()
        if done:
            self._busy = False
            self.busyChanged.emit()

    # -------------------------------------------------- selection
    def _index_of(self, path: str) -> int:
        return next((i for i, r in enumerate(self._rows) if r["path"] == path), -1)

    def _changed_rows(self) -> None:
        if self._rows:
            self.dataChanged.emit(self.index(0), self.index(len(self._rows) - 1), [Qt.ItemDataRole.UserRole + 13])
        self.selectionChanged.emit()

    @Slot(int, str)
    def select(self, row: int, mode: str = "single") -> None:
        """mode: single (only this), toggle (Ctrl), range (Shift), extend (Ctrl+Shift), keep (right-click)."""
        if not 0 <= row < len(self._rows):
            if mode == "single":
                self.clearSelection()
            return
        path = self._rows[row]["path"]
        if mode == "keep" and path in self._selected:
            return
        if mode in ("single", "keep"):
            self._selected = {path}
            self._anchor = row
        elif mode == "toggle":
            self._selected ^= {path}
            self._anchor = row
        elif mode in ("range", "extend"):
            a = self._anchor if 0 <= self._anchor < len(self._rows) else row
            lo, hi = sorted((a, row))
            span = {r["path"] for r in self._rows[lo : hi + 1]}
            self._selected = (self._selected | span) if mode == "extend" else span
        self._changed_rows()

    @Slot(list)
    def selectPaths(self, paths: list) -> None:
        present = {r["path"] for r in self._rows}
        self._selected = {p for p in paths if p in present}
        idx = [self._index_of(p) for p in paths if p in present]
        self._anchor = idx[0] if idx else -1
        self._changed_rows()

    @Slot(result=int)
    def firstSelected(self) -> int:
        return next((i for i, r in enumerate(self._rows) if r["path"] in self._selected), -1)

    @Slot()
    def selectAll(self) -> None:
        self._selected = {r["path"] for r in self._rows}
        self._changed_rows()

    @Slot()
    def clearSelection(self) -> None:
        if self._selected:
            self._selected = set()
            self._changed_rows()

    @Slot()
    def invertSelection(self) -> None:
        self._selected = {r["path"] for r in self._rows} - self._selected
        self._changed_rows()

    @Slot(int, result="QVariantMap")
    def get(self, row: int) -> dict[str, Any]:
        return dict(self._rows[row]) if 0 <= row < len(self._rows) else {}

    @Slot(str, result=int)
    def rowOf(self, path: str) -> int:
        return self._index_of(path)

    @Slot(str, result=int)
    def rowStartingWith(self, prefix: str) -> int:
        """Type-to-find: the next row whose name starts with *prefix*."""
        p = prefix.casefold()
        return next((i for i, r in enumerate(self._rows) if r["name"].casefold().startswith(p)), -1)


# ------------------------------------------------------------------ the shared object
class Files(QObject):
    """Places, clipboard, apps and background jobs, shared by every tab and window."""

    _instance: Files | None = None
    placesChanged = Signal()
    trashChanged = Signal()
    jobsChanged = Signal()
    clipboardChanged = Signal()
    settingsChanged = Signal()
    conflict = Signal(str, "QVariantMap")  # job id, details
    toast = Signal(str, str)  # kind (info|error), text
    jobFinished = Signal(str, str, list)  # kind, folder, created paths
    folderSize = Signal(str, str)  # path, "12.3 MB (1,234 files, 56 folders)"
    checksumReady = Signal(str, "QVariantMap")
    _jobEvent = Signal(str, str, "QVariantMap")
    _placesReady = Signal("QVariantMap")
    _mountDone = Signal(str, str, str, str)  # kind, key, path, error

    def __init__(self) -> None:
        super().__init__()
        self._settings = places.load_settings()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._answers: dict[str, tuple[threading.Event, list]] = {}
        self._drives: list[dict[str, Any]] = []
        self._network: list[dict[str, Any]] = []
        self._phones: list[dict[str, Any]] = []
        self._recent: list[dict[str, Any]] = []
        self._trash_count = 0
        self._jobEvent.connect(self._on_job_event)
        self._placesReady.connect(self._on_places)
        self._mountDone.connect(self._on_mount_done)
        cb = QGuiApplication.clipboard() if isinstance(QGuiApplication.instance(), QGuiApplication) else None
        if cb is not None:
            cb.dataChanged.connect(self.clipboardChanged)
        self._trash_watch = QFileSystemWatcher(self)
        info = trash.home_trash() / "info"
        with contextlib.suppress(OSError):
            info.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._trash_watch.addPath(str(info))
        self._trash_watch.directoryChanged.connect(lambda _p: self._refresh_trash())
        self._refresh_trash()
        self._poll = QTimer(self, interval=5000)
        self._poll.timeout.connect(self.refreshPlaces)
        self._poll.start()

    @classmethod
    def instance(cls) -> Files:
        if cls._instance is None:
            cls._instance = Files()
        return cls._instance

    # -------------------------------------------------- settings
    def _setting(self, key: str, default: Any) -> Any:
        return self._settings.get(key, default)

    @Slot(str, "QVariant")
    def setSetting(self, key: str, value: Any) -> None:
        self._settings[key] = value
        places.save_settings(self._settings)
        self.settingsChanged.emit()

    @Slot(str, "QVariant", result="QVariant")
    def setting(self, key: str, default: Any = None) -> Any:
        return self._settings.get(key, default)

    home = Property(str, lambda self: str(Path.home()), constant=True)

    # -------------------------------------------------- places
    def _quick(self) -> list[dict[str, Any]]:
        return places.quick_access(self._settings)

    quickAccess = Property(list, _quick, notify=placesChanged)
    drives = Property(list, lambda self: self._drives, notify=placesChanged)
    network = Property(list, lambda self: self._network, notify=placesChanged)
    phones = Property(list, lambda self: self._phones, notify=placesChanged)
    recent = Property(list, lambda self: self._recent, notify=placesChanged)
    trashCount = Property(int, lambda self: self._trash_count, notify=trashChanged)

    @Slot()
    def refreshPlaces(self) -> None:
        settings = dict(self._settings)

        def work() -> None:
            data: dict[str, Any] = {"drives": [], "network": [], "phones": [], "recent": []}
            with contextlib.suppress(Exception):
                data["drives"] = places.drives()
            with contextlib.suppress(Exception):
                data["network"] = places.network_places(settings)
            with contextlib.suppress(Exception):
                data["phones"] = places.phones()
            with contextlib.suppress(Exception):
                data["recent"] = [self._recent_row(r) for r in places.recent(24)]
            self._placesReady.emit(data)

        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def _recent_row(r: dict[str, Any]) -> dict[str, Any]:
        name = os.path.basename(r["path"])
        mime, kind, icon, generic = mime_info(name, False)
        size = 0
        with contextlib.suppress(OSError):
            size = os.stat(r["path"]).st_size
        return {
            "name": name,
            "path": r["path"],
            "folder": os.path.dirname(r["path"]),
            "dateText": human_date(r["time"]),
            "kind": kind,
            "icon": icon,
            "genericIcon": generic,
            "thumb": previews.can_thumbnail(mime, r["path"], size),
        }

    def _on_places(self, data: dict[str, Any]) -> None:
        new = (data["drives"], data["network"], data["phones"], data["recent"])
        if new != (self._drives, self._network, self._phones, self._recent):
            self._drives, self._network, self._phones, self._recent = new
            self.placesChanged.emit()

    def _refresh_trash(self) -> None:
        n = trash.count()
        if n != self._trash_count:
            self._trash_count = n
        self.trashChanged.emit()

    @Slot(str, bool)
    def pin(self, path: str, on: bool) -> None:
        self._settings = places.pin(self._settings, path, on)
        places.save_settings(self._settings)
        self.placesChanged.emit()

    @Slot(str, result=bool)
    def isPinned(self, path: str) -> bool:
        return any(p["path"] == path for p in self._quick())

    @Slot(str, str)
    def mountDrive(self, device: str, open_after: str = "") -> None:
        def work() -> None:
            try:
                self._mountDone.emit("drive", open_after, places.mount_drive(device), "")
            except FileOpError as exc:
                self._mountDone.emit("drive", open_after, "", str(exc))

        threading.Thread(target=work, daemon=True).start()

    @Slot(str, str)
    def ejectDrive(self, device: str, disk: str) -> None:
        def work() -> None:
            try:
                places.unmount_drive(device, disk)
                self._mountDone.emit("eject", "", "", "")
            except FileOpError as exc:
                self._mountDone.emit("eject", "", "", str(exc))

        threading.Thread(target=work, daemon=True).start()

    @Slot(str, str, str, str, bool, bool, str)
    def connectTo(
        self, uri: str, user: str, domain: str, password: str, anonymous: bool, save: bool, name: str
    ) -> None:
        """Mount a network place (the password goes to GIO's prompt only; it isn't stored)."""
        try:
            uri = places.validate_uri(uri)
        except FileOpError as exc:
            self.toast.emit("error", str(exc))
            return
        if save:
            saved = [n for n in self._settings.get("network", []) if n.get("uri") != uri]
            saved.append({"uri": uri, "name": name or uri})
            self._settings["network"] = saved
            places.save_settings(self._settings)

        def work() -> None:
            try:
                self._mountDone.emit("network", uri, places.mount_uri(uri, user, domain, password, anonymous), "")
            except FileOpError as exc:
                self._mountDone.emit("network", uri, "", str(exc))

        threading.Thread(target=work, daemon=True).start()

    @Slot(str)
    def mountPhone(self, uri: str) -> None:
        def work() -> None:
            try:
                self._mountDone.emit("phone", uri, places.mount_uri(uri), "")
            except FileOpError as exc:
                self._mountDone.emit(
                    "phone",
                    uri,
                    "",
                    str(exc).replace("Couldn't connect", "Couldn't open the phone")
                    + ". Unlock the phone and choose File transfer.",
                )

        threading.Thread(target=work, daemon=True).start()

    @Slot(str)
    def disconnect(self, uri: str) -> None:
        def work() -> None:
            try:
                places.unmount_uri(uri)
                self._mountDone.emit("eject", "", "", "")
            except FileOpError as exc:
                self._mountDone.emit("eject", "", "", str(exc))

        threading.Thread(target=work, daemon=True).start()

    @Slot(str)
    def forgetNetwork(self, uri: str) -> None:
        self._settings["network"] = [n for n in self._settings.get("network", []) if n.get("uri") != uri]
        places.save_settings(self._settings)
        self.refreshPlaces()

    mounted = Signal(str, str, str)  # kind, key, local path

    def _on_mount_done(self, kind: str, key: str, path: str, error: str) -> None:
        if error:
            self.toast.emit("error", error)
        elif kind == "eject":
            self.toast.emit("info", "Safe to remove")
        else:
            self.mounted.emit(kind, key, path)
        self.refreshPlaces()

    # -------------------------------------------------- file information
    @Slot(str, result="QVariantMap")
    def info(self, path: str) -> dict[str, Any]:
        try:
            e = fsops.entry(path)
            st = os.lstat(path)
        except OSError:
            return {}
        mime, kind, icon, generic = mime_info(e.name, e.is_dir)
        if not e.is_dir and mime == "application/octet-stream":
            m = _mimedb.mimeTypeForFile(path)  # look inside files without a known extension
            mime, kind, icon, generic = m.name(), m.comment() or kind, m.iconName(), m.genericIconName()
        import grp
        import pwd

        try:
            owner = pwd.getpwuid(st.st_uid).pw_name
        except KeyError:
            owner = str(st.st_uid)
        try:
            group = grp.getgrgid(st.st_gid).gr_name
        except KeyError:
            group = str(st.st_gid)
        children = -1
        if e.is_dir:
            with contextlib.suppress(OSError):
                children = len(os.listdir(path))
        try:
            disk = os.statvfs(path if e.is_dir else os.path.dirname(path))
            free = human_size(disk.f_bavail * disk.f_frsize)
        except OSError:
            free = ""
        return {
            "name": e.name,
            "path": path,
            "folder": os.path.dirname(path),
            "isDir": e.is_dir,
            "isLink": e.is_link,
            "target": e.target,
            "size": e.size,
            "sizeText": human_size(e.size) if not e.is_dir else "",
            "bytesText": f"{e.size:,} bytes",
            "kind": kind,
            "mime": mime,
            "icon": icon,
            "genericIcon": generic,
            "modified": datetime.fromtimestamp(st.st_mtime).strftime("%-d %B %Y, %H:%M"),
            "accessed": datetime.fromtimestamp(st.st_atime).strftime("%-d %B %Y, %H:%M"),
            "created": _birth(path),
            "owner": owner,
            "group": group,
            "mode": stat.S_IMODE(st.st_mode),
            "mine": st.st_uid == os.getuid(),
            "children": children,
            "free": free,
            "executable": not e.is_dir and bool(st.st_mode & 0o111),
            "writable": e.writable,
            "thumb": previews.can_thumbnail(mime, path, e.size),
            "archive": archive.is_archive(e.name),
            "text": previews.is_text(mime, e.size),
        }

    @Slot(str, result=str)
    def textPreview(self, path: str) -> str:
        return previews.text_head(path)

    @Slot(str)
    def measure(self, path: str) -> None:
        def work() -> None:
            b, f, d = fsops.folder_size(path)
            self.folderSize.emit(path, f"{human_size(b)} ({f:,} files, {d:,} folders)")

        threading.Thread(target=work, daemon=True).start()

    @Slot(str, list)
    def checksum(self, path: str, algorithms: list) -> None:
        def work() -> None:
            try:
                self.checksumReady.emit(path, archive.checksums(path, tuple(algorithms)))
            except OSError as exc:
                self.checksumReady.emit(path, {"error": str(fsops.friendly(exc, path))})

        threading.Thread(target=work, daemon=True).start()

    @Slot(str, int, result=bool)
    def chmod(self, path: str, mode: int) -> bool:
        try:
            if os.lstat(path).st_uid != os.getuid():
                raise FileOpError("Only the owner can change this")
            os.chmod(path, mode & 0o7777)
            return True
        except (OSError, FileOpError) as exc:
            self.toast.emit("error", str(exc if isinstance(exc, FileOpError) else fsops.friendly(exc, path)))
            return False

    # -------------------------------------------------- simple operations
    def _guard(self, fn, *args) -> Any:
        try:
            return fn(*args)
        except FileOpError as exc:
            self.toast.emit("error", str(exc))
        except OSError as exc:
            self.toast.emit("error", str(fsops.friendly(exc)))
        return ""

    @Slot(str, str, result=str)
    def newFolder(self, parent: str, name: str) -> str:
        return self._guard(fsops.new_folder, parent, name or "New folder")

    @Slot(str, str, result=str)
    def newFile(self, parent: str, name: str) -> str:
        return self._guard(fsops.new_file, parent, name or "New text file.txt")

    @Slot(str, str, result=str)
    def rename(self, path: str, name: str) -> str:
        return self._guard(fsops.rename, path, name)

    @Slot(list)
    def moveToTrash(self, paths: list) -> None:
        done, failed = 0, []
        for p in paths:
            try:
                trash.trash(p)
                done += 1
            except FileOpError as exc:
                failed.append(str(exc))
        if failed:
            self.toast.emit("error", failed[0] + (f" (and {len(failed) - 1} more)" if len(failed) > 1 else ""))
        elif done:
            self.toast.emit("info", f"Moved {done} item{'s' if done != 1 else ''} to the trash")
        self._refresh_trash()

    @Slot(list)
    def restore(self, ids: list) -> None:
        for i in ids:
            self._guard(trash.restore, i)
        self._refresh_trash()

    @Slot()
    def emptyTrash(self) -> None:
        n = trash.empty()
        self.toast.emit("info", f"Deleted {n} item{'s' if n != 1 else ''}")
        self._refresh_trash()

    @Slot(list)
    def deleteFromTrash(self, ids: list) -> None:
        for i in ids:
            self._guard(trash.delete, i)
        self._refresh_trash()

    # -------------------------------------------------- clipboard (shared with Dolphin and other apps)
    @Slot(list, bool)
    def setClipboard(self, paths: list, cut: bool) -> None:
        cb = QGuiApplication.clipboard()
        data = QMimeData()
        data.setUrls(to_uri_list(paths))
        data.setText("\n".join(paths))
        data.setData("application/x-kde-cutselection", QByteArray(b"1" if cut else b"0"))
        gnome = ("cut" if cut else "copy") + "\n" + "\n".join(QUrl.fromLocalFile(p).toString() for p in paths)
        data.setData("x-special/gnome-copied-files", QByteArray(gnome.encode()))
        cb.setMimeData(data)
        self.clipboardChanged.emit()

    def _clipboard(self) -> tuple[list[str], bool]:
        app = QGuiApplication.instance()
        if not isinstance(app, QGuiApplication):
            return [], False
        data = QGuiApplication.clipboard().mimeData()
        if data is None:
            return [], False
        paths = [u.toLocalFile() for u in data.urls() if u.isLocalFile()]
        cut = bytes(data.data("application/x-kde-cutselection").data()) == b"1"
        gnome = bytes(data.data("x-special/gnome-copied-files").data()).decode(errors="replace")
        if gnome.startswith("cut\n"):
            cut = True
        return paths, cut

    canPaste = Property(bool, lambda self: bool(self._clipboard()[0]), notify=clipboardChanged)
    cutPaths = Property(
        list, lambda self: self._clipboard()[0] if self._clipboard()[1] else [], notify=clipboardChanged
    )

    @Slot(str)
    def paste(self, folder: str) -> None:
        paths, cut = self._clipboard()
        if not paths:
            return
        self.start("move" if cut else "copy", paths, folder)
        if cut:
            QGuiApplication.clipboard().clear()

    @Slot(list)
    def copyPaths(self, paths: list) -> None:
        QGuiApplication.clipboard().setText("\n".join(paths))
        self.toast.emit("info", "Path copied" if len(paths) == 1 else "Paths copied")

    # -------------------------------------------------- jobs
    jobs = Property(list, lambda self: list(self._jobs.values()), notify=jobsChanged)

    @Slot(str, list, str, result=str)
    def start(self, kind: str, sources: list, destination: str = "") -> str:
        """copy | move | delete (permanent) of *sources* into *destination*."""
        sources = [s for s in sources if isinstance(s, str) and s]
        if not sources:
            return ""
        job_id = uuid.uuid4().hex[:8]
        names = os.path.basename(sources[0]) if len(sources) == 1 else f"{len(sources)} items"
        verb = {"copy": "Copying", "move": "Moving", "delete": "Deleting"}[kind]
        title = f"{verb} {names}" + (f" to {os.path.basename(destination) or destination}" if destination else "")
        self._jobs[job_id] = {
            "id": job_id,
            "kind": kind,
            "title": title,
            "fraction": 0.0,
            "detail": "",
            "state": "running",
        }
        self.jobsChanged.emit()
        cancel = threading.Event()
        self._jobs[job_id]["_cancel"] = cancel

        def ask(details: dict[str, Any]) -> tuple[str, bool]:
            event, answer = threading.Event(), []
            self._answers[job_id] = (event, answer)
            info = {
                **details,
                "sourceSize": human_size(details["source_size"]),
                "targetSize": human_size(details["target_size"]),
                "sourceDate": human_date(details["source_mtime"]),
                "targetDate": human_date(details["target_mtime"]),
            }
            self._jobEvent.emit(job_id, "conflict", info)
            while not event.wait(0.2):
                if cancel.is_set():
                    return fsops.CANCEL, True
            return answer[0], answer[1]

        def report(p: fsops.Progress) -> None:
            self._jobEvent.emit(job_id, "progress", p.as_dict())

        def work() -> None:
            job = fsops.Job(kind, sources, destination, ask=ask, report=report)
            job.cancel = cancel
            try:
                job.run()
                self._jobEvent.emit(job_id, "done", {"created": job.created, "errors": job.errors})
            except fsops.Cancelled:
                self._jobEvent.emit(job_id, "cancelled", {"created": job.created})
            except FileOpError as exc:
                self._jobEvent.emit(job_id, "failed", {"error": str(exc)})
            except OSError as exc:
                self._jobEvent.emit(job_id, "failed", {"error": str(fsops.friendly(exc))})

        threading.Thread(target=work, daemon=True).start()
        self._jobs[job_id]["_dest"] = destination
        return job_id

    def _run_simple(self, title: str, fn, done_kind: str, folder: str) -> None:
        """Compress or extract in the background as a job with progress."""
        job_id = uuid.uuid4().hex[:8]
        cancel = threading.Event()
        self._jobs[job_id] = {
            "id": job_id,
            "kind": done_kind,
            "title": title,
            "fraction": 0.0,
            "detail": "",
            "state": "running",
            "_cancel": cancel,
            "_dest": folder,
        }
        self.jobsChanged.emit()

        def progress(done: int, total: int) -> None:
            self._jobEvent.emit(
                job_id,
                "progress",
                {
                    "fraction": done / max(total, 1),
                    "done_items": done,
                    "total_items": total,
                    "rate": 0,
                    "seconds_left": -1,
                    "done_bytes": 0,
                    "total_bytes": 0,
                    "current": "",
                },
            )

        def work() -> None:
            try:
                result = fn(progress, cancel)
                self._jobEvent.emit(job_id, "done", {"created": [result], "errors": []})
            except fsops.Cancelled:
                self._jobEvent.emit(job_id, "cancelled", {"created": []})
            except (FileOpError, OSError, ValueError, EOFError) as exc:
                msg = str(exc) if isinstance(exc, FileOpError) else f"Couldn't finish: {exc}"
                self._jobEvent.emit(job_id, "failed", {"error": msg})

        threading.Thread(target=work, daemon=True).start()

    @Slot(list, str, str)
    def compress(self, paths: list, fmt: str, name: str) -> None:
        folder = os.path.dirname(paths[0]) if paths else ""
        title = f"Compressing {os.path.basename(paths[0]) if len(paths) == 1 else f'{len(paths)} items'}"
        self._run_simple(title, lambda pr, c: archive.compress(paths, folder, fmt, name, pr, c), "compress", folder)

    @Slot(str, str)
    def extract(self, path: str, folder: str) -> None:
        folder = folder or os.path.dirname(path)
        self._run_simple(
            f"Extracting {os.path.basename(path)}",
            lambda pr, c: archive.extract(path, folder, True, pr, c),
            "extract",
            folder,
        )

    formats = Property(list, lambda self: archive.available_formats(), constant=True)

    @Slot(str, str, bool)
    def answer(self, job_id: str, choice: str, for_all: bool) -> None:
        pending = self._answers.pop(job_id, None)
        if pending:
            pending[1][:] = [choice, for_all]
            pending[0].set()

    @Slot(str)
    def cancel(self, job_id: str) -> None:
        job = self._jobs.get(job_id)
        if job:
            job["_cancel"].set()
            self.answer(job_id, fsops.CANCEL, True)

    @Slot(str)
    def dismiss(self, job_id: str) -> None:
        if self._jobs.pop(job_id, None) is not None:
            self.jobsChanged.emit()

    def _on_job_event(self, job_id: str, event: str, data: dict[str, Any]) -> None:
        job = self._jobs.get(job_id)
        if job is None:
            return
        if event == "conflict":
            self.conflict.emit(job_id, data)
            return
        if event == "progress":
            job["fraction"] = float(data.get("fraction", 0))
            left = data.get("seconds_left", -1)
            parts = []
            if data.get("total_bytes"):
                parts.append(f"{human_size(data['done_bytes'])} of {human_size(data['total_bytes'])}")
            elif data.get("total_items"):
                parts.append(f"{data['done_items']} of {data['total_items']}")
            if data.get("rate", 0) > 1_000_000:
                parts.append(f"{human_size(int(data['rate']))}/s")
            if left and left > 5:
                parts.append(f"about {int(left // 60)} min left" if left >= 90 else f"about {int(left)} s left")
            job["detail"] = " · ".join(parts)
        else:
            job["state"] = event
            if event == "done":
                job["fraction"] = 1.0
                job["detail"] = "; ".join(data.get("errors", [])[:2])
                self.jobFinished.emit(job["kind"], job.get("_dest", ""), data.get("created", []))
                QTimer.singleShot(3000, lambda: self.dismiss(job_id) if job.get("state") == "done" else None)
            elif event == "failed":
                job["detail"] = data.get("error", "")
                self.toast.emit("error", data.get("error", ""))
            elif event == "cancelled":
                QTimer.singleShot(1500, lambda: self.dismiss(job_id))
            if job["kind"] == "delete":
                self._refresh_trash()
        self.jobsChanged.emit()

    # -------------------------------------------------- opening things
    @Slot(str, result=list)
    def appsFor(self, path: str) -> list:
        mime = self.info(path).get("mime", "application/octet-stream")
        return [a.as_dict() for a in apps.apps_for(parent_mimes(mime))]

    @Slot(result=list)
    def allApps(self) -> list:
        return [a.as_dict() for a in sorted(apps.all_apps().values(), key=lambda a: a.name.casefold())]

    @Slot(list, str)
    def openWith(self, paths: list, app_id: str) -> None:
        self._guard(apps.launch, app_id, paths)

    @Slot(str, str)
    def setDefaultApp(self, path: str, app_id: str) -> None:
        mime = self.info(path).get("mime", "")
        if mime:
            apps.set_default(mime, app_id)
            self.toast.emit(
                "info", f"Always opens with {apps.all_apps().get(app_id, apps.App(app_id, app_id, '', '', ())).name}"
            )

    @Slot(list, result=str)
    def openFiles(self, paths: list) -> str:
        """Open files with their default apps. Returns "" or "run:<path>" for a program to confirm."""
        by_app: dict[str, list[str]] = {}
        for p in paths:
            info = self.info(p)
            if not info:
                continue
            if (
                info["mime"]
                in (
                    "application/x-desktop",
                    "application/x-executable",
                    "application/x-sharedlib",
                    "application/x-shellscript",
                    "application/vnd.appimage",
                )
                and info["executable"]
            ):
                return "run:" + p
            app = apps.default_for(parent_mimes(info["mime"]))
            if app is None:
                return "choose:" + p
            by_app.setdefault(app.id, []).append(p)
        for app_id, files in by_app.items():
            self._guard(apps.launch, app_id, files)
        return ""

    @Slot(str)
    def runProgram(self, path: str) -> None:
        self._guard(apps.run_program, path)

    @Slot(str)
    def openTerminal(self, folder: str) -> None:
        self._guard(apps.terminal_here, folder)

    @Slot(list, result=list)
    def sendTargets(self, paths: list) -> list:
        """Nexus apps that take these files (Send to)."""
        mimes = {self.info(p).get("mime", "") for p in paths}
        out = []
        installed = apps.all_apps()
        for app_id, label, icon, accepts in SEND_TO:
            if app_id in installed and all(any(m.startswith(a) or m == a for a in accepts) for m in mimes):
                out.append({"id": app_id, "name": label, "icon": installed[app_id].icon or icon})
        return out


SEND_TO = (
    ("org.nexusos.Media.desktop", "Nexus Media", "nexus-media", ("video/", "audio/")),
    ("org.nexusos.Browser.desktop", "Nexus Browser", "nexus-browser", ("text/html", "application/pdf", "image/svg")),
    (
        "org.kde.kate.desktop",
        "Nexus Code",
        "kate",
        ("text/", "application/json", "application/x-shellscript", "application/xml", "application/x-yaml"),
    ),
    ("org.kde.gwenview.desktop", "Nexus Lens", "gwenview", ("image/",)),
    ("org.kde.okular.desktop", "Nexus Docs", "okular", ("application/pdf", "application/epub", "image/vnd.djvu")),
    ("org.kde.ark.desktop", "Nexus Pack", "ark", ("application/zip", "application/x-", "application/gzip")),
)


def _birth(path: str) -> str:
    try:
        st = os.stat(path, follow_symlinks=False)
        t = getattr(st, "st_birthtime", 0)
    except OSError:
        t = 0
    return datetime.fromtimestamp(t).strftime("%-d %B %Y, %H:%M") if t else ""


def uri_to_path(uri: str) -> str:
    return unquote(QUrl(uri).toLocalFile()) if uri.startswith("file:") else uri


def path_to_uri(path: str) -> str:
    return "file://" + quote(path)


def register() -> Files:
    from PySide6.QtQml import qmlRegisterSingletonInstance, qmlRegisterType

    files = Files.instance()
    qmlRegisterType(FolderModel, "NexusFiles.Backend", 1, 0, "FolderModel")
    qmlRegisterSingletonInstance(Files, "NexusFiles.Backend", 1, 0, "Files", files)
    return files
