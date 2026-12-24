"""End-to-end application health: Docker, endpoints, Gateway route and NGINX (all mocked)."""

from __future__ import annotations

import json
import time

import httpx
import pytest
from nexus_core import paths
from nexus_core.apps import health, lifecycle, registry
from nexus_core.gateway.model import Route, dump_route


@pytest.fixture
def app(repo_root):
    return registry.get("ollama", repo_root / "applications")


def running(app_id="ollama", status="running"):
    rows = [
        {"name": "ollama", "state": "running", "health": "healthy"},
        {"name": "open-webui", "state": "running", "health": "starting" if status == "starting" else "healthy"},
    ]
    return lifecycle.AppState(id=app_id, installed=True, status=status, services=rows)


def transport(seen, codes=None):
    codes = codes or {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), request.headers.get("host")))
        for key, code in codes.items():
            if key in str(request.url):
                return httpx.Response(code)
        return httpx.Response(200)

    return httpx.MockTransport(handler)


def expose(monkeypatch, mode, hostname="ai.nexus.lan"):
    monkeypatch.setattr(lifecycle, "exposure", lambda app_id: {"mode": mode, "hostname": hostname})


def save_route(approved=True, applied=True):
    gdir = paths.gateway_dir()
    (gdir / "routes").mkdir(parents=True, exist_ok=True)
    route = Route(
        id="ollama", hostname="ai.nexus.lan", backend_port=3000, tls="internal-ca", app_id="ollama", approved=approved
    )
    (gdir / "routes" / "ollama.yaml").write_text(dump_route(route))
    if applied:
        (gdir / "state.json").write_text(json.dumps({"applied_at": time.time() + 1}))


def by_id(rep):
    return {c["id"]: c for c in rep["checks"]}


def test_stopped_application_is_off_and_not_probed(app, monkeypatch):
    expose(monkeypatch, "local")
    seen = []
    state = lifecycle.AppState(
        id="ollama", installed=True, status="stopped", services=[{"name": "ollama", "state": "exited"}]
    )
    rep = health.report(app, state, transport=transport(seen))
    assert rep["overall"] == "off" and seen == []
    assert set(by_id(rep)) == {"containers", "route"}


def test_local_application_checks_endpoint_and_web_port(app, monkeypatch):
    expose(monkeypatch, "local")
    seen = []
    rep = health.report(app, running(), transport=transport(seen))
    checks = by_id(rep)
    assert rep["overall"] == "ok" and rep["summary"] == "all checks pass"
    assert checks["endpoint"]["state"] == "ok" and checks["web"]["state"] == "ok"
    assert checks["route"]["state"] == "off"  # not published is not a problem
    assert [u for u, _ in seen] == ["http://127.0.0.1:11434/api/version", "http://127.0.0.1:3000/"]


def test_failing_endpoint_names_the_broken_link(app, monkeypatch):
    expose(monkeypatch, "local")
    rep = health.report(app, running(), transport=transport([], {"11434": 500}))
    assert rep["overall"] == "failed"
    assert rep["summary"].startswith("Service endpoint:") and "500" in rep["summary"]


def test_starting_containers_are_a_warning(app, monkeypatch):
    expose(monkeypatch, "local")
    rep = health.report(app, running(status="starting"), transport=transport([]))
    assert rep["overall"] == "warning" and "open-webui starting" in rep["summary"]


def test_published_without_route_fails(app, monkeypatch):
    expose(monkeypatch, "lan")
    rep = health.report(app, running(), transport=transport([]), nginx_state="active")
    assert rep["overall"] == "failed" and "no route" in by_id(rep)["route"]["detail"]


def test_pending_route_is_a_warning_and_not_requested(app, monkeypatch):
    expose(monkeypatch, "lan")
    save_route(approved=False)
    seen = []
    rep = health.report(app, running(), transport=transport(seen), nginx_state="active")
    assert by_id(rep)["route"]["state"] == "warning" and "approval" in by_id(rep)["route"]["detail"]
    assert "proxy" not in by_id(rep)
    assert all("127.0.0.1/" not in u or ":" in u.split("//")[1].split("/")[0] for u, _ in seen)


def test_route_saved_after_last_apply_is_a_warning(app, monkeypatch):
    expose(monkeypatch, "lan")
    save_route(applied=False)
    rep = health.report(app, running(), transport=transport([]), nginx_state="active")
    assert "not applied" in by_id(rep)["route"]["detail"]


def test_request_through_nginx_uses_the_route_host(app, monkeypatch):
    expose(monkeypatch, "lan")
    save_route()
    seen = []
    rep = health.report(app, running(), transport=transport(seen), nginx_state="active")
    checks = by_id(rep)
    assert checks["route"]["state"] == "ok" and checks["proxy"]["state"] == "ok"
    assert ("https://127.0.0.1/", "ai.nexus.lan") in seen
    assert checks["certificate"]["state"] == "warning"  # no certificate issued in the test


def test_bad_gateway_means_nginx_cannot_reach_the_app(app, monkeypatch):
    expose(monkeypatch, "lan")
    save_route()
    rep = health.report(app, running(), transport=transport([], {"https://127.0.0.1/": 502}), nginx_state="active")
    assert rep["overall"] == "failed" and "cannot reach" in by_id(rep)["proxy"]["detail"]


def test_nginx_down_fails(app, monkeypatch):
    expose(monkeypatch, "lan")
    save_route()
    rep = health.report(app, running(), transport=transport([]), nginx_state="inactive")
    assert by_id(rep)["nginx"]["state"] == "failed" and "proxy" not in by_id(rep)


def test_transitions_are_tracked_and_notified_once(app):
    lifecycle.app_dir("ollama").mkdir(parents=True)

    def rep(overall, at):
        return {"app": "ollama", "overall": overall, "summary": "Web interface: no answer", "checks": [], "at": at}

    previous, _ = health.track(rep("ok", 1.0))
    assert previous == "unknown" and health.notification(app, previous, rep("ok", 1.0)) is None
    assert health.track(rep("ok", 2.0))[0] is None  # unchanged: no event, no notification
    previous, data = health.track(rep("failed", 3.0))
    note = health.notification(app, previous, rep("failed", 3.0))
    assert note["severity"] == "error" and "unhealthy" in note["title"] and data["since"] == 3.0
    previous, data = health.track(rep("ok", 4.0))
    assert "healthy again" in health.notification(app, previous, rep("ok", 4.0))["title"]
    assert [e["overall"] for e in health.history("ollama")["events"]] == ["ok", "failed", "ok"]
    assert health.notification(app, "ok", rep("off", 5.0)) is None  # stopping is not an alert


def test_check_installed_survives_a_broken_application(monkeypatch):
    monkeypatch.setattr(lifecycle, "installed_ids", lambda: ["ghost"])
    results = health.check_installed()
    assert results[0]["report"]["overall"] == "failed" and results[0]["notification"] is None
