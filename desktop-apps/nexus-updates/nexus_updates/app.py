"""Nexus Updates entry point.

``nexus-updates [--view history|schedule|settings]`` opens the window (a second launch raises
the first over D-Bus, org.nexusos.Updates). ``nexus-updates --check --notify`` is what the user
timer runs: it looks for updates without changing anything and shows one desktop notification
when there are new ones.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUS_NAME = "org.nexusos.Updates"
BUS_PATH = "/org/nexusos/Updates"
VIEWS = ("available", "history", "schedule", "settings")


def qml_dir() -> Path:
    env = os.environ.get("NEXUS_UPDATES_QML")
    if env:
        return Path(env)
    installed = Path("/usr/share/nexus-updates/qml")
    return installed if installed.is_dir() else HERE.parent / "qml"


def software_qml_dir() -> Path:
    """Nexus Updates uses the NexusOS controls shipped with Nexus Software (Theme, Icon, Button2…)."""
    env = os.environ.get("NEXUS_SOFTWARE_QML")
    if env:
        return Path(env)
    installed = Path("/usr/share/nexus-software/qml")
    return installed if installed.is_dir() else HERE.parents[1] / "nexus-software/qml"


def icon_path() -> Path:
    for p in (
        Path("/usr/share/icons/hicolor/scalable/apps/nexus-updates.svg"),
        HERE.parents[2] / "branding/icons/nexus-updates.svg",
    ):
        if p.exists():
            return p
    return Path()


def nexusos_dark() -> bool:
    try:
        from nexus_core.store import default_store

        return bool(default_store().get_setting("ui.dark", True))
    except Exception:  # python3-nexus-core missing or its store unreadable: default dark
        return True


# ---------------------------------------------------------------------- --check --notify
def find_updates(prefs: dict) -> list[dict]:
    from nexus_updates import sources

    found: list[dict] = []
    for kind, fn in (
        ("apt", sources.apt_items),
        ("flatpak", sources.flatpak_items),
        ("snap", sources.snap_items),
        ("firmware", sources.fwupd_items),
        ("nexus_apps", sources.nexus_items),
    ):
        if kind != "apt" and not prefs.get(kind, True):
            continue
        try:
            found += fn()
        except Exception as exc:  # one broken source must not stop the check
            sys.stderr.write(f"nexus-updates: {kind}: {exc}\n")
    return found


def signature(items: list[dict]) -> str:
    text = "\n".join(sorted(f"{i['key']}={i['new']}" for i in items))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def notification_text(items: list[dict]) -> tuple[str, str]:
    security = sum(1 for i in items if i["security"])
    count = len(items)
    title = f"{count} update{'s' if count != 1 else ''} available"
    if security:
        body = f"{security} security update{'s' if security != 1 else ''}. Open Nexus Updates to install."
    else:
        body = "Open Nexus Updates to install them. Nothing installs until you choose."
    return title, body


def notify(title: str, body: str) -> bool:
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtDBus import QDBusConnection, QDBusInterface

    _app = QCoreApplication.instance() or QCoreApplication(sys.argv[:1])
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return False
    iface = QDBusInterface(
        "org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", bus
    )
    hints = {"desktop-entry": "org.nexusos.Updates", "urgency": 1}
    reply = iface.call("Notify", "Nexus Updates", 0, "nexus-updates", title, body, [], hints, -1)
    return not reply.errorName()


def check_and_notify(do_notify: bool) -> int:
    from nexus_updates import settings

    prefs = settings.load()
    items = find_updates(prefs)
    sig = signature(items)
    print(json.dumps({"updates": len(items), "security": sum(1 for i in items if i["security"]), "signature": sig}))
    if do_notify and items and prefs["notify"] and sig != prefs["notified"]:
        title, body = notification_text(items)
        if notify(title, body):
            settings.save({"notified": sig})
    return 0


# ---------------------------------------------------------------------- window
def make_app_object():
    from PySide6.QtCore import Property, QObject, Signal

    class AppInfo(QObject):
        changed = Signal()
        openRequested = Signal(str)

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
        def Open(self, view: str) -> None:
            raise_window()
            app_info.openRequested.emit(view if view in VIEWS else "")

    return Handover()


def hand_over(view: str) -> bool:
    from PySide6.QtDBus import QDBusConnection, QDBusInterface

    bus = QDBusConnection.sessionBus()
    if not bus.isConnected() or not bus.interface().isServiceRegistered(BUS_NAME).value():
        return False
    reply = QDBusInterface(BUS_NAME, BUS_PATH, BUS_NAME, bus).call("Open", view)
    return not reply.errorName()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexus-updates", description="Nexus Updates: keep NexusOS up to date")
    parser.add_argument("--view", choices=VIEWS, default="", help="open this page")
    parser.add_argument("--check", action="store_true", help="look for updates, print a summary and exit")
    parser.add_argument("--notify", action="store_true", help="with --check: show a notification for new updates")
    parser.add_argument("--smoke", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--smoke-seconds", type=float, default=2.0, help=argparse.SUPPRESS)
    parser.add_argument("--screenshot", default="", help=argparse.SUPPRESS)
    parser.add_argument("--harness", default="", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.check:
        return check_and_notify(args.notify)

    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    from PySide6.QtCore import QTimer, QUrl, qInstallMessageHandler
    from PySide6.QtDBus import QDBusConnection
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow  # noqa: F401 - the root window is then a QQuickWindow in Python

    from nexus_updates.service import register_qml

    app = QGuiApplication(sys.argv[:1])
    app.setOrganizationName("NexusOS")
    app.setApplicationName("Nexus Updates")
    app.setDesktopFileName("org.nexusos.Updates")
    app.setWindowIcon(QIcon.fromTheme("nexus-updates", QIcon(str(icon_path()))))

    single = not (args.smoke or os.environ.get("NEXUS_UPDATES_MULTI"))
    if single and hand_over(args.view):
        return 0

    warnings: list[str] = []

    def on_message(_mode, _ctx, message: str) -> None:
        warnings.append(message)
        if os.environ.get("NEXUS_UPDATES_DEBUG"):
            sys.stderr.write(message + "\n")

    qInstallMessageHandler(on_message)

    info = make_app_object()
    updates = register_qml()
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(software_qml_dir()))
    engine.addImportPath(str(qml_dir()))
    engine.rootContext().setContextProperty("App", info)  # Theme reads App.dark
    engine.load(QUrl.fromLocalFile(str(qml_dir() / "Main.qml")))
    if not engine.rootObjects():
        sys.stderr.write("\n".join(warnings) + "\nnexus-updates: the window could not be created\n")
        return 1
    window = engine.rootObjects()[0]
    if args.view:
        window.setProperty("view", args.view)
    info.openRequested.connect(lambda v: v and window.setProperty("view", v))
    if single:
        bus = QDBusConnection.sessionBus()

        def raise_window() -> None:
            window.show()
            window.raise_()
            window.requestActivate()

        handover = make_handover(info, raise_window)
        if bus.isConnected():
            bus.registerObject(BUS_PATH, handover, QDBusConnection.ExportAllSlots)
            bus.registerService(BUS_NAME)

    if args.harness:
        namespace = {"app": app, "window": window, "updates": updates, "engine": engine}
        exec(compile(Path(args.harness).read_text(), args.harness, "exec"), namespace)  # noqa: S102 - developer test driver

    if args.smoke:
        started = time.monotonic()

        def report() -> None:
            try:
                if args.screenshot:
                    window.grabWindow().save(args.screenshot)
                print(
                    json.dumps(
                        {
                            "ok": True,
                            "seconds": round(time.monotonic() - started, 2),
                            "updates": len(updates.property("items")),
                            "view": window.property("view"),
                            "qml_warnings": [w for w in warnings if ".qml" in w],
                        },
                        indent=2,
                    )
                )
            finally:
                app.quit()

        QTimer.singleShot(int(args.smoke_seconds * 1000), report)
    code = app.exec()
    from shiboken6 import Shiboken

    Shiboken.delete(engine)  # QML bindings stop before the controller goes away
    return code


if __name__ == "__main__":
    sys.exit(main())
