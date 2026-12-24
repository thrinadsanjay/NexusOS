"""System state Nexus Updates shows and the few actions it takes outside package managers.
Unprivileged reads only; changes go through the admin helper, PackageKit or logind, which ask
for authorization themselves. Nothing here restarts the computer on its own: restart() runs only
when the user presses "Restart now" and confirms."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

AUTO_UPGRADES = Path("/etc/apt/apt.conf.d/20auto-upgrades")
UNATTENDED_BIN = Path("/usr/bin/unattended-upgrade")
SNAPPER_ROOT_CONFIG = Path("/etc/snapper/configs/root")
REBOOT_REQUIRED = Path("/run/reboot-required")
PREPARED_UPDATE = Path("/var/lib/PackageKit/prepared-update")
OFFLINE_TRIGGER = Path("/system-update")
ENV = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LC_ALL": "C.UTF-8"}

_PERIODIC_RE = re.compile(r'^\s*APT::Periodic::Unattended-Upgrade\s+"(\d+)"\s*;', re.M)


def auto_updates(path: Path = AUTO_UPGRADES, binary: Path = UNATTENDED_BIN) -> dict:
    """{"available": unattended-upgrades installed, "enabled": security updates install by themselves}."""
    try:
        text = path.read_text()
    except OSError:
        text = ""
    m = _PERIODIC_RE.search(text)
    return {"available": binary.exists(), "enabled": bool(binary.exists() and m and m.group(1) != "0")}


def root_fstype() -> str:
    exe = shutil.which("findmnt")
    if not exe:
        return ""
    try:
        out = subprocess.run([exe, "-n", "-o", "FSTYPE", "/"], capture_output=True, text=True, timeout=5, env=ENV)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.strip()


def snapshot_tool() -> str:
    """ "snapper" (Btrfs root configured), "timeshift", or "" (snapshots unavailable)."""
    if SNAPPER_ROOT_CONFIG.exists() and shutil.which("snapper"):
        return "snapper"
    if shutil.which("timeshift"):
        return "timeshift"
    return ""


def snapshot_viewer() -> list[str]:
    """A program to browse and restore snapshots (restoring is always the user's own action)."""
    for argv in (["timeshift-launcher"], ["snapper-gui"], ["btrfs-assistant-launcher"], ["btrfs-assistant"]):
        if shutil.which(argv[0]):
            return argv
    return []


def reboot_required(flag: Path = REBOOT_REQUIRED) -> dict:
    pkgs = flag.with_name(flag.name + ".pkgs")
    names: list[str] = []
    if flag.exists():
        try:
            names = sorted(set(pkgs.read_text().split()))
        except OSError:
            names = []
    return {"required": flag.exists(), "packages": names}


def needs_big_snapshot(changes: list[dict], threshold: int) -> bool:
    """Snapshot first when an upgrade changes more than *threshold* packages or brings a kernel."""
    if len(changes) > threshold:
        return True
    return any(c.get("name", "").startswith(("linux-image", "linux-modules")) for c in changes)


def offline_available() -> bool:
    return bool(shutil.which("pkcon"))


def offline_prepared() -> bool:
    return PREPARED_UPDATE.exists() and OFFLINE_TRIGGER.exists()


def run_streamed(argv: list[str], on_line, cancelled=lambda: False, timeout: float = 7200) -> int:
    """Run a fixed command (never a shell), streaming its output lines; returns the exit code."""
    exe = shutil.which(argv[0])
    if not exe:
        raise RuntimeError(f"{argv[0]} is not installed")
    proc = subprocess.Popen(  # fixed argv chosen by Nexus Updates, validated ids only
        [exe, *argv[1:]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=ENV, stdin=subprocess.DEVNULL
    )
    if proc.stdout is None:
        raise RuntimeError(f"{argv[0]} produced no output")
    for raw in proc.stdout:
        for line in raw.replace("\r", "\n").splitlines():
            if line.strip():
                on_line(line.strip())
        if cancelled():
            proc.terminate()
    return proc.wait(timeout=timeout)


def prepare_offline(on_line, cancelled=lambda: False) -> None:
    """Download APT updates now and install them during the next restart (PackageKit offline
    updates; PackageKit asks polkit). The computer is not restarted."""
    if run_streamed(["pkcon", "update", "--only-download", "--noninteractive"], on_line, cancelled) not in (0, 5):
        raise RuntimeError("PackageKit could not download the updates")
    if run_streamed(["pkcon", "offline-trigger", "--noninteractive"], on_line, cancelled) != 0:
        raise RuntimeError("PackageKit could not schedule the updates for the next restart")


def cancel_offline(on_line) -> None:
    run_streamed(["pkcon", "offline-cancel", "--noninteractive"], on_line)


def restart() -> None:
    """Restart now. Only ever called after the user pressed "Restart now" and confirmed."""
    exe = shutil.which("systemctl")
    if not exe:
        raise RuntimeError("systemctl is not available")
    subprocess.Popen([exe, "reboot"], env=ENV, start_new_session=True)  # logind asks polkit if needed


def open_snapshots() -> bool:
    argv = snapshot_viewer()
    if not argv:
        return False
    subprocess.Popen([shutil.which(argv[0]) or argv[0], *argv[1:]], env=ENV, start_new_session=True)
    return True
