"""Applications added from a Compose file (Nexus Applications → Add) and edits of existing ones."""

from __future__ import annotations

import json
import shutil
import stat
import threading
from pathlib import Path

import httpx
import pytest
import yaml
from nexus_core import runner
from nexus_core.apps import custom, lifecycle, registry
from nexus_core.errors import ValidationError

COMPOSE = """\
services:
  broker:
    image: docker.io/library/redis:7
    volumes:
      - redisdata:/data
  db:
    image: docker.io/library/postgres:17
    volumes:
      - pgdata:/var/lib/postgresql/data
    environment:
      POSTGRES_USER: paperless
      POSTGRES_PASSWORD: hunter2-not-real   # inline password
  webserver:
    image: ghcr.io/paperless-ngx/paperless-ngx:2.18.4
    depends_on: [db, broker, gotenberg]
    ports:
      - "8000:8000"
    volumes:
      - ./data:/usr/src/paperless/data
      - ./consume:/usr/src/paperless/consume
      - /var/run/docker.sock:/var/run/docker.sock:ro
    env_file: docker-compose.env
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/api/"]
  gotenberg:
    image: docker.io/gotenberg/gotenberg:latest
volumes:
  pgdata:
  redisdata:
"""
ENV = """\
# Paperless settings
PAPERLESS_SECRET_KEY=change-me-example
PAPERLESS_TIME_ZONE=Asia/Kolkata
PAPERLESS_ADMIN_PASSWORD=example-password
"""


def _draft() -> dict:
    return custom.analyze(COMPOSE, {"docker-compose.env": ENV}, "docker-compose.postgres.yml")


def _issues(draft: dict) -> dict[str, str]:
    return {i["id"]: i["level"] for i in custom.check(draft)["issues"]}


def test_analyze_detects_services_ports_settings_and_storage():
    d = _draft()
    assert (d["id"], d["name"], d["version"]) == ("paperless-ngx", "Paperless-ngx", "2.18.4")
    assert [s["name"] for s in d["services"]] == ["broker", "db", "webserver", "gotenberg"]
    (port,) = d["ports"]
    assert (port["service"], port["host"], port["container"], port["env"]) == (
        "webserver",
        8000,
        8000,
        "PAPERLESS_NGX_WEBSERVER_PORT",
    )
    assert d["web"]["port"] == 0 and d["web"]["path"] == "/api/"
    settings = {s["key"]: s for s in d["settings"]}
    # secrets from the example file are generated, their example values dropped
    assert settings["PAPERLESS_SECRET_KEY"]["kind"] == "generate" and settings["PAPERLESS_SECRET_KEY"]["default"] == ""
    assert settings["PAPERLESS_SECRET_KEY"]["dropped"]
    assert settings["PAPERLESS_TIME_ZONE"] == {
        **settings["PAPERLESS_TIME_ZONE"],
        "kind": "text",
        "default": "Asia/Kolkata",
    }
    assert settings["PAPERLESS_TIME_ZONE"]["label"] == "Time zone"
    assert settings["POSTGRES_PASSWORD"]["role"] == "inline"
    storage = {r["source"]: r for r in d["storage"]}
    assert storage["./data"]["action"] == "volume" and storage["./data"]["volume"] == "data"
    assert storage["pgdata"]["action"] == "keep" and storage["pgdata"]["backup"]
    assert not storage["redisdata"]["backup"]  # a cache
    assert storage["/var/run/docker.sock"]["socket"]


def test_check_blocks_unsafe_settings_and_fixes_apply():
    d = _draft()
    issues = _issues(d)
    assert issues["socket:webserver:2"] == "block"
    assert issues["latest:gotenberg"] == "warn"
    assert issues["inline:POSTGRES_PASSWORD"] == "warn"
    assert custom.check(d)["blockers"] == 1
    d = custom.apply_action(d, "socket:webserver:2", "remove")
    d = custom.apply_action(d, "latest:gotenberg", "keep")
    result = custom.check(d)
    assert result["blockers"] == 0
    assert {i["id"]: i["level"] for i in result["issues"]}["latest:gotenberg"] == "ok"


@pytest.mark.parametrize(
    ("service_yaml", "issue", "action"),
    [
        ("privileged: true", "privileged:app", "drop"),
        ("network_mode: host", "network_mode:app", "drop"),
        ("pid: host", "pid:app", "drop"),
    ],
)
def test_host_level_access_is_blocked_until_removed(service_yaml, issue, action):
    d = custom.analyze(f"services:\n  app:\n    image: nginx:1.27\n    {service_yaml}\n", {}, "")
    assert _issues(d)[issue] == "block"
    d = custom.apply_action(d, issue, action)
    assert custom.check(d)["blockers"] == 0
    override = yaml.load(custom.render_override(d), Loader=custom._Loader)  # noqa: S506
    assert list(override["services"]["app"]) == [issue.split(":")[0]]


def test_build_only_service_and_dependencies():
    text = "services:\n  web:\n    build: .\n    depends_on: [db]\n  db:\n    image: postgres:17\n"
    d = custom.analyze(text, {}, "")
    assert _issues(d)["build:web"] == "block"
    d["services"][0]["imageNew"] = "ghcr.io/example/web:1.0"
    assert "build:web" not in _issues(d)
    d["services"][1]["enabled"] = False
    assert _issues(d)["depends:web:db"] == "block"
    d = custom.apply_action(d, "depends:web:db", "include")
    assert custom.check(d)["blockers"] == 0


def test_privileged_host_ports_move_and_ports_stay_on_loopback():
    d = custom.analyze(
        'services:\n  web:\n    image: nginx:1.27\n    ports: ["80:80", "0.0.0.0:9000:9000/udp"]\n', {}, ""
    )
    assert [(p["host"], p["proto"]) for p in d["ports"]] == [(8080, "tcp"), (9000, "udp")]
    assert any("port 80 moved to 8080" in f for f in d["fixed"])
    override = yaml.load(custom.render_override(d), Loader=custom._Loader)  # noqa: S506
    assert override["services"]["web"]["ports"] == [
        "127.0.0.1:${NGINX_WEB_PORT:-8080}:80",
        "127.0.0.1:${NGINX_WEB_9000_PORT:-9000}:9000/udp",
    ]


def test_port_variables_of_the_compose_file_are_kept():
    d = custom.analyze(
        'services:\n  web:\n    image: nginx:1.27\n    ports: ["${HTTP_PORT:-8081}:80"]\n',
        {".env": "HTTP_PORT=8090\n"},
        "site",
    )
    assert (d["ports"][0]["env"], d["ports"][0]["host"]) == ("HTTP_PORT", 8090)
    assert "HTTP_PORT" not in {s["key"] for s in d["settings"]}


def test_render_writes_no_secret_and_files_pass_compose(monkeypatch):
    d = custom.apply_action(_draft(), "socket:webserver:2", "remove")
    files = custom.render(d)
    assert "hunter2-not-real" not in json.dumps(files)
    assert "example-password" not in json.dumps(files) and "change-me-example" not in json.dumps(files)
    assert 'POSTGRES_PASSWORD: "${POSTGRES_PASSWORD}"   # inline password' in files["compose.yaml"]
    entry = registry.AppDefinition(**yaml.safe_load(files["registry.yaml"]))
    assert entry.deployment.files == ["compose.yaml", "compose.nexusos.yaml"]
    assert entry.deployment.backup_volumes == ["pgdata", "data", "consume"]
    assert entry.health.url == "http://127.0.0.1:8000/api/"
    assert entry.gateway.suggested_hostname == "paperless-ngx.nexus.lan"
    keys = {c.key: c for c in entry.config}
    assert keys["PAPERLESS_ADMIN_PASSWORD"].generate == "password"
    assert keys["PAPERLESS_SECRET_KEY"].generate == "hex32"
    override = yaml.load(files["compose.nexusos.yaml"], Loader=custom._Loader)  # noqa: S506
    web = override["services"]["webserver"]
    assert web["env_file"] == [] and web["environment"]["PAPERLESS_TIME_ZONE"] == "${PAPERLESS_TIME_ZONE}"
    assert "docker.sock" not in files["compose.nexusos.yaml"]
    assert custom.static_problems(files) == []
    if runner.which("docker") and runner.run(["docker", "compose", "version"]).ok:
        custom.compose_check(d["id"], files)  # docker compose config accepts the files


def test_static_check_catches_hand_edited_files():
    d = custom.apply_action(_draft(), "socket:webserver:2", "remove")
    files = custom.render(d)
    bad = dict(files)
    bad["compose.nexusos.yaml"] = files["compose.nexusos.yaml"].replace(
        "127.0.0.1:${PAPERLESS_NGX_WEBSERVER_PORT:-8000}:8000", "8000:8000"
    )
    assert any("beyond 127.0.0.1" in p for p in custom.static_problems(bad))
    override = yaml.load(files["compose.nexusos.yaml"], Loader=custom._Loader)  # noqa: S506
    override["services"]["extra"] = {"image": "x:1", "privileged": True}
    bad["compose.nexusos.yaml"] = yaml.safe_dump(override)
    assert any("privileged" in p for p in custom.static_problems(bad))
    with pytest.raises(ValidationError):
        custom.validate_files({**files, "../escape": "x"})


def test_resolved_configuration_check_for_added_apps():
    config = {
        "services": {
            "a": {"privileged": True},
            "b": {"volumes": [{"source": "/var/run/docker.sock"}]},
            "c": {"ports": [{"published": "80", "host_ip": ""}]},
            "off": {"profiles": ["nexus-off"], "privileged": True},
            "ok": {"ports": [{"published": "8000", "host_ip": "127.0.0.1"}]},
        }
    }
    problems = lifecycle.added_problems(config)
    assert len(problems) == 3 and not any(p.startswith(("off", "ok")) for p in problems)


def test_save_edit_and_remove_for_this_user():
    d = custom.apply_action(_draft(), "socket:webserver:2", "remove")
    assert custom.save(d) == "paperless-ngx"
    app = registry.get("paperless-ngx")
    assert (app.origin, app.edited) == ("user", False)
    folder = registry.files_dir(app)
    assert folder == registry.user_apps_dir() / "paperless-ngx"
    assert stat.S_IMODE((folder / "compose.yaml").stat().st_mode) == 0o600
    # the form comes back as it was saved; the id is now taken by it, not by another app
    again = custom.load_draft(app)
    assert again["edits"] == "paperless-ngx" and again["kind"] == "new"
    other = _draft()
    assert other["id"] == "paperless-ngx"
    assert custom.check(other, custom.taken_ids())["errors"]["id"].startswith("another application")
    assert custom.analyze(COMPOSE, {}, "docker-compose.yml", taken=custom.taken_ids())["id"] == "paperless-ngx-2"
    # renamed: the old copy goes
    again["id"] = "documents"
    custom.save(again)
    assert "paperless-ngx" not in registry.load_registry() and "documents" in registry.load_registry()
    custom.remove("documents")
    assert "documents" not in registry.load_registry()


def test_installed_added_app_keeps_its_id_and_cannot_be_removed(monkeypatch):
    d = custom.apply_action(_draft(), "socket:webserver:2", "remove")
    custom.save(d)
    monkeypatch.setattr(lifecycle, "installed_ids", lambda: ["paperless-ngx"])
    again = custom.load_draft(registry.get("paperless-ngx"))
    again["id"] = "documents"
    with pytest.raises(ValidationError, match="keeps its id"):
        custom.save(again)
    with pytest.raises(ValidationError, match="uninstall"):
        custom.remove("paperless-ngx")


def test_edit_a_built_in_application_and_restore_it():
    original = registry.get("nexusops")
    draft = custom.load_draft(original)
    assert draft["kind"] == "existing" and draft["builtin"]
    draft["name"] = "NexusOps (lab)"
    draft["ports"][0]["host"] = 5200
    draft["settings"][-1]["label"] = "Host name"
    custom.save(draft)
    edited = registry.get("nexusops")
    assert (edited.name, edited.origin, edited.edited) == ("NexusOps (lab)", "user", True)
    assert edited.ports[0].host_port == 5200 and edited.gateway.backend_port == 5200
    assert edited.deployment.source_ref == original.deployment.source_ref  # same release
    assert (registry.files_dir(edited) / "compose.nexusos.yaml").is_file()
    with pytest.raises(ValidationError, match="part of NexusOS"):
        custom.remove("ansible-ui")
    custom.remove("nexusops")
    assert registry.get("nexusops").name == original.name


def test_broken_added_entry_does_not_hide_the_others():
    base = registry.user_apps_dir()
    (base / "registry").mkdir(parents=True)
    (base / "registry" / "broken.yaml").write_text("id: broken\nname: x\n")
    apps = registry.load_registry()
    assert "broken" not in apps and "nexusops" in apps


def test_privileged_agent_saves_for_every_user_after_checking(monkeypatch):
    from nexus_agent import ops

    d = custom.apply_action(_draft(), "socket:webserver:2", "remove")
    files = custom.render(d)
    ctx = ops.Context(emit=lambda e: None, cancelled=threading.Event(), uid=1000)
    ops.REGISTRY["apps.custom.save"].handler(ops.AppFiles(id="paperless-ngx", files=files), ctx)
    target = registry.system_apps_dir()
    assert stat.S_IMODE((target / "paperless-ngx" / "compose.yaml").stat().st_mode) == 0o644
    app = registry.get("paperless-ngx")
    assert app.origin == "system"
    bad = {
        **files,
        "compose.nexusos.yaml": files["compose.nexusos.yaml"].replace("env_file", "privileged: true\n    env_file"),
    }
    with pytest.raises(ValidationError, match="privileged"):
        ops.REGISTRY["apps.custom.save"].handler(ops.AppFiles(id="paperless-ngx", files=bad), ctx)
    with pytest.raises(ValidationError, match="another id"):
        ops.REGISTRY["apps.custom.save"].handler(ops.AppFiles(id="other", files=files), ctx)
    with pytest.raises(ValueError):
        ops.AppId(id="../../etc")
    ops.REGISTRY["apps.custom.remove"].handler(ops.AppId(id="paperless-ngx"), ctx)
    assert "paperless-ngx" not in registry.load_registry()


def test_pin_resolves_the_digest_anonymously():
    digest = "sha256:" + "ab" * 32
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if request.url.host == "auth.docker.io":
            assert request.url.params["scope"] == "repository:gotenberg/gotenberg:pull"
            return httpx.Response(200, json={"token": "anon"})
        if request.headers.get("authorization") != "Bearer anon":
            return httpx.Response(
                401,
                headers={
                    "www-authenticate": 'Bearer realm="https://auth.docker.io/token",service="registry.docker.io",'
                    'scope="repository:gotenberg/gotenberg:pull"'
                },
            )
        return httpx.Response(200, headers={"docker-content-digest": digest})

    d = custom.pin(_draft(), "gotenberg", transport=httpx.MockTransport(handler))
    gotenberg = next(s for s in d["services"] if s["name"] == "gotenberg")
    assert gotenberg["imageNew"] == f"docker.io/gotenberg/gotenberg:latest@{digest}"
    assert "latest:gotenberg" not in _issues(d)
    assert seen[0] == "https://registry-1.docker.io/v2/gotenberg/gotenberg/manifests/latest"
    assert custom._registry_of("redis") == ("registry-1.docker.io", "library/redis")
    assert custom._registry_of("ghcr.io/o/app") == ("ghcr.io", "o/app")


@pytest.mark.parametrize(
    ("url", "ref"),
    [
        ("ext::sh -c id", ""),
        ("file:///etc", ""),
        ("git@github.com:o/r.git", ""),
        ("https://github.com/o/r", "--upload-pack=x"),
    ],
)
def test_git_source_accepts_only_https_and_plain_refs(url, ref):
    with pytest.raises(ValidationError):
        custom.git_files(url, ref)


def test_git_source_lists_compose_and_variable_files(tmp_path, monkeypatch):
    if not shutil.which("git"):
        pytest.skip("git not installed")
    repo = tmp_path / "repo"
    (repo / "docker").mkdir(parents=True)
    (repo / "docker" / "compose.yml").write_text("services:\n  web:\n    image: nginx:1.27\n")
    (repo / "docker" / ".env.example").write_text("A=1\n")
    (repo / "README.md").write_text("x")
    git = ["git", "-C", str(repo), "-c", "user.email=t@example.invalid", "-c", "user.name=t"]
    for cmd in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
        assert runner.run([*git, *cmd]).ok

    # users give https URLs; here the fetch reads the local repository instead
    def local(args, timeout=300):
        return runner.run(
            ["git", *[a.replace("https://example.invalid/repo", str(repo)) for a in args]], timeout=timeout
        )

    monkeypatch.setattr(custom, "_git", local)
    out = custom.git_files("https://example.invalid/repo")
    assert [(f["path"], f["kind"]) for f in out["files"]] == [
        ("docker/compose.yml", "compose"),
        ("docker/.env.example", "env"),
    ]
    assert len(out["commit"]) == 40


def test_kernel_settings_rootless_docker_refuses_are_flagged_and_removed():
    d = custom.analyze(
        "services:\n  ldap:\n    image: osixia/openldap:1.5.0\n    hostname: ldap.home.lan\n"
        "    domainname: home.lan\n    sysctls:\n      net.core.somaxconn: 1024\n",
        {},
        "ldap",
    )
    issues = _issues(d)
    assert issues["domainname:ldap"] == "block" and issues["sysctls:ldap"] == "warn"
    d = custom.apply_action(custom.apply_action(d, "domainname:ldap", "drop"), "sysctls:ldap", "drop")
    assert "domainname:ldap" not in _issues(d) and "sysctls:ldap" not in _issues(d)
    override = custom.render_override(d)
    assert "domainname: !reset" in override and "sysctls: !reset" in override


def test_sysctl_permission_error_is_explained():
    from nexus_core import compose

    raw = (
        "Error response from daemon: failed to create task for container: ... error during container init: "
        "open sysctl kernel.domainname file: reopen fd 8: permission denied"
    )
    text = compose.explain(raw)
    assert "kernel.domainname" in text and "remove `domainname`" in text and "AppArmor" in text
    assert compose.explain("port is already allocated") == ""


def test_nexusops_overlay_drops_the_ldap_domainname():
    path = Path(__file__).resolve().parents[2] / "applications" / "nexusops" / "compose.nexusos.yaml"
    overlay = yaml.load(path.read_text(), Loader=custom._Loader)  # noqa: S506
    assert "domainname" in overlay["services"]["openldap"]
