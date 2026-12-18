"""Separate windows: launching them, their app-menu entries and one instance per window.

``nexus-center`` (the Command Center), ``nexus-center --page ai --standalone`` (one page in its
own window) and ``nexus-center --app ansible-ui`` (a Nexus Application's web interface) each run
once per user: starting one that is already open hands its request to the running window
(navigate, raise) through a per-user local socket instead of opening a second copy.
"""

from __future__ import annotations

import os
from collections.abc import Callable

from nexus_core import windows
from nexus_core.log import get_logger
from nexus_core.store import default_store
from PySide6.QtCore import Property, QObject, QProcess, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QLocalServer, QLocalSocket

log = get_logger("center.windows")


def socket_name(instance: str) -> str:
    return f"nexus-center-{os.getuid()}-{instance}"


def instance_name(page: str | None, standalone: bool, app: str | None) -> str:
    if app:
        return f"app-{app}"
    return f"page-{page}" if standalone and page else "main"


def hand_over(instance: str, message: str, timeout_ms: int = 400) -> bool:
    """Send *message* to a running instance; True when one answered (this process should exit)."""
    sock = QLocalSocket()
    sock.connectToServer(socket_name(instance))
    if not sock.waitForConnected(timeout_ms):
        return False
    sock.write(message.encode()[:512])
    sock.flush()
    sock.waitForBytesWritten(timeout_ms)
    sock.disconnectFromServer()
    return True


def serve(instance: str, on_message: Callable[[str], None], parent: QObject) -> QLocalServer | None:
    """Listen for later starts of the same window. A stale socket from a crash is removed first."""
    server = QLocalServer(parent)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    name = socket_name(instance)
    if not server.listen(name):
        QLocalServer.removeServer(name)
        if not server.listen(name):
            log.warning("single-instance socket %s unavailable: %s", name, server.errorString())
            return None

    def accept() -> None:
        while server.hasPendingConnections():
            conn = server.nextPendingConnection()

            def read(c=conn) -> None:
                data = bytes(c.readAll()).decode(errors="replace").strip()
                if data:
                    on_message(data)

            conn.readyRead.connect(read)
            conn.disconnected.connect(conn.deleteLater)

    server.newConnection.connect(accept)
    return server


def start_detached(args: list[str]) -> bool:
    cmd = windows.launch_command()
    ok, _pid = QProcess.startDetached(cmd[0], cmd[1:] + args)
    if not ok:
        log.error("could not start %s", " ".join(cmd + args))
    return bool(ok)


class WindowController(QObject):
    """What a window needs to know about itself: its app-menu entry and how to open others."""

    menuChanged = Signal()
    themeChanged = Signal()

    def __init__(self, kind: str = "", ident: str = "", title: str = "", icon: str = "", comment: str = "") -> None:
        super().__init__()
        self._kind, self._id, self._title, self._icon, self._comment = kind, ident, title, icon, comment
        self._dark = bool(default_store().get_setting("ui.dark", True))
        if kind:
            try:
                windows.write_launcher(kind, ident, title, icon, comment)  # name and icon in the task manager
            except OSError as exc:
                log.warning("could not write the desktop entry for %s: %s", ident, exc)

    @Property(str, constant=True)
    def kind(self) -> str:
        return self._kind

    @Property(str, constant=True)
    def ident(self) -> str:
        return self._id

    @Property(str, constant=True)
    def title(self) -> str:
        return self._title

    def _get_in_menu(self) -> bool:
        return bool(self._kind) and windows.in_menu(self._kind, self._id)

    inMenu = Property(bool, _get_in_menu, notify=menuChanged)

    @Slot(bool)
    def setInMenu(self, shown: bool) -> None:
        windows.write_launcher(self._kind, self._id, self._title, self._icon, self._comment, menu=shown)
        self.menuChanged.emit()

    # Theme for --app windows, which have no AppController.
    @Property(bool, notify=themeChanged)
    def dark(self) -> bool:
        return self._dark

    @Slot()
    def openCommandCenter(self) -> None:
        if not hand_over("main", "raise"):
            start_detached([])

    @Slot(str)
    def openExternally(self, url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))
