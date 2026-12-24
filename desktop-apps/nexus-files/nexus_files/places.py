"""The navigation pane: Quick access, recent files, drives, network locations and phones.

Drives come from ``lsblk``; mounting and ejecting go through UDisks (``udisksctl``), which asks
polkit (removable drives need no password for the signed-in user). Network shares (SMB, SFTP,
WebDAV, FTP) and phones (MTP) are mounted with GIO/GVfs, which makes them ordinary folders under
``/run/user/UID/gvfs``; a share's password is typed into ``gio mount``'s own prompt (a pty), never
put on a command line, and isn't stored by Files.
"""

from __future__ import annotations

import calendar
import json
import os
import pty
import re
import select
import shutil
import signal
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from nexus_files.fsops import FileOpError

XDG_KEYS = ("DESKTOP", "DOCUMENTS", "DOWNLOAD", "PICTURES", "MUSIC", "VIDEOS", "TEMPLATES", "PUBLICSHARE")
XDG_ICONS = {"DESKTOP": "user-desktop", "DOCUMENTS": "folder-documents", "DOWNLOAD": "folder-download",
             "PICTURES": "folder-pictures", "MUSIC": "folder-music", "VIDEOS": "folder-videos",
             "TEMPLATES": "folder-templates", "PUBLICSHARE": "folder-publicshare"}  # fmt: skip
XDG_NAMES = {"DESKTOP": "Desktop", "DOCUMENTS": "Documents", "DOWNLOAD": "Downloads", "PICTURES": "Pictures",
             "MUSIC": "Music", "VIDEOS": "Videos", "TEMPLATES": "Templates", "PUBLICSHARE": "Public"}  # fmt: skip
NETWORK_SCHEMES = ("smb", "sftp", "ftp", "ftps", "dav", "davs", "nfs", "afp")


def _run(argv: list[str], timeout: float = 20, stdin: str | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "LC_ALL": "C"}
    try:
        return subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout, env=env, check=False)
    except FileNotFoundError:
        return subprocess.CompletedProcess(argv, 127, "", f"{argv[0]} is not installed")
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 124, "", "timed out")


# ------------------------------------------------------------------ settings (pins, saved network places)
def config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "nexus-files"


def load_settings() -> dict[str, Any]:
    try:
        data = json.loads((config_dir() / "settings.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(data: dict[str, Any]) -> None:
    d = config_dir()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "settings.json.new"
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, d / "settings.json")


# ------------------------------------------------------------------ home folders
def user_dirs(home: Path | None = None) -> dict[str, str]:
    """XDG user folders (Desktop, Documents, ...) that exist, from user-dirs.dirs."""
    home = home or Path.home()
    conf = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "user-dirs.dirs"
    out = {}
    try:
        text = conf.read_text(encoding="utf-8")
    except OSError:
        text = ""
    for key in XDG_KEYS:
        m = re.search(rf'^XDG_{key}_DIR="([^"]*)"', text, re.M)
        value = m.group(1).replace("$HOME", str(home)) if m else str(home / XDG_NAMES[key])
        if value.rstrip("/") != str(home) and os.path.isdir(value):
            out[key] = value
    return out


def quick_access(settings: dict[str, Any]) -> list[dict[str, Any]]:
    dirs = user_dirs()
    if "pinned" in settings:
        pinned = [p for p in settings["pinned"] if isinstance(p, str)]
    else:
        pinned = [dirs[k] for k in ("DESKTOP", "DOWNLOAD", "DOCUMENTS", "PICTURES", "MUSIC", "VIDEOS") if k in dirs]
    by_path = {v: k for k, v in dirs.items()}
    out = []
    for p in pinned:
        key = by_path.get(p)
        out.append({
            "name": XDG_NAMES[key] if key else os.path.basename(p.rstrip("/")) or p,
            "path": p,
            "icon": XDG_ICONS[key] if key else "folder",
            "missing": not os.path.isdir(p),
        })  # fmt: skip
    return out


def pin(settings: dict[str, Any], path: str, on: bool) -> dict[str, Any]:
    current = [p["path"] for p in quick_access(settings)]
    if on and path not in current:
        current.append(path)
    if not on:
        current = [p for p in current if p != path]
    return {**settings, "pinned": current}


def recent(limit: int = 30) -> list[dict[str, Any]]:
    """Recently used local files that still exist (recently-used.xbel, newest first)."""
    xbel = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "recently-used.xbel"
    items: dict[str, float] = {}
    try:
        root = ET.parse(xbel).getroot()  # noqa: S314 — the user's own file
    except (OSError, ET.ParseError):
        root = None
    if root is not None:
        for b in root.iter("bookmark"):
            href = b.get("href", "")
            if not href.startswith("file://"):
                continue
            path = unquote(urlparse(href).path)
            stamp = b.get("visited") or b.get("modified") or ""
            try:
                t = calendar.timegm(time.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S"))
            except ValueError:
                t = 0
            if os.path.isfile(path):
                items[path] = max(items.get(path, 0), t)
    return [{"path": p, "time": t} for p, t in sorted(items.items(), key=lambda kv: -kv[1])[:limit]]


# ------------------------------------------------------------------ drives
def _human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1000
    return ""


def drives() -> list[dict[str, Any]]:
    """Partitions with a file system: mounted ones with space used, removable ones to mount or eject."""
    proc = _run(
        [
            "lsblk",
            "-J",
            "-b",
            "-o",
            "NAME,PATH,LABEL,SIZE,FSTYPE,MOUNTPOINTS,RM,HOTPLUG,TYPE,FSUSED,FSSIZE,PKNAME,MODEL",
        ]
    )
    if proc.returncode != 0:
        return _mounts_only()
    try:
        tree = json.loads(proc.stdout).get("blockdevices", [])
    except ValueError:
        return _mounts_only()
    out: list[dict[str, Any]] = []

    def walk(dev: dict[str, Any], disk: dict[str, Any]) -> None:
        if dev.get("type") in ("loop", "rom") and not dev.get("fstype"):
            return
        mounts = [m for m in (dev.get("mountpoints") or []) if m]
        fstype = dev.get("fstype") or ""
        if fstype and fstype not in ("swap", "LVM2_member", "crypto_LUKS") and dev.get("type") != "loop":
            mount = next((m for m in mounts if not m.startswith(("/boot", "/snap", "/var/snap", "[SWAP]"))), "")
            if mounts and not mount:
                pass  # only /boot/efi or snaps: not shown
            else:
                removable = bool(disk.get("rm") or disk.get("hotplug") or dev.get("rm") or dev.get("hotplug"))
                if mount or removable or fstype in ("ntfs", "ntfs3", "exfat", "vfat", "ext4", "btrfs", "xfs"):
                    size = int(dev.get("fssize") or dev.get("size") or 0)
                    used = int(dev.get("fsused") or 0)
                    name = dev.get("label") or (
                        "System drive" if mount == "/" else (disk.get("model") or "").strip() or _human(size) + " drive"
                    )
                    out.append({
                        "name": name, "device": dev.get("path", ""), "disk": disk.get("path", ""),
                        "mount": mount, "fstype": fstype, "size": size, "used": used,
                        "removable": removable, "system": mount == "/",
                        "icon": "usb" if removable else "drive",
                        "detail": (f"{_human(size - used)} free of {_human(size)}" if mount and size else _human(size)),
                    })  # fmt: skip
        for child in dev.get("children") or []:
            walk(child, disk)

    for disk in tree:
        walk(disk, disk)
    if not any(d["system"] for d in out):  # no udev data (containers) or an unusual root: still show it
        out += _mounts_only()
    out.sort(key=lambda d: (not d["system"], d["removable"], d["name"].lower()))
    return out


def _mounts_only() -> list[dict[str, Any]]:
    st = shutil.disk_usage("/")
    return [{"name": "System drive", "device": "", "disk": "", "mount": "/", "fstype": "", "size": st.total,
             "used": st.total - st.free, "removable": False, "system": True, "icon": "drive",
             "detail": f"{_human(st.free)} free of {_human(st.total)}"}]  # fmt: skip


def _device_ok(device: str) -> str:
    if not re.fullmatch(r"/dev/[A-Za-z0-9/_.-]{1,64}", device or ""):
        raise FileOpError("unknown drive")
    return device


def mount_drive(device: str) -> str:
    proc = _run(["udisksctl", "mount", "--no-user-interaction", "-b", _device_ok(device)], timeout=60)
    if proc.returncode != 0 and "NotAuthorized" in proc.stderr:
        proc = _run(["udisksctl", "mount", "-b", device], timeout=120)  # lets polkit ask
    m = re.search(r" at (.+?)\.?$", proc.stdout.strip())
    if proc.returncode != 0 or not m:
        raise FileOpError("Couldn't open the drive: " + (proc.stderr.strip().splitlines() or ["error"])[-1])
    return m.group(1)


def unmount_drive(device: str, power_off_disk: str = "") -> None:
    proc = _run(["udisksctl", "unmount", "-b", _device_ok(device)], timeout=60)
    if proc.returncode != 0:
        if "target is busy" in proc.stderr or "busy" in proc.stderr.lower():
            raise FileOpError("The drive is in use. Close the files and windows using it, then try again.")
        raise FileOpError("Couldn't eject: " + (proc.stderr.strip().splitlines() or ["error"])[-1])
    if power_off_disk:
        _run(["udisksctl", "power-off", "-b", _device_ok(power_off_disk)], timeout=60)


# ------------------------------------------------------------------ network locations and phones (GVfs)
def validate_uri(uri: str) -> str:
    uri = uri.strip()
    if uri.startswith("\\\\"):  # \\server\share (Windows style)
        uri = "smb://" + uri[2:].replace("\\", "/")
    parsed = urlparse(uri)
    if parsed.scheme not in NETWORK_SCHEMES or not parsed.hostname:
        raise FileOpError("Enter an address like smb://server/share or sftp://user@host/folder")
    if any(c in uri for c in "\n\r\0 ") and "%20" not in uri:
        uri = uri.replace(" ", "%20")
    return uri


def gvfs_mounts() -> list[dict[str, Any]]:
    """Mounted network places and phones as {name, uri, path, kind}."""
    proc = _run(["gio", "mount", "-l", "-i"], timeout=10)
    out = []
    for line in proc.stdout.splitlines():
        m = re.match(r"^\s*Mount\(\d+\):\s*(.+?)\s*->\s*(\S+)\s*$", line)
        if not m:
            continue
        name, uri = m.group(1), m.group(2)
        scheme = urlparse(uri).scheme
        if scheme not in (*NETWORK_SCHEMES, "mtp", "gphoto2", "afc"):
            continue
        out.append(
            {
                "name": name,
                "uri": uri,
                "path": local_path(uri),
                "kind": "phone" if scheme in ("mtp", "gphoto2", "afc") else "network",
            }
        )
    return out


def phones() -> list[dict[str, Any]]:
    """Phones and cameras plugged in by USB (mounted or not)."""
    proc = _run(["gio", "mount", "-l", "-i"], timeout=10)
    found: dict[str, dict[str, Any]] = {}
    name = ""
    for line in proc.stdout.splitlines():
        v = re.match(r"^\s*Volume\(\d+\):\s*(.+)$", line)
        if v:
            name = v.group(1).strip()
        root = re.search(r"activation_root=((?:mtp|gphoto2|afc)://\S+)", line)
        if root and name:
            found[root.group(1)] = {"name": name, "uri": root.group(1), "path": "", "kind": "phone"}
    for m in gvfs_mounts():
        if m["kind"] == "phone":
            found[m["uri"]] = m
    return list(found.values())


def local_path(uri: str) -> str:
    proc = _run(["gio", "info", "-a", "standard::name", uri], timeout=10)
    m = re.search(r"^local path:\s*(.+)$", proc.stdout, re.M)
    return m.group(1).strip() if m else ""


def _pty_answer(argv: list[str], answers: list[tuple[re.Pattern[bytes], str]], timeout: float) -> tuple[int, str]:
    """Run *argv* in a pty, answering prompts that match *answers*; returns (exit code, output).

    GIO asks different questions per protocol (user, domain, password) and reads the answers
    from the terminal, so they're answered as they come. The output given back has the answers
    removed (a pty echoes them).
    """
    pid, fd = pty.fork()
    if pid == 0:  # child
        try:
            os.environ.update({"LC_ALL": "C", "LANG": "C"})
            os.execvp(argv[0], argv)  # noqa: S606 — fixed argv (gio mount), no shell
        finally:
            os._exit(127)
    buf, asked = b"", 0
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            ready, _, _ = select.select([fd], [], [], 0.3)
            if not ready:
                continue
            try:
                chunk = os.read(fd, 4096)
            except OSError:
                break
            if not chunk:
                break
            buf += chunk
            tail = buf.rsplit(b"\n", 1)[-1]
            for pattern, value in answers:
                if pattern.search(tail):
                    asked += 1
                    if asked > 6:  # asked again and again: the answers were refused
                        os.kill(pid, signal.SIGTERM)
                        break
                    os.write(fd, value.encode() + b"\n")
                    buf += b"\n"
                    break
        else:
            os.kill(pid, signal.SIGTERM)
    finally:
        _, status = os.waitpid(pid, 0)
        os.close(fd)
    text = buf.decode(errors="replace")
    for _, value in answers:
        if value:
            text = text.replace(value, "")
    return os.waitstatus_to_exitcode(status), text


def mount_uri(uri: str, user: str = "", domain: str = "", password: str = "", anonymous: bool = False) -> str:
    """Mount a network place or phone, answering GIO's questions. Returns the local folder."""
    if not uri.startswith(("mtp://", "gphoto2://", "afc://")):
        uri = validate_uri(uri)
    existing = local_path(uri)
    if existing:
        return existing
    argv = ["gio", "mount", *(["--anonymous"] if anonymous else []), uri]
    answers = [
        (re.compile(rb"(?i)^\s*user\b.*:\s*$"), user or os.environ.get("USER", "")),
        (re.compile(rb"(?i)^\s*domain\b.*:\s*$"), domain or "WORKGROUP"),
        (re.compile(rb"(?i)password.*:\s*$"), password),
    ]
    code, text = _pty_answer(argv, answers, timeout=90)
    path = local_path(uri)
    if not path:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        lines = [ln for ln in lines if not re.match(r"(?i)^(user|domain|password)\b", ln)]
        reason = re.sub(r"^gio:\s*(\S+:\s*)?", "", lines[-1]) if lines else ("no answer" if code else "")
        low = reason.lower()
        if "denied" in low or "logon failure" in low or "password" in low or "authentication" in low:
            reason = "the user name or password is wrong"
        raise FileOpError("Couldn't connect: " + (reason or "no answer"))
    return path


def unmount_uri(uri: str) -> None:
    proc = _run(["gio", "mount", "-u", uri], timeout=60)
    if proc.returncode != 0:
        raise FileOpError("Couldn't disconnect: " + (proc.stderr.strip().splitlines() or ["error"])[-1])


def network_places(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """Saved network places, with the local folder when connected."""
    mounted = {m["uri"].rstrip("/"): m for m in gvfs_mounts() if m["kind"] == "network"}
    out = []
    for item in settings.get("network", []):
        if not isinstance(item, dict) or "uri" not in item:
            continue
        m = mounted.pop(item["uri"].rstrip("/"), None)
        out.append(
            {"name": item.get("name") or item["uri"], "uri": item["uri"], "path": m["path"] if m else "", "saved": True}
        )
    for m in mounted.values():
        out.append({"name": m["name"], "uri": m["uri"], "path": m["path"], "saved": False})
    return out
