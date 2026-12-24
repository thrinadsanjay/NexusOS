"""Nexus Tasks entry point: ``nexus-tasks [--page processes|performance|history|startup|users|services]``.

One window per session: a second launch (Ctrl+Shift+Esc pressed again) raises the running one
over D-Bus (org.nexusos.Tasks) and switches to the requested page.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUS_NAME = "org.nexusos.Tasks"
BUS_PATH = "/org/nexusos/Tasks"
PAGES = ("processes", "performance", "history", "startup", "users", "services")
SMOKE_STATES = (
    "processes",
    "menu",
    "performance",
    "memory",
    "network",
    "history",
    "startup",
    "users",
    "services",
    "run",
)


def qml_dir() -> Path:
    env = os.environ.get("NEXUS_TASKS_QML")
    if env:
        return Path(env)
    installed = Path("/usr/share/nexus-tasks/qml")
    return installed if installed.is_dir() else HERE.parent / "qml"


def software_qml_dir() -> Path:
    """Tasks uses the NexusOS controls shipped with Nexus Software (Theme, Icon, Button2...)."""
    env = os.environ.get("NEXUS_SOFTWARE_QML")
    if env:
        return Path(env)
    installed = Path("/usr/share/nexus-software/qml")
    return installed if installed.is_dir() else HERE.parents[1] / "nexus-software/qml"


def icon_path() -> Path:
    for p in (Path("/usr/share/icons/hicolor/scalable/apps/nexus-tasks.svg"),
              HERE.parents[2] / "branding/icons/nexus-tasks.svg"):  # fmt: skip
        if p.exists():
            return p
    return Path()


def nexusos_dark() -> bool:
    try:
        from nexus_core.store import default_store

        return bool(default_store().get_setting("ui.dark", True))
    except Exception:  # python3-nexus-core missing or its store unreadable: default dark
        return True


def make_app_object():
    from PySide6.QtCore import Property, QObject, Signal

    class AppInfo(QObject):
        changed = Signal()
        pageRequested = Signal(str)

        def __init__(self) -> None:
            super().__init__()
            self._dark = nexusos_dark()

        dark = Property(bool, lambda self: self._dark, notify=changed)

    return AppInfo()


def make_handover(app_info, raise_window):
    from PySide6.QtCore import ClassInfo, QObject, Slot

    @ClassInfo({"D-Bus Interface": BUS_NAME})
    class Handover(QObject):
        @Slot(str)
        def Show(self, page: str) -> None:
            raise_window()
            if page in PAGES:
                app_info.pageRequested.emit(page)

    return Handover()


def hand_over(page: str) -> bool:
    from PySide6.QtDBus import QDBusConnection, QDBusInterface

    bus = QDBusConnection.sessionBus()
    if not bus.isConnected() or not bus.interface().isServiceRegistered(BUS_NAME).value():
        return False
    reply = QDBusInterface(BUS_NAME, BUS_PATH, BUS_NAME, bus).call("Show", page)
    return not reply.errorName()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexus-tasks", description="Nexus Tasks: processes, performance and services")
    parser.add_argument("--page", choices=PAGES, default="", help="open this page")
    parser.add_argument("--smoke", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--smoke-seconds", type=float, default=2.0, help=argparse.SUPPRESS)
    parser.add_argument("--screenshots", default="", help=argparse.SUPPRESS)
    parser.add_argument("--size", default="", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    from PySide6.QtCore import QTimer, QUrl, qInstallMessageHandler
    from PySide6.QtDBus import QDBusConnection
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow  # noqa: F401 — the root window is a QQuickWindow in Python

    from nexus_tasks.backend import AppIconProvider, register

    app = QGuiApplication(sys.argv[:1])
    app.setOrganizationName("NexusOS")
    app.setApplicationName("Nexus Tasks")
    app.setDesktopFileName("org.nexusos.Tasks")
    app.setWindowIcon(QIcon.fromTheme("nexus-tasks", QIcon(str(icon_path()))))

    single = not (args.smoke or os.environ.get("NEXUS_TASKS_MULTI"))
    if single and hand_over(args.page):
        return 0

    warnings: list[str] = []

    def on_message(_mode, _ctx, message: str) -> None:
        warnings.append(message)
        if os.environ.get("NEXUS_TASKS_DEBUG"):
            sys.stderr.write(message + "\n")

    qInstallMessageHandler(on_message)

    info = make_app_object()
    tasks = register()
    engine = QQmlApplicationEngine()
    engine.addImageProvider("appicon", AppIconProvider())
    engine.addImportPath(str(software_qml_dir()))
    engine.rootContext().setContextProperty("App", info)
    engine.load(QUrl.fromLocalFile(str(qml_dir() / "Main.qml")))
    if not engine.rootObjects():
        sys.stderr.write("\n".join(warnings) + "\nnexus-tasks: the window could not be created\n")
        return 1
    window = engine.rootObjects()[0]
    if args.size:
        w, _, h = args.size.partition("x")
        window.setProperty("width", int(w))
        window.setProperty("height", int(h))
    if args.page:
        window.setProperty("page", args.page)
    info.pageRequested.connect(lambda page: window.setProperty("page", page))
    tasks.start()

    if single:
        bus = QDBusConnection.sessionBus()

        def raise_window() -> None:
            window.show()
            window.raise_()
            window.requestActivate()

        handover = make_handover(info, raise_window)
        if bus.isConnected():
            bus.registerObject(BUS_PATH, handover, QDBusConnection.RegisterOption.ExportAllSlots)
            bus.registerService(BUS_NAME)

    if args.smoke:
        started = time.monotonic()
        shots = Path(args.screenshots) if args.screenshots else None
        states = list(SMOKE_STATES) if shots else []
        if shots:
            shots.mkdir(parents=True, exist_ok=True)

        def report() -> None:
            print(json.dumps({
                "ok": True,
                "seconds": round(time.monotonic() - started, 2),
                "processes": tasks.processes.count,
                "qml_warnings": [w for w in warnings if ".qml" in w],
                "screenshots": sorted(p.name for p in shots.iterdir()) if shots else [],
            }, indent=2))  # fmt: skip
            app.quit()

        def step(i: int = 0) -> None:
            if i > 0 and shots:
                window.grabWindow().save(str(shots / f"{i:02d}-{states[i - 1]}.png"))
            if i < len(states):
                window.applySmokeState(states[i])
                QTimer.singleShot(int(args.smoke_seconds * 1000), lambda: step(i + 1))
            else:
                report()

        QTimer.singleShot(int(max(args.smoke_seconds, 1.5) * 1000), step)
    code = app.exec()
    tasks.stop()
    from shiboken6 import Shiboken

    Shiboken.delete(engine)  # QML bindings stop before the backend goes away
    return code


if __name__ == "__main__":
    sys.exit(main())
