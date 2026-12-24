"""Applications the user adds from a Docker Compose file, and edits of existing entries.

A Compose file (uploaded, pasted or taken from a Git repository) is *analysed* into a draft:
services, published ports, variables, storage and safety problems. The Add dialog edits the
draft; *render* turns it into the files of a registry entry:

    <apps dir>/registry/<id>.yaml        the definition (registry.AppDefinition)
    <apps dir>/<id>/compose.yaml         the user's file (inline passwords replaced by variables)
    <apps dir>/<id>/compose.nexusos.yaml generated override: loopback ports with ${VAR:-port},
                                         folders as volumes, unsafe settings removed
    <apps dir>/<id>/.env.example         the user's variables, secret values blanked
    <apps dir>/<id>/draft.json           the form, to edit the application later

*apps dir* is ~/.local/share/nexusos/custom-apps (only this user) or /etc/nexusos/apps (every
user; written by the privileged agent's ``apps.custom.save``). Nothing is downloaded or started
here; Install does that later through the normal lifecycle.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx
import yaml

from nexus_core import paths, runner
from nexus_core.apps import registry
from nexus_core.apps.registry import APP_ID_RE, ENV_KEY_RE, PORT_MAX, PORT_MIN, AppDefinition
from nexus_core.errors import NexusError, ValidationError

MAX_FILE = 512 * 1024
COMPOSE_NAME = "compose.yaml"
OVERRIDE_NAME = "compose.nexusos.yaml"
ENV_NAME = ".env.example"
DRAFT_NAME = "draft.json"
OFF_PROFILE = "nexus-off"  # services left out of the application
CATEGORIES = ["Applications", "AI", "Automation", "Documents", "Infrastructure", "Media", "Remote access", "Security"]

SECRET_RE = re.compile(r"(^|_)(PASSWORD|PASSWD|PASS|PWD|SECRET|TOKEN|KEY|APIKEY|SALT)(_|$)")
VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?:(:?[-?+])([^}]*))?\}|\$([A-Za-z_][A-Za-z0-9_]*)")
_COLON = re.compile(r":(?![^{]*\})")  # a colon outside ${...}
DOCKER_SOCKETS = ("docker.sock", "podman.sock", "containerd.sock")
WEB_PORTS = (80, 8080, 8000, 3000, 5000, 8888, 9000, 8081, 3001, 5173, 8123, 8096, 8443, 443)
SAFE_RO_FILES = ("/etc/localtime", "/etc/timezone")
FILE_EXT_RE = re.compile(r"\.(conf|cfg|ya?ml|json|ini|toml|env|sh|txt|pem|crt|key|xml|lua|js|py|php|html)$")
GIT_URL_RE = re.compile(r"^https://[A-Za-z0-9.-]+(:\d{1,5})?/[A-Za-z0-9._~%/+-]+$")
GIT_REF_RE = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._/-]{0,127}$")
COMPOSE_FILE_RE = re.compile(r"(^|/)[^/]*compose[^/]*\.ya?ml$", re.I)
ENV_FILE_RE = re.compile(
    r"(^|/)(\.env(\.[A-Za-z0-9_-]+)?|[^/]*\.env|[^/]*\.env\.(example|sample|template)|env\.example)$"
)


# ------------------------------------------------------------------ YAML
class _Loader(yaml.SafeLoader):
    """Safe loader that reads Compose tags (!override, !reset) as plain values."""


def _tagged(loader: yaml.SafeLoader, suffix: str, node: yaml.Node) -> Any:
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_scalar(node)


_Loader.add_multi_constructor("!", _tagged)


class Override(list):
    """A list Compose replaces instead of merging (``!override``)."""


class Reset:
    """Back to Compose's default (``!reset``)."""

    def __init__(self, value: Any = None) -> None:
        self.value = value


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(Override, lambda d, v: d.represent_sequence("!override", list(v)))
_Dumper.add_representer(
    Reset,
    lambda d, v: (
        d.represent_sequence("!reset", v.value) if isinstance(v.value, list) else d.represent_scalar("!reset", "null")
    ),
)


def _dump(data: Any) -> str:
    return yaml.dump(data, Dumper=_Dumper, sort_keys=False, default_flow_style=False, allow_unicode=True)


def parse_compose(text: str) -> dict:
    if len(text.encode()) > MAX_FILE:
        raise ValidationError("the Compose file is larger than 512 KB")
    try:
        data = yaml.load(text, Loader=_Loader)  # noqa: S506 — SafeLoader subclass
    except yaml.YAMLError as exc:
        raise ValidationError(f"not a valid YAML file: {str(exc).splitlines()[0]}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("services"), dict) or not data["services"]:
        raise ValidationError("this is not a Docker Compose file (no services)")
    return data


def parse_env(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
            out[key] = value
    return out


def is_secret(key: str) -> bool:
    return bool(SECRET_RE.search(key.upper()))


def _slug(text: str, sep: str = "-") -> str:
    s = re.sub(r"[^a-z0-9]+", sep, text.lower()).strip(sep)
    return s or "app"


def _prefix(app_id: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", app_id.upper()).strip("_")


ACRONYMS = {
    "url",
    "ocr",
    "id",
    "api",
    "db",
    "smtp",
    "http",
    "https",
    "tz",
    "ip",
    "ui",
    "uid",
    "gid",
    "dns",
    "ldap",
    "tls",
    "ssl",
}


def humanize(key: str, app_id: str = "") -> str:
    k = key
    for pre in (_prefix(app_id), _prefix(app_id.split("-")[0])) if app_id else ():
        if pre and k.startswith(pre + "_") and len(k) > len(pre) + 1:
            k = k[len(pre) + 1 :]
            break
    words = [w.upper() if w in ACRONYMS else w for w in k.lower().split("_") if w]
    if not words:
        return key
    return " ".join([words[0][:1].upper() + words[0][1:], *words[1:]])


def _vars_in(value: Any) -> list[tuple[str, str | None, bool]]:
    """(name, default, required) of every ${VAR} reference in *value*."""
    out = []
    if isinstance(value, dict):
        for v in value.values():
            out += _vars_in(v)
    elif isinstance(value, list):
        for v in value:
            out += _vars_in(v)
    elif isinstance(value, str):
        for m in VAR_RE.finditer(value.replace("$$", "")):
            name = m.group(1) or m.group(4)
            op, arg = m.group(2), m.group(3)
            default = arg if op in (":-", "-") else None
            out.append((name, default, op in (":?", "?")))
    return out


def _resolve(value: str, env: dict[str, str]) -> str:
    def sub(m: re.Match) -> str:
        name = m.group(1) or m.group(4)
        if env.get(name):
            return env[name]
        return m.group(3) if m.group(2) in (":-", "-") and m.group(3) is not None else ""

    return VAR_RE.sub(sub, value)


# ------------------------------------------------------------------ ports, volumes, images
def _port_rows(service: str, entries: list, env: dict[str, str]) -> list[dict]:
    rows = []
    for entry in entries or []:
        row = {"service": service, "proto": "tcp", "var": None, "range": False, "original": entry}
        if isinstance(entry, dict):
            container = str(entry.get("target", ""))
            host = str(entry.get("published", "") or container)
            row["proto"] = entry.get("protocol", "tcp") or "tcp"
        else:
            text = str(entry)
            if "/" in text:
                text, row["proto"] = text.rsplit("/", 1)
            parts = _COLON.split(text)
            if text.startswith("["):  # [::1]:8080:80
                parts = [text[: text.index("]") + 1], *_COLON.split(text[text.index("]") + 2 :])]
            container = parts[-1]
            host = parts[-2] if len(parts) >= 2 else container
        refs = _vars_in(host)
        if refs:
            row["var"] = refs[0][0]
        host_value = _resolve(host, env)
        if "-" in container or "-" in host_value:
            row["range"] = True
        try:
            row["container"] = int(container.split("-")[0])
        except ValueError:
            row["container"] = 0
        try:
            row["host"] = int(host_value.split("-")[0])
        except ValueError:
            row["host"] = row["container"]
        rows.append(row)
    return rows


def _volume_rows(service: str, entries: list) -> list[dict]:
    rows = []
    for i, entry in enumerate(entries or []):
        row = {"service": service, "index": i, "original": entry, "ro": False}
        if isinstance(entry, dict):
            kind = entry.get("type", "volume")
            row.update(source=str(entry.get("source", "") or ""), target=str(entry.get("target", "")))
            row["ro"] = bool(entry.get("read_only"))
            kind = {"bind": "bind", "volume": "volume", "tmpfs": "tmpfs"}.get(kind, "other")
            if kind == "volume" and not row["source"]:
                kind = "anon"
        else:
            parts = _COLON.split(str(entry))
            if len(parts) == 1:
                row.update(source="", target=parts[0])
                kind = "anon"
            else:
                row.update(source=parts[0], target=parts[1])
                row["ro"] = len(parts) > 2 and "ro" in parts[2].split(",")
                kind = "bind" if parts[0][:1] in ("/", ".", "~", "$") else "volume"
        row["kind"] = kind
        row["socket"] = kind == "bind" and row["source"].rstrip("/").endswith(DOCKER_SOCKETS)
        row["file"] = (
            kind == "bind"
            and bool(FILE_EXT_RE.search(row["source"]) or FILE_EXT_RE.search(row["target"]))
            and row["source"] not in SAFE_RO_FILES
        )
        rows.append(row)
    return rows


def split_image(image: str) -> tuple[str, str, str | None]:
    """(repository, tag, digest) of an image reference; the tag is "latest" when missing."""
    digest = None
    if "@" in image:
        image, digest = image.split("@", 1)
    name, tag = image, "latest"
    last = image.rsplit("/", 1)[-1]
    if ":" in last:
        name, tag = image.rsplit(":", 1)
    return name, tag, digest


def _floating(image: str) -> bool:
    if not image or "${" in image:
        return False
    _, tag, digest = split_image(image)
    return digest is None and tag == "latest"


# ------------------------------------------------------------------ analysis
def _web_service(data: dict) -> str | None:
    """The service that most likely serves the web interface (publishes a web port)."""
    best = None
    for name, svc in data["services"].items():
        for row in _port_rows(name, (svc or {}).get("ports") if isinstance(svc, dict) else None, {}):
            if row["container"] in WEB_PORTS:
                return name
            best = best or name
    return best


def _guess_name(data: dict, hint: str) -> str:
    if isinstance(data.get("name"), str) and data["name"].strip() and "$" not in data["name"]:
        return data["name"].strip()
    hint = re.sub(r"(docker-)?compose[^/]*\.ya?ml$", "", hint.rsplit("/", 1)[-1], flags=re.I).strip("-_. ")
    if hint:
        return hint.replace("_", " ").replace("-", " ").title() if hint.islower() and "-" not in hint else hint
    web = _web_service(data)
    image = str((data["services"].get(web) or {}).get("image", "")) if web else ""
    base = (
        split_image(image)[0].rsplit("/", 1)[-1]
        if image and "$" not in image
        else (web or next(iter(data["services"])))
    )
    return base[:1].upper() + base[1:] if "-" in base else base.replace("_", " ").title()


def _env_names(entry: Any) -> list[str]:
    if isinstance(entry, str):
        return [entry]
    if isinstance(entry, dict):
        return [str(entry.get("path", ""))]
    if isinstance(entry, list):
        return [n for e in entry for n in _env_names(e)]
    return []


def analyze(
    compose_text: str,
    env_files: dict[str, str] | None = None,
    hint: str = "",
    source: dict | None = None,
    taken: set[str] | None = None,
) -> dict:
    """A draft from a Compose file and its variable files (name -> text)."""
    data = parse_compose(compose_text)
    env_files = {k: v for k, v in (env_files or {}).items() if v is not None}
    services = data["services"]
    name = _guess_name(data, hint)
    app_id = _slug(name)
    if len(app_id) < 2:
        app_id += "-app"
    taken = taken or set()
    base, n = app_id, 2
    while app_id in taken:
        app_id, n = f"{base}-{n}", n + 1
    app_id = app_id[:40]

    # variable files: those named by a service's env_file are passed to containers ("env");
    # any other is the project's .env example (interpolation, "interp")
    referenced = {Path(f).name for s in services.values() if isinstance(s, dict) for f in _env_names(s.get("env_file"))}
    interp_env: dict[str, str] = {}
    container_env: dict[str, dict[str, str]] = {}
    for fname, text in env_files.items():
        values = parse_env(text)
        if Path(fname).name in referenced:
            container_env[Path(fname).name] = values
        else:
            interp_env.update(values)

    draft: dict[str, Any] = {
        "kind": "new",
        "id": app_id,
        "name": name,
        "summary": "",
        "category": "Applications",
        "version": "",
        "scope": "user",
        "edits": None,
        "source": source or {"kind": "upload"},
        "compose": compose_text,
        "envFiles": {k: v for k, v in env_files.items()},
        "services": [],
        "ports": [],
        "settings": [],
        "storage": [],
        "web": {"port": -1, "path": "/", "status": 200, "websocket": False, "auth": True, "hostname": ""},
        "acks": [],
        "fixed": [],
        "envServices": {},
    }
    version = ""
    port_vars: set[str] = set()
    for sname, svc in services.items():
        svc = svc if isinstance(svc, dict) else {}
        image = str(svc.get("image", "") or "")
        deps = svc.get("depends_on") or []
        deps = list(deps.keys()) if isinstance(deps, dict) else [str(d) for d in deps]
        draft["services"].append(
            {
                "name": sname,
                "image": image,
                "imageNew": "",
                "build": "build" in svc,
                "enabled": OFF_PROFILE not in (svc.get("profiles") or []),
                "depends": deps,
                "drop": [],
                "envFiles": [Path(f).name for f in _env_names(svc.get("env_file"))],
            }
        )
        if image and (not version or sname == _web_service(data)):
            _, tag, _ = split_image(image)
            if tag != "latest" and "${" not in tag:
                version = tag
        for row in _port_rows(sname, svc.get("ports"), interp_env):
            if row["var"]:
                port_vars.add(row["var"])
            draft["ports"].append(row)
        draft["storage"] += _volume_rows(sname, svc.get("volumes"))
    draft["version"] = version or "1.0"

    # ports: loopback, unprivileged, one variable each
    pre = _prefix(app_id)
    seen_vars: set[str] = set()
    for row in draft["ports"]:
        row["publish"] = not row["range"]
        row["label"] = ""
        if row["host"] < PORT_MIN:
            new = {80: 8080, 443: 8443}.get(row["host"], row["host"] + 10000)
            draft["fixed"].append(f"port {row['host']} moved to {new} (ports below 1024 need root)")
            row["host"] = new
        var = row["var"]
        if not var or not ENV_KEY_RE.match(var) or var in seen_vars:
            var = f"{pre}_{_prefix(row['service'])}_PORT"
            if var in seen_vars:
                var = f"{pre}_{_prefix(row['service'])}_{row['container']}_PORT"
        row["autoVar"] = var != row["var"]
        seen_vars.add(var)
        row["env"] = var
        del row["var"]
    published = [i for i, r in enumerate(draft["ports"]) if r["publish"] and r["proto"] == "tcp"]
    web = next((i for i in published if draft["ports"][i]["container"] in WEB_PORTS), published[0] if published else -1)
    draft["web"]["port"] = web
    if web >= 0:
        draft["ports"][web]["label"] = "Web interface"
        draft["web"]["hostname"] = ""  # follows the id (normalize)
        draft["web"]["path"] = _health_path(services.get(draft["ports"][web]["service"]) or {})
    if any(r["publish"] for r in draft["ports"]):
        draft["fixed"].append("ports published on 127.0.0.1 only (the Gateway is for your network)")

    # storage defaults
    used = {str(r["source"]) for r in draft["storage"] if r["kind"] == "volume"}
    for row in draft["storage"]:
        row["volume"], row["folder"] = "", ""
        if row["socket"] or row["kind"] != "bind":
            row["action"] = "keep"
        elif row["source"] in SAFE_RO_FILES:
            row["action"] = "folder"
            row["folder"] = row["source"]
        elif row["file"]:
            row["action"] = "keep"
        else:
            row["action"] = "volume"
            vname = _slug(Path(row["source"].rstrip("/")).name or row["service"], "_")
            base_v, k = vname, 2
            while vname in used:
                vname, k = f"{base_v}_{k}", k + 1
            used.add(vname)
            row["volume"] = vname
            home = str(Path.home())
            src = row["source"]
            row["folder"] = (
                src if src.startswith(("~", home)) else f"~/{name.replace(' ', '')}/{Path(src.rstrip('/')).name}"
            )
        cache = any(w in (row["source"] + row["service"]).lower() for w in ("cache", "redis", "tmp", "memcached"))
        row["backup"] = row["kind"] in ("volume", "bind") and not row["socket"] and not row["file"] and not cache
    converted = sum(1 for r in draft["storage"] if r["action"] == "volume")
    if converted:
        draft["fixed"].append(f"{converted} folder{'s' if converted > 1 else ''} converted to volumes")

    # settings: ${VAR} references, the .env example and the variable files of env_file
    settings: dict[str, dict] = {}

    def add(key: str, default: str | None, required: bool, role: str, example: str | None) -> None:
        if key in port_vars or key.startswith("COMPOSE_"):
            return
        row = settings.get(key)
        if row is None:
            row = settings[key] = {
                "key": key,
                "label": humanize(key, app_id),
                "default": "",
                "kind": "text",
                "required": False,
                "role": role,
                "dropped": False,
                "description": "",
            }
        if default is not None and not row["default"]:
            row["default"] = default
        if example is not None:
            row["default"] = example
        row["required"] = row["required"] or required
        if role == "env":
            row["role"] = "env"

    for svc in services.values():
        for key, default, required in _vars_in(svc if isinstance(svc, dict) else {}):
            add(key, default, required, "interp", interp_env.get(key))
    for key, value in interp_env.items():
        if key not in settings and key not in port_vars:
            add(key, None, False, "interp", value)
    for fname, values in container_env.items():
        draft["envServices"][fname] = [s["name"] for s in draft["services"] if fname in s["envFiles"]]
        for key, value in values.items():
            add(key, None, False, "env", value)
            settings[key]["file"] = fname
    dropped = 0
    for row in settings.values():
        if is_secret(row["key"]):
            row["kind"] = "generate"
            if row["default"] and "${" not in row["default"]:
                row["dropped"] = True
                dropped += 1
            row["default"] = ""
    if dropped:
        draft["fixed"].append(f"{dropped} example secret{'s' if dropped > 1 else ''} replaced by generated ones")

    # passwords written into the Compose file itself become variables
    inline = _inline_secrets(services)
    for sname, key, _value in inline:
        add(key, None, False, "inline", None)
        settings[key].update(kind="generate", dropped=True, service=sname)
    draft["settings"] = list(settings.values())
    return normalize(draft)


def normalize(draft: dict) -> dict:
    """Values that follow others: automatic port variables and the Gateway name follow the id;
    labels of automatic settings follow it too."""
    pre = _prefix(draft.get("id", "") or "app")
    seen: set[str] = set()
    for row in draft.get("ports", []):
        if row.get("autoVar"):
            var = f"{pre}_{_prefix(row['service'])}_PORT"
            if var in seen:
                var = f"{pre}_{_prefix(row['service'])}_{row['container']}_PORT"
            row["env"] = var
        seen.add(row.get("env"))
    return draft


def _health_path(svc: dict) -> str:
    hc = svc.get("healthcheck") or {}
    test = hc.get("test") if isinstance(hc, dict) else None
    text = " ".join(test) if isinstance(test, list) else str(test or "")
    m = re.search(r"https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0)(?::\d+)?(/[A-Za-z0-9._~/\-]*)", text)
    return m.group(1) if m else "/"


def _inline_secrets(services: dict) -> list[tuple[str, str, str]]:
    out = []
    for sname, svc in services.items():
        env = svc.get("environment") if isinstance(svc, dict) else None
        pairs: list[tuple[str, str]] = []
        if isinstance(env, dict):
            pairs = [(str(k), "" if v is None else str(v)) for k, v in env.items()]
        elif isinstance(env, list):
            pairs = [tuple(str(e).split("=", 1)) for e in env if "=" in str(e)]  # type: ignore[misc]
        for key, value in pairs:
            if is_secret(key) and value and "$" not in value and ENV_KEY_RE.match(key):
                out.append((sname, key, value))
    return out


def _scrub_compose(text: str, services: dict) -> str:
    """*text* with inline passwords replaced by ${KEY} (line by line, keeping comments)."""
    for _sname, key, value in _inline_secrets(services):
        quoted = re.escape(value)
        patterns = [
            (rf"^(\s*-\s*[\"']?{key}=){quoted}([\"']?\s*)$", rf"\g<1>${{{key}}}\g<2>"),
            (rf"^(\s*[\"']?{key}[\"']?\s*:\s*)([\"']?){quoted}\2(\s*(#.*)?)$", rf'\g<1>"${{{key}}}"\g<3>'),
        ]
        new = text
        for pat, rep in patterns:
            new = re.sub(pat, rep, new, flags=re.M)
        if new == text:  # unusual layout: write the parsed file back instead
            data = parse_compose(text)
            env = data["services"][_sname].get("environment")
            if isinstance(env, dict):
                env[key] = f"${{{key}}}"
            else:
                data["services"][_sname]["environment"] = [
                    f"{key}=${{{key}}}" if str(e).startswith(key + "=") else e for e in env
                ]
            new = _dump(data)
        text = new
    return text


# ------------------------------------------------------------------ checks
def _home_path(path: str) -> bool:
    home = str(Path.home())
    return path.startswith("~/") or path == "~" or path == home or path.startswith(home + "/")


def check(draft: dict, taken: set[str] | None = None) -> dict:
    """Problems of a draft: {"issues": [...], "errors": {field: message}, "blockers": n,
    "warnings": n}. Issues: {id, level (block|warn|ok), tab, title, detail, actions}."""
    issues: list[dict] = []
    errors: dict[str, str] = {}

    def issue(iid: str, level: str, tab: str, title: str, detail: str = "", actions=()) -> None:
        if level == "warn" and iid in draft.get("acks", []):
            level = "ok"
        issues.append(
            {
                "id": iid,
                "level": level,
                "tab": tab,
                "title": title,
                "detail": detail,
                "actions": [{"id": a, "label": label, "primary": i == 0} for i, (a, label) in enumerate(actions)],
            }
        )

    # basics
    if not APP_ID_RE.match(draft.get("id", "")):
        errors["id"] = "lowercase letters, digits and -, 2 to 41 characters"
    elif draft.get("id") in (taken or set()) and draft.get("id") != draft.get("edits"):
        errors["id"] = "another application already uses this id"
    if not str(draft.get("name", "")).strip():
        errors["name"] = "a name is needed"
    if not str(draft.get("version", "")).strip():
        errors["version"] = "a version is needed"

    existing = draft.get("kind") == "existing"
    enabled = {s["name"] for s in draft.get("services", []) if s["enabled"]}
    if not existing:
        try:
            data = parse_compose(draft["compose"])
        except ValidationError as exc:
            return {"issues": [], "errors": {"compose": exc.message}, "blockers": 1, "warnings": 0}
        services = data["services"]
        if not enabled:
            issue("noservices", "block", "services", "No service is included", "Include at least one service.")
        for key in ("include",):
            if data.get(key):
                issue(
                    key, "block", "safety", "The file includes other Compose files", "Combine them into one file first."
                )
        for top in ("secrets", "configs"):
            for sname, spec in (data.get(top) or {}).items():
                if isinstance(spec, dict) and spec.get("file"):
                    issue(
                        f"{top}:{sname}",
                        "block",
                        "safety",
                        f"{top[:-1]} {sname} reads the file {spec['file']}",
                        "Files next to the Compose file are not part of the application; use a setting instead.",
                    )
        for s in draft["services"]:
            name = s["name"]
            svc = services.get(name) or {}
            if not s["enabled"]:
                continue
            for dep in s["depends"]:
                if dep not in enabled:
                    issue(
                        f"depends:{name}:{dep}",
                        "block",
                        "services",
                        f"{name} needs {dep}, which is left out",
                        actions=[("include", f"Include {dep}")],
                    )
            image = s["imageNew"] or s["image"]
            if s["build"] and not image:
                acts = (
                    []
                    if any(name in o["depends"] for o in draft["services"] if o["enabled"])
                    else [("leave", "Leave this service out")]
                )
                issue(
                    f"build:{name}",
                    "block",
                    "services",
                    f"{name} is built from source code",
                    "NexusOS pulls published images and never builds. Enter an image on the Services tab.",
                    acts,
                )
            elif _floating(image):
                issue(
                    f"latest:{name}",
                    "warn",
                    "services",
                    f"{name} uses :latest" if ":" in image.rsplit("/", 1)[-1] else f"{name} has no version tag",
                    "Each update may bring a different version. Pinning keeps the version you tested.",
                    [("pin", "Pin current version"), ("keep", "Keep")],
                )
            if "extends" in svc:
                issue(f"extends:{name}", "block", "safety", f"{name} extends another file", "Combine the files first.")
            drops = set(s["drop"])
            if svc.get("privileged") and "privileged" not in drops:
                issue(
                    f"privileged:{name}",
                    "block",
                    "safety",
                    f"{name} runs privileged",
                    "A privileged container controls the whole computer.",
                    [("drop", "Turn privileged mode off")],
                )
            for key, what in (
                ("network_mode", "the computer's network"),
                ("pid", "the computer's processes"),
                ("ipc", "the computer's shared memory"),
            ):
                if str(svc.get(key, "")) == "host" and key not in drops:
                    issue(
                        f"{key}:{name}",
                        "block",
                        "safety",
                        f"{name} uses {what} ({key}: host)",
                        "The application gets its own network and processes instead.",
                        [("drop", "Remove it")],
                    )
            for key, what in (
                ("cap_add", "extra privileges"),
                ("devices", "devices of this computer"),
                ("security_opt", "relaxed security options"),
            ):
                if svc.get(key) and key not in drops:
                    shown = ", ".join(map(str, svc[key])) if isinstance(svc[key], list) else str(svc[key])
                    issue(
                        f"{key}:{name}",
                        "warn",
                        "safety",
                        f"{name} asks for {what}",
                        shown,
                        [("accept", "Accept"), ("drop", "Remove")],
                    )
            # rootless Docker cannot write these kernel settings: the container would not start
            if svc.get("domainname") and "domainname" not in drops:
                issue(
                    f"domainname:{name}",
                    "block",
                    "safety",
                    f"{name} sets a domain name ({svc['domainname']})",
                    "Rootless Docker cannot change it and the container would not start. "
                    "Put the domain in the hostname instead (e.g. ldap.example.lan).",
                    [("drop", "Remove it")],
                )
            if svc.get("sysctls") and "sysctls" not in drops:
                shown = ", ".join(svc["sysctls"]) if isinstance(svc["sysctls"], (list, dict)) else str(svc["sysctls"])
                issue(
                    f"sysctls:{name}",
                    "warn",
                    "safety",
                    f"{name} changes kernel settings",
                    f"{shown} — rootless Docker may refuse these and the container would not start.",
                    [("drop", "Remove"), ("accept", "Keep")],
                )
        for r in draft["storage"]:
            if r["service"] not in enabled or r["action"] == "remove":
                continue
            rid = f"{r['service']}:{r['index']}"
            if r["socket"]:
                issue(
                    f"socket:{rid}",
                    "block",
                    "safety",
                    f"{r['service']} mounts the Docker socket",
                    f"{r['source']}:{r['target']} — that gives the app full control over Docker on this computer. "
                    "NexusOS does not run apps with it.",
                    [("remove", "Remove this mount")],
                )
            elif r["kind"] == "bind" and r["file"] and r["action"] == "keep":
                issue(
                    f"file:{rid}",
                    "block",
                    "storage",
                    f"{r['service']} mounts the file {r['source']}",
                    "That file is not part of the application. Leave it out, or keep a file from your home folder.",
                    [("remove", "Leave this file out"), ("folder", "Use a file from my home folder")],
                )
            elif r["kind"] == "bind" and r["action"] == "folder":
                folder = r["folder"].strip()
                if folder in SAFE_RO_FILES and r["ro"]:
                    continue
                if not folder.startswith(("/", "~")) or not _home_path(folder):
                    issue(
                        f"outside:{rid}",
                        "block",
                        "storage",
                        f"{r['service']} would use {folder or 'no folder'}",
                        "Only folders in your home folder can be kept; anything else becomes a volume.",
                        [("volume", "Use a volume instead")],
                    )
                else:
                    issue(
                        f"folder:{rid}",
                        "warn",
                        "storage",
                        f"{r['service']} keeps a folder from your computer",
                        f"{folder} → {r['target']} · the app can "
                        f"{'read' if r['ro'] else 'read and change'} files there.",
                        [("accept", "Accept"), ("volume", "Use a volume instead")],
                    )
            elif r["kind"] == "bind" and r["action"] == "keep":
                issue(
                    f"bind:{rid}",
                    "block",
                    "storage",
                    f"{r['service']} mounts {r['source']}",
                    "Choose a volume or a folder in your home folder.",
                    [("volume", "Use a volume")],
                )
            if r["action"] == "volume" and not re.match(r"^[a-z0-9][a-z0-9_.-]*$", r["volume"] or ""):
                errors[f"volume:{rid}"] = "volume names use lowercase letters, digits, _ . -"
    for st in draft.get("settings", []):
        if st.get("role") == "inline" and st["kind"] == "generate":
            issue(
                f"inline:{st['key']}",
                "warn",
                "settings",
                f"{st['key']} was written in the Compose file",
                "NexusOS does not keep passwords in files and generates a new one. If another service expects "
                "the old value (for example a database password the app assumes), set it in Settings instead.",
                [("accept", "Generate a new one"), ("ask", "Ask me at install")],
            )
    # ports
    seen: dict[int, str] = {}
    for i, p in enumerate(draft.get("ports", [])):
        if not p.get("publish") or (not existing and p["service"] not in enabled):
            continue
        if p.get("range"):
            issue(
                f"range:{i}",
                "block",
                "ports",
                f"{p['service']} publishes a port range",
                "Ranges are not supported; publish single ports.",
                [("unpublish", "Don't publish it")],
            )
            continue
        host = p.get("host")
        if not isinstance(host, int) or not PORT_MIN <= host <= PORT_MAX:
            errors[f"port:{i}"] = f"{PORT_MIN}–{PORT_MAX}"
        elif host in seen:
            errors[f"port:{i}"] = f"also used by {seen[host]}"
        else:
            seen[host] = p.get("label") or p["service"]
        if p.get("env") and not ENV_KEY_RE.match(p["env"]):
            errors[f"portvar:{i}"] = "UPPERCASE_NAME"
    web = draft.get("web", {})
    if web.get("port", -1) >= 0 and not re.match(r"^/[A-Za-z0-9._~/\-]*$", web.get("path", "")):
        errors["health"] = "a path starting with /"
    # settings
    keys = set()
    for s in draft.get("settings", []):
        if not ENV_KEY_RE.match(s["key"]):
            issue(
                f"var:{s['key']}",
                "block",
                "settings",
                f"The variable {s['key']} is not in capital letters",
                "NexusOS settings use names like MY_SETTING; rename it in the Compose file.",
            )
        if "\n" in str(s.get("default", "")) or "'" in str(s.get("default", "")):
            errors[f"setting:{s['key']}"] = "one line, without '"
        keys.add(s["key"])
    clash = keys & {p.get("env") for p in draft.get("ports", []) if p.get("publish")}
    for key in clash:
        errors[f"setting:{key}"] = "also a port variable"
    blockers = sum(1 for i in issues if i["level"] == "block") + len(errors)
    warnings = sum(1 for i in issues if i["level"] == "warn")
    return {"issues": issues, "errors": errors, "blockers": blockers, "warnings": warnings}


def apply_action(draft: dict, issue_id: str, action: str) -> dict:
    """*draft* with the one-click fix *action* of *issue_id* applied (pinning is pin())."""
    d = copy.deepcopy(draft)
    kind, _, rest = issue_id.partition(":")
    if action in ("keep", "accept"):
        if issue_id not in d["acks"]:
            d["acks"].append(issue_id)
        return d
    if (
        kind
        in ("privileged", "network_mode", "pid", "ipc", "cap_add", "devices", "security_opt", "domainname", "sysctls")
        and action == "drop"
    ):
        for s in d["services"]:
            if s["name"] == rest and kind not in s["drop"]:
                s["drop"].append(kind)
        return d
    if kind == "build" and action == "leave":
        for s in d["services"]:
            if s["name"] == rest:
                s["enabled"] = False
        return d
    if kind == "depends" and action == "include":
        dep = rest.split(":", 1)[1]
        for s in d["services"]:
            if s["name"] == dep:
                s["enabled"] = True
        return d
    if kind == "inline" and action == "ask":
        for st in d["settings"]:
            if st["key"] == rest:
                st["kind"] = "ask"
        return d
    if kind == "range" and action == "unpublish":
        d["ports"][int(rest)]["publish"] = False
        return d
    if kind in ("socket", "file", "outside", "folder", "bind"):
        service, index = rest.rsplit(":", 1)
        for r in d["storage"]:
            if r["service"] == service and r["index"] == int(index):
                if action == "remove":
                    r["action"] = "remove"
                elif action == "volume":
                    r["action"] = "volume"
                    r["volume"] = r["volume"] or _slug(Path(r["source"].rstrip("/")).name or service, "_")
                elif action == "folder":
                    r["action"] = "folder"
                    r["folder"] = r["folder"] or f"~/{d['name'].replace(' ', '')}/{Path(r['source']).name}"
        return d
    raise ValidationError(f"unknown fix {action!r} for {issue_id!r}")


# ------------------------------------------------------------------ image digests
_ACCEPT = ", ".join(
    [
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.docker.distribution.manifest.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
    ]
)


def _registry_of(name: str) -> tuple[str, str]:
    first, _, rest = name.partition("/")
    if rest and ("." in first or ":" in first or first == "localhost"):
        host, repo = first, rest
    else:
        host, repo = "registry-1.docker.io", name if "/" in name else f"library/{name}"
    if host == "docker.io":
        host = "registry-1.docker.io"
    return host, repo


def image_digest(image: str, transport=None) -> str:
    """The digest the registry serves for *image* now (anonymous, as ``docker pull`` would)."""
    name, tag, digest = split_image(image)
    if digest:
        return digest
    host, repo = _registry_of(name)
    url = f"https://{host}/v2/{repo}/manifests/{tag}"
    headers = {"Accept": _ACCEPT}
    try:
        with httpx.Client(timeout=15, transport=transport, follow_redirects=True) as client:
            resp = client.head(url, headers=headers)
            if resp.status_code == 401:
                challenge = resp.headers.get("www-authenticate", "")
                params = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
                if not params.get("realm", "").startswith("https://"):
                    raise NexusError(f"{host} asks for a sign-in NexusOS cannot do")
                query = {k: v for k, v in params.items() if k in ("service", "scope")}
                token = client.get(params["realm"], params=query).json()
                headers["Authorization"] = f"Bearer {token.get('token') or token.get('access_token')}"
                resp = client.head(url, headers=headers)
            if resp.status_code == 200 and not resp.headers.get("docker-content-digest"):
                resp = client.get(url, headers=headers)
    except httpx.HTTPError as exc:
        raise NexusError(f"cannot reach {host}", hint=str(exc)) from exc
    found = resp.headers.get("docker-content-digest", "")
    if resp.status_code != 200 or not found.startswith("sha256:"):
        raise NexusError(f"{name}:{tag} was not found on {host} (HTTP {resp.status_code})")
    return found


def pin(draft: dict, service: str, transport=None) -> dict:
    d = copy.deepcopy(draft)
    for s in d["services"]:
        if s["name"] == service:
            image = s["imageNew"] or s["image"]
            name, tag, _ = split_image(image)
            s["imageNew"] = f"{name}:{tag}@{image_digest(image, transport)}"
            if f"latest:{service}" in d["acks"]:
                d["acks"].remove(f"latest:{service}")
    return d


# ------------------------------------------------------------------ Git
def _git(args: list[str], timeout: float = 300) -> runner.CommandResult:
    env = {**runner.safe_env(), "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "/bin/false"}
    base = ["git", "-c", "protocol.allow=never", "-c", "protocol.https.allow=always", "-c", "core.hooksPath=/dev/null"]
    return runner.run([*base, *args], timeout=timeout, env=env)


def git_files(url: str, ref: str = "") -> dict:
    """Compose and variable files of a Git repository at *ref* (default branch when empty):
    {"commit", "files": [{"path", "kind" (compose|env), "services", "text"}]}. Only those files
    are downloaded (a blob-less shallow fetch); nothing is kept on disk."""
    url = url.strip().removesuffix("/")
    ref = ref.strip() or "HEAD"
    if not GIT_URL_RE.match(url):
        raise ValidationError("use an https:// repository address")
    if ref != "HEAD" and not GIT_REF_RE.match(ref):
        raise ValidationError("invalid branch, tag or commit")
    work = Path(tempfile.mkdtemp(prefix="nexus-git-", dir=paths.data_dir()))
    try:
        if not _git(["init", "-q", str(work)]).ok:
            raise NexusError("git is not available")
        g = ["-C", str(work)]
        result = _git([*g, "fetch", "-q", "--depth", "1", "--filter=blob:none", url, ref])
        if not result.ok:
            result = _git([*g, "fetch", "-q", "--depth", "1", url, ref])
        if not result.ok:
            raise NexusError("the repository could not be read", hint=runner.first_line(result.stderr))
        commit = _git([*g, "rev-parse", "FETCH_HEAD"]).stdout.strip()
        names = _git([*g, "ls-tree", "-r", "--name-only", "FETCH_HEAD"]).stdout.splitlines()
        files = []
        for path in names:
            if path.count("/") > 4:
                continue
            kind = "compose" if COMPOSE_FILE_RE.search(path) else "env" if ENV_FILE_RE.search(path) else None
            if not kind:
                continue
            size = _git([*g, "cat-file", "-s", f"FETCH_HEAD:{path}"]).stdout.strip()
            if not size.isdigit() or int(size) > MAX_FILE:
                continue
            text = _git([*g, "cat-file", "-p", f"FETCH_HEAD:{path}"]).stdout
            entry = {"path": path, "kind": kind, "services": 0, "text": text}
            if kind == "compose":
                try:
                    entry["services"] = len(parse_compose(text)["services"])
                except ValidationError:
                    continue
            files.append(entry)
            if len(files) >= 40:
                break
        if not any(f["kind"] == "compose" for f in files):
            raise NexusError("no Docker Compose file was found in the repository")
        files.sort(key=lambda f: (f["kind"] != "compose", f["path"].count("/"), f["path"]))
        return {"commit": commit, "files": files}
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ------------------------------------------------------------------ rendering
def _volume_entry(r: dict) -> Any:
    ro = ":ro" if r["ro"] else ""
    if r["action"] == "volume":
        return f"{r['volume']}:{r['target']}{ro}"
    if r["action"] == "folder":
        return f"{r['folder'].strip()}:{r['target']}{ro}"
    return r["original"]


def render_override(draft: dict) -> str:
    data = parse_compose(draft["compose"])
    services: dict[str, dict] = {}
    by_service = {s["name"]: s for s in draft["services"]}
    new_volumes: list[str] = []
    for name, svc in data["services"].items():
        svc = svc if isinstance(svc, dict) else {}
        s = by_service.get(name, {"enabled": True, "drop": [], "imageNew": "", "envFiles": []})
        o: dict[str, Any] = {}
        if not s["enabled"]:
            o["profiles"] = [OFF_PROFILE]
            services[name] = o
            continue
        if s["imageNew"]:
            o["image"] = s["imageNew"]
        rows = [p for p in draft["ports"] if p["service"] == name]
        if "ports" in svc:
            out = [
                f"127.0.0.1:${{{p['env']}:-{p['host']}}}:{p['container']}" + ("/udp" if p["proto"] == "udp" else "")
                for p in rows
                if p["publish"] and not p.get("range")
            ]
            o["ports"] = Override(out) if out else Reset([])
        vols = [r for r in draft["storage"] if r["service"] == name]
        if any(r["kind"] == "bind" or r["action"] != "keep" for r in vols):
            o["volumes"] = Override([_volume_entry(r) for r in vols if r["action"] != "remove"])
            new_volumes += [r["volume"] for r in vols if r["action"] == "volume"]
        for key in s["drop"]:
            o[key] = (
                False if key == "privileged" else Reset([] if key in ("cap_add", "devices", "security_opt") else None)
            )
        env: dict[str, str] = {}
        if s.get("envFiles"):
            o["env_file"] = Reset([])
            for st in draft["settings"]:
                if st["role"] == "env" and st.get("file") in s["envFiles"]:
                    env[st["key"]] = f"${{{st['key']}}}"
        for st in draft["settings"]:
            if st["role"] == "inline" and st.get("service") == name:
                env[st["key"]] = f"${{{st['key']}}}"
        if env:
            o["environment"] = env
        if o:
            services[name] = o
    out: dict[str, Any] = {"services": services}
    declared = set((data.get("volumes") or {}).keys())
    extra = [v for v in dict.fromkeys(new_volumes) if v not in declared]
    if extra:
        out["volumes"] = {v: {} for v in extra}
    head = f"# Generated by NexusOS for {draft['id']}; applied after compose.yaml. Edit the application instead.\n"
    return head + _dump(out)


def _web(draft: dict) -> dict | None:
    i = draft["web"].get("port", -1)
    if i is None or i < 0 or i >= len(draft["ports"]) or not draft["ports"][i]["publish"]:
        return None
    return draft["ports"][i]


def render_registry(draft: dict, base: dict | None = None) -> dict:
    """The registry entry (a dict AppDefinition accepts). *base*: the entry being edited."""
    entry: dict[str, Any] = copy.deepcopy(base) if base else {}
    entry.update(
        id=draft["id"],
        name=draft["name"].strip(),
        version=str(draft["version"]).strip(),
        summary=draft["summary"].strip() or f"{draft['name'].strip()} (added from a Compose file)",
        category=draft["category"] or "Applications",
    )
    if not base:
        entry.update(status="available", description="", status_reason="")
        src = draft.get("source") or {}
        if src.get("repo"):
            entry["homepage"] = src["repo"]
        backup = [
            r["volume"] if r["action"] == "volume" else r["source"]
            for r in draft["storage"]
            if r["backup"] and r["action"] in ("volume", "keep") and r["kind"] in ("volume", "bind") and not r["socket"]
        ]
        entry["deployment"] = {
            "method": "compose",
            "project": f"nexus-{draft['id']}",
            "files": [COMPOSE_NAME, OVERRIDE_NAME],
            "backup_volumes": list(dict.fromkeys(backup)),
        }
    else:
        entry["deployment"]["backup_volumes"] = [b["name"] for b in draft.get("backups", []) if b["on"]]
    names: set[str] = set()
    web = _web(draft)
    ports = []
    for p in draft["ports"]:
        if not p["publish"] or p.get("range"):
            continue
        if not base and not next((s for s in draft["services"] if s["name"] == p["service"]), {}).get("enabled", True):
            continue
        pname = p.get("name") or ("web" if p is web else _slug(f"{p['service']}-{p['container']}"))
        while pname in names:
            pname += "-2"
        names.add(pname)
        row = {"name": pname, "host_port": int(p["host"])}
        if p.get("env"):
            row["env"] = p["env"]
        if p.get("label"):
            row["label"] = p["label"]
        ports.append(row)
    entry["ports"] = ports
    config = []
    old = {c["key"]: c for c in (base or {}).get("config", [])}
    for s in draft["settings"]:
        row = dict(old.get(s["key"], {}))
        row["key"] = s["key"]
        if s.get("label"):
            row["label"] = s["label"]
        if s.get("description"):
            row["description"] = s["description"]
        row.pop("default", None)
        if s["kind"] == "generate":
            row.update(
                secret=True,
                generate=row.get("generate")
                if row.get("generate", "none") != "none"
                else ("password" if re.search(r"PASS|PWD", s["key"]) else "hex32"),
            )
            row.pop("required", None)
        elif s["kind"] == "ask":
            row.update(secret=True, generate="none", required=True)
        else:
            row.update(secret=False, generate="none")
            if s.get("default") not in (None, ""):
                row["default"] = str(s["default"])
            elif old.get(s["key"], {}).get("required"):
                row["required"] = True
        config.append(row)
    entry["config"] = config
    entry.pop("health", None)
    entry.pop("gateway", None)
    contract = dict(entry.get("contract") or {})
    if web:
        url = f"http://127.0.0.1:{int(web['host'])}{draft['web']['path'] or '/'}"
        entry["health"] = {"url": url, "expect_status": int(draft["web"].get("status") or 200)}
        entry["gateway"] = {
            "suggested_hostname": (draft["web"].get("hostname") or f"{draft['id']}.nexus.lan").strip(),
            "backend_port": int(web["host"]),
            "websocket": bool(draft["web"].get("websocket")),
        }
        contract["health_endpoint"] = url
    contract["authentication"] = "local" if draft["web"].get("auth", True) else "none"
    entry["contract"] = contract
    return entry


def sanitized_env(text: str, draft: dict) -> str:
    """A variable file with the values of secrets removed."""
    secret = {s["key"] for s in draft["settings"] if s["kind"] != "text"}
    out = []
    for line in (text or "").splitlines():
        key = line.split("=", 1)[0].removeprefix("export ").strip()
        if "=" in line and not line.lstrip().startswith("#") and (key in secret or is_secret(key)):
            line = f"{line.split('=', 1)[0]}="
        out.append(line)
    return "\n".join(out) + ("\n" if out else "")


def render(draft: dict, base: dict | None = None, base_dir: Path | None = None) -> dict[str, str]:
    """The files of the application (name -> text): "registry.yaml" plus the files of its
    directory. *base*/*base_dir*: the registry entry and files of an application being edited."""
    stored = copy.deepcopy(draft)
    stored.pop("issues", None)
    files: dict[str, str] = {}
    if draft.get("kind") == "existing":
        entry = render_registry(draft, base)
        for rel in entry["deployment"].get("files", []):
            files[rel] = (base_dir / rel).read_text()
    else:
        data = parse_compose(draft["compose"])
        files[COMPOSE_NAME] = _scrub_compose(draft["compose"], data["services"])
        files[OVERRIDE_NAME] = render_override(draft)
        env_text = "\n".join(
            f"# {name}\n{sanitized_env(text, draft)}" for name, text in draft.get("envFiles", {}).items() if text
        )
        if env_text:
            files[ENV_NAME] = env_text
        stored["compose"] = files[COMPOSE_NAME]
        stored["envFiles"] = {k: sanitized_env(v, draft) for k, v in draft.get("envFiles", {}).items()}
        entry = render_registry(draft)
    AppDefinition(**entry)  # validates
    head = "# Added with NexusOS (Nexus Applications → Add). Edit it from the application's menu.\n"
    if draft.get("kind") == "existing":
        head = f"# Your changes to {draft['edits']}; remove this file (Restore original) to undo.\n"
    files["registry.yaml"] = head + yaml.safe_dump(entry, sort_keys=False, allow_unicode=True)
    stored["saved_at"] = time.time()
    files[DRAFT_NAME] = json.dumps(stored, indent=1)
    return files


# ------------------------------------------------------------------ static check of saved files
def static_problems(files: dict[str, str]) -> list[str]:
    """What the saved files would run that NexusOS never runs (Compose merged statically, as
    the privileged agent checks it before writing /etc/nexusos/apps)."""
    problems = []
    try:
        entry = AppDefinition(**yaml.safe_load(files["registry.yaml"]))
    except (KeyError, ValueError, TypeError, yaml.YAMLError) as exc:
        return [f"invalid definition: {exc}"]
    merged: dict[str, dict] = {}
    for rel in entry.deployment.files if entry.deployment else []:
        if rel not in files:
            return [f"missing file {rel}"]
        if not rel.endswith((".yaml", ".yml")):
            continue
        data = yaml.load(files[rel], Loader=_Loader) or {}  # noqa: S506
        for name, svc in (data.get("services") or {}).items():
            cur = merged.setdefault(name, {})
            for key, value in (svc or {}).items():
                cur[key] = value  # later files win: !override / !reset replace
    for name, svc in merged.items():
        if OFF_PROFILE in (svc.get("profiles") or []):
            continue
        if svc.get("privileged") is True:
            problems.append(f"{name} runs privileged")
        for key in ("network_mode", "pid", "ipc"):
            if str(svc.get(key, "")) == "host":
                problems.append(f"{name} uses {key}: host")
        for v in _volume_rows(name, svc.get("volumes")):
            if v["socket"]:
                problems.append(f"{name} mounts the Docker socket")
        for p in svc.get("ports") or []:
            text = str(p.get("host_ip", "")) if isinstance(p, dict) else str(p)
            if isinstance(p, dict) and text not in ("127.0.0.1", "::1"):
                problems.append(f"{name} publishes a port beyond 127.0.0.1")
            elif not isinstance(p, dict) and not text.startswith(("127.0.0.1:", "[::1]:")):
                problems.append(f"{name} publishes {text} beyond 127.0.0.1")
    return problems


# ------------------------------------------------------------------ storage
def user_dir() -> Path:
    return registry.user_apps_dir()


def system_dir() -> Path:
    return registry.system_apps_dir()


def write_files(base: Path, app_id: str, files: dict[str, str], mode: int = 0o600) -> None:
    """Write an application's files under *base* (registry/<id>.yaml and <id>/...)."""
    if not APP_ID_RE.match(app_id):
        raise ValidationError("invalid application id")
    (base / "registry").mkdir(parents=True, exist_ok=True)
    target = base / app_id
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for name, text in files.items():
        if name == "registry.yaml":
            continue
        if "/" in name or name.startswith("..") or not name:
            raise ValidationError(f"invalid file name {name!r}")
        path = target / name
        path.write_text(text)
        os.chmod(path, mode)
    reg = base / "registry" / f"{app_id}.yaml"
    tmp = reg.with_suffix(".yaml.new")
    tmp.write_text(files["registry.yaml"])
    os.chmod(tmp, mode)
    os.replace(tmp, reg)


def remove_files(base: Path, app_id: str) -> None:
    if not APP_ID_RE.match(app_id):
        raise ValidationError("invalid application id")
    (base / "registry" / f"{app_id}.yaml").unlink(missing_ok=True)
    shutil.rmtree(base / app_id, ignore_errors=True)


def load_draft(app: AppDefinition) -> dict:
    """The form of an application: the saved draft of one added here, or a draft of a
    registry entry (built-in applications: name, ports, settings, health, backups)."""
    d = registry.files_dir(app)
    saved = d / DRAFT_NAME
    if app.origin != "builtin" and saved.is_file() and not app.edited:
        draft = json.loads(saved.read_text())
        draft["scope"] = "system" if app.origin == "system" else "user"
        draft["edits"] = app.id
        return draft
    web_port = app.gateway.backend_port if app.gateway else None
    ports = []
    web = -1
    for i, p in enumerate(app.ports):
        if p.host_port == web_port and web < 0:
            web = i
        ports.append(
            {
                "service": p.name,
                "name": p.name,
                "container": 0,
                "proto": "tcp",
                "host": p.host_port,
                "env": p.env,
                "label": p.label,
                "publish": True,
                "range": False,
                "fixedVar": True,
            }
        )
    path = "/"
    if app.health:
        m = re.match(r"^https?://[^/]+(/.*)$", app.health.url)
        path = m.group(1) if m else "/"
    settings = []
    for f in app.config:
        kind = "generate" if f.generate != "none" else "ask" if f.secret else "text"
        settings.append(
            {
                "key": f.key,
                "label": f.label or humanize(f.key, app.id),
                "default": "" if f.secret else (f.default or ""),
                "kind": kind,
                "required": f.required,
                "role": "env",
                "dropped": False,
                "description": f.description,
            }
        )
    raw = yaml.safe_load((registry.files_dir(app).parent / "registry" / f"{app.id}.yaml").read_text())
    volumes = list(dict.fromkeys([*raw["deployment"].get("backup_volumes", []), *(_named_volumes(app))]))
    return {
        "kind": "existing",
        "id": app.id,
        "name": app.name,
        "summary": app.summary,
        "category": app.category,
        "version": app.version,
        "scope": "system" if app.origin == "system" else "user",
        "edits": app.id,
        "source": {"kind": "existing"},
        "compose": "",
        "envFiles": {},
        "services": [],
        "ports": ports,
        "settings": settings,
        "storage": [],
        "backups": [{"name": v, "on": v in raw["deployment"].get("backup_volumes", [])} for v in volumes],
        "web": {
            "port": web,
            "path": path,
            "status": app.health.expect_status if app.health else 200,
            "websocket": bool(app.gateway and app.gateway.websocket),
            "auth": app.contract.authentication != "none",
            "hostname": app.gateway.suggested_hostname if app.gateway else "",
        },
        "acks": [],
        "fixed": [],
        "envServices": {},
        "builtin": True,
    }


def _named_volumes(app: AppDefinition) -> list[str]:
    out = []
    d = registry.files_dir(app)
    for rel in app.deployment.files if app.deployment else []:
        if rel.endswith((".yaml", ".yml")) and (d / rel).is_file():
            try:
                data = yaml.load((d / rel).read_text(), Loader=_Loader) or {}  # noqa: S506
            except yaml.YAMLError:
                continue
            out += [str(k) for k in (data.get("volumes") or {})]
    return out


def base_entry(app: AppDefinition) -> tuple[dict, Path]:
    """The registry entry and file directory an edit of *app* starts from: the original
    (built-in or shared) entry, not an earlier edit."""
    d = registry.files_dir(app)
    raw = yaml.safe_load((d.parent / "registry" / f"{app.id}.yaml").read_text())
    for key in ("origin", "edited"):
        raw.pop(key, None)
    return raw, d


# ------------------------------------------------------------------ save, remove
SAVE_NAMES_RE = re.compile(r"^(\.env\.example|[A-Za-z0-9][A-Za-z0-9._-]{0,80})$")
MAX_TOTAL = 2 * 1024 * 1024


def taken_ids() -> set[str]:
    return set(registry.load_registry(deployed=False))


def preview(draft: dict) -> dict:
    """{check, files} for the form: the problems and, once there are none, the files."""
    normalize(draft)
    result = check(draft, taken_ids())
    files: dict[str, str] = {}
    if not result["blockers"]:
        try:
            files = _render_for(draft)
            files.pop(DRAFT_NAME, None)
        except (ValidationError, ValueError, NexusError) as exc:
            result["errors"]["render"] = getattr(exc, "message", str(exc))
            result["blockers"] += 1
    return {"check": result, "files": files}


def _render_for(draft: dict) -> dict[str, str]:
    if draft.get("kind") == "existing":
        base, base_dir = base_entry(registry.get(draft["edits"], deployed=False))
        return render(draft, base, base_dir)
    return render(draft)


def validate_files(files: dict[str, str]) -> None:
    """Raise when *files* would not be accepted: names, sizes, the definition, what the merged
    Compose configuration runs."""
    if "registry.yaml" not in files:
        raise ValidationError("no definition")
    if sum(len(t.encode()) for t in files.values()) > MAX_TOTAL:
        raise ValidationError("the application files are larger than 2 MB")
    for name in files:
        if name != "registry.yaml" and not SAVE_NAMES_RE.match(name):
            raise ValidationError(f"invalid file name {name!r}")
    problems = static_problems(files)
    if problems:
        raise ValidationError("the application cannot be added: " + "; ".join(problems))


def compose_check(app_id: str, files: dict[str, str]) -> None:
    """``docker compose config`` on the files with placeholder values (skipped without Docker)."""
    if runner.which("docker") is None:
        return
    from nexus_core import compose

    entry = AppDefinition(**yaml.safe_load(files["registry.yaml"]))
    if entry.deployment.upstream_compose:
        return  # the release's own Compose file is downloaded at install, and checked then
    with tempfile.TemporaryDirectory(prefix="nexus-check-", dir=paths.data_dir()) as tmp:
        d = Path(tmp)
        for name, text in files.items():
            if name != "registry.yaml":
                (d / name).write_text(text)
        env = {f.key: "x" for f in entry.config}
        env.update({p.env: str(p.host_port) for p in entry.ports if p.env})
        compose.write_env_file(d / ".env", env)
        yml = [d / f for f in entry.deployment.files if f.endswith((".yaml", ".yml"))]
        ok, message = compose.validate(entry.deployment.project, yml, d / ".env")
        if not ok:
            raise ValidationError("Docker Compose does not accept the files", hint=message[:400])


def save(draft: dict, on_event=None) -> str:
    """Write the application (this user, or every user through the privileged agent) and
    remove the previous copy when its id or place changed. Returns the id."""
    from nexus_core import agent_client
    from nexus_core.apps import lifecycle

    emit = on_event or (lambda event: None)
    normalize(draft)
    result = check(draft, taken_ids())
    if result["blockers"]:
        first = next((i["title"] for i in result["issues"] if i["level"] == "block"), None)
        raise ValidationError(first or "; ".join(f"{k}: {v}" for k, v in result["errors"].items()))
    edits = draft.get("edits")
    old = registry.get(edits, deployed=False) if edits else None
    if old and draft["id"] != edits and edits in lifecycle.installed_ids():
        raise ValidationError("an installed application keeps its id")
    files = _render_for(draft)
    validate_files(files)
    compose_check(draft["id"], files)
    if draft.get("scope") == "system":
        emit({"type": "step", "message": "saving for every user"})
        agent_client.call(
            "apps.custom.save", {"id": draft["id"], "files": files}, label=f"Add {draft['name']} for every user"
        )
        if (user_dir() / "registry" / f"{draft['id']}.yaml").exists():
            remove_files(user_dir(), draft["id"])
    else:
        write_files(user_dir(), draft["id"], files)
        if old and old.origin == "system" and old.id == draft["id"]:
            emit({"type": "step", "message": "removing the copy for every user"})
            agent_client.call("apps.custom.remove", {"id": old.id}, label=f"Remove {old.name} for every user")
    if old and old.id != draft["id"] and old.origin in ("user", "system"):
        if old.origin == "user":
            remove_files(user_dir(), old.id)
        else:
            agent_client.call("apps.custom.remove", {"id": old.id}, label=f"Remove {old.name} for every user")
    return draft["id"]


def remove(app_id: str) -> None:
    """Remove an added application from the list, or an edit of a built-in one (restores the
    original). Installed added applications must be uninstalled first."""
    from nexus_core import agent_client
    from nexus_core.apps import lifecycle

    app = registry.get(app_id, deployed=False)
    if app.origin == "builtin":
        raise ValidationError(f"{app.name} is part of NexusOS and cannot be removed")
    if not app.edited and app_id in lifecycle.installed_ids():
        raise ValidationError(f"uninstall {app.name} first")
    if app.origin == "user":
        remove_files(user_dir(), app_id)
    else:
        agent_client.call("apps.custom.remove", {"id": app_id}, label=f"Remove {app.name} for every user")
