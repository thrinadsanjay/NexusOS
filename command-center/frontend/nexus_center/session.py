"""The user menu's session actions: lock, switch user, sleep, log out, restart, shut down.

Everything goes to the desktop's own D-Bus services as the signed-in person: Plasma shows its
usual confirmation (with the countdown and "unsaved work" handling) for log out, restart and shut
down, and logind decides whether sleep is allowed. Nothing here runs as root.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple


class Call(NamedTuple):
    bus: str  # "session" or "system"
    service: str
    path: str
    interface: str
    method: str
    args: tuple = ()


ACTIONS: dict[str, Call] = {
    "lock": Call("session", "org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver", "Lock"),
    "switch-user": Call(
        "session", "org.kde.ksmserver", "/KSMServer", "org.kde.KSMServerInterface", "openSwitchUserDialog"
    ),
    "suspend": Call(
        "system",
        "org.freedesktop.login1",
        "/org/freedesktop/login1",
        "org.freedesktop.login1.Manager",
        "Suspend",
        (True,),
    ),
    "logout": Call("session", "org.kde.LogoutPrompt", "/LogoutPrompt", "org.kde.LogoutPrompt", "promptLogout"),
    "restart": Call("session", "org.kde.LogoutPrompt", "/LogoutPrompt", "org.kde.LogoutPrompt", "promptReboot"),
    "shutdown": Call("session", "org.kde.LogoutPrompt", "/LogoutPrompt", "org.kde.LogoutPrompt", "promptShutDown"),
}


def _dbus_call(call: Call) -> str:
    """Make *call*; returns an error message, or "" on success."""
    from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage

    bus = QDBusConnection.systemBus() if call.bus == "system" else QDBusConnection.sessionBus()
    if not bus.isConnected():
        return f"no {call.bus} D-Bus"
    iface = QDBusInterface(call.service, call.path, call.interface, bus)
    if not iface.isValid():
        return f"{call.service} is not running"
    reply = iface.call(call.method, *call.args)
    return reply.errorMessage() if reply.type() == QDBusMessage.MessageType.ErrorMessage else ""


def run(action: str, dbus_call: Callable[[Call], str] = _dbus_call) -> str:
    """Start *action*; returns "" or why it could not start."""
    call = ACTIONS.get(action)
    if call is None:
        return f"unknown action {action!r}"
    return dbus_call(call)
