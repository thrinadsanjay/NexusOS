"""Files entry point: ``nexus-files [FOLDER|FILE ...]``.

A second launch hands its folders to the running window over D-Bus (org.nexusos.Files), where
each opens in a new tab (``--new-window`` for a separate window). A file opens its folder with
the file selected. While Files runs it also answers ``org.freedesktop.FileManager1`` ("Show in
folder" in other apps) when nothing else has claimed it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUS_NAME = "org.nexusos.Files"
BUS_PATH = "/org/nexusos/Files"
FM1 = "org.freedesktop.FileManager1"
FM1_PATH = "/org/freedesktop/FileManager1"
SMOKE_STATES = ("home", "details", "icons", "menu", "properties", "computer", "trash", "connect", "conflict")


def qml_dir() -> Path:
    env = os.environ.get("NEXUS_FILES_QML")
    if env:
        return Path(env)
    installed = Path("/usr/share/nexus-files/qml")
    return installed if installed.is_dir() else HERE.parent / "qml"


def software_qml_dir() -> Path:
    """Files uses the NexusOS controls shipped with Nexus Software (Theme, Icon, Button2...)."""
    env = os.environ.get("NEXUS_SOFTWARE_QML")
    if env:
        return Path(env)
    installed = Path("/usr/share/nexus-software/qml")
    return installed if installed.is_dir() else HERE.parents[1] / "nexus-software/qml"


def icon_path() -> Path:
    for p in (Path("/usr/share/icons/hicolor/scalable/apps/nexus-files.svg"),
              HERE.parents[2] / "branding/icons/nexus-files.svg"):  # fmt: skip
        if p.exists():
            return p
    return Path()


def nexusos_dark() -> bool:
    try:
        from nexus_core.store import default_store

        return bool(default_store().get_setting("ui.dark", True))
    except Exception:  # python3-nexus-core missing or its store unreadable: default dark
        return True


def targets(args: list[str]) -> list[str]:
    """Absolute local paths from command-line arguments (file:// URLs included)."""
    from urllib.parse import unquote, urlparse

    out = []
    for a in args:
        if a.startswith("file://"):
            a = unquote(urlparse(a).path)
        elif "://" in a:
            continue
        out.append(os.path.abspath(os.path.expanduser(a)))
    return out


def make_app_object():
    from PySide6.QtCore import Property, QObject, Signal

    class AppInfo(QObject):
        changed = Signal()
        openRequested = Signal(list, bool)  # paths, new window

        def __init__(self) -> None:
            super().__init__()
            self._dark = nexusos_dark()

        dark = Property(bool, lambda self: self._dark, notify=changed)

    return AppInfo()


def make_handover(app_info, raise_window):
    from PySide6.QtCore import ClassInfo, QObject, Slot

    @ClassInfo({"D-Bus Interface": BUS_NAME})
    class Handover(QObject):
        @Slot(list, bool)
        def Open(self, paths: list, new_window: bool) -> None:
            raise_window()
            app_info.openRequested.emit([str(p) for p in paths], bool(new_window))

    @ClassInfo({"D-Bus Interface": FM1})
    class FileManager1(QObject):
        @Slot(list, str)
        def ShowFolders(self, uris: list, _startup: str) -> None:
            raise_window()
            app_info.openRequested.emit(targets([str(u) for u in uris]), False)

        @Slot(list, str)
        def ShowItems(self, uris: list, _startup: str) -> None:
            raise_window()
            app_info.openRequested.emit(targets([str(u) for u in uris]), False)

        @Slot(list, str)
        def ShowItemProperties(self, uris: list, _startup: str) -> None:
            raise_window()
            app_info.openRequested.emit(targets([str(u) for u in uris]), False)

    return Handover(), FileManager1()


def hand_over(paths: list[str], new_window: bool) -> bool:
    from PySide6.QtDBus import QDBusConnection, QDBusInterface

    bus = QDBusConnection.sessionBus()
    if not bus.isConnected() or not bus.interface().isServiceRegistered(BUS_NAME).value():
        return False
    reply = QDBusInterface(BUS_NAME, BUS_PATH, BUS_NAME, bus).call("Open", paths, new_window)
    return not reply.errorName()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexus-files", description="Files: browse and manage your files")
    parser.add_argument("paths", nargs="*", help="folders or files to open")
    parser.add_argument("--new-window", action="store_true", help="open a separate window")
    parser.add_argument("--smoke", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--smoke-seconds", type=float, default=2.0, help=argparse.SUPPRESS)
    parser.add_argument("--screenshots", default="", help=argparse.SUPPRESS)
    parser.add_argument("--size", default="", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    paths = targets(args.paths)

    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    from PySide6.QtCore import QTimer, QUrl, qInstallMessageHandler
    from PySide6.QtDBus import QDBusConnection
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow  # noqa: F401 — the root window is a QQuickWindow in Python

    from nexus_files.backend import register
    from nexus_files.previews import IconProvider, ThumbProvider

    app = QGuiApplication(sys.argv[:1])
    app.setOrganizationName("NexusOS")
    app.setApplicationName("Files")
    app.setDesktopFileName("org.nexusos.Files")
    app.setWindowIcon(QIcon.fromTheme("nexus-files", QIcon(str(icon_path()))))

    single = not (args.smoke or os.environ.get("NEXUS_FILES_MULTI"))
    if single and hand_over(paths, args.new_window):
        return 0

    warnings: list[str] = []

    def on_message(_mode, _ctx, message: str) -> None:
        warnings.append(message)
        if os.environ.get("NEXUS_FILES_DEBUG"):
            sys.stderr.write(message + "\n")

    qInstallMessageHandler(on_message)

    info = make_app_object()
    files = register()
    engine = QQmlApplicationEngine()
    engine.addImageProvider("icon", IconProvider())
    engine.addImageProvider("thumb", ThumbProvider())
    engine.addImportPath(str(software_qml_dir()))
    engine.addImportPath(str(qml_dir()))
    engine.rootContext().setContextProperty("App", info)
    engine.rootContext().setContextProperty("StartPaths", paths)
    main_qml = QUrl.fromLocalFile(str(qml_dir() / "Main.qml"))
    engine.load(main_qml)
    if not engine.rootObjects():
        sys.stderr.write("\n".join(warnings) + "\nnexus-files: the window could not be created\n")
        return 1
    window = engine.rootObjects()[0]
    if args.size:
        w, _, h = args.size.partition("x")
        window.setProperty("width", int(w))
        window.setProperty("height", int(h))

    def open_paths(new_paths: list, new_window: bool) -> None:
        if new_window:
            engine.rootContext().setContextProperty("StartPaths", list(new_paths))
            engine.load(main_qml)
            return
        target = next((w for w in reversed(engine.rootObjects()) if w.property("visible")), window)
        target.openPaths(list(new_paths))

    info.openRequested.connect(open_paths)
    files.refreshPlaces()

    if single:
        bus = QDBusConnection.sessionBus()

        def raise_window() -> None:
            target = next((w for w in reversed(engine.rootObjects()) if w.property("visible")), window)
            target.show()
            target.raise_()
            target.requestActivate()

        handover, fm1 = make_handover(info, raise_window)
        if bus.isConnected():
            bus.registerObject(BUS_PATH, handover, QDBusConnection.RegisterOption.ExportAllSlots)
            bus.registerService(BUS_NAME)
            if not bus.interface().isServiceRegistered(FM1).value():
                bus.registerObject(FM1_PATH, fm1, QDBusConnection.RegisterOption.ExportAllSlots)
                bus.registerService(FM1)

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
                "tabs": window.property("tabCount"),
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

        QTimer.singleShot(int(args.smoke_seconds * 1000), step)
    code = app.exec()
    from shiboken6 import Shiboken

    Shiboken.delete(engine)  # QML bindings stop before the backend goes away
    return code


if __name__ == "__main__":
    sys.exit(main())
