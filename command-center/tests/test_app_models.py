"""Ollama as a Nexus Application: model choices, downloads with progress, removals."""

from __future__ import annotations

import json

import httpx
import pytest
from nexus_core.apps import lifecycle, registry
from nexus_core.errors import ValidationError


@pytest.fixture
def ollama_app():
    return registry.get("ollama")


def test_registry_entry(ollama_app):
    assert ollama_app.installable and ollama_app.models.api == "http://127.0.0.1:11434"
    assert [p.host_port for p in ollama_app.ports] == [11434, 3000]  # the AI page's API, the web chat
    assert ollama_app.name == "Nexus AI" and ollama_app.gateway.backend_port == 3000
    defaults = [c.name for c in ollama_app.models.choices if c.default]
    assert defaults == ["llama3.2:3b"]
    assert all(c.size for c in ollama_app.models.choices)


def test_nexus_ai_is_one_project_on_one_network():
    import yaml
    from nexus_core.apps.registry import registry_dir

    compose = yaml.safe_load((registry_dir() / "ollama" / "compose.yaml").read_text())
    ollama, webui = compose["services"]["ollama"], compose["services"]["open-webui"]
    assert webui["environment"]["OLLAMA_BASE_URL"] == "http://ollama:11434"  # service name, not localhost
    assert ollama["networks"] == webui["networks"] == ["ai"]
    assert webui["depends_on"]["ollama"]["condition"] == "service_healthy"
    assert all(p.startswith("127.0.0.1:") for svc in (ollama, webui) for p in svc["ports"])
    assert {"ollama", "open-webui"} <= set(compose["volumes"])
    assert ollama["healthcheck"] and webui["healthcheck"]


@pytest.mark.parametrize("api", ["http://0.0.0.0:11434", "http://192.168.1.2:11434", "https://example.com"])
def test_model_api_must_be_loopback(api):
    with pytest.raises(ValueError, match="loopback"):
        registry.Models(api=api)


@pytest.mark.parametrize("name", ["llama3.2:3b; rm -rf /", "../x", "", "-x"])
def test_invalid_model_names_are_refused(ollama_app, name):
    with pytest.raises(ValidationError):
        lifecycle._check_models(ollama_app, [name])


def test_models_only_for_model_applications():
    with pytest.raises(ValidationError, match="no models"):
        lifecycle._check_models(registry.get("open-webui"), ["llama3.2:3b"])


def _ollama(requests: list):
    """A fake Ollama API: version, streaming pull, delete, tags."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        requests.append((request.method, request.url.path, body.get("model")))
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.40.22"})
        if request.url.path == "/api/pull":
            lines = [
                {"status": "pulling manifest"},
                {"status": "pulling abc", "total": 2_000_000_000, "completed": 0},
                {"status": "pulling abc", "total": 2_000_000_000, "completed": 1_000_000_000},
                {"status": "pulling abc", "total": 2_000_000_000, "completed": 2_000_000_000},
                {"status": "success"},
            ]
            return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines).encode())
        if request.url.path == "/api/delete":
            return httpx.Response(200)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "llama3.2:3b", "size": 1}]})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_pull_reports_steps_percent_and_phases(ollama_app):
    events, requests = [], []
    lifecycle._pull_models(ollama_app, ["llama3.2:3b", "gemma3:4b"], events.append, transport=_ollama(requests))
    steps = [e["message"] for e in events if e["type"] == "step"]
    assert steps == ["downloading model llama3.2:3b (1 of 2)", "downloading model gemma3:4b (2 of 2)"]
    percents = [e["percent"] for e in events if e["type"] == "progress"][:3]
    assert percents == [0, 50, 100]
    logs = [e["line"] for e in events if e["type"] == "log"][:3]
    assert logs == ["llama3.2:3b: pulling manifest", "llama3.2:3b: pulling abc", "llama3.2:3b: success"]
    assert [r for r in requests if r[1] == "/api/pull"] == [
        ("POST", "/api/pull", "llama3.2:3b"),
        ("POST", "/api/pull", "gemma3:4b"),
    ]


def test_set_models_removes_then_downloads(ollama_app, monkeypatch):
    requests = []
    monkeypatch.setattr(lifecycle, "installed_ids", lambda: ["ollama"])
    have = lifecycle.set_models("ollama", ["gemma3:4b"], ["mistral:7b"], transport=_ollama(requests))
    calls = [(m, p) for m, p, _ in requests if p != "/api/version"]
    assert calls == [("DELETE", "/api/delete"), ("POST", "/api/pull"), ("GET", "/api/tags")]
    assert have == ["llama3.2:3b"]


def test_set_models_refuses_contradictions(monkeypatch):
    monkeypatch.setattr(lifecycle, "installed_ids", lambda: ["ollama"])
    with pytest.raises(ValidationError, match="both"):
        lifecycle.set_models("ollama", ["gemma3:4b"], ["gemma3:4b"], transport=_ollama([]))


def test_installed_models_is_empty_while_stopped(monkeypatch):
    monkeypatch.setattr(lifecycle, "installed_ids", lambda: ["ollama"])

    def down(request):
        raise httpx.ConnectError("refused")

    assert lifecycle.installed_models("ollama", transport=httpx.MockTransport(down)) == []


def test_install_downloads_models_after_the_app_is_recorded(monkeypatch, tmp_path):
    from nexus_core import compose
    from nexus_core.apps import host_setup

    order = []
    monkeypatch.setattr(lifecycle, "install_plan", lambda app, components=None: ([], host_setup.HostPlan()))
    monkeypatch.setattr(lifecycle, "app_dir", lambda app_id: tmp_path / app_id)
    monkeypatch.setattr(lifecycle, "_state_file", lambda app_id: tmp_path / f"{app_id}.json")
    monkeypatch.setattr(compose, "validate", lambda *a: (True, ""))
    monkeypatch.setattr(compose, "run_action", lambda *a, **k: order.append("compose " + a[2]))
    monkeypatch.setattr(lifecycle, "_ensure_loopback_only", lambda *a, **k: order.append("ports"))
    monkeypatch.setattr(
        lifecycle,
        "_pull_models",
        lambda app, names, emit, **k: order.append(("models", names, (tmp_path / "ollama.json").exists())),
    )
    monkeypatch.setattr(lifecycle, "status", lambda app_id, root=None: None)
    lifecycle.install("ollama", models=["llama3.2:3b", "llama3.2:3b"])
    assert order == ["compose up", "ports", ("models", ["llama3.2:3b"], True)]
