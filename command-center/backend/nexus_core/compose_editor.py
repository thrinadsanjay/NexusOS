"""Edit Docker Compose files from the Command Center: a form ("visual") model of each service,
the YAML itself, validation, a diff preview and a safe apply.

* The file is the deployment definition; edits change only the fields the form shows and keep
  everything else, including comments and key order (ruamel.yaml round trip).
* Secret-looking environment values are never sent to the form (they stay unless replaced) and
  are masked in diffs; nothing here logs values.
* Apply backs the file up first (data dir, mode 0600), writes it atomically keeping its mode,
  and only runs ``docker compose up -d``: named volumes are never removed.
* Works for any Compose project the user can write, including ones NexusOS did not create.
  Nexus Applications are edited through an override file next to their release files.
"""

from __future__ import annotations

import contextlib
import difflib
import io
import os
import re
import shlex
import stat
import tempfile
import time
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import YAMLError
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

from nexus_core import compose, paths
from nexus_core.errors import NexusError, ValidationError

SERVICE_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.\-]{0,62}$")
NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.\-]{0,62}$")
ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\-]{0,127}$")
SECRET_KEY_RE = re.compile(r"(PASS(WORD|WD)?|SECRET|TOKEN|API_?KEY|PRIVATE|CREDENTIAL|_KEY$|^KEY$|AUTH)", re.I)
PORT_RE = re.compile(
    r"^((\[[0-9a-fA-F:.]+\]|[0-9.]+|\$\{[A-Z0-9_:\-]+\}):)?"  # optional host IP
    r"((\d{1,5}(-\d{1,5})?|\$\{[A-Za-z0-9_:\-]+\}):)?"  # optional host port (range)
    r"(\d{1,5}(-\d{1,5})?)(/(tcp|udp|sctp))?$"
)
RESTART = ["", "no", "always", "on-failure", "unless-stopped"]
MASK = "••••••"
MAX_BYTES = 512 * 1024


def _yaml() -> YAML:
    y = YAML()  # round-trip: comments, order and quoting survive
    y.preserve_quotes = True
    y.width = 4096
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def is_secret(key: str, value: Any) -> bool:
    """A value to keep out of the form and diffs: secret-looking key, literal (not ${VAR}) value."""
    text = "" if value is None else str(value)
    return bool(SECRET_KEY_RE.search(key)) and bool(text) and not text.strip().startswith("${")


# ------------------------------------------------------------------ files
def read_text(path: Path) -> str:
    path = Path(path)
    if not path.is_file():
        raise NexusError(f"compose file not found: {path}")
    if path.stat().st_size > MAX_BYTES:
        raise ValidationError(f"{path.name} is larger than {MAX_BYTES // 1024} KiB")
    return path.read_text(encoding="utf-8")


def parse(text: str) -> CommentedMap:
    """The document; raises ValidationError with the line of a YAML syntax error."""
    try:
        doc = _yaml().load(text) if text.strip() else CommentedMap()
    except YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" (line {mark.line + 1}, column {mark.column + 1})" if mark else ""
        raise ValidationError(f"YAML syntax error{where}", hint=str(getattr(exc, "problem", "") or exc)) from exc
    if doc is None:
        doc = CommentedMap()
    if not isinstance(doc, dict):
        raise ValidationError("a Compose file is a mapping with a 'services' section")
    return doc


def dump(doc: CommentedMap) -> str:
    out = io.StringIO()
    _yaml().dump(doc, out)
    return out.getvalue()


# ------------------------------------------------------------------ form model
def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return shlex.join(str(v) for v in value)
    return str(value)


def _entries(value: Any) -> list[dict]:
    """Short-syntax list items as editable text; long-syntax (mapping) items kept as they are."""
    out = []
    for i, item in enumerate(value or []):
        if isinstance(item, dict):
            out.append({"text": ", ".join(f"{k}={v}" for k, v in item.items()), "keep": i, "editable": False})
        else:
            out.append({"text": str(item), "keep": i, "editable": True})
    return out


def _environment(value: Any) -> list[dict]:
    pairs: list[tuple[str, Any]] = []
    if isinstance(value, dict):
        pairs = list(value.items())
    elif isinstance(value, list):
        for item in value:
            key, sep, val = str(item).partition("=")
            pairs.append((key, val if sep else None))
    out = []
    for key, val in pairs:
        secret = is_secret(str(key), val)
        out.append({"key": str(key), "value": "" if secret else ("" if val is None else str(val)), "secret": secret})
    return out


def _names(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [str(k) for k in value]
    return [str(v) for v in value or []]


def _limits(svc: dict) -> tuple[str, str]:
    limits = ((svc.get("deploy") or {}).get("resources") or {}).get("limits") or {}
    cpus = limits.get("cpus", svc.get("cpus", ""))
    memory = limits.get("memory", svc.get("mem_limit", ""))
    return _as_text(cpus), _as_text(memory)


def _health(value: Any) -> dict:
    h = value if isinstance(value, dict) else {}
    test = h.get("test", "")
    if isinstance(test, list) and test and test[0] in ("CMD", "CMD-SHELL"):
        test = test[1] if test[0] == "CMD-SHELL" and len(test) == 2 else shlex.join(str(t) for t in test[1:])
    return {
        "enabled": bool(h) and not h.get("disable", False),
        "test": _as_text(test),
        "interval": _as_text(h.get("interval", "")),
        "timeout": _as_text(h.get("timeout", "")),
        "retries": _as_text(h.get("retries", "")),
        "start_period": _as_text(h.get("start_period", "")),
    }


def model(text: str) -> dict:
    """What the form shows: services with their editable fields, top-level networks and volumes."""
    doc = parse(text)
    services = []
    for name, svc in (doc.get("services") or {}).items():
        svc = svc if isinstance(svc, dict) else {}
        cpus, memory = _limits(svc)
        labels = svc.get("labels") or {}
        if isinstance(labels, list):
            labels = dict(str(x).partition("=")[::2] for x in labels)
        services.append(
            {
                "name": str(name),
                "original": str(name),
                "container_name": _as_text(svc.get("container_name")),
                "image": _as_text(svc.get("image")),
                "build": "build" in svc,
                "restart": _as_text(svc.get("restart")),
                "command": _as_text(svc.get("command")),
                "entrypoint": _as_text(svc.get("entrypoint")),
                "environment": _environment(svc.get("environment")),
                "ports": _entries(svc.get("ports")),
                "volumes": _entries(svc.get("volumes")),
                "networks": _names(svc.get("networks")),
                "depends_on": _names(svc.get("depends_on")),
                "healthcheck": _health(svc.get("healthcheck")),
                "cpus": cpus,
                "memory": memory,
                "labels": [{"key": str(k), "value": _as_text(v)} for k, v in labels.items()],
                "env_file": _names(
                    svc.get("env_file")
                    if isinstance(svc.get("env_file"), list)
                    else ([svc["env_file"]] if svc.get("env_file") else [])
                ),
            }
        )
    networks = [
        {"name": str(n), "external": bool(isinstance(v, dict) and v.get("external"))}
        for n, v in (doc.get("networks") or {}).items()
    ]
    volumes = [
        {"name": str(n), "external": bool(isinstance(v, dict) and v.get("external"))}
        for n, v in (doc.get("volumes") or {}).items()
    ]
    return {"services": services, "networks": networks, "volumes": volumes}


# ------------------------------------------------------------------ apply the form to the YAML
def _set(m: CommentedMap, key: str, value: Any) -> None:
    """Set or (for empty values) remove *key*, keeping its position when it exists."""
    if value in (None, "", [], {}):
        m.pop(key, None)
    elif key in m:
        m[key] = value
    else:
        m[key] = value


def _set_text(m: CommentedMap, key: str, text: str) -> None:
    """Strings stay strings; an unchanged value keeps its original form (list or string)."""
    if _as_text(m.get(key)) == text:
        return
    _set(m, key, text or None)


def _apply_list(original: Any, items: list[dict], field: str) -> CommentedSeq | None:
    old = list(original or [])
    out = CommentedSeq()
    for item in items:
        keep = item.get("keep")
        known = isinstance(keep, int) and 0 <= keep < len(old)
        if known and (not item.get("editable", True) or str(old[keep]) == item.get("text", "")):
            out.append(old[keep])
            continue
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        if field == "ports" and not PORT_RE.match(text):
            raise ValidationError(f"invalid port mapping {text!r}", hint="e.g. 127.0.0.1:8080:80 or 8080:80/udp")
        if field == "volumes" and (":" not in text and not text.startswith("/")):
            raise ValidationError(f"invalid volume {text!r}", hint="e.g. data:/var/lib/app or ./config:/etc/app:ro")
        # quoted like Compose's documentation: YAML 1.1 readers turn 22:22 into a number
        out.append(DoubleQuotedScalarString(text) if field == "ports" else text)
    return out or None


def _apply_environment(svc: CommentedMap, rows: list[dict]) -> None:
    current = svc.get("environment")
    as_list = isinstance(current, list)
    old: dict[str, Any] = {}
    if isinstance(current, dict):
        old = dict(current)
    elif as_list:
        for item in current:
            k, sep, v = str(item).partition("=")
            old[k] = v if sep else None
    new: dict[str, Any] = {}
    for row in rows:
        key = str(row.get("key", "")).strip()
        if not key:
            continue
        if not ENV_KEY_RE.match(key):
            raise ValidationError(f"invalid variable name {key!r}")
        value = row.get("value", "")
        if row.get("secret") and value in ("", MASK) and key in old:
            new[key] = old[key]  # a hidden secret stays unless a new value is typed
        else:
            new[key] = value
    if not new:
        svc.pop("environment", None)
        return
    if as_list:
        seq = CommentedSeq(f"{k}={v}" if v is not None else k for k, v in new.items())
        svc["environment"] = seq
        return
    env = current if isinstance(current, CommentedMap) else CommentedMap()
    for k in [k for k in env if k not in new]:
        del env[k]
    for k, v in new.items():
        if k not in env or str(env[k]) != str(v):
            env[k] = v
    svc["environment"] = env


def _apply_names(svc: CommentedMap, key: str, names: list[str]) -> None:
    current = svc.get(key)
    names = [n for n in dict.fromkeys(str(n).strip() for n in names) if n]
    if names == _names(current):
        return
    for n in names:
        if not NAME_RE.match(n):
            raise ValidationError(f"invalid name {n!r} in {key}")
    if not names:
        svc.pop(key, None)
        return
    if isinstance(current, dict):
        m = current
        for k in [k for k in m if k not in names]:
            del m[k]
        for n in names:
            if n not in m:
                m[n] = {"condition": "service_started"} if key == "depends_on" else None
        return
    svc[key] = CommentedSeq(names)


def _apply_limits(svc: CommentedMap, cpus: str, memory: str) -> None:
    deploy_limits = ((svc.get("deploy") or {}).get("resources") or {}).get("limits")
    if _limits(svc) == (cpus, memory):
        return
    if deploy_limits is None and ("cpus" in svc or "mem_limit" in svc):
        _set(svc, "cpus", cpus or None)
        _set(svc, "mem_limit", memory or None)
        return
    if not cpus and not memory and deploy_limits is None:
        return
    deploy = svc.setdefault("deploy", CommentedMap())
    resources = deploy.setdefault("resources", CommentedMap())
    limits = resources.setdefault("limits", CommentedMap())
    _set(limits, "cpus", cpus or None)
    _set(limits, "memory", memory or None)
    if not limits:
        resources.pop("limits", None)
    if not resources:
        deploy.pop("resources", None)
    if not deploy:
        svc.pop("deploy", None)


def _apply_health(svc: CommentedMap, h: dict) -> None:
    if _health(svc.get("healthcheck")) == h:
        return
    if not h.get("enabled"):
        if svc.get("healthcheck"):
            svc.pop("healthcheck", None)
        return
    current = svc.get("healthcheck") if isinstance(svc.get("healthcheck"), dict) else CommentedMap()
    if _health(current).get("test") != h.get("test"):
        current["test"] = CommentedSeq(["CMD-SHELL", h.get("test", "")])
    current.pop("disable", None)
    for key in ("interval", "timeout", "start_period"):
        _set(current, key, h.get(key) or None)
    retries = str(h.get("retries", "")).strip()
    if retries and not retries.isdigit():
        raise ValidationError("healthcheck retries must be a number")
    _set(current, "retries", int(retries) if retries else None)
    svc["healthcheck"] = current


def apply_model(text: str, form: dict, *, override: bool = False) -> str:
    """The YAML with the form's values: only the fields the form edits change. In an *override*
    file a service may leave the image to the files it overrides."""
    doc = parse(text)
    services = doc.get("services")
    if not isinstance(services, dict):
        services = CommentedMap()
        doc["services"] = services
    wanted = form.get("services") or []
    names = [str(s.get("name", "")).strip() for s in wanted]
    for n in names:
        if not SERVICE_RE.match(n):
            raise ValidationError(f"invalid service name {n!r}", hint="letters, digits, '.', '_' and '-'")
    if len(set(names)) != len(names):
        raise ValidationError("two services have the same name")
    renames = {s.get("original"): s["name"] for s in wanted if s.get("original") and s.get("original") != s["name"]}
    rebuilt = CommentedMap()
    for spec in wanted:
        original = spec.get("original")
        svc = services.get(original) if original in services else CommentedMap()
        if not isinstance(svc, dict):
            svc = CommentedMap()
        if not override and not spec.get("image") and "build" not in svc:
            raise ValidationError(f"service {spec['name']} needs an image")
        _set_text(svc, "image", str(spec.get("image", "")).strip())
        _set_text(svc, "container_name", str(spec.get("container_name", "")).strip())
        restart = str(spec.get("restart", ""))
        if restart not in RESTART:
            raise ValidationError(f"invalid restart policy {restart!r}")
        _set_text(svc, "restart", restart)
        _set_text(svc, "command", str(spec.get("command", "")))
        _set_text(svc, "entrypoint", str(spec.get("entrypoint", "")))
        _apply_environment(svc, spec.get("environment") or [])
        for field in ("ports", "volumes"):
            if _entries(svc.get(field)) != spec.get(field, []):
                _set(svc, field, _apply_list(svc.get(field), spec.get(field) or [], field))
        _apply_names(svc, "networks", spec.get("networks") or [])
        current_deps = svc.get("depends_on")
        if isinstance(current_deps, dict):  # keep conditions of renamed services
            for old_name, new_name in renames.items():
                if old_name in current_deps and new_name not in current_deps:
                    current_deps[new_name] = current_deps.pop(old_name)
        elif isinstance(current_deps, list):
            for i, dep in enumerate(current_deps):
                current_deps[i] = renames.get(dep, dep)
        deps = [renames.get(d, d) for d in spec.get("depends_on") or []]
        if deps != _names(svc.get("depends_on")):
            _apply_names(svc, "depends_on", deps)
        _apply_health(svc, spec.get("healthcheck") or {})
        _apply_limits(svc, str(spec.get("cpus", "")).strip(), str(spec.get("memory", "")).strip())
        labels = {str(r.get("key", "")).strip(): str(r.get("value", "")) for r in spec.get("labels") or []}
        labels.pop("", None)
        old_labels = svc.get("labels") or {}
        if isinstance(old_labels, list):
            old_labels = dict(str(x).partition("=")[::2] for x in old_labels)
        if labels != {str(k): _as_text(v) for k, v in old_labels.items()}:
            _set(svc, "labels", CommentedMap(labels) if labels else None)
        rebuilt[spec["name"]] = svc
    if list(services.keys()) != list(rebuilt.keys()):  # added, removed or renamed services
        for key in list(services.keys()):
            del services[key]
        for key, value in rebuilt.items():
            services[key] = value
    _apply_top(doc, "networks", form.get("networks"))
    _apply_top(doc, "volumes", form.get("volumes"))
    return dump(doc)


def _apply_top(doc: CommentedMap, key: str, items: list[dict] | None) -> None:
    if items is None:
        return
    current = doc.get(key) if isinstance(doc.get(key), dict) else CommentedMap()
    names = []
    for item in items:
        name = str(item.get("name", "")).strip()
        if not name:
            continue
        if not NAME_RE.match(name):
            raise ValidationError(f"invalid {key[:-1]} name {name!r}")
        names.append(name)
        if name not in current:
            current[name] = CommentedMap({"external": True}) if item.get("external") else None
    for name in [n for n in current if n not in names]:
        del current[name]
    if current:
        doc[key] = current
    else:
        doc.pop(key, None)


# ------------------------------------------------------------------ which file to edit
def locate(project: str, config_files: str | None = None) -> dict:
    """The file the editor changes for *project* and the files Compose reads with it.

    A Nexus Application: its override file (created on first apply) on top of the release
    files, which updates replace; its ports must stay on 127.0.0.1. Any other project: the
    files Docker recorded for it (labels of its containers); the first one is edited."""
    from nexus_core.apps import lifecycle, registry

    if not compose.PROJECT_RE.match(project or ""):
        raise ValidationError(f"invalid project name {project!r}")
    try:
        apps = registry.load_registry()
    except Exception:  # a broken registry must not block other projects
        apps = {}
    installed = set(lifecycle.installed_ids())
    for app in apps.values():
        if app.deployment and app.deployment.project == project and app.id in installed:
            target = lifecycle.app_dir(app.id) / lifecycle.OVERRIDE_FILE
            files = [f for f in lifecycle.compose_files(app) if f != target] + [target]
            services: list[str] = []
            with contextlib.suppress(NexusError):
                services = compose.services(project, files[:-1], lifecycle.app_dir(app.id) / ".env")
            return {
                "project": project,
                "target": target,
                "files": files,
                "env_file": lifecycle.app_dir(app.id) / ".env",
                "app_id": app.id,
                "app_name": app.name,
                "loopback_only": True,
                "template": "# Changes to "
                + app.name
                + " on top of its release files (kept on updates).\n"
                + "services:\n"
                + "".join(f"  {name}: {{}}\n" for name in services or ["app"]),
            }
    files = [Path(f) for f in (config_files or "").split(",") if f.strip()]
    if not files:
        raise NexusError(f"Docker does not know the Compose files of {project}")
    return {
        "project": project,
        "target": files[0],
        "files": files,
        "env_file": None,
        "app_id": None,
        "app_name": "",
        "loopback_only": False,
        "template": "",
    }


# ------------------------------------------------------------------ checks, diff, apply
def check(text: str, *, loopback_only: bool = False) -> tuple[list[str], list[str]]:
    """Problems that block applying, and warnings worth a look."""
    doc = parse(text)
    problems: list[str] = []
    warnings: list[str] = []
    services = doc.get("services")
    if not isinstance(services, dict) or not services:
        return ["no services defined"], warnings
    for name, svc in services.items():
        if not SERVICE_RE.match(str(name)):
            problems.append(f"invalid service name {name!r}")
        if not isinstance(svc, dict):
            if not loopback_only:  # an override may name a service without changing it
                problems.append(f"service {name} is empty")
            continue
        if not loopback_only and not svc.get("image") and not svc.get("build"):
            problems.append(f"service {name} has neither image nor build")
        for port in svc.get("ports") or []:
            if isinstance(port, dict):
                ip = str(port.get("host_ip", ""))
                published = port.get("published")
            else:
                spec = str(port)
                parts = spec.split(":")
                ip = parts[0] if len(parts) == 3 else ""
                published = parts[-2] if len(parts) >= 2 else None
                if not PORT_RE.match(spec):
                    problems.append(f"{name}: invalid port mapping {spec!r}")
            if published and loopback_only and ip not in ("127.0.0.1", "[::1]", "::1"):
                problems.append(f"{name}: port {port} must be published on 127.0.0.1 (other machines use the Gateway)")
            elif published and ip in ("", "0.0.0.0", "[::]", "::"):  # noqa: S104
                warnings.append(f"{name}: port {port} is reachable from the network (no host address given)")
        for vol in svc.get("volumes") or []:
            source = str(vol.get("source", "")) if isinstance(vol, dict) else str(vol).split(":")[0]
            if source.rstrip("/") in ("/var/run/docker.sock", "/run/docker.sock") or source.endswith("docker.sock"):
                warnings.append(f"{name}: mounts the Docker socket (root on this computer)")
            elif source == "/":
                warnings.append(f"{name}: mounts the host's whole filesystem")
        if svc.get("privileged"):
            warnings.append(f"{name}: privileged container (root on this computer)")
        if str(svc.get("network_mode", "")) == "host":
            warnings.append(f"{name}: uses the host network; its ports bypass Docker's port mapping")
        for dep in _names(svc.get("depends_on")):
            if dep not in services:
                problems.append(f"{name} depends on unknown service {dep}")
        declared = set(_names(doc.get("networks")))
        for net in _names(svc.get("networks")):
            if net not in declared and net != "default":
                problems.append(f"{name}: network {net} is not declared under 'networks'")
    return problems, warnings


def removed_volumes(before: str, after: str) -> list[str]:
    """Named volumes that disappear from the file (their data stays in Docker)."""
    try:
        a, b = parse(before), parse(after)
    except ValidationError:
        return []
    return sorted(set(_names(a.get("volumes"))) - set(_names(b.get("volumes"))))


_SECRET_LINE = re.compile(
    r"^(?P<lead>[+\- ]\s*-?\s*['\"]?(?P<key>[A-Za-z_][A-Za-z0-9_.\-]*)['\"]?\s*[:=]\s*)(?P<val>.+)$"
)


def mask_line(line: str) -> str:
    m = _SECRET_LINE.match(line)
    if m and is_secret(m["key"], m["val"].strip().strip("'\"")):
        return m["lead"] + MASK
    return line


def diff(before: str, after: str, name: str = "compose.yaml") -> str:
    """Unified diff with secret values masked."""
    lines = difflib.unified_diff(
        before.splitlines(), after.splitlines(), f"{name} (current)", f"{name} (new)", lineterm="", n=3
    )
    return "\n".join(mask_line(line) for line in lines)


def validate(project: str, files: list[Path], target: Path, text: str, env_file: Path | None = None) -> str:
    """``docker compose config`` with *text* in place of *target* (written next to it, then
    removed, so relative paths and the project's .env resolve as they will). Empty when valid."""
    tmp = None
    try:
        fd, name = tempfile.mkstemp(prefix=".nexus-check-", suffix=".yaml", dir=str(target.parent))
        tmp = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        swapped = [tmp if Path(f) == target else Path(f) for f in files] or [tmp]
        if tmp not in swapped:
            swapped.append(tmp)
        ok, message = compose.validate(project, swapped, env_file)
        return "" if ok else (message or "invalid")
    except OSError as exc:
        raise NexusError(f"cannot write next to {target}", hint=str(exc)) from exc
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def backup_dir(project: str) -> Path:
    return paths.data_dir() / "compose-backups" / project


def backup(project: str, target: Path) -> Path | None:
    """Copy the current file into the data directory (mode 0600) before it changes."""
    if not target.exists():
        return None
    dest_dir = backup_dir(project)
    dest_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    dest = dest_dir / f"{time.strftime('%Y%m%d-%H%M%S')}-{target.name}"
    n = 1
    while dest.exists():
        dest = dest_dir / f"{time.strftime('%Y%m%d-%H%M%S')}-{n}-{target.name}"
        n += 1
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(target.read_text(encoding="utf-8"))
    return dest


def backups(project: str) -> list[dict]:
    d = backup_dir(project)
    if not d.is_dir():
        return []
    return [
        {"path": str(p), "name": p.name, "at": p.stat().st_mtime}
        for p in sorted(d.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
        if p.is_file()
    ]


def write(target: Path, text: str) -> None:
    """Atomic replace keeping the file's permission bits (new files: 0644)."""
    if target.exists() and not os.access(target, os.W_OK):
        raise NexusError(
            f"{target} is not writable by you", hint="edit files you own; the Command Center never uses sudo here"
        )
    if not os.access(target.parent, os.W_OK):
        raise NexusError(f"{target.parent} is not writable by you")
    mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else 0o644
    fd, name = tempfile.mkstemp(prefix=".nexus-new-", suffix=".yaml", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(name, mode)
        os.replace(name, target)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
