"""Processes grouped the way people think of them: apps, background processes, system processes.

An *app* is whatever the desktop started from a ``.desktop`` file. systemd puts each one in its
own unit (``app-[<launcher>-]<desktop id>[@<random>].service`` or ``…-<random>.scope``, see
systemd's "Desktop Environment Integration"), so the cgroup names the app. Where that's missing
(a container, an app started from a terminal) the command is matched against the desktop
entries' ``Exec``. Child processes join their parent's app, as Windows shows a terminal's shell
under the terminal.

Everything else the user runs is a *background process* (grouped by systemd unit where it has
one); processes of other users and system services are *system processes*. Kernel threads are
left out.
"""

from __future__ import annotations

import configparser
import contextlib
import os
import re
import shlex
import time
from dataclasses import dataclass, field
from pathlib import Path

import psutil

INTERPRETERS = re.compile(r"^(python[0-9.]*|perl|ruby|node|nodejs|java|sh|bash|dash|zsh|gjs|mono|wine|wine64)$")
SHELLS = {"sh", "bash", "dash", "zsh", "fish", "sudo", "env", "flatpak-spawn", "bwrap"}
LAUNCHERS = ("gnome-", "kde-", "flatpak-", "snap-", "dbus-", "xdg-", "plasma-", "nexus-")
APP_UNIT = re.compile(r"^app-(?P<body>.+?)\.(?P<kind>service|scope)$")
SECTIONS = ("apps", "background", "system")
SECTION_TITLE = {"apps": "Apps", "background": "Background processes", "system": "System processes"}


# ------------------------------------------------------------------ desktop entries
@dataclass(frozen=True)
class DesktopApp:
    id: str  # without .desktop
    name: str
    icon: str
    exec_names: tuple[str, ...]


def _data_dirs() -> list[Path]:
    home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return [home, *(Path(d) for d in dirs.split(":") if d)]


def _exec_names(exec_line: str) -> tuple[str, ...]:
    """Program names an Exec= line starts: ``env A=1 flatpak run org.x`` → ('flatpak', 'org.x')."""
    try:
        argv = shlex.split(exec_line)
    except ValueError:
        argv = exec_line.split()
    argv = [a for a in argv if not a.startswith("%") and "=" not in a.split("/")[-1]]
    names: list[str] = []
    for a in argv[:3]:
        base = os.path.basename(a)
        if base in ("env",) or a.startswith("-"):
            continue
        names.append(base)
        if not INTERPRETERS.match(base) and base not in ("flatpak", "snap"):
            break
    return tuple(names)


_desktop_cache: dict[str, DesktopApp] | None = None
_desktop_stamp = 0.0


def desktop_apps(refresh: bool = False) -> dict[str, DesktopApp]:
    """Desktop entries by id (the first data dir wins, as in the XDG spec); cached for a minute."""
    global _desktop_cache, _desktop_stamp
    if _desktop_cache is not None and not refresh and time.monotonic() - _desktop_stamp < 60:
        return _desktop_cache
    found: dict[str, DesktopApp] = {}
    for d in _data_dirs():
        apps_dir = d / "applications"
        if not apps_dir.is_dir():
            continue
        for path in sorted(apps_dir.rglob("*.desktop")):
            app_id = str(path.relative_to(apps_dir))[: -len(".desktop")].replace("/", "-")
            if app_id in found:
                continue
            cp = configparser.RawConfigParser(strict=False, interpolation=None)
            cp.optionxform = str  # type: ignore[assignment,method-assign]
            try:
                cp.read(path, encoding="utf-8")
                sec = cp["Desktop Entry"]
            except (configparser.Error, KeyError, UnicodeDecodeError, OSError):
                continue
            if sec.get("Type", "Application") != "Application":
                continue
            found[app_id] = DesktopApp(
                app_id, sec.get("Name", app_id), sec.get("Icon", ""), _exec_names(sec.get("Exec", ""))
            )
    _desktop_cache, _desktop_stamp = found, time.monotonic()
    return found


def _unescape(unit: str) -> str:
    return re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), unit)


def app_id_from_unit(unit: str, known: dict[str, DesktopApp]) -> str:
    """Desktop id from a systemd app unit name, '' when the unit isn't an app's."""
    m = APP_UNIT.match(unit)
    if not m:
        return ""
    body = _unescape(m.group("body"))
    # "<id>@<random>.service" or "<id>-<random>.scope"
    body = body.split("@", 1)[0] if m.group("kind") == "service" else re.sub(r"-[0-9a-fA-F]+$", "", body)
    candidates = [body]
    rest = body
    for _ in range(2):  # "[<launcher>-]<id>": try dropping a launcher prefix or two
        for prefix in LAUNCHERS:
            if rest.startswith(prefix):
                rest = rest[len(prefix) :]
                candidates.append(rest)
                break
    for c in candidates:
        if c in known:
            return c
        for k in known:  # desktop ids are case-sensitive, but launchers sometimes lower-case them
            if k.lower() == c.lower():
                return k
    return ""


def unit_of(cgroup_path: str) -> str:
    """The innermost systemd unit (service or scope) of a cgroup path."""
    for part in reversed(cgroup_path.strip("/").split("/")):
        if part.endswith((".service", ".scope")):
            return part
    return ""


def read_cgroup(pid: int) -> str:
    try:
        text = Path(f"/proc/{pid}/cgroup").read_text()
    except OSError:
        return ""
    for line in text.splitlines():
        if line.startswith("0::"):
            return line[3:]
    return text.splitlines()[0].split(":", 2)[-1] if text else ""


def command_names(cmdline: list[str], name: str) -> list[str]:
    """Names to match against desktop entries: the program, and the script an interpreter runs."""
    out = []
    if cmdline:
        first = os.path.basename(cmdline[0])
        out.append(first)
        if INTERPRETERS.match(first):
            for a in cmdline[1:3]:
                if not a.startswith("-"):
                    out.append(os.path.basename(a))
                    break
    if name and name not in out:
        out.append(name)
    return out


# ------------------------------------------------------------------ sampling
@dataclass
class Proc:
    pid: int
    ppid: int
    name: str
    user: str
    uid: int
    cmdline: list[str]
    exe: str
    status: str
    nice: int
    threads: int
    started: float
    cgroup: str
    cpu: float = 0.0  # percent of the whole machine (0-100)
    memory: int = 0  # private memory in bytes (resident minus shared)
    disk: float = 0.0  # bytes per second read + written
    disk_total: int = 0  # bytes read + written since the process started (own processes only)
    cpu_time: float = 0.0  # seconds
    app: str = ""  # desktop id
    section: str = ""
    group: str = ""
    children: list[int] = field(default_factory=list)


class Sampler:
    """Keeps psutil Process objects between samples so CPU and disk rates can be computed."""

    def __init__(self) -> None:
        self._procs: dict[tuple[int, float], psutil.Process] = {}
        self._io: dict[tuple[int, float], tuple[int, float]] = {}
        self.cpus = psutil.cpu_count() or 1
        self.uid = os.getuid()

    def sample(self) -> dict[int, Proc]:
        out: dict[int, Proc] = {}
        alive: set[tuple[int, float]] = set()
        now = time.monotonic()
        attrs = ["pid", "ppid", "name", "username", "uids", "cmdline", "exe", "status", "nice", "num_threads",
                 "create_time", "memory_info", "cpu_times"]  # fmt: skip
        for p in psutil.process_iter(attrs, ad_value=None):
            info = p.info
            if info["create_time"] is None:
                continue
            key = (info["pid"], info["create_time"])
            if info["pid"] == 2 or info["ppid"] == 2:
                continue  # kernel threads (children of kthreadd)
            proc = self._procs.setdefault(key, p)
            alive.add(key)
            try:
                cpu = proc.cpu_percent(None) / self.cpus
            except (psutil.Error, OSError):
                cpu = 0.0
            mem = info["memory_info"]
            private = max(0, mem.rss - getattr(mem, "shared", 0)) if mem else 0
            disk_rate, disk_total = 0.0, 0
            if info["uids"] and info["uids"].real == self.uid:
                with contextlib.suppress(psutil.Error, OSError, AttributeError):
                    io = proc.io_counters()
                    disk_total = io.read_bytes + io.write_bytes
                    last = self._io.get(key)
                    if last and now > last[1]:
                        disk_rate = max(0.0, (disk_total - last[0]) / (now - last[1]))
                    self._io[key] = (disk_total, now)
            times = info["cpu_times"]
            out[info["pid"]] = Proc(
                pid=info["pid"], ppid=info["ppid"] or 0, name=info["name"] or str(info["pid"]),
                user=info["username"] or "", uid=info["uids"].real if info["uids"] else -1,
                cmdline=info["cmdline"] or [], exe=info["exe"] or "", status=info["status"] or "",
                nice=info["nice"] if info["nice"] is not None else 0, threads=info["num_threads"] or 0,
                started=info["create_time"], cgroup=read_cgroup(info["pid"]), cpu=min(cpu, 100.0),
                memory=private, disk=disk_rate, disk_total=disk_total,
                cpu_time=(times.user + times.system) if times else 0.0,
            )  # fmt: skip
        for key in list(self._procs):
            if key not in alive:
                self._procs.pop(key, None)
                self._io.pop(key, None)
        return out


def classify(procs: dict[int, Proc], my_uid: int, known: dict[str, DesktopApp] | None = None) -> None:
    """Fill in app, section, group and children for every process."""
    known = desktop_apps() if known is None else known
    by_exec: dict[str, str] = {}
    for app in known.values():
        for n in app.exec_names:
            if n not in SHELLS and not INTERPRETERS.match(n):
                by_exec.setdefault(n, app.id)
    for p in procs.values():
        if p.ppid in procs:
            procs[p.ppid].children.append(p.pid)
    own_app: dict[int, str] = {}
    for p in procs.values():
        unit = unit_of(p.cgroup)
        app = app_id_from_unit(unit, known) if unit else ""
        if not app and p.uid == my_uid:
            for n in command_names(p.cmdline, p.name):
                if n in by_exec:
                    app = by_exec[n]
                    break
        own_app[p.pid] = app

    def inherited(pid: int) -> str:
        seen = set()
        while pid in procs and pid not in seen:
            seen.add(pid)
            if own_app.get(pid):
                return own_app[pid]
            pid = procs[pid].ppid
        return ""

    for p in procs.values():
        if p.uid != my_uid:
            p.section = "system"
            unit = unit_of(p.cgroup)
            p.group = (
                "unit:" + unit
                if unit and unit not in ("init.scope",) and not unit.startswith("session-")
                else f"pid:{p.pid}"
            )
            continue
        app = own_app[p.pid] or (inherited(p.ppid) if p.ppid in procs and procs[p.ppid].uid == my_uid else "")
        if app:
            p.app, p.section, p.group = app, "apps", "app:" + app
            continue
        p.section = "background"
        unit = unit_of(p.cgroup)
        generic = not unit or unit.startswith(("session-", "user@", "init.")) or unit.endswith(".scope")
        p.group = f"pid:{p.pid}" if generic else "unit:" + unit


# ------------------------------------------------------------------ rows for the view
SORT_KEYS = ("name", "cpu", "memory", "disk", "status", "pid")


def _status_text(statuses: list[str]) -> str:
    if statuses and all(s == psutil.STATUS_STOPPED for s in statuses):
        return "Suspended"
    if statuses and all(s == psutil.STATUS_ZOMBIE for s in statuses):
        return "Not responding"
    return ""


def group_rows(procs: dict[int, Proc], known: dict[str, DesktopApp], expanded: set[str], sort: str = "name",
               descending: bool = False, query: str = "") -> list[dict]:  # fmt: skip
    """Section headers, groups and (for expanded groups) their processes, ready for the list view."""
    q = query.strip().lower()
    groups: dict[str, list[Proc]] = {}
    for p in procs.values():
        if p.group:
            groups.setdefault(p.group, []).append(p)

    def group_name(key: str, members: list[Proc]) -> str:
        if key.startswith("app:"):
            app = known.get(key[4:])
            return app.name if app else key[4:]
        root = min(members, key=lambda m: (m.started, m.pid))
        return root.name

    rows_by_section: dict[str, list[dict]] = {s: [] for s in SECTIONS}
    for key, members in groups.items():
        section = members[0].section
        name = group_name(key, members)
        if q and q not in name.lower() and not any(q in m.name.lower() or q == str(m.pid) for m in members):
            continue
        app = known.get(key[4:]) if key.startswith("app:") else None
        root = min(members, key=lambda m: (m.started, m.pid))
        row = {
            "kind": "group", "key": key, "section": section, "name": name, "icon": app.icon if app else "",
            "count": len(members), "cpu": sum(m.cpu for m in members), "memory": sum(m.memory for m in members),
            "disk": sum(m.disk for m in members), "status": _status_text([m.status for m in members]),
            "pid": root.pid, "pids": [m.pid for m in members], "user": root.user, "exe": root.exe,
            "expanded": key in expanded, "depth": 0, "nice": root.nice,
            "command": " ".join(root.cmdline) or root.name, "own": all(m.uid == root.uid for m in members),
            "iconLabel": name,
        }  # fmt: skip
        rows_by_section[section].append(row)

    def sort_value(r: dict):
        if sort == "name":
            return r["name"].lower()
        if sort == "status":
            return r["status"]
        return r.get(sort, 0)

    out: list[dict] = []
    for section in SECTIONS:
        items = rows_by_section[section]
        if not items:
            continue
        items.sort(key=lambda r: (r["name"].lower(), r["pid"]))
        items.sort(key=sort_value, reverse=descending)
        out.append({"kind": "header", "key": "section:" + section, "section": section,
                    "name": f"{SECTION_TITLE[section]} ({len(items)})", "count": len(items)})  # fmt: skip
        for r in items:
            out.append(r)
            if r["expanded"] and r["count"] > 1:
                members = sorted(groups[r["key"]], key=lambda m: (m.started, m.pid))
                for m in members:
                    out.append({
                        "kind": "process", "key": f"proc:{m.pid}:{m.started}", "section": section, "name": m.name,
                        "icon": r["icon"], "count": 1, "cpu": m.cpu, "memory": m.memory, "disk": m.disk,
                        "status": _status_text([m.status]), "pid": m.pid, "pids": [m.pid], "user": m.user,
                        "exe": m.exe, "expanded": False, "depth": 1, "nice": m.nice,
                        "command": " ".join(m.cmdline) or m.name, "own": True, "iconLabel": r["name"],
                    })  # fmt: skip
    return out


def descendants(procs: dict[int, Proc], pid: int) -> list[int]:
    """*pid* and every process below it, children first (so a parent can't respawn them)."""
    out: list[int] = []
    stack = [pid]
    seen = set()
    while stack:
        cur = stack.pop()
        if cur in seen or cur not in procs:
            continue
        seen.add(cur)
        out.append(cur)
        stack.extend(procs[cur].children)
    return list(reversed(out))
