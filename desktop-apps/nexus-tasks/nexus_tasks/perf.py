"""System performance for the Performance tab: CPU, memory, each disk, each network adapter, GPUs.

Every value comes from psutil or sysfs, read without privileges. GPU load is read from the AMD
driver's ``gpu_busy_percent``, from ``nvidia-smi`` for NVIDIA cards, and for other GPUs only the
name and memory are shown (Intel's load needs perf counters, which need root).
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import time
from collections import deque
from pathlib import Path

import psutil

HISTORY = 60
DISK_NAME = re.compile(r"^(sd[a-z]+|nvme\d+n\d+|vd[a-z]+|xvd[a-z]+|hd[a-z]+|mmcblk\d+)$")
VIRTUAL_NIC = re.compile(r"^(lo|veth|docker|br-|virbr|vnet|tap|tun|wg|tailscale|podman|cni|flannel|zt)")


def _read(path: Path, default: str = "") -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return default


def cpu_model(cpuinfo: Path = Path("/proc/cpuinfo")) -> str:
    for line in _read(cpuinfo).splitlines():
        key, _, value = line.partition(":")
        if key.strip() in ("model name", "Hardware", "Processor") and value.strip():
            return " ".join(value.split())
    return os.uname().machine


def disks(sys_block: Path = Path("/sys/block")) -> dict[str, dict]:
    """Physical disks: model, size and whether they spin."""
    out = {}
    try:
        names = sorted(os.listdir(sys_block))
    except OSError:
        return out
    for name in names:
        if not DISK_NAME.match(name):
            continue
        d = sys_block / name
        size = int(_read(d / "size", "0") or 0) * 512
        if size == 0:
            continue
        model = " ".join(_read(d / "device/model").split()) or name
        rotational = _read(d / "queue/rotational") == "1"
        removable = _read(d / "removable") == "1"
        kind = (
            "HDD" if rotational else ("Removable" if removable else ("NVMe SSD" if name.startswith("nvme") else "SSD"))
        )
        out[name] = {"name": name, "model": model, "size": size, "type": kind}
    return out


def gpus(drm: Path = Path("/sys/class/drm"), nvidia: bool = True) -> list[dict]:
    """GPUs with load and memory where the driver says (AMD sysfs, nvidia-smi)."""
    out: list[dict] = []
    seen: set[str] = set()
    try:
        cards = sorted(p for p in os.listdir(drm) if re.fullmatch(r"card\d+", p))
    except OSError:
        cards = []
    for card in cards:
        dev = drm / card / "device"
        uevent = dict(line.split("=", 1) for line in _read(dev / "uevent").splitlines() if "=" in line)
        slot = uevent.get("PCI_SLOT_NAME", card)
        if slot in seen:
            continue
        seen.add(slot)
        driver = uevent.get("DRIVER", "")
        if driver == "nvidia":
            continue  # nvidia-smi below
        gpu = {
            "id": slot,
            "name": _pci_name(slot) or driver or card,
            "driver": driver,
            "load": None,
            "memUsed": None,
            "memTotal": None,
            "temp": None,
        }
        busy = _read(dev / "gpu_busy_percent")
        if busy.isdigit():
            gpu["load"] = float(busy)
        used, total = _read(dev / "mem_info_vram_used"), _read(dev / "mem_info_vram_total")
        if used.isdigit() and total.isdigit():
            gpu["memUsed"], gpu["memTotal"] = int(used), int(total)
        for hw in sorted((dev / "hwmon").glob("hwmon*/temp1_input")) if (dev / "hwmon").is_dir() else []:
            t = _read(hw)
            if t.lstrip("-").isdigit():
                gpu["temp"] = int(t) / 1000
                break
        out.append(gpu)
    if nvidia and shutil.which("nvidia-smi"):
        out.extend(_nvidia())
    return out


def _pci_name(slot: str) -> str:
    if not shutil.which("lspci") or not re.fullmatch(r"[0-9a-fA-F:.]+", slot):
        return ""
    try:
        line = subprocess.run(["lspci", "-mm", "-s", slot], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    fields = re.findall(r'"([^"]*)"', line)
    if len(fields) >= 3:
        vendor = fields[1].replace(" Corporation", "").replace(", Inc.", "").replace(" [AMD/ATI]", "")
        return f"{vendor} {fields[2]}".strip()
    return ""


def _nvidia() -> list[dict]:
    query = "pci.bus_id,name,utilization.gpu,memory.used,memory.total,temperature.gpu"
    try:
        res = subprocess.run(
            ["nvidia-smi", f"--query-gpu={query}", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    out = []
    for line in res.stdout.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 6:
            continue

        def num(v: str) -> float | None:
            try:
                return float(v)
            except ValueError:
                return None

        used, total = num(parts[3]), num(parts[4])
        out.append(
            {
                "id": parts[0],
                "name": parts[1],
                "driver": "nvidia",
                "load": num(parts[2]),
                "memUsed": int(used * 1048576) if used is not None else None,
                "memTotal": int(total * 1048576) if total is not None else None,
                "temp": num(parts[5]),
            }
        )
    return out


def nic_kind(name: str, sys_net: Path = Path("/sys/class/net")) -> str:
    if (sys_net / name / "wireless").exists() or name.startswith(("wl", "wlan")):
        return "Wi-Fi"
    if name.startswith(("ww", "wwan")):
        return "Mobile broadband"
    return "Ethernet"


class Perf:
    """Rates and 60-second histories; call ``sample()`` once a second."""

    def __init__(self) -> None:
        self.model = cpu_model()
        self.logical = psutil.cpu_count() or 1
        self.physical = psutil.cpu_count(logical=False) or self.logical
        self.cpu = deque([0.0] * HISTORY, maxlen=HISTORY)
        self.cores: list[deque] = [deque([0.0] * HISTORY, maxlen=HISTORY) for _ in range(self.logical)]
        self.mem = deque([0.0] * HISTORY, maxlen=HISTORY)
        self.disk_hist: dict[str, deque] = {}
        self.net_hist: dict[str, tuple[deque, deque]] = {}
        self.gpu_hist: dict[str, deque] = {}
        self._disk_last: dict[str, tuple] = {}
        self._net_last: dict[str, tuple] = {}
        self._last = time.monotonic()
        self._disks = disks()
        self._gpus_at = 0.0
        self._gpus: list[dict] = []
        psutil.cpu_percent(None, percpu=True)

    def sample(self, processes: int = 0, threads: int = 0) -> dict:
        now = time.monotonic()
        dt = max(now - self._last, 0.001)
        self._last = now
        per = psutil.cpu_percent(None, percpu=True)
        total = sum(per) / max(len(per), 1)
        self.cpu.append(total)
        for i, v in enumerate(per[: len(self.cores)]):
            self.cores[i].append(v)
        freq = None
        with contextlib.suppress(Exception):
            f = psutil.cpu_freq()
            freq = f.current if f else None
        vm = psutil.virtual_memory()
        sw = psutil.swap_memory()
        used = vm.total - vm.available
        self.mem.append(used * 100 / vm.total if vm.total else 0)

        out_disks = []
        try:
            counters = psutil.disk_io_counters(perdisk=True) or {}
        except (OSError, RuntimeError):
            counters = {}
        for name, info in self._disks.items():
            c = counters.get(name)
            hist = self.disk_hist.setdefault(name, deque([0.0] * HISTORY, maxlen=HISTORY))
            read = write = active = 0.0
            if c is not None:
                last = self._disk_last.get(name)
                busy = getattr(c, "busy_time", 0)
                if last:
                    read = max(0, c.read_bytes - last[0]) / dt
                    write = max(0, c.write_bytes - last[1]) / dt
                    active = min(100.0, max(0, busy - last[2]) / (dt * 10))
                self._disk_last[name] = (c.read_bytes, c.write_bytes, busy)
            hist.append(active)
            out_disks.append({**info, "active": active, "read": read, "write": write, "history": list(hist)})

        out_nics = []
        try:
            nics = psutil.net_io_counters(pernic=True) or {}
            stats = psutil.net_if_stats()
            addrs = psutil.net_if_addrs()
        except (OSError, RuntimeError):
            nics, stats, addrs = {}, {}, {}
        for name in sorted(nics):
            st = stats.get(name)
            if VIRTUAL_NIC.match(name) or (st is not None and not st.isup):
                continue
            c = nics[name]
            last = self._net_last.get(name)
            sent = recv = 0.0
            if last:
                sent = max(0, c.bytes_sent - last[0]) / dt
                recv = max(0, c.bytes_recv - last[1]) / dt
            self._net_last[name] = (c.bytes_sent, c.bytes_recv)
            hs, hr = self.net_hist.setdefault(
                name, (deque([0.0] * HISTORY, maxlen=HISTORY), deque([0.0] * HISTORY, maxlen=HISTORY))
            )
            hs.append(sent)
            hr.append(recv)
            v4 = next((a.address for a in addrs.get(name, []) if a.family.name == "AF_INET"), "")
            v6 = next((a.address.split("%")[0] for a in addrs.get(name, []) if a.family.name == "AF_INET6"), "")
            out_nics.append(
                {
                    "name": name,
                    "type": nic_kind(name),
                    "sent": sent,
                    "recv": recv,
                    "ipv4": v4,
                    "ipv6": v6,
                    "speed": st.speed if st else 0,
                    "sentHistory": list(hs),
                    "recvHistory": list(hr),
                }
            )

        if now - self._gpus_at > 2 or not self._gpus_at:
            self._gpus_at = now
            self._gpus = gpus()
        out_gpus = []
        for g in self._gpus:
            hist = self.gpu_hist.setdefault(g["id"], deque([0.0] * HISTORY, maxlen=HISTORY))
            hist.append(g["load"] or 0.0)
            out_gpus.append({**g, "history": list(hist)})

        return {
            "cpu": {
                "model": self.model,
                "usage": total,
                "history": list(self.cpu),
                "cores": [list(c) for c in self.cores],
                "freq": freq,
                "logical": self.logical,
                "physical": self.physical,
                "processes": processes,
                "threads": threads,
                "uptime": time.time() - psutil.boot_time(),
            },
            "memory": {
                "total": vm.total,
                "used": used,
                "available": vm.available,
                "cached": getattr(vm, "cached", 0) + getattr(vm, "buffers", 0),
                "percent": self.mem[-1],
                "swapTotal": sw.total,
                "swapUsed": sw.used,
                "history": list(self.mem),
            },
            "disks": out_disks,
            "networks": out_nics,
            "gpus": out_gpus,
        }
