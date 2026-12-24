"""Nexus Media entry point: ``nexus-media [FILE|FOLDER|URL ...]``.

A second launch hands its files to the running window over D-Bus (org.nexusos.Media) and
exits, so double-clicking files in Dolphin never stacks up players.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DESKTOP_ID = "org.nexusos.Media.desktop"
BUS_NAME = "org.nexusos.Media"
BUS_PATH = "/org/nexusos/Media"
MEDIA_MIME = [
    "video/mp4", "video/x-matroska", "video/webm", "video/x-msvideo", "video/quicktime", "video/mpeg",
    "video/mp2t", "video/x-ms-wmv", "video/x-flv", "video/ogg", "video/3gpp", "video/x-m4v",
    "audio/mpeg", "audio/flac", "audio/x-flac", "audio/ogg", "audio/x-vorbis+ogg", "audio/opus",
    "audio/mp4", "audio/x-m4a", "audio/aac", "audio/x-wav", "audio/wav", "audio/x-ms-wma",
    "audio/x-matroska", "audio/x-ape", "audio/x-wavpack", "audio/x-mpegurl", "audio/x-scpls",
]  # fmt: skip


def qml_dir() -> Path:
    env = os.environ.get("NEXUS_MEDIA_QML")
    if env:
        return Path(env)
    installed = Path("/usr/share/nexus-media/qml")
    return installed if installed.is_dir() else HERE.parent / "qml"


def prepare_graphics(env: dict[str, str] | Any = None) -> None:
    """OpenGL scene graph and the basic render loop (see video.py) before any window exists."""
    env = os.environ if env is None else env
    env.setdefault("QSG_RENDER_LOOP", "basic")
    env.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    from PySide6.QtQuick import QQuickWindow, QSGRendererInterface

    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.OpenGL)


def nexusos_dark() -> bool:
    """The NexusOS-wide dark/light choice (Command Center setting), dark when unknown."""
    try:
        from nexus_core.store import default_store

        return bool(default_store().get_setting("ui.dark", True))
    except Exception:  # python3-nexus-core missing or its store unreadable: default dark
        return True


def make_app_controller(player, library):
    from PySide6.QtCore import Property, QObject, Signal, Slot

    from nexus_media import __version__

    class App(QObject):
        themeChanged = Signal()
        defaultChanged = Signal()
        openRequested = Signal(list)

        settingsChanged = Signal()

        def __init__(self) -> None:
            super().__init__()
            self._default = None
            player.changed.connect(self.settingsChanged)

        def _dark(self) -> bool:
            choice = library.setting("dark")
            return nexusos_dark() if choice is None else bool(choice)

        dark = Property(bool, _dark, notify=themeChanged)

        @Slot(str)
        def setTheme(self, choice: str) -> None:
            library.set_setting("dark", None if not choice else choice == "dark")
            player.changed.emit()
            self.themeChanged.emit()

        version = Property(str, lambda s: __version__, constant=True)
        mediaGlobs = Property(
            str,
            lambda s: " ".join(
                "*" + e
                for e in sorted(
                    __import__("nexus_media.library").library.VIDEO_EXT
                    | __import__("nexus_media.library").library.AUDIO_EXT
                )
            ),
            constant=True,
        )

        def _mpv_version(self) -> str:
            try:
                return str(player.mpv.mpv_version).replace("mpv ", "")
            except Exception:
                return "?"

        mpvVersion = Property(str, _mpv_version, constant=True)
        screenshotDir = Property(str, lambda s: str(player.mpv["screenshot-directory"] or ""), notify=settingsChanged)

        @Slot(str, result=str)
        def localPath(self, url: str) -> str:
            from nexus_media.player import _local

            return _local(url)

        def _is_default(self) -> bool:
            if self._default is None:
                self._default = query_default("video/mp4") == DESKTOP_ID
            return self._default

        isDefault = Property(bool, _is_default, notify=defaultChanged)

        @Slot(result=str)
        def makeDefault(self) -> str:
            msg = make_default()
            self._default = None
            self.defaultChanged.emit()
            return msg

    return App()


def query_default(mime: str) -> str:
    try:
        return subprocess.run(
            ["xdg-mime", "query", "default", mime], capture_output=True, text=True, timeout=5, check=False
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def make_default() -> str:
    """Register Nexus Media for every audio/video type it lists (per user, ~/.config/mimeapps.list)."""
    if not shutil.which("xdg-mime"):
        return "xdg-mime is not installed"
    try:
        subprocess.run(["xdg-mime", "default", DESKTOP_ID, *MEDIA_MIME], capture_output=True, timeout=20, check=True)
    except (OSError, subprocess.SubprocessError):
        return "Could not change the default player"
    return "Nexus Media now opens videos and music"


def make_handover_service(controller, raise_window):
    """org.nexusos.Media: a second launch passes its files here (OpenFiles(as)) and exits."""
    from PySide6.QtCore import ClassInfo, QObject, Slot
    from PySide6.QtDBus import QDBusAbstractAdaptor

    @ClassInfo({"D-Bus Interface": BUS_NAME})
    class Adaptor(QDBusAbstractAdaptor):
        @Slot("QStringList")
        def OpenFiles(self, files: list[str]) -> None:
            controller.openRequested.emit([str(f) for f in files])
            raise_window()

    holder = QObject()
    holder.adaptor = Adaptor(holder)
    return holder


def hand_over(files: list[str]) -> bool:
    """Give ``files`` to a running Nexus Media; True when one took them."""
    from PySide6.QtDBus import QDBusConnection, QDBusInterface

    bus = QDBusConnection.sessionBus()
    if not bus.isConnected() or not bus.interface().isServiceRegistered(BUS_NAME).value():
        return False
    iface = QDBusInterface(BUS_NAME, BUS_PATH, BUS_NAME, bus)
    reply = iface.call("OpenFiles", [_absolute(f) for f in files])
    return not reply.errorName()


def _absolute(target: str) -> str:
    if "://" in target:
        return target
    return str(Path(target).expanduser().absolute())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexus-media", description="Nexus Media: video and music player")
    parser.add_argument("files", nargs="*", help="files, folders or stream URLs to play")
    parser.add_argument("--fullscreen", action="store_true", help="start in full screen")
    parser.add_argument("--new-window", action="store_true", help="do not hand files to a running Nexus Media")
    parser.add_argument("--smoke", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--smoke-seconds", type=float, default=1.5, help=argparse.SUPPRESS)
    parser.add_argument("--screenshot", default="", help=argparse.SUPPRESS)
    parser.add_argument("--harness", default="", help=argparse.SUPPRESS)  # test driver script (development)
    args = parser.parse_args(argv)

    prepare_graphics()
    from PySide6.QtCore import QTimer, QUrl, qInstallMessageHandler
    from PySide6.QtDBus import QDBusConnection
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType

    from nexus_media import video
    from nexus_media.browse import Browse
    from nexus_media.library import Library
    from nexus_media.player import Player

    app = QGuiApplication(sys.argv[:1])
    app.setOrganizationName("NexusOS")
    app.setApplicationName("Nexus Media")
    app.setDesktopFileName("org.nexusos.Media")
    app.setWindowIcon(QIcon.fromTheme("nexus-media", QIcon(str(_icon_path()))))

    single = not (args.new_window or args.smoke or os.environ.get("NEXUS_MEDIA_MULTI"))
    if single and args.files and hand_over(args.files):
        return 0

    warnings: list[str] = []

    def on_message(_mode, _ctx, message: str) -> None:
        warnings.append(message)
        if os.environ.get("NEXUS_MEDIA_DEBUG"):
            sys.stderr.write(message + "\n")

    qInstallMessageHandler(on_message)

    library = Library()
    player = Player(library)
    browse = Browse(library)
    controller = make_app_controller(player, library)
    video.set_player(player)
    qmlRegisterType(video.MpvVideo, "NexusMedia.Video", 1, 0, "MpvVideo")

    engine = QQmlApplicationEngine()
    engine.addImportPath(str(qml_dir()))
    ctx = engine.rootContext()
    ctx.setContextProperty("Player", player)
    ctx.setContextProperty("Library", browse)
    ctx.setContextProperty("App", controller)
    engine.load(QUrl.fromLocalFile(str(qml_dir() / "Main.qml")))
    if not engine.rootObjects():
        sys.stderr.write("\n".join(warnings) + "\nnexus-media: the window could not be created\n")
        return 1
    window = engine.rootObjects()[0]

    mpris = None
    if single:
        bus = QDBusConnection.sessionBus()
        from nexus_media.mpris import Mpris

        def raise_window() -> None:
            window.show()
            window.raise_()
            window.requestActivate()

        handover = make_handover_service(controller, raise_window)
        if bus.isConnected():
            bus.registerObject(BUS_PATH, handover, QDBusConnection.ExportAdaptors)
            bus.registerService(BUS_NAME)
        mpris = Mpris(player, raise_window)

    if args.fullscreen:
        window.showFullScreen()
    if args.files:
        controller.openRequested.emit([_absolute(f) for f in args.files])

    def shutdown() -> None:
        item = window.findChild(video.MpvVideo, "video")
        if item is not None:
            item.release()
        if mpris is not None:
            mpris.close()
        player.shutdown()

    app.aboutToQuit.connect(shutdown)

    if args.harness:
        namespace = {"app": app, "window": window, "player": player, "browse": browse, "controller": controller}
        exec(compile(Path(args.harness).read_text(), args.harness, "exec"), namespace)  # noqa: S102 - developer test driver

    if args.smoke:
        started = time.monotonic()

        def report() -> None:
            if args.screenshot:
                window.grabWindow().save(args.screenshot)
            item = window.findChild(video.MpvVideo, "video")
            print(
                json.dumps(
                    {
                        "ok": True,
                        "seconds": round(time.monotonic() - started, 2),
                        "video_surface": bool(item is not None and item.property("active")),
                        "position": round(player.position, 2),
                        "title": player.title,
                        "has_video": player.hasVideo,
                        "player_shown": bool(window.property("playerShown")),
                        "qml_warnings": [w for w in warnings if "qrc:" in w or ".qml" in w],
                    },
                    indent=2,
                )
            )
            app.quit()

        QTimer.singleShot(int(args.smoke_seconds * 1000), report)
    code = app.exec()
    from shiboken6 import Shiboken

    Shiboken.delete(engine)  # QML bindings stop before the library database closes
    library.close()
    return code


def _icon_path() -> Path:
    for p in (
        Path("/usr/share/icons/hicolor/scalable/apps/nexus-media.svg"),
        HERE.parents[2] / "branding/icons/nexus-media.svg",
    ):
        if p.exists():
            return p
    return Path()


if __name__ == "__main__":
    sys.exit(main())
