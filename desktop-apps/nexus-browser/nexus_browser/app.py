"""Nexus Browser entry point: ``nexus-browser [URL ...] [--private] [--new-window]``.

One process serves every window. A second launch hands its URLs to the running browser over
D-Bus (org.nexusos.Browser) and exits, so links clicked in other apps open as tabs.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
BUS_NAME = "org.nexusos.Browser"
BUS_PATH = "/org/nexusos/Browser"


def qml_dir() -> Path:
    env = os.environ.get("NEXUS_BROWSER_QML")
    if env:
        return Path(env)
    installed = Path("/usr/share/nexus-browser/qml")
    return installed if installed.is_dir() else HERE.parent / "qml"


def nexusos_dark() -> bool:
    """The NexusOS-wide dark/light choice (Command Center setting), dark when unknown."""
    try:
        from nexus_core.store import default_store

        return bool(default_store().get_setting("ui.dark", True))
    except Exception:  # python3-nexus-core missing or its store unreadable
        return True


def normalise(target: str) -> str:
    """A command-line argument as a URL: existing paths become file:// URLs."""
    if "://" in target or target.startswith(("about:", "nexus:", "data:", "view-source:")):
        return target
    p = Path(target).expanduser()
    if p.exists():
        return p.absolute().as_uri()
    from nexus_browser import search

    return search.to_url(target)


def make_app_controller(browser: Any):
    from PySide6.QtCore import Property, QObject, Signal, Slot

    from nexus_browser.store import cache_dir, data_dir

    class App(QObject):
        windowRequested = Signal(bool, list)
        privateClosed = Signal()

        def __init__(self) -> None:
            super().__init__()
            self._first = True

        storagePath = Property(str, lambda s: str(data_dir() / "engine"), constant=True)
        cachePath = Property(str, lambda s: str(cache_dir() / "engine"), constant=True)
        loginScript = Property(str, lambda s: browser.login_script(), constant=True)

        @Slot(result=bool)
        def firstWindow(self) -> bool:
            first, self._first = self._first, False
            return first

        @Slot(bool)
        def newWindow(self, private: bool) -> None:
            self.windowRequested.emit(private, [])

        @Slot(list)
        def newWindowWith(self, urls: list[str]) -> None:
            self.windowRequested.emit(False, [str(u) for u in urls])

        @Slot(list)
        def newPrivateWindowWith(self, urls: list[str]) -> None:
            self.windowRequested.emit(True, [str(u) for u in urls])

        @Slot(bool, int)
        def windowClosed(self, private: bool, private_left: int) -> None:
            if private and private_left == 0:
                self.privateClosed.emit()

        @Slot(str, result=str)
        def downloadPath(self, name: str) -> str:
            from nexus_browser.browser import _unique

            folder = browser._download_dir()
            folder.mkdir(parents=True, exist_ok=True)
            return str(_unique(folder, name))

    return App()


def make_handover_service(browser: Any):
    """org.nexusos.Browser: OpenUrls(as urls, b newWindow) from a second launch."""
    from PySide6.QtCore import ClassInfo, QObject, Slot
    from PySide6.QtDBus import QDBusAbstractAdaptor

    @ClassInfo({"D-Bus Interface": BUS_NAME})
    class Adaptor(QDBusAbstractAdaptor):
        @Slot("QStringList", bool)
        def OpenUrls(self, urls: list[str], new_window: bool) -> None:
            browser.openUrlsRequested.emit([str(u) for u in urls] or ["nexus://newtab"], new_window)

        @Slot()
        def NewPrivateWindow(self) -> None:
            browser._privateWindow.emit()

    holder = QObject()
    holder.adaptor = Adaptor(holder)
    return holder


def hand_over(urls: list[str], new_window: bool, private: bool) -> bool:
    """Give the request to a running Nexus Browser; True when one took it."""
    from PySide6.QtDBus import QDBusConnection, QDBusInterface

    bus = QDBusConnection.sessionBus()
    if not bus.isConnected() or not bus.interface().isServiceRegistered(BUS_NAME).value():
        return False
    iface = QDBusInterface(BUS_NAME, BUS_PATH, BUS_NAME, bus)
    reply = iface.call("NewPrivateWindow") if private and not urls else iface.call("OpenUrls", urls, new_window)
    return not reply.errorName()


def setup_profile(profile: Any, browser: Any, private: bool) -> Any:
    """Tracker blocking, cookie bookkeeping and the third-party cookie filter (the login helper
    script is installed by Main.qml)."""
    from nexus_browser.browser import Interceptor

    interceptor = Interceptor(browser, private)
    profile.setUrlRequestInterceptor(interceptor)
    store = profile.cookieStore()
    store.setCookieFilter(lambda req: bool(browser._s["third_party_cookies"]) or not req.thirdParty)
    browser.attach_cookie_store(store, private)
    return interceptor


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexus-browser", description="Nexus Browser")
    parser.add_argument("urls", nargs="*", help="addresses, files or search terms to open")
    parser.add_argument("--private", action="store_true", help="open a private window")
    parser.add_argument("--new-window", action="store_true", help="open in a new window")
    parser.add_argument("--smoke", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--smoke-seconds", type=float, default=3.0, help=argparse.SUPPRESS)
    parser.add_argument("--screenshot", default="", help=argparse.SUPPRESS)
    parser.add_argument("--harness", default="", help=argparse.SUPPRESS)  # test driver script (development)
    args = parser.parse_args(argv)

    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    _dictionaries()
    from PySide6.QtCore import QTimer, QUrl, qInstallMessageHandler
    from PySide6.QtDBus import QDBusConnection
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtWebEngineQuick import QtWebEngineQuick

    QtWebEngineQuick.initialize()
    app = QGuiApplication(sys.argv[:1])
    app.setOrganizationName("NexusOS")
    app.setApplicationName("Nexus Browser")
    app.setDesktopFileName("org.nexusos.Browser")
    app.setWindowIcon(QIcon.fromTheme("nexus-browser", QIcon(str(_icon_path()))))

    urls = [normalise(u) for u in args.urls]
    single = not (args.smoke or os.environ.get("NEXUS_BROWSER_MULTI"))
    if single and hand_over(urls, args.new_window, args.private):
        return 0

    warnings: list[str] = []

    def on_message(_mode, _ctx, message: str) -> None:
        warnings.append(message)
        if os.environ.get("NEXUS_BROWSER_DEBUG"):
            sys.stderr.write(message + "\n")

    qInstallMessageHandler(on_message)

    from PySide6.QtCore import Signal

    from nexus_browser.browser import Browser

    class _Browser(Browser):
        _privateWindow = Signal()

    browser = _Browser(nexus_dark=nexusos_dark())
    controller = make_app_controller(browser)
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(qml_dir()))
    ctx = engine.rootContext()
    ctx.setContextProperty("Browser", browser)
    ctx.setContextProperty("App", controller)
    engine.load(QUrl.fromLocalFile(str(qml_dir() / "Main.qml")))
    if not engine.rootObjects():
        sys.stderr.write("\n".join(warnings) + "\nnexus-browser: the browser could not start\n")
        return 1
    root = engine.rootObjects()[0]
    normal = root.property("normalProfile")
    private = root.property("privateProfile")
    keep = [setup_profile(normal, browser, False), setup_profile(private, browser, True)]

    def clear_private() -> None:
        private.cookieStore().deleteAllCookies()
        private.clearHttpCache()
        browser._cookies = {k: v for k, v in browser._cookies.items() if not k.endswith("#p")}

    controller.privateClosed.connect(clear_private)
    controller.windowRequested.connect(lambda p, u: root.newWindow(p, u))
    browser._privateWindow.connect(lambda: root.newWindow(True, []))
    browser.clearCacheRequested.connect(normal.clearHttpCache)

    handover = None
    if single:
        bus = QDBusConnection.sessionBus()
        handover = make_handover_service(browser)
        if bus.isConnected():
            bus.registerObject(BUS_PATH, handover, QDBusConnection.ExportAdaptors)
            bus.registerService(BUS_NAME)

    root.newWindow(args.private, urls)

    def shutdown() -> None:
        if browser._s["clear_on_exit"]:
            browser.clearBrowsingData(True, True, True)
            normal.clearHttpCache()

    app.aboutToQuit.connect(shutdown)

    if args.harness:
        namespace = {"app": app, "root": root, "browser": browser, "controller": controller, "engine": engine}
        exec(compile(Path(args.harness).read_text(), args.harness, "exec"), namespace)  # noqa: S102 - developer test driver

    if args.smoke:
        started = time.monotonic()

        def report() -> None:
            try:
                _report()
            finally:
                app.quit()

        def _report() -> None:
            windows = visible_windows(app)
            if args.screenshot and windows:
                windows[0].grabWindow().save(args.screenshot)
            print(
                json.dumps(
                    {
                        "windows": len(windows),
                        "title": windows[0].title() if windows else "",
                        "rules": browser.ruleCount,
                        "blocked": sum(browser.blocked.values()),
                        "seconds": round(time.monotonic() - started, 2),
                        "warnings": [w for w in warnings if "qml" in w.lower() or "error" in w.lower()][:20],
                    }
                ),
                flush=True,
            )

        QTimer.singleShot(int(args.smoke_seconds * 1000), report)

    code = app.exec()
    del keep, handover
    from shiboken6 import Shiboken

    Shiboken.delete(engine)
    browser.store.close()
    return code


def visible_windows(app: Any) -> list[Any]:
    """The browser's visible top-level windows as QQuickWindow (for grabbing in tests)."""
    from PySide6.QtQuick import QQuickWindow
    from shiboken6 import Shiboken

    out = []
    for w in app.topLevelWindows():
        if w.isVisible():
            out.append(Shiboken.wrapInstance(Shiboken.getCppPointer(w)[0], QQuickWindow))
    return out


def _dictionaries() -> None:
    for p in ("/usr/share/hunspell-bdic", "/usr/share/qt6/qtwebengine_dictionaries"):
        if Path(p).is_dir():
            os.environ.setdefault("QTWEBENGINE_DICTIONARIES_PATH", p)
            return


def _icon_path() -> Path:
    for p in (Path("/usr/share/icons/hicolor/scalable/apps/nexus-browser.svg"),
              HERE.parents[2] / "branding" / "icons" / "nexus-browser.svg"):  # fmt: skip
        if p.exists():
            return p
    return Path()


if __name__ == "__main__":
    raise SystemExit(main())
