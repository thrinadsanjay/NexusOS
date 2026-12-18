"""Compose editor: form model, round-trip edits, checks, masked diffs, backup and write."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
from nexus_core import compose
from nexus_core import compose_editor as ce
from nexus_core.errors import ValidationError

SAMPLE = """\
# my stack (not created by NexusOS)
services:
  web:
    image: nginx:1.27   # pinned
    restart: unless-stopped
    ports:
      - "127.0.0.1:8080:80"
    environment:
      MODE: prod
      DB_PASSWORD: hunter2
      API_URL: ${API_URL}
    volumes:
      - data:/usr/share/nginx/html
      - type: bind
        source: ./conf
        target: /etc/nginx/conf.d
    depends_on:
      db:
        condition: service_healthy
    networks: [front]
  db:
    image: postgres:17
    environment:
      - POSTGRES_PASSWORD=s3cret
      - POSTGRES_DB=app
    healthcheck:
      test: ["CMD", "pg_isready"]
      interval: 10s
    deploy:
      resources:
        limits:
          memory: 512m
networks:
  front:
volumes:
  data:
"""


def form():
    return ce.model(SAMPLE)


def svc(m, name):
    return next(s for s in m["services"] if s["name"] == name)


def test_model_hides_secret_values():
    m = form()
    env = {e["key"]: e for e in svc(m, "web")["environment"]}
    assert env["DB_PASSWORD"]["secret"] and env["DB_PASSWORD"]["value"] == ""
    assert env["API_URL"]["value"] == "${API_URL}" and not env["API_URL"]["secret"]
    db = svc(m, "db")
    assert {e["key"]: e["value"] for e in db["environment"]}["POSTGRES_PASSWORD"] == ""
    assert db["memory"] == "512m" and db["healthcheck"]["test"] == "pg_isready" and db["healthcheck"]["enabled"]
    web = svc(m, "web")
    assert web["ports"][0] == {"text": "127.0.0.1:8080:80", "keep": 0, "editable": True}
    assert web["volumes"][1]["editable"] is False and web["depends_on"] == ["db"] and web["networks"] == ["front"]
    assert m["networks"] == [{"name": "front", "external": False}] and m["volumes"][0]["name"] == "data"


def test_unchanged_form_keeps_the_file_byte_for_byte():
    assert ce.apply_model(SAMPLE, form()) == SAMPLE


def test_edits_change_only_their_fields_and_keep_comments_and_secrets():
    m = form()
    web = svc(m, "web")
    web["image"] = "nginx:1.28"
    web["environment"].append({"key": "NEW", "value": "1", "secret": False})
    web["ports"].append({"text": "127.0.0.1:8443:443"})
    web["cpus"] = "0.5"
    web["labels"] = [{"key": "team", "value": "ops"}]
    out = ce.apply_model(SAMPLE, m)
    assert "# my stack (not created by NexusOS)" in out and "# pinned" in out
    assert "image: nginx:1.28" in out and "DB_PASSWORD: hunter2" in out and "NEW: '1'" in out
    assert '- "127.0.0.1:8080:80"' in out and '- "127.0.0.1:8443:443"' in out
    assert "type: bind" in out  # long syntax kept
    assert "cpus: '0.5'" in out or "cpus: 0.5" in out
    db = ce.parse(out)["services"]["db"]
    assert db["environment"][0] == "POSTGRES_PASSWORD=s3cret"  # list form and hidden secret kept
    assert ce.parse(out)["services"]["web"]["labels"] == {"team": "ops"}


def test_secret_replaced_only_when_typed():
    m = form()
    for e in svc(m, "web")["environment"]:
        if e["key"] == "DB_PASSWORD":
            e["value"] = "new-pass"
    assert "DB_PASSWORD: new-pass" in ce.apply_model(SAMPLE, m)


def test_rename_add_remove_services_and_networks():
    m = form()
    svc(m, "db")["name"] = "database"
    m["services"].append({"name": "cache", "image": "redis:7", "networks": ["back"]})
    m["networks"].append({"name": "back"})
    m["volumes"] = []
    out = ce.parse(ce.apply_model(SAMPLE, m))
    assert list(out["services"]) == ["web", "database", "cache"]
    assert "database" in out["services"]["web"]["depends_on"]
    assert out["services"]["web"]["depends_on"]["database"]["condition"] == "service_healthy"
    assert list(out["networks"]) == ["front", "back"] and "volumes" not in out
    m2 = form()
    m2["services"] = [s for s in m2["services"] if s["name"] == "db"]
    assert list(ce.parse(ce.apply_model(SAMPLE, m2))["services"]) == ["db"]


def test_invalid_form_values_are_refused():
    for change in (
        lambda w: w.update(name="bad name"),
        lambda w: w["ports"].append({"text": "80:80:80:80"}),
        lambda w: w["volumes"].append({"text": "nocolon"}),
        lambda w: w.update(restart="sometimes"),
        lambda w: w["environment"].append({"key": "BAD KEY", "value": "x"}),
        lambda w: w.update(image=""),
    ):
        m = form()
        change(svc(m, "web"))
        with pytest.raises(ValidationError):
            ce.apply_model(SAMPLE, m)


def test_healthcheck_and_limits():
    m = form()
    db = svc(m, "db")
    db["healthcheck"] = {**db["healthcheck"], "test": "pg_isready -U app", "retries": "3"}
    db["memory"] = "1g"
    web = svc(m, "web")
    web["healthcheck"] = {
        "enabled": True,
        "test": "curl -f http://localhost/",
        "interval": "30s",
        "timeout": "",
        "retries": "",
        "start_period": "",
    }
    out = ce.parse(ce.apply_model(SAMPLE, m))
    assert list(out["services"]["db"]["healthcheck"]["test"]) == ["CMD-SHELL", "pg_isready -U app"]
    assert out["services"]["db"]["healthcheck"]["retries"] == 3
    assert out["services"]["db"]["deploy"]["resources"]["limits"]["memory"] == "1g"
    assert out["services"]["web"]["healthcheck"]["interval"] == "30s"
    db["healthcheck"]["enabled"] = False
    assert "healthcheck" not in ce.parse(ce.apply_model(SAMPLE, m))["services"]["db"]


def test_checks_find_problems_and_risks():
    problems, warnings = ce.check(SAMPLE)
    assert problems == [] and warnings == []
    risky = SAMPLE.replace('"127.0.0.1:8080:80"', '"8080:80"').replace("restart: unless-stopped", "privileged: true")
    risky = risky.replace("- data:/usr/share/nginx/html", "- /var/run/docker.sock:/var/run/docker.sock")
    problems, warnings = ce.check(risky)
    assert any("reachable from the network" in w for w in warnings)
    assert any("Docker socket" in w for w in warnings) and any("privileged" in w for w in warnings)
    problems, _ = ce.check(risky, loopback_only=True)
    assert any("must be published on 127.0.0.1" in p for p in problems)
    problems, _ = ce.check(
        SAMPLE.replace("networks: [front]", "networks: [nowhere]").replace(
            "db:\n        condition", "dbx:\n        condition"
        )
    )
    assert any("not declared" in p for p in problems) and any("unknown service dbx" in p for p in problems)
    with pytest.raises(ValidationError, match="line"):
        ce.parse("services:\n  web: [unclosed\n")


def test_diff_masks_secrets_and_lists_removed_volumes():
    m = form()
    for e in svc(m, "web")["environment"]:
        if e["key"] == "DB_PASSWORD":
            e["value"] = "brand-new"
    m["volumes"] = []
    after = ce.apply_model(SAMPLE, m)
    d = ce.diff(SAMPLE, after)
    assert "hunter2" not in d and "brand-new" not in d and ce.MASK in d
    assert ce.removed_volumes(SAMPLE, after) == ["data"]
    assert ce.mask_line("+      API_URL: ${API_URL}") == "+      API_URL: ${API_URL}"
    assert ce.mask_line("-      - POSTGRES_PASSWORD=s3cret").endswith(ce.MASK)


def test_write_keeps_mode_and_backup_is_private(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUSOS_DATA_DIR", str(tmp_path / "data"))
    target = tmp_path / "compose.yaml"
    target.write_text(SAMPLE)
    target.chmod(0o640)
    saved = ce.backup("mystack", target)
    assert saved.read_text() == SAMPLE and stat.S_IMODE(saved.stat().st_mode) == 0o600
    ce.write(target, SAMPLE.replace("nginx:1.27", "nginx:1.28"))
    assert "nginx:1.28" in target.read_text() and stat.S_IMODE(target.stat().st_mode) == 0o640
    assert [b["name"] for b in ce.backups("mystack")] == [saved.name]
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".nexus-")]


def test_write_refuses_files_it_cannot_write(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root can write anything")
    target = tmp_path / "compose.yaml"
    target.write_text(SAMPLE)
    target.chmod(0o444)
    with pytest.raises(Exception, match="not writable"):
        ce.write(target, SAMPLE)


def test_validate_checks_the_new_text_in_place_of_the_file(tmp_path, monkeypatch):
    target = tmp_path / "compose.yaml"
    target.write_text(SAMPLE)
    other = tmp_path / "compose.override.yaml"
    seen = {}

    def fake(project, files, env_file=None):
        seen["files"] = files
        seen["text"] = files[0].read_text()
        return (False, "service web: bad") if "bad" in seen["text"] else (True, "")

    monkeypatch.setattr(compose, "validate", fake)
    assert ce.validate("mystack", [target, other], target, SAMPLE) == ""
    assert seen["files"][1] == other and seen["files"][0].name.startswith(".nexus-check-")
    assert ce.validate("mystack", [target], target, SAMPLE + "# bad\n") == "service web: bad"
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".nexus-")]


def test_editor_page_wiring():
    """The Containers page hosts the editor and Nexus Applications links to it."""
    root = Path(__file__).resolve().parents[1] / "modules"
    editor = (root / "containers" / "ComposeEditor.qml").read_text()
    for slot in (
        "editorApplyForm",
        "editorSetText",
        "editorPreview",
        "editorApply",
        "editorLoadBackup",
        "editorRevert",
        "closeEditor",
    ):
        assert f"controller.{slot}(" in editor
    page = (root / "containers" / "Page.qml").read_text()
    assert 'intent.startsWith("compose:")' in page and "controller.openEditor(" in page
    assert '"compose:" + appMenu.a.deployment.project' in (root / "applications" / "Page.qml").read_text()
