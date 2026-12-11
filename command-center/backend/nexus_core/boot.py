"""Boot-time report: where the last boot spent its time and what slowed it down.

Read-only. Combines ``systemd-analyze`` (time, blame, critical-chain), the
kernel log of the current boot and the installed resume configuration into a
short list of findings with hints. Used by ``nexus system boot-report``.
"""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel

from nexus_core import runner
from nexus_core.models import HealthCheck
from nexus_core.system import detect_virtualization

RESUME_CONF = Path("/etc/initramfs-tools/conf.d/resume")
DISK_BY_UUID = Path("/dev/disk/by-uuid")
CRYPTTAB = Path("/etc/crypttab")
ENCRYPTED_HINT = "The disk is encrypted: this time includes how long the passphrase prompt waited for you to type."

# Thresholds (seconds) above which a phase or unit is reported.
SLOW_TOTAL = 60.0
SLOW_KERNEL = 30.0
SLOW_UNIT = 10.0

_UNIT_FACTORS = {"h": 3600.0, "min": 60.0, "s": 1.0, "ms": 0.001, "us": 0.000001}
_DURATION_PART = re.compile(r"(\d+(?:\.\d+)?)(h|min|ms|us|s)\b")
_PHASE = re.compile(r"((?:\d+(?:\.\d+)?(?:h|min|ms|us|s)\s*)+)\((firmware|loader|kernel|initrd|userspace)\)")

# Kernel / early-boot messages that mean the boot sat waiting for something.
_WAIT_PATTERNS = (
    re.compile(r"Gave up waiting for .*device", re.I),
    re.compile(r"Timed out waiting for device", re.I),
)


class BlameEntry(BaseModel):
    unit: str
    seconds: float


class BootReport(BaseModel):
    finished: bool
    firmware_seconds: float | None = None
    loader_seconds: float | None = None
    kernel_seconds: float | None = None
    initrd_seconds: float | None = None
    userspace_seconds: float | None = None
    total_seconds: float | None = None
    virtualization: str | None = None
    blame: list[BlameEntry] = []
    critical_chain: list[str] = []
    kernel_waits: list[str] = []
    findings: list[HealthCheck] = []


def parse_duration(text: str) -> float | None:
    """``"1min 7.471s"`` -> 67.471; ``None`` when *text* holds no duration."""
    parts = _DURATION_PART.findall(text)
    if not parts:
        return None
    return sum(float(value) * _UNIT_FACTORS[unit] for value, unit in parts)


def parse_time(text: str) -> dict[str, float]:
    """Phases from ``systemd-analyze time`` (``kernel``, ``userspace``, ..., ``total``)."""
    line = next((ln for ln in text.splitlines() if ln.startswith("Startup finished")), "")
    if not line:
        return {}
    phases: dict[str, float] = {}
    for duration, phase in _PHASE.findall(line):
        value = parse_duration(duration)
        if value is not None:
            phases[phase] = value
    total = parse_duration(line.rsplit("=", 1)[1]) if "=" in line else None
    if total is None and phases:  # a single phase (containers: userspace only) has no "= total"
        total = sum(phases.values())
    if total is not None:
        phases["total"] = total
    return phases


def parse_blame(text: str, limit: int = 10) -> list[BlameEntry]:
    entries: list[BlameEntry] = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 2:
            continue
        seconds = parse_duration(" ".join(fields[:-1]))
        if seconds is None:
            continue
        entries.append(BlameEntry(unit=fields[-1], seconds=seconds))
    entries.sort(key=lambda e: e.seconds, reverse=True)
    return entries[:limit]


def parse_critical_chain(text: str) -> list[str]:
    lines = [ln.rstrip() for ln in text.splitlines()]
    # Drop the two explanatory header lines ("The time when unit became active ...").
    return [ln for ln in lines if ln.strip() and not ln.startswith("The time ") and ("@" in ln or "+" in ln)]


def kernel_waits(text: str) -> list[str]:
    hits: list[str] = []
    for line in text.splitlines():
        if any(p.search(line) for p in _WAIT_PATTERNS) and line.strip() not in hits:
            hits.append(line.strip())
    return hits[:10]


def resume_finding(conf: Path | None = None, by_uuid: Path | None = None) -> HealthCheck | None:
    """A ``RESUME=`` that names a missing device makes the initramfs wait ~30 s every boot."""
    conf = conf or RESUME_CONF
    by_uuid = by_uuid or DISK_BY_UUID
    try:
        content = conf.read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.search(r"^\s*RESUME=(\S+)", content, re.M)
    if not match:
        return None
    value = match.group(1).strip("\"'")
    if value.lower() == "none":
        return HealthCheck(name="Resume device", status="ok", detail="hibernation resume is disabled")
    if value.startswith("UUID="):
        uuid = value[5:]
        if (by_uuid / uuid).exists():
            return HealthCheck(name="Resume device", status="ok", detail=f"{value} is present")
        return HealthCheck(
            name="Resume device",
            status="warn",
            detail=f"{value} (from {conf}) does not exist; the initramfs waits for it on every boot",
            hint=f"Set RESUME=none in {conf}, then run: sudo update-initramfs -u",
        )
    if value.startswith("/dev/") and not Path(value).exists():
        return HealthCheck(
            name="Resume device",
            status="warn",
            detail=f"{value} (from {conf}) does not exist",
            hint=f"Set RESUME=none in {conf}, then run: sudo update-initramfs -u",
        )
    return HealthCheck(name="Resume device", status="ok", detail=value)


def has_encrypted_disk(crypttab: Path | None = None) -> bool:
    crypttab = crypttab or CRYPTTAB
    try:
        lines = crypttab.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    return any(line.strip() and not line.lstrip().startswith("#") for line in lines)


def _findings(report: BootReport) -> list[HealthCheck]:
    found: list[HealthCheck] = []
    encrypted = has_encrypted_disk()
    total = report.total_seconds
    if not report.finished:
        found.append(
            HealthCheck(
                name="Boot finished",
                status="info",
                detail="the system has not reached its default target yet (still starting)",
            )
        )
    elif total is not None:
        found.append(
            HealthCheck(
                name="Boot time",
                status="warn" if total > SLOW_TOTAL else "ok",
                detail=f"{total:.1f} s to the desktop target",
            )
        )
    early = (report.kernel_seconds or 0.0) + (report.initrd_seconds or 0.0)
    if early > SLOW_KERNEL:
        hint = "The kernel and initramfs phase includes unlocking and finding the root disk."
        if encrypted:
            hint += " " + ENCRYPTED_HINT
        if report.virtualization:
            hint += (
                " In a virtual machine this phase is usually slow because the hypervisor is slow: "
                "on Windows hosts with Hyper-V or Virtualization-based security on, VirtualBox runs "
                "in a slow fallback mode (a green turtle in the status bar). Give the VM a "
                "fixed-size disk on an SSD with host I/O cache, and exclude the VM folder from "
                "anti-virus scanning."
            )
        found.append(HealthCheck(name="Kernel and initramfs", status="warn", detail=f"{early:.1f} s", hint=hint))
    for entry in report.blame:
        if entry.seconds < SLOW_UNIT:
            break
        hint = None
        if entry.unit.endswith(".device"):
            hint = "The boot waited for this disk to appear (slow storage or a slow virtual disk)."
            if encrypted:
                hint += " " + ENCRYPTED_HINT
        elif entry.unit == "NetworkManager-wait-online.service":
            hint = "Something requires network-online.target; disable services you do not use."
        found.append(
            HealthCheck(name=f"Slow unit {entry.unit}", status="warn", detail=f"{entry.seconds:.1f} s", hint=hint)
        )
    for line in report.kernel_waits:
        if "Gave up waiting" in line or "Timed out" in line:
            found.append(HealthCheck(name="Boot wait", status="warn", detail=line))
    resume = resume_finding()
    if resume is not None:
        found.append(resume)
    return found


def collect() -> BootReport:
    """Run the read-only ``systemd-analyze`` queries for the current boot."""
    time_result = runner.run(["systemd-analyze", "time"], timeout=20)
    phases = parse_time(time_result.stdout) if time_result.ok else {}
    blame_result = runner.run(["systemd-analyze", "blame", "--no-pager"], timeout=20)
    chain_result = runner.run(["systemd-analyze", "critical-chain", "--no-pager"], timeout=20)
    journal = runner.run(["journalctl", "-b", "-k", "--no-pager", "-o", "cat", "-q"], timeout=20)
    report = BootReport(
        finished=bool(phases),
        firmware_seconds=phases.get("firmware"),
        loader_seconds=phases.get("loader"),
        kernel_seconds=phases.get("kernel"),
        initrd_seconds=phases.get("initrd"),
        userspace_seconds=phases.get("userspace"),
        total_seconds=phases.get("total"),
        virtualization=detect_virtualization(),
        blame=parse_blame(blame_result.stdout) if blame_result.ok else [],
        critical_chain=parse_critical_chain(chain_result.stdout) if chain_result.ok else [],
        kernel_waits=kernel_waits(journal.stdout) if journal.ok else [],
    )
    report.findings = _findings(report)
    return report
