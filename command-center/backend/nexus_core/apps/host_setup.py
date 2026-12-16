"""Host preparation an application's Install may perform: missing host packages and fixed,
reviewed setup steps (``dependencies.host_setup`` in the registry).

Nothing here runs a command line from the registry. Packages go through the ``apt.install``
admin operation (password box, audit log); root-only changes are fixed admin operations
(``xrdp.loopback``); user-level changes touch only the user's own rootless Docker service.
The plan is computed first and shown to the user, who confirms it with the install.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from nexus_core import runner
from nexus_core.apps.registry import AppDefinition
from nexus_core.errors import NexusError

# Docker itself is never installed from here: which Docker (system or rootless) is a
# decision for the user (Development Workstation profile, docs/rootless-docker.md).
DOCKER_PACKAGES = frozenset({"docker.io", "docker-compose-v2", "docker-ce", "docker-compose-plugin"})
XRDP_LOOPBACK_PORT = "tcp://.:3389"  # xrdp.ini syntax for 127.0.0.1:3389
# rootless Docker (slirp4netns or pasta) with host loopback enabled: this address in the
# daemon's network namespace is the host's 127.0.0.1
HOST_LOOPBACK_ADDRESS = "10.0.2.2"
HOST_LOOPBACK_DROPIN = "nexusos-host-loopback.conf"
HOST_LOOPBACK_ENV = "DOCKERD_ROOTLESS_ROOTLESSKIT_DISABLE_HOST_LOOPBACK=false"
ROOTLESS_DOCS = "/usr/share/doc/nexusos-command-center/rootless-docker.md"


class HostPlan(BaseModel):
    packages: list[str] = []  # apt install (admin)
    xrdp_loopback: bool = False  # admin operation xrdp.loopback
    docker_host_loopback: bool = False  # user's rootless Docker: drop-in + restart
    rdp_host: str | None = None  # RDP_HOST for the application
    steps: list[str] = []  # what Install will do, for the confirmation
    blockers: list[str] = []  # what Install cannot fix

    @property
    def needed(self) -> bool:
        return bool(self.packages or self.xrdp_loopback or self.docker_host_loopback)


def xrdp_ini() -> Path:
    return Path(os.environ.get("NEXUSOS_XRDP_INI", "/etc/xrdp/xrdp.ini"))


def docker_dropin_dir() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "systemd" / "user" / "docker.service.d"


def missing_packages(names: list[str]) -> list[str]:
    if not names:
        return []
    result = runner.run(["dpkg-query", "-W", "-f", "${Package} ${db:Status-Abbrev}\\n", *names], timeout=30)
    installed = {
        line.split()[0] for line in result.stdout.splitlines() if len(line.split()) >= 2 and line.split()[1] == "ii"
    }
    return [n for n in names if n not in installed]


def xrdp_port(path: Path | None = None) -> str | None:
    """The ``port=`` of xrdp.ini's [Globals] section (the file is world-readable)."""
    try:
        lines = (path or xrdp_ini()).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    section = ""
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("["):
            section = stripped
        elif section == "[Globals]" and stripped.startswith("port="):
            return stripped[len("port=") :].strip()
    return None


def rootless_docker() -> bool:
    from nexus_core.docker import resolve_socket

    sock, _ = resolve_socket()
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    return bool(sock and runtime and sock.parent == Path(runtime) and sock.exists())


def host_loopback_enabled() -> bool:
    result = runner.run(["systemctl", "--user", "show", "docker.service", "-p", "Environment"], timeout=15)
    return HOST_LOOPBACK_ENV in result.stdout.split()


def _port_listening(port: int) -> bool:
    import socket

    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def plan(app: AppDefinition) -> HostPlan:
    deps = app.dependencies
    p = HostPlan()
    p.packages = [n for n in missing_packages(deps.host_packages) if n not in DOCKER_PACKAGES]
    if p.packages:
        p.steps.append("install packages (administrator password): " + ", ".join(p.packages))
    if "xrdp-loopback" in deps.host_setup:
        p.xrdp_loopback = "xrdp" in p.packages or xrdp_port() != XRDP_LOOPBACK_PORT or not _port_listening(3389)
        if p.xrdp_loopback:
            p.steps.append("make xrdp listen on 127.0.0.1:3389 only (not on the network) and start it")
    if "docker-host-loopback" in deps.host_setup:
        if not rootless_docker():
            p.blockers.append(
                f"{app.name} needs rootless Docker: the system Docker cannot reach a host service that "
                f"listens on 127.0.0.1 only (set it up: {ROOTLESS_DOCS})"
            )
        else:
            p.rdp_host = HOST_LOOPBACK_ADDRESS
            p.docker_host_loopback = not host_loopback_enabled()
            if p.docker_host_loopback:
                p.steps.append(
                    f"let your rootless Docker reach this computer's 127.0.0.1 services at {HOST_LOOPBACK_ADDRESS} "
                    "(all your containers can then connect to them) and restart it; containers with a restart "
                    "policy come back"
                )
    return p


def _enable_host_loopback(timeout: float = 90.0) -> None:
    d = docker_dropin_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / HOST_LOOPBACK_DROPIN).write_text(
        "# Written by NexusOS (Nexus Applications): rootless Docker maps 10.0.2.2 to the host's\n"
        "# 127.0.0.1, so an application reaches host services that listen on loopback only.\n"
        f"[Service]\nEnvironment={HOST_LOOPBACK_ENV}\n",
        encoding="utf-8",
    )
    for cmd in (["systemctl", "--user", "daemon-reload"], ["systemctl", "--user", "restart", "docker.service"]):
        result = runner.run(cmd, timeout=120)
        if not result.ok:
            raise NexusError(" ".join(cmd) + " failed", hint=runner.first_line(result.stderr) or None)
    # the rootless socket by path: while the daemon restarts it may be missing, and the
    # docker CLI's own default (context) could be the system daemon
    sock = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "docker.sock"
    env = {**runner.safe_env(), "DOCKER_HOST": f"unix://{sock}"}
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if sock.exists() and runner.run(["docker", "info"], timeout=10, env=env).ok:
            return
        time.sleep(1)
    raise NexusError("rootless Docker did not come back after the restart", hint="journalctl --user -u docker")


def apply(p: HostPlan, on_event: Callable[[dict[str, Any]], None] | None = None) -> None:
    """Carry out a confirmed plan, in order; stops at the first failure."""
    from nexus_core import agent_client

    def step(message: str) -> None:
        if on_event:
            on_event({"type": "step", "message": message})

    if p.packages:
        step("installing packages: " + ", ".join(p.packages) + " (administrator password)")
        agent_client.call(
            "apt.install", {"packages": p.packages}, on_event=on_event, label="Install " + " ".join(p.packages)
        )
    if p.xrdp_loopback:
        step("setting xrdp to listen on 127.0.0.1:3389 only")
        agent_client.call("xrdp.loopback", {}, on_event=on_event, label="xrdp on 127.0.0.1 only")
    if p.docker_host_loopback:
        step("restarting rootless Docker with host loopback (10.0.2.2)")
        _enable_host_loopback()
