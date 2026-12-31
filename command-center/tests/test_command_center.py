"""Command Center: module structure, design system, QML validity, startup, navigation, budgets."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MODULES = ROOT / "command-center" / "modules"
SIDEBAR = [
    "overview",
    "packages",
    "settings",
    "terminal",
    "containers",
    "applications",
    "gateway",
    "storage",
    "network",
    "files",
    "ai",
    "notifications",
    "users",
    "profile",
    "security",
    "activity",
]
TITLES = [
    "Overview",
    "Software Center",
    "System Settings",
    "SSH Connections",
    "Containers",
    "Nexus Applications",
    "Gateway",
    "Storage",
    "Network",
    "Files",
    "Nexus AI",
    "Notifications",
    "Users & Sign-in",
    "Profile",
    "Security",
    "Logs",
]

try:
    import PySide6  # noqa: F401

    HAVE_PYSIDE = True
except ImportError:
    HAVE_PYSIDE = False


def _qt_loads() -> bool:
    if not HAVE_PYSIDE:
        return False
    proc = subprocess.run([sys.executable, "-c", "import PySide6.QtGui"], capture_output=True, check=False)
    return proc.returncode == 0


GUI = pytest.mark.skipif(not _qt_loads(), reason="PySide6 with QtGui (libEGL/libGL) not available")


def test_modules_match_navigation_spec():
    manifests = sorted((json.loads(p.read_text()) for p in MODULES.glob("*/module.json")), key=lambda m: m["order"])
    assert [m["id"] for m in manifests] == SIDEBAR
    assert [m["title"] for m in manifests] == TITLES
    for m in manifests:
        d = MODULES / m["id"]
        assert (d / m.get("page", "Page.qml")).is_file() and (d / m.get("controller", "controller.py")).is_file()


def test_modules_have_a_navigation_category_and_blurb():
    from nexus_center.app import NAV_CATEGORIES

    known = {c["id"] for c in NAV_CATEGORIES} - {"favourites"}
    for p in MODULES.glob("*/module.json"):
        m = json.loads(p.read_text())
        assert m.get("category") in known, m["id"]
        assert m.get("glyph") and 0 < len(m.get("blurb", "")) <= 48, m["id"]


def test_pages_never_run_commands_from_qml():
    """QML only calls controller slots: no dynamic code, no network requests, no process spawning."""
    forbidden = re.compile(r"Qt\.createQmlObject|XMLHttpRequest|Qt\.include|eval\(")
    for page in [*MODULES.glob("*/Page.qml"), ROOT / "command-center/frontend/qml/Main.qml"]:
        assert not forbidden.search(page.read_text()), page


def test_theme_tokens_match_design_tokens():
    tokens = json.loads((ROOT / "branding/design-tokens.json").read_text())["color"]
    theme = (ROOT / "command-center/frontend/qml/Nexus/Design/Theme.qml").read_text()
    dark = theme.split("darkPalette")[1].split("lightPalette")[0]
    mapping = {
        "background": "background-primary",
        "backgroundSecondary": "background-secondary",
        "accent": "accent-primary",
        "accentSecondary": "accent-secondary",
        "text": "text-primary",
        "textSecondary": "text-secondary",
        "surface": "surface",
        "surfaceElevated": "surface-elevated",
        "border": "border",
    }
    for qml_name, token in mapping.items():
        assert f'property color {qml_name}: "{tokens[token]}"' in dark, qml_name
    assert "lightPalette" in theme and "App.dark" in theme


def test_design_system_components_present():
    qmldir = (ROOT / "command-center/frontend/qml/Nexus/Design/qmldir").read_text()
    for component in (
        "NxButton",
        "NxTextField",
        "NxConfirmDialog",
        "NxTable",
        "NxStatusBadge",
        "NxEmptyState",
        "NxErrorState",
        "NxLoading",
        "NxCard",
        "NxPageHeader",
        "NxBanner",
        "NxTabBar",
    ):
        assert component in qmldir


@pytest.mark.skipif(shutil.which("pyside6-qmllint") is None, reason="pyside6-qmllint not installed")
def test_qmllint_reports_no_errors():
    files = [str(p) for p in (ROOT / "command-center").rglob("*.qml")]
    proc = subprocess.run(
        ["pyside6-qmllint", "-I", str(ROOT / "command-center/frontend/qml"), *files],
        capture_output=True,
        text=True,
        check=False,
    )
    errors = [ln for ln in (proc.stdout + proc.stderr).splitlines() if ln.startswith("Error:")]
    assert not errors, errors[:10]


@pytest.mark.skipif(not HAVE_PYSIDE, reason="PySide6 not installed")
def test_controllers_import_and_construct():
    from nexus_center.app import discover_modules, load_controller_class
    from nexus_center.tasks import TaskRunner
    from PySide6.QtCore import QCoreApplication

    app = QCoreApplication.instance() or QCoreApplication([])
    runner = TaskRunner()
    for meta in discover_modules(MODULES):
        ctrl = load_controller_class(meta)(runner, None)
        assert hasattr(ctrl, "refresh") and isinstance(ctrl.data, dict)
    runner.wait(3000)
    assert app is not None


@pytest.mark.skipif(not HAVE_PYSIDE, reason="PySide6 not installed")
def test_polling_only_while_visible():
    from nexus_center.app import discover_modules, load_controller_class
    from nexus_center.tasks import TaskRunner
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.instance() or QCoreApplication([])
    meta = next(m for m in discover_modules(MODULES) if m["id"] == "overview")
    runner = TaskRunner()
    ctrl = load_controller_class(meta)(runner, None)
    assert not ctrl._timer.isActive()
    ctrl.activate()
    assert ctrl._timer.isActive()
    ctrl.deactivate()
    assert not ctrl._timer.isActive()
    runner.wait(5000)


def _run_center(*args: str, timeout: int = 180) -> dict:
    env = {
        **os.environ,
        "QT_QPA_PLATFORM": "offscreen",
        "PYTHONPATH": os.pathsep.join(str(ROOT / p) for p in ("command-center/backend", "command-center/frontend")),
    }
    proc = subprocess.run(
        [sys.executable, "-m", "nexus_center", *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=timeout,
        check=False,
    )
    out = proc.stdout
    assert "{" in out, proc.stderr[-2000:]
    return json.loads(out[out.index("{") :])


@GUI
@pytest.mark.gui
def test_startup_navigation_and_no_qml_warnings():
    report = _run_center("--smoke")
    assert report["modules"] == SIDEBAR
    assert report["qml_warnings"] == []
    for module in SIDEBAR:
        assert f"page:{module}" in report["timings_ms"]


@GUI
@pytest.mark.gui
def test_resource_budgets_ci():
    """Lenient CI ceilings (shared runners, software rendering). Product budgets: docs/performance.md."""
    report = _run_center("--benchmark", "5")
    assert report["startup_to_window_ms"] < 5000
    assert report["idle_rss_mib"] < 350
    assert report["idle_cpu_percent"] < 5
    assert max(v for k, v in report["timings_ms"].items() if k.startswith("page:")) < 1500
    assert report["threads"] <= 12


def test_cli_and_center_share_one_backend():
    """No second implementation: the CLI and the Command Center import nexus_core, not each other."""
    cli = ROOT / "packages/nexus-cli/nexus_cli"
    for py in cli.rglob("*.py"):
        text = py.read_text()
        assert "subprocess.run" not in text or py.name == "runner.py", py
        assert "nexus_center" not in text
    assert not list(cli.glob("services/*.py")), "CLI services moved to nexus_core"
    assert importlib.util.find_spec("nexus_core") is not None


def test_platform_theme_defaults_to_generic():
    from nexus_center.app import configure_platform_theme

    env = {"QT_QPA_PLATFORMTHEME": "kde"}
    configure_platform_theme(env)
    assert env["QT_QPA_PLATFORMTHEME"] == "generic"  # ~93 MiB less than plasma-integration
    env = {"QT_QPA_PLATFORMTHEME": "kde", "NEXUS_CENTER_PLATFORMTHEME": "desktop"}
    configure_platform_theme(env)
    assert env["QT_QPA_PLATFORMTHEME"] == "kde"
    env = {"NEXUS_CENTER_PLATFORMTHEME": "xdgdesktopportal"}
    configure_platform_theme(env)
    assert env["QT_QPA_PLATFORMTHEME"] == "xdgdesktopportal"


def test_optional_tools_appear_in_the_sidebar_only_when_installed():
    from nexus_center.app import discover_modules, sidebar_modules

    modules = discover_modules(MODULES)
    nothing = [m["id"] for m in sidebar_modules(modules, which=lambda _c: None, installed_apps=list)]
    assert "containers" not in nothing and "ai" not in nothing and "gateway" not in nothing
    assert "notifications" not in nothing  # the header bell replaces the sidebar entry
    assert "overview" in nothing and "files" in nothing and "packages" in nothing
    everything = [m["id"] for m in sidebar_modules(modules, which=lambda c: f"/usr/bin/{c}")]
    assert {"containers", "ai", "gateway"} <= set(everything)
    podman_only = [
        m["id"]
        for m in sidebar_modules(
            modules, which=lambda c: "/usr/bin/podman" if c == "podman" else None, installed_apps=list
        )
    ]
    assert "containers" in podman_only and "ai" not in podman_only
    # Ollama as a Nexus Application (a container): no ollama program on the host, AI page shown
    ollama_app = [m["id"] for m in sidebar_modules(modules, which=lambda _c: None, installed_apps=lambda: ["ollama"])]
    assert "ai" in ollama_app and "containers" not in ollama_app


def test_files_quick_access_and_new_folder(tmp_path):
    from nexus_core import files
    from nexus_core.errors import ValidationError

    (tmp_path / "Documents").mkdir()
    (tmp_path / "Bilder").mkdir()
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config" / "user-dirs.dirs").write_text(
        'XDG_PICTURES_DIR="$HOME/Bilder"\nXDG_MUSIC_DIR="$HOME/Missing"\n'
    )
    quick = files.quick_access(tmp_path)
    assert [(q.title, q.icon) for q in quick] == [("Home", "home"), ("Documents", "doc"), ("Bilder", "image")]

    assert files.unique_name(str(tmp_path), "New folder") == "New folder"
    created = files.make_folder(str(tmp_path), "New folder")
    assert (tmp_path / "New folder").is_dir() and created.endswith("New folder")
    assert files.unique_name(str(tmp_path), "New folder") == "New folder (2)"
    for bad in ("", "a/b", "..", "x\ny"):
        with pytest.raises(ValidationError):
            files.make_folder(str(tmp_path), bad)
    with pytest.raises(ValidationError):
        files.make_folder(str(tmp_path), "New folder")  # never overwrites


def test_qml_cache_follows_the_qml_contents(tmp_path, monkeypatch):
    from nexus_center import app as center

    qml = tmp_path / "qml"
    mods = tmp_path / "modules" / "demo"
    qml.mkdir()
    mods.mkdir(parents=True)
    (qml / "Main.qml").write_text("Item {}")
    (mods / "Page.qml").write_text("Item {}")
    monkeypatch.setattr(center, "qml_dir", lambda: qml)
    monkeypatch.setattr(center, "modules_dir", lambda: tmp_path / "modules")
    env = {"XDG_CACHE_HOME": str(tmp_path / "cache")}
    first = center.configure_qml_cache(env)
    assert env["QML_DISK_CACHE_PATH"] == str(first) and first.is_dir()
    (mods / "Page.qml").write_text("Item { width: 1 }")  # same mtime or not: new contents
    env2 = {"XDG_CACHE_HOME": str(tmp_path / "cache")}
    second = center.configure_qml_cache(env2)
    assert second != first and second.is_dir() and not first.exists(), "the stale cache is removed"
    assert center.configure_qml_cache({"QML_DISK_CACHE_PATH": "/x"}) is None  # the user's choice wins


def test_a_page_that_fails_to_load_says_why(monkeypatch):
    from nexus_center import app as center

    def broken(meta):
        raise ImportError("cannot import name 'readme' from 'nexus_core.apps'")

    monkeypatch.setattr(center, "load_controller_class", broken)
    ctl = center.AppController.__new__(center.AppController)
    from PySide6.QtCore import QObject

    QObject.__init__(ctl)
    ctl._controllers, ctl._module_errors, ctl.timings = {}, {}, {}
    ctl._modules = [{"id": "applications", "title": "Nexus Applications", "dir": "."}]
    assert ctl.controller("applications") is None
    message = ctl.moduleError("applications")
    assert "could not be loaded" in message and "python3-nexus-core" in message and "same build" in message
