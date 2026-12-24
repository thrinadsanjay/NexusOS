"""Application lifecycle on Docker Compose: install, start/stop/restart, update, status,
health, logs, backup/restore and uninstall. Each application is a separate compose
project (``nexus-<id>``) with its own state directory and generated secrets."""

from __future__ import annotations

import contextlib
import json
import re
import secrets
import shutil
import socket
import tarfile
import time
from pathlib import Path

import httpx
from pydantic import BaseModel

from nexus_core import compose, ollama, paths, runner
from nexus_core.apps import confinement, host_setup
from nexus_core.apps.registry import (
    MODEL_NAME_RE,
    PORT_MAX,
    PORT_MIN,
    AppDefinition,
    files_dir,
    get,
    load_registry,
    port_value,
    with_ports,
)
from nexus_core.errors import DependencyMissingError, NexusError, ValidationError
from nexus_core.redact import redact_text

BACKUP_IMAGE = "busybox:1.37"
OVERRIDE_FILE = "nexus.override.yaml"  # Compose editor changes, applied after the release files


class AppState(BaseModel):
    id: str
    installed: bool
    version: str | None = None
    installed_at: float | None = None
    status: str = "not-installed"
    services: list[dict] = []
    health: str | None = None
    urls: list[str] = []
    last_op: dict | None = None  # {verb, result: ok|failed, at, message}
    checked_at: float = 0.0  # when Docker was asked (the UI shows actual, not stored, state)


# ------------------------------------------------------------------ actual container state
def container_rows(ps_rows: list[dict]) -> list[dict]:
    """``docker compose ps`` rows as shown in the UI (no environment, no secrets)."""
    out = []
    for r in ps_rows:
        ports = sorted(
            {
                f"{p.get('URL') or '*'}:{p['PublishedPort']}->{p.get('TargetPort')}/{p.get('Protocol', 'tcp')}"
                for p in r.get("Publishers") or []
                if p.get("PublishedPort")
            }
        )
        out.append(
            {
                "name": r.get("Service") or r.get("Name"),
                "container": r.get("Name", ""),
                "image": r.get("Image", ""),
                "state": r.get("State", ""),
                "status": r.get("Status", ""),
                "health": r.get("Health") or "",
                "exit_code": r.get("ExitCode", 0),
                "ports": ", ".join(ports),
            }
        )
    return out


def overall_state(rows: list[dict]) -> str:
    """One word for a project's containers: running, starting, restarting, unhealthy, failed,
    partial or stopped. Containers that ran to completion (exit code 0) count as done."""
    if not rows:
        return "stopped"
    live = [r for r in rows if not (r["state"] == "exited" and r.get("exit_code") == 0)]
    if any(r["state"] == "restarting" for r in rows):
        return "restarting"
    if any(r["state"] in ("exited", "dead") and r.get("exit_code") not in (0, None) for r in rows):
        return "failed" if not any(r["state"] == "running" for r in rows) else "partial"
    if any(r["health"] == "unhealthy" for r in live):
        return "unhealthy"
    running = [r for r in live if r["state"] == "running"]
    if live and len(running) == len(live):
        return "starting" if any(r["health"] == "starting" for r in running) else "running"
    if any(r["state"] == "created" for r in live) and not running:
        return "stopped"
    return "partial" if running else "stopped"


def _op_file(app_id: str) -> Path:
    return app_dir(app_id) / "last-op.json"


def record_op(app_id: str, verb: str, result: str, message: str = "") -> dict:
    op = {"verb": verb, "result": result, "at": time.time(), "message": redact_text(message)[:500]}
    path = _op_file(app_id)
    if path.parent.exists():
        path.write_text(json.dumps(op))
    return op


def last_op(app_id: str) -> dict | None:
    try:
        return json.loads(_op_file(app_id).read_text())
    except (OSError, ValueError):
        return None


def _deployment(app: AppDefinition):
    if app.deployment is None:
        raise NexusError(f"{app.name} has no deployment definition ({app.status})")
    return app.deployment


def app_dir(app_id: str) -> Path:
    return paths.data_dir() / "apps" / app_id


def _state_file(app_id: str) -> Path:
    return app_dir(app_id) / "nexus-app.json"


def installed_ids() -> list[str]:
    base = paths.data_dir() / "apps"
    return sorted(p.name for p in base.iterdir() if (p / "nexus-app.json").exists()) if base.exists() else []


def compose_files(app: AppDefinition) -> list[Path]:
    d = app_dir(app.id)
    files = []
    if app.deployment and app.deployment.upstream_compose:
        files.append(d / RELEASE_DIR / app.deployment.upstream_compose)
    files += [
        d / Path(f).name for f in (app.deployment.files if app.deployment else []) if f.endswith((".yaml", ".yml"))
    ]
    if confinement.enabled(d):
        files.append(confinement.path(d))  # the user turned AppArmor/SELinux off for this app
    override = d / OVERRIDE_FILE
    if override.is_file():
        files.append(override)  # the user's changes from the Compose editor; updates keep it
    return files


def _write_confinement(app: AppDefinition, env_path: Path, relax: bool) -> None:
    d = app_dir(app.id)
    confinement.write(d, [], False)  # list the services without the old file
    if relax:
        names = compose.services(app.deployment.project, compose_files(app), env_path, all_profiles=True)
        if not names:
            raise NexusError(f"cannot list the services of {app.name}", hint="docker compose config --services")
        confinement.write(d, names, True)


DIGEST_RE = re.compile(r"^[a-z0-9][a-z0-9._/:-]*@sha256:[0-9a-f]{64}$")
DOCKER_SOCKETS = ("/var/run/docker.sock", "/run/docker.sock")


def release_problems(config: dict, release_dir: Path) -> list[str]:
    """What an image release's merged Compose configuration does that NexusOS does not run.

    Images must be pulled and pinned by digest (the release commit then fixes exactly what
    runs), nothing is built, the Docker socket is never mounted, and no writable bind mount
    points into the release directory (it is replaced on update: data belongs in volumes).
    """
    problems = []
    release_dir = release_dir.resolve()
    for name, svc in sorted((config.get("services") or {}).items()):
        if svc.get("build"):
            problems.append(f"{name}: builds an image (releases pull images only)")
        image = str(svc.get("image") or "")
        if not DIGEST_RE.match(image):
            problems.append(f"{name}: image {image or '(none)'} is not pinned by digest (name:tag@sha256:...)")
        if svc.get("privileged"):
            problems.append(f"{name}: runs privileged")
        for vol in svc.get("volumes") or []:
            if not isinstance(vol, dict) or vol.get("type") != "bind":
                continue
            source = str(vol.get("source") or "")
            if source in DOCKER_SOCKETS or source.endswith("/docker.sock"):
                problems.append(f"{name}: mounts the Docker socket")
            elif not vol.get("read_only") and Path(source).resolve().is_relative_to(release_dir):
                problems.append(f"{name}: writes into the release directory ({source}); use a named volume")
    return problems


def _check_release(app: AppDefinition, files: list[Path], env_path: Path) -> None:
    if not app.deployment.source_repo:
        return
    problems = release_problems(
        compose.resolved(app.deployment.project, files, env_path), app_dir(app.id) / RELEASE_DIR
    )
    if problems:
        raise NexusError(
            f"{app.name} release {app.deployment.source_ref[:12]} cannot be deployed",
            hint="; ".join(problems),
        )


def unprivileged_port_start() -> int:
    """The lowest port an unprivileged process (rootless Docker) may bind: 1024 by default."""
    try:
        return int(Path("/proc/sys/net/ipv4/ip_unprivileged_port_start").read_text().strip())
    except (OSError, ValueError):
        return 1024


def privileged_port_problems(config: dict, start: int | None = None) -> list[str]:
    """Published host ports rootless Docker cannot bind (they fail only once containers start)."""
    start = unprivileged_port_start() if start is None else start
    problems = []
    for name, svc in sorted((config.get("services") or {}).items()):
        if "nexus-off" in (svc.get("profiles") or []):
            continue
        for port in svc.get("ports") or []:
            published = str(port.get("published") or "").split("-")[0]
            if published.isdigit() and 0 < int(published) < start:
                problems.append(
                    f"{name} publishes port {published}, below {start}: rootless Docker cannot use it; "
                    "choose a port of 1024 or more"
                )
    return problems


def _check_ports(app: AppDefinition, files: list[Path], env_path: Path) -> None:
    problems = privileged_port_problems(compose.resolved(app.deployment.project, files, env_path))
    if problems:
        raise NexusError(f"{app.name} cannot be deployed", hint="; ".join(problems))


def added_problems(config: dict) -> list[str]:
    """What the merged configuration of an added (or edited) application does that NexusOS
    never runs: privileged or host-namespace containers, the Docker socket, ports beyond
    loopback. Services left out (profile nexus-off) are not started and not checked."""
    problems = []
    for name, svc in (config.get("services") or {}).items():
        if "nexus-off" in (svc.get("profiles") or []):
            continue
        if svc.get("privileged"):
            problems.append(f"{name} runs privileged")
        for key in ("network_mode", "pid", "ipc"):
            if str(svc.get(key, "")) == "host":
                problems.append(f"{name} uses {key}: host")
        for vol in svc.get("volumes") or []:
            if str(vol.get("source", "")).rstrip("/").endswith(("docker.sock", "podman.sock", "containerd.sock")):
                problems.append(f"{name} mounts the Docker socket")
        for port in svc.get("ports") or []:
            if port.get("published") and str(port.get("host_ip", "")) not in ("127.0.0.1", "::1"):
                problems.append(f"{name} publishes port {port.get('published')} beyond 127.0.0.1")
    return problems


def _check_added(app: AppDefinition, files: list[Path], env_path: Path) -> None:
    if app.origin == "builtin":
        return
    problems = added_problems(compose.resolved(app.deployment.project, files, env_path))
    if problems:
        raise NexusError(f"{app.name} cannot be deployed", hint="; ".join(problems) + " (edit the application)")


def _project_ports(app: AppDefinition) -> set[int]:
    if not app.deployment or not app.deployment.project:
        return set()
    from nexus_core.docker import DockerClient

    try:
        return DockerClient(timeout=3).project_ports(app.deployment.project)
    except Exception:  # no Docker yet: nothing of ours can hold a port
        return set()


def _port_listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def port_conflicts(app: AppDefinition, root: Path | None = None) -> list[str]:
    """Other installed applications whose registry entry publishes one of *app*'s host ports
    (e.g. the separate Open WebUI on 3000 after it became part of Nexus AI)."""
    mine = {p.host_port for p in effective(app).ports}
    replaced = {r.app for r in app.replaces}
    out = []
    for other_id in installed_ids():
        if other_id == app.id or other_id in replaced:
            continue
        try:
            other = get(other_id, root)
        except NexusError:
            continue
        shared = sorted(mine & {p.host_port for p in other.ports})
        if shared:
            ports = ", ".join(map(str, shared))
            out.append(f"{other.name} uses port {ports}: uninstall it first (its data volumes are kept)")
    return out


def check_dependencies(app: AppDefinition, components: list[str] | None = None) -> list[str]:
    taken_by_replaced: set[int] = set()
    for other_id in replaced_installed(app):
        with contextlib.suppress(NexusError):
            taken_by_replaced |= {p.host_port for p in get(other_id).ports}
    app = effective(app, components)
    problems = port_conflicts(app)
    if not app.installable:
        problems.append(f"{app.name} is {app.status}: {app.status_reason}")
    if runner.which("docker") is None:
        problems.append("Docker Engine is not installed (Development Workstation or Private Cloud Host profile)")
    elif not runner.run(["docker", "compose", "version"], timeout=10).ok:
        problems.append("Docker Compose plugin missing (docker-compose-v2)")
    if app.deployment and app.deployment.source_repo and runner.which("git") is None:
        problems.append("git is required to fetch the application source")
    for port in app.dependencies.host_ports_listening:
        if port == 3389 and "xrdp-loopback" in app.dependencies.host_setup:
            continue  # Install sets up xrdp itself (host_setup.plan)
        if not _port_listening(port):
            problems.append(f"required host service on port {port} is not listening")
    seen: dict[int, str] = {}
    leftover = _project_ports(app) if app.ports else set()
    for port in app.ports:
        if port.host_port in seen:
            problems.append(f"{port.name} and {seen[port.host_port]} cannot both use port {port.host_port}")
        seen[port.host_port] = port.name
        if (
            _port_listening(port.host_port)
            and app.id not in installed_ids()
            and port.host_port not in taken_by_replaced
            and port.host_port not in leftover
        ):
            change = ": choose another port below" if port.env else ""
            problems.append(f"port {port.host_port} ({port.name}) is already in use{change}")
    for dep in app.dependencies.applications:
        if dep not in installed_ids():
            problems.append(f"requires application {dep}")
    return problems


def _generate(kind: str) -> str:
    if kind == "password":
        return secrets.token_urlsafe(18)
    if kind == "hex16":
        return secrets.token_hex(16)
    if kind == "hex32":
        return secrets.token_hex(32)
    return secrets.token_urlsafe(32)


def _fits(field, value: str) -> bool:
    return field.length is None or len(value) == field.length


def config_keys(app: AppDefinition) -> set[str]:
    """The variables a user may set: the registry's configuration and the port variables."""
    return {f.key for f in app.config} | {p.env for p in app.ports if p.env}


def build_env(
    app: AppDefinition, overrides: dict[str, str] | None = None, existing: dict[str, str] | None = None
) -> dict[str, str]:
    overrides = overrides or {}
    existing = existing or {}
    env: dict[str, str] = {}
    for field in app.config:
        if field.key in overrides:
            value = str(overrides[field.key])
            if "\n" in value or "\r" in value:
                raise ValidationError(f"{field.key}: the value must be a single line")
            if not _fits(field, value):
                raise ValidationError(f"{field.key} must be exactly {field.length} characters (got {len(value)})")
            if field.required and not value:
                raise ValidationError(f"{app.id}: configuration value {field.key} is required")
            env[field.key] = value
        elif field.key in existing and (_fits(field, existing[field.key]) or field.generate == "none"):
            env[field.key] = existing[field.key]  # keep secrets stable across updates
        elif field.generate != "none":
            env[field.key] = _generate(field.generate)
        elif field.default is not None:
            env[field.key] = field.default
        elif field.required:
            raise ValidationError(f"{app.id}: configuration value {field.key} is required")
    for port in app.ports:
        if not port.env:
            continue
        value = str(overrides.get(port.env, existing.get(port.env, port.host_port))).strip()
        if port_value(value) is None:
            raise ValidationError(f"{port.env}: a port number from {PORT_MIN} to {PORT_MAX} (got {value or 'nothing'})")
        env[port.env] = value
    taken = [env[p.env] for p in app.ports if p.env]
    if len(taken) != len(set(taken)):
        raise ValidationError(f"{app.name}: two ports cannot use the same number")
    unknown = set(overrides) - config_keys(app)
    if unknown:
        raise ValidationError(f"unknown configuration keys: {', '.join(sorted(unknown))}")
    if app.components:  # optional parts: kept across updates; installs before them get the defaults
        env[PROFILES_KEY] = existing.get(PROFILES_KEY, _profiles(app, default_components(app)))
    return env


# ------------------------------------------------------------------ optional components
# A component is a Compose profile (e.g. Open WebUI in Nexus AI). The choice is stored in the
# application's .env as COMPOSE_PROFILES, which docker compose reads for every command, so
# start, stop, update and logs all follow it without extra arguments.
PROFILES_KEY = "COMPOSE_PROFILES"


def default_components(app: AppDefinition) -> list[str]:
    return [c.id for c in app.components if c.default]


def _profiles(app: AppDefinition, enabled: list[str]) -> str:
    return ",".join(c.profile for c in app.components if c.id in enabled)


def _check_components(app: AppDefinition, enabled: list[str] | None) -> list[str]:
    if enabled is None:
        return default_components(app)
    known = {c.id for c in app.components}
    unknown = sorted(set(enabled) - known)
    if unknown:
        raise ValidationError(f"{app.name} has no component {unknown[0]!r}", hint=", ".join(sorted(known)) or "none")
    return [c.id for c in app.components if c.id in enabled]


def enabled_components(app: AppDefinition) -> list[str]:
    """The components an installed application runs (the defaults before it is installed)."""
    if not app.components:
        return []
    if app.id not in installed_ids():
        return default_components(app)
    profiles = _read_env(app_dir(app.id) / ".env").get(PROFILES_KEY)
    if profiles is None:
        return default_components(app)
    on = {p.strip() for p in profiles.split(",") if p.strip()}
    return [c.id for c in app.components if c.profile in on]


def effective(app: AppDefinition, enabled: list[str] | None = None) -> AppDefinition:
    """*app* as deployed with *enabled* components: without the ports and web interface
    (Gateway) of the ones turned off."""
    if not app.components:
        return app
    enabled = enabled_components(app) if enabled is None else enabled
    off = [c for c in app.components if c.id not in enabled]
    if not off:
        return app
    gone_ports = {name for c in off for name in c.ports}
    return app.model_copy(
        update={
            "ports": [p for p in app.ports if p.name not in gone_ports],
            "gateway": None if any(c.gateway for c in off) else app.gateway,
        }
    )


def replaced_installed(app: AppDefinition) -> list[str]:
    """Installed applications that *app* supersedes (removed when it is installed or updated)."""
    installed = set(installed_ids())
    return [r.app for r in app.replaces if r.app in installed]


def replaced_ids(root: Path | None = None) -> set[str]:
    """Registry entries superseded by another application (hidden from the catalogue)."""
    try:
        return {r.app for a in load_registry(root).values() for r in a.replaces}
    except Exception:
        return set()


def _volume_exists(name: str) -> bool:
    return runner.run(["docker", "volume", "inspect", name], timeout=30).ok


def _volume_empty(name: str) -> bool:
    """True for a volume nothing was ever written to (e.g. created by an install whose
    container could not start)."""
    probe = ["docker", "run", "--rm", "-v", f"{name}:/v:ro", BACKUP_IMAGE, "sh", "-c", 'test -z "$(ls -A /v)"']
    return runner.run(probe, timeout=120).ok


def _replace(app: AppDefinition, enabled: list[str], root: Path | None, emit) -> list[tuple[str, str]]:
    """Remove the superseded applications (their data volumes are kept). Returns the volume
    copies to make once our containers exist: (theirs, ours), only into volumes that do not exist
    yet or are empty, so existing Nexus AI chats are never overwritten."""
    copies: list[tuple[str, str]] = []
    for rep in app.replaces:
        if rep.app not in installed_ids():
            continue
        try:
            old = get(rep.app, root)
        except NexusError:
            continue
        emit({"type": "step", "message": f"replacing {old.name}"})
        if rep.component is None or rep.component in enabled:
            for theirs, ours in rep.volumes.items():
                src, dst = f"{old.deployment.project}_{theirs}", f"{app.deployment.project}_{ours}"
                if _volume_exists(src) and (not _volume_exists(dst) or _volume_empty(dst)):
                    copies.append((src, dst))
        uninstall(rep.app, delete_data=False, root=root, on_event=emit)
    return copies


def _copy_volumes(app: AppDefinition, copies: list[tuple[str, str]], files: list[Path], env_path: Path, emit) -> None:
    """Copy the replaced application's data into the new volumes (with our containers stopped)."""
    if not copies:
        return
    emit({"type": "step", "message": "moving the data of the replaced application"})
    compose.run_action(app.deployment.project, files, "stop", env_path)
    for src, dst in copies:
        emit({"type": "log", "line": f"copying volume {src} -> {dst}"})
        result = runner.run(
            [
                "docker",
                "run",
                "--rm",
                "-v",
                f"{src}:/from:ro",
                "-v",
                f"{dst}:/to",
                BACKUP_IMAGE,
                "sh",
                "-c",
                "cp -a /from/. /to/",
            ],
            timeout=3600,
        )
        if not result.ok:
            emit({"type": "log", "line": f"could not copy {src}: {redact_text(result.stderr.strip())[-300:]}"})
    compose.run_action(app.deployment.project, files, "up", env_path)


def set_components(app_id: str, enabled: list[str], root: Path | None = None, on_event=None) -> AppState:
    """Turn optional components on or off and recreate the application accordingly."""
    emit = on_event or (lambda event: None)
    app = _require_installed(app_id, root)
    _deployment(app)
    enabled = _check_components(app, enabled)
    before = enabled_components(app)
    files = compose_files(app)
    env_path = app_dir(app.id) / ".env"

    def log(line: str) -> None:
        emit({"type": "log", "line": line})

    turned_off = [c for c in app.components if c.id in before and c.id not in enabled]
    turned_on = [c for c in app.components if c.id in enabled and c.id not in before]
    if turned_on:
        busy = [
            f"port {p.host_port} ({p.name}) is already in use"
            for p in effective(app, enabled).ports
            if p.name in {n for c in turned_on for n in c.ports}
            and _port_listening(p.host_port)
            and not replaced_installed(app)
        ]
        if busy:
            raise DependencyMissingError(f"cannot turn on {turned_on[0].label}", hint="; ".join(busy))
    copies = _replace(app, enabled, root, emit) if turned_on else []
    env = _read_env(env_path)
    env[PROFILES_KEY] = _profiles(app, enabled)
    compose.write_env_file(env_path, env)
    for comp in turned_off:
        emit({"type": "step", "message": f"removing {comp.label}"})
        compose.remove_services(app.deployment.project, files, env_path, comp.services, on_line=log)
        if comp.gateway and exposure(app.id).get("mode", "local") != "local":
            state = json.loads(_state_file(app.id).read_text())
            state["exposure"] = {"mode": "local", "hostname": ""}
            _state_file(app.id).write_text(json.dumps(state))
            log("access set to this computer only; delete the route in Gateway to stop serving it")
    emit({"type": "step", "message": "starting"})
    compose.run_action(app.deployment.project, files, "up", env_path, on_line=log)
    _copy_volumes(app, copies, files, env_path, emit)
    _ensure_loopback_only(effective(app, enabled), files, env_path)
    emit({"type": "step", "message": "checking"})
    wait_for(app, "running", 120, emit)
    record_op(app.id, "components", "ok")
    return status(app.id, root)


def _read_env(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    pairs = (line.split("=", 1) for line in path.read_text().splitlines() if "=" in line and not line.startswith("#"))
    return {key.strip(): compose.env_unquote(value) for key, value in pairs}


# An application's release branch holds only these; nothing else is ever kept on disk.
RELEASE_DIR = "release"
LEGACY_SOURCE_DIR = "src"  # full source checkouts from NexusOS versions that built images
RELEASE_FILES = (".env.example", "README.md", "LICENSE", "config")


def _fetch_release(app: AppDefinition, app_path: Path) -> None:
    """Download the pinned release commit and keep only its release files (compose file,
    .env.example, README.md, LICENSE, config/) in *app_path*/release. No source code, no
    git history: the temporary checkout is deleted, as is any source tree from older versions."""
    dep = _deployment(app)
    if not dep.source_repo or not dep.source_ref or not dep.upstream_compose:
        raise NexusError(f"{app.name} has no pinned release")
    work = app_path / ".fetch"
    target = app_path / RELEASE_DIR
    for old in (work, app_path / LEGACY_SOURCE_DIR):
        if old.exists():
            shutil.rmtree(old)
    work.mkdir(parents=True)
    try:
        steps = [
            ["git", "init", "-q", str(work)],
            ["git", "-C", str(work), "fetch", "-q", "--depth", "1", dep.source_repo, dep.source_ref],
            ["git", "-C", str(work), "checkout", "-q", "FETCH_HEAD"],
        ]
        for cmd in steps:
            result = runner.run(cmd, timeout=600)
            if not result.ok:
                raise NexusError(f"downloading the {app.name} release failed", hint=runner.first_line(result.stderr))
        if not (work / dep.upstream_compose).is_file():
            raise NexusError(f"the {app.name} release has no {dep.upstream_compose}")
        if target.exists():
            shutil.rmtree(target)
        target.mkdir()
        for name in (dep.upstream_compose, *RELEASE_FILES):
            src = work / name
            if src.is_symlink():
                continue
            if src.is_dir():
                shutil.copytree(src, target / name, symlinks=False)
            elif src.is_file():
                shutil.copy2(src, target / name)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _listen_addresses(port: int) -> list[str]:
    """Local addresses of TCP listeners on *port* (``ss`` sees every user's sockets)."""
    result = runner.run(["ss", "-ltnH", f"sport = :{port}"], timeout=10)
    addresses = []
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) >= 4:
            addresses.append(fields[3].rsplit(":", 1)[0].strip("[]"))
    return addresses


def _is_loopback(address: str) -> bool:
    return address.startswith(("127.", "::ffff:127.")) or address == "::1"


def _ensure_loopback_only(app: AppDefinition, files: list[Path], env_path: Path, seconds: float = 5.0) -> None:
    """Stop *app* if one of its ports listens beyond loopback (rootless Docker's pasta network
    does that for "127.0.0.1:PORT"): the registry promises loopback, the Gateway is for the LAN."""
    if runner.which("ss") is None:
        return
    for port in app.ports:
        deadline = time.monotonic() + seconds
        addresses = _listen_addresses(port.host_port)
        while not addresses and time.monotonic() < deadline:
            time.sleep(0.5)
            addresses = _listen_addresses(port.host_port)
        exposed = [a for a in addresses if not _is_loopback(a)]
        if exposed:
            compose.run_action(app.deployment.project, files, "stop", env_path)
            raise NexusError(
                f"{app.name} was stopped: port {port.host_port} was open on {exposed[0]} (your whole network), "
                "not only on 127.0.0.1",
                hint="rootless Docker on the pasta network does this; Install switches it to slirp4netns "
                f"(see {host_setup.ROOTLESS_DOCS})",
            )


def install_plan(
    app: AppDefinition, components: list[str] | None = None, config: dict[str, str] | None = None
) -> tuple[list[str], host_setup.HostPlan]:
    """(blocking problems, host preparation Install would do) for the confirmation, with the
    host ports chosen in *config*."""
    app = with_ports(app, {k: str(v) for k, v in (config or {}).items()})
    plan = host_setup.plan(app)
    return check_dependencies(app, components) + plan.blockers, plan


def _wait_listening(port: int, seconds: float = 20.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if _port_listening(port):
            return True
        time.sleep(0.5)
    return False


def install(
    app_id: str,
    config: dict[str, str] | None = None,
    root: Path | None = None,
    on_event=None,
    models: list[str] | None = None,
    components: list[str] | None = None,
    relax_confinement: bool = False,
) -> AppState:
    """Install *app_id* (with AppArmor/SELinux confinement off when *relax_confinement*,
    which the user chose explicitly) with the optional *components* (default: the registry's defaults),
    first preparing the host as host_setup.plan describes (the caller showed that plan to the
    user and got a confirmation), replacing superseded applications, then download the chosen
    *models* for applications with a model API (Ollama)."""
    emit = on_event or (lambda event: None)

    def step(message: str) -> None:
        emit({"type": "step", "message": message})

    config = {k: str(v) for k, v in (config or {}).items()}
    app = with_ports(get(app_id, root), config)
    models = _check_models(app, models)
    components = _check_components(app, components)
    step("checking requirements")
    problems, plan = install_plan(app, components)
    if problems:
        raise DependencyMissingError(f"cannot install {app.name}", hint="; ".join(problems))
    _deployment(app)
    if plan.needed:
        host_setup.apply(plan, emit)
    for port in app.dependencies.host_ports_listening:
        step(f"waiting for the host service on port {port}")
        if not _wait_listening(port):
            raise DependencyMissingError(
                f"required host service on port {port} is not listening",
                hint="systemctl status xrdp" if port == 3389 else None,
            )
    if plan.rdp_host and any(f.key == "RDP_HOST" for f in app.config):
        config.setdefault("RDP_HOST", plan.rdp_host)
    d = app_dir(app.id)
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    src = files_dir(app, root)
    for rel in app.deployment.files:
        shutil.copyfile(src / rel, d / Path(rel).name)
    if app.deployment.source_repo:
        step(f"downloading the release files ({app.deployment.source_ref[:12]})")
        _fetch_release(app, d)
    env_path = d / ".env"
    env = build_env(app, config, _read_env(env_path))
    if app.components:
        env[PROFILES_KEY] = _profiles(app, components)
    compose.write_env_file(env_path, env)
    if relax_confinement:
        step("turning AppArmor/SELinux confinement off for this application (your choice)")
    _write_confinement(app, env_path, relax_confinement)
    files = compose_files(app)
    ok, message = compose.validate(app.deployment.project, files, env_path)
    if not ok:
        raise NexusError(f"{app.name} deployment definition is invalid", hint=message)
    _check_release(app, files, env_path)
    _check_added(app, files, env_path)
    _check_ports(app, files, env_path)
    copies = _replace(app, components, root, emit)
    step("downloading and starting the containers")
    compose.run_action(
        app.deployment.project,
        files,
        "up",
        env_path,
        on_line=(lambda line: emit({"type": "log", "line": line})) if on_event else None,
    )
    _copy_volumes(app, copies, files, env_path, emit)
    step("checking that the ports listen on 127.0.0.1 only")
    _ensure_loopback_only(effective(app, components), files, env_path)
    # installed from here on: a failed model download leaves a working application
    _state_file(app.id).write_text(
        json.dumps(
            {"id": app.id, "version": app.version, "installed_at": time.time(), "source_ref": app.deployment.source_ref}
        )
    )
    if models:
        _pull_models(app, models, emit)
    step("done")
    return status(app.id, root)


# ------------------------------------------------------------------ models (Ollama API)
def _check_models(app: AppDefinition, names: list[str] | None) -> list[str]:
    names = list(dict.fromkeys(names or []))
    if names and not app.models:
        raise ValidationError(f"{app.name} has no models to download")
    for name in names:
        if not MODEL_NAME_RE.match(name):
            raise ValidationError(f"invalid model name {name!r}")
    return names


def _wait_model_api(app: AppDefinition, seconds: float = 60.0, transport=None) -> None:
    deadline = time.monotonic() + seconds
    while True:
        try:
            with httpx.Client(timeout=3, transport=transport) as client:
                if client.get(app.models.api + "/api/version").status_code == 200:
                    return
        except httpx.HTTPError:
            pass
        if time.monotonic() > deadline:
            raise NexusError(f"{app.name} API did not answer on {app.models.api}", hint=f"nexus apps logs {app.id}")
        time.sleep(1)


def _pull_models(app: AppDefinition, names: list[str], emit, transport=None, cancel=None) -> None:
    _wait_model_api(app, transport=transport)
    for i, name in enumerate(names, 1):
        emit({"type": "step", "message": f"downloading model {name} ({i} of {len(names)})"})
        last_status = None
        for event in ollama.pull(name, endpoint=app.models.api, transport=transport, cancel=cancel):
            status_text = event.get("status", "")
            total, completed = event.get("total") or 0, event.get("completed") or 0
            if total:
                emit(
                    {
                        "type": "progress",
                        "percent": int(completed * 100 / total),
                        "message": f"{name}: {completed / 1e9:.2f} of {total / 1e9:.2f} GB",
                    }
                )
            # one log line per phase ("pulling <digest>", "verifying sha256 digest", "success")
            if status_text and status_text != last_status:
                emit({"type": "log", "line": f"{name}: {status_text}"})
                last_status = status_text


def installed_models(app_id: str, root: Path | None = None, transport=None) -> list[str]:
    """Names of the models the application has (empty while it is stopped)."""
    app = get(app_id, root)
    if not app.models or app_id not in installed_ids():
        return []
    try:
        return [m.name for m in ollama.list_models(endpoint=app.models.api, transport=transport)]
    except (httpx.HTTPError, ValueError):
        return []


def set_models(
    app_id: str,
    add: list[str],
    remove: list[str],
    root: Path | None = None,
    on_event=None,
    transport=None,
) -> list[str]:
    """Download *add* and delete *remove* (the user confirmed both lists); returns the models now present."""
    emit = on_event or (lambda event: None)
    app = _require_installed(app_id, root)
    add, remove = _check_models(app, add), _check_models(app, remove)
    if set(add) & set(remove):
        raise ValidationError("a model cannot be both added and removed")
    _wait_model_api(app, seconds=10, transport=transport)
    for name in remove:
        emit({"type": "step", "message": f"removing model {name}"})
        ollama.delete(name, endpoint=app.models.api, transport=transport)
        emit({"type": "log", "line": f"{name}: removed"})
    if add:
        _pull_models(app, add, emit, transport=transport)
    emit({"type": "step", "message": "done"})
    return installed_models(app_id, root, transport=transport)


def _require_installed(app_id: str, root: Path | None) -> AppDefinition:
    app = get(app_id, root)
    if app_id not in installed_ids():
        raise NexusError(f"{app.name} is not installed", hint=f"nexus apps install {app_id}")
    return app


PHASES = {"start": "starting", "stop": "stopping", "restart": "restarting"}


def _ps(app: AppDefinition) -> list[dict]:
    try:
        return container_rows(compose.ps(app.deployment.project, compose_files(app), app_dir(app.id) / ".env"))
    except (NexusError, ValidationError):
        return []


def _failure_hint(app: AppDefinition, rows: list[dict]) -> str:
    """The last log lines of the first failed container (redacted), as the error's hint."""
    bad = next((r for r in rows if r["state"] in ("exited", "dead", "restarting") or r["health"] == "unhealthy"), None)
    if bad is None:
        return ""
    try:
        text = compose.logs(
            app.deployment.project, compose_files(app), app_dir(app.id) / ".env", tail=6, service=bad["name"]
        )
    except (NexusError, ValidationError):
        text = ""
    lines = [line for line in text.splitlines() if line.strip()][-4:]
    return f"{bad['name']}: {bad['status'] or bad['state']}" + ("\n" + "\n".join(lines) if lines else "")


def wait_for(app: AppDefinition, target: str, seconds: float = 90.0, emit=None, poll: float = 1.0) -> list[dict]:
    """Watch Docker until the project is *target* ("running" or "stopped"); raise on failure.

    Running: every long-lived container runs and none is unhealthy (a health check still
    "starting" when time is up counts as running). Failed: a container exits with an error,
    keeps restarting, or reports unhealthy."""
    emit = emit or (lambda event: None)
    deadline = time.monotonic() + seconds
    restarting_since: float | None = None
    last = ""
    while True:
        rows = _ps(app)
        state = overall_state(rows)
        summary = ", ".join(f"{r['name']} {r['health'] or r['state']}" for r in rows) or "no containers"
        if summary != last:
            emit({"type": "log", "line": f"docker: {summary}"})
            last = summary
        if target == "stopped" and state in ("stopped", "failed"):
            return rows
        if target == "running":
            if state == "running":
                return rows
            if state in ("failed", "unhealthy"):
                raise NexusError(f"{app.name} failed to start ({state})", hint=_failure_hint(app, rows))
            if state == "restarting":
                restarting_since = restarting_since or time.monotonic()
                if time.monotonic() - restarting_since > 15:
                    raise NexusError(f"{app.name} keeps restarting", hint=_failure_hint(app, rows))
            else:
                restarting_since = None
        if time.monotonic() >= deadline:
            if target == "running" and state == "starting":
                emit({"type": "log", "line": "docker: health check still starting; the containers run"})
                return rows
            raise NexusError(
                f"{app.name} did not become {target} within {int(seconds)} s ({state})", hint=_failure_hint(app, rows)
            )
        time.sleep(poll)


def action(app_id: str, verb: str, root: Path | None = None, on_event=None, wait: float = 90.0) -> AppState:
    """Start, stop or restart, then follow Docker until the containers really are running or
    stopped. Progress: steps "starting"/"stopping"/"restarting", "checking", then the compose
    output and container states as log lines. The outcome is kept as the last operation."""
    app = _require_installed(app_id, root)
    if verb not in PHASES:
        raise ValidationError(f"unsupported action {verb!r}")
    _deployment(app)
    emit = on_event or (lambda event: None)
    files, env_path = compose_files(app), app_dir(app.id) / ".env"
    try:
        emit({"type": "step", "message": PHASES[verb]})
        compose.run_action(
            app.deployment.project, files, verb, env_path, on_line=lambda line: emit({"type": "log", "line": line})
        )
        if verb != "stop":
            _ensure_loopback_only(app, files, env_path)
        emit({"type": "step", "message": "checking"})
        wait_for(app, "stopped" if verb == "stop" else "running", wait, emit)
    except NexusError as exc:
        record_op(app_id, verb, "failed", f"{exc}" + (f": {exc.hint}" if getattr(exc, "hint", None) else ""))
        raise
    record_op(app_id, verb, "ok")
    return status(app_id, root)


def settings(app_id: str, root: Path | None = None) -> list[dict]:
    """The application's configuration as stored in its .env; secret values are not returned."""
    app = _require_installed(app_id, root)
    return _settings(app, _read_env(app_dir(app.id) / ".env"), root)


def signin(app_id: str, root: Path | None = None) -> dict | None:
    """The username and password(s) to sign in to the application with (contract.signin), read
    from its .env when the user asks for them; None when the application declares none. The
    caller shows or copies them and keeps nothing (never in page data, logs or the activity)."""
    app = _require_installed(app_id, root)
    s = app.contract.signin
    if s is None:
        return None
    env = _read_env(app_dir(app.id) / ".env")
    return {
        "username": (env.get(s.username_key, "") if s.username_key else "") or s.username,
        "password": env.get(s.password_key, ""),
        "first_run_only": s.first_run_only,
        "extra": [{"label": e.label, "value": env.get(e.key, "")} for e in s.extra],
    }


def install_settings(app: AppDefinition, root: Path | None = None) -> list[dict]:
    """The settings an install would write (defaults; secrets are generated unless typed)."""
    return _settings(app, {}, root)


PORT_LABELS = {"web": "Web interface", "api": "API", "tls": "HTTPS"}


def port_label(port) -> str:
    return port.label or PORT_LABELS.get(port.name, port.name.upper())


def port_status(app: AppDefinition, config: dict[str, str] | None = None, root: Path | None = None) -> dict[str, dict]:
    """Per port variable: {port, state, suggest} with the ports chosen in *config*.

    state: "free", "busy" (something listens there or another installed application publishes
    it), "invalid" or "duplicate"; *suggest* is the next free port for a busy one. An installed
    application's own current ports count as free."""
    config = {k: str(v) for k, v in (config or {}).items()}
    installed = app.id in installed_ids()
    own = {p.host_port for p in app.ports} if installed else set()
    own |= _project_ports(app)  # left behind by a failed install: replaced by the next one
    replaced = {r.app for r in app.replaces}
    taken: set[int] = set()
    for other_id in installed_ids():
        if other_id != app.id and other_id not in replaced:
            with contextlib.suppress(NexusError):
                taken |= {p.host_port for p in get(other_id, root).ports}
    chosen = with_ports(app, config)
    numbers = [p.host_port for p in chosen.ports]

    def busy(port: int) -> bool:
        return port not in own and (port in taken or _port_listening(port))

    out: dict[str, dict] = {}
    for p in chosen.ports:
        if not p.env:
            continue
        raw = config.get(p.env, str(p.host_port)).strip()
        entry = {"port": p.host_port, "state": "free", "suggest": None}
        if port_value(raw) is None:
            entry["state"] = "invalid"
        elif numbers.count(p.host_port) > 1:
            entry["state"] = "duplicate"
        elif busy(p.host_port):
            entry["state"] = "busy"
            candidate = p.host_port + 1
            while candidate <= PORT_MAX and candidate < p.host_port + 200:
                if candidate not in numbers and not busy(candidate):
                    entry["suggest"] = candidate
                    break
                candidate += 1
        out[p.env] = entry
    return out


def _settings(app: AppDefinition, current: dict[str, str], root: Path | None = None) -> list[dict]:
    defaults = {p.name: p.host_port for p in get(app.id, root, deployed=False).ports} if app.ports else {}
    out = [
        {
            "key": p.env,
            "label": port_label(p),
            "description": "",
            "port": p.name,
            "secret": False,
            "value": current.get(p.env, str(p.host_port)),
            "is_set": True,
            "default": str(defaults.get(p.name, p.host_port)),
            "generated": False,
            "length": None,
            "required": True,
        }
        for p in app.ports
        if p.env
    ]
    for field in app.config:
        value = current.get(field.key)
        out.append(
            {
                "label": field.label,
                "key": field.key,
                "description": field.description,
                "secret": field.secret,
                "value": None if field.secret else value,
                "is_set": bool(value),
                "default": field.default,
                "generated": field.generate != "none",
                "length": field.length,
                "required": field.required,
            }
        )
    return out


def configure(
    app_id: str,
    values: dict[str, str] | None = None,
    reset: list[str] | None = None,
    root: Path | None = None,
) -> AppState:
    """Change configuration values and recreate the containers with them.

    *values* sets keys (an empty string clears an optional value); *reset* returns keys to
    their default or generates a new secret. Only the keys the registry declares can be set:
    those are the variables the application's Compose files read.
    """
    app = _require_installed(app_id, root)
    _deployment(app)
    values = {k: str(v) for k, v in (values or {}).items()}
    reset = list(reset or [])
    known = config_keys(app)
    unknown = (set(values) | set(reset)) - known
    if unknown:
        raise ValidationError(
            f"unknown configuration keys: {', '.join(sorted(unknown))}",
            hint=f"{app.name} reads: {', '.join(sorted(known))}",
        )
    env_path = app_dir(app.id) / ".env"
    current = _read_env(env_path)
    existing = {k: v for k, v in current.items() if k not in reset}
    env = build_env(get(app.id, root, deployed=False), values, existing)
    mine = {p.host_port for p in app.ports}
    busy = [
        f"port {env[p.env]} is already in use"
        for p in app.ports
        if p.env and int(env[p.env]) not in mine and _port_listening(int(env[p.env]))
    ]
    if busy:
        raise DependencyMissingError(f"cannot change {app.name} settings", hint="; ".join(busy))
    compose.write_env_file(env_path, env)
    app = get(app.id, root)  # with the new ports
    files = compose_files(app)
    # "up" recreates the containers whose configuration changed; restart would keep the old values
    compose.run_action(app.deployment.project, files, "up", env_path)
    _ensure_loopback_only(effective(app), files, env_path)
    return status(app.id, root)


def confinement_state(app_id: str) -> dict:
    """For the toggle: whether it is off for *app_id* and what Docker here would turn off."""
    info = confinement.docker_security()
    return {"relaxed": confinement.enabled(app_dir(app_id)), "text": confinement.describe(info), **info}


def set_confinement(app_id: str, relax: bool, root: Path | None = None, on_event=None) -> AppState:
    """Turn AppArmor/SELinux confinement off (*relax*) or back on for an installed application
    and recreate its containers (data volumes are kept)."""
    emit = on_event or (lambda event: None)
    app = _require_installed(app_id, root)
    env_path = app_dir(app.id) / ".env"
    emit({"type": "step", "message": ("turning confinement off" if relax else "turning confinement back on")})
    _write_confinement(app, env_path, relax)
    files = compose_files(app)
    ok, message = compose.validate(app.deployment.project, files, env_path)
    if not ok:
        _write_confinement(app, env_path, not relax)
        raise NexusError(f"{app.name} deployment definition is invalid", hint=message)
    compose.run_action(
        app.deployment.project, files, "up", env_path, on_line=lambda line: emit({"type": "log", "line": line})
    )
    record_op(app.id, "confinement", "ok", "AppArmor/SELinux off" if relax else "AppArmor/SELinux on")
    return status(app.id, root)


def update(app_id: str, root: Path | None = None, on_event=None) -> AppState:
    """Re-deploy at the version pinned in the current registry (new release files, pulled
    images): steps "pulling", "recreating", "checking"; the outcome is the last operation."""
    try:
        state = _update(app_id, root, on_event or (lambda event: None))
    except NexusError as exc:
        if app_id in installed_ids():
            record_op(app_id, "update", "failed", f"{exc}" + (f": {exc.hint}" if getattr(exc, "hint", None) else ""))
        raise
    record_op(app_id, "update", "ok")
    return state


def _update(app_id: str, root: Path | None, emit) -> AppState:
    app = _require_installed(app_id, root)
    _deployment(app)
    conflicts = port_conflicts(app, root)
    if conflicts:
        raise DependencyMissingError(f"cannot update {app.name}", hint="; ".join(conflicts))

    def log(line: str) -> None:
        emit({"type": "log", "line": line})

    # fixed host steps added since the install (xrdp starting Plasma): applied on update too
    if "xrdp-loopback" in app.dependencies.host_setup and not host_setup.xrdp_starts_plasma():
        host_setup.apply(host_setup.HostPlan(xrdp_loopback=True), emit)

    d = app_dir(app.id)
    src = files_dir(app, root)
    for rel in app.deployment.files:
        shutil.copyfile(src / rel, d / Path(rel).name)
    state = json.loads(_state_file(app.id).read_text())
    if app.deployment.source_repo and (
        state.get("source_ref") != app.deployment.source_ref
        or not (d / RELEASE_DIR).exists()
        or (d / LEGACY_SOURCE_DIR).exists()
    ):
        emit({"type": "step", "message": "downloading the release files"})
        _fetch_release(app, d)
    env_path = d / ".env"
    compose.write_env_file(env_path, build_env(app, None, _read_env(env_path)))
    files = compose_files(app)
    _check_release(app, files, env_path)
    _check_added(app, files, env_path)
    copies = _replace(app, enabled_components(app), root, emit)
    emit({"type": "step", "message": "pulling"})
    compose.run_action(app.deployment.project, files, "pull", env_path, on_line=log)
    emit({"type": "step", "message": "recreating"})
    compose.run_action(app.deployment.project, files, "up", env_path, on_line=log)
    _copy_volumes(app, copies, files, env_path, emit)
    _ensure_loopback_only(effective(app), files, env_path)
    emit({"type": "step", "message": "checking"})
    wait_for(app, "running", 120, emit)
    state.update(version=app.version, source_ref=app.deployment.source_ref, updated_at=time.time())
    _state_file(app.id).write_text(json.dumps(state))
    return status(app.id, root)


def uninstall(app_id: str, delete_data: bool = False, root: Path | None = None, on_event=None) -> None:
    app = _require_installed(app_id, root)
    _deployment(app)
    emit = on_event or (lambda event: None)
    emit({"type": "step", "message": "removing containers" + (" and volumes" if delete_data else "")})
    # By project name only: works for any release, and for installs from older NexusOS versions.
    compose.run_action(
        app.deployment.project,
        [],
        "down-volumes" if delete_data else "down",
        on_line=lambda line: emit({"type": "log", "line": line}),
    )
    emit({"type": "step", "message": "removing the deployment" if delete_data else "keeping data and settings"})
    if delete_data:
        shutil.rmtree(app_dir(app.id))
    else:
        _state_file(app.id).unlink()
        _op_file(app.id).unlink(missing_ok=True)
        legacy = app_dir(app.id) / LEGACY_SOURCE_DIR
        if legacy.exists():
            shutil.rmtree(legacy)


def health(app: AppDefinition, transport: httpx.BaseTransport | None = None) -> str:
    if not app.health:
        return "unknown"
    try:
        with httpx.Client(timeout=3, transport=transport) as client:
            response = client.get(app.health.url)
        return "healthy" if response.status_code == app.health.expect_status else f"unhealthy ({response.status_code})"
    except httpx.HTTPError:
        return "unreachable"


def status(app_id: str, root: Path | None = None) -> AppState:
    app = get(app_id, root)
    if app_id not in installed_ids():
        return AppState(id=app_id, installed=False)
    state = json.loads(_state_file(app_id).read_text())
    _deployment(app)
    rows = _ps(app)
    overall = overall_state(rows)
    urls = [f"http://127.0.0.1:{p.host_port}" for p in effective(app).ports]
    return AppState(
        id=app_id,
        installed=True,
        version=state.get("version"),
        installed_at=state.get("installed_at"),
        status=overall,
        services=rows,
        health=health(app) if any(r["state"] == "running" for r in rows) else None,
        urls=urls,
        last_op=last_op(app_id),
        checked_at=time.time(),
    )


def logs(app_id: str, tail: int = 200, root: Path | None = None, service: str | None = None) -> str:
    app = _require_installed(app_id, root)
    _deployment(app)
    return compose.logs(app.deployment.project, compose_files(app), app_dir(app_id) / ".env", tail, service)


def redeploy(app_id: str, root: Path | None = None, on_event=None) -> AppState:
    """Apply changed Compose files (the editor's override): ``up -d`` recreates what changed,
    keeps volumes, re-checks the loopback rule and waits for the containers."""
    app = _require_installed(app_id, root)
    _deployment(app)
    emit = on_event or (lambda event: None)
    files, env_path = compose_files(app), app_dir(app.id) / ".env"
    try:
        emit({"type": "step", "message": "recreating"})
        compose.run_action(
            app.deployment.project, files, "up", env_path, on_line=lambda line: emit({"type": "log", "line": line})
        )
        _ensure_loopback_only(app, files, env_path)
        emit({"type": "step", "message": "checking"})
        wait_for(app, "running", 120, emit)
    except NexusError as exc:
        record_op(app_id, "reconfigure", "failed", f"{exc}" + (f": {exc.hint}" if getattr(exc, "hint", None) else ""))
        raise
    record_op(app_id, "reconfigure", "ok")
    return status(app_id, root)


def follow_logs(app_id: str, on_line, stop, tail: int = 200, root: Path | None = None) -> None:
    """Stream the application's container logs (redacted) until *stop* is set."""
    app = _require_installed(app_id, root)
    _deployment(app)
    compose.follow_logs(app.deployment.project, compose_files(app), app_dir(app_id) / ".env", on_line, stop, tail)


def backup(app_id: str, destination: Path, root: Path | None = None, on_event=None) -> Path:
    """Archive the deployment directory (incl. .env, mode 0600 archive) and named volumes."""
    app = _require_installed(app_id, root)
    _deployment(app)
    emit = on_event or (lambda event: None)
    try:
        archive = _backup(app, destination, emit)
    except (NexusError, OSError) as exc:
        record_op(app_id, "backup", "failed", str(exc))
        raise
    record_op(app_id, "backup", "ok", str(archive))
    return archive


def _backup(app: AppDefinition, destination: Path, emit) -> Path:
    total = len(app.deployment.backup_volumes) + 2
    emit({"type": "step", "message": "archiving configuration"})
    emit({"type": "progress", "percent": int(100 / total)})
    destination.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    work = destination / f"{app.id}-{stamp}"
    work.mkdir(mode=0o700)
    with tarfile.open(work / "config.tar.gz", "w:gz") as tar:
        for item in app_dir(app.id).iterdir():
            if item.name not in (RELEASE_DIR, LEGACY_SOURCE_DIR, ".fetch"):
                tar.add(item, arcname=item.name)
    for i, volume in enumerate(app.deployment.backup_volumes):
        emit({"type": "step", "message": f"backing up volume {volume}"})
        emit({"type": "progress", "percent": int(100 * (i + 1) / total)})
        full = f"{app.deployment.project}_{volume}"
        result = runner.run(
            [
                "docker",
                "run",
                "--rm",
                "-v",
                f"{full}:/data:ro",
                "-v",
                f"{work}:/backup",
                BACKUP_IMAGE,
                "tar",
                "czf",
                f"/backup/volume-{volume}.tar.gz",
                "-C",
                "/data",
                ".",
            ],
            timeout=3600,
        )
        if not result.ok:
            raise NexusError(f"backup of volume {volume} failed", hint=runner.first_line(result.stderr))
    emit({"type": "step", "message": "compressing"})
    emit({"type": "progress", "percent": int(100 * (total - 1) / total)})
    archive = Path(shutil.make_archive(str(work), "gztar", root_dir=work))
    archive.chmod(0o600)
    shutil.rmtree(work)
    return archive


def restore(app_id: str, archive: Path, *, confirmed: bool, root: Path | None = None) -> None:
    """Restore volumes and configuration from :func:`backup` (stops the app; overwrites data)."""
    if not confirmed:
        raise ValidationError("restore overwrites application data and requires confirmation")
    app = _require_installed(app_id, root)
    _deployment(app)
    action(app_id, "stop", root)
    work = archive.parent / (archive.name + ".restore")
    shutil.unpack_archive(str(archive), str(work), "gztar", filter="data")
    with tarfile.open(work / "config.tar.gz") as tar:
        tar.extractall(app_dir(app.id), filter="data")
    for volume in app.deployment.backup_volumes:
        tarball = work / f"volume-{volume}.tar.gz"
        if tarball.exists():
            full = f"{app.deployment.project}_{volume}"
            runner.run(
                [
                    "docker",
                    "run",
                    "--rm",
                    "-v",
                    f"{full}:/data",
                    "-v",
                    f"{work}:/backup:ro",
                    BACKUP_IMAGE,
                    "sh",
                    "-c",
                    f"rm -rf /data/* && tar xzf /backup/volume-{volume}.tar.gz -C /data",
                ],
                timeout=3600,
            )
    shutil.rmtree(work)
    action(app_id, "start", root)


def catalog(root: Path | None = None, include_replaced: bool = False) -> list[tuple[AppDefinition, AppState]]:
    """Registry entries with their state. Superseded entries (installing their successor
    removes them) are left out unless *include_replaced* (the CLI lists everything)."""
    out = []
    hidden = set() if include_replaced else replaced_ids(root)
    for app in load_registry(root).values():
        if app.id in hidden:
            continue
        installed = app.id in installed_ids()
        out.append((app, status(app.id, root) if installed else AppState(id=app.id, installed=False)))
    return out


# ------------------------------------------------------------------ access (deployment target)
# Container ports always stay on 127.0.0.1 (Port model, _ensure_loopback_only). Other machines
# reach an application only through a Gateway route: NGINX on the host, TLS, access rules.
EXPOSURES = {
    "local": "This computer only (127.0.0.1)",
    "lan": "Private network through the Nexus Gateway (HTTPS, LAN addresses only)",
    "external": "Internet through the Nexus Gateway (HTTPS with a public certificate)",
}


def exposure_route(app: AppDefinition, mode: str, hostname: str = "", https: bool = True) -> dict | None:
    """The Gateway route for *mode* (None for "local"), validated; raises ValidationError.

    On the private network *https* False serves plain HTTP (no certificate, no redirect); the
    internet is always HTTPS. External access needs a public DNS name (Let's Encrypt) and an application that has its
    own sign-in: one without authentication (e.g. a bare API) is never offered to the internet."""
    from nexus_core.gateway.model import Route, is_non_public_name

    if mode not in EXPOSURES:
        raise ValidationError(f"unknown access {mode!r}", hint="local, lan or external")
    if mode == "local":
        return None
    if not app.gateway:
        raise ValidationError(f"{app.name} has no web interface to publish; it stays on this computer")
    host = (hostname or app.gateway.suggested_hostname).strip().lower()
    route = {
        "id": app.id,
        "hostname": host,
        "backend_host": "127.0.0.1",
        "backend_port": app.gateway.backend_port,
        "websocket": app.gateway.websocket,
        "path_prefix": app.gateway.path_prefix,
        "tls": "internal-ca" if https else "none",
        "access": "lan",
        "redirect_http": bool(https),
        "app_id": app.id,
        "approved": False,
        "description": f"{app.name} ({'internet' if mode == 'external' else 'private network'})",
    }
    if mode == "external":
        if app.contract.authentication == "none":
            raise ValidationError(f"{app.name} has no sign-in of its own; it cannot be published to the internet")
        if is_non_public_name(host):
            raise ValidationError(
                f"{host} is not a public DNS name",
                hint="external access needs a name in public DNS that points to this computer (e.g. ai.example.com)",
            )
        route.update(tls="letsencrypt", access="public", redirect_http=True)
    try:
        Route(**route)
    except ValueError as exc:
        raise ValidationError(f"invalid route for {app.name}", hint=str(exc).splitlines()[-1]) from exc
    return route


def exposure(app_id: str) -> dict:
    """The access chosen for an installed application: {mode, hostname, https}."""
    try:
        state = json.loads(_state_file(app_id).read_text())
    except (OSError, ValueError):
        state = {}
    return {"https": True, **(state.get("exposure") or {"mode": "local", "hostname": ""})}


def set_exposure(
    app_id: str, mode: str, hostname: str = "", root: Path | None = None, https: bool = True
) -> dict | None:
    """Record the access choice; returns the route to propose to the Gateway (None: local)."""
    app = effective(_require_installed(app_id, root))
    route = exposure_route(app, mode, hostname, https)
    state = json.loads(_state_file(app_id).read_text())
    state["exposure"] = {
        "mode": mode,
        "hostname": route["hostname"] if route else "",
        "https": bool(route is None or route["tls"] != "none"),
    }
    _state_file(app_id).write_text(json.dumps(state))
    return route


def suggested_route(app: AppDefinition) -> dict | None:
    """Gateway route proposal (pending approval) for an installed application."""
    if not app.gateway:
        return None
    return {
        "id": app.id,
        "hostname": app.gateway.suggested_hostname,
        "backend_host": "127.0.0.1",
        "backend_port": app.gateway.backend_port,
        "websocket": app.gateway.websocket,
        "path_prefix": app.gateway.path_prefix,
        "tls": "internal-ca",
        "access": "lan",
        "app_id": app.id,
        "approved": False,
        "description": f"{app.name} (suggested at install)",
    }
