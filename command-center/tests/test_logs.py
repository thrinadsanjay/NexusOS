"""Logs page: journal, application and service sources (found anew each time), gateway."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from nexus_core import logs, runner, services
from nexus_core.errors import ValidationError


def _result(out="", code=0):
    return lambda args, timeout=0, env=None: runner.CommandResult(tuple(args), code, out, "")


def test_journal_arguments_and_redaction(monkeypatch):
    seen = []

    def fake(args, timeout=0, env=None):
        seen.append(list(args))
        return runner.CommandResult(tuple(args), 0, "x: password=hunter2\n", "")

    monkeypatch.setattr(logs.runner, "run", fake)
    text = logs.journal("error", 99999, "nginx.service", this_boot=True)
    assert seen[0][seen[0].index("-n") : seen[0].index("-n") + 2] == ["-n", "5000"]
    assert seen[0][seen[0].index("-p") : seen[0].index("-p") + 2] == ["-p", "err"] and "-b" in seen[0]
    assert "hunter2" not in text
    logs.journal("all", 10, this_boot=False)
    assert "-p" not in seen[1] and "-b" not in seen[1]
    with pytest.raises(ValidationError):
        logs.journal("all", 10, "nginx; rm -rf /")


def test_journal_explains_missing_access(monkeypatch):
    from nexus_core import privilege

    monkeypatch.setattr(logs.runner, "run", _result("-- No entries --\n"))
    monkeypatch.setattr(privilege, "access", lambda refresh=False: SimpleNamespace(journal=False, user="alex"))
    assert "'adm' or 'systemd-journal'" in logs.journal()


def test_service_sources_are_discovered(monkeypatch):
    def units(kind="service"):
        if kind != "service":
            return []
        return [
            services.Unit(
                name="ssh.service", load="loaded", active="active", sub="running", description="SSH", approved=True
            ),
            services.Unit(name="cron.service", load="loaded", active="active", sub="running", description="cron"),
            services.Unit(
                name="nginx.service", load="not-found", active="inactive", sub="dead", description="", approved=True
            ),
        ]

    monkeypatch.setattr(logs.services, "list_units", units)
    assert [u["unit"] for u in logs.service_sources()] == ["ssh.service"]
    assert [u["unit"] for u in logs.service_sources(show_all=True)] == ["ssh.service", "cron.service"]


def test_app_sources_follow_installs(monkeypatch):
    from nexus_core.apps import lifecycle, registry

    installed = ["ollama"]
    monkeypatch.setattr(lifecycle, "installed_ids", lambda: list(installed))
    monkeypatch.setattr(
        lifecycle,
        "status",
        lambda app_id, root=None: lifecycle.AppState(
            id=app_id, installed=True, status="running", services=[{"name": "ollama"}, {"name": "open-webui"}]
        ),
    )
    first = logs.app_sources()
    assert [a["id"] for a in first] == ["ollama"] and first[0]["services"] == ["ollama", "open-webui"]
    installed.append("ansible-ui")  # installed later: listed without any change to the page
    assert {a["id"] for a in logs.app_sources()} == {"ollama", "ansible-ui"}
    assert registry.get("ansible-ui").name in [a["name"] for a in logs.app_sources()]


def test_app_logs_passes_the_service(monkeypatch):
    from nexus_core.apps import lifecycle

    calls = []
    monkeypatch.setattr(
        lifecycle, "logs", lambda app_id, tail, service=None: calls.append((app_id, tail, service)) or ""
    )
    logs.app_logs("ollama", 10**6, "open-webui")
    logs.app_logs("ollama", 50)
    assert calls == [("ollama", 5000, "open-webui"), ("ollama", 50, None)]


def test_gateway_logs_go_through_the_agent(monkeypatch):
    from nexus_core import agent_client

    calls = []
    monkeypatch.setattr(
        agent_client, "call", lambda op, params, **k: calls.append((op, params)) or {"lines": ["a", "b"]}
    )
    assert logs.gateway_logs("access", 9000) == "a\nb"
    assert calls == [("gateway.logs", {"kind": "access", "lines": 2000})]
