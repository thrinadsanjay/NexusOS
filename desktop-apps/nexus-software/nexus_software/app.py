"""Nexus Software entry point: ``nexus-software [--app APP_ID] [--search TEXT]``.

A second launch hands its request to the running window over D-Bus (org.nexusos.Software).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUS_NAME = "org.nexusos.Software"
BUS_PATH = "/org/nexusos/Software"


def qml_dir() -> Path:
    env = os.environ.get("NEXUS_SOFTWARE_QML")
    if env:
        return Path(env)
    installed = Path("/usr/share/nexus-software/qml")
    return installed if installed.is_dir() else HERE.parent / "qml"


def icon_path() -> Path:
    for p in (
        Path("/usr/share/icons/hicolor/scalable/apps/nexus-software.svg"),
        HERE.parents[2] / "branding/icons/nexus-software.svg",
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


def make_app_object():
    from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
    from PySide6.QtGui import QIcon

    class AppInfo(QObject):
        changed = Signal()
        openRequested = Signal(str, str)  # app key, search text

        def __init__(self) -> None:
            super().__init__()
            self._dark = nexusos_dark()

        dark = Property(bool, lambda self: self._dark, notify=changed)

        @Slot(str, result=bool)
        def hasIcon(self, name: str) -> bool:
            return bool(name) and QIcon.hasThemeIcon(name)

        logo = Property(
            str, lambda self: QUrl.fromLocalFile(str(icon_path())).toString() if icon_path().name else "", constant=True
        )

    return AppInfo()


def make_theme_provider():
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QIcon, QPixmap
    from PySide6.QtQuick import QQuickImageProvider

    class ThemeIcons(QQuickImageProvider):
        """image://theme/<name>: icons from the desktop icon theme (AppStream stock icons)."""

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

    return ThemeIcons()


def make_handover(app_info, raise_window):
    from PySide6.QtCore import ClassInfo, QObject, Slot

    @ClassInfo({"D-Bus Interface": BUS_NAME})
    class Handover(QObject):
        @Slot(str, str)
        def Open(self, app_key: str, search: str) -> None:
            raise_window()
            app_info.openRequested.emit(app_key[:200], search[:100])

    return Handover()


def hand_over(app_key: str, search: str) -> bool:
    from PySide6.QtDBus import QDBusConnection, QDBusInterface

    bus = QDBusConnection.sessionBus()
    if not bus.isConnected() or not bus.interface().isServiceRegistered(BUS_NAME).value():
        return False
    iface = QDBusInterface(BUS_NAME, BUS_PATH, BUS_NAME, bus)
    reply = iface.call("Open", app_key, search)
    return not reply.errorName()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexus-software", description="Nexus Software: install and manage apps")
    parser.add_argument("--app", default="", help="open the page of this app (AppStream id)")
    parser.add_argument("--search", default="", help="start with this search")
    parser.add_argument("--smoke", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--smoke-seconds", type=float, default=2.0, help=argparse.SUPPRESS)
    parser.add_argument("--screenshot", default="", help=argparse.SUPPRESS)
    parser.add_argument("--harness", default="", help=argparse.SUPPRESS)  # test driver script (development)
    args = parser.parse_args(argv)

    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    from PySide6.QtCore import QTimer, QUrl, qInstallMessageHandler
    from PySide6.QtDBus import QDBusConnection
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine

    from nexus_software.service import Software

    app = QGuiApplication(sys.argv[:1])
    app.setOrganizationName("NexusOS")
    app.setApplicationName("Nexus Software")
    app.setDesktopFileName("org.nexusos.Software")
    app.setWindowIcon(QIcon.fromTheme("nexus-software", QIcon(str(icon_path()))))

    single = not (args.smoke or os.environ.get("NEXUS_SOFTWARE_MULTI"))
    if single and hand_over(args.app, args.search):
        return 0

    warnings: list[str] = []

    def on_message(_mode, _ctx, message: str) -> None:
        warnings.append(message)
        if os.environ.get("NEXUS_SOFTWARE_DEBUG"):
            sys.stderr.write(message + "\n")

    qInstallMessageHandler(on_message)

    info = make_app_object()
    software = Software()
    engine = QQmlApplicationEngine()
    engine.addImageProvider("theme", make_theme_provider())
    engine.addImportPath(str(qml_dir()))
    ctx = engine.rootContext()
    ctx.setContextProperty("App", info)
    ctx.setContextProperty("Software", software)
    engine.load(QUrl.fromLocalFile(str(qml_dir() / "Main.qml")))
    if not engine.rootObjects():
        sys.stderr.write("\n".join(warnings) + "\nnexus-software: the window could not be created\n")
        return 1
    window = engine.rootObjects()[0]

    def open_request(key: str, search: str) -> None:
        if search:
            window.setProperty("view", "results")
            software.showCategory("")
            software.search(search)
        elif key:
            from nexus_software.appstream import app_key

            k = app_key(key)

            def show() -> None:
                if software.property("loading"):
                    QTimer.singleShot(300, show)
                    return
                window.openApp(k)

            show()

    info.openRequested.connect(open_request)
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
    if args.app or args.search:
        open_request(args.app, args.search)

    if args.harness:
        namespace = {"app": app, "window": window, "software": software, "engine": engine}
        exec(compile(Path(args.harness).read_text(), args.harness, "exec"), namespace)  # noqa: S102 - developer test driver

    if args.smoke:
        started = time.monotonic()

        def report() -> None:
            try:
                if args.screenshot:
                    from PySide6.QtQuick import QQuickWindow
                    from shiboken6 import Shiboken

                    qw = Shiboken.wrapInstance(Shiboken.getCppPointer(window)[0], QQuickWindow)
                    qw.grabWindow().save(args.screenshot)
                print(
                    json.dumps(
                        {
                            "ok": True,
                            "seconds": round(time.monotonic() - started, 2),
                            "apps": len(software._apps),
                            "featured": len(software.property("featured")),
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
