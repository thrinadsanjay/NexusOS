"""Application health: one report per installed application, end to end.

The chain an application is reached through, each link checked on its own so the report says
*where* it breaks:

    containers (Docker Engine)  ->  service endpoint (registry health URL)
    ->  web interface (the port the Gateway forwards to)
    ->  Gateway route (saved, approved, applied, NGINX running, certificate)
    ->  through the Gateway (HTTPS request to the local NGINX with the route's host name)

Docker stays the source of truth for container state; the report only reads. Transitions are
kept per application (``health.json`` in its state directory) so the UI can say "unhealthy
since 10:42" and the Command Center notifies once per change, not on every check.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Literal

import httpx

from nexus_core.apps import lifecycle
from nexus_core.apps.registry import AppDefinition

State = Literal["ok", "warning", "failed", "off"]
ORDER = {"off": 0, "ok": 1, "warning": 2, "failed": 3}
HISTORY = 50
TIMEOUT = 3.0


def _check(cid: str, label: str, state: State, detail: str, latency_ms: float | None = None, **extra) -> dict:
    return {"id": cid, "label": label, "state": state, "detail": detail, "latency_ms": latency_ms, **extra}


def _get(url: str, transport: httpx.BaseTransport | None, **kwargs) -> tuple[int | None, float, str]:
    """(status code or None, latency ms, error class)."""
    start = time.monotonic()
    try:
        with httpx.Client(timeout=TIMEOUT, transport=transport, follow_redirects=False, **kwargs) as client:
            response = client.get(url)
        return response.status_code, round((time.monotonic() - start) * 1000, 1), ""
    except httpx.HTTPError as exc:
        return None, round((time.monotonic() - start) * 1000, 1), exc.__class__.__name__


def containers_check(state: lifecycle.AppState) -> dict:
    rows = state.services or []
    summary = ", ".join(f"{r['name']} {r.get('health') or r['state']}" for r in rows) or "no containers"
    status = state.status
    if status == "running":
        return _check("containers", "Containers", "ok", summary)
    if status in ("starting", "restarting"):
        return _check("containers", "Containers", "warning", summary)
    if status in ("stopped", "not-installed"):
        return _check("containers", "Containers", "off", "stopped" if rows else "no containers (stopped)")
    return _check("containers", "Containers", "failed", summary)


def endpoint_check(app: AppDefinition, transport: httpx.BaseTransport | None = None) -> dict | None:
    if not app.health:
        return None
    code, ms, error = _get(app.health.url, transport)
    if code is None:
        return _check("endpoint", "Service endpoint", "failed", f"{app.health.url}: no answer ({error})", ms)
    ok = code == app.health.expect_status
    return _check("endpoint", "Service endpoint", "ok" if ok else "failed", f"{app.health.url} answered {code}", ms)


def web_check(app: AppDefinition, transport: httpx.BaseTransport | None = None) -> dict | None:
    """The port the Gateway forwards to (the web interface); skipped if it is the health URL's."""
    if not app.gateway:
        return None
    url = f"http://127.0.0.1:{app.gateway.backend_port}{app.gateway.path_prefix}"
    if app.health and app.health.url.startswith(f"http://127.0.0.1:{app.gateway.backend_port}/"):
        return None
    code, ms, error = _get(url, transport)
    if code is None:
        return _check("web", "Web interface", "failed", f"{url}: no answer ({error})", ms)
    return _check("web", "Web interface", "ok" if code < 500 else "failed", f"{url} answered {code}", ms)


def _applied_at() -> float | None:
    from nexus_core.gateway import status as gw_status

    try:
        return json.loads((gw_status.gateway_dir() / "state.json").read_text()).get("applied_at")
    except (OSError, ValueError):
        return None


def gateway_checks(
    app: AppDefinition,
    containers_up: bool,
    transport: httpx.BaseTransport | None = None,
    nginx_state: str | None = None,
) -> list[dict]:
    """Route, certificate and an HTTPS request through NGINX, for the access chosen at install."""
    from nexus_core import services
    from nexus_core.gateway import certs
    from nexus_core.gateway import status as gw_status

    access = lifecycle.exposure(app.id)
    if access.get("mode", "local") == "local":
        return [_check("route", "Gateway route", "off", "not published (this computer only)")]
    hostname = access.get("hostname") or ""
    try:
        routes = gw_status.routes()
    except Exception as exc:  # a broken route file must not hide the other checks
        return [_check("route", "Gateway route", "failed", f"routes cannot be read: {exc}")]
    route = next((r for r in routes if r.app_id == app.id or r.id == app.id), None)
    if route is None:
        return [_check("route", "Gateway route", "failed", f"no route for {hostname}: set Access again to save it")]
    out: list[dict] = []
    route_file = gw_status.gateway_dir() / "routes" / f"{route.id}.yaml"
    applied = _applied_at()
    saved = route_file.stat().st_mtime if route_file.exists() else 0
    if not route.approved:
        out.append(_check("route", "Gateway route", "warning", f"{route.hostname}: waiting for approval in Gateway"))
    elif not route.enabled:
        out.append(_check("route", "Gateway route", "warning", f"{route.hostname}: disabled in Gateway"))
    elif applied is None or applied < saved:
        out.append(
            _check("route", "Gateway route", "warning", f"{route.hostname}: saved, not applied yet (Gateway → Apply)")
        )
    else:
        out.append(_check("route", "Gateway route", "ok", f"{route.hostname} → 127.0.0.1:{route.backend_port}"))
    nginx = nginx_state if nginx_state is not None else services.is_active("nginx.service")
    if nginx != "active":
        out.append(_check("nginx", "NGINX", "failed", f"nginx.service is {nginx or 'not installed'}"))
        return out
    if route.tls != "none":
        try:
            cert = next((c for c in certs.inventory(gw_status.gateway_dir()) if route.hostname in c.sans), None)
        except Exception:
            cert = None
        if cert is None:
            out.append(_check("certificate", "Certificate", "warning", f"no certificate lists {route.hostname}"))
        else:
            state: State = "ok" if cert.status == "ok" else "warning" if cert.status == "warning" else "failed"
            out.append(_check("certificate", "Certificate", state, f"{cert.name}: {cert.days_left} days left"))
    if route.approved and route.enabled and containers_up:
        scheme = "https" if route.tls != "none" else "http"
        url = f"{scheme}://127.0.0.1{route.path_prefix}"
        # Host header selects the server block; the certificate is checked above, not here
        code, ms, error = _get(url, transport, verify=False, headers={"Host": route.hostname})
        if code is None:
            out.append(_check("proxy", "Through the Gateway", "failed", f"{route.hostname}: no answer ({error})", ms))
        elif code in (502, 503, 504):
            out.append(
                _check(
                    "proxy",
                    "Through the Gateway",
                    "failed",
                    f"{route.hostname}: {code} (NGINX cannot reach the application)",
                    ms,
                )
            )
        else:
            out.append(
                _check(
                    "proxy",
                    "Through the Gateway",
                    "ok" if code < 500 else "failed",
                    f"{route.hostname} answered {code}",
                    ms,
                )
            )
    return out


def report(
    app: AppDefinition,
    state: lifecycle.AppState,
    *,
    transport: httpx.BaseTransport | None = None,
    nginx_state: str | None = None,
) -> dict:
    """All checks and the overall state: ok, warning, failed or off (stopped)."""
    app = lifecycle.effective(app)  # without the components turned off (e.g. no web interface)
    checks = [containers_check(state)]
    up = checks[0]["state"] in ("ok", "warning")
    if up:
        checks += [c for c in (endpoint_check(app, transport), web_check(app, transport)) if c]
    checks += gateway_checks(app, up, transport, nginx_state)
    if not up:
        overall: State = "off" if checks[0]["state"] == "off" else "failed"
    else:
        overall = max((c["state"] for c in checks), key=lambda s: ORDER[s])
        overall = "ok" if overall == "off" else overall
    problem = next((c for c in checks if c["state"] == overall and overall in ("warning", "failed")), None)
    return {
        "app": app.id,
        "overall": overall,
        "summary": f"{problem['label']}: {problem['detail']}"
        if problem
        else ("stopped" if overall == "off" else "all checks pass"),
        "checks": checks,
        "at": time.time(),
    }


# ------------------------------------------------------------------ transitions
def _history_file(app_id: str) -> Path:
    return lifecycle.app_dir(app_id) / "health.json"


def history(app_id: str) -> dict:
    """{overall, since, events: [{at, overall, summary}]} (newest last)."""
    try:
        data = json.loads(_history_file(app_id).read_text())
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {"overall": None, "since": None, "events": []}


def track(rep: dict) -> tuple[str | None, dict]:
    """Remember *rep*; returns (previous overall or None if unchanged, history)."""
    data = history(rep["app"])
    previous = data.get("overall")
    if previous == rep["overall"]:
        return None, data
    data["overall"] = rep["overall"]
    data["since"] = rep["at"]
    event = {"at": rep["at"], "overall": rep["overall"], "summary": rep["summary"]}
    data["events"] = [*(data.get("events") or [])[-(HISTORY - 1) :], event]
    path = _history_file(rep["app"])
    if path.parent.is_dir():
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        os.replace(tmp, path)
    return previous or "unknown", data


def notification(app: AppDefinition, previous: str, rep: dict) -> dict | None:
    """The notification for a transition (None: not worth one, e.g. first check or stopped)."""
    now, was = rep["overall"], previous
    if now in ("warning", "failed") and was in ("ok", "unknown", "warning", "off"):
        if was == "unknown" and now == "warning":
            return None
        return {
            "title": f"{app.name} is {'unhealthy' if now == 'failed' else 'degraded'}",
            "body": rep["summary"],
            "severity": "error" if now == "failed" else "warning",
            "dedupe_key": f"health:{app.id}",
        }
    if now == "ok" and was in ("failed", "warning"):
        return {
            "title": f"{app.name} is healthy again",
            "body": "all checks pass",
            "severity": "info",
            "dedupe_key": f"health-ok:{app.id}",
        }
    return None


def check_installed(transport: httpx.BaseTransport | None = None) -> list[dict]:
    """Report, track and return transitions for every installed application."""
    from nexus_core.apps import registry

    out = []
    for app_id in lifecycle.installed_ids():
        try:
            app = registry.get(app_id)
            rep = report(app, lifecycle.status(app_id), transport=transport)
        except Exception as exc:  # one broken application must not stop the others
            rep = {"app": app_id, "overall": "failed", "summary": str(exc), "checks": [], "at": time.time()}
            app = None
        previous, data = track(rep)
        note = notification(app, previous, rep) if app is not None and previous is not None else None
        out.append({"report": rep, "history": data, "notification": note})
    return out
