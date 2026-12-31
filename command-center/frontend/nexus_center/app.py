"""Nexus Command Center application shell.

Startup cost is kept low: only the shell (sidebar, header, palette) is created at
launch. Module controllers are imported and instantiated the first time their page
is opened; pages are loaded by a single Loader, so hidden pages hold no QML objects.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
import threading
import time
from collections.abc import Callable, MutableMapping
from pathlib import Path
from typing import Any

PROCESS_START = time.monotonic()

from nexus_core import favourites, notifications, privilege, search, services, settings, windows  # noqa: E402
from nexus_core.log import get_logger  # noqa: E402
from nexus_core.store import default_store  # noqa: E402
from PySide6.QtCore import Q_ARG, Property, QMetaObject, QObject, QTimer, QUrl, Signal, Slot  # noqa: E402
from PySide6.QtGui import QGuiApplication, QIcon  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtQuick import QQuickWindow  # noqa: E402

from nexus_center import __version__  # noqa: E402
from nexus_center.base import ModuleController, to_qml  # noqa: E402
from nexus_center.tasks import TaskRunner  # noqa: E402
from nexus_center.windowing import (  # noqa: E402
    WindowController,
    hand_over,
    instance_name,
    serve,
    start_detached,
)

log = get_logger("center")

# Top level of the two-level navigation; modules name theirs in module.json ("category").
HEALTH_INTERVAL_S = 60  # background application health checks (Settings; 0 = off)

NAV_CATEGORIES = [
    {
        "id": "favourites",
        "title": "Favourites",
        "short": "Pinned",
        "glyph": "star",
        "subtitle": "Pages and applications you pinned",
    },
    {"id": "home", "title": "Home", "short": "Home", "glyph": "home", "subtitle": "Dashboard"},
    {
        "id": "system",
        "title": "System",
        "short": "System",
        "glyph": "desktop",
        "subtitle": "Software, settings, security and history",
    },
    {
        "id": "workspace",
        "title": "Workspace",
        "short": "Work",
        "glyph": "terminal",
        "subtitle": "Files and remote servers",
    },
    {
        "id": "infrastructure",
        "title": "Infrastructure",
        "short": "Infra",
        "glyph": "infra",
        "subtitle": "Containers, storage and the network edge",
    },
    {"id": "apps", "title": "NexusApps", "short": "Apps", "glyph": "apps", "subtitle": "Nexus Applications"},
]

# Icon for a Nexus Application by its registry category (the navigation and the cards).
APP_GLYPHS = {"AI": "spark", "Automation": "terminal", "Remote access": "desktop", "Infrastructure": "infra"}


def app_glyph(category: str) -> str:
    return APP_GLYPHS.get(category, "apps")


HERE = Path(__file__).resolve().parent


def _first_existing(*candidates: Path) -> Path:
    for c in candidates:
        if c.exists():
            return c
    return candidates[-1]


def qml_dir() -> Path:
    return (
        Path(os.environ.get("NEXUSOS_CC_QML", ""))
        if os.environ.get("NEXUSOS_CC_QML")
        else _first_existing(Path("/usr/share/nexusos-command-center/qml"), HERE.parent / "qml")
    )


def configure_qml_cache(env: MutableMapping[str, str] | None = None) -> Path | None:
    """Point Qt's compiled-QML cache at a directory named after the QML files' contents.

    Qt reuses a cached compilation while the source file's modification time is unchanged.
    Packages built from the same changelog entry give every file the same mtime, so an
    updated page could keep running its old compiled QML next to the new Python code (a
    blank page). A content hash changes with every edit; older cache directories are removed.
    """
    env = os.environ if env is None else env
    if env.get("QML_DISK_CACHE_PATH") or env.get("QML_DISABLE_DISK_CACHE"):
        return None
    import hashlib

    digest = hashlib.sha256()
    for root in (qml_dir(), modules_dir()):
        for f in sorted(root.rglob("*.qml")) + sorted(root.rglob("qmldir")):
            digest.update(str(f.relative_to(root)).encode() + b"\0" + f.read_bytes())
    base = Path(env.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "nexusos" / "qmlcache"
    target = base / digest.hexdigest()[:16]
    try:
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        for old in base.iterdir():
            if old != target and old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
    except OSError:
        return None  # no writable cache: Qt falls back to its default location
    env["QML_DISK_CACHE_PATH"] = str(target)
    return target


def modules_dir() -> Path:
    return (
        Path(os.environ["NEXUSOS_CC_MODULES"])
        if os.environ.get("NEXUSOS_CC_MODULES")
        else _first_existing(Path("/usr/share/nexusos-command-center/modules"), HERE.parents[1] / "modules")
    )


def discover_modules(root: Path | None = None) -> list[dict[str, Any]]:
    root = root or modules_dir()
    found = []
    for manifest in sorted(root.glob("*/module.json")):
        meta = json.loads(manifest.read_text())
        meta["dir"] = str(manifest.parent)
        meta["pageUrl"] = QUrl.fromLocalFile(str(manifest.parent / meta.get("page", "Page.qml"))).toString()
        found.append(meta)
    return sorted(found, key=lambda m: m.get("order", 100))


def _installed_apps() -> list[str]:
    try:
        from nexus_core.apps import lifecycle

        return lifecycle.installed_ids()
    except Exception:  # the sidebar never fails over this
        return []


def module_available(
    meta: dict[str, Any],
    which: Callable[[str], str | None] = shutil.which,
    installed_apps: Callable[[], list[str]] = _installed_apps,
) -> bool:
    """A module with ``requires`` is shown once one of ``requires.commands`` is installed on the
    host or one of ``requires.apps`` is installed as a Nexus Application (e.g. Ollama in a
    container, with no ``ollama`` program on the host)."""
    requires = meta.get("requires") or {}
    commands = requires.get("commands") or []
    apps = requires.get("apps") or []
    if not commands and not apps:
        return True
    return any(which(c) for c in commands) or bool(apps and set(apps) & set(installed_apps()))


def sidebar_modules(
    modules: list[dict[str, Any]],
    which: Callable[[str], str | None] = shutil.which,
    installed_apps: Callable[[], list[str]] = _installed_apps,
) -> list[dict]:
    """Modules for the navigation: installed tools only; the bell replaces the Notifications entry."""
    return [
        {k: v for k, v in m.items() if k != "dir"}
        for m in modules
        if m.get("sidebar", True) and module_available(m, which, installed_apps)
    ]


def opens_in_window(modules: list[dict[str, Any]], page: str, enabled: bool = True) -> bool:
    """Applications (module.json "window": true) open in their own window when *enabled*."""
    meta = next((m for m in modules if m["id"] == page), None)
    return bool(enabled and meta and meta.get("window"))


def page_message(page: str, intent: str = "") -> str:
    """Single-instance message asking a window to show *page* (and pass it *intent*)."""
    return f"page:{page}" + (f"\n{intent}" if intent else "")


def parse_page_message(message: str) -> tuple[str, str]:
    body = message.removeprefix("page:")
    page, _, intent = body.partition("\n")
    return page, intent


def register_optional_qml() -> None:
    """QML types of optional NexusOS apps that pages embed (registered before the engine starts:
    later registration breaks Qt's type registry). Nexus Software: the Software Center's app
    catalogue, and Nexus Updates: its Updates and History tabs. Their password requests go to
    the Command Center's own password box."""

    for module, name in (("nexus_software.service", "Nexus Software"), ("nexus_updates.service", "Nexus Updates")):
        try:
            service = importlib.import_module(module)
        except ImportError:  # not installed: the Software Center shows its package tabs instead
            continue
        try:
            service.register_qml_type(own_password_prompt=False)
        except Exception:  # never let an optional app stop the Command Center from starting
            log.exception("could not register %s for QML", name)


def load_controller_class(meta: dict[str, Any]) -> type[ModuleController]:
    path = Path(meta["dir"]) / meta.get("controller", "controller.py")
    spec = importlib.util.spec_from_file_location(f"nexus_center_module_{meta['id']}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load module controller {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, meta.get("class", "Controller"))


class AppController(QObject):
    themeChanged = Signal()
    preferencesChanged = Signal()
    unreadChanged = Signal()
    modulesChanged = Signal()
    noticePanelRequested = Signal(bool)  # open/close the bell panel (screenshots)
    searchChanged = Signal()
    pageTimed = Signal(str, float)
    toastRequested = Signal(str, str)
    navigateRequested = Signal(str, str)
    accessChanged = Signal()
    navChanged = Signal()
    launchersChanged = Signal()
    favouritesChanged = Signal()
    healthChanged = Signal()
    authRequested = Signal("QVariantMap")  # the floating password box (Main.qml)
    authPreviewClosed = Signal()

    def __init__(self, tasks: TaskRunner, modules: list[dict[str, Any]]) -> None:
        super().__init__()
        self.tasks = tasks
        self._modules = modules
        self._sidebar = sidebar_modules(modules)
        self._controllers: dict[str, ModuleController] = {}
        self._module_errors: dict[str, str] = {}  # page id -> why its controller did not load
        self._results: list[dict] = []
        self._unread = 0
        self._notices: list = []
        self._search_job = 0
        self.timings: dict[str, float] = {}
        store = default_store()
        self._dark = bool(store.get_setting("ui.dark", True))
        self._interval = int(store.get_setting("ui.monitoring_interval_ms", 5000))
        self._nav_collapsed = bool(store.get_setting("ui.nav_collapsed", False))
        self._nav_autohide = bool(store.get_setting("ui.nav_autohide", False))
        self._app_windows = bool(store.get_setting("ui.app_windows", True))
        self.smoke = False  # set by main(): screenshots and smoke runs never open other windows
        self._app_names: dict[str, tuple[str, str, str]] | None = None
        self._favourites: list = self._resolve_favourites()
        self._unread_timer = QTimer(self)
        self._unread_timer.timeout.connect(self.refreshUnread)
        self._unread_timer.start(60_000)  # cheap SQLite count once a minute
        QTimer.singleShot(0, self.refreshUnread)
        # Application health (Docker, endpoints, Gateway): checked in the background while the
        # Command Center runs; notifies once per change. 0 in Settings turns it off.
        self._health: dict[str, dict] = {}
        self._health_busy = False
        self._health_interval = int(store.get_setting("ui.health_interval_s", HEALTH_INTERVAL_S))
        self._health_timer = QTimer(self)
        self._health_timer.timeout.connect(self.checkHealth)
        if self._health_interval > 0:
            self._health_timer.start(self._health_interval * 1000)
            QTimer.singleShot(8000, self.checkHealth)
        self._access = to_qml(privilege.access())
        self._auth_answer: str | None = None
        self._auth_event = threading.Event()
        privilege.set_password_provider(self._ask_password)
        privilege.add_listener(self._access_changed)
        self.accessChanged.connect(self._reload_access)  # queued: listeners fire in worker threads

    # ------------------------------------------------------------ access / sudo authentication
    def _get_access(self) -> dict:
        return self._access

    access = Property("QVariantMap", _get_access, notify=accessChanged)

    def _get_can_admin(self) -> bool:
        return self._access.get("admin") != "none"

    canAdmin = Property(bool, _get_can_admin, notify=accessChanged)

    def _access_changed(self) -> None:
        self.accessChanged.emit()

    @Slot()
    def _reload_access(self) -> None:
        fresh = to_qml(privilege.access())
        if fresh != self._access:
            self._access = fresh
            self.accessChanged.emit()

    def _ask_password(self, request: privilege.AuthRequest) -> str | None:
        """Password provider for nexus_core.privilege: runs in a worker thread, waits for the QML dialog."""
        if threading.current_thread() is threading.main_thread():
            log.error("sudo authentication requested on the UI thread; refusing to block it")
            return None
        self._auth_answer = None
        self._auth_event.clear()
        self.authRequested.emit(
            {
                "user": request.user,
                "action": request.action,
                "detail": request.detail,
                "attempt": request.attempt,
                "error": request.error or "",
            }
        )
        if not self._auth_event.wait(timeout=300):
            return None
        answer, self._auth_answer = self._auth_answer, None
        return answer

    @Slot(str)
    def submitPassword(self, password: str) -> None:
        self._auth_answer = password
        self._auth_event.set()

    @Slot()
    def previewAuthPrompt(self) -> None:
        """Show the password box with sample text (screenshots only; nothing waits for an answer)."""
        user = self._access.get("user", "user")
        self.authRequested.emit(
            {
                "user": user,
                "action": "Restart nginx.service",
                "detail": "service.control",
                "attempt": 2,
                "error": "Incorrect password, try again",
            }
        )

    @Slot()
    def closeAuthPreview(self) -> None:
        self.authPreviewClosed.emit()

    @Slot()
    def cancelAuth(self) -> None:
        self._auth_answer = None
        self._auth_event.set()

    # ------------------------------------------------------------ theme / preferences
    def _get_dark(self) -> bool:
        return self._dark

    def _set_dark(self, value: bool) -> None:
        if value != self._dark:
            self._dark = value
            default_store().set_setting("ui.dark", value)
            self.themeChanged.emit()

    dark = Property(bool, _get_dark, _set_dark, notify=themeChanged)

    def _get_interval(self) -> int:
        return self._interval

    def _set_interval(self, value: int) -> None:
        value = max(1000, min(int(value), 60_000))
        self._interval = value
        default_store().set_setting("ui.monitoring_interval_ms", value)
        self.preferencesChanged.emit()

    monitoringInterval = Property(int, _get_interval, _set_interval, notify=preferencesChanged)

    # Navigation panel: icons only (collapsed) and auto-hide (icons, full panel while hovered).
    def _get_nav_collapsed(self) -> bool:
        return self._nav_collapsed

    def _set_nav_collapsed(self, value: bool) -> None:
        if bool(value) != self._nav_collapsed:
            self._nav_collapsed = bool(value)
            default_store().set_setting("ui.nav_collapsed", self._nav_collapsed)
            self.navChanged.emit()

    navCollapsed = Property(bool, _get_nav_collapsed, _set_nav_collapsed, notify=navChanged)

    def _get_nav_autohide(self) -> bool:
        return self._nav_autohide

    def _set_nav_autohide(self, value: bool) -> None:
        if bool(value) != self._nav_autohide:
            self._nav_autohide = bool(value)
            default_store().set_setting("ui.nav_autohide", self._nav_autohide)
            self.navChanged.emit()

    navAutoHide = Property(bool, _get_nav_autohide, _set_nav_autohide, notify=navChanged)

    # Applications (modules with "window": true and Nexus Applications) open in their own window.
    def _get_app_windows(self) -> bool:
        return self._app_windows

    def _set_app_windows(self, value: bool) -> None:
        if bool(value) != self._app_windows:
            self._app_windows = bool(value)
            default_store().set_setting("ui.app_windows", self._app_windows)
            self.navChanged.emit()

    appWindows = Property(bool, _get_app_windows, _set_app_windows, notify=navChanged)

    @Slot(str, result=bool)
    def opensInWindow(self, page: str) -> bool:
        return opens_in_window(self._modules, page, self._app_windows) and not self.smoke

    @Slot(str, str, str, result=bool)
    def launch(self, kind: str, ident: str, intent: str = "") -> bool:
        """Open an application in its own window. False: the caller shows it in this window."""
        if kind == "page":
            if not self.opensInWindow(ident):
                return False
            self.openWindowWith("page", ident, intent)
            return True
        if kind != "app" or self.smoke:
            return False
        if ident in _installed_apps():
            try:
                windows.web_app(ident)  # installed with a web interface on a local port
            except Exception as exc:
                log.info("%s opens in Nexus Applications: %s", ident, exc)
            else:
                self.openWindowWith("app", ident, "")
                return True
        # not installed (or no web interface): its card in Nexus Applications
        return self.launch("page", "applications", f"app:{ident}")

    @Slot(str, result=str)
    def appGlyph(self, category: str) -> str:
        return app_glyph(category)

    @Property("QVariantList", constant=True)
    def navCategories(self) -> list:
        return NAV_CATEGORIES

    # ------------------------------------------------------------ favourites
    def _apps_by_id(self) -> dict[str, tuple[str, str, str]]:
        if self._app_names is None:
            try:
                from nexus_core.apps import registry

                self._app_names = {
                    a.id: (a.name, a.summary, app_glyph(a.category)) for a in registry.load_registry().values()
                }
            except Exception as exc:  # a broken registry never breaks the navigation
                log.warning("favourites: application registry unavailable: %s", exc)
                self._app_names = {}
        return self._app_names

    def _resolve_favourites(self) -> list:
        available = {m["id"] for m in self._sidebar}
        installed = set(_installed_apps())
        out = []
        for kind, ident in favourites.load(default_store()):
            if kind == "page":
                meta = next((m for m in self._modules if m["id"] == ident), None)
                if meta is None:
                    continue
                hint = (meta.get("requires") or {}).get("hint", "")
                out.append(
                    {
                        "kind": kind,
                        "id": ident,
                        "title": meta.get("title", ident),
                        "glyph": meta.get("glyph", "info"),
                        "subtitle": meta.get("blurb", ""),
                        "available": ident in available or meta.get("sidebar") is False,
                        "hint": hint,
                    }
                )
            else:
                name, summary, glyph = self._apps_by_id().get(ident, (None, "", "apps"))
                if name is None:
                    continue
                ok = ident in installed
                out.append(
                    {
                        "kind": kind,
                        "id": ident,
                        "title": name,
                        "glyph": glyph,
                        "subtitle": summary,
                        "available": ok,
                        "hint": "" if ok else "Not installed: open it in Nexus Applications",
                    }
                )
        return out

    def _get_favourites(self) -> list:
        return self._favourites

    # Pinned pages and applications, resolved for the navigation (titles, icons, availability).
    favourites = Property("QVariantList", _get_favourites, notify=favouritesChanged)

    # ------------------------------------------------------------------ application health
    def _get_health(self) -> dict:
        return self._health

    # {app_id: {overall, summary, since, checks, at}} from the last background check.
    appHealth = Property("QVariantMap", _get_health, notify=healthChanged)

    def _get_health_interval(self) -> int:
        return self._health_interval

    def _set_health_interval(self, seconds: int) -> None:
        seconds = max(0, int(seconds))
        if seconds and seconds < 15:
            seconds = 15
        self._health_interval = seconds
        default_store().set_setting("ui.health_interval_s", seconds)
        self._health_timer.stop()
        if seconds:
            self._health_timer.start(seconds * 1000)
        self.preferencesChanged.emit()

    healthInterval = Property(int, _get_health_interval, _set_health_interval, notify=preferencesChanged)

    @Slot()
    def checkHealth(self) -> None:
        """Check every installed application now (skipped while a check runs, and in smoke runs)."""
        if self._health_busy or self.smoke:
            return
        self._health_busy = True
        from nexus_core.apps import health

        def done(results: list) -> None:
            self._health_busy = False
            fresh = {}
            for item in results:
                rep, hist = item["report"], item["history"]
                fresh[rep["app"]] = to_qml({**rep, "since": hist.get("since")})
                note = item.get("notification")
                if note:
                    notifications.notify(
                        note["title"],
                        note["body"],
                        severity=note["severity"],
                        category="applications",
                        source="health",
                        action="page:applications\napp:" + rep["app"],
                        dedupe_key=note["dedupe_key"],
                    )
            self._health = fresh
            self.healthChanged.emit()
            self.refreshFavourites()  # installs and removals made elsewhere (CLI, another window)
            if any(item.get("notification") for item in results):
                self.refreshUnread()

        def failed(message: str, hint: str) -> None:
            self._health_busy = False
            log.warning("health check failed: %s", message)

        self.tasks.submit(health.check_installed, done, failed)

    @Slot()
    def refreshFavourites(self) -> None:
        fresh = self._resolve_favourites()
        if fresh != self._favourites:
            self._favourites = fresh
            self.favouritesChanged.emit()

    @Slot(str, str, result=bool)
    def isFavourite(self, kind: str, ident: str) -> bool:
        return any(f["kind"] == kind and f["id"] == ident for f in self._favourites)

    @Slot(str, str, bool)
    def setFavourite(self, kind: str, ident: str, pinned: bool) -> None:
        try:
            favourites.set_pinned(default_store(), kind, ident, pinned)
        except ValueError as exc:
            self.toastRequested.emit("error", str(exc))
            return
        self.refreshFavourites()

    @Slot(str, str, int)
    def moveFavourite(self, kind: str, ident: str, index: int) -> None:
        favourites.move(default_store(), kind, ident, index)
        self.refreshFavourites()

    # ------------------------------------------------------------ separate windows
    def _launcher_info(self, kind: str, ident: str) -> tuple[str, str, str]:
        if kind == "page":
            meta = next((m for m in self._modules if m["id"] == ident), None)
            if meta is None:
                raise ValueError(f"unknown page {ident!r}")
            return meta.get("title", ident), meta.get("icon", ""), meta.get("description", "")
        from nexus_core.apps import registry

        app = registry.get(ident)
        return app.name, "applications-internet", app.summary

    @Slot(str, str)
    def openWindow(self, kind: str, ident: str) -> None:
        """Open a page (kind "page") or a Nexus Application (kind "app") in its own window."""
        self.openWindowWith(kind, ident, "")

    @Slot(str, str, str)
    def openWindowWith(self, kind: str, ident: str, intent: str) -> None:
        """Like openWindow; a page window also receives *intent* (e.g. "app:ansible-ui")."""
        try:
            title, icon, comment = self._launcher_info(kind, ident)
            windows.write_launcher(kind, ident, title, icon, comment)
        except Exception as exc:
            self.toastRequested.emit("error", str(exc))
            return
        instance = f"{'page' if kind == 'page' else 'app'}-{ident}"
        args = windows.window_args(kind, ident)
        if kind == "page" and intent:
            args += ["--intent", intent]
        if not hand_over(instance, page_message(ident, intent) if kind == "page" else "raise") and not start_detached(
            args
        ):
            self.toastRequested.emit("error", f"Could not open {title} in a window")

    @Slot(str)
    def openInCommandCenter(self, page: str) -> None:
        """From a standalone window: show *page* in the Command Center (running or new)."""
        if not hand_over("main", f"page:{page}"):
            start_detached(["--page", page])

    @Slot(str, str, result=bool)
    def inMenu(self, kind: str, ident: str) -> bool:
        try:
            return windows.in_menu(kind, ident)
        except Exception:
            return False

    @Slot(str, str, bool)
    def setInMenu(self, kind: str, ident: str, shown: bool) -> None:
        try:
            title, icon, comment = self._launcher_info(kind, ident)
            windows.write_launcher(kind, ident, title, icon, comment, menu=shown)
        except Exception as exc:
            self.toastRequested.emit("error", str(exc))
            return
        self.launchersChanged.emit()
        self.toastRequested.emit("success", f"{title} {'is in' if shown else 'was removed from'} the application menu")

    @property
    def monitoring_interval_ms(self) -> int:
        return self._interval

    @Property(str, constant=True)
    def version(self) -> str:
        # The installed package version and update channel ("1.0.0~rc2.15 (testing)"), so an
        # update from the NexusOS repository is visible; the source version outside a package.
        from nexus_core.update_repo import version_label

        try:
            return version_label() or __version__
        except Exception:  # never break the window over a version string
            return __version__

    @Property(str, constant=True)
    def creator(self) -> str:
        from nexus_core.release import creator

        return creator()

    def _get_modules(self) -> list:
        return self._sidebar

    # Sidebar entries; re-checked every minute so Docker/Ollama/NGINX appear once installed.
    modules = Property("QVariantList", _get_modules, notify=modulesChanged)

    @Property("QVariantList", constant=True)
    def allModules(self) -> list:
        return [{k: v for k, v in m.items() if k != "dir"} for m in self._modules]

    @Slot()
    def refreshModules(self) -> None:
        fresh = sidebar_modules(self._modules)
        if fresh != self._sidebar:
            self._sidebar = fresh
            self.modulesChanged.emit()
        self.refreshFavourites()

    # ------------------------------------------------------------ module host
    @Slot(str, result=QObject)
    def controller(self, module_id: str) -> QObject | None:
        if module_id not in self._controllers:
            meta = next((m for m in self._modules if m["id"] == module_id), None)
            if meta is None:
                return None
            started = time.monotonic()
            try:
                cls = load_controller_class(meta)
                ctrl = cls(self.tasks, self)
            except Exception as exc:
                log.exception("module %s failed to load", module_id)
                message = f"{meta.get('title', module_id)} could not be loaded: {exc.__class__.__name__}: {exc}"
                if isinstance(exc, ImportError) and "nexus_core" in str(exc):
                    message += (
                        ". The Command Center and the python3-nexus-core package are different versions;"
                        " update both (sudo apt full-upgrade, or reinstall both from the same build)."
                    )
                self._module_errors[module_id] = message
                self.toastRequested.emit("error", message)
                return None
            self._module_errors.pop(module_id, None)
            ctrl.toast.connect(self.toastRequested)
            self._controllers[module_id] = ctrl
            self.timings[f"controller:{module_id}"] = round((time.monotonic() - started) * 1000, 1)
        return self._controllers[module_id]

    @Slot(str, result=str)
    def moduleError(self, module_id: str) -> str:
        """Why the page *module_id* could not be loaded (shown in place of the page)."""
        return self._module_errors.get(module_id, "")

    @Slot(str, float)
    def recordPageLoad(self, module_id: str, ms: float) -> None:
        self.timings[f"page:{module_id}"] = round(ms, 1)
        self.pageTimed.emit(module_id, ms)

    # ------------------------------------------------------------ notifications
    def _get_unread(self) -> int:
        return self._unread

    unread = Property(int, _get_unread, notify=unreadChanged)

    def _get_notices(self) -> list:
        return self._notices

    # Latest unread notifications for the bell panel in the header.
    notices = Property("QVariantList", _get_notices, notify=unreadChanged)

    @Slot()
    def refreshUnread(self) -> None:
        self._unread = notifications.unread_count()
        self._notices = to_qml(notifications.list_notifications()[:30])
        self.unreadChanged.emit()
        self.refreshModules()

    @Slot(bool)
    def showNoticePanel(self, shown: bool) -> None:
        self.noticePanelRequested.emit(shown)

    @Slot(int)
    def dismissNotice(self, notification_id: int) -> None:
        """Dismiss one notification (or all with -1) from the bell panel."""
        notifications.dismiss(notification_id if notification_id >= 0 else None)
        self.refreshUnread()

    # ------------------------------------------------------------ global search
    def _get_results(self) -> list:
        return self._results

    searchResults = Property("QVariantList", _get_results, notify=searchChanged)

    @Slot(str)
    def search(self, query: str) -> None:
        quick = [to_qml(r) for r in search.search(query)]  # static index: instant
        self._results = quick
        self.searchChanged.emit()
        if len(query.strip()) < 2:
            return
        token = self._search_job = self._search_job + 1

        def slow() -> list:
            return [to_qml(r) for r in search.search(query, search.DEFAULT_PROVIDERS)]

        def done(results: list) -> None:
            if token == self._search_job:
                self._results = results
                self.searchChanged.emit()

        self.tasks.submit(slow, done)

    @Slot(str)
    def sessionAction(self, action: str) -> None:
        """User menu: lock, switch-user, suspend, logout, restart or shutdown (Plasma confirms the last three)."""
        from . import session

        if self.smoke:
            return
        error = session.run(action)
        if error:
            self.toastRequested.emit("error", f"Couldn't {action.replace('-', ' ')}: {error}")

    @Slot(str, str)
    def navigate(self, page: str, intent: str = "") -> None:
        self.navigateRequested.emit(page, intent)

    @Slot(str)
    def openSetting(self, kcm: str) -> None:
        try:
            settings.open_kcm(kcm)
        except Exception as exc:
            self.toastRequested.emit("error", str(exc))

    @Slot(str)
    def runAction(self, action_id: str) -> None:
        """Run a confirmed palette action (the QML side always confirms dangerous ones first)."""
        kind, _, arg = action_id.partition(":")

        def fn() -> str:
            if kind in ("service.restart", "service.start", "service.stop"):
                services.control(arg, kind.split(".")[1])  # type: ignore[arg-type]
                return f"{arg}: {kind.split('.')[1]} requested"
            return ""

        if kind.startswith("service."):
            self.tasks.submit(
                fn,
                lambda msg: self.toastRequested.emit("success", msg),
                lambda m, h: self.toastRequested.emit("error", m),
            )
        else:
            target = {
                "packages.update": "packages",
                "packages.upgrade": "packages",
                "gateway.apply": "gateway",
                "gateway.test": "gateway",
                "terminal.open": "overview",
                "health.run": "overview",
            }.get(kind)
            if target:
                self.navigateRequested.emit(target, kind)

    @Slot(str, result=str)
    def resourceSnapshot(self, _unused: str = "") -> str:
        return json.dumps(resource_usage())


def resource_usage() -> dict[str, float]:
    status = Path("/proc/self/status").read_text()
    rss = next(int(line.split()[1]) for line in status.splitlines() if line.startswith("VmRSS:"))
    stat = Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()
    ticks = os.sysconf("SC_CLK_TCK")
    cpu = (int(stat[11]) + int(stat[12])) / ticks
    threads = int(stat[17])
    return {"rss_mib": round(rss / 1024, 1), "cpu_seconds": round(cpu, 3), "threads": threads}


def configure_platform_theme(env: MutableMapping[str, str]) -> None:
    """Use Qt's generic platform theme unless the user opts in to the desktop's one.

    The Command Center draws every control with Nexus.Design, so the KDE platform theme
    (plasma-integration) only adds file dialogs and palette hints: measured on Plasma 6.6
    Wayland it costs ~93 MiB RSS and 9 threads (see docs/performance.md).
    ``NEXUS_CENTER_PLATFORMTHEME=kde`` (any Qt platform theme name, or ``desktop`` for the
    session default) restores native file dialogs.
    """
    choice = env.get("NEXUS_CENTER_PLATFORMTHEME", "").strip() or "generic"
    if choice != "desktop":  # "desktop": keep whatever the session exported
        env["QT_QPA_PLATFORMTHEME"] = choice


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexus-center", description="Nexus Command Center")
    parser.add_argument("--page", default=None, help="module to open first (default: overview)")
    parser.add_argument(
        "--standalone",
        action="store_true",
        help="with --page: show only that page in its own window (keeps running without the Command Center)",
    )
    parser.add_argument("--intent", default="", help=argparse.SUPPRESS)  # what the page should show first
    parser.add_argument(
        "--app", metavar="APP_ID", help="open an installed Nexus Application's web interface in a window"
    )
    parser.add_argument(
        "--benchmark",
        type=float,
        metavar="SECONDS",
        help="measure startup, page loads and idle usage, print JSON and exit",
    )
    parser.add_argument("--smoke", action="store_true", help="open every module once, report errors, exit")
    parser.add_argument(
        "--no-visit",
        action="store_true",
        help="with --benchmark: stay on --page (measures a plain launch instead of all modules)",
    )
    parser.add_argument("--screenshots", metavar="DIR", help="with --smoke: save a PNG of every page into DIR")
    parser.add_argument("--size", metavar="WxH", help="initial window size, e.g. 1680x980 (screenshots, tests)")
    parser.add_argument("--version", action="version", version=f"nexus-center {__version__}")
    args = parser.parse_args(argv)
    explicit_page = args.page
    args.page = args.page or "overview"
    if args.standalone and not explicit_page:
        parser.error("--standalone needs --page")
    if explicit_page and not args.standalone and not (args.smoke or args.benchmark):
        # `nexus-center --page ai` (menu entries): applications open in their own window
        try:
            args.standalone = opens_in_window(
                discover_modules(), explicit_page, bool(default_store().get_setting("ui.app_windows", True))
            )
        except Exception:
            args.standalone = False

    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    configure_platform_theme(os.environ)
    try:
        configure_qml_cache()
    except Exception:  # never stop the window over a cache directory
        log.exception("QML cache directory")
    if args.app:
        return run_web_app(args.app)
    app = QGuiApplication(sys.argv[:1])
    app.setApplicationName("Nexus Command Center")
    app.setOrganizationName("NexusOS")
    app.setDesktopFileName("org.nexusos.CommandCenter")
    app.setWindowIcon(QIcon.fromTheme("nexusos-command-center"))

    # One window per user and kind: a second start hands its page to the running window.
    single = not (args.smoke or args.benchmark or os.environ.get("NEXUS_CENTER_MULTI"))
    instance = instance_name(args.page, args.standalone, None)
    if single and hand_over(
        instance,
        page_message(explicit_page, args.intent) if explicit_page and (args.intent or not args.standalone) else "raise",
    ):
        return 0

    warnings: list[str] = []
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    # Qt-internal timing noise when a headless run stops mid-animation; not a QML problem.
    benign = ("QUnifiedTimer::stopAnimationDriver: driver is not running",)

    def handler(mode: QtMsgType, _context: object, message: str) -> None:
        if message in benign:
            return
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            warnings.append(message)
        sys.stderr.write(message + "\n") if os.environ.get("NEXUS_CENTER_DEBUG") else None

    qInstallMessageHandler(handler)

    tasks = TaskRunner()
    controller = AppController(tasks, discover_modules())
    controller.smoke = bool(args.smoke or args.benchmark)
    meta = next((m for m in controller._modules if m["id"] == args.page), None)
    if args.standalone and meta is None:
        sys.stderr.write(f"unknown page {args.page!r}\n")
        return 2
    if args.standalone:
        app.setDesktopFileName(windows.desktop_id("page", args.page))
        app.setApplicationName(meta.get("title", args.page))
        app.setWindowIcon(QIcon.fromTheme(meta.get("icon", ""), QIcon.fromTheme("nexusos-command-center")))
        title = meta.get("title", args.page)
        win = WindowController("page", args.page, title, meta.get("icon", ""), meta.get("description", ""))
    else:
        win = WindowController()
    register_optional_qml()
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(qml_dir()))
    engine.rootContext().setContextProperty("App", controller)
    engine.rootContext().setContextProperty("Win", win)
    engine.rootContext().setContextProperty("Standalone", bool(args.standalone))
    engine.rootContext().setContextProperty("InitialPage", args.page)
    engine.rootContext().setContextProperty("InitialIntent", args.intent)
    engine.rootContext().setContextProperty("SmokeMode", bool(args.smoke or args.benchmark))
    icon = _first_existing(
        Path("/usr/share/icons/hicolor/scalable/apps/nexusos-command-center.svg"),
        HERE.parents[2] / "branding" / "icons" / "nexusos-command-center.svg",
    )
    engine.rootContext().setContextProperty("AppIconUrl", QUrl.fromLocalFile(str(icon)).toString())
    engine.load(QUrl.fromLocalFile(str(qml_dir() / "Main.qml")))
    if not engine.rootObjects():
        sys.stderr.write("failed to load Main.qml\n" + "\n".join(warnings) + "\n")
        return 1
    window = engine.rootObjects()[0]
    if single:

        def on_message(message: str) -> None:
            page, intent = parse_page_message(message)
            QMetaObject.invokeMethod(window, "activateFromOutside", Q_ARG("QVariant", page), Q_ARG("QVariant", intent))

        serve(instance, on_message, app)
    if args.size:
        w, _, h = args.size.lower().partition("x")
        if w.isdigit() and h.isdigit():
            window.setProperty("width", int(w))
            window.setProperty("height", int(h))
    startup_ms = round((time.monotonic() - PROCESS_START) * 1000, 1)
    controller.timings["startup_to_window_ms"] = startup_ms

    if args.smoke or args.benchmark:
        ids = [m["id"] for m in controller._modules]
        idle_seconds = args.benchmark or 0.5
        state = {"index": 0}

        shots = Path(args.screenshots) if args.screenshots else None
        if shots:
            shots.mkdir(parents=True, exist_ok=True)

        def grab(target: str) -> None:
            # The whole window as rendered, overlay included (dialogs, wizards); the page-only
            # grabToImage path stays as the fallback.
            image = window.grabWindow() if isinstance(window, QQuickWindow) else None
            if image is None or image.isNull() or not image.save(target):
                QMetaObject.invokeMethod(window, "capture", Q_ARG("QVariant", target))

        def page_states() -> list[str]:
            """A page may declare ``smokeStates`` (e.g. open cards) and ``applySmokeState(name)``."""
            page = window.findChild(QObject, f"{ids[state['index'] - 1]}Page")
            states = page.property("smokeStates") if page is not None else None
            return [str(x) for x in (states.toVariant() if hasattr(states, "toVariant") else states or [])]

        def visit_next() -> None:
            if shots and state["index"] > 0:
                name = ids[state["index"] - 1]
                grab(str(shots / f"{state['index']:02d}-{name}.png"))
                extra = page_states()
                if extra:
                    page = window.findChild(QObject, f"{name}Page")

                    def capture_state(i: int = 0) -> None:
                        if i >= len(extra):
                            QMetaObject.invokeMethod(page, "applySmokeState", Q_ARG("QVariant", ""))
                            QTimer.singleShot(300, advance)
                            return
                        QMetaObject.invokeMethod(page, "applySmokeState", Q_ARG("QVariant", extra[i]))
                        QTimer.singleShot(
                            700,
                            lambda: (
                                grab(str(shots / f"{state['index']:02d}-{name}-{extra[i]}.png")),
                                QTimer.singleShot(500, lambda: capture_state(i + 1)),  # grabToImage is async
                            ),
                        )

                    QTimer.singleShot(500, capture_state)  # let the async page grab finish first
                    return
            advance()

        def advance() -> None:
            if state["index"] < len(ids):

                def go() -> None:
                    window.setProperty("currentPage", ids[state["index"]])
                    state["index"] += 1
                    QTimer.singleShot(
                        int(os.environ.get("NEXUS_CENTER_SHOT_DELAY_MS", 1500)) if shots else 300, visit_next
                    )

                QTimer.singleShot(0, go)
            elif shots:
                window.setProperty("currentPage", "containers")
                nav_states(["", "user-menu", "hidden", "flyout"])
            else:
                window.setProperty("currentPage", "overview")
                QTimer.singleShot(1000, measure_idle)

        def nav_states(names: list[str]) -> None:
            """Navigation captures: docked panel, user menu, panel hidden, favourites flyout."""
            if not names:
                QMetaObject.invokeMethod(window, "applyNavState", Q_ARG("QVariant", ""))
                window.setProperty("currentPage", "overview")
                QTimer.singleShot(1000, measure_idle)
                return
            QMetaObject.invokeMethod(window, "applyNavState", Q_ARG("QVariant", names[0]))
            QTimer.singleShot(
                900,
                lambda: (
                    grab(str(shots / f"nav-{names[0] or 'docked'}.png")),
                    QTimer.singleShot(500, lambda: nav_states(names[1:])),
                ),
            )

        def measure_idle() -> None:
            before = resource_usage()
            t0 = time.monotonic()

            def finish() -> None:
                after = resource_usage()
                elapsed = time.monotonic() - t0
                report = {
                    "version": __version__,
                    "startup_to_window_ms": startup_ms,
                    "timings_ms": controller.timings,
                    "idle_window_s": round(elapsed, 1),
                    "idle_cpu_percent": round(100 * (after["cpu_seconds"] - before["cpu_seconds"]) / elapsed, 2),
                    "idle_rss_mib": after["rss_mib"],
                    "threads": after["threads"],
                    "qml_warnings": warnings,
                    "modules": ids,
                }
                print(json.dumps(report, indent=2))
                tasks.wait(3000)
                app.exit(1 if (args.smoke and warnings) else 0)

            QTimer.singleShot(int(idle_seconds * 1000), finish)

        if args.no_visit and args.benchmark:
            ids = [args.page]
            QTimer.singleShot(1000, measure_idle)
        else:
            QTimer.singleShot(200, visit_next)
    code = app.exec()
    tasks.wait(3000)
    del engine  # before the context objects it binds to
    return code


def run_web_app(app_id: str) -> int:
    """A Nexus Application's web interface in its own window (Qt WebEngine, the engine Nexus Browser uses).

    Without the WebEngine QML module the address opens in the default browser instead.
    """
    from PySide6.QtGui import QDesktopServices

    try:
        info = windows.web_app(app_id)
    except Exception as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    try:
        from PySide6 import QtWebEngineQuick  # python3-pyside6.qtwebenginequick
    except ImportError:
        QtWebEngineQuick = None
    if QtWebEngineQuick is not None:
        QtWebEngineQuick.QtWebEngineQuick.initialize()
    app = QGuiApplication(sys.argv[:1])
    app.setOrganizationName("NexusOS")
    app.setApplicationName(info["name"])
    app.setDesktopFileName(windows.desktop_id("app", app_id))
    app.setWindowIcon(QIcon.fromTheme("applications-internet"))
    if QtWebEngineQuick is None:
        log.warning("Qt WebEngine is not installed; opening %s in the browser", info["url"])
        QDesktopServices.openUrl(QUrl(info["url"]))
        return 0
    instance = instance_name(None, False, app_id)
    if not os.environ.get("NEXUS_CENTER_MULTI") and hand_over(instance, "raise"):
        return 0
    from nexus_core import paths

    win = WindowController("app", app_id, info["name"], "applications-internet", f"{info['name']} (Nexus Application)")
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(qml_dir()))
    ctx = engine.rootContext()
    ctx.setContextProperty("Win", win)
    ctx.setContextProperty("App", win)  # Theme reads App.dark
    ctx.setContextProperty("WebAppUrl", info["url"])
    ctx.setContextProperty("WebAppName", info["name"])
    ctx.setContextProperty("WebAppStorage", str(paths.data_dir() / "webapps" / app_id))
    engine.load(QUrl.fromLocalFile(str(qml_dir() / "WebApp.qml")))
    if not engine.rootObjects():
        sys.stderr.write("failed to load WebApp.qml\n")
        return 1
    window = engine.rootObjects()[0]
    if not os.environ.get("NEXUS_CENTER_MULTI"):
        serve(instance, lambda _m: QMetaObject.invokeMethod(window, "activateFromOutside", Q_ARG("QVariant", "")), app)
    code = app.exec()
    del engine  # before the context objects it binds to
    return code
