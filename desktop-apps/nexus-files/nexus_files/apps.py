"""Which apps open which files (desktop entries + mimeapps.list), and starting them.

Apps are started with ``gio launch`` (the desktop entry's own Exec line, field codes filled in
by GLib), so nothing is built into a shell command. .desktop files and executables found among
your files are never run by a double-click: they open like any other file, and "Run" needs an
explicit confirmation in the window.
"""

from __future__ import annotations

import configparser
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nexus_files.fsops import FileOpError


@dataclass
class App:
    id: str  # org.kde.kate.desktop
    name: str
    icon: str
    path: str
    mimes: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "icon": self.icon}


def data_dirs() -> list[Path]:
    home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    system = [Path(p) for p in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if p]
    flatpak = [Path.home() / ".local/share/flatpak/exports/share", Path("/var/lib/flatpak/exports/share")]
    seen, out = set(), []
    for d in [home, *flatpak, *system]:
        if str(d) not in seen:
            seen.add(str(d))
            out.append(d)
    return out


def config_dirs() -> list[Path]:
    home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    system = [Path(p) for p in (os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if p]
    return [home, *system]


_cache: dict[str, App] | None = None


def all_apps(refresh: bool = False) -> dict[str, App]:
    """Visible applications by desktop id; earlier data dirs win (your own entries first)."""
    global _cache
    if _cache is not None and not refresh:
        return _cache
    apps: dict[str, App] = {}
    for d in data_dirs():
        base = d / "applications"
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.desktop")):
            app_id = str(path.relative_to(base)).replace("/", "-")
            if app_id in apps:
                continue
            app = _parse(path, app_id)
            apps[app_id] = app if app else App(app_id, "", "", "", ())  # hidden entries mask later ones
    _cache = {k: v for k, v in apps.items() if v.name}
    return _cache


def _parse(path: Path, app_id: str) -> App | None:
    p = configparser.ConfigParser(interpolation=None, strict=False)
    p.optionxform = str  # keep key case
    try:
        p.read(path, encoding="utf-8")
        e = p["Desktop Entry"]
    except (OSError, configparser.Error, KeyError, UnicodeDecodeError):
        return None
    if e.get("Type", "Application") != "Application" or e.get("NoDisplay") == "true" or e.get("Hidden") == "true":
        return None
    if not e.get("Exec"):
        return None
    try_exec = e.get("TryExec", "")
    if try_exec and not _which(try_exec):
        return None
    mimes = tuple(m for m in e.get("MimeType", "").split(";") if m)
    return App(app_id, e.get("Name", app_id), e.get("Icon", "application-x-executable"), str(path), mimes)


def _which(program: str) -> bool:
    if os.path.isabs(program):
        return os.access(program, os.X_OK)
    return any(os.access(os.path.join(p, program), os.X_OK) for p in os.environ.get("PATH", "").split(":") if p)


def _mimeapps() -> tuple[dict[str, list[str]], dict[str, list[str]], dict[str, list[str]]]:
    """(defaults, added, removed) from every mimeapps.list in order of precedence."""
    defaults: dict[str, list[str]] = {}
    added: dict[str, list[str]] = {}
    removed: dict[str, list[str]] = {}
    desktop = (os.environ.get("XDG_CURRENT_DESKTOP") or "KDE").split(":")[0].lower()
    files = []
    for d in config_dirs():
        files += [d / f"{desktop}-mimeapps.list", d / "mimeapps.list"]
    for d in data_dirs():
        files += [d / "applications" / f"{desktop}-mimeapps.list", d / "applications" / "mimeapps.list"]
    for f in files:
        p = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
        p.optionxform = str
        try:
            p.read(f, encoding="utf-8")
        except (OSError, configparser.Error, UnicodeDecodeError):
            continue
        for section, target in (("Default Applications", defaults), ("Added Associations", added),
                                ("Removed Associations", removed)):  # fmt: skip
            if p.has_section(section):
                for mime, value in p.items(section):
                    target.setdefault(mime, [])
                    target[mime] += [v for v in value.split(";") if v and v not in target[mime]]
    return defaults, added, removed


def apps_for(mimes: list[str]) -> list[App]:
    """Apps for a file whose type is mimes[0] (then its parent types), the default first."""
    apps = all_apps()
    defaults, added, removed = _mimeapps()
    ordered: list[str] = []
    for mime in mimes:
        for app_id in defaults.get(mime, []) + added.get(mime, []):
            if app_id in apps and app_id not in ordered and app_id not in removed.get(mime, []):
                ordered.append(app_id)
        for app_id, app in sorted(apps.items(), key=lambda kv: kv[1].name.lower()):
            if mime in app.mimes and app_id not in ordered and app_id not in removed.get(mime, []):
                ordered.append(app_id)
    return [apps[a] for a in ordered]


def default_for(mimes: list[str]) -> App | None:
    found = apps_for(mimes)
    return found[0] if found else None


def set_default(mime: str, app_id: str) -> None:
    """[Default Applications] in ~/.config/mimeapps.list; other lines kept."""
    path = config_dirs()[0] / "mimeapps.list"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    out, section, done = [], "", False
    for line in lines:
        s = line.strip()
        if s.startswith("["):
            if section == "[Default Applications]" and not done:
                out.append(f"{mime}={app_id};")
                done = True
            section = s
        elif section == "[Default Applications]" and s.split("=", 1)[0] == mime:
            if not done:
                out.append(f"{mime}={app_id};")
                done = True
            continue
        out.append(line)
    if not done:
        if section != "[Default Applications]":
            out += ["", "[Default Applications]"] if out else ["[Default Applications]"]
        out.append(f"{mime}={app_id};")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("mimeapps.list.nexus-new")
    tmp.write_text("\n".join(out).lstrip("\n") + "\n", encoding="utf-8")
    os.replace(tmp, path)


def launch(app_id: str, paths: list[str]) -> None:
    app = all_apps().get(app_id)
    if not app:
        raise FileOpError("That app isn't installed any more")
    try:
        subprocess.Popen(
            ["gio", "launch", app.path, *paths],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True, close_fds=True,
        )  # fmt: skip
    except OSError as exc:
        raise FileOpError(f"Couldn't start {app.name}") from exc


def terminal_here(folder: str) -> None:
    for argv in (["konsole", "--workdir", folder], ["x-terminal-emulator"]):
        try:
            subprocess.Popen(
                argv, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )  # fmt: skip
            return
        except OSError:
            continue
    raise FileOpError("No terminal app is installed")


def run_program(path: str) -> None:
    """Run an executable file the user explicitly confirmed (never on double-click)."""
    if not (os.path.isfile(path) and os.access(path, os.X_OK)):
        raise FileOpError("This file can't be run")
    subprocess.Popen(
        [path], cwd=os.path.dirname(path), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, start_new_session=True,
    )  # fmt: skip
