"""Allow-listed privileged operations.

Every operation declares the polkit action that protects it and a Pydantic model
that validates its parameters. Nothing outside this table can be executed, and no
operation accepts a command line, a shell fragment or an arbitrary path to write.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import selectors
import signal
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from nexus_core import packages, paths, runner, services, validation
from nexus_core.errors import NexusError, ValidationError
from nexus_core.gateway import apply as gw_apply
from nexus_core.gateway import certs as gw_certs
from nexus_core.gateway.model import ROUTE_ID_RE, Route, dump_route
from nexus_core.redact import redact_text
from pydantic import BaseModel, Field, field_validator

ACTION_PACKAGES = "org.nexusos.agent.packages.manage"
ACTION_REPOS = "org.nexusos.agent.packages.repositories"
ACTION_GATEWAY = "org.nexusos.agent.gateway.manage"
ACTION_GATEWAY_LOGS = "org.nexusos.agent.gateway.logs"
ACTION_STORAGE_READ = "org.nexusos.agent.storage.read"
ACTION_FIREWALL_READ = "org.nexusos.agent.firewall.read"
ACTION_FIREWALL = "org.nexusos.agent.firewall.manage"
ACTION_SYSTEM = "org.nexusos.agent.system.manage"

APT_ENV = {
    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
    "DEBIAN_FRONTEND": "noninteractive",
    "APT_LISTCHANGES_FRONTEND": "none",
    "LC_ALL": "C.UTF-8",
}
DPKG_SAFE_OPTS = ["-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold"]
_STATUS_RE = re.compile(r"^(dlstatus|pmstatus|pmerror|pmconffile|media-change):([^:]*):([0-9.]+):(.*)$")

_apt_lock = threading.Lock()


@dataclass
class Context:
    emit: Callable[[dict[str, Any]], None]
    cancelled: threading.Event
    uid: int


class Op:
    def __init__(
        self, name: str, action: str | None, model: type[BaseModel], handler: Callable[[Any, Context], dict[str, Any]]
    ) -> None:
        self.name, self.action, self.model, self.handler = name, action, model, handler


REGISTRY: dict[str, Op] = {}


def op(name: str, action: str | None, model: type[BaseModel]):
    def deco(fn):
        REGISTRY[name] = Op(name, action, model, fn)
        return fn

    return deco


class NoParams(BaseModel):
    model_config = {"extra": "forbid"}


# ===================================================================== agent
@op("agent.ping", None, NoParams)
def _ping(_: NoParams, ctx: Context) -> dict[str, Any]:
    from nexus_agent import __version__

    return {"version": __version__, "operations": sorted(REGISTRY)}


# ===================================================================== APT
class AptParams(BaseModel):
    model_config = {"extra": "forbid"}
    packages: list[str] = Field(default_factory=list)
    expected: list[str] | None = Field(default=None, description="'action:name' list the user confirmed")

    @field_validator("packages")
    @classmethod
    def _names(cls, v: list[str]) -> list[str]:
        return [validation.package_name(n) for n in v]


def _dpkg_locked() -> str | None:
    for lock in (Path("/var/lib/dpkg/lock-frontend"), Path("/var/lib/dpkg/lock")):
        try:
            fd = os.open(lock, os.O_RDWR)
        except OSError:
            continue
        try:
            fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.lockf(fd, fcntl.LOCK_UN)
        except OSError:
            status = packages.lock_status()
            return f"{lock} held by {status.holder_name or 'another process'} (pid {status.holder_pid or '?'})"
        finally:
            os.close(fd)
    return None


def run_apt(command: list[str], ctx: Context) -> dict[str, Any]:
    """Run apt-get with machine-readable progress on a status fd; cancellable during download only."""
    read_fd, write_fd = os.pipe()
    argv = [*command[:1], "-o", f"APT::Status-Fd={write_fd}", *DPKG_SAFE_OPTS, *command[1:]]
    proc = subprocess.Popen(  # noqa: S603 — apt-get argv built from validated package names after "--", never a shell
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        pass_fds=(write_fd,),
        env=APT_ENV,
        stdin=subprocess.DEVNULL,
    )
    os.close(write_fd)
    if proc.stdout is None:
        raise NexusError("apt-get output unavailable")
    selector = selectors.DefaultSelector()
    selector.register(proc.stdout, selectors.EVENT_READ, "out")
    selector.register(read_fd, selectors.EVENT_READ, "status")
    phase = "prepare"
    tail: list[str] = []
    buffers = {"out": b"", "status": b""}
    cancel_sent = False
    open_streams = 2
    while open_streams:
        if ctx.cancelled.is_set() and not cancel_sent:
            if phase in ("prepare", "download"):
                proc.send_signal(signal.SIGINT)
                cancel_sent = True
                ctx.emit({"type": "log", "line": "cancel requested: stopping before any package is changed"})
            else:
                ctx.emit({"type": "log", "line": "cancel refused: dpkg is changing the system; waiting to finish"})
                ctx.cancelled.clear()
        for key, _ in selector.select(timeout=0.5):
            fd = key.fileobj if key.data == "status" else key.fileobj.fileno()
            chunk = os.read(fd, 65536)
            if not chunk:
                selector.unregister(key.fileobj)
                open_streams -= 1
                continue
            buffers[key.data] += chunk
            *lines, buffers[key.data] = buffers[key.data].split(b"\n")
            for raw in lines:
                line = raw.decode("utf-8", "replace")
                if key.data == "out":
                    line = redact_text(line)
                    tail = [*tail, line][-40:]
                    ctx.emit({"type": "log", "line": line})
                    continue
                m = _STATUS_RE.match(line)
                if not m:
                    continue
                kind, pkg, pct, msg = m.groups()
                if kind == "dlstatus":
                    phase = "download"
                elif kind == "pmstatus":
                    phase = "install"
                elif kind == "pmerror":
                    ctx.emit({"type": "log", "line": f"error: {pkg}: {msg}"})
                    continue
                ctx.emit({"type": "progress", "phase": phase, "percent": float(pct), "package": pkg, "message": msg})
    os.close(read_fd)
    code = proc.wait()
    if cancel_sent and code != 0:
        return {"ok": False, "cancelled": True, "exit_code": code}
    if code != 0:
        raise NexusError(
            f"apt-get exited with status {code}",
            hint=next((ln for ln in reversed(tail) if ln.startswith(("E:", "dpkg:"))), None),
        )
    return {"ok": True, "exit_code": code}


def _apt_operation(operation: packages.Operation, params: AptParams, ctx: Context) -> dict[str, Any]:
    if operation in ("install", "remove", "purge", "upgrade-selected") and not params.packages:
        raise ValidationError("no packages given")
    if not _apt_lock.acquire(blocking=False):
        raise AgentBusyError("another package operation is already running")
    try:
        locked = _dpkg_locked()
        if locked:
            raise AgentLockedError(f"package manager is locked: {locked}")
        if operation != "update" and params.expected is not None:
            fresh = packages.plan(operation, params.packages)
            current = sorted(f"{c.action}:{c.name}" for c in fresh.changes)
            if current != sorted(params.expected):
                raise ValidationError("the planned changes differ from what was confirmed; review the plan again")
        command = packages.build_command(operation, params.packages)
        ctx.emit({"type": "log", "line": "running: " + " ".join(command)})
        return run_apt(command, ctx)
    finally:
        _apt_lock.release()


class AgentBusyError(NexusError):
    code = "busy"


class AgentLockedError(NexusError):
    code = "locked"


for _op in ("update", "install", "remove", "purge", "upgrade", "full-upgrade"):

    def _make(operation: str):
        def handler(params: AptParams, ctx: Context) -> dict[str, Any]:
            return _apt_operation(operation, params, ctx)  # type: ignore[arg-type]

        return handler

    op(f"apt.{_op}", ACTION_PACKAGES, AptParams)(_make(_op))


def auto_marked(names: list[str]) -> list[str]:
    """Which of *names* are marked "automatically installed" (apt-mark showauto)."""
    result = runner.run(["apt-mark", "showauto", "--", *names], timeout=60)
    return sorted(set(result.stdout.split()) & set(names)) if result.ok else []


@op("apt.upgrade-selected", ACTION_PACKAGES, AptParams)
def _upgrade_selected(params: AptParams, ctx: Context) -> dict[str, Any]:
    """Upgrade only the chosen installed packages (Nexus Updates with some rows unticked).
    "apt-get install" marks named packages as manually installed; their previous automatic marks
    are restored afterwards so autoremove keeps working as before."""
    auto = auto_marked(params.packages)
    result = _apt_operation("upgrade-selected", params, ctx)
    if result.get("ok") and auto:
        restored = runner.run(["apt-mark", "auto", "--", *auto], timeout=60)
        if not restored.ok:
            ctx.emit(
                {"type": "log", "line": "could not restore automatic marks: " + runner.first_line(restored.stderr)}
            )
    return {**result, "auto_restored": auto}


class RepoAdd(BaseModel):
    model_config = {"extra": "forbid"}
    name: str
    uri: str
    suites: list[str]
    components: list[str] = Field(default_factory=list)
    signed_by: str


class RepoRemove(BaseModel):
    model_config = {"extra": "forbid"}
    name: str


@op("apt.repo.add", ACTION_REPOS, RepoAdd)
def _repo_add(p: RepoAdd, ctx: Context) -> dict[str, Any]:
    text = packages.validate_repository(p.name, p.uri, p.suites, p.components, p.signed_by)
    if not Path(p.signed_by).is_file():
        raise ValidationError(f"keyring {p.signed_by} does not exist; install the repository key first")
    target = packages.SOURCES_DIR / f"nexusos-{p.name}.sources"
    target.write_text(text)
    os.chmod(target, 0o644)
    return {"file": str(target)}


@op("apt.repo.remove", ACTION_REPOS, RepoRemove)
def _repo_remove(p: RepoRemove, ctx: Context) -> dict[str, Any]:
    if not packages.REPO_NAME_RE.match(p.name):
        raise ValidationError("invalid repository name")
    target = packages.SOURCES_DIR / f"nexusos-{p.name}.sources"
    if not target.exists():
        raise ValidationError(f"no NexusOS-managed repository named {p.name}")
    target.unlink()
    return {"removed": str(target)}


# ===================================================================== gateway
def _gateway_env() -> gw_apply.GatewayEnv:
    return gw_apply.GatewayEnv(
        gateway_dir=paths.gateway_dir(),
        nginx_test=tuple(os.environ.get("NEXUSOS_NGINX_TEST", "nginx -t -q").split()),
        nginx_reload=tuple(os.environ.get("NEXUSOS_NGINX_RELOAD", "systemctl reload-or-restart nginx").split()),
        nginx_enable=tuple(os.environ.get("NEXUSOS_NGINX_ENABLE", "systemctl enable --quiet nginx").split()) or None,
    )


class RouteSave(BaseModel):
    model_config = {"extra": "forbid"}
    route: dict[str, Any]


class RouteId(BaseModel):
    model_config = {"extra": "forbid"}
    id: str

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ROUTE_ID_RE.match(v):
            raise ValueError("invalid route id")
        return v


@op("gateway.route.save", ACTION_GATEWAY, RouteSave)
def _route_save(p: RouteSave, ctx: Context) -> dict[str, Any]:
    route = Route(**p.route)
    route.check_backend()
    env = _gateway_env()
    gw_apply.ensure_layout(env)
    target = env.routes_dir / f"{route.id}.yaml"
    target.write_text(dump_route(route))
    os.chmod(target, 0o644)
    return {"saved": route.id, "approved": route.approved}


@op("gateway.route.delete", ACTION_GATEWAY, RouteId)
def _route_delete(p: RouteId, ctx: Context) -> dict[str, Any]:
    target = _gateway_env().routes_dir / f"{p.id}.yaml"
    if not target.exists():
        raise ValidationError(f"no route {p.id}")
    target.unlink()
    return {"deleted": p.id}


@op("gateway.apply", ACTION_GATEWAY, NoParams)
def _gateway_apply(_: NoParams, ctx: Context) -> dict[str, Any]:
    result = gw_apply.apply(_gateway_env())
    return result.__dict__


@op("gateway.rollback", ACTION_GATEWAY, NoParams)
def _gateway_rollback(_: NoParams, ctx: Context) -> dict[str, Any]:
    return gw_apply.rollback(_gateway_env()).__dict__


@op("gateway.nginx.test", ACTION_GATEWAY, NoParams)
def _nginx_test(_: NoParams, ctx: Context) -> dict[str, Any]:
    result = runner.run(list(_gateway_env().nginx_test), timeout=30)
    return {"ok": result.ok, "output": (result.stdout + result.stderr).strip()}


@op("gateway.nginx.reload", ACTION_GATEWAY, NoParams)
def _nginx_reload(_: NoParams, ctx: Context) -> dict[str, Any]:
    env = _gateway_env()
    test = runner.run(list(env.nginx_test), timeout=30)
    if not test.ok:
        return {"ok": False, "output": (test.stdout + test.stderr).strip(), "message": "nginx -t failed; not reloaded"}
    result = runner.run(list(env.nginx_reload), timeout=60)
    return {"ok": result.ok, "output": result.stderr.strip()}


class CertIssue(BaseModel):
    model_config = {"extra": "forbid"}
    mode: Literal["self-signed", "internal-ca", "letsencrypt"]
    name: str
    hostnames: list[str]
    email: str | None = None
    staging: bool = False

    @field_validator("hostnames")
    @classmethod
    def _hosts(cls, v: list[str]) -> list[str]:
        if not v or len(v) > 20:
            raise ValueError("1-20 hostnames required")
        return [validation.hostname(h, allow_wildcard=True) for h in v]


@op("gateway.cert.issue", ACTION_GATEWAY, CertIssue)
def _cert_issue(p: CertIssue, ctx: Context) -> dict[str, Any]:
    gdir = paths.gateway_dir()
    gw_apply.ensure_layout(_gateway_env())
    if p.mode == "self-signed":
        path = gw_certs.issue_self_signed(gdir, p.name, p.hostnames)
    elif p.mode == "internal-ca":
        path = gw_certs.issue_internal(gdir, p.name, p.hostnames)
    else:
        gw_certs.issue_letsencrypt(gdir, p.hostnames[0], p.email or "", p.staging)
        path = gw_certs.LETSENCRYPT_LIVE / p.hostnames[0]
    return {"path": str(path)}


class CertImport(BaseModel):
    model_config = {"extra": "forbid"}
    name: str
    cert_file: str
    key_file: str


@op("gateway.cert.import", ACTION_GATEWAY, CertImport)
def _cert_import(p: CertImport, ctx: Context) -> dict[str, Any]:
    # Source files must be readable by the *calling user* too, so users cannot import files they cannot read.
    for f in (p.cert_file, p.key_file):
        st = os.stat(f)
        if st.st_uid != ctx.uid and not (st.st_mode & 0o004):
            raise ValidationError(f"{f} is not owned by or readable for the requesting user")
    path = gw_certs.import_certificate(paths.gateway_dir(), p.name, Path(p.cert_file), Path(p.key_file))
    return {"path": str(path)}


@op("gateway.cert.renew", ACTION_GATEWAY, NoParams)
def _cert_renew(_: NoParams, ctx: Context) -> dict[str, Any]:
    return {"renewed": gw_certs.renew_due(paths.gateway_dir())}


class LogParams(BaseModel):
    model_config = {"extra": "forbid"}
    kind: Literal["access", "error"] = "error"
    lines: int = 200


@op("gateway.logs", ACTION_GATEWAY_LOGS, LogParams)
def _gateway_logs(p: LogParams, ctx: Context) -> dict[str, Any]:
    log = Path(f"/var/log/nginx/{p.kind}.log")
    if not log.exists():
        return {"lines": []}
    lines = log.read_text(errors="replace").splitlines()[-max(1, min(p.lines, 2000)) :]
    return {"lines": [redact_text(ln) for ln in lines]}


# ===================================================================== storage / firewall
class SmartParams(BaseModel):
    model_config = {"extra": "forbid"}
    device: str

    @field_validator("device")
    @classmethod
    def _dev(cls, v: str) -> str:
        if not re.fullmatch(r"/dev/(sd[a-z]{1,2}|nvme[0-9]+n[0-9]+|vd[a-z]{1,2}|hd[a-z])", v):
            raise ValueError("device must be a whole-disk node like /dev/sda or /dev/nvme0n1")
        return v


@op("storage.smart", ACTION_STORAGE_READ, SmartParams)
def _smart(p: SmartParams, ctx: Context) -> dict[str, Any]:
    import json

    result = runner.run(["smartctl", "-j", "-a", p.device], timeout=60)
    if not result.found:
        raise NexusError("smartctl not found", hint="sudo apt install smartmontools")
    try:
        data = json.loads(result.stdout or "{}")
    except ValueError:
        data = {}
    return {"smart": data, "exit_code": result.returncode}


@op("firewall.status", ACTION_FIREWALL_READ, NoParams)
def _fw_status(_: NoParams, ctx: Context) -> dict[str, Any]:
    result = runner.run(["ufw", "status", "verbose"], timeout=20)
    if not result.found:
        return {"installed": False, "output": ""}
    numbered = runner.run(["ufw", "status", "numbered"], timeout=20)
    # which program listens on each port (only root sees every socket's owner); names, no command lines
    listeners = runner.run(["ss", "-H", "-tulnp"], timeout=10)
    return {
        "installed": True,
        "output": result.stdout.strip(),
        "numbered": numbered.stdout.strip(),
        "listeners": listeners.stdout.strip() if listeners.ok else "",
    }


# Private IPv4 ranges: "from the local network" rules cover all three.
LAN_RANGES = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")


class FirewallParams(BaseModel):
    model_config = {"extra": "forbid"}
    action: Literal["enable", "disable", "allow", "deny", "delete-allow", "delete-rule"]
    port: int | None = None
    proto: Literal["tcp", "udp"] = "tcp"
    from_lan_only: bool = True
    number: int | None = Field(default=None, ge=1, le=10000)  # delete-rule: as in "ufw status numbered"
    expect: str = Field(default="", max_length=300)  # delete-rule: the rule text the user saw


def _numbered_rule(number: int) -> str:
    out = runner.run(["ufw", "status", "numbered"], timeout=20).stdout
    for line in out.splitlines():
        m = re.match(r"\[\s*(\d+)\]\s+(.*)$", line)
        if m and int(m.group(1)) == number:
            return " ".join(m.group(2).split())
    return ""


@op("firewall.set", ACTION_FIREWALL, FirewallParams)
def _fw_set(p: FirewallParams, ctx: Context) -> dict[str, Any]:
    if p.action in ("enable", "disable"):
        cmds = [["ufw", "--force", p.action]]
    elif p.action == "delete-rule":
        if p.number is None:
            raise NexusError("rule number missing")
        # numbers shift when rules change: delete only the rule the user saw
        if _numbered_rule(p.number) != " ".join(p.expect.split()):
            raise NexusError("the firewall rules changed", hint="refresh and try again")
        cmds = [["ufw", "--force", "delete", str(p.number)]]
    else:
        port = validation.port(p.port or 0)
        rule = "allow" if p.action == "delete-allow" else p.action
        delete = ["delete"] if p.action == "delete-allow" else []
        if p.from_lan_only and rule == "allow":
            cmds = [
                ["ufw", *delete, rule, "from", net, "to", "any", "port", str(port), "proto", p.proto]
                for net in LAN_RANGES
            ]
        else:
            cmds = [["ufw", *delete, rule, f"{port}/{p.proto}"]]
    outputs = []
    for cmd in cmds:
        result = runner.run(cmd, timeout=30)
        if not result.ok:
            raise NexusError("ufw failed", hint=runner.first_line(result.stderr or result.stdout))
        outputs.append(result.stdout.strip())
    return {"output": "\n".join(outputs)}


# ===================================================================== system
class ServiceParams(BaseModel):
    model_config = {"extra": "forbid"}
    unit: str
    action: Literal["start", "stop", "restart", "enable", "disable"]

    @field_validator("unit")
    @classmethod
    def _approved(cls, v: str) -> str:
        validation.unit_name(v)
        if v not in services.APPROVED_UNITS:
            raise ValueError(f"{v} is not on the list of services NexusOS may control")
        return v


@op("service.control", ACTION_SYSTEM, ServiceParams)
def _service_control(p: ServiceParams, ctx: Context) -> dict[str, Any]:
    result = runner.run(["systemctl", p.action, p.unit], timeout=120)
    if not result.ok:
        raise NexusError(f"systemctl {p.action} {p.unit} failed", hint=runner.first_line(result.stderr) or None)
    return {"unit": p.unit, "action": p.action, "state": services.is_active(p.unit)}


# ===================================================================== sign-in methods (PAM)
NEXUS_AUTH_PAM = "/usr/sbin/nexus-auth-pam"


class AuthPamParams(BaseModel):
    model_config = {"extra": "forbid"}
    action: Literal["status", "enable", "disable", "backups", "restore"]
    backup: str = Field(default="", pattern=r"^([0-9]{8}-[0-9]{6}-[0-9]{6})?$")


@op("auth.pam", ACTION_SYSTEM, AuthPamParams)
def _auth_pam(p: AuthPamParams, ctx: Context) -> dict[str, Any]:
    """Face/Phone Key lines in the SDDM and lock-screen PAM stacks: backed up, validated, reversible."""
    if not Path(NEXUS_AUTH_PAM).exists():
        raise NexusError("NexusOS sign-in methods are not installed", hint="install the nexus-auth package")
    if p.action == "restore" and not p.backup:
        raise NexusError("choose a backup to restore")
    argv = [NEXUS_AUTH_PAM, p.action] + ([p.backup] if p.action == "restore" else [])
    result = runner.run(argv, timeout=60)
    if not result.ok:
        raise NexusError(
            "the sign-in configuration was not changed", hint=runner.first_line(result.stdout or result.stderr) or None
        )
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise NexusError("unexpected output from nexus-auth-pam") from exc


class HostnameParams(BaseModel):
    model_config = {"extra": "forbid"}
    name: str

    @field_validator("name")
    @classmethod
    def _valid(cls, v: str) -> str:
        return validation.hostname(v)


@op("system.hostname", ACTION_SYSTEM, HostnameParams)
def _hostname(p: HostnameParams, ctx: Context) -> dict[str, Any]:
    result = runner.run(["hostnamectl", "set-hostname", p.name], timeout=60)
    if not result.ok:
        raise NexusError("could not change the hostname", hint=runner.first_line(result.stderr) or None)
    return {"hostname": p.name}


class TimezoneParams(BaseModel):
    model_config = {"extra": "forbid"}
    timezone: str = Field(pattern=r"^[A-Za-z0-9_+\-]+(/[A-Za-z0-9_+\-]+){0,2}$", max_length=64)


@op("system.timezone", ACTION_SYSTEM, TimezoneParams)
def _timezone(p: TimezoneParams, ctx: Context) -> dict[str, Any]:
    known = runner.run(["timedatectl", "list-timezones"], timeout=15).stdout.split()
    if p.timezone not in known:
        raise ValidationError(f"unknown time zone {p.timezone!r}")
    result = runner.run(["timedatectl", "set-timezone", p.timezone], timeout=60)
    if not result.ok:
        raise NexusError("could not set the time zone", hint=runner.first_line(result.stderr) or None)
    return {"timezone": p.timezone}


class NtpParams(BaseModel):
    model_config = {"extra": "forbid"}
    enabled: bool


@op("system.ntp", ACTION_SYSTEM, NtpParams)
def _ntp(p: NtpParams, ctx: Context) -> dict[str, Any]:
    result = runner.run(["timedatectl", "set-ntp", "true" if p.enabled else "false"], timeout=60)
    if not result.ok:
        raise NexusError("could not change NTP", hint=runner.first_line(result.stderr) or None)
    return {"ntp": p.enabled}


# ===================================================================== updates (Nexus Updates)
AUTO_UPGRADES = Path("/etc/apt/apt.conf.d/20auto-upgrades")
UNATTENDED_BIN = Path("/usr/bin/unattended-upgrade")


def auto_upgrades_config(enabled: bool) -> str:
    """20auto-upgrades as dpkg-reconfigure unattended-upgrades writes it. Restarting stays off:
    nexus-updates ships 52nexusos-no-auto-reboot (Unattended-Upgrade::Automatic-Reboot "false")."""
    return (
        "// Managed by NexusOS (Nexus Updates → Schedule). Security updates install automatically;\n"
        "// the computer is never restarted without asking.\n"
        'APT::Periodic::Update-Package-Lists "1";\n'
        f'APT::Periodic::Unattended-Upgrade "{1 if enabled else 0}";\n'
    )


class AutoUpgradeParams(BaseModel):
    model_config = {"extra": "forbid"}
    enabled: bool


@op("updates.auto", ACTION_PACKAGES, AutoUpgradeParams)
def _auto_upgrades(p: AutoUpgradeParams, ctx: Context) -> dict[str, Any]:
    if p.enabled and not UNATTENDED_BIN.exists():
        raise NexusError("unattended-upgrades is not installed", hint="install the unattended-upgrades package")
    text = auto_upgrades_config(p.enabled)
    tmp = AUTO_UPGRADES.with_name(AUTO_UPGRADES.name + ".nexusos-new")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, AUTO_UPGRADES)
    return {"enabled": p.enabled}


SNAPPER_ROOT_CONFIG = Path("/etc/snapper/configs/root")


def snapshot_tool() -> str | None:
    """ "snapper" (Btrfs root with a root config), "timeshift", or None."""
    if SNAPPER_ROOT_CONFIG.exists() and runner.which("snapper"):
        return "snapper"
    if runner.which("timeshift"):
        return "timeshift"
    return None


class SnapshotParams(BaseModel):
    model_config = {"extra": "forbid"}
    label: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._:-]{0,59}$")


@op("system.snapshot", ACTION_SYSTEM, SnapshotParams)
def _snapshot(p: SnapshotParams, ctx: Context) -> dict[str, Any]:
    """A system snapshot before a large upgrade: Snapper (Btrfs) or Timeshift. Never restores."""
    tool = snapshot_tool()
    if tool is None:
        raise NexusError("no snapshot tool is set up", hint="install Timeshift, or Snapper with a root configuration")
    description = f"NexusOS: {p.label}"
    ctx.emit({"type": "progress", "phase": "snapshot", "percent": 0, "message": f"creating a {tool} snapshot"})
    if tool == "snapper":
        argv = [
            "snapper",
            "-c",
            "root",
            "create",
            "--print-number",
            "--cleanup-algorithm",
            "number",
            "--description",
            description,
        ]
    else:
        argv = ["timeshift", "--create", "--scripted", "--tags", "O", "--comments", description]
    result = runner.run(argv, timeout=1800)
    if not result.ok:
        raise NexusError(
            "the snapshot could not be created", hint=runner.first_line(result.stderr or result.stdout) or None
        )
    name = result.stdout.strip().splitlines()[-1] if tool == "snapper" and result.stdout.strip() else ""
    if tool == "timeshift":
        m = re.search(r"Tagged snapshot '([^']+)'|snapshot '([^']+)'", result.stdout)
        name = next((g for g in (m.groups() if m else ()) if g), "")
    return {"tool": tool, "name": name, "description": description}


# ===================================================================== xrdp (Cloud Desktop)
XRDP_INI = Path("/etc/xrdp/xrdp.ini")
XRDP_LOOPBACK_PORT = "tcp://.:3389"  # xrdp.ini syntax for 127.0.0.1:3389
XRDP_STARTWM = Path("/etc/xrdp/startwm.sh")
XRDP_PLASMA_MARKER = "# NexusOS: xrdp starts KDE Plasma (X11)"
# Plasma on Wayland (the NexusOS default) cannot run inside xrdp, and the system default
# X session may not be Plasma: sesman runs this script for every xrdp session.
XRDP_STARTWM_PLASMA = f"""#!/bin/sh
{XRDP_PLASMA_MARKER}
# Written by the Command Center for Cloud Desktop. The original is startwm.sh.nexusos-orig.
if [ -r /etc/profile ]; then . /etc/profile; fi
if [ -r /etc/default/locale ]; then . /etc/default/locale; export LANG LANGUAGE; fi
export XDG_SESSION_TYPE=x11 XDG_CURRENT_DESKTOP=KDE XDG_SESSION_DESKTOP=KDE DESKTOP_SESSION=plasma
export KDE_FULL_SESSION=true
if [ -x /usr/bin/startplasma-x11 ]; then
    exec /usr/bin/startplasma-x11
fi
if [ -r /etc/xrdp/startwm.sh.nexusos-orig ]; then
    exec /bin/sh /etc/xrdp/startwm.sh.nexusos-orig
fi
exec /bin/sh /etc/X11/Xsession
"""


def _replace_file(path: Path, text: str, mode: int) -> None:
    """Write *text* to *path* atomically, keeping the first original as <name>.nexusos-orig."""
    backup = path.with_name(path.name + ".nexusos-orig")
    if path.exists() and not backup.exists():
        backup.write_bytes(path.read_bytes())
        os.chmod(backup, mode)
    tmp = path.with_name(path.name + ".nexusos-new")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def xrdp_loopback_config(text: str) -> str:
    """xrdp.ini with [Globals] port= set to 127.0.0.1:3389; every other line unchanged."""
    out, section, done = [], "", False
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("["):
            if section == "[Globals]" and not done:
                out.append(f"port={XRDP_LOOPBACK_PORT}\n")
                done = True
            section = stripped
        elif section == "[Globals]" and stripped.startswith("port=") and not done:
            out.append(f"port={XRDP_LOOPBACK_PORT}\n")
            done = True
            continue
        out.append(line)
    if not done:
        raise ValidationError("xrdp.ini has no [Globals] section")
    return "".join(out)


@op("xrdp.loopback", ACTION_SYSTEM, NoParams)
def _xrdp_loopback(_: NoParams, ctx: Context) -> dict[str, Any]:
    """xrdp listens on 127.0.0.1:3389 only (never on the network) and starts KDE Plasma (X11)
    for its sessions; enabled and restarted. The previous files are kept as
    xrdp.ini.nexusos-orig and startwm.sh.nexusos-orig the first time."""
    if not XRDP_INI.is_file():
        raise NexusError("xrdp is not installed", hint="install the xrdp package first")
    text = XRDP_INI.read_text(encoding="utf-8")
    new = xrdp_loopback_config(text)
    if new != text:
        _replace_file(XRDP_INI, new, 0o644)
        ctx.emit({"type": "log", "line": f"{XRDP_INI}: port={XRDP_LOOPBACK_PORT}"})
    try:
        startwm = XRDP_STARTWM.read_text(encoding="utf-8", errors="replace")
    except OSError:
        startwm = ""
    session_changed = startwm != XRDP_STARTWM_PLASMA
    if session_changed:
        _replace_file(XRDP_STARTWM, XRDP_STARTWM_PLASMA, 0o755)
        ctx.emit({"type": "log", "line": f"{XRDP_STARTWM}: start KDE Plasma (X11)"})
    for cmd in (["systemctl", "enable", "xrdp.service"], ["systemctl", "restart", "xrdp.service"]):
        result = runner.run(cmd, timeout=120)
        if not result.ok:
            raise NexusError(" ".join(cmd) + " failed", hint=runner.first_line(result.stderr) or None)
    return {
        "port": XRDP_LOOPBACK_PORT,
        "session": "plasma-x11",
        "changed": new != text or session_changed,
        "state": services.is_active("xrdp.service"),
    }


# ===================================================================== added applications
class AppFiles(BaseModel):
    model_config = {"extra": "forbid"}
    id: str
    files: dict[str, str] = Field(max_length=12)

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        from nexus_core.apps.registry import APP_ID_RE

        if not APP_ID_RE.match(v):
            raise ValueError("invalid application id")
        return v


class AppId(BaseModel):
    model_config = {"extra": "forbid"}
    id: str

    _check = field_validator("id")(AppFiles._id.__func__)


@op("apps.custom.save", ACTION_SYSTEM, AppFiles)
def _apps_custom_save(p: AppFiles, ctx: Context) -> dict[str, Any]:
    """Add (or replace) an application for every user in /etc/nexusos/apps. The files are
    checked again here: names, sizes, the definition, and that the merged Compose files run
    nothing privileged, mount no Docker socket and publish on 127.0.0.1 only."""
    import yaml
    from nexus_core.apps import custom

    custom.validate_files(p.files)
    if yaml.safe_load(p.files["registry.yaml"]).get("id") != p.id:
        raise ValidationError("the definition declares another id")
    custom.write_files(custom.system_dir(), p.id, p.files, mode=0o644)
    ctx.emit({"type": "log", "line": f"{custom.system_dir()}/{p.id}: saved"})
    return {"saved": p.id}


@op("apps.custom.remove", ACTION_SYSTEM, AppId)
def _apps_custom_remove(p: AppId, ctx: Context) -> dict[str, Any]:
    """Remove an application added for every user (installed copies are not touched)."""
    from nexus_core.apps import custom

    custom.remove_files(custom.system_dir(), p.id)
    return {"removed": p.id}


# ===================================================================== login screen (SDDM)
class LoginThemeParams(BaseModel):
    model_config = {"extra": "forbid"}
    theme: Literal["nexus", "nexus-minimal", "nexus-console", "nexus-spotlight"]


def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".nexusos-new")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


@op("login.theme", ACTION_SYSTEM, LoginThemeParams)
def _login_theme(p: LoginThemeParams, ctx: Context) -> dict[str, Any]:
    """Select one of the NexusOS login screens. Writes the NexusOS drop-in and sets
    ``[Theme] Current=`` in every file SDDM reads after it that also sets it (KDE's
    kde_settings.conf, /etc/sddm.conf), so the choice is the one in effect. SDDM is not
    restarted (that would end the running session): it shows at the next sign-in."""
    from nexus_core import login_screen as ls

    if not (ls.THEMES_DIR / p.theme / "Main.qml").is_file():
        raise NexusError(f"login screen {p.theme} is not installed", hint="sudo apt install nexusos-theme")
    ls.DROPINS.mkdir(parents=True, exist_ok=True)
    ours = ls.DROPINS / ls.NEXUS_DROPIN
    _write_atomic(
        ours,
        "# Written by NexusOS (Command Center > Settings > Login screen). Shown at the next sign-in.\n"
        f"[Theme]\nCurrent={p.theme}\n",
    )
    ctx.emit({"type": "log", "line": f"{ours}: Current={p.theme}"})
    files = ls.config_files()
    for path in files[files.index(ours) + 1 :]:
        if ls.theme_setting(path) not in (None, p.theme):
            _write_atomic(path, ls.set_theme_key(path.read_text(encoding="utf-8"), p.theme))
            ctx.emit({"type": "log", "line": f"{path}: Current={p.theme}"})
    current, source = ls.effective()
    if current != p.theme:
        raise NexusError(f"SDDM still selects {current!r}", hint=f"set in {source}")
    return {"theme": p.theme, "source": str(source)}


# Account administration (Users & Sign-in) registers its operations here.
from nexus_agent import users_ops  # noqa: E402, F401
