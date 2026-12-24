"""Flatpak, per user (``--user``): no root, no polkit, nothing outside the user's home.

Every command is a fixed argv list; references and ids are validated before use. Flathub is
the only remote this module adds, and only when the user turns it on.
"""

from __future__ import annotations

import configparser
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass

FLATHUB = "flathub"
FLATHUB_URL = "https://dl.flathub.org/repo/flathub.flatpakrepo"
REF_RE = re.compile(r"^app/[A-Za-z][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)+/[A-Za-z0-9_]+/[A-Za-z0-9_][A-Za-z0-9_.-]*$")
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+){2,}$")
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"}


class FlatpakError(Exception):
    pass


def available() -> bool:
    return shutil.which("flatpak") is not None


def check_ref(ref: str) -> str:
    if not REF_RE.match(ref) or ".." in ref:
        raise FlatpakError(f"invalid Flatpak reference: {ref!r}")
    return ref


def _run(args: list[str], timeout: float = 120) -> str:
    exe = shutil.which("flatpak")
    if not exe:
        raise FlatpakError("Flatpak is not installed")
    proc = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout, env=ENV, check=False)
    if proc.returncode != 0:
        lines = (proc.stderr or proc.stdout).strip().splitlines()
        raise FlatpakError(lines[-1] if lines else "flatpak failed")
    return proc.stdout


def remotes() -> list[str]:
    if not available():
        return []
    try:
        out = _run(["remotes", "--user", "--columns=name"], timeout=20)
    except FlatpakError:
        return []
    return [line.strip() for line in out.splitlines() if line.strip()]


def flathub_enabled() -> bool:
    return FLATHUB in remotes()


def enable_flathub() -> None:
    """Add Flathub for this user (the only remote Nexus Software ever adds), then fetch its catalogue."""
    _run(["remote-add", "--user", "--if-not-exists", FLATHUB, FLATHUB_URL], timeout=120)
    _run(["update", "--user", "--appstream", FLATHUB], timeout=600)


def disable_flathub() -> None:
    """Remove the remote; refused by flatpak while apps from it are installed."""
    _run(["remote-delete", "--user", FLATHUB], timeout=60)


@dataclass
class Installed:
    app_id: str
    ref: str
    version: str
    size: str
    origin: str


def installed() -> list[Installed]:
    if not available():
        return []
    try:
        out = _run(["list", "--user", "--app", "--columns=application,ref,version,size,origin"], timeout=30)
    except FlatpakError:
        return []
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 5 and REF_RE.match(parts[1]):
            rows.append(Installed(parts[0], parts[1], parts[2], parts[3], parts[4]))
    return rows


def updates() -> list[str]:
    if not available():
        return []
    try:
        out = _run(["remote-ls", "--user", "--updates", "--app", "--columns=ref"], timeout=60)
    except FlatpakError:
        return []
    return [line.strip() for line in out.splitlines() if REF_RE.match(line.strip())]


def remote_info(ref: str) -> dict[str, str]:
    """Version and sizes of *ref* on Flathub."""
    out = _run(["remote-info", "--user", FLATHUB, check_ref(ref)], timeout=60)
    info: dict[str, str] = {}
    for line in out.splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            info[key.strip().lower()] = value.strip()
    return info


# ------------------------------------------------------------------ permissions
FS_LABELS = {
    "home": "Your home folder",
    "host": "All files on this computer",
    "host-os": "System files",
    "host-etc": "System settings (/etc)",
    "xdg-download": "Downloads folder",
    "xdg-documents": "Documents folder",
    "xdg-pictures": "Pictures folder",
    "xdg-music": "Music folder",
    "xdg-videos": "Videos folder",
}


def _fs_entry(value: str) -> dict[str, str]:
    name, _, mode = value.partition(":")
    access = {"ro": "Read only", "create": "Read and write", "rw": "Read and write"}.get(mode, "Read and write")
    label = FS_LABELS.get(name.split("/")[0], name)
    risk = "high" if name.split("/")[0] in ("host", "host-os", "host-etc", "home") and access != "Read only" else "low"
    return {"label": label, "value": access, "risk": risk, "kind": "files"}


def permissions_from_metadata(text: str) -> list[dict[str, str]]:
    """Readable permissions from a Flatpak metadata keyfile ([Context] section)."""
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str  # type: ignore[assignment]
    try:
        cp.read_string(text)
    except configparser.Error:
        return []
    ctx = cp["Context"] if cp.has_section("Context") else {}

    def items(key: str) -> list[str]:
        return [v for v in (ctx.get(key, "") or "").split(";") if v and not v.startswith("!")]

    shared, sockets, devices = items("shared"), items("sockets"), items("devices")
    out = [_fs_entry(f) for f in items("filesystems")]
    display = [s for s in sockets if s in ("wayland", "x11", "fallback-x11")]
    out.append(
        {
            "label": "Display",
            "value": "Allowed" if display else "None",
            "risk": "medium" if "x11" in display else "low",
            "kind": "display",
        }
    )
    out.append(
        {"label": "Network", "value": "Allowed" if "network" in shared else "None", "risk": "low", "kind": "network"}
    )
    dev = "All devices" if "all" in devices else (", ".join(devices) if devices else "None")
    out.append({"label": "Devices", "value": dev, "risk": "medium" if "all" in devices else "low", "kind": "devices"})
    if "pulseaudio" in sockets:
        out.append({"label": "Sound and microphone", "value": "Allowed", "risk": "low", "kind": "sound"})
    if "system-bus" in sockets or "session-bus" in sockets:
        out.append({"label": "Unrestricted D-Bus", "value": "Allowed", "risk": "high", "kind": "dbus"})
    return out


def permissions(ref: str) -> list[dict[str, str]]:
    return permissions_from_metadata(
        _run(["remote-info", "--user", "--show-metadata", FLATHUB, check_ref(ref)], timeout=60)
    )


# ------------------------------------------------------------------ changes
_PROGRESS = re.compile(r"(\d{1,3})%")


def _stream(args: list[str], on_line: Callable[[str, float | None], None], cancelled) -> None:
    exe = shutil.which("flatpak")
    if not exe:
        raise FlatpakError("Flatpak is not installed")
    proc = subprocess.Popen(
        [exe, *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=ENV, stdin=subprocess.DEVNULL
    )
    tail: list[str] = []
    if proc.stdout is None:  # cannot happen with stdout=PIPE
        raise FlatpakError("flatpak produced no output")
    for raw in proc.stdout:
        for line in raw.replace("\r", "\n").splitlines():
            line = line.strip()
            if not line:
                continue
            m = _PROGRESS.search(line)
            on_line(line, float(m.group(1)) if m else None)
            tail = [*tail, line][-5:]
        if cancelled():
            proc.terminate()
    code = proc.wait()
    if cancelled():
        raise FlatpakError("cancelled")
    if code != 0:
        raise FlatpakError(tail[-1] if tail else f"flatpak exited with {code}")


def install(ref: str, on_line, cancelled=lambda: False) -> None:
    _stream(["install", "--user", "--noninteractive", "-y", FLATHUB, check_ref(ref)], on_line, cancelled)


def uninstall(ref: str, delete_data: bool, on_line, cancelled=lambda: False) -> None:
    args = ["uninstall", "--user", "--noninteractive", "-y"]
    if delete_data:
        args.append("--delete-data")
    _stream([*args, check_ref(ref)], on_line, cancelled)


def update_all(on_line, cancelled=lambda: False) -> None:
    _stream(["update", "--user", "--noninteractive", "-y"], on_line, cancelled)
