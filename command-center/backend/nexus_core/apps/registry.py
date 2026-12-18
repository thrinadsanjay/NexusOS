"""Application registry and integration contract (validated YAML)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from nexus_core import paths
from nexus_core.errors import NexusError, ValidationError

APP_ID_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{1,40}$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
ENV_KEY_RE = re.compile(r"^[A-Z_][A-Z0-9_]{0,63}$")
Status = Literal["available", "experimental", "planned", "unavailable"]


class ConfigField(BaseModel):
    key: str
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


class Contract(BaseModel):
    """What an application declares to integrate with the Command Center."""

    api_endpoint: str | None = None
    health_endpoint: str | None = None
    authentication: Literal["none", "local", "oidc", "keycloak-optional"] = "local"
    navigation: list[dict[str, str]] = Field(default_factory=list)
    embed: Literal["none", "window", "webview"] = "window"
    permissions: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)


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


def load_registry(root: Path | None = None) -> dict[str, AppDefinition]:
    root = root or registry_dir()
    apps: dict[str, AppDefinition] = {}
    for path in sorted((root / "registry").glob("*.yaml")):
        try:
            app = AppDefinition(**(yaml.safe_load(path.read_text()) or {}))
        except (yaml.YAMLError, ValueError, TypeError) as exc:
            raise ValidationError(f"invalid registry entry {path.name}: {exc}") from exc
        if app.id != path.stem:
            raise ValidationError(f"registry file {path.name} declares id {app.id}")
        if app.deployment:
            for rel in app.deployment.files:
                if not (root / app.id / rel).is_file():
                    raise ValidationError(f"{app.id}: deployment file missing: {rel}")
        apps[app.id] = app
    for app in apps.values():
        for dep in app.dependencies.applications:
            if dep not in apps:
                raise ValidationError(f"{app.id} depends on unknown application {dep}")
    return apps


def get(app_id: str, root: Path | None = None) -> AppDefinition:
    apps = load_registry(root)
    if app_id not in apps:
        raise NexusError(f"unknown application {app_id!r}", hint="list applications with `nexus apps list`")
    return apps[app_id]
