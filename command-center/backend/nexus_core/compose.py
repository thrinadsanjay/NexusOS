"""Docker Compose project management through the official ``docker compose`` plugin.

Projects are identified by name and compose files; commands are argv lists with
validated inputs. Environment files are created with mode 0600 and never printed.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from nexus_core import runner
from nexus_core.errors import DependencyMissingError, NexusError, ValidationError
from nexus_core.redact import redact_text

PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,62}$")


def require_compose() -> None:
    if runner.which("docker") is None:
        raise DependencyMissingError("docker CLI not found", hint="install docker.io and docker-compose-v2")
    if not runner.run(["docker", "compose", "version"], timeout=10).ok:
        raise DependencyMissingError("Docker Compose plugin not found", hint="sudo apt install docker-compose-v2")


def _base(project: str, files: list[Path], env_file: Path | None = None) -> list[str]:
    if not PROJECT_RE.match(project):
        raise ValidationError(f"invalid compose project name {project!r}")
    argv = ["docker", "compose", "-p", project]
    for f in files:
        if not f.is_file():
            raise ValidationError(f"compose file not found: {f}")
        argv += ["-f", str(f)]
    if env_file is not None:
        argv += ["--env-file", str(env_file)]
    return argv


def validate(project: str, files: list[Path], env_file: Path | None = None) -> tuple[bool, str]:
    require_compose()
    result = runner.run([*_base(project, files, env_file), "config", "--quiet"], timeout=60)
    return result.ok, redact_text(result.stderr.strip())


def resolved(project: str, files: list[Path], env_file: Path | None = None) -> dict:
    """The merged configuration (``docker compose config --format json``)."""
    require_compose()
    result = runner.run([*_base(project, files, env_file), "config", "--format", "json"], timeout=60)
    if not result.ok:
        raise NexusError("docker compose config failed", hint=redact_text(result.stderr.strip()))
    return json.loads(result.stdout)


def services(project: str, files: list[Path], env_file: Path | None = None, all_profiles: bool = False) -> list[str]:
    argv = [*_base(project, files, env_file)]
    if all_profiles:  # services of components that are off too
        argv += ["--profile", "*"]
    result = runner.run([*argv, "config", "--services"], timeout=60)
    return result.stdout.split() if result.ok else []


def ps(project: str, files: list[Path], env_file: Path | None = None) -> list[dict]:
    result = runner.run([*_base(project, files, env_file), "ps", "--all", "--format", "json"], timeout=60)
    if not result.ok:
        return []
    text = result.stdout.strip()
    if not text:
        return []
    if text.startswith("["):
        return json.loads(text)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


ACTIONS = {
    "up": ["up", "-d", "--remove-orphans"],
    "start": ["start"],
    "stop": ["stop"],
    "restart": ["restart"],
    "down": ["down"],
    "down-volumes": ["down", "--volumes"],
    "pull": ["pull"],
}


def run_action(
    project: str,
    files: list[Path],
    action: str,
    env_file: Path | None = None,
    timeout: float = 1800,
    on_line=None,
) -> runner.CommandResult:
    """Run a fixed compose action; with *on_line*, its output is passed on live (redacted)."""
    require_compose()
    if action not in ACTIONS:
        raise ValidationError(f"unsupported compose action {action!r}")
    workdir_env = runner.safe_env()
    argv = [*_base(project, files, env_file), *ACTIONS[action]]
    if on_line is None:
        result = runner.run(argv, timeout=timeout, env=workdir_env)
    else:
        result = runner.stream(argv, lambda line: on_line(redact_text(line)), timeout=timeout, env=workdir_env)
    if not result.ok:
        last = [line for line in result.stderr[-4000:].splitlines() if line.strip()]
        hint = redact_text(last[-1] if last else "")
        raise NexusError(f"docker compose {action} failed", hint=explain(hint) or hint)
    return result


_PRIVILEGED_PORT = re.compile(r"cannot expose privileged port (\d+)")
_SYSCTL_DENIED = re.compile(r"open sysctl ([\w.]+) file: .*permission denied")


def explain(error: str) -> str:
    """A plain explanation for container start errors whose cause is not in the message."""
    found = _PRIVILEGED_PORT.search(error)
    if found:
        return (
            f"port {found.group(1)} is below 1024, which rootless Docker cannot use; "
            f"choose a port of 1024 or more for it (Settings or Edit application). ({error})"
        )
    found = _SYSCTL_DENIED.search(error)
    if found:
        name = found.group(1)
        setting = "domainname" if name == "kernel.domainname" else f"sysctls: {name}"
        return (
            f"a container sets the kernel setting {name}, which rootless Docker cannot change; "
            f"remove `{setting}` from that service (Edit application). "
            f"AppArmor and SELinux are not the cause. ({error})"
        )
    return ""


def remove_services(project: str, files: list[Path], env_file: Path | None, services: list[str], on_line=None) -> None:
    """Stop and remove *services* (of any profile): an optional component turned off."""
    require_compose()
    for name in services:
        if not SERVICE_RE.match(name):
            raise ValidationError(f"invalid service name {name!r}")
    if not services:
        return
    argv = [*_base(project, files, env_file), "--profile", "*", "rm", "--stop", "--force", *services]
    result = (
        runner.stream(argv, lambda line: on_line(redact_text(line)), timeout=600)
        if on_line
        else runner.run(argv, timeout=600)
    )
    if not result.ok:
        last = [line for line in result.stderr[-4000:].splitlines() if line.strip()]
        raise NexusError("docker compose rm failed", hint=redact_text(last[-1] if last else ""))


SERVICE_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.\-]{0,62}$")


def logs(
    project: str, files: list[Path], env_file: Path | None = None, tail: int = 200, service: str | None = None
) -> str:
    argv = [*_base(project, files, env_file), "logs", "--no-color", "--tail", str(max(1, min(tail, 5000)))]
    if service:
        if not SERVICE_RE.match(service):
            raise ValidationError(f"invalid service name {service!r}")
        argv.append(service)
    result = runner.run(argv, timeout=60)
    return redact_text(result.stdout + result.stderr)


def follow_logs(
    project: str, files: list[Path], env_file: Path | None, on_line, stop, tail: int = 200
) -> runner.CommandResult:
    """Stream the project's logs (``logs --follow``) line by line, redacted, until *stop* is set."""
    require_compose()
    argv = [*_base(project, files, env_file), "logs", "--follow", "--no-color", "--timestamps"]
    argv += ["--tail", str(max(1, min(tail, 5000)))]
    return runner.stream(argv, lambda line: on_line(redact_text(line)), timeout=24 * 3600, stop=stop)


def write_env_file(path: Path, values: dict[str, str]) -> None:
    """Write a compose .env with mode 0600 (contains generated secrets)."""
    for key, value in values.items():
        if not re.match(r"^[A-Z_][A-Z0-9_]{0,63}$", key) or "\n" in str(value):
            raise ValidationError(f"invalid environment entry {key!r}")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as handle:
        for key, value in values.items():
            handle.write(f"{key}={env_quote(str(value))}\n")


_PLAIN_ENV_VALUE = re.compile(r"^[A-Za-z0-9_./:@+,=-]*( [A-Za-z0-9_./:@+,=-]+)*$")


def env_quote(value: str) -> str:
    """A value as Compose reads it back literally: plain when safe, else single-quoted
    (no ``$`` interpolation, ``#`` comments or quote stripping inside single quotes)."""
    if _PLAIN_ENV_VALUE.match(value):
        return value
    if "'" in value:
        raise ValidationError("values cannot contain a single quote (')")
    return f"'{value}'"


def env_unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value
