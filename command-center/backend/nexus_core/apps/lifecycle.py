"""Application lifecycle on Docker Compose: install, start/stop/restart, update, status,
health, logs, backup/restore and uninstall. Each application is a separate compose
project (``nexus-<id>``) with its own state directory and generated secrets."""

from __future__ import annotations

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
from nexus_core.apps import host_setup
from nexus_core.apps.registry import MODEL_NAME_RE, AppDefinition, get, load_registry, registry_dir
from nexus_core.errors import DependencyMissingError, NexusError, ValidationError

BACKUP_IMAGE = "busybox:1.37"


class AppState(BaseModel):
    id: str
    installed: bool
    version: str | None = None
    status: str = "not-installed"
    services: list[dict] = []
    health: str | None = None
    urls: list[str] = []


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
    return files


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


def _port_listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def check_dependencies(app: AppDefinition) -> list[str]:
    problems = []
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
    for port in app.ports:
        if _port_listening(port.host_port) and app.id not in installed_ids():
            problems.append(f"port {port.host_port} ({port.name}) is already in use")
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
    unknown = set(overrides) - {f.key for f in app.config}
    if unknown:
        raise ValidationError(f"unknown configuration keys: {', '.join(sorted(unknown))}")
    return env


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


def install_plan(app: AppDefinition) -> tuple[list[str], host_setup.HostPlan]:
    """(blocking problems, host preparation Install would do) for the confirmation."""
    plan = host_setup.plan(app)
    return check_dependencies(app) + plan.blockers, plan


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
) -> AppState:
    """Install *app_id*, first preparing the host as host_setup.plan describes (the caller
    showed that plan to the user and got a confirmation), then download the chosen *models*
    for applications with a model API (Ollama)."""
    emit = on_event or (lambda event: None)

    def step(message: str) -> None:
        emit({"type": "step", "message": message})

    app = get(app_id, root)
    models = _check_models(app, models)
    step("checking requirements")
    problems, plan = install_plan(app)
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
    config = dict(config or {})
    if plan.rdp_host and any(f.key == "RDP_HOST" for f in app.config):
        config.setdefault("RDP_HOST", plan.rdp_host)
    d = app_dir(app.id)
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    reg = root or registry_dir()
    for rel in app.deployment.files:
        shutil.copyfile(reg / app.id / rel, d / Path(rel).name)
    if app.deployment.source_repo:
        step(f"downloading the release files ({app.deployment.source_ref[:12]})")
        _fetch_release(app, d)
    env_path = d / ".env"
    compose.write_env_file(env_path, build_env(app, config, _read_env(env_path)))
    files = compose_files(app)
    ok, message = compose.validate(app.deployment.project, files, env_path)
    if not ok:
        raise NexusError(f"{app.name} deployment definition is invalid", hint=message)
    _check_release(app, files, env_path)
    step("downloading and starting the containers")
    compose.run_action(
        app.deployment.project,
        files,
        "up",
        env_path,
        on_line=(lambda line: emit({"type": "log", "line": line})) if on_event else None,
    )
    step("checking that the ports listen on 127.0.0.1 only")
    _ensure_loopback_only(app, files, env_path)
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


def action(app_id: str, verb: str, root: Path | None = None) -> None:
    app = _require_installed(app_id, root)
    if verb not in ("start", "stop", "restart"):
        raise ValidationError(f"unsupported action {verb!r}")
    _deployment(app)
    files, env_path = compose_files(app), app_dir(app.id) / ".env"
    compose.run_action(app.deployment.project, files, verb, env_path)
    if verb != "stop":
        _ensure_loopback_only(app, files, env_path)


def settings(app_id: str, root: Path | None = None) -> list[dict]:
    """The application's configuration as stored in its .env; secret values are not returned."""
    app = _require_installed(app_id, root)
    current = _read_env(app_dir(app.id) / ".env")
    out = []
    for field in app.config:
        value = current.get(field.key)
        out.append(
            {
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
    known = {f.key for f in app.config}
    unknown = (set(values) | set(reset)) - known
    if unknown:
        raise ValidationError(
            f"unknown configuration keys: {', '.join(sorted(unknown))}",
            hint=f"{app.name} reads: {', '.join(sorted(known))}",
        )
    env_path = app_dir(app.id) / ".env"
    existing = {k: v for k, v in _read_env(env_path).items() if k not in reset}
    compose.write_env_file(env_path, build_env(app, values, existing))
    files = compose_files(app)
    # "up" recreates the containers whose configuration changed; restart would keep the old values
    compose.run_action(app.deployment.project, files, "up", env_path)
    _ensure_loopback_only(app, files, env_path)
    return status(app.id, root)


def update(app_id: str, root: Path | None = None) -> AppState:
    """Re-deploy at the version pinned in the current registry (new release files, pulled images)."""
    app = _require_installed(app_id, root)
    _deployment(app)
    d = app_dir(app.id)
    reg = root or registry_dir()
    for rel in app.deployment.files:
        shutil.copyfile(reg / app.id / rel, d / Path(rel).name)
    state = json.loads(_state_file(app.id).read_text())
    if app.deployment.source_repo and (
        state.get("source_ref") != app.deployment.source_ref
        or not (d / RELEASE_DIR).exists()
        or (d / LEGACY_SOURCE_DIR).exists()
    ):
        _fetch_release(app, d)
    env_path = d / ".env"
    compose.write_env_file(env_path, build_env(app, None, _read_env(env_path)))
    files = compose_files(app)
    _check_release(app, files, env_path)
    compose.run_action(app.deployment.project, files, "pull", env_path)
    compose.run_action(app.deployment.project, files, "up", env_path)
    _ensure_loopback_only(app, files, env_path)
    state.update(version=app.version, source_ref=app.deployment.source_ref, updated_at=time.time())
    _state_file(app.id).write_text(json.dumps(state))
    return status(app.id, root)


def uninstall(app_id: str, delete_data: bool = False, root: Path | None = None) -> None:
    app = _require_installed(app_id, root)
    _deployment(app)
    # By project name only: works for any release, and for installs from older NexusOS versions.
    compose.run_action(app.deployment.project, [], "down-volumes" if delete_data else "down")
    if delete_data:
        shutil.rmtree(app_dir(app.id))
    else:
        _state_file(app.id).unlink()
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
    try:
        svc = compose.ps(app.deployment.project, compose_files(app), app_dir(app_id) / ".env")
    except (NexusError, ValidationError):
        svc = []
    running = sum(1 for s in svc if s.get("State") == "running")
    overall = "running" if svc and running == len(svc) else ("partial" if running else "stopped")
    urls = [f"http://127.0.0.1:{p.host_port}" for p in app.ports]
    return AppState(
        id=app_id,
        installed=True,
        version=state.get("version"),
        status=overall,
        services=[{"name": s.get("Service"), "state": s.get("State"), "health": s.get("Health")} for s in svc],
        health=health(app) if running else None,
        urls=urls,
    )


def logs(app_id: str, tail: int = 200, root: Path | None = None) -> str:
    app = _require_installed(app_id, root)
    _deployment(app)
    return compose.logs(app.deployment.project, compose_files(app), app_dir(app_id) / ".env", tail)


def backup(app_id: str, destination: Path, root: Path | None = None) -> Path:
    """Archive the deployment directory (incl. .env, mode 0600 archive) and named volumes."""
    app = _require_installed(app_id, root)
    _deployment(app)
    destination.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    work = destination / f"{app.id}-{stamp}"
    work.mkdir(mode=0o700)
    with tarfile.open(work / "config.tar.gz", "w:gz") as tar:
        for item in app_dir(app.id).iterdir():
            if item.name not in (RELEASE_DIR, LEGACY_SOURCE_DIR, ".fetch"):
                tar.add(item, arcname=item.name)
    for volume in app.deployment.backup_volumes:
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


def catalog(root: Path | None = None) -> list[tuple[AppDefinition, AppState]]:
    out = []
    for app in load_registry(root).values():
        installed = app.id in installed_ids()
        out.append((app, status(app.id, root) if installed else AppState(id=app.id, installed=False)))
    return out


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
