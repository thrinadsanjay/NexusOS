"""``nexus system restore-panels``: put back a missing NexusOS side panel."""

from __future__ import annotations

import json

import pytest
from nexus_core import panels, runner
from nexus_core.errors import NexusError


@pytest.fixture
def plasma(monkeypatch, tmp_path):
    layout = tmp_path / "layout.js"
    layout.write_text("print('layout');\n")
    monkeypatch.setattr(panels, "LAYOUT_SCRIPT", layout)
    monkeypatch.setattr(panels.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(runner, "which", lambda name: "/usr/bin/" + name)
    calls = []

    def run(args, timeout=None, env=None):
        calls.append(list(args))
        return runner.CommandResult(tuple(args), 0, "nexus-restore: left=true right=false\n", "")

    monkeypatch.setattr(runner, "run", run)
    return calls


def test_restore_runs_layout_in_restore_mode(plasma):
    result = panels.restore()
    assert result.left_restored and not result.right_restored
    args = plasma[0]
    assert args[:4] == ["/usr/bin/qdbus6", "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript"]
    assert args[4].startswith("var nexusRestorePanels = true;\n") and "print('layout')" in args[4]


def test_restore_refuses_root(plasma, monkeypatch):
    monkeypatch.setattr(panels.os, "geteuid", lambda: 0)
    with pytest.raises(NexusError, match="not with sudo"):
        panels.restore()


def test_restore_cli(cli, plasma):
    result = cli("system", "restore-panels", "--json")
    assert result.exit_code == 0
    assert json.loads(result.output) == {"left_restored": True, "right_restored": False}
    text = cli("system", "restore-panels")
    assert "left launcher" in text.output


def test_layout_script_restore_mode():
    """The shipped layout honours restore mode: no panel removal or wallpaper change, rails only when missing."""
    from pathlib import Path

    js = (Path(__file__).resolve().parents[2] / "desktop/panels/org.kde.plasma.desktop-layout.js").read_text()
    assert 'typeof nexusRestorePanels !== "undefined"' in js
    assert js.index("if (!restoreOnly)") < js.index("existing[p].remove()")
    assert "if (needLeft)" in js and "if (needRight)" in js
    assert 'print("nexus-restore: left="' in js


def test_reset_recreates_both_rails(plasma, cli):
    result = cli("system", "restore-panels", "--reset", "--json")
    assert result.exit_code == 0
    script = plasma[-1][4]
    assert script.startswith("var nexusRestorePanels = true;\nvar nexusResetPanels = true;\n")
    plain = cli("system", "restore-panels", "--json")
    assert plain.exit_code == 0 and "nexusResetPanels" not in plasma[-1][4]


def test_layout_script_reset_mode_keeps_launcher_items():
    from pathlib import Path

    js = (Path(__file__).resolve().parents[2] / "desktop/panels/org.kde.plasma.desktop-layout.js").read_text()
    assert "var resetRails = restoreOnly &&" in js
    assert 'keptItems.push(launchers[l].readConfig("items"))' in js
    assert "keptItems.length === 2 ? keptItems[1]" in js
