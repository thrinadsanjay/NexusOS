"""Login screen choice: SDDM configuration order, the login.theme admin operation, the greeter."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from nexus_agent import ops
from nexus_core import login_screen as ls
from nexus_core.errors import NexusError, ValidationError
from pydantic import ValidationError as PydanticError

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def sddm(monkeypatch, tmp_path):
    themes, system, dropins, main = tmp_path / "themes", tmp_path / "lib", tmp_path / "etc.d", tmp_path / "sddm.conf"
    for tid in ls.THEMES:
        (themes / tid).mkdir(parents=True)
        (themes / tid / "Main.qml").write_text("")
    system.mkdir()
    dropins.mkdir()
    (dropins / "10-kubuntu.conf").write_text("[Theme]\nCurrent=breeze\n")
    (dropins / "50-nexusos.conf").write_text("[Theme]\nCurrent=nexus\nCursorTheme=breeze_cursors\n")
    for name, value in (("THEMES_DIR", themes), ("SYSTEM_DROPINS", system), ("DROPINS", dropins), ("MAIN_CONF", main)):
        monkeypatch.setattr(ls, name, value)
    return tmp_path


def _run(theme):
    events = []
    ctx = ops.Context(emit=events.append, cancelled=None, uid=1000)
    return ops.REGISTRY["login.theme"].handler(ops.LoginThemeParams(theme=theme), ctx), events


def test_effective_theme_follows_sddm_order(sddm):
    assert ls.effective() == ("nexus", sddm / "etc.d/50-nexusos.conf")
    (sddm / "sddm.conf").write_text("[General]\nNumlock=on\n[Theme]\nCurrent=breeze\n")
    assert ls.effective()[0] == "breeze"  # /etc/sddm.conf is read last


def test_operation_writes_the_nexusos_dropin(sddm):
    result, events = _run("nexus-console")
    assert result["theme"] == "nexus-console" and ls.effective()[0] == "nexus-console"
    assert (sddm / "etc.d" / ls.NEXUS_DROPIN).read_text().endswith("[Theme]\nCurrent=nexus-console\n")
    assert (sddm / "etc.d/50-nexusos.conf").read_text().startswith("[Theme]\nCurrent=nexus\n")  # untouched
    assert ops.REGISTRY["login.theme"].action == ops.ACTION_SYSTEM
    assert any("Current=nexus-console" in e["line"] for e in events)


def test_operation_corrects_later_files(sddm):
    # KDE's login screen settings write kde_settings.conf, which SDDM reads after 60-…
    kde = sddm / "etc.d/kde_settings.conf"
    kde.write_text("[Autologin]\nRelogin=false\n\n[Theme]\nCurrent=breeze\nCursorTheme=breeze_cursors\n")
    (sddm / "sddm.conf").write_text("[Theme]\nCurrent=maldives\n")
    _run("nexus-minimal")
    assert (
        kde.read_text() == "[Autologin]\nRelogin=false\n\n[Theme]\nCurrent=nexus-minimal\nCursorTheme=breeze_cursors\n"
    )
    assert (sddm / "sddm.conf").read_text() == "[Theme]\nCurrent=nexus-minimal\n"
    assert ls.effective()[0] == "nexus-minimal"
    assert (sddm / "etc.d/10-kubuntu.conf").read_text() == "[Theme]\nCurrent=breeze\n"  # earlier: left alone


def test_operation_refuses_unknown_and_missing_themes(sddm):
    with pytest.raises(PydanticError):
        ops.LoginThemeParams(theme="../../tmp/evil")
    (sddm / "themes/nexus-spotlight/Main.qml").unlink()
    with pytest.raises(NexusError, match="not installed"):
        _run("nexus-spotlight")
    with pytest.raises(ValidationError):
        ls.validate_id("breeze")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", "\n[Theme]\nCurrent=nexus\n"),
        ("[General]\nNumlock=on", "[General]\nNumlock=on\n\n[Theme]\nCurrent=nexus\n"),
        ("[Theme]\nCursorTheme=x\n", "[Theme]\nCursorTheme=x\nCurrent=nexus\n"),
        ("[Theme]\nCurrent = old\n[Users]\nMaximumUid=60000\n", "[Theme]\nCurrent=nexus\n[Users]\nMaximumUid=60000\n"),
        ("[Theme]\n[General]\n", "[Theme]\nCurrent=nexus\n[General]\n"),
    ],
)
def test_set_theme_key(text, expected):
    assert ls.set_theme_key(text, "nexus") == expected


def test_catalog_lists_the_four_with_previews():
    items = ls.catalog()
    assert [t.id for t in items] == ["nexus", "nexus-minimal", "nexus-console", "nexus-spotlight"]
    assert all(t.preview.endswith(".jpg") for t in items)  # repository previews in a checkout


# ------------------------------------------------------------------ the greeter itself
def _qt_loads() -> bool:
    try:
        from PySide6.QtGui import QGuiApplication  # noqa: F401
    except ImportError:
        return False
    return True


@pytest.mark.skipif(not _qt_loads(), reason="PySide6 with QtGui not available")
@pytest.mark.parametrize("layout", ["glass", "minimal", "console", "spotlight"])
@pytest.mark.parametrize("state", ["failed", "other"])
def test_greeter_layouts_load_and_sign_in(layout, state, tmp_path):
    """Each layout loads without QML errors, and a wrong password goes through sddm.login."""
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/validation/sddm/render-greeter.py"),
            "--theme",
            str(ROOT / "desktop/sddm/nexus"),
            "--layout",
            layout,
            "--state",
            state,
            "--users",
            "3",
            "--report",
            "--background",
            str(tmp_path / "none.png"),
            "--logo",
            str(ROOT / "branding/logo/nexusos-logo-horizontal.svg"),
        ],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
        check=False,
    )
    out = proc.stdout
    report = json.loads(out[out.index("{") :])
    problems = [w for w in report["warnings"] if "Cannot open" not in w]  # the missing wallpaper is expected
    assert problems == [] and report["layout"] == layout
    if state == "failed":
        assert report["calls"] == [["login", "sanjay", 11, 0]]
