"""NexusApps overview: counts, attention items, resources, addresses, what can be installed."""

from __future__ import annotations

from pathlib import Path

from nexus_core import runner
from nexus_core.apps import lifecycle, overview, registry

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "command-center/frontend/qml/Main.qml"


def _svc(name, container, state, code=0):
    return {"name": name, "container": container, "state": state, "exit_code": code}


def _pairs():
    apps = registry.load_registry(ROOT / "applications")
    states = {
        "ollama": lifecycle.AppState(
            id="ollama",
            installed=True,
            version=apps["ollama"].version,
            status="running",
            services=[_svc("ollama", "o-1", "running"), _svc("open-webui", "w-1", "running")],
        ),
        "private-cloud": lifecycle.AppState(
            id="private-cloud",
            installed=True,
            version="0000000",
            status="running",
            services=[_svc("forge", "f-1", "running")],
        ),
        "ansible-ui": lifecycle.AppState(
            id="ansible-ui", installed=True, version="x", status="exited", services=[_svc("ui", "a-1", "exited", 1)]
        ),
    }
    return [(a, states.get(a.id, lifecycle.AppState(id=a.id, installed=False))) for a in apps.values()]


def test_summary():
    health = {
        "ollama": {"overall": "ok", "summary": "healthy", "checks": []},
        "private-cloud": {
            "overall": "warning",
            "summary": "Gateway route cloud.nexus.local is waiting for your approval",
            "checks": [{"id": "route", "state": "warning"}],
        },
    }
    stats = {"o-1": {"cpu": 9.5, "memory": 2e9}, "w-1": {"cpu": 2.5, "memory": 3e8}, "f-1": {"cpu": 1.0, "memory": 4e8}}
    exposures = {"ollama": {"mode": "lan", "hostname": "ai.nexus.lan", "https": False}}
    out = overview.summary(
        _pairs(),
        health,
        stats,
        exposure=lambda i: exposures.get(i, {"mode": "local", "hostname": ""}),
        total_memory=16e9,
    )
    c = out["counts"]
    assert (c["installed"], c["running"], c["attention"], c["published"]) == (3, 2, 2, 1)
    assert c["total"] > c["installed"] and out["memory"] == {"used": 2.7e9, "total": 16e9}
    att = {a["app"]: a for a in out["attention"]}
    assert att["ansible-ui"]["action"] == "start" and att["ansible-ui"]["text"] == "stopped (exit code 1)"
    assert att["private-cloud"]["action"] == "gateway" and "ollama" not in att
    rows = {r["id"]: r for r in out["installed"]}
    assert rows["ollama"]["cpu"] == 12.0 and rows["ollama"]["address"] == {
        "text": "http://ai.nexus.lan",
        "scope": "network",
    }
    assert rows["ansible-ui"]["cpu"] is None and rows["ansible-ui"]["address"]["scope"] == "local"
    assert rows["private-cloud"]["update"] and not rows["ollama"]["update"]
    assert {a["id"] for a in out["available"]} & set(rows) == set()
    assert all(registry.get(a["id"], ROOT / "applications").installable for a in out["available"])


def test_container_stats(monkeypatch):
    rows = (
        '{"Name":"o-1","CPUPerc":"12.50%","MemUsage":"2GiB / 15.5GiB"}\n'
        '{"Name":"w-1","CPUPerc":"--","MemUsage":"300MiB / 15.5GiB"}\nnot json\n'
    )
    monkeypatch.setattr(overview.runner, "run", lambda args, timeout=0: runner.CommandResult(tuple(args), 0, rows, ""))
    stats = overview.container_stats()
    assert stats["o-1"] == {"cpu": 12.5, "memory": 2 * 1024**3}
    assert stats["w-1"] == {"cpu": 0.0, "memory": 300 * 1024**2}


def test_apps_category_opens_the_page_without_a_panel():
    qml = MAIN.read_text()
    assert 'if (catId === "apps") { flyout = false; window.navigate("applications", "overview"); return }' in qml
    assert "&& !noPanel" in qml
