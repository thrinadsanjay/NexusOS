"""The controller QML talks to.

QML passes app keys and a source kind ("apt", "flatpak", "snap") — never a package name,
a command or a path. Every change is planned first (APT simulates, Flatpak and Snap describe
what will happen), shown in a confirmation dialog, and only then run:

* APT through the NexusOS admin helper (``apt.install`` / ``apt.remove`` / ``apt.purge`` with
  the confirmed change list, which the helper re-checks);
* Flatpak per user, no root;
* Snap through snapd, which asks polkit itself.
"""

from __future__ import annotations

import contextlib
import logging
import re
import shutil
import subprocess
import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from nexus_software import appstream, catalog, flatpak, nexus_apps, ratings, settings, snap

log = logging.getLogger("nexus-software")
KINDS = ("apt", "flatpak", "snap")
DESKTOP_ID_RE = re.compile(r"^[A-Za-z0-9._-]+\.desktop$")


def _core():
    """nexus_core (packages + admin helper client), or None when python3-nexus-core is missing."""
    try:
        from nexus_core import agent_client, packages, privilege, validation

        return packages, agent_client, privilege, validation
    except ImportError:
        return None


def logo_url() -> str:
    from pathlib import Path

    from PySide6.QtCore import QUrl

    for p in (
        Path("/usr/share/icons/hicolor/scalable/apps/nexus-software.svg"),
        Path(__file__).resolve().parents[3] / "branding/icons/nexus-software.svg",
    ):
        if p.exists():
            return QUrl.fromLocalFile(str(p)).toString()
    return ""


_BACKEND: Software | None = None
_OPTIONS: dict[str, bool] = {"own_password_prompt": True, "load": True}
_REGISTERED = False


def register_qml_type(own_password_prompt: bool = True, load: bool = True) -> None:
    """Make ``import NexusSoftware.Backend`` provide the singleton ``Software``. Call before the
    QML engine starts (registering types later breaks Qt's type registry); the controller itself
    is created when QML first uses it."""
    global _REGISTERED
    _OPTIONS.update(own_password_prompt=own_password_prompt, load=load)
    if _REGISTERED:
        return
    from PySide6.QtQml import qmlRegisterSingletonType

    qmlRegisterSingletonType(Software, "NexusSoftware.Backend", 1, 0, "Software", lambda _engine: backend())
    _REGISTERED = True


def registered() -> bool:
    return _REGISTERED


def backend() -> Software:
    """The process-wide Software controller (created on first use)."""
    global _BACKEND
    if _BACKEND is None:
        from PySide6.QtQml import QQmlEngine

        _BACKEND = Software(**_OPTIONS)
        QQmlEngine.setObjectOwnership(_BACKEND, QQmlEngine.ObjectOwnership.CppOwnership)  # Python owns it
    return _BACKEND


def register_qml(own_password_prompt: bool = True, load: bool = True) -> Software:
    """Standalone app: register the QML type and create the controller now."""
    register_qml_type(own_password_prompt, load)
    return backend()


def add_theme_icons(engine) -> None:
    """``image://theme/<name>``: icons from the desktop icon theme, for AppStream stock icons."""
    if engine.imageProvider("theme") is not None:
        return
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QIcon, QPixmap
    from PySide6.QtQuick import QQuickImageProvider

    class ThemeIcons(QQuickImageProvider):
        def __init__(self) -> None:
            super().__init__(QQuickImageProvider.ImageType.Pixmap)

        def requestPixmap(self, name: str, size, requested: QSize) -> QPixmap:
            px = 128 if not requested.isValid() or requested.width() <= 0 else requested.width()
            icon = QIcon.fromTheme(name)
            pm = icon.pixmap(px, px) if not icon.isNull() else QPixmap()
            if size is not None and not pm.isNull():
                size.setWidth(pm.width())
                size.setHeight(pm.height())
            return pm

    engine.addImageProvider("theme", ThemeIcons())


def human_size(n: float | int | None) -> str:
    if not n:
        return ""
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1000
    return ""


class Software(QObject):
    changed = Signal()
    pageChanged = Signal()
    jobChanged = Signal()
    planChanged = Signal()
    toast = Signal(str, str)  # kind, text
    authRequested = Signal("QVariantMap")
    _call = Signal(object)

    def __init__(self, parent: QObject | None = None, load: bool = True, own_password_prompt: bool = True) -> None:
        """*own_password_prompt*: False when a host (the Command Center) already answers the admin
        helper's password requests with its own box."""
        super().__init__(parent)
        self._call.connect(self._run_on_main)
        self._apps: dict[str, catalog.App] = {}
        self._ratings: dict[str, dict] = {}
        self._settings = settings.load()
        self._results: list[dict] = []
        self._featured: list[dict] = []
        self._installed: list[dict] = []
        self._updates: list[dict] = []
        self._nexus: list[dict] = []
        self._query = ""
        self._category = ""
        self._loading = False
        self._page: dict = {}
        self._plan: dict = {}
        self._pending: dict = {}  # what confirm() runs; never exposed to QML
        self._job: dict = {"running": False, "title": "", "percent": 0, "message": "", "ok": True}
        self._cancel = threading.Event()
        self._session = None
        self._auth_answer: str | None = None
        self._auth_event = threading.Event()
        self._apt_installed: dict[str, str] = {}
        core = _core()
        if core and own_password_prompt:
            core[2].set_password_provider(self._ask_password)
        if load:
            self.reload()

    # ------------------------------------------------------------------ threading
    @Slot(object)
    def _run_on_main(self, fn: Callable[[], None]) -> None:
        fn()

    def _bg(
        self, work: Callable[[], Any], done: Callable[[Any], None], fail: Callable[[str], None] | None = None
    ) -> None:
        def run() -> None:
            try:
                result = work()
            except Exception as exc:  # reported to the UI, never raised into Qt
                log.warning("background task failed: %s", exc)
                msg = str(exc) or exc.__class__.__name__
                self._call.emit(lambda: (fail or (lambda m: self.toast.emit("error", m)))(msg))
                return
            self._call.emit(lambda: done(result))

        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------------------------ properties
    loading = Property(bool, lambda self: self._loading, notify=changed)
    results = Property("QVariantList", lambda self: self._results, notify=changed)
    featured = Property("QVariantList", lambda self: self._featured, notify=changed)
    installedApps = Property("QVariantList", lambda self: self._installed, notify=changed)
    updates = Property("QVariantList", lambda self: self._updates, notify=changed)
    nexusApps = Property("QVariantList", lambda self: self._nexus, notify=changed)
    query = Property(str, lambda self: self._query, notify=changed)
    category = Property(str, lambda self: self._category, notify=changed)
    prefs = Property("QVariantMap", lambda self: self._settings, notify=changed)
    page = Property("QVariantMap", lambda self: self._page, notify=pageChanged)
    plan = Property("QVariantMap", lambda self: self._plan, notify=planChanged)
    job = Property("QVariantMap", lambda self: self._job, notify=jobChanged)

    def _get_categories(self) -> list[dict]:
        counts: dict[str, int] = {}
        for a in self._apps.values():
            counts[a.category] = counts.get(a.category, 0) + 1
        return [{"key": k, "name": n, "count": counts.get(k, 0)} for k, n, _ in appstream.CATEGORIES]

    categories = Property("QVariantList", _get_categories, notify=changed)

    def _get_sources(self) -> dict:
        return {
            "apt": {"enabled": True, "available": _core() is not None},
            "nexus": {"enabled": True, "available": bool(self._nexus)},
            "flathub": {"enabled": bool(self._settings["flathub"]), "available": flatpak.available()},
            "snap": {"enabled": bool(self._settings["snap"]), "available": snap.available()},
        }

    sources = Property("QVariantMap", _get_sources, notify=changed)
    logo = Property(str, lambda self: logo_url(), constant=True)

    @Slot(str, result=bool)
    def hasIcon(self, name: str) -> bool:
        """True if the desktop icon theme has *name* (AppStream stock icons)."""
        from PySide6.QtGui import QIcon

        return bool(name) and QIcon.hasThemeIcon(name)

    # ------------------------------------------------------------------ catalogue
    @Slot()
    def reload(self) -> None:
        self._loading = True
        self.changed.emit()
        prefs = dict(self._settings)

        def work() -> dict:
            core = _core()
            apt_installed = core[0].installed_versions() if core else {}
            flat = flatpak.installed() if prefs["flathub"] else []
            apps = catalog.build(
                appstream.apt_components(),
                appstream.flatpak_components() if prefs["flathub"] else [],
                apt_installed,
                {f.ref: f.version or "installed" for f in flat},
            )
            snaps = snap.installed() if prefs["snap"] and snap.available() else []
            return {
                "apps": apps,
                "apt_installed": apt_installed,
                "snaps": snaps,
                "nexus": nexus_apps.entries() if prefs["nexus_apps"] else [],
                "ratings": ratings.load(fetch=prefs["online_extras"]),
            }

        def done(r: dict) -> None:
            self._apps, self._apt_installed, self._ratings = r["apps"], r["apt_installed"], r["ratings"]
            self._nexus = r["nexus"]
            self._snaps = r["snaps"]
            self._featured = [a.card(self._ratings) for a in catalog.featured(self._apps)]
            self._refresh_lists()
            self._loading = False
            self.changed.emit()
            self.checkUpdates()

        def fail(msg: str) -> None:
            self._loading = False
            self.changed.emit()
            self.toast.emit("error", msg)

        self._bg(work, done, fail)

    def _refresh_lists(self) -> None:
        self._results = [a.card(self._ratings) for a in catalog.search(self._apps, self._query, self._category)]
        inst = [a.card(self._ratings) for a in self._apps.values() if a.installed]
        for s in getattr(self, "_snaps", []):
            inst.append(
                {
                    "key": f"snap:{s['name']}",
                    "name": s["title"],
                    "summary": s["summary"],
                    "installed": "snap",
                    "icon": "",
                    "iconName": "",
                    "sources": ["snap"],
                    "stars": 0,
                    "ratings": 0,
                    "category": "",
                }
            )
        self._installed = sorted(inst, key=lambda c: c["name"].lower())

    @Slot(str)
    def search(self, term: str) -> None:
        self._query = term[:100]
        self._refresh_lists()
        self.changed.emit()

    @Slot(str)
    def showCategory(self, key: str) -> None:
        self._category = key if key in catalog.CATEGORY_NAMES else ""
        self._query = ""
        self._refresh_lists()
        self.changed.emit()

    # ------------------------------------------------------------------ app page
    @Slot(str)
    def openApp(self, key: str) -> None:
        if key.startswith("snap:"):
            name = key[5:]
            app = catalog.App(key=key, name=name, sources=[catalog.Source("snap", name, "Snap Store", "installed")])
        else:
            app = self._apps.get(key)
        if app is None:
            return
        self._page = app.page(self._ratings, online=self._settings["online_extras"])
        for s in self._page["sourceList"]:
            s.update(details=False, version="", size="", sandbox="", updates="")
        self.pageChanged.emit()
        snap_on = self._settings["snap"] and snap.available()

        def work() -> dict:
            out: dict[str, Any] = {"sources": {}, "snap": None, "permissions": {}}
            core = _core()
            for s in app.sources:
                try:
                    if s.kind == "apt" and core:
                        d = core[0].details(s.ident)
                        out["sources"][s.ident] = {
                            "version": d.candidate_version or d.version or "",
                            "size": human_size((d.installed_size_kib or 0) * 1024),
                            "download": human_size(d.download_size_bytes),
                        }
                    elif s.kind == "flatpak":
                        info = flatpak.remote_info(s.ident)
                        out["sources"][s.ident] = {
                            "version": info.get("version", ""),
                            "size": info.get("installed size", info.get("installed", "")),
                            "download": info.get("download size", info.get("download", "")),
                        }
                        out["permissions"]["flatpak"] = flatpak.permissions(s.ident)
                    elif s.kind == "snap" and snap.available():
                        out["permissions"]["snap"] = snap.connections(s.ident)
                except Exception as exc:  # one source failing never hides the others
                    out["sources"][s.ident] = {"error": str(exc)[:200]}
            if snap_on and not any(s.kind == "snap" for s in app.sources):
                for cand in [*(s.ident for s in app.sources if s.kind == "apt"), app.name.lower().replace(" ", "-")]:
                    with contextlib.suppress(snap.SnapError):
                        info = snap.info(snap.check_name(cand))
                        if info:
                            out["snap"] = info
                            break
            return out

        def done(r: dict) -> None:
            if self._page.get("key") != key:
                return  # the user moved on
            page = dict(self._page)
            lst = []
            for s in page["sourceList"]:
                extra = r["sources"].get(s["id"], {})
                lst.append({**s, **extra, "details": True, **self._source_traits(s["kind"])})
            if r["snap"]:
                sn = r["snap"]
                lst.append(
                    {
                        "kind": "snap",
                        "id": sn["name"],
                        "origin": "Snap Store",
                        "installedVersion": "",
                        "version": sn["version"],
                        "size": human_size(sn["size"]),
                        "download": "",
                        "details": True,
                        "publisher": sn["publisher"],
                        **self._source_traits("snap", sn["confinement"]),
                    }
                )
            for s in lst:
                s["enabled"] = (
                    s["kind"] == "apt"
                    or (s["kind"] == "flatpak" and self._settings["flathub"])
                    or (s["kind"] == "snap" and self._settings["snap"])
                )
            page["sourceList"] = lst
            page["permissions"] = r["permissions"]
            self._page = page
            self.pageChanged.emit()

        self._bg(work, done)

    @staticmethod
    def _source_traits(kind: str, confinement: str = "strict") -> dict:
        if kind == "apt":
            return {
                "title": "System package",
                "sandbox": "No sandbox",
                "sandboxRisk": "warn",
                "updates": "Updates with the system",
            }
        if kind == "flatpak":
            return {"title": "Flatpak", "sandbox": "Sandboxed", "sandboxRisk": "ok", "updates": "Updates separately"}
        strict = confinement == "strict"
        return {
            "title": "Snap",
            "sandbox": "Strict confinement" if strict else "Classic (no sandbox)",
            "sandboxRisk": "ok" if strict else "warn",
            "updates": "Refreshes automatically",
        }

    @Slot()
    def closeApp(self) -> None:
        self._page = {}
        self.pageChanged.emit()

    # ------------------------------------------------------------------ plans
    def _find_source(self, key: str, kind: str) -> dict | None:
        if kind not in KINDS or self._page.get("key") != key:
            return None
        return next((s for s in self._page.get("sourceList", []) if s["kind"] == kind), None)

    @Slot(str, str)
    def requestInstall(self, key: str, kind: str) -> None:
        self._request("install", key, kind)

    @Slot(str, str)
    def requestRemove(self, key: str, kind: str) -> None:
        self._request("remove", key, kind)

    def _request(self, action: str, key: str, kind: str) -> None:
        src = self._find_source(key, kind)
        if src is None or self._job["running"]:
            return
        if not src.get("enabled", kind == "apt"):
            self.toast.emit("info", "Turn this source on in Sources first")
            return
        name = self._page.get("name", key)
        ident = src["id"]

        def work() -> dict:
            if kind == "apt":
                core = _core()
                if not core:
                    raise RuntimeError("APT support needs python3-nexus-core")
                core[3].package_name(ident)
                plan = core[0].plan("install" if action == "install" else "remove", [ident])
                return {"changes": [c.model_dump() for c in plan.changes], "warnings": plan.warnings}
            if kind == "flatpak":
                flatpak.check_ref(ident)
                return {
                    "changes": [{"action": action, "name": ident, "new_version": src.get("version", "")}],
                    "warnings": [],
                }
            snap.check_name(ident)
            return {
                "changes": [{"action": action, "name": ident, "new_version": src.get("version", "")}],
                "warnings": [],
            }

        def done(r: dict) -> None:
            self._pending = {"action": action, "kind": kind, "ident": ident, "name": name, "changes": r["changes"]}
            removing = action == "remove"
            data_label = {
                "apt": "Also remove system settings (purge)",
                "flatpak": "Also remove my app data",
                "snap": "Also remove app data (no snapshot)",
            }[kind]
            self._plan = {
                "action": action,
                "kind": kind,
                "name": name,
                "title": f"{'Remove' if removing else 'Install'} {name}?",
                "changes": r["changes"],
                "warnings": r["warnings"],
                "counts": self._counts(r["changes"]),
                "dataOption": data_label if removing else "",
                "auth": {
                    "apt": "Asks for your password once.",
                    "flatpak": "Installed for you only; no password.",
                    "snap": "snapd may ask for your password.",
                }[kind],
                "permissions": (self._page.get("permissions") or {}).get(kind, []) if not removing else [],
            }
            self.planChanged.emit()

        self._bg(work, done)

    @staticmethod
    def _counts(changes: list[dict]) -> dict:
        out: dict[str, int] = {}
        for c in changes:
            out[c["action"]] = out.get(c["action"], 0) + 1
        return out

    @Slot()
    def dismissPlan(self) -> None:
        self._plan, self._pending = {}, {}
        self.planChanged.emit()

    # ------------------------------------------------------------------ jobs
    def _set_job(self, **kw: Any) -> None:
        self._job = {**self._job, **kw}
        self.jobChanged.emit()

    @Slot(bool)
    def confirm(self, remove_data: bool) -> None:
        p = self._pending
        if not p or self._job["running"]:
            return
        self._plan, self._pending = {}, {}
        self.planChanged.emit()
        verb = "Installing" if p["action"] == "install" else "Removing"
        self._cancel.clear()
        self._set_job(running=True, title=f"{verb} {p['name']}", percent=0, message="Starting…", ok=True)

        def progress(message: str, percent: float | None = None) -> None:
            self._call.emit(
                lambda: self._set_job(message=message[:160], **({"percent": percent} if percent is not None else {}))
            )

        def work() -> None:
            if p["kind"] == "apt":
                self._run_apt(p, remove_data, progress)
            elif p["kind"] == "flatpak":
                if p["action"] == "install":
                    flatpak.install(p["ident"], lambda line, pc: progress(line, pc), self._cancel.is_set)
                else:
                    flatpak.uninstall(p["ident"], remove_data, lambda line, pc: progress(line, pc), self._cancel.is_set)
            else:
                change = snap.change(p["ident"], p["action"], purge=remove_data)
                snap.wait(change, lambda msg, pc: progress(msg, pc), self._cancel.is_set)

        def done(_: Any) -> None:
            self._set_job(running=False, percent=100, message="Done", ok=True)
            self.toast.emit("success", f"{p['name']} {'installed' if p['action'] == 'install' else 'removed'}")
            if p.get("then"):  # flatpak / snapd installed for a source: turn the source on now
                self.setSource(p["then"], True)
                return
            key = self._page.get("key")
            self.reload()
            if key:
                self.openApp(key)

        def fail(msg: str) -> None:
            self._set_job(running=False, message=msg[:200], ok=False)
            self.toast.emit("error", msg[:200])

        self._bg(work, done, fail)

    def _run_apt(self, p: dict, purge: bool, progress) -> None:
        core = _core()
        if not core:
            raise RuntimeError("APT support needs python3-nexus-core")
        packages, agent_client = core[0], core[1]
        operation = "install" if p["action"] == "install" else ("purge" if purge else "remove")
        if operation == "purge":  # the confirmed list was for remove: plan again so the helper can verify it
            expected = [f"{c.action}:{c.name}" for c in packages.plan("purge", [p["ident"]]).changes]
        else:
            expected = [f"{c['action']}:{c['name']}" for c in p["changes"]]
        session = agent_client.open_session(
            f"apt.{operation}",
            {"packages": [p["ident"]], "expected": expected},
            label=f"{operation.title()} {p['name']}",
        )
        self._session = session
        try:
            for event in session.events():
                if self._cancel.is_set():
                    session.cancel()
                if event.get("type") == "progress":
                    progress(event.get("message") or event.get("phase", ""), float(event.get("percent", 0) or 0))
                elif event.get("type") == "result":
                    data = event.get("data") or {}
                    if data.get("cancelled"):
                        raise RuntimeError("cancelled")
                    return
        finally:
            self._session = None

    @Slot()
    def cancelJob(self) -> None:
        self._cancel.set()
        if self._session is not None:
            with contextlib.suppress(Exception):
                self._session.cancel()

    @Slot()
    def dismissJob(self) -> None:
        if not self._job["running"]:
            self._set_job(title="", message="", percent=0, ok=True)

    # ------------------------------------------------------------------ updates
    # Counts APT and Flatpak updates; Nexus Updates installs them.
    @Slot()
    def checkUpdates(self) -> None:
        prefs = dict(self._settings)

        def work() -> list[dict]:
            out: list[dict] = []
            core = _core()
            if core:
                with contextlib.suppress(Exception):
                    out += [
                        {"kind": "apt", "name": u.name, "version": u.candidate_version, "security": u.security}
                        for u in core[0].simulate_upgrade()
                    ]
            if prefs["flathub"]:
                out += [{"kind": "flatpak", "name": r.split("/")[1], "version": ""} for r in flatpak.updates()]
            return out

        def done(r: list[dict]) -> None:
            self._updates = r
            self.changed.emit()

        self._bg(work, done, lambda _m: None)

    @Slot()
    def openUpdates(self) -> None:
        """Updates live in Nexus Updates when installed; otherwise the Command Center."""
        for argv in (["nexus-updates"], ["nexus-center", "--page", "packages", "--intent", "updates"]):
            if shutil.which(argv[0]):
                subprocess.Popen([shutil.which(argv[0]), *argv[1:]], start_new_session=True)
                return
        self.toast.emit("info", "No update tool is installed")

    # ------------------------------------------------------------------ sources & settings
    @Slot(str, bool)
    def setSource(self, kind: str, on: bool) -> None:
        if kind not in ("flathub", "snap") or self._job["running"]:
            return
        if not on:
            self._settings = settings.save({kind: False})
            self.changed.emit()
            self.reload()
            return
        tool = "flatpak" if kind == "flathub" else "snapd"
        if (kind == "flathub" and not flatpak.available()) or (kind == "snap" and not snap.available()):
            self._plan_tool(tool, kind)
            return
        if kind == "snap":
            self._settings = settings.save({"snap": True})
            self.changed.emit()
            self.reload()
            return
        self._set_job(
            running=True, title="Turning on Flathub", percent=0, message="Downloading the Flathub catalogue…", ok=True
        )

        def done(_: Any) -> None:
            self._settings = settings.save({"flathub": True})
            self._set_job(running=False, percent=100, message="Flathub is on", ok=True)
            self.reload()

        def fail(msg: str) -> None:
            self._set_job(running=False, message=msg[:200], ok=False)

        self._bg(flatpak.enable_flathub, done, fail)

    def _plan_tool(self, tool: str, kind: str) -> None:
        """flatpak / snapd are not installed: install the package first (confirmed like any app)."""
        core = _core()
        if not core:
            self.toast.emit("error", f"Install {tool} first")
            return

        def work() -> dict:
            plan = core[0].plan("install", [tool])
            return {"changes": [c.model_dump() for c in plan.changes], "warnings": plan.warnings}

        def done(r: dict) -> None:
            label = "Flathub" if kind == "flathub" else "the Snap Store"
            self._pending = {
                "action": "install",
                "kind": "apt",
                "ident": tool,
                "name": tool,
                "changes": r["changes"],
                "then": kind,
            }
            self._plan = {
                "action": "install",
                "kind": "apt",
                "name": tool,
                "title": f"Install {tool} to use {label}?",
                "changes": r["changes"],
                "warnings": r["warnings"],
                "counts": self._counts(r["changes"]),
                "dataOption": "",
                "auth": "Asks for your password once.",
                "permissions": [],
            }
            self.planChanged.emit()

        self._bg(work, done)

    @Slot(str, bool)
    def setPreference(self, key: str, value: bool) -> None:
        if key in ("online_extras", "nexus_apps"):
            self._settings = settings.save({key: bool(value)})
            self.changed.emit()
            self.reload()

    # ------------------------------------------------------------------ other actions
    @Slot(str)
    def openNexusApp(self, app_id: str) -> None:
        if not nexus_apps.open_in_command_center(app_id):
            self.toast.emit("error", "The Command Center is not installed")

    @Slot(str)
    def launch(self, key: str) -> None:
        app = self._apps.get(key)
        inst = app.installed if app else None
        if key.startswith("snap:"):
            argv = ["snap", "run", snap.check_name(key[5:])]
        elif inst and inst.kind == "flatpak":
            argv = ["flatpak", "run", flatpak.check_ref(inst.ident).split("/")[1]]
        elif app and DESKTOP_ID_RE.match(app.launchable or ""):
            argv = ["kstart", "--application", app.launchable]
            if not shutil.which("kstart"):
                argv = ["gtk-launch", app.launchable]
        else:
            self.toast.emit("info", "Open it from the application menu")
            return
        exe = shutil.which(argv[0])
        if not exe:
            self.toast.emit("error", f"{argv[0]} is not available")
            return
        subprocess.Popen([exe, *argv[1:]], start_new_session=True)

    # ------------------------------------------------------------------ password box (admin helper)
    def _ask_password(self, request) -> str | None:
        if threading.current_thread() is threading.main_thread():
            return None
        self._auth_answer = None
        self._auth_event.clear()
        info = {"user": request.user, "action": request.action, "detail": request.detail, "error": request.error or ""}
        self._call.emit(lambda: self.authRequested.emit(info))
        if not self._auth_event.wait(timeout=300):
            return None
        answer, self._auth_answer = self._auth_answer, None
        return answer

    @Slot(str)
    def submitPassword(self, password: str) -> None:
        self._auth_answer = password or None
        self._auth_event.set()
