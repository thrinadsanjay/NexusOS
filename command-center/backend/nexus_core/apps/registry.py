"""Application registry and integration contract (validated YAML)."""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

from nexus_core import paths
from nexus_core.errors import NexusError, ValidationError

log = logging.getLogger(__name__)
APP_ID_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{1,40}$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
ENV_KEY_RE = re.compile(r"^[A-Z_][A-Z0-9_]{0,63}$")
Status = Literal["available", "experimental", "planned", "unavailable"]


class ConfigField(BaseModel):
    key: str
    label: str = ""  # shown instead of the key (e.g. "Public host name")
    description: str = ""
    secret: bool = False
    default: str | None = None
    # hex16: 16 random bytes as 32 hex characters (AES-256 keys given as text);
    # hex32: 32 random bytes as 64 hex characters
    generate: Literal["none", "password", "token", "hex16", "hex32"] = "none"
    required: bool = False
    length: int | None = None  # exact number of characters the application accepts

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        if not ENV_KEY_RE.match(v):
            raise ValueError(f"invalid config key {v!r}")
        return v


class Port(BaseModel):
    name: str
    host_port: int
    bind: str = "127.0.0.1"
    label: str = ""  # e.g. "Mail (SMTP)"; default from the name (web, api, tls)
    # the .env variable the Compose files publish this port with ("${ENV:-host_port}"): set,
    # the port can be changed before and after install; unset, it is fixed
    env: str | None = None

    @field_validator("env")
    @classmethod
    def _env(cls, v: str | None) -> str | None:
        if v is not None and not ENV_KEY_RE.match(v):
            raise ValueError(f"invalid port variable {v!r}")
        return v

    @model_validator(mode="after")
    def _loopback(self) -> Port:
        if self.bind not in ("127.0.0.1", "::1"):
            raise ValueError("application ports must be published on loopback; use the Gateway for LAN access")
        return self


class Health(BaseModel):
    url: str  # http://127.0.0.1:<port>/<path>
    expect_status: int = 200

    @field_validator("url")
    @classmethod
    def _local(cls, v: str) -> str:
        if not re.match(r"^https?://(127\.0\.0\.1|\[::1\]|localhost):\d{1,5}/[A-Za-z0-9._~/\-]*$", v):
            raise ValueError("health checks must target a loopback URL")
        return v


class GatewayHint(BaseModel):
    suggested_hostname: str
    backend_port: int
    websocket: bool = False
    path_prefix: str = "/"


class Dependencies(BaseModel):
    host_packages: list[str] = Field(default_factory=list)
    host_ports_listening: list[int] = Field(default_factory=list, description="services that must already run")
    applications: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    # Fixed host preparations Install may perform (each shown and confirmed first):
    #   xrdp-loopback         xrdp listens on 127.0.0.1:3389 only (admin operation xrdp.loopback)
    #   docker-host-loopback  rootless Docker maps 10.0.2.2 to the host's loopback, so the app
    #                         reaches a loopback-only host service; RDP_HOST is set to it
    host_setup: list[Literal["xrdp-loopback", "docker-host-loopback"]] = Field(default_factory=list)


class Deployment(BaseModel):
    model_config = ConfigDict(extra="forbid")  # e.g. a stale build_from_source is an error

    method: Literal["compose"] = "compose"
    project: str
    source_repo: str | None = None
    source_ref: str | None = None
    # source_repo/source_ref pin a commit of the application's release branch (main), which
    # holds only compose.yml, .env.example, README and config files. NexusOS downloads those
    # files, never source code, and pulls the images they name (pinned by digest).
    upstream_compose: str | None = Field(default=None, description="compose file path inside the source repo")
    files: list[str] = Field(default_factory=list, description="NexusOS deployment files (relative to the app dir)")
    backup_volumes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _pins(self) -> Deployment:
        if self.source_repo:
            if not self.source_repo.startswith("https://github.com/"):
                raise ValueError("source repositories must be https GitHub URLs")
            if not self.source_ref or not SHA_RE.match(self.source_ref):
                raise ValueError("source_ref must pin a full 40-character commit SHA")
            if not self.upstream_compose or "/" in self.upstream_compose:
                raise ValueError("a release names its compose file at the top of the release branch")
        return self


MODEL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._\-/]{0,100}(:[a-z0-9._\-]{1,64})?$")


class ModelChoice(BaseModel):
    """A model the user may tick for download (Ollama library name, ``name:tag``)."""

    name: str
    label: str
    size: str = ""  # approximate download size, shown next to the checkbox
    note: str = ""
    default: bool = False

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not MODEL_NAME_RE.match(v):
            raise ValueError(f"invalid model name {v!r}")
        return v


class Models(BaseModel):
    """Models an AI runtime application can download after it starts (Ollama HTTP API)."""

    api: str  # loopback base URL of the application's Ollama API
    choices: list[ModelChoice] = Field(default_factory=list)

    @field_validator("api")
    @classmethod
    def _local(cls, v: str) -> str:
        if not re.match(r"^http://(127\.0\.0\.1|\[::1\]):\d{1,5}$", v):
            raise ValueError("the model API must be a loopback URL (http://127.0.0.1:<port>)")
        return v


class SignInExtra(BaseModel):
    label: str  # e.g. "Desktop password"
    key: str  # a secret configuration key


class SignIn(BaseModel):
    """The account to sign in to the application with, from its own generated settings: shown
    on the application's page on request (the values are read from its .env then, never kept)."""

    username: str = ""  # a fixed name ("admin")
    username_key: str | None = None  # or the configuration key holding it
    password_key: str
    # the application creates the account on its first start only: changing the value in
    # Settings later does not change the account's password
    first_run_only: bool = False
    extra: list[SignInExtra] = Field(default_factory=list)


class Contract(BaseModel):
    """What an application declares to integrate with the Command Center."""

    api_endpoint: str | None = None
    health_endpoint: str | None = None
    authentication: Literal["none", "local", "oidc", "keycloak-optional"] = "local"
    navigation: list[dict[str, str]] = Field(default_factory=list)
    embed: Literal["none", "window", "webview"] = "window"
    permissions: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)
    signin: SignIn | None = None


class Component(BaseModel):
    """An optional part of an application (a Compose profile), chosen at install and later."""

    id: str
    label: str
    description: str = ""
    default: bool = True
    profile: str
    services: list[str] = Field(default_factory=list)  # removed when the component is turned off
    ports: list[str] = Field(default_factory=list)  # names of the ports only it publishes
    gateway: bool = False  # it is the web interface the Gateway publishes


class Replacement(BaseModel):
    """An older application this one supersedes: installing removes it (data kept) and, with
    *component* enabled, copies its *volumes* (its name -> ours) into the new project."""

    app: str
    component: str | None = None
    volumes: dict[str, str] = Field(default_factory=dict)


class AppDefinition(BaseModel):
    id: str
    name: str
    version: str
    summary: str
    description: str = ""
    category: str = "Applications"
    status: Status
    status_reason: str = ""
    homepage: str | None = None
    deployment: Deployment | None = None
    config: list[ConfigField] = Field(default_factory=list)
    ports: list[Port] = Field(default_factory=list)
    health: Health | None = None
    gateway: GatewayHint | None = None
    dependencies: Dependencies = Field(default_factory=Dependencies)
    contract: Contract = Field(default_factory=Contract)
    resources: dict[str, str] = Field(default_factory=dict)
    models: Models | None = None
    components: list[Component] = Field(default_factory=list)
    replaces: list[Replacement] = Field(default_factory=list)
    # set by load_registry, never read from the YAML: where the entry comes from
    #   builtin  the package's registry (/usr/share/nexusos/applications)
    #   system   added for every user (/etc/nexusos/apps)
    #   user     added by this user (~/.local/share/nexusos/custom-apps)
    # edited: a system or user entry that replaces a built-in one with the same id
    origin: Literal["builtin", "system", "user"] = "builtin"
    edited: bool = False
    _dir: Path | None = PrivateAttr(default=None)

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not APP_ID_RE.match(v):
            raise ValueError("invalid application id")
        return v

    @model_validator(mode="after")
    def _installable(self) -> AppDefinition:
        if self.status in ("available", "experimental") and self.deployment is None:
            raise ValueError(f"{self.id}: installable applications need a deployment definition")
        if self.status in ("planned", "unavailable") and not self.status_reason:
            raise ValueError(f"{self.id}: explain why the application is {self.status}")
        return self

    @model_validator(mode="after")
    def _port_vars(self) -> AppDefinition:
        names = [p.env for p in self.ports if p.env]
        if len(names) != len(set(names)) or set(names) & {f.key for f in self.config}:
            raise ValueError(f"{self.id}: port variables must be unique and not configuration keys")
        return self

    @model_validator(mode="after")
    def _signin_keys(self) -> AppDefinition:
        s = self.contract.signin
        if s is None:
            return self
        fields = {f.key: f for f in self.config}
        if not (s.username or s.username_key):
            raise ValueError(f"{self.id}: contract.signin needs a username or username_key")
        for key in [k for k in (s.username_key,) if k]:
            if key not in fields:
                raise ValueError(f"{self.id}: contract.signin key {key} is not a configuration key")
        for key in [s.password_key, *(e.key for e in s.extra)]:
            if key not in fields or not fields[key].secret:
                raise ValueError(f"{self.id}: contract.signin key {key} must be a secret configuration key")
        return self

    @property
    def installable(self) -> bool:
        return self.status in ("available", "experimental")


def registry_dir() -> Path:
    override = os.environ.get("NEXUSOS_APP_REGISTRY")
    if override:
        return Path(override)
    installed = paths.share_dir() / "applications"
    if installed.exists():
        return installed
    return Path(__file__).resolve().parents[4] / "applications"  # repository checkout


def user_apps_dir() -> Path:
    """Applications this user added (or built-in ones they edited)."""
    return paths.data_dir() / "custom-apps"


def system_apps_dir() -> Path:
    """Applications added for every user (written by the privileged agent)."""
    return Path(os.environ.get("NEXUSOS_SYSTEM_APPS", "/etc/nexusos/apps"))


def files_dir(app: AppDefinition, root: Path | None = None) -> Path:
    """The directory holding *app*'s deployment files."""
    return app._dir or (root or registry_dir()) / app.id


PORT_MIN, PORT_MAX = 1024, 65535  # rootless Docker cannot publish privileged ports
_URL_PORT_RE = re.compile(r"^(https?://(?:127\.0\.0\.1|\[::1\]|localhost)):(\d{1,5})(?=/|$)")


def port_value(value: str) -> int | None:
    """*value* as a host port NexusOS publishes, or None."""
    value = str(value).strip()
    if not value.isdigit():
        return None
    port = int(value)
    return port if PORT_MIN <= port <= PORT_MAX else None


def with_ports(app: AppDefinition, values: dict[str, str]) -> AppDefinition:
    """*app* with the host ports chosen in *values* (port variable -> port): its ports, health
    check, Gateway backend, contract endpoints and model API follow. Invalid values are ignored
    here (build_env rejects them)."""
    moved: dict[int, int] = {}
    ports = []
    for p in app.ports:
        new = port_value(values.get(p.env, "")) if p.env else None
        if new and new != p.host_port:
            moved[p.host_port] = new
            p = p.model_copy(update={"host_port": new})
        ports.append(p)
    if not moved:
        return app

    def url(u: str | None) -> str | None:
        if not u:
            return u
        m = _URL_PORT_RE.match(u)
        if not m or int(m.group(2)) not in moved:
            return u
        return f"{m.group(1)}:{moved[int(m.group(2))]}{u[m.end() :]}"

    update: dict = {
        "ports": ports,
        "contract": app.contract.model_copy(
            update={
                "api_endpoint": url(app.contract.api_endpoint),
                "health_endpoint": url(app.contract.health_endpoint),
            }
        ),
    }
    if app.health:
        update["health"] = app.health.model_copy(update={"url": url(app.health.url)})
    if app.gateway and app.gateway.backend_port in moved:
        update["gateway"] = app.gateway.model_copy(update={"backend_port": moved[app.gateway.backend_port]})
    if app.models:
        update["models"] = app.models.model_copy(update={"api": url(app.models.api)})
    return app.model_copy(update=update)


def deployed_ports(app_id: str) -> dict[str, str]:
    """Port variables from an installed application's .env (empty when not installed)."""
    env = paths.data_dir() / "apps" / app_id / ".env"
    try:
        lines = env.read_text().splitlines()
    except OSError:
        return {}
    pairs = (line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))
    return {k.strip(): v.strip().strip("'\"") for k, v in pairs}


def _read_entry(path: Path, base: Path) -> AppDefinition:
    try:
        data = yaml.safe_load(path.read_text()) or {}
        data.pop("origin", None)
        data.pop("edited", None)
        app = AppDefinition(**data)
    except (yaml.YAMLError, ValueError, TypeError, OSError) as exc:
        raise ValidationError(f"invalid registry entry {path.name}: {exc}") from exc
    if app.id != path.stem:
        raise ValidationError(f"registry file {path.name} declares id {app.id}")
    if app.deployment:
        for rel in app.deployment.files:
            if "/" in rel or not (base / app.id / rel).is_file():
                raise ValidationError(f"{app.id}: deployment file missing: {rel}")
    app._dir = base / app.id
    return app


def load_registry(
    root: Path | None = None, deployed: bool = True, custom: bool | None = None
) -> dict[str, AppDefinition]:
    """The registry; with *deployed*, installed applications carry the host ports they were
    installed with (their .env) instead of the registry defaults. *custom* (default: when
    *root* is not given) adds the applications added for every user and by this user; an
    added entry with the id of a built-in one replaces it (an edit)."""
    root = root or registry_dir()
    if custom is None:
        custom = root == registry_dir()
    apps: dict[str, AppDefinition] = {}
    for path in sorted((root / "registry").glob("*.yaml")):
        apps[path.stem] = _read_entry(path, root)
    builtin = set(apps)
    if custom:
        for origin, base in (("system", system_apps_dir()), ("user", user_apps_dir())):
            for path in sorted((base / "registry").glob("*.yaml")) if (base / "registry").is_dir() else []:
                try:
                    app = _read_entry(path, base)
                except ValidationError as exc:  # a broken added entry never hides the others
                    log.warning("skipping %s: %s", path, exc.message)
                    continue
                d = app._dir
                app = app.model_copy(update={"origin": origin, "edited": app.id in builtin})
                app._dir = d
                apps[app.id] = app
    for app_id, app in list(apps.items()):
        if deployed and any(p.env for p in app.ports):
            d = app._dir
            app = with_ports(app, deployed_ports(app.id))
            app._dir = d
            apps[app_id] = app
    for app in apps.values():
        for dep in app.dependencies.applications:
            if dep not in apps:
                raise ValidationError(f"{app.id} depends on unknown application {dep}")
    return apps


def get(app_id: str, root: Path | None = None, deployed: bool = True) -> AppDefinition:
    apps = load_registry(root, deployed)
    if app_id not in apps:
        raise NexusError(f"unknown application {app_id!r}", hint="list applications with `nexus apps list`")
    return apps[app_id]
