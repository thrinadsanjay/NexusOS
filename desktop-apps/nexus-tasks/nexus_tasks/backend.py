"""Qt side of Nexus Tasks: list models for each tab and the ``Tasks`` singleton QML talks to.

Sampling runs on a worker thread (psutil walks /proc); results reach the GUI thread through a
queued signal. Lists are updated in place (rows inserted, removed and changed, never reset) so
scrolling and the selected row stay put while numbers move.
"""

from __future__ import annotations

import contextlib
import difflib
import os
import pwd
import shlex
import shutil
import signal
import threading
import time
from typing import Any

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QByteArray,
    QModelIndex,
    QObject,
    QProcess,
    QSize,
    Qt,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QImage, QPainter, QPainterPath
from PySide6.QtQuick import QQuickImageProvider

from nexus_tasks import history, perf, procs, system

SPEEDS = {"high": 0.5, "normal": 1.0, "low": 4.0, "paused": 0.0}


# ------------------------------------------------------------------ formatting
def human_bytes(n: float, digits: int = 1) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(n)} B"
            return f"{n:.{digits}f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def human_rate(n: float) -> str:
    if n < 0.05 * 1048576:
        return "0 MB/s" if n < 1024 else f"{n / 1024:.0f} KB/s"
    return f"{n / 1048576:.1f} MB/s"


def human_bits(n: float) -> str:
    bits = n * 8
    for unit in ("bps", "Kbps", "Mbps", "Gbps"):
        if bits < 1000 or unit == "Gbps":
            return f"{bits:.0f} {unit}" if unit == "bps" else f"{bits:.1f} {unit}"
        bits /= 1000
    return f"{bits:.1f} Gbps"


def human_duration(seconds: float) -> str:
    s = int(seconds)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{d}:{h:02d}:{m:02d}:{s:02d}"


def cpu_time_text(seconds: float) -> str:
    s = int(seconds)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{h}:{m:02d}:{s:02d}"


# ------------------------------------------------------------------ a list model updated in place
class RowsModel(QAbstractListModel):
    countChanged = Signal()

    def __init__(self, roles: list[str], key: str = "key", parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._roles = roles
        self._key = key
        self._rows: list[dict] = []
        self._index: dict[str, int] = {}

    def roleNames(self) -> dict[int, QByteArray]:
        return {Qt.ItemDataRole.UserRole + i: QByteArray(r.encode()) for i, r in enumerate(self._roles)}

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008 — Qt API
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        i = role - Qt.ItemDataRole.UserRole
        if 0 <= i < len(self._roles):
            return self._rows[index.row()].get(self._roles[i])
        return None

    def apply(self, rows: list[dict]) -> None:
        old = [str(r.get(self._key)) for r in self._rows]
        new = [str(r.get(self._key)) for r in rows]
        before = len(self._rows)
        if old != new:
            ops = difflib.SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes()
            work = list(self._rows)
            for tag, i1, i2, j1, j2 in reversed(ops):
                if tag in ("delete", "replace"):
                    self.beginRemoveRows(QModelIndex(), i1, i2 - 1)
                    del work[i1:i2]
                    self._rows = work
                    self.endRemoveRows()
                if tag in ("insert", "replace"):
                    self.beginInsertRows(QModelIndex(), i1, i1 + (j2 - j1) - 1)
                    work[i1:i1] = rows[j1:j2]
                    self._rows = work
                    self.endInsertRows()
        self._rows = list(rows)
        self._index = {k: i for i, k in enumerate(new)}
        if self._rows:
            self.dataChanged.emit(self.index(0), self.index(len(self._rows) - 1))
        if before != len(self._rows):
            self.countChanged.emit()

    count = Property(int, lambda self: len(self._rows), notify=countChanged)

    @Slot(int, result="QVariantMap")
    def get(self, row: int) -> dict:
        return dict(self._rows[row]) if 0 <= row < len(self._rows) else {}

    @Slot(str, result=int)
    def rowOf(self, key: str) -> int:
        return self._index.get(key, -1)

    def rows(self) -> list[dict]:
        return self._rows


# ------------------------------------------------------------------ app icons for QML
def letter_icon(name: str, edge: int) -> QImage:
    img = QImage(edge, edge, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, edge, edge, edge * 0.24, edge * 0.24)
    hue = sum(map(ord, name or "?")) * 37 % 360
    p.fillPath(path, QColor.fromHsl(hue, 90, 70))
    if isinstance(QGuiApplication.instance(), QGuiApplication):  # fonts need a GUI application
        f = QFont("Inter")
        f.setPixelSize(int(edge * 0.55))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#0B171B"))
        p.drawText(img.rect(), Qt.AlignmentFlag.AlignCenter, (name or "?")[:1].upper())
    p.end()
    return img


class AppIconProvider(QQuickImageProvider):
    """image://appicon/<theme icon or path>|<app name>: the theme's icon, else a lettered tile."""

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)

    def requestImage(self, ident: str, size: QSize, requested: QSize) -> QImage:
        from urllib.parse import unquote

        icon_name, _, label = unquote(ident).partition("|")
        edge = max(requested.width(), requested.height(), 16) if requested.isValid() else 32
        img = QImage()
        if icon_name:
            icon = QIcon(icon_name) if os.path.isabs(icon_name) else QIcon.fromTheme(icon_name)
            if not icon.isNull():
                img = icon.pixmap(edge, edge).toImage()
        if img.isNull():
            img = letter_icon(label or icon_name, edge)
        size.setWidth(img.width())
        size.setHeight(img.height())
        return img


# ------------------------------------------------------------------ the singleton
PROC_ROLES = [
    "kind",
    "key",
    "section",
    "name",
    "icon",
    "count",
    "cpu",
    "memory",
    "disk",
    "status",
    "pid",
    "user",
    "exe",
    "expanded",
    "depth",
    "nice",
    "command",
    "own",
    "cpuText",
    "memoryText",
    "diskText",
    "cpuHeat",
    "memoryHeat",
    "diskHeat",
    "priority",
    "iconLabel",
]
SERVICE_ROLES = ["name", "description", "status", "active", "startup", "state", "canToggle", "user", "pid"]
STARTUP_ROLES = ["id", "name", "icon", "command", "comment", "isEnabled", "system", "removable"]
USER_ROLES = [
    "key",
    "uid",
    "name",
    "fullName",
    "count",
    "cpuText",
    "memoryText",
    "diskText",
    "cpuHeat",
    "memoryHeat",
    "diskHeat",
    "sessions",
    "sessionIds",
    "me",
]
HISTORY_ROLES = ["id", "name", "icon", "cpuText", "diskText", "share"]


class Tasks(QObject):
    toast = Signal(str, str)  # kind (info|error), text
    perfChanged = Signal()
    settingsChanged = Signal()
    servicesChanged = Signal()
    usersChanged = Signal()
    startupChanged = Signal()
    historyChanged = Signal()
    busyChanged = Signal()
    _sampled = Signal(object, object)
    _done = Signal(str, object)  # what, result (rows or an error string)

    _instance: Tasks | None = None

    def __init__(self) -> None:
        super().__init__()
        self._processes = RowsModel(PROC_ROLES, parent=self)
        self._services = RowsModel(SERVICE_ROLES, key="name", parent=self)
        self._startup = RowsModel(STARTUP_ROLES, key="id", parent=self)
        self._users = RowsModel(USER_ROLES, parent=self)
        self._history = RowsModel(HISTORY_ROLES, key="id", parent=self)
        self._procs: dict[int, procs.Proc] = {}
        self._perf: dict = {}
        self._known: dict[str, procs.DesktopApp] = {}
        self._expanded: set[str] = set()
        self._sort, self._desc, self._query = "name", False, ""
        self._speed = "normal"
        self._page = "processes"
        self._scope = "system"
        self._services_error = ""
        self._sessions: list[dict] = []
        self._sessions_error = ""
        self._busy = 0
        self._totals = {"cpu": 0.0, "memory": 0.0, "disk": 0.0}
        self._groups: dict[str, list[tuple[int, float]]] = {}
        self._last_services = 0.0
        self._last_sessions = 0.0
        self._last_save = time.monotonic()
        self._hist = history.AppHistory()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._sampled.connect(self._on_sample)
        self._done.connect(self._on_done)
        self._thread = threading.Thread(target=self._loop, name="nexus-tasks-sampler", daemon=True)

    @classmethod
    def instance(cls) -> Tasks:
        if cls._instance is None:
            cls._instance = Tasks()
        return cls._instance

    # ---------------------------------------------------------------- sampling
    def start(self) -> None:
        if not self._thread.is_alive():
            self._thread.start()
        self.refreshStartup()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        with contextlib.suppress(OSError):
            self._hist.save()

    def _loop(self) -> None:
        sampler = procs.Sampler()
        perfs = perf.Perf()
        sampler.sample()  # first CPU reading is always 0: prime it
        time.sleep(0.25)
        while not self._stop.is_set():
            try:
                known = procs.desktop_apps()
                current = sampler.sample()
                procs.classify(current, sampler.uid, known)
                threads = sum(p.threads for p in current.values())
                data = perfs.sample(len(current), threads)
                self._hist.add(current, {k: (v.name, v.icon) for k, v in known.items()})
                self._sampled.emit((current, known), data)
            except Exception as exc:  # keep sampling; show what went wrong once
                self._done.emit("error", f"Couldn't read processes: {exc}")
            interval = SPEEDS.get(self._speed, 1.0)
            self._wake.clear()
            self._wake.wait(interval if interval > 0 else None)

    def _on_sample(self, payload: tuple, data: dict) -> None:
        self._procs, self._known = payload
        self._perf = data
        self._rebuild()
        mem = data["memory"]
        disk_active = max((d["active"] for d in data["disks"]), default=0.0)
        self._totals = {"cpu": data["cpu"]["usage"], "memory": mem["percent"], "disk": disk_active}
        self.perfChanged.emit()
        now = time.monotonic()
        if self._page == "users" and now - self._last_sessions > 5:
            self._last_sessions = now
            self._background("sessions", system.sessions)
        else:
            self._users_rows()
        if self._page == "services" and now - self._last_services > 3:
            self.refreshServices()
        if self._page == "history":
            self._history_rows()
        if now - self._last_save > 60:
            self._last_save = now
            with contextlib.suppress(OSError):
                self._hist.save()

    def _rebuild(self) -> None:
        if not self._procs:
            return
        total_mem = self._perf.get("memory", {}).get("total") or 1
        rows = procs.group_rows(self._procs, self._known, self._expanded, self._sort, self._desc, self._query)
        groups: dict[str, list[tuple[int, float]]] = {}
        for p in self._procs.values():
            groups.setdefault(p.group, []).append((p.pid, p.started))
        self._groups = groups
        for r in rows:
            if r["kind"] == "header":
                continue
            r["cpuText"] = f"{r['cpu']:.1f}%"
            r["memoryText"] = human_bytes(r["memory"])
            r["diskText"] = human_rate(r["disk"])
            r["cpuHeat"] = min(1.0, r["cpu"] / 50)
            r["memoryHeat"] = min(1.0, r["memory"] / total_mem * 8)
            r["diskHeat"] = min(1.0, r["disk"] / (50 * 1048576))
            r["priority"] = system.priority_name(r["nice"])
        self._processes.apply(rows)

    def _users_rows(self) -> None:
        me = os.getuid()
        total_mem = self._perf.get("memory", {}).get("total") or 1
        by_uid: dict[int, dict] = {}
        for p in self._procs.values():
            if p.uid != me and not 1000 <= p.uid < 60000:  # people, not system accounts (login.defs UID_MIN..UID_MAX)
                continue
            u = by_uid.setdefault(p.uid, {"cpu": 0.0, "memory": 0, "disk": 0.0, "count": 0, "user": p.user})
            u["cpu"] += p.cpu
            u["memory"] += p.memory
            u["disk"] += p.disk
            u["count"] += 1
        for s in self._sessions:
            by_uid.setdefault(int(s["uid"]), {"cpu": 0.0, "memory": 0, "disk": 0.0, "count": 0, "user": s["user"]})
        rows = []
        for uid, u in sorted(by_uid.items(), key=lambda kv: (kv[0] != me, kv[1]["user"])):
            try:
                full = pwd.getpwuid(uid).pw_gecos.split(",")[0]
            except KeyError:
                full = ""
            mine = [s for s in self._sessions if int(s["uid"]) == uid]
            desc = []
            for s in mine:
                where = f"from {s['remoteHost']}" if s["remote"] and s["remoteHost"] else (s["seat"] or s["type"] or "")
                desc.append(" · ".join(x for x in (s["state"].capitalize(), where) if x))
            rows.append(
                {
                    "key": f"uid:{uid}",
                    "uid": uid,
                    "name": u["user"],
                    "fullName": full or u["user"],
                    "count": u["count"],
                    "cpuText": f"{u['cpu']:.1f}%",
                    "memoryText": human_bytes(u["memory"]),
                    "diskText": human_rate(u["disk"]),
                    "cpuHeat": min(1.0, u["cpu"] / 50),
                    "memoryHeat": min(1.0, u["memory"] / total_mem * 4),
                    "diskHeat": min(1.0, u["disk"] / (50 * 1048576)),
                    "sessions": "; ".join(desc),
                    "sessionIds": [s["id"] for s in mine],
                    "me": uid == me,
                }
            )
        self._users.apply(rows)
        self.usersChanged.emit()

    def _history_rows(self) -> None:
        rows = self._hist.rows()
        top = max((r["cpu"] for r in rows), default=0) or 1
        self._history.apply(
            [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "icon": r["icon"],
                    "cpuText": cpu_time_text(r["cpu"]),
                    "diskText": human_bytes(r["disk"]),
                    "share": r["cpu"] / top,
                }
                for r in rows
            ]
        )
        self.historyChanged.emit()

    # ---------------------------------------------------------------- background work
    def _background(self, what: str, fn, *args) -> None:
        self._busy += 1
        self.busyChanged.emit()

        def run() -> None:
            try:
                result: object = fn(*args)
            except system.ActionError as exc:
                result = exc
            except Exception as exc:  # report anything else as text, never crash the window
                result = system.ActionError(str(exc) or exc.__class__.__name__)
            self._done.emit(what, result)

        threading.Thread(target=run, daemon=True).start()

    def _on_done(self, what: str, result: object) -> None:
        if what != "error":
            self._busy = max(0, self._busy - 1)
            self.busyChanged.emit()
        error = str(result) if isinstance(result, Exception) else ""
        if what == "error":
            self.toast.emit("error", str(result))
        elif what == "services":
            self._services_error = error
            if not error:
                self._service_rows(result)  # type: ignore[arg-type]
            self.servicesChanged.emit()
        elif what == "sessions":
            self._sessions_error = error
            self._sessions = [] if error else result  # type: ignore[assignment]
            self._users_rows()
        elif what.startswith("action:"):
            if error:
                self.toast.emit("error", error)
            elif what != "action:quiet":
                self.toast.emit("info", what[len("action:") :])
            self._last_services = 0
            if self._page == "services":
                self.refreshServices()
            self._last_sessions = 0
            self._wake.set()

    def _service_rows(self, rows: list[dict]) -> None:
        main: dict[str, int] = {}
        for p in sorted(self._procs.values(), key=lambda p: (p.started, p.pid)):
            unit = procs.unit_of(p.cgroup)
            if unit.endswith(".service"):
                main.setdefault(unit, p.pid)
        for r in rows:
            r["pid"] = main.get(r["name"], 0) if r["active"] == "active" else 0
        self._services.apply(rows)

    # ---------------------------------------------------------------- properties
    processes = Property(QObject, lambda self: self._processes, constant=True)
    services = Property(QObject, lambda self: self._services, constant=True)
    startupApps = Property(QObject, lambda self: self._startup, constant=True)
    users = Property(QObject, lambda self: self._users, constant=True)
    appHistory = Property(QObject, lambda self: self._history, constant=True)
    perf = Property("QVariantMap", lambda self: self._perf, notify=perfChanged)
    totals = Property("QVariantMap", lambda self: self._totals, notify=perfChanged)
    sortKey = Property(str, lambda self: self._sort, notify=settingsChanged)
    sortDescending = Property(bool, lambda self: self._desc, notify=settingsChanged)
    speed = Property(str, lambda self: self._speed, notify=settingsChanged)
    page = Property(str, lambda self: self._page, notify=settingsChanged)
    serviceScope = Property(str, lambda self: self._scope, notify=settingsChanged)
    servicesError = Property(str, lambda self: self._services_error, notify=servicesChanged)
    sessionsError = Property(str, lambda self: self._sessions_error, notify=usersChanged)
    busy = Property(bool, lambda self: self._busy > 0, notify=busyChanged)
    historySince = Property(
        str, lambda self: time.strftime("%-d %B %Y", time.localtime(self._hist.since)), notify=historyChanged
    )
    hostName = Property(str, lambda self: os.uname().nodename, constant=True)

    # ---------------------------------------------------------------- formatting for QML
    @Slot(float, result=str)
    def bytes(self, n: float) -> str:
        return human_bytes(n)

    @Slot(float, result=str)
    def rate(self, n: float) -> str:
        return human_rate(n)

    @Slot(float, result=str)
    def bits(self, n: float) -> str:
        return human_bits(n)

    @Slot(float, result=str)
    def duration(self, seconds: float) -> str:
        return human_duration(seconds)

    # ---------------------------------------------------------------- view state
    @Slot(str)
    def setPage(self, page: str) -> None:
        if page == self._page:
            return
        self._page = page
        self.settingsChanged.emit()
        if page == "services":
            self.refreshServices()
        elif page == "startup":
            self.refreshStartup()
        elif page == "users":
            self._last_sessions = 0
            self._background("sessions", system.sessions)
        elif page == "history":
            self._history_rows()

    @Slot(str)
    def setSpeed(self, speed: str) -> None:
        if speed in SPEEDS:
            self._speed = speed
            self.settingsChanged.emit()
            self._wake.set()

    @Slot()
    def refreshNow(self) -> None:
        self._wake.set()

    @Slot(str)
    def setSort(self, key: str) -> None:
        if key not in procs.SORT_KEYS:
            return
        if key == self._sort:
            self._desc = not self._desc
        else:
            self._sort, self._desc = key, key not in ("name", "status", "pid")
        self.settingsChanged.emit()
        self._rebuild()

    @Slot(str)
    def setQuery(self, text: str) -> None:
        self._query = text
        self._rebuild()

    @Slot(str)
    def toggle(self, key: str) -> None:
        if key in self._expanded:
            self._expanded.discard(key)
        else:
            self._expanded.add(key)
        self._rebuild()

    # ---------------------------------------------------------------- process actions
    def _targets(self, key: str) -> list[tuple[int, float]]:
        if key.startswith("proc:"):
            _, pid, started = key.split(":", 2)
            return [(int(pid), float(started))]
        return list(self._groups.get(key, []))

    @Slot(str, bool)
    def endTask(self, key: str, tree: bool) -> None:
        """End a group (or one process); with *tree*, everything started by it too. TERM first,
        KILL after three seconds for anything still running."""
        targets = self._targets(key)
        if tree:
            seen: set[int] = set()
            full: list[tuple[int, float]] = []
            for pid, _ in targets:
                for d in procs.descendants(self._procs, pid):
                    if d not in seen and d in self._procs:
                        seen.add(d)
                        full.append((d, self._procs[d].started))
            targets = full
        if not targets:
            return

        def run() -> None:
            done = system.send_signal(targets, signal.SIGTERM)
            if not done:
                raise system.ActionError("Nothing to end: the process has already ended")
            deadline = time.monotonic() + 3
            remaining = targets
            while time.monotonic() < deadline:
                remaining = [t for t in remaining if system._matching(*t) is not None]
                if not remaining:
                    return
                time.sleep(0.2)
            system.send_signal(remaining, signal.SIGKILL)

        self._background("action:quiet", run)

    @Slot(str, int)
    def setPriority(self, key: str, nice: int) -> None:
        targets = self._targets(key)
        if not targets:
            return
        pid, started = min(targets, key=lambda t: t[1])
        self._background("action:quiet", system.set_priority, pid, started, nice)

    @Slot(str)
    def openLocation(self, exe: str) -> None:
        path = exe.removesuffix(" (deleted)")
        if not path or not os.path.exists(path):
            self.toast.emit("error", "The program's file isn't available")
            return
        files = shutil.which("nexus-files")
        if files:
            QProcess.startDetached(files, [path])
            return
        from PySide6.QtDBus import QDBusConnection, QDBusInterface

        bus = QDBusConnection.sessionBus()
        if bus.isConnected():
            fm = QDBusInterface(
                "org.freedesktop.FileManager1", "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1", bus
            )
            reply = fm.call("ShowItems", [QUrl.fromLocalFile(path).toString()], "")
            if not reply.errorName():
                return
        QProcess.startDetached("xdg-open", [os.path.dirname(path)])

    @Slot(str, result=str)
    def runTask(self, command: str) -> str:
        """Start a program the way Run would; returns '' or an error to show next to the field."""
        try:
            argv = shlex.split(command)
        except ValueError:
            return "Check the quotes"
        if not argv:
            return "Type a program"
        exe = os.path.expanduser(argv[0])
        found = exe if os.path.isabs(exe) and os.access(exe, os.X_OK) else shutil.which(exe)
        if not found:
            return f"Can't find “{argv[0]}”"
        ok, _pid = QProcess.startDetached(found, argv[1:], os.path.expanduser("~"))
        return "" if ok else f"“{argv[0]}” couldn't start"

    # ---------------------------------------------------------------- services, startup, users, history
    @Slot(str)
    def setServiceScope(self, scope: str) -> None:
        if scope in ("system", "user") and scope != self._scope:
            self._scope = scope
            self.settingsChanged.emit()
            self._services.apply([])
            self.refreshServices()

    @Slot()
    def refreshServices(self) -> None:
        self._last_services = time.monotonic()
        self._background("services", system.services, self._scope == "user")

    @Slot(str, str)
    def serviceAction(self, name: str, action: str) -> None:
        verb = {
            "start": "Started",
            "stop": "Stopped",
            "restart": "Restarted",
            "enable": "Starts automatically:",
            "disable": "Starts manually:",
        }.get(action, "")
        self._background(
            f"action:{verb} {name.removesuffix('.service')}", system.service_action, name, action, self._scope == "user"
        )

    @Slot()
    def refreshStartup(self) -> None:
        self._startup.apply(system.startup_apps())
        self.startupChanged.emit()

    @Slot(str, bool)
    def setStartup(self, app_id: str, enabled: bool) -> None:
        try:
            system.set_startup(app_id, enabled)
        except (system.ActionError, OSError) as exc:
            self.toast.emit("error", str(exc))
        self.refreshStartup()

    @Slot(str)
    def removeStartup(self, app_id: str) -> None:
        try:
            system.remove_startup(app_id)
        except (system.ActionError, OSError) as exc:
            self.toast.emit("error", str(exc))
        self.refreshStartup()

    @Slot(list)
    def signOut(self, session_ids: list) -> None:
        def run() -> None:
            for sid in session_ids:
                system.sign_out(str(sid))

        self._background("action:Signed out", run)

    @Slot()
    def clearHistory(self) -> None:
        self._hist.clear()
        self._history_rows()


def register() -> Tasks:
    from PySide6.QtQml import qmlRegisterSingletonInstance

    tasks = Tasks.instance()
    qmlRegisterSingletonInstance(Tasks, "NexusTasks.Backend", 1, 0, "Tasks", tasks)
    return tasks
