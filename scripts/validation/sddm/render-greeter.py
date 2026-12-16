#!/usr/bin/env python3
"""Render the NexusOS SDDM greeter offscreen with a stand-in for SDDM's theme API.

Used for the theme previews and to catch QML errors without a display manager:

    QT_QPA_PLATFORM=offscreen scripts/validation/sddm/render-greeter.py \
        --theme desktop/sddm/nexus --layout console --out /tmp/console.png

The stand-in provides what desktop/sddm/nexus/Main.qml uses: ``sddm`` (hostName, can*,
login/suspend/reboot/powerOff, loginFailed/loginSucceeded), ``userModel`` (name, realName,
icon, lastIndex, count), ``sessionModel`` (name, lastIndex), ``keyboard`` (capsLock,
layouts, currentLayout) and ``config`` (theme.conf keys). Exit status 1 on QML warnings.
"""

from __future__ import annotations

import argparse
import configparser
import json
import sys
from pathlib import Path

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QByteArray,
    QObject,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
    qInstallMessageHandler,
)
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlPropertyMap
from PySide6.QtQuick import QQuickView


class ListModel(QAbstractListModel):
    def __init__(self, rows: list[dict], roles: list[str], last_index: int = 0) -> None:
        super().__init__()
        self._rows, self._roles, self._last = rows, roles, last_index

    def rowCount(self, parent=None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.DisplayRole):
        role_name = self._roles[role - Qt.UserRole - 1] if role > Qt.UserRole else "name"
        return self._rows[index.row()].get(role_name, "")

    def roleNames(self):
        return {Qt.UserRole + 1 + i: QByteArray(r.encode()) for i, r in enumerate(self._roles)}

    def _count(self) -> int:
        return len(self._rows)

    def _last_index(self) -> int:
        return self._last

    count = Property(int, _count, constant=True)
    lastIndex = Property(int, _last_index, constant=True)


class Layout(QObject):
    def __init__(self, short: str) -> None:
        super().__init__()
        self._short = short

    shortName = Property(str, lambda self: self._short, constant=True)


class Keyboard(QObject):
    changed = Signal()

    def __init__(self, layouts: list[str], caps: bool) -> None:
        super().__init__()
        self._layouts = [Layout(x) for x in layouts]
        self._current, self._caps = 0, caps

    def _get_current(self) -> int:
        return self._current

    def _set_current(self, v: int) -> None:
        self._current = v
        self.changed.emit()

    capsLock = Property(bool, lambda self: self._caps, notify=changed)
    layouts = Property("QVariantList", lambda self: self._layouts, constant=True)
    currentLayout = Property(int, _get_current, _set_current, notify=changed)


class Sddm(QObject):
    loginFailed = Signal()
    loginSucceeded = Signal()

    def __init__(self, host: str, fail: bool) -> None:
        super().__init__()
        self._host, self._fail = host, fail
        self.calls: list = []

    hostName = Property(str, lambda self: self._host, constant=True)
    canSuspend = Property(bool, lambda self: True, constant=True)
    canReboot = Property(bool, lambda self: True, constant=True)
    canPowerOff = Property(bool, lambda self: True, constant=True)

    @Slot(str, str, int)
    def login(self, user: str, password: str, session: int) -> None:
        self.calls.append(("login", user, len(password), session))
        QTimer.singleShot(50, self.loginFailed.emit if self._fail else self.loginSucceeded.emit)

    @Slot()
    def suspend(self) -> None:
        self.calls.append(("suspend",))

    @Slot()
    def reboot(self) -> None:
        self.calls.append(("reboot",))

    @Slot()
    def powerOff(self) -> None:
        self.calls.append(("powerOff",))


USERS = [
    {"name": "sanjay", "realName": "Sanjay", "icon": "/usr/share/sddm/faces/.face.icon"},
    {"name": "ansible", "realName": "Ansible Runner", "icon": ""},
    {"name": "guest", "realName": "", "icon": ""},
]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--theme", default="desktop/sddm/nexus", help="theme directory (Main.qml, theme.conf)")
    ap.add_argument("--layout", help="override theme.conf layout=")
    ap.add_argument("--background", help="override theme.conf background= (a picture path)")
    ap.add_argument("--logo", help="override theme.conf logo=")
    ap.add_argument("--users", type=int, default=2, help="number of accounts (0-3)")
    ap.add_argument("--size", default="1440x810")
    ap.add_argument("--state", choices=["idle", "typed", "failed", "other", "caps", "next"], default="typed")
    ap.add_argument("--out", help="PNG to write")
    ap.add_argument("--report", action="store_true", help="print a JSON report (warnings, sddm calls)")
    args = ap.parse_args()

    warnings: list[str] = []

    def handler(mode, context, message) -> None:
        if "QML" in message or ".qml" in message or (context and context.file):
            warnings.append(message)

    qInstallMessageHandler(handler)
    app = QGuiApplication(sys.argv[:1])
    theme = Path(args.theme).resolve()
    conf = configparser.ConfigParser(interpolation=None)
    conf.read(theme / "theme.conf")
    values = dict(conf["General"]) if conf.has_section("General") else {}
    if args.layout:
        values["layout"] = args.layout
    if args.background:
        values["background"] = args.background
    if args.logo:
        values["logo"] = args.logo

    config = QQmlPropertyMap()
    for k, v in values.items():
        config.insert(k, v)
    users = ListModel(USERS[: args.users], ["name", "realName", "icon"], 0 if args.users else -1)
    sessions = ListModel([{"name": "Plasma (Wayland)"}, {"name": "Plasma (X11)"}], ["name"], 0)
    keyboard = Keyboard(["us", "in"], caps=args.state == "caps")
    sddm = Sddm("sanjay-nexusos", fail=args.state == "failed")

    w, h = (int(x) for x in args.size.split("x"))
    view = QQuickView()
    ctx = view.rootContext()
    for name, obj in (
        ("sddm", sddm),
        ("userModel", users),
        ("sessionModel", sessions),
        ("keyboard", keyboard),
        ("config", config),
    ):
        ctx.setContextProperty(name, obj)
    view.setResizeMode(QQuickView.SizeRootObjectToView)
    view.resize(w, h)
    view.setSource(QUrl.fromLocalFile(str(theme / "Main.qml")))
    if view.status() != QQuickView.Ready:
        for e in view.errors():
            warnings.append(e.toString())
        print(json.dumps({"warnings": warnings}, indent=1))
        return 1
    view.show()
    root = view.rootObject()

    def act() -> None:
        if args.state == "other":
            root.selectOther()
            QTimer.singleShot(100, lambda: root.property("loginItem").setProperty("text", "admin"))
        if args.state == "next":
            root.step(1)
        if args.state in ("typed", "failed", "other", "caps", "next"):
            item = root.property("passwordItem")
            if item is not None:
                item.setProperty("text", "secret-pass")
                root.setProperty("passwordText", "secret-pass")
        if args.state == "failed":
            root.login()

    def shoot() -> None:
        if args.out:
            view.grabWindow().save(args.out)
        if args.report or warnings:
            print(json.dumps({"warnings": warnings, "calls": sddm.calls, "layout": root.property("layout")}, indent=1))
        app.quit()

    QTimer.singleShot(400, act)
    QTimer.singleShot(1300, shoot)
    app.exec()
    return 1 if warnings else 0


if __name__ == "__main__":
    sys.exit(main())
