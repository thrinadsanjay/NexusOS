"""Separate windows for Command Center pages and Nexus Applications.

A page ("Nexus AI", "Containers", …) or an installed Nexus Application with a web interface can
run in its own window: a separate ``nexus-center`` process that keeps running after the Command
Center closes and shows in the task manager as its own app. Each such window has a per-user
desktop entry (``~/.local/share/applications``) so the taskbar shows its name and icon; the
entry is hidden from the application menu until the user chooses "Add to application menu".
"""

from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path

from nexus_core.errors import NexusError, ValidationError

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
_LOOPBACK_URL = re.compile(r"^http://127\.0\.0\.1:\d{1,5}(/.*)?$")


def _check_id(value: str) -> str:
    if not _ID.match(value or ""):
        raise ValidationError(f"invalid window id: {value!r}")
    return value


def applications_dir() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return base / "applications"


def desktop_id(kind: str, ident: str) -> str:
    """Wayland app id and desktop file name: org.nexusos.page.<id> or org.nexusos.webapp.<id>."""
    if kind not in ("page", "app"):
        raise ValidationError(f"invalid window kind: {kind!r}")
    return f"org.nexusos.{'page' if kind == 'page' else 'webapp'}.{_check_id(ident)}"


def launch_command() -> list[str]:
    """How to start another Command Center process (installed program, else this interpreter)."""
    program = shutil.which("nexus-center")
    return [program] if program else [sys.executable, "-m", "nexus_center"]


def window_args(kind: str, ident: str) -> list[str]:
    _check_id(ident)
    return ["--page", ident, "--standalone"] if kind == "page" else ["--app", ident]


def _desktop_entry(kind: str, ident: str, title: str, icon: str, comment: str, in_menu: bool) -> str:
    exec_line = " ".join(["nexus-center", *window_args(kind, ident)])
    clean = [re.sub(r"[\r\n]+", " ", v).strip() for v in (title, icon, comment)]
    return "\n".join(
        [
            "[Desktop Entry]",
            "Type=Application",
            "Version=1.5",
            f"Name={clean[0]}",
            f"Comment={clean[2]}",
            f"Exec={exec_line}",
            "TryExec=nexus-center",
            f"Icon={clean[1] or 'nexusos-command-center'}",
            "Terminal=false",
            "Categories=System;",
            f"StartupWMClass={desktop_id(kind, ident)}",
            "SingleMainWindow=true",
            f"NoDisplay={'false' if in_menu else 'true'}",
            "X-NexusOS-Generated=true",
            "",
        ]
    )


def launcher_path(kind: str, ident: str) -> Path:
    return applications_dir() / f"{desktop_id(kind, ident)}.desktop"


def in_menu(kind: str, ident: str) -> bool:
    path = launcher_path(kind, ident)
    return path.is_file() and "NoDisplay=false" in path.read_text(encoding="utf-8", errors="replace")


def write_launcher(
    kind: str, ident: str, title: str, icon: str = "", comment: str = "", menu: bool | None = None
) -> Path:
    """Create or refresh the window's desktop entry; *menu* None keeps the current menu choice."""
    path = launcher_path(kind, ident)
    show = in_menu(kind, ident) if menu is None else menu
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(_desktop_entry(kind, ident, title, icon, comment, show), encoding="utf-8")
    tmp.replace(path)
    return path


def remove_launcher(kind: str, ident: str) -> None:
    path = launcher_path(kind, ident)
    if path.is_file() and "X-NexusOS-Generated=true" in path.read_text(encoding="utf-8", errors="replace"):
        path.unlink()


# ------------------------------------------------------------------ Nexus Applications
def web_app(app_id: str, root: Path | None = None) -> dict:
    """Name and local URL of an installed Nexus Application with a web interface."""
    from nexus_core.apps import lifecycle, registry

    _check_id(app_id)
    app = registry.get(app_id, root)
    if not app.gateway:
        raise NexusError(f"{app.name} has no web interface to open in a window")
    state = lifecycle.status(app_id, root)
    if not state.installed:
        raise NexusError(f"{app.name} is not installed", hint=f"install it first: nexus apps install {app_id}")
    urls = [u for u in state.urls if _LOOPBACK_URL.match(u)]
    preferred = f"http://127.0.0.1:{app.gateway.backend_port}"
    url = preferred if preferred in urls else (urls[0] if urls else None)
    if not url:
        raise NexusError(f"{app.name} publishes no local web port")
    path = app.gateway.path_prefix or "/"
    return {"id": app_id, "name": app.name, "url": url + (path if path.startswith("/") else "/" + path)}


def same_origin(base: str, candidate: str) -> bool:
    """True when *candidate* is on the app's own origin (scheme, host and port)."""
    from urllib.parse import urlsplit

    a, b = urlsplit(base), urlsplit(candidate)
    return (a.scheme, a.hostname, a.port) == (b.scheme, b.hostname, b.port)
