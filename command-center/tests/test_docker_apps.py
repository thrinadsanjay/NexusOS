"""Docker Engine client, Compose wrapper and the Nexus application platform."""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path

import httpx
import pytest
import yaml
from nexus_core import compose, runner
from nexus_core import docker as engine
from nexus_core.apps import lifecycle, registry
from nexus_core.errors import DependencyMissingError, NexusError, ValidationError

CONTAINERS = [
    {
        "Id": "abcdef1234567890",
        "Names": ["/web"],
        "Image": "nginx",
        "State": "running",
        "Status": "Up",
        "Ports": [{"IP": "127.0.0.1", "PrivatePort": 80, "PublicPort": 8080, "Type": "tcp"}],
        "Labels": {
            "com.docker.compose.project": "shop",
            "com.docker.compose.service": "web",
            "com.docker.compose.project.config_files": "/srv/shop/compose.yaml",
        },
    }
]


def docker_transport(calls):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        p = re.sub(r"^/v1\.\d+", "", request.url.path)
        if p == "/containers/json":
            return httpx.Response(200, json=CONTAINERS)
        if p.endswith("/json") and p.startswith("/containers/"):
            return httpx.Response(200, json={"Config": {"Env": ["DB_PASSWORD=secret", "PATH=/bin"]}, "Name": "/web"})
        if p.endswith("/logs"):
            frame = b"\x01\x00\x00\x00\x00\x00\x00\x0ctoken=abc12\n"
            return httpx.Response(200, content=frame)
        if p.endswith("/stats"):
            return httpx.Response(
                200,
                json={
                    "cpu_stats": {"cpu_usage": {"total_usage": 200}, "system_cpu_usage": 1000, "online_cpus": 2},
                    "precpu_stats": {"cpu_usage": {"total_usage": 100}, "system_cpu_usage": 500},
                    "memory_stats": {"usage": 1000, "limit": 4000, "stats": {"inactive_file": 200}},
                },
            )
        if p == "/images/create":
            return httpx.Response(200, content=b'{"status":"Pulling"}\n{"status":"Done"}\n')
        if request.method == "POST" and p.startswith("/containers/") and p.endswith("/start"):
            return httpx.Response(204)
        if p == "/containers/missing/stop":
            return httpx.Response(404, json={"message": "No such container: missing"})
        return httpx.Response(200, json={})

    return httpx.MockTransport(handler)


def test_docker_client_operations():
    calls = []
    with engine.DockerClient(transport=docker_transport(calls)) as c:
        assert c.containers()[0].ports == ["127.0.0.1:8080->80/tcp"]
        c.container_action("web", "start")
        inspected = c.inspect_container("web")
        assert "secret" not in json.dumps(inspected)
        assert "abc12" not in c.logs("web")
        stats = c.stats("web")
        assert stats["cpu_percent"] == 40.0 and stats["memory_bytes"] == 800
        assert [e["status"] for e in c.pull("nginx:1.27")] == ["Pulling", "Done"]
        assert c.compose_projects()[0]["name"] == "shop"
        with pytest.raises(NexusError, match="No such container"):
            c.container_action("missing", "stop")
        with pytest.raises(NexusError):
            c.container_action("web", "exec")
        with pytest.raises(ValidationError):
            c.container_action("../../etc", "start")


def test_docker_missing_socket(monkeypatch, tmp_path):
    monkeypatch.setenv("DOCKER_HOST", f"unix://{tmp_path}/nope.sock")
    with pytest.raises(DependencyMissingError):
        engine.DockerClient()


def test_docker_permission_denied(monkeypatch, tmp_path):
    import socket

    sock_path = tmp_path / "d.sock"
    s = socket.socket(socket.AF_UNIX)
    s.bind(str(sock_path))
    monkeypatch.setenv("DOCKER_HOST", f"unix://{sock_path}")
    monkeypatch.setattr(os, "access", lambda *a, **k: False)
    with pytest.raises(NexusError, match="permission denied"):
        engine.DockerClient()
    s.close()


def test_compose_argv_and_env_file(tmp_path, monkeypatch):
    f = tmp_path / "compose.yaml"
    f.write_text("services: {}\n")
    seen = []
    monkeypatch.setattr(compose, "require_compose", lambda: None)
    monkeypatch.setattr(
        runner,
        "run",
        lambda argv, timeout=0, env=None: seen.append(argv) or runner.CommandResult(tuple(argv), 0, "", ""),
    )
    compose.run_action("shop", [f], "up")
    assert seen[0][:4] == ["docker", "compose", "-p", "shop"] and seen[0][-3:] == ["up", "-d", "--remove-orphans"]
    for bad in ("Shop", "a b", "../x"):
        with pytest.raises(ValidationError):
            compose.run_action(bad, [f], "up")
    with pytest.raises(ValidationError):
        compose.run_action("shop", [f], "exec")
    env = tmp_path / ".env"
    compose.write_env_file(env, {"DB_PASSWORD": "x"})
    assert stat.S_IMODE(env.stat().st_mode) == 0o600
    with pytest.raises(ValidationError):
        compose.write_env_file(env, {"BAD": "x\nINJECT=1"})


def test_repository_registry_is_valid():
    apps = registry.load_registry()
    assert set(apps) == {"private-cloud", "nexusops", "cloud-desktop", "open-webui", "ansible-ui", "ollama"}
    # The user's own applications install from their release branches (compose.yml); none points
    # at source code or builds anything.
    for app_id in ("ansible-ui", "cloud-desktop", "nexusops", "private-cloud"):
        dep = apps[app_id].deployment
        assert apps[app_id].installable and dep.upstream_compose == "compose.yml"
        assert dep.source_repo.startswith("https://github.com/thrinadsanjay/")
    for app in apps.values():
        for port in app.ports:
            assert port.bind == "127.0.0.1"
        if app.deployment and app.deployment.source_repo:
            assert len(app.deployment.source_ref) == 40


def test_nexusops_override_removes_docker_socket(repo_root):
    override = (repo_root / "applications/nexusops/compose.nexusos.yaml").read_text()
    assert "docker.sock" not in override.replace("Removes the Docker socket mount", "")
    assert "!override" in override


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d["ports"].append({"name": "x", "host_port": 1, "bind": "0.0.0.0"}),
        lambda d: d["deployment"].update(source_repo="https://github.com/a/b", source_ref="main"),
        lambda d: d["deployment"].update(build_from_source=True),
        lambda d: d.update(status="planned", status_reason=""),
        lambda d: d.update(health={"url": "http://10.0.0.1:80/"}),
    ],
)
def test_registry_schema_rejections(repo_root, mutation):
    data = yaml.safe_load((repo_root / "applications/registry/private-cloud.yaml").read_text())
    mutation(data)
    with pytest.raises(ValueError):
        registry.AppDefinition(**data)


@pytest.fixture
def mini_registry(tmp_path):
    root = tmp_path / "apps"
    (root / "registry").mkdir(parents=True)
    (root / "hello").mkdir()
    (root / "hello" / "compose.yaml").write_text(
        "services:\n  web:\n    image: nginx:1.27\n    ports: ['127.0.0.1:18080:80']\n"
    )
    (root / "registry" / "hello.yaml").write_text(
        yaml.safe_dump(
            {
                "id": "hello",
                "name": "Hello",
                "version": "1.0",
                "summary": "test",
                "status": "available",
                "deployment": {"project": "nexus-hello", "files": ["compose.yaml"], "backup_volumes": []},
                "config": [
                    {"key": "SECRET_KEY", "secret": True, "generate": "token"},
                    {"key": "MODE", "default": "prod"},
                ],
                "ports": [{"name": "web", "host_port": 18080}],
                "health": {"url": "http://127.0.0.1:18080/"},
                "gateway": {"suggested_hostname": "hello.nexus.lan", "backend_port": 18080},
            }
        )
    )
    return root


def test_build_env_generates_and_keeps_secrets(mini_registry):
    app = registry.get("hello", mini_registry)
    env = lifecycle.build_env(app)
    assert len(env["SECRET_KEY"]) > 30 and env["MODE"] == "prod"
    assert lifecycle.build_env(app, existing=env)["SECRET_KEY"] == env["SECRET_KEY"]
    with pytest.raises(ValidationError):
        lifecycle.build_env(app, {"UNKNOWN": "1"})


def test_lifecycle_with_fake_compose(mini_registry, monkeypatch):
    actions = []
    monkeypatch.setattr(lifecycle, "check_dependencies", lambda app, components=None: [])
    monkeypatch.setattr(compose, "validate", lambda *a, **k: (True, ""))
    monkeypatch.setattr(compose, "resolved", lambda *a, **k: {"services": {}})
    monkeypatch.setattr(
        compose, "run_action", lambda project, files, action, env=None, timeout=0, on_line=None: actions.append(action)
    )
    monkeypatch.setattr(compose, "ps", lambda *a, **k: [{"Service": "web", "State": "running", "Health": ""}])
    monkeypatch.setattr(lifecycle, "health", lambda app, transport=None: "healthy")
    state = lifecycle.install("hello", root=mini_registry)
    assert state.installed and state.status == "running" and state.urls == ["http://127.0.0.1:18080"]
    env_file = lifecycle.app_dir("hello") / ".env"
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    first_secret = env_file.read_text()
    lifecycle.action("hello", "restart", root=mini_registry)
    lifecycle.update("hello", root=mini_registry)
    assert env_file.read_text() == first_secret, "update must keep generated secrets"
    lifecycle.uninstall("hello", root=mini_registry)
    assert actions == ["up", "restart", "pull", "up", "down"]
    assert "hello" not in lifecycle.installed_ids()
    route = lifecycle.suggested_route(registry.get("hello", mini_registry))
    assert route["approved"] is False and route["access"] == "lan" and route["backend_host"] == "127.0.0.1"


def _row(service, state, health="", code=0):
    return {
        "Service": service,
        "Name": f"p-{service}-1",
        "State": state,
        "Health": health,
        "ExitCode": code,
        "Status": state,
        "Image": "img:1",
        "Publishers": [{"URL": "127.0.0.1", "PublishedPort": 18080, "TargetPort": 80, "Protocol": "tcp"}],
    }


def test_overall_state_reflects_docker():
    rows = lambda *r: lifecycle.container_rows(list(r))  # noqa: E731
    assert lifecycle.overall_state([]) == "stopped"
    assert lifecycle.overall_state(rows(_row("web", "running"), _row("init", "exited"))) == "running"
    assert lifecycle.overall_state(rows(_row("web", "running", "starting"))) == "starting"
    assert lifecycle.overall_state(rows(_row("web", "running", "unhealthy"))) == "unhealthy"
    assert lifecycle.overall_state(rows(_row("web", "restarting"))) == "restarting"
    assert lifecycle.overall_state(rows(_row("web", "exited", code=1))) == "failed"
    assert lifecycle.overall_state(rows(_row("web", "running"), _row("db", "exited", code=137))) == "partial"
    assert lifecycle.overall_state(rows(_row("web", "exited", code=0), _row("db", "created"))) == "stopped"
    shown = lifecycle.container_rows([_row("web", "running")])[0]
    assert shown["ports"] == "127.0.0.1:18080->80/tcp" and shown["container"] == "p-web-1"


def test_actions_wait_for_actual_state_and_record_the_outcome(mini_registry, monkeypatch):
    monkeypatch.setattr(lifecycle, "check_dependencies", lambda app, components=None: [])
    monkeypatch.setattr(compose, "validate", lambda *a, **k: (True, ""))
    monkeypatch.setattr(compose, "resolved", lambda *a, **k: {"services": {}})
    monkeypatch.setattr(compose, "run_action", lambda *a, **k: None)
    monkeypatch.setattr(lifecycle, "health", lambda app, transport=None: "healthy")
    monkeypatch.setattr(lifecycle.time, "sleep", lambda s: None)
    states = iter([[_row("web", "running")], [_row("web", "running", "starting")]] + [[_row("web", "running")]] * 2)
    monkeypatch.setattr(compose, "ps", lambda *a, **k: next(states))
    lifecycle.install("hello", root=mini_registry)
    events = []
    state = lifecycle.action("hello", "restart", root=mini_registry, on_event=events.append)
    assert state.status == "running" and state.last_op["verb"] == "restart" and state.last_op["result"] == "ok"
    steps = [e["message"] for e in events if e["type"] == "step"]
    assert steps == ["restarting", "checking"]
    assert any("web starting" in e.get("line", "") for e in events)

    # a container that exits with an error fails the start, with its last log lines as the hint
    monkeypatch.setattr(compose, "ps", lambda *a, **k: [_row("web", "exited", code=1)])
    monkeypatch.setattr(compose, "logs", lambda *a, **k: "boom: bad config\n")
    with pytest.raises(NexusError, match="failed to start") as exc:
        lifecycle.action("hello", "start", root=mini_registry)
    assert "boom: bad config" in exc.value.hint
    op = lifecycle.last_op("hello")
    assert op["verb"] == "start" and op["result"] == "failed" and "boom" in op["message"]

    # stop waits until nothing runs
    seq = iter([[_row("web", "running")]] + [[_row("web", "exited", code=0)]] * 2)
    monkeypatch.setattr(compose, "ps", lambda *a, **k: next(seq))
    lifecycle.action("hello", "stop", root=mini_registry)
    assert lifecycle.last_op("hello")["result"] == "ok"


def test_restart_loop_is_reported(mini_registry, monkeypatch):
    monkeypatch.setattr(lifecycle, "check_dependencies", lambda app, components=None: [])
    monkeypatch.setattr(compose, "validate", lambda *a, **k: (True, ""))
    monkeypatch.setattr(compose, "resolved", lambda *a, **k: {"services": {}})
    monkeypatch.setattr(compose, "run_action", lambda *a, **k: None)
    monkeypatch.setattr(compose, "ps", lambda *a, **k: [_row("web", "running")])
    monkeypatch.setattr(lifecycle, "health", lambda app, transport=None: "healthy")
    lifecycle.install("hello", root=mini_registry)
    monkeypatch.setattr(compose, "ps", lambda *a, **k: [_row("web", "restarting")])
    monkeypatch.setattr(compose, "logs", lambda *a, **k: "")
    clock = iter(range(0, 1000, 5))
    monkeypatch.setattr(lifecycle.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(lifecycle.time, "sleep", lambda s: None)
    with pytest.raises(NexusError, match="keeps restarting"):
        lifecycle.action("hello", "restart", root=mini_registry)


def test_install_blocked_by_dependencies(mini_registry, monkeypatch):
    monkeypatch.setattr(runner, "which", lambda p: None)
    with pytest.raises(DependencyMissingError) as exc:
        lifecycle.install("hello", root=mini_registry)
    assert "Docker Engine is not installed" in exc.value.hint
    with pytest.raises(NexusError, match="not installed"):
        lifecycle.action("hello", "start", root=mini_registry)


def test_unavailable_app_cannot_install(mini_registry):
    (mini_registry / "registry" / "later.yaml").write_text(
        yaml.safe_dump(
            {
                "id": "later",
                "name": "Later",
                "version": "0",
                "summary": "s",
                "category": "c",
                "status": "unavailable",
                "status_reason": "no implementation yet",
                "contract": {"authentication": "local"},
            }
        )
    )
    with pytest.raises(DependencyMissingError) as exc:
        lifecycle.install("later", root=mini_registry)
    assert "unavailable" in exc.value.hint


def test_health_check():
    app = registry.get("open-webui")
    ok = httpx.MockTransport(lambda r: httpx.Response(200))
    bad = httpx.MockTransport(lambda r: httpx.Response(503))
    assert lifecycle.health(app, ok) == "healthy" and lifecycle.health(app, bad) == "unhealthy (503)"


def test_backup_archive_is_private(mini_registry, monkeypatch, tmp_path):
    monkeypatch.setattr(lifecycle, "check_dependencies", lambda app, components=None: [])
    monkeypatch.setattr(compose, "validate", lambda *a, **k: (True, ""))
    monkeypatch.setattr(compose, "resolved", lambda *a, **k: {"services": {}})
    monkeypatch.setattr(compose, "run_action", lambda *a, **k: None)
    lifecycle.install("hello", root=mini_registry)
    archive = lifecycle.backup("hello", tmp_path / "backups", root=mini_registry)
    assert archive.exists() and stat.S_IMODE(archive.stat().st_mode) == 0o600
    with pytest.raises(ValidationError):
        lifecycle.restore("hello", archive, confirmed=False, root=mini_registry)
    assert Path(archive).name.startswith("hello-")


def test_rootless_socket_preferred_over_system_socket(monkeypatch, tmp_path):
    # both daemons installed: the system socket exists but only root/docker may use it
    system = tmp_path / "var-run-docker.sock"
    system.touch()
    monkeypatch.setattr(engine, "DEFAULT_SOCKET", system)
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert engine.resolve_socket() == (system, None)  # no rootless daemon: the system one
    (tmp_path / "docker.sock").touch()
    assert engine.resolve_socket() == (tmp_path / "docker.sock", None)
    monkeypatch.setenv("DOCKER_HOST", "unix:///custom.sock")
    assert engine.resolve_socket() == (Path("/custom.sock"), None)  # DOCKER_HOST still wins


def test_access_profile_follows_the_rootless_socket(monkeypatch, tmp_path):
    from nexus_core import privilege

    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(engine, "DEFAULT_SOCKET", tmp_path / "missing.sock")
    assert privilege._docker_access() is False
    (tmp_path / "docker.sock").touch()
    assert privilege._docker_access() is True


def _version_transport(api_version, seen):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/version":
            return httpx.Response(200, json={"ApiVersion": api_version} if api_version else {})
        return httpx.Response(200, json=[])

    return httpx.MockTransport(handler)


@pytest.mark.parametrize(
    ("daemon", "used"),
    [("1.52", "1.47"), ("1.47", "1.47"), ("1.41", "1.41"), (None, engine.CLIENT_API_VERSION)],
)
def test_api_version_negotiated_with_the_daemon(daemon, used):
    # Docker 29 (API 1.52, minimum 1.44) rejected the fixed v1.43: "client version 1.43 is too old"
    seen = []
    with engine.DockerClient(transport=_version_transport(daemon, seen)) as c:
        c.containers()
        assert c.api_version == used
    assert seen[-1] == f"/v{used}/containers/json"


def test_container_environment_masks_secrets():
    with engine.DockerClient(transport=docker_transport([])) as c:
        env = c.container_env("web")
    assert env == [
        {"name": "DB_PASSWORD", "value": "***redacted***", "secret": True},
        {"name": "PATH", "value": "/bin", "secret": False},
    ]


@pytest.mark.parametrize(
    ("entry", "shown", "secret"),
    [
        ("TZ=Europe/Berlin", "Europe/Berlin", False),
        ("SECRET_KEY=abc", "***redacted***", True),
        ("ENCRYPTION_KEY=abc", "***redacted***", True),
        ("SENTRY_DSN=https://x@y/1", "***redacted***", True),
        ("GITHUB_TOKEN=ghp_x", "***redacted***", True),
        ("DATABASE_URL=postgres://app:hunter2@db/app", "postgres://app:***redacted***@db/app", True),
        ("MONKEY=banana", "banana", False),
        ("EMPTY=", "", False),
    ],
)
def test_env_variables_redaction(entry, shown, secret):
    from nexus_core.redact import env_variables

    assert env_variables([entry]) == [{"name": entry.partition("=")[0], "value": shown, "secret": secret}]


def _fake_compose(monkeypatch, actions):
    monkeypatch.setattr(lifecycle, "check_dependencies", lambda app, components=None: [])
    monkeypatch.setattr(compose, "validate", lambda *a, **k: (True, ""))
    monkeypatch.setattr(compose, "resolved", lambda *a, **k: {"services": {}})
    monkeypatch.setattr(
        compose, "run_action", lambda project, files, action, env=None, timeout=0, on_line=None: actions.append(action)
    )
    monkeypatch.setattr(compose, "ps", lambda *a, **k: [{"Service": "web", "State": "running", "Health": ""}])
    monkeypatch.setattr(lifecycle, "health", lambda app, transport=None: "healthy")


def test_settings_and_configure(mini_registry, monkeypatch):
    actions = []
    _fake_compose(monkeypatch, actions)
    lifecycle.install("hello", root=mini_registry)
    env_file = lifecycle.app_dir("hello") / ".env"
    secret = lifecycle._read_env(env_file)["SECRET_KEY"]

    rows = {r["key"]: r for r in lifecycle.settings("hello", root=mini_registry)}
    assert rows["SECRET_KEY"]["value"] is None and rows["SECRET_KEY"]["is_set"]  # never sent to the UI
    assert rows["MODE"]["value"] == "prod" and rows["MODE"]["default"] == "prod"

    # values Compose would otherwise interpolate or cut at '#' are written single-quoted
    lifecycle.configure("hello", {"MODE": "a $HOME #b"}, root=mini_registry)
    assert "MODE='a $HOME #b'" in env_file.read_text()
    assert lifecycle._read_env(env_file) == {"SECRET_KEY": secret, "MODE": "a $HOME #b"}
    assert actions[-1] == "up", "containers are recreated, not just restarted"

    lifecycle.configure("hello", reset=["SECRET_KEY", "MODE"], root=mini_registry)
    env = lifecycle._read_env(env_file)
    assert env["SECRET_KEY"] != secret and env["MODE"] == "prod"

    with pytest.raises(ValidationError, match="unknown configuration keys"):
        lifecycle.configure("hello", {"PATH": "/tmp"}, root=mini_registry)
    with pytest.raises(ValidationError, match="single quote"):
        lifecycle.configure("hello", {"MODE": "it's"}, root=mini_registry)
    with pytest.raises(ValidationError, match="single line"):
        lifecycle.configure("hello", {"MODE": "a\nB=1"}, root=mini_registry)


def test_fixed_length_secret_is_repaired(mini_registry):
    data = yaml.safe_load((mini_registry / "registry/hello.yaml").read_text())
    data["config"][0] = {"key": "SECRET_KEY", "secret": True, "generate": "hex16", "length": 32}
    (mini_registry / "registry/hello.yaml").write_text(yaml.safe_dump(data))
    app = registry.get("hello", mini_registry)
    key = lifecycle.build_env(app)["SECRET_KEY"]
    assert len(key) == 32 and int(key, 16) >= 0
    # an older install generated 64 characters: the next save or update replaces it
    assert len(lifecycle.build_env(app, existing={"SECRET_KEY": "ab" * 32})["SECRET_KEY"]) == 32
    assert lifecycle.build_env(app, existing={"SECRET_KEY": key})["SECRET_KEY"] == key
    with pytest.raises(ValidationError, match="exactly 32 characters"):
        lifecycle.build_env(app, {"SECRET_KEY": "short"})


def test_cloud_desktop_token_key_is_32_characters():
    field = next(f for f in registry.get("cloud-desktop").config if f.key == "TOKEN_KEY")
    assert field.generate == "hex16" and field.length == 32


DIGEST = "@sha256:" + "a" * 64


def test_release_problems(tmp_path):
    src = tmp_path / "src"
    good = {
        "services": {
            "web": {
                "image": "ghcr.io/thrinadsanjay/clouddesk-web:1.2.0" + DIGEST,
                "volumes": [
                    {"type": "volume", "source": "data", "target": "/app/data"},
                    {"type": "bind", "source": str(src / "config"), "target": "/config", "read_only": True},
                    {"type": "bind", "source": "/run/systemd/sessions", "target": "/host/sessions", "read_only": True},
                ],
            },
            "guacd": {"image": "guacamole/guacd:1.6.0" + DIGEST},
        }
    }
    assert lifecycle.release_problems(good, src) == []
    bad = {
        "services": {
            "web": {
                "image": "ghcr.io/thrinadsanjay/clouddesk-web:latest",
                "build": {"context": str(src)},
                "volumes": [
                    {"type": "bind", "source": str(src / "data"), "target": "/app/data"},
                    {"type": "bind", "source": "/var/run/docker.sock", "target": "/var/run/docker.sock"},
                ],
            },
            "db": {"image": "postgres:16", "privileged": True},
        }
    }
    problems = " | ".join(lifecycle.release_problems(bad, src))
    for text in (
        "db: image postgres:16 is not pinned",
        "db: runs privileged",
        "web: builds an image",
        "web: mounts the Docker socket",
        "web: writes into the release directory",
    ):
        assert text in problems


def test_a_release_is_pinned_and_names_a_top_level_compose_file():
    from nexus_core.apps.registry import Deployment

    with pytest.raises(ValueError, match="compose file"):
        Deployment(project="nexus-x", source_repo="https://github.com/a/b", source_ref="a" * 40)
    with pytest.raises(ValueError, match="compose file"):
        Deployment(
            project="nexus-x", source_repo="https://github.com/a/b", source_ref="a" * 40, upstream_compose="src/c.yml"
        )
    with pytest.raises(ValueError):
        Deployment(
            project="nexus-x",
            source_repo="https://github.com/a/b",
            source_ref="a" * 40,
            upstream_compose="compose.yml",
            build_from_source=True,
        )
    Deployment(
        project="nexus-x", source_repo="https://github.com/a/b", source_ref="a" * 40, upstream_compose="compose.yml"
    )


def test_fetch_release_keeps_only_release_files(mini_registry, monkeypatch, tmp_path):
    """Whatever the pinned commit holds, only the release files stay on disk: no code, no .git."""
    data = yaml.safe_load((mini_registry / "registry/hello.yaml").read_text())
    data["deployment"].update(source_repo="https://github.com/a/b", source_ref="a" * 40, upstream_compose="compose.yml")
    (mini_registry / "registry/hello.yaml").write_text(yaml.safe_dump(data))
    app = lifecycle.get("hello", mini_registry)

    def fake_run(cmd, timeout=0, **kw):
        if cmd[1] == "init":
            work = Path(cmd[-1])
            (work / ".git").mkdir()
            (work / "compose.yml").write_text("services: {}\n")
            (work / ".env.example").write_text("A=\n")
            (work / "config").mkdir()
            (work / "config" / "app.conf").write_text("x")
            (work / "src").mkdir()
            (work / "src" / "server.js").write_text("code")
            (work / "Dockerfile").write_text("FROM x")
        return runner.CommandResult(cmd, 0, "", "")

    monkeypatch.setattr(lifecycle.runner, "run", fake_run)
    d = tmp_path / "hello"
    (d / "src").mkdir(parents=True)  # a source checkout left by an older NexusOS
    (d / "src" / "main.py").write_text("old code")
    lifecycle._fetch_release(app, d)
    assert sorted(p.name for p in d.iterdir()) == ["release"]
    assert sorted(p.name for p in (d / "release").iterdir()) == [".env.example", "compose.yml", "config"]


def test_install_refuses_a_release_that_builds(mini_registry, monkeypatch):
    data = yaml.safe_load((mini_registry / "registry/hello.yaml").read_text())
    data["deployment"].update(source_repo="https://github.com/a/b", source_ref="a" * 40, upstream_compose="compose.yml")
    (mini_registry / "registry/hello.yaml").write_text(yaml.safe_dump(data))
    actions = []
    _fake_compose(monkeypatch, actions)
    monkeypatch.setattr(lifecycle, "_fetch_release", lambda app, d: (d / "release").mkdir(parents=True, exist_ok=True))
    monkeypatch.setattr(compose, "resolved", lambda *a, **k: {"services": {"web": {"image": "x:1", "build": {}}}})
    with pytest.raises(NexusError, match="cannot be deployed"):
        lifecycle.install("hello", root=mini_registry)
    assert "up" not in actions, "nothing starts when the release breaks the rules"


def test_replaced_app_does_not_block_and_is_hidden(monkeypatch):
    nexus_ai = registry.get("ollama")
    monkeypatch.setattr(lifecycle, "installed_ids", lambda: ["ollama", "open-webui"])
    assert lifecycle.port_conflicts(nexus_ai) == []  # installing Nexus AI replaces it
    assert lifecycle.replaced_installed(nexus_ai) == ["open-webui"]
    monkeypatch.setattr(lifecycle, "status", lambda app_id, root=None: lifecycle.AppState(id=app_id, installed=True))
    assert "open-webui" not in {a.id for a, _ in lifecycle.catalog()}
    assert "open-webui" in {a.id for a, _ in lifecycle.catalog(include_replaced=True)}
    other = nexus_ai.model_copy(update={"id": "other", "replaces": []})
    monkeypatch.setattr(lifecycle, "get", lambda app_id, root=None: nexus_ai)
    monkeypatch.setattr(lifecycle, "installed_ids", lambda: ["ollama"])
    assert "3000" in lifecycle.port_conflicts(other)[0]  # a real clash still blocks


def test_components_choose_profiles_ports_and_gateway(monkeypatch):
    ai = registry.get("ollama")
    assert lifecycle.default_components(ai) == ["webui"]
    assert lifecycle.build_env(ai)["COMPOSE_PROFILES"] == "webui"
    assert lifecycle.build_env(ai, existing={"COMPOSE_PROFILES": ""})["COMPOSE_PROFILES"] == ""
    only = lifecycle.effective(ai, [])
    assert [p.name for p in only.ports] == ["api"] and only.gateway is None
    assert lifecycle.effective(ai, ["webui"]) is ai
    with pytest.raises(ValidationError, match="no component"):
        lifecycle._check_components(ai, ["nope"])


@pytest.fixture
def fake_docker(monkeypatch):
    calls = []
    monkeypatch.setattr(lifecycle, "check_dependencies", lambda app, components=None: [])
    monkeypatch.setattr(lifecycle, "_ensure_loopback_only", lambda *a, **k: None)
    monkeypatch.setattr(lifecycle, "_fetch_release", lambda app, d: None)
    monkeypatch.setattr(lifecycle, "_check_release", lambda *a: None)
    monkeypatch.setattr(lifecycle, "wait_for", lambda *a, **k: [])
    monkeypatch.setattr(compose, "validate", lambda *a, **k: (True, ""))
    monkeypatch.setattr(compose, "resolved", lambda *a, **k: {"services": {}})
    monkeypatch.setattr(
        compose,
        "run_action",
        lambda project, files, action, env=None, timeout=0, on_line=None: calls.append((project, action)),
    )
    monkeypatch.setattr(
        compose,
        "remove_services",
        lambda project, files, env, services, on_line=None: calls.append((project, "rm " + ",".join(services))),
    )
    monkeypatch.setattr(compose, "ps", lambda *a, **k: [])
    volumes = {"nexus-open-webui_open-webui"}
    monkeypatch.setattr(lifecycle, "_volume_exists", lambda name: name in volumes)
    monkeypatch.setattr(lifecycle, "_volume_empty", lambda name: name == "nexus-ollama_open-webui")

    def run(argv, timeout=0, env=None):
        calls.append(("docker", "docker run " + argv[6] if argv[:2] == ["docker", "run"] else " ".join(argv)))
        return runner.CommandResult(args=tuple(argv), returncode=0, stdout="", stderr="")

    monkeypatch.setattr(runner, "run", run)
    return calls


def _install_separate_webui():
    d = lifecycle.app_dir("open-webui")
    d.mkdir(parents=True)
    lifecycle._state_file("open-webui").write_text(json.dumps({"id": "open-webui", "version": "0.13.3"}))


def test_install_replaces_the_separate_webui_and_moves_its_chats(fake_docker):
    _install_separate_webui()
    lifecycle.install("ollama", models=[])
    assert "open-webui" not in lifecycle.installed_ids()
    assert ("nexus-open-webui", "down") in fake_docker  # removed, its volume kept
    copy = [c for c in fake_docker if c[0] == "docker" and c[1].startswith("docker run")]
    assert copy == [("docker", "docker run nexus-ollama_open-webui:/to")]
    env = (lifecycle.app_dir("ollama") / ".env").read_text()
    assert "COMPOSE_PROFILES=webui" in env


def test_existing_chats_are_never_overwritten(fake_docker, monkeypatch):
    _install_separate_webui()
    monkeypatch.setattr(lifecycle, "_volume_exists", lambda name: True)
    monkeypatch.setattr(lifecycle, "_volume_empty", lambda name: False)
    lifecycle.install("ollama", models=[])
    assert not any(c[0] == "docker" and c[1].startswith("docker run") for c in fake_docker)


def test_install_without_webui_keeps_its_chats_aside(fake_docker):
    _install_separate_webui()
    lifecycle.install("ollama", models=[], components=[])
    assert "open-webui" not in lifecycle.installed_ids()
    assert not any(c[0] == "docker" and c[1].startswith("docker run") for c in fake_docker)
    assert lifecycle.enabled_components(registry.get("ollama")) == []
    assert lifecycle.status("ollama").urls == ["http://127.0.0.1:11434"]


def test_turning_webui_off_and_on(fake_docker):
    lifecycle.install("ollama", models=[])
    lifecycle.set_components("ollama", [])
    assert ("nexus-ollama", "rm open-webui") in fake_docker
    assert lifecycle.enabled_components(registry.get("ollama")) == []
    fake_docker.clear()
    lifecycle.set_components("ollama", ["webui"])
    assert lifecycle.enabled_components(registry.get("ollama")) == ["webui"]
    assert ("nexus-ollama", "up") in fake_docker and not any("rm" in c[1] for c in fake_docker)
    assert lifecycle.last_op("ollama")["verb"] == "components"


def test_access_choices_build_gateway_routes_only():
    from nexus_core.errors import ValidationError as VE

    ai = registry.get("ollama")
    assert lifecycle.exposure_route(ai, "local") is None
    lan = lifecycle.exposure_route(ai, "lan")
    assert lan["access"] == "lan" and lan["tls"] == "internal-ca" and lan["backend_host"] == "127.0.0.1"
    assert lan["backend_port"] == 3000 and lan["hostname"] == "ai.nexus.lan" and lan["approved"] is False
    ext = lifecycle.exposure_route(ai, "external", "AI.Example.com")
    assert ext["access"] == "public" and ext["tls"] == "letsencrypt" and ext["hostname"] == "ai.example.com"
    with pytest.raises(VE, match="not a public DNS name"):
        lifecycle.exposure_route(ai, "external", "ai.nexus.lan")
    with pytest.raises(VE, match="unknown access"):
        lifecycle.exposure_route(ai, "everywhere")
    bare = ai.model_copy(update={"contract": ai.contract.model_copy(update={"authentication": "none"})})
    with pytest.raises(VE, match="no sign-in"):
        lifecycle.exposure_route(bare, "external", "ai.example.com")
    with pytest.raises(VE, match="no web interface"):
        lifecycle.exposure_route(ai.model_copy(update={"gateway": None}), "lan")
    with pytest.raises(VE):
        lifecycle.exposure_route(ai, "lan", "bad host!")


def _hello_with_port_variable(root: Path) -> None:
    data = yaml.safe_load((root / "registry/hello.yaml").read_text())
    data["ports"] = [{"name": "web", "host_port": 18080, "env": "WEB_PORT"}]
    (root / "registry/hello.yaml").write_text(yaml.safe_dump(data))
    (root / "hello" / "compose.yaml").write_text(
        "services:\n  web:\n    image: nginx:1.27\n    ports: ['127.0.0.1:${WEB_PORT:-18080}:80']\n"
    )


def test_a_busy_port_is_changed_before_install(mini_registry, monkeypatch):
    _hello_with_port_variable(mini_registry)
    monkeypatch.setattr(runner, "which", lambda p: f"/usr/bin/{p}")
    monkeypatch.setattr(runner, "run", lambda *a, **k: runner.CommandResult(tuple(a[0]), 0, "", ""))
    monkeypatch.setattr(lifecycle, "_port_listening", lambda port: port in (18080, 18090))
    app = registry.get("hello", mini_registry)
    assert lifecycle.install_plan(app)[0] == ["port 18080 (web) is already in use: choose another port below"]
    assert lifecycle.install_plan(app, None, {"WEB_PORT": "18081"})[0] == []
    # per-port status for the install dialog, with the next free port for a busy one
    assert lifecycle.port_status(app)["WEB_PORT"] == {"port": 18080, "state": "busy", "suggest": 18081}
    assert lifecycle.port_status(app, {"WEB_PORT": "18081"})["WEB_PORT"]["state"] == "free"
    assert lifecycle.port_status(app, {"WEB_PORT": "80"})["WEB_PORT"]["state"] == "invalid"
    # a failed install left its own container on the port: not a conflict, the next install replaces it
    monkeypatch.setattr(lifecycle, "_project_ports", lambda a: {18080})
    assert lifecycle.port_status(app)["WEB_PORT"]["state"] == "free"
    assert lifecycle.install_plan(app)[0] == []
    monkeypatch.setattr(lifecycle, "_project_ports", lambda a: set())
    rows = {r["key"]: r for r in lifecycle.install_settings(app, mini_registry)}
    assert rows["WEB_PORT"]["port"] == "web" and rows["WEB_PORT"]["value"] == "18080"
    assert rows["SECRET_KEY"]["generated"] and rows["MODE"]["value"] is None  # defaults until edited
    for bad in ("80", "70000", "web"):
        with pytest.raises(ValidationError, match="WEB_PORT"):
            lifecycle.build_env(app, {"WEB_PORT": bad})

    actions = []
    _fake_compose(monkeypatch, actions)
    state = lifecycle.install("hello", {"WEB_PORT": "18081", "MODE": "dev"}, root=mini_registry)
    assert state.urls == ["http://127.0.0.1:18081"]
    env = lifecycle._read_env(lifecycle.app_dir("hello") / ".env")
    assert env["WEB_PORT"] == "18081" and env["MODE"] == "dev"
    # everything that reads the registry follows the installed port
    deployed = registry.get("hello", mini_registry)
    assert deployed.health.url == "http://127.0.0.1:18081/" and deployed.gateway.backend_port == 18081
    row = {r["key"]: r for r in lifecycle.settings("hello", root=mini_registry)}["WEB_PORT"]
    assert row["value"] == "18081" and row["default"] == "18080"

    with pytest.raises(DependencyMissingError, match="cannot change"):
        lifecycle.configure("hello", {"WEB_PORT": "18090"}, root=mini_registry)  # taken by something else
    lifecycle.configure("hello", {"WEB_PORT": "18082"}, root=mini_registry)
    assert registry.get("hello", mini_registry).ports[0].host_port == 18082
    monkeypatch.setattr(lifecycle, "_port_listening", lambda port: False)  # 18080 freed meanwhile
    lifecycle.configure("hello", reset=["WEB_PORT"], root=mini_registry)
    assert registry.get("hello", mini_registry).ports[0].host_port == 18080


def test_with_ports_moves_every_endpoint():
    app = registry.get("nexusops", deployed=False)
    moved = registry.with_ports(app, {"BACKEND_PORT": "8001", "FRONTEND_PORT": "5174"})
    assert {p.name: p.host_port for p in moved.ports} == {"web": 5174, "api": 8001, "smtp": 2525, "ldap": 1389}
    assert moved.health.url == "http://127.0.0.1:8001/health" and moved.gateway.backend_port == 5174
    assert moved.contract.api_endpoint == "http://127.0.0.1:8001"
    assert registry.with_ports(app, {"BACKEND_PORT": "80"}) is app  # invalid: left to build_env


def test_registry_port_variables_are_published_by_compose():
    root = registry.registry_dir()
    for app in registry.load_registry(root, deployed=False).values():
        text = "".join((root / app.id / f).read_text() for f in (app.deployment.files if app.deployment else []))
        for port in app.ports:
            if port.env:
                assert f"127.0.0.1:${{{port.env}:-{port.host_port}}}:" in text, (app.id, port.env)


def test_project_ports_reads_the_compose_project_containers():
    from nexus_core.docker import DockerClient

    seen = {}

    def handler(request):
        if not request.url.path.endswith("/containers/json"):
            return httpx.Response(200, json={"ApiVersion": "1.43"})
        seen["filters"] = request.url.params["filters"]
        return httpx.Response(200, json=[{"Ports": [{"PrivatePort": 8000, "PublicPort": 8008}, {"PrivatePort": 5432}]}])

    client = DockerClient(transport=httpx.MockTransport(handler))
    assert client.project_ports("nexus-nexusops") == {8008}
    assert "com.docker.compose.project=nexus-nexusops" in seen["filters"]


def test_confinement_is_on_by_default_and_turned_off_only_on_request(mini_registry, monkeypatch):
    from nexus_core.apps import confinement

    actions = []
    _fake_compose(monkeypatch, actions)
    seen = {}

    def services(project, files, env=None, all_profiles=False):
        seen["all_profiles"] = all_profiles
        assert not any(f.name == confinement.FILE for f in files)
        return ["web", "worker"]

    monkeypatch.setattr(compose, "services", services)
    monkeypatch.setattr(
        confinement, "docker_security", lambda: {"modules": ["apparmor"], "rootless": False, "host": [], "known": True}
    )
    lifecycle.install("hello", root=mini_registry)
    d = lifecycle.app_dir("hello")
    assert not (d / confinement.FILE).exists()
    assert lifecycle.confinement_state("hello")["relaxed"] is False

    lifecycle.set_confinement("hello", True, root=mini_registry)
    body = yaml.safe_load((d / confinement.FILE).read_text())
    assert body == {"services": {n: {"security_opt": ["apparmor=unconfined"]} for n in ("web", "worker")}}
    assert seen["all_profiles"] and actions[-1] == "up"
    assert (d / confinement.FILE) in lifecycle.compose_files(registry.get("hello", mini_registry))
    assert stat.S_IMODE((d / confinement.FILE).stat().st_mode) == 0o600
    assert lifecycle.last_op("hello")["verb"] == "confinement"

    lifecycle.set_confinement("hello", False, root=mini_registry)
    assert not (d / confinement.FILE).exists() and actions[-1] == "up"

    # chosen in the install dialog; an uninstall+install without the choice turns it back on
    lifecycle.install("hello", root=mini_registry, relax_confinement=True)
    assert (d / confinement.FILE).exists()
    lifecycle.install("hello", root=mini_registry)
    assert not (d / confinement.FILE).exists()


def test_confinement_describes_what_docker_applies(monkeypatch):
    from nexus_core.apps import confinement

    assert "AppArmor and SELinux stop" in confinement.describe({"modules": ["apparmor", "selinux"], "known": True})
    rootless = {"modules": [], "rootless": True, "host": ["apparmor"], "known": True}
    assert "Rootless Docker applies no AppArmor" in confinement.describe(rootless)
    assert "not running" in confinement.describe({"modules": [], "known": False})


def test_docker_security_reads_the_engine_security_options(monkeypatch):
    from nexus_core import docker
    from nexus_core.apps import confinement

    class Fake:
        def __init__(self, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def info(self):
            return {"SecurityOptions": ["name=seccomp,profile=builtin", "name=rootless", "name=cgroupns"]}

    monkeypatch.setattr(docker, "DockerClient", Fake)
    monkeypatch.setattr(confinement, "_host_lsms", lambda: {"apparmor"})
    info = confinement.docker_security()
    assert info == {"modules": [], "rootless": True, "host": ["apparmor"], "known": True}


def test_ports_below_1024_are_refused_before_anything_starts():
    config = {
        "services": {
            "ldap": {"ports": [{"published": "389", "target": 389, "host_ip": "127.0.0.1"}]},
            "web": {"ports": [{"published": "8080", "target": 80}]},
            "off": {"profiles": ["nexus-off"], "ports": [{"published": "80", "target": 80}]},
        }
    }
    (problem,) = lifecycle.privileged_port_problems(config, 1024)
    assert problem.startswith("ldap publishes port 389, below 1024")
    assert lifecycle.privileged_port_problems(config, 80) == []  # ip_unprivileged_port_start lowered


def test_privileged_port_error_is_explained():
    raw = (
        "Error response from daemon: ... error while calling RootlessKit PortManager.AddPort(): "
        "cannot expose privileged port 389, you can add 'net.ipv4.ip_unprivileged_port_start=389' ..."
    )
    assert "port 389 is below 1024" in compose.explain(raw)


def test_nexusops_publishes_ldap_above_1024():
    app = registry.get("nexusops")
    assert {p.name: p.host_port for p in app.ports}["ldap"] == 1389
    overlay = (registry.files_dir(app) / "compose.nexusos.yaml").read_text()
    assert "${LDAP_PORT:-1389}:389" in overlay


# ---------------------------------------------------------------- sign-in details (contract.signin)
def _with_signin(root, signin, extra_config=()):
    path = root / "registry" / "hello.yaml"
    data = yaml.safe_load(path.read_text())
    data["config"] += list(extra_config)
    data.setdefault("contract", {})["signin"] = signin
    path.write_text(yaml.safe_dump(data))


def test_signin_reads_the_generated_values(mini_registry, monkeypatch):
    _with_signin(
        mini_registry,
        {
            "username": "admin",
            "password_key": "SECRET_KEY",
            "first_run_only": True,
            "extra": [{"label": "Gateway password", "key": "GATE"}],
        },
        [{"key": "GATE", "secret": True, "generate": "password"}],
    )
    _fake_compose(monkeypatch, [])
    lifecycle.install("hello", root=mini_registry)
    env = lifecycle._read_env(lifecycle.app_dir("hello") / ".env")

    details = lifecycle.signin("hello", root=mini_registry)
    assert details == {
        "username": "admin",
        "password": env["SECRET_KEY"],
        "first_run_only": True,
        "extra": [{"label": "Gateway password", "value": env["GATE"]}],
    }
    # the settings list still never carries secret values
    rows = {r["key"]: r for r in lifecycle.settings("hello", root=mini_registry)}
    assert rows["SECRET_KEY"]["value"] is None and rows["GATE"]["value"] is None


def test_signin_username_from_settings(mini_registry, monkeypatch):
    _with_signin(mini_registry, {"username_key": "MODE", "password_key": "SECRET_KEY"})
    _fake_compose(monkeypatch, [])
    lifecycle.install("hello", root=mini_registry)
    assert lifecycle.signin("hello", root=mini_registry)["username"] == "prod"


def test_no_signin_declared(mini_registry, monkeypatch):
    _fake_compose(monkeypatch, [])
    lifecycle.install("hello", root=mini_registry)
    assert lifecycle.signin("hello", root=mini_registry) is None


def test_signin_needs_an_installed_app(mini_registry):
    _with_signin(mini_registry, {"username": "admin", "password_key": "SECRET_KEY"})
    with pytest.raises(NexusError):
        lifecycle.signin("hello", root=mini_registry)


@pytest.mark.parametrize(
    "signin",
    [
        {"username": "admin", "password_key": "MODE"},  # not a secret
        {"username": "admin", "password_key": "NOPE"},  # not a key
        {"password_key": "SECRET_KEY"},  # no username
        {"username_key": "NOPE", "password_key": "SECRET_KEY"},
        {"username": "a", "password_key": "SECRET_KEY", "extra": [{"label": "x", "key": "MODE"}]},
    ],
)
def test_signin_declaration_is_checked(mini_registry, signin):
    _with_signin(mini_registry, signin)
    with pytest.raises(NexusError):
        registry.get("hello", mini_registry)


def test_shipped_signins_are_valid():
    declared = {a.id: a.contract.signin for a in registry.load_registry().values() if a.contract.signin}
    assert {"cloud-desktop", "ansible-ui", "nexusops", "private-cloud"} <= set(declared)
    assert declared["cloud-desktop"].first_run_only and declared["cloud-desktop"].extra
