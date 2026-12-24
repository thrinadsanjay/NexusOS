"""Startup apps, systemd services and sessions, and the actions on processes.

* Startup apps are XDG autostart entries (``~/.config/autostart`` and ``/etc/xdg/autostart``).
  Turning a system entry off writes the usual per-user override with ``Hidden=true``, as KDE's
  System Settings does; nothing outside the user's home is changed.
* Services and sessions come from systemd and logind over D-Bus (``busctl --json``). Starting,
  stopping, enabling a system service or signing out another user's session is decided by
  polkit: the call allows interactive authorization, so the desktop's polkit agent asks for an
  administrator password when needed. Services of the user's own manager (``--user``) need no
  password.
* Ending or re-prioritising a process of the user's own is done directly. For another user's
  process (or raising priority, which needs CAP_SYS_NICE) ``pkexec`` runs ``kill`` or ``renice``
  with only numeric arguments, so polkit asks first. Every target is matched by PID *and* start
  time so a reused PID is never hit.
"""

from __future__ import annotations

import configparser
import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
from pathlib import Path

import psutil

UNIT_RE = re.compile(r"^[A-Za-z0-9:_.\\@-]{1,250}\.service$")
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
STARTUP_ID_RE = re.compile(r"^[A-Za-z0-9._@+-]{1,200}\.desktop$")
PRIORITIES = (("High", -10), ("Above normal", -5), ("Normal", 0), ("Below normal", 5), ("Low", 19))


class ActionError(Exception):
    """A user-facing error."""


# ------------------------------------------------------------------ startup apps
def _config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def _config_dirs() -> list[Path]:
    return [Path(d) for d in (os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if d]


def _desktops() -> set[str]:
    return {d.lower() for d in os.environ.get("XDG_CURRENT_DESKTOP", "KDE").split(":") if d}


def _entry(path: Path) -> dict[str, str] | None:
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    cp.optionxform = str  # type: ignore[assignment,method-assign]
    try:
        cp.read(path, encoding="utf-8")
        return dict(cp["Desktop Entry"])
    except (configparser.Error, KeyError, UnicodeDecodeError, OSError):
        return None


def _applies_here(e: dict[str, str]) -> bool:
    here = _desktops()
    only = {d.lower() for d in e.get("OnlyShowIn", "").split(";") if d}
    never = {d.lower() for d in e.get("NotShowIn", "").split(";") if d}
    if only and not only & here:
        return False
    if never & here:
        return False
    try_exec = e.get("TryExec", "")
    return not try_exec or bool(shutil.which(try_exec) or (os.path.isabs(try_exec) and os.access(try_exec, os.X_OK)))


def _enabled(e: dict[str, str]) -> bool:
    return e.get("Hidden", "false").lower() != "true" and e.get("X-GNOME-Autostart-enabled", "true").lower() != "false"


def startup_apps() -> list[dict]:
    """Autostart entries that run in this desktop, the user's own copy winning over the system's."""
    found: dict[str, dict] = {}
    system_ids: set[str] = set()
    for d in reversed(_config_dirs()):
        for path in sorted((d / "autostart").glob("*.desktop")):
            e = _entry(path)
            if e is not None:
                system_ids.add(path.name)
                found[path.name] = {"entry": e, "path": path, "system": True}
    for path in sorted((_config_home() / "autostart").glob("*.desktop")):
        e = _entry(path)
        if e is not None:
            found[path.name] = {"entry": e, "path": path, "system": path.name in system_ids}
    out = []
    for app_id, item in found.items():
        e = item["entry"]
        if e.get("Type", "Application") != "Application" or not _applies_here(e):
            continue
        if not e.get("Exec") and _enabled(e):
            continue
        out.append(
            {
                "id": app_id,
                "name": e.get("Name", app_id[:-8]),
                "icon": e.get("Icon", ""),
                "command": e.get("Exec", ""),
                "comment": e.get("Comment", ""),
                "isEnabled": _enabled(e),
                "system": item["system"],
                "removable": not item["system"],
            }
        )
    out.sort(key=lambda r: r["name"].lower())
    return out


def _set_keys(text: str, values: dict[str, str | None]) -> str:
    """Set (or with None remove) keys in the [Desktop Entry] group, keeping everything else."""
    lines = text.splitlines()
    out: list[str] = []
    group = ""
    done: set[str] = set()
    start = None
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if group == "Desktop Entry":
                out.extend(f"{k}={v}" for k, v in values.items() if v is not None and k not in done)
                done.update(values)
            group = stripped[1:-1]
            if group == "Desktop Entry":
                start = len(out)
            out.append(line)
            continue
        key = stripped.split("=", 1)[0].strip() if "=" in stripped else ""
        if group == "Desktop Entry" and key in values:
            if values[key] is not None and key not in done:
                out.append(f"{key}={values[key]}")
            done.add(key)
            continue
        out.append(line)
    if group == "Desktop Entry":
        out.extend(f"{k}={v}" for k, v in values.items() if v is not None and k not in done)
    elif start is None:
        out = ["[Desktop Entry]", *(f"{k}={v}" for k, v in values.items() if v is not None), *out]
    return "\n".join(out) + "\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def set_startup(app_id: str, enabled: bool) -> None:
    if not STARTUP_ID_RE.match(app_id):
        raise ActionError("Not a startup entry")
    user = _config_home() / "autostart" / app_id
    if user.exists():
        text = user.read_text(encoding="utf-8")
    else:
        source = next((d / "autostart" / app_id for d in _config_dirs() if (d / "autostart" / app_id).exists()), None)
        if source is None:
            raise ActionError("The startup entry no longer exists")
        e = _entry(source)
        if enabled and e is not None and _enabled(e):
            return  # the system entry is already on
        text = source.read_text(encoding="utf-8")
    values: dict[str, str | None] = {"Hidden": None if enabled else "true"}
    if "X-GNOME-Autostart-enabled" in text:
        values["X-GNOME-Autostart-enabled"] = "true" if enabled else "false"
    _write(user, _set_keys(text, values))


def remove_startup(app_id: str) -> None:
    if not STARTUP_ID_RE.match(app_id):
        raise ActionError("Not a startup entry")
    if any((d / "autostart" / app_id).exists() for d in _config_dirs()):
        raise ActionError("This entry belongs to the system; turn it off instead")
    with contextlib.suppress(FileNotFoundError):
        (_config_home() / "autostart" / app_id).unlink()


# ------------------------------------------------------------------ D-Bus through busctl
def busctl(args: list[str], user: bool = False, timeout: int = 15) -> list:
    """Run ``busctl --json=short`` and return the JSON values it printed, one per line."""
    exe = shutil.which("busctl")
    if exe is None:
        raise ActionError("systemd isn't available")
    argv = [exe, "--json=short", "--no-pager"]
    if user:
        argv.append("--user")
    argv += [f"--timeout={timeout}", *args]
    try:
        res = subprocess.run(argv, capture_output=True, text=True, timeout=timeout + 5)
    except subprocess.TimeoutExpired as exc:
        raise ActionError("systemd didn't answer") from exc
    except OSError as exc:
        raise ActionError("systemd isn't available") from exc
    if res.returncode != 0:
        raise ActionError(_dbus_error(res.stderr))
    out = []
    for line in res.stdout.splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def _dbus_error(stderr: str) -> str:
    msg = (stderr.strip().splitlines() or ["systemd refused"])[-1]
    msg = re.sub(r"^Call failed:\s*", "", msg)
    low = msg.lower()
    if "interactive authentication required" in low or "access denied" in low or "not authorized" in low:
        return "Not allowed (an administrator password is needed)"
    if "failed to connect" in low or "no such file" in low or "host is down" in low:
        return "systemd isn't available"
    return msg


SYSTEMD = ["org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager"]
LOGIN1 = ["org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager"]
STATUS = {
    "active": "Running",
    "activating": "Starting",
    "deactivating": "Stopping",
    "failed": "Failed",
    "inactive": "Stopped",
    "reloading": "Reloading",
}
STARTUP = {
    "enabled": "Automatic",
    "enabled-runtime": "Automatic",
    "linked": "Automatic",
    "linked-runtime": "Automatic",
    "generated": "Automatic",
    "alias": "Automatic",
    "static": "Manual",
    "indirect": "Manual",
    "disabled": "Manual",
    "masked": "Disabled",
    "masked-runtime": "Disabled",
    "transient": "Transient",
}


def services(user: bool = False) -> list[dict]:
    """Every service unit: loaded ones with their state, plus installed ones that aren't loaded."""
    units = busctl(["call", *SYSTEMD, "ListUnitsByPatterns", "asas", "0", "1", "*.service"], user)
    files = busctl(["call", *SYSTEMD, "ListUnitFilesByPatterns", "asas", "0", "1", "*.service"], user)
    rows: dict[str, dict] = {}
    for u in units[0]["data"][0] if units else []:
        name, desc, load, active, sub = u[0], u[1], u[2], u[3], u[4]
        if load == "not-found" and active == "inactive":
            continue
        rows[name] = {"name": name, "description": desc, "load": load, "active": active, "sub": sub, "state": ""}
    for path, state in files[0]["data"][0] if files else []:
        name = os.path.basename(path)
        if name.endswith("@.service"):
            continue
        row = rows.setdefault(
            name, {"name": name, "description": "", "load": "", "active": "inactive", "sub": "dead", "state": ""}
        )
        row["state"] = state
    out = []
    for r in rows.values():
        state = r["state"] or ("transient" if r["load"] == "loaded" else "")
        out.append(
            {
                "name": r["name"],
                "description": r["description"] or r["name"][: -len(".service")],
                "status": STATUS.get(r["active"], r["active"].capitalize()),
                "active": r["active"],
                "sub": r["sub"],
                "startup": STARTUP.get(state, state.capitalize() or "—"),
                "state": state,
                "canToggle": state in ("enabled", "disabled"),
                "user": user,
            }
        )
    out.sort(key=lambda r: r["name"].lower())
    return out


def service_action(name: str, action: str, user: bool = False) -> None:
    if not UNIT_RE.match(name):
        raise ActionError("Not a service")
    auth = ["--allow-interactive-authorization=yes"]
    if action in ("start", "stop", "restart"):
        method = {"start": "StartUnit", "stop": "StopUnit", "restart": "RestartUnit"}[action]
        busctl([*auth, "call", *SYSTEMD, method, "ss", name, "replace"], user, timeout=120)
    elif action == "enable":
        busctl([*auth, "call", *SYSTEMD, "EnableUnitFiles", "asbb", "1", name, "false", "false"], user, timeout=120)
        busctl([*auth, "call", *SYSTEMD, "Reload"], user, timeout=120)
    elif action == "disable":
        busctl([*auth, "call", *SYSTEMD, "DisableUnitFiles", "asb", "1", name, "false"], user, timeout=120)
        busctl([*auth, "call", *SYSTEMD, "Reload"], user, timeout=120)
    else:
        raise ActionError("Unknown action")


def sessions() -> list[dict]:
    """Sign-in sessions from logind."""
    listed = busctl(["call", *LOGIN1, "ListSessions"])
    out = []
    for sid, uid, user, seat, path in listed[0]["data"][0] if listed else []:
        props = ["State", "Type", "Class", "Remote", "RemoteHost", "Timestamp"]
        values: dict = {}
        with contextlib.suppress(ActionError):
            got = busctl(["get-property", "org.freedesktop.login1", path, "org.freedesktop.login1.Session", *props])
            values = {k: v.get("data") for k, v in zip(props, got, strict=False)}
        if values.get("Class") not in (None, "user", "user-early", "user-incomplete"):
            continue  # greeter, lock screen, background manager sessions
        out.append(
            {
                "id": sid,
                "uid": uid,
                "user": user,
                "seat": seat,
                "state": values.get("State", ""),
                "type": values.get("Type", ""),
                "remote": bool(values.get("Remote")),
                "remoteHost": values.get("RemoteHost", "") or "",
                "since": (values.get("Timestamp") or 0) / 1_000_000,
            }
        )
    return out


def sign_out(session_id: str) -> None:
    if not SESSION_RE.match(session_id):
        raise ActionError("Not a session")
    busctl(["--allow-interactive-authorization=yes", "call", *LOGIN1, "TerminateSession", "s", session_id], timeout=120)


# ------------------------------------------------------------------ processes
def _matching(pid: int, started: float) -> psutil.Process | None:
    try:
        p = psutil.Process(pid)
        return p if abs(p.create_time() - started) < 0.01 else None
    except psutil.Error:
        return None


def _pkexec(argv: list[str]) -> None:
    exe = shutil.which("pkexec")
    if exe is None:
        raise ActionError("Not allowed (pkexec isn't installed)")
    try:
        res = subprocess.run([exe, *argv], capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ActionError("The administrator prompt couldn't start") from exc
    if res.returncode in (126, 127):
        raise ActionError("Not allowed (the administrator password wasn't given)")
    if res.returncode != 0:
        raise ActionError((res.stderr.strip().splitlines() or ["failed"])[-1])


def send_signal(targets: list[tuple[int, float]], sig: int = signal.SIGTERM) -> list[int]:
    """Signal processes that still are what they were (PID + start time); returns those signalled.

    Own processes are signalled directly; the rest go to one ``pkexec kill`` (polkit asks)."""
    if sig not in (signal.SIGTERM, signal.SIGKILL, signal.SIGSTOP, signal.SIGCONT):
        raise ActionError("Unsupported signal")
    uid = os.getuid()
    done, others = [], []
    for pid, started in targets:
        p = _matching(int(pid), float(started))
        if p is None or p.pid in (1, os.getpid()):
            continue
        try:
            if p.uids().real == uid:
                p.send_signal(sig)
                done.append(p.pid)
            else:
                others.append(p.pid)
        except psutil.NoSuchProcess:
            continue
        except psutil.AccessDenied:
            others.append(p.pid)
    if others:
        kill = shutil.which("kill", path="/usr/bin:/bin") or "/usr/bin/kill"
        _pkexec([kill, "-s", signal.Signals(sig).name[3:], "--", *map(str, others)])
        done += others
    return done


def set_priority(pid: int, started: float, nice: int) -> None:
    if nice not in {n for _, n in PRIORITIES}:
        raise ActionError("Unsupported priority")
    p = _matching(pid, started)
    if p is None:
        raise ActionError("The process has ended")
    try:
        own = p.uids().real == os.getuid()
        if own and nice >= p.nice():
            p.nice(nice)
            return
    except psutil.AccessDenied:
        own = False
    except psutil.NoSuchProcess as exc:
        raise ActionError("The process has ended") from exc
    renice = shutil.which("renice", path="/usr/bin:/bin") or "/usr/bin/renice"
    _pkexec([renice, "-n", str(nice), "-p", str(pid)])


def priority_name(nice: int) -> str:
    return min(PRIORITIES, key=lambda p: abs(p[1] - nice))[0]
