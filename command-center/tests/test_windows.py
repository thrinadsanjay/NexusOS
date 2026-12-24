"""Separate windows: desktop entries, Nexus Application URLs and one instance per window."""

from __future__ import annotations

import os

import pytest
from nexus_core import windows
from nexus_core.errors import NexusError, ValidationError


@pytest.fixture
def xdg(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    return tmp_path / "applications"


def test_desktop_entry_hidden_until_added_to_menu(xdg):
    path = windows.write_launcher("page", "ai", "Nexus AI", "applications-science", "Chat")
    assert path == xdg / "org.nexusos.page.ai.desktop"
    text = path.read_text()
    assert "Exec=nexus-center --page ai --standalone" in text
    assert "StartupWMClass=org.nexusos.page.ai" in text and "NoDisplay=true" in text
    assert not windows.in_menu("page", "ai")
    windows.write_launcher("page", "ai", "Nexus AI", menu=True)
    assert windows.in_menu("page", "ai")
    windows.write_launcher("page", "ai", "Nexus AI")  # refresh keeps the user's choice
    assert windows.in_menu("page", "ai")
    windows.remove_launcher("page", "ai")
    assert not path.exists()


def test_web_app_entry_and_names_cannot_inject_lines(xdg):
    path = windows.write_launcher("app", "ansible-ui", "Ansible UI\nExec=rm -rf ~", "", "x\ny")
    text = path.read_text()
    assert path.name == "org.nexusos.webapp.ansible-ui.desktop"
    assert "Exec=nexus-center --app ansible-ui" in text
    assert [line for line in text.splitlines() if line.startswith("Exec=")] == ["Exec=nexus-center --app ansible-ui"]
    assert "Name=Ansible UI Exec=rm -rf ~" in text
    assert "Icon=nexusos-command-center" in text


def test_only_generated_entries_are_removed(xdg):
    xdg.mkdir(parents=True)
    own = xdg / "org.nexusos.page.files.desktop"
    own.write_text("[Desktop Entry]\nName=Mine\n")
    windows.remove_launcher("page", "files")
    assert own.exists()


@pytest.mark.parametrize("bad", ["", "AI", "../x", "a b", "a;b", "x" * 50])
def test_window_ids_are_validated(bad):
    with pytest.raises(ValidationError):
        windows.desktop_id("page", bad)
    with pytest.raises(ValidationError):
        windows.window_args("app", bad)


def test_unknown_kind_rejected():
    with pytest.raises(ValidationError):
        windows.desktop_id("shell", "ai")


def test_same_origin():
    base = "http://127.0.0.1:8088/"
    assert windows.same_origin(base, "http://127.0.0.1:8088/jobs?id=1")
    assert not windows.same_origin(base, "http://127.0.0.1:9000/")
    assert not windows.same_origin(base, "https://127.0.0.1:8088/")
    assert not windows.same_origin(base, "https://docs.ansible.com/")


def test_web_app_needs_an_installed_app_with_a_web_interface(monkeypatch):
    from nexus_core.apps import lifecycle
    from nexus_core.apps import registry as reg

    real_get = reg.get
    monkeypatch.setattr(
        reg, "get", lambda app_id, root=None: real_get(app_id, root).model_copy(update={"gateway": None})
    )
    with pytest.raises(NexusError, match="no web interface"):
        windows.web_app("ollama")
    monkeypatch.setattr(reg, "get", real_get)
    monkeypatch.setattr(lifecycle, "status", lambda app_id, root=None: lifecycle.AppState(id=app_id, installed=False))
    with pytest.raises(NexusError, match="not installed"):
        windows.web_app("ansible-ui")
    from nexus_core.apps import registry

    port = registry.get("ansible-ui").gateway.backend_port
    monkeypatch.setattr(
        lifecycle,
        "status",
        lambda app_id, root=None: lifecycle.AppState(
            id=app_id, installed=True, urls=["http://127.0.0.1:1", f"http://127.0.0.1:{port}"]
        ),
    )
    info = windows.web_app("ansible-ui")
    assert info["url"].startswith(f"http://127.0.0.1:{port}/") and info["name"]


def test_launch_command_falls_back_to_this_interpreter(monkeypatch):
    import sys

    monkeypatch.setattr(windows.shutil, "which", lambda name: None)
    assert windows.launch_command() == [sys.executable, "-m", "nexus_center"]
    monkeypatch.setattr(windows.shutil, "which", lambda name: "/usr/bin/nexus-center")
    assert windows.launch_command() == ["/usr/bin/nexus-center"]


def test_second_start_hands_over_to_the_running_window(monkeypatch):
    from nexus_center import windowing
    from PySide6.QtCore import QCoreApplication, QElapsedTimer

    app = QCoreApplication.instance() or QCoreApplication([])
    name = f"test-{os.getpid()}"
    assert windowing.instance_name("ai", True, None) == "page-ai"
    assert windowing.instance_name("ai", False, None) == "main"
    assert windowing.instance_name(None, False, "ansible-ui") == "app-ansible-ui"
    assert not windowing.hand_over(name, "page:ai", timeout_ms=100)  # nothing running yet
    got: list[str] = []
    server = windowing.serve(name, got.append, app)
    assert server is not None
    assert windowing.hand_over(name, "page:containers")
    timer = QElapsedTimer()
    timer.start()
    while not got and timer.elapsed() < 2000:
        app.processEvents()
    assert got == ["page:containers"]
    server.close()


def test_applications_open_in_their_own_window():
    from nexus_center.app import opens_in_window

    modules = [{"id": "ai", "window": True}, {"id": "overview"}]
    assert opens_in_window(modules, "ai")
    assert not opens_in_window(modules, "ai", enabled=False)
    assert not opens_in_window(modules, "overview")
    assert not opens_in_window(modules, "missing")


def test_page_message_carries_an_intent():
    from nexus_center.app import page_message, parse_page_message

    assert page_message("applications") == "page:applications"
    assert parse_page_message(page_message("applications", "app:ansible-ui")) == ("applications", "app:ansible-ui")
    assert parse_page_message("raise") == ("raise", "")


def test_window_modules_are_the_applications():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "modules"
    flagged = {
        json.loads(p.read_text())["id"] for p in root.glob("*/module.json") if json.loads(p.read_text()).get("window")
    }
    assert flagged == {"ai", "containers", "applications"}
