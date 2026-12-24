"""Where updates come from: APT, Flatpak (per user), Snap, firmware (fwupd) and Nexus
Applications. Every function here is unprivileged and read-only; the parsers are pure so they
can be tested without the tools.

An update row ("item") is a plain dict the QML list shows:
    key, kind (apt|flatpak|snap|fwupd|nexus), title, source, origin, old, new, security,
    restart, size (bytes, 0 = unknown), sizeText, atRestart, packages [{name, old, new}], ids
"""

from __future__ import annotations

import contextlib
import json
import re
import shutil
import subprocess
from pathlib import Path

KERNEL_RE = re.compile(
    r"^linux-(image|modules|headers|generic|signed|firmware|tools|hwe|lowlatency|libc-dev|base|objects|buildinfo)"
)
RESTART_RE = re.compile(
    r"^(linux-(image|modules|firmware|generic|signed)|libc6$|libc-bin$|systemd$|systemd-sysv$|libsystemd0$"
    r"|dbus$|dbus-(daemon|bin|system-bus-common)$|intel-microcode$|amd64-microcode$|nvidia-)"
)
NEXUS_RE = re.compile(r"^(nexus|nexusos)[a-z0-9.+-]*$")
FWUPD_ID_RE = re.compile(r"^[0-9a-f]{40}$")
TITLES = {
    "openssl": "OpenSSL",
    "libssl3t64": "OpenSSL library",
    "openssh-server": "OpenSSH server",
    "openssh-client": "OpenSSH client",
    "sudo": "sudo",
    "sudo-rs": "sudo",
    "firefox": "Firefox",
    "thunderbird": "Thunderbird",
    "libreoffice-core": "LibreOffice",
}
ENV = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LC_ALL": "C.UTF-8"}


def human_size(n: float | int | None) -> str:
    if not n:
        return ""
    value = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1000 or unit == "GB":
            return f"{value:.0f} {unit}" if unit in ("B", "KB") or value >= 100 else f"{value:.1f} {unit}"
        value /= 1000
    return ""


def _run(argv: list[str], timeout: float = 60) -> subprocess.CompletedProcess | None:
    exe = shutil.which(argv[0])
    if not exe:
        return None
    try:
        return subprocess.run(  # fixed argv, never a shell
            [exe, *argv[1:]], capture_output=True, text=True, timeout=timeout, env=ENV, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def item(kind: str, key: str, title: str, **fields) -> dict:
    out = {
        "key": key,
        "kind": kind,
        "title": title,
        "source": "",
        "origin": "",
        "old": "",
        "new": "",
        "security": False,
        "restart": False,
        "size": 0,
        "sizeText": "",
        "atRestart": False,
        "packages": [],
        "ids": [],
    }
    out.update(fields)
    out["sizeText"] = out["sizeText"] or human_size(out["size"])
    return out


# ------------------------------------------------------------------ APT
def suite(origin: str | None) -> str:
    """ "Ubuntu:26.04/resolute-security [amd64]" → "resolute-security"."""
    if not origin:
        return ""
    text = origin.split("[")[0].strip()
    return text.split("/", 1)[1].strip() if "/" in text else text


def pretty(name: str) -> str:
    if name in TITLES:
        return TITLES[name]
    if NEXUS_RE.match(name):
        return " ".join(w.capitalize() if w not in ("os",) else "OS" for w in name.split("-")).replace(
            "Nexusos", "NexusOS"
        )
    return name


def parse_apt_meta(text: str) -> dict[str, dict]:
    """``apt-cache show --no-all-versions`` → {package: {"size": bytes, "source": source package}}."""
    meta: dict[str, dict] = {}
    name = ""
    for line in text.splitlines():
        if line.startswith("Package: "):
            name = line[9:].strip()
            meta.setdefault(name, {"size": 0, "source": name})
        elif not name:
            continue
        elif line.startswith("Size: "):
            with contextlib.suppress(ValueError):
                meta[name]["size"] = meta[name]["size"] or int(line[6:].strip())
        elif line.startswith("Source: "):
            meta[name]["source"] = line[8:].split()[0] if line[8:].split() else name
    return meta


def apt_meta(names: list[str]) -> dict[str, dict]:
    if not names:
        return {}
    result = _run(["apt-cache", "show", "--no-all-versions", "--", *names], timeout=60)
    return parse_apt_meta(result.stdout) if result and result.returncode == 0 else {}


MAX_SECURITY_ROWS = 8  # more security fixes than this show as one "N security updates" row


def apt_rows(upgradable: list, meta: dict[str, dict]) -> list[dict]:
    """Group APT upgrades the way people think about them: the kernel as one row, each NexusOS
    app and each security fix (per source package: binutils with binutils-common…) as a row,
    and everything else as "N other system packages"."""

    def pkg(u) -> dict:
        return {"name": u.name, "old": u.current_version or "", "new": u.candidate_version}

    def size(group) -> int:
        return sum((meta.get(u.name) or {}).get("size", 0) for u in group)

    def source(u) -> str:
        return (meta.get(u.name) or {}).get("source", u.name)

    def group_row(key: str, title: str, group: list, **fields) -> dict:
        names = [u.name for u in group]
        main = fields.pop("main", group[0])
        base = {
            "source": "APT",
            "origin": suite(main.origin),
            "old": main.current_version or "",
            "new": main.candidate_version,
            "security": any(u.security for u in group),
            "restart": any(RESTART_RE.match(n) for n in names),
            "size": size(group),
            "packages": [pkg(u) for u in group],
            "ids": names,
        }
        return item("apt", key, title, **{**base, **fields})

    def summary(group) -> str:
        names = [u.name for u in group]
        return ", ".join(names[:4]) + (", …" if len(names) > 4 else "")

    kernel = [u for u in upgradable if KERNEL_RE.match(u.name)]
    rest = [u for u in upgradable if not KERNEL_RE.match(u.name)]
    rows: list[dict] = []
    if kernel:
        main = next((u for u in kernel if u.name.startswith("linux-image")), kernel[0])
        rows.append(group_row("apt:kernel", "Linux kernel", kernel, main=main, restart=True))
    nexus = [u for u in rest if NEXUS_RE.match(u.name)]
    security = [u for u in rest if u.security and u not in nexus]
    by_source: dict[str, list] = {}
    for u in security:
        by_source.setdefault(source(u), []).append(u)
    if len(by_source) > MAX_SECURITY_ROWS:
        rows.append(
            group_row(
                "apt:security",
                f"{len(security)} security updates",
                security,
                summary=summary(security),
                old="",
                new="",
            )
        )
    else:
        for src, group in sorted(by_source.items()):
            main = next((u for u in group if u.name == src), group[0])
            rows.append(group_row(f"apt:src:{src}", pretty(src), group, main=main))
    for u in sorted(nexus, key=lambda u: u.name):
        rows.append(group_row(f"apt:pkg:{u.name}", pretty(u.name), [u], source="NexusOS repository"))
    others = [u for u in rest if u not in nexus and u not in security]
    if others:
        rows.append(
            group_row(
                "apt:other",
                f"{len(others)} other system package{'s' if len(others) != 1 else ''}",
                others,
                summary=summary(others),
                old="",
                new="",
            )
        )
    return rows


def apt_items() -> list[dict]:
    from nexus_core import packages

    upgradable = packages.simulate_upgrade()
    return apt_rows(upgradable, apt_meta([u.name for u in upgradable]))


def parse_changelog(text: str, limit: int = 40) -> str:
    """The newest entry of a Debian changelog (what this update changes)."""
    out: list[str] = []
    for line in text.splitlines():
        if out and line.startswith(" -- "):
            break
        if not out and not line.strip():
            continue
        out.append(line.rstrip())
        if len(out) >= limit:
            out.append("  …")
            break
    return "\n".join(out).strip()


def apt_changelog(name: str) -> str:
    from nexus_core import validation

    validation.package_name(name)
    result = _run(["apt-get", "changelog", "--", name], timeout=40)
    if not result or result.returncode != 0:
        return ""
    return parse_changelog(result.stdout)


def apt_lists_age_hours() -> float | None:
    from nexus_core import packages

    return packages.apt_lists_age_hours()


# ------------------------------------------------------------------ Flatpak (per user)
def parse_flatpak_columns(text: str, columns: int) -> list[list[str]]:
    rows = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) >= columns and parts[0].strip():
            rows.append([p.strip() for p in parts[:columns]])
    return rows


def flatpak_rows(updates: list[list[str]], installed: dict[str, str]) -> list[dict]:
    """*updates*: [application, name, version, download-size, ref]; *installed*: {application: version}."""
    out = []
    for app_id, name, version, size_text, ref in updates:
        if not ref.startswith("app/"):
            continue  # runtimes update together with their apps
        out.append(
            item(
                "flatpak",
                f"flatpak:{ref}",
                name or app_id,
                source="Flatpak",
                origin="Flathub",
                old=installed.get(app_id, ""),
                new=version,
                sizeText=size_text,
                ids=[ref],
                packages=[{"name": app_id, "old": installed.get(app_id, ""), "new": version}],
            )
        )
    return out


def flatpak_items() -> list[dict]:
    updates = _run(
        ["flatpak", "remote-ls", "--user", "--updates", "--columns=application,name,version,download-size,ref"]
    )
    if not updates or updates.returncode != 0:
        return []
    listed = _run(["flatpak", "list", "--user", "--app", "--columns=application,version"])
    installed = {}
    if listed and listed.returncode == 0:
        installed = {r[0]: r[1] for r in parse_flatpak_columns(listed.stdout, 2)}
    return flatpak_rows(parse_flatpak_columns(updates.stdout, 5), installed)


# ------------------------------------------------------------------ Snap
def snap_rows(refreshable: list[dict], installed: dict[str, str]) -> list[dict]:
    out = []
    for s in refreshable:
        name = s.get("name", "")
        if not name:
            continue
        out.append(
            item(
                "snap",
                f"snap:{name}",
                s.get("title") or name,
                source="Snap",
                origin="Snap Store",
                old=installed.get(name, ""),
                new=s.get("version", ""),
                size=int(s.get("download-size") or 0),
                ids=[name],
                packages=[{"name": name, "old": installed.get(name, ""), "new": s.get("version", "")}],
            )
        )
    return out


def snap_items(sock: Path | None = None) -> list[dict]:
    try:
        from nexus_software import snap
    except ImportError:
        return []
    if not snap.available(sock):
        return []
    try:
        refresh = snap.request("GET", "/v2/find?select=refresh", sock=sock).get("result") or []
        installed = {
            s["name"]: s.get("version", "") for s in snap.request("GET", "/v2/snaps", sock=sock).get("result") or []
        }
    except snap.SnapError:
        return []
    return snap_rows(refresh, installed)


# ------------------------------------------------------------------ firmware (fwupd)
_TAG_RE = re.compile(r"<[^>]+>")


def strip_markup(text: str) -> str:
    text = re.sub(r"</p>|<br\s*/?>|</li>", "\n", text or "")
    text = re.sub(r"<li>", "• ", text)
    return "\n".join(line.strip() for line in _TAG_RE.sub("", text).splitlines() if line.strip())


def fwupd_rows(data: dict) -> list[dict]:
    out = []
    for dev in data.get("Devices") or []:
        releases = dev.get("Releases") or []
        dev_id = str(dev.get("DeviceId", ""))
        if not releases or not FWUPD_ID_RE.match(dev_id):
            continue
        rel = releases[0]
        flags = set(dev.get("Flags") or []) | set(rel.get("Flags") or [])
        needs_reboot = "needs-reboot" in flags or "needs-shutdown" in flags
        out.append(
            item(
                "fwupd",
                f"fwupd:{dev_id}",
                dev.get("Name") or "Firmware",
                source="Firmware",
                origin="LVFS",
                old=str(dev.get("Version", "")),
                new=str(rel.get("Version", "")),
                size=int(rel.get("Size") or 0),
                security="is-security" in flags or str(rel.get("Urgency", "")).lower() in ("high", "critical"),
                restart=needs_reboot,
                atRestart=needs_reboot,
                ids=[dev_id],
                changelog=strip_markup(rel.get("Description", "")) or rel.get("Summary", ""),
            )
        )
    return out


def fwupd_items() -> list[dict]:
    result = _run(["fwupdmgr", "get-updates", "--json"], timeout=60)
    if not result or result.returncode not in (0, 2) or not result.stdout.strip().startswith("{"):
        return []
    try:
        return fwupd_rows(json.loads(result.stdout))
    except ValueError:
        return []


# ------------------------------------------------------------------ Nexus Applications
def nexus_rows(registry: dict, installed: dict[str, str]) -> list[dict]:
    """*registry*: {id: AppDefinition}; *installed*: {id: installed version}."""
    out = []
    for app_id, version in sorted(installed.items()):
        app = registry.get(app_id)
        if app is None or not getattr(app, "version", "") or not version or app.version == version:
            continue
        out.append(
            item(
                "nexus",
                f"nexus:{app_id}",
                app.name,
                source="Nexus Applications",
                origin="Docker image",
                old=version,
                new=app.version,
                ids=[app_id],
                sizeText="",
                packages=[{"name": app_id, "old": version, "new": app.version}],
            )
        )
    return out


def nexus_items() -> list[dict]:
    try:
        from nexus_core.apps import lifecycle
        from nexus_core.apps.registry import load_registry
    except ImportError:
        return []
    installed: dict[str, str] = {}
    for app_id in lifecycle.installed_ids():
        try:
            installed[app_id] = json.loads((lifecycle.app_dir(app_id) / "nexus-app.json").read_text()).get(
                "version", ""
            )
        except (OSError, ValueError):
            continue
    if not installed:
        return []
    try:
        registry = load_registry(deployed=False)
    except Exception:  # a broken registry file must not hide the other updates
        return []
    return nexus_rows(registry, installed)
