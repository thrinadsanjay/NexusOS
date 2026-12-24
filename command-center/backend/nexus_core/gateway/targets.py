"""Backends the Gateway can route to: running containers with a published TCP port.

NGINX runs on the host, so it reaches a container only through a port the container publishes
on the host. Ports published on loopback or on every address are offered as 127.0.0.1:<port>;
containers without a published port are not reachable from NGINX and are not offered.
Containers of Nexus Applications carry the application's suggested hostname and options, and
only the port the registry names for the Gateway is offered (Nexus AI: the web chat on 3000,
never the Ollama API on 11434, which has no authentication); applications without a gateway
block are not offered at all.
"""

from __future__ import annotations

import re

from nexus_core import docker
from nexus_core.apps import registry
from nexus_core.gateway.model import ROUTE_ID_RE

# "127.0.0.1:3000->8080/tcp", "0.0.0.0:80->80/tcp", ":::80->80/tcp", "[::]:80->80/tcp"
PUBLISHED_RE = re.compile(r"^(?P<ip>.*):(?P<port>\d{1,5})->(?P<target>\d{1,5})/tcp$")
# Addresses a published port listens on that include the host loopback (not a bind).
LOOPBACK_OR_ANY = {"", "0.0.0.0", "127.0.0.1", "::", "[::]", "::1", "[::1]"}  # noqa: S104


def _route_id(name: str) -> str:
    candidate = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:41]
    return candidate if ROUTE_ID_RE.match(candidate) else "route-" + candidate[:35]


def _apps_by_project() -> dict[str, registry.AppDefinition]:
    try:
        apps = registry.load_registry()
    except Exception:  # the picker still works without registry hints
        return {}
    return {a.deployment.project: a for a in apps.values() if a.deployment}


def targets(status=None) -> list[dict]:
    """One entry per running container and published TCP port, sorted by container name."""
    status = status or docker.docker_status(include_containers=True)
    apps = _apps_by_project()
    out: dict[tuple[str, int], dict] = {}
    for c in status.containers if status.reachable else []:
        if c.state != "running":
            continue
        app = next((a for project, a in apps.items() if c.name.startswith(project + "-")), None)
        if app and not app.gateway:
            continue  # a Nexus Application without a gateway entry (Ollama: no authentication)
        for spec in c.ports:
            m = PUBLISHED_RE.match(spec)
            if not m or m["ip"] not in LOOPBACK_OR_ANY:
                continue
            port = int(m["port"])
            if app and port != app.gateway.backend_port:
                continue  # other ports of an application (e.g. an API without authentication)
            hint = app.gateway if app and app.gateway and app.gateway.backend_port == port else None
            out.setdefault(
                (c.name, port),
                {
                    "label": f"{c.name}  →  127.0.0.1:{port}" + (f"  ({app.name})" if app else ""),
                    "container": c.name,
                    "image": c.image,
                    "backend_host": "127.0.0.1",
                    "backend_port": port,
                    "route_id": app.id if hint else _route_id(c.name),
                    "hostname": hint.suggested_hostname if hint else "",
                    "path_prefix": hint.path_prefix if hint else "/",
                    "websocket": bool(hint and hint.websocket),
                    "app_id": app.id if hint else None,
                },
            )
    return [out[k] for k in sorted(out)]
