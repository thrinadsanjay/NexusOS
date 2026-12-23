"""NexusOS display names for bundled applications (desktop/apps)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "desktop/apps/nexusos-app-names"
NAMES = REPO / "desktop/apps/app-names.conf"

KONSOLE = """[Desktop Entry]
Type=Application
Name=Konsole
Name[de]=Konsole
GenericName=Terminal
Exec=konsole
Keywords=terminal;console
Keywords[de]=Terminal;
Actions=NewWindow;

[Desktop Action NewWindow]
Name=Open a New Window
Name[de]=Neues Fenster
Exec=konsole
"""


def _run(tmp_path, names=NAMES):
    src, out = tmp_path / "src", tmp_path / "out"
    env = dict(os.environ, NEXUSOS_APP_NAMES=str(names), NEXUSOS_APP_SRC=str(src), NEXUSOS_APP_OUT=str(out))
    subprocess.run(["sh", str(SCRIPT)], check=True, env=env)
    return out


def test_renamed_copy_keeps_everything_but_the_name(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/org.kde.konsole.desktop").write_text(KONSOLE)
    out = _run(tmp_path)
    text = (out / "org.kde.konsole.desktop").read_text()
    entry, action = text.split("[Desktop Action NewWindow]")
    assert "Name=Nexus Shell" in entry and "Name[de]" not in entry  # translations would show "Konsole"
    assert "Keywords=terminal;console;Konsole;" in entry  # still found by its upstream name
    assert "Keywords[de]=Terminal;Konsole;" in entry
    assert "Exec=konsole" in entry and "Actions=NewWindow;" in entry
    assert "Name=Open a New Window" in action and "Name[de]=Neues Fenster" in action  # actions untouched


def test_only_installed_apps_and_stale_copies_removed(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/org.kde.dolphin.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Dolphin\nExec=dolphin\n"
    )
    (tmp_path / "out").mkdir()
    (tmp_path / "out/org.kde.konsole.desktop").write_text("old")  # Konsole was removed since
    out = _run(tmp_path)
    assert sorted(p.name for p in out.glob("*.desktop")) == ["org.kde.dolphin.desktop"]
    text = (out / "org.kde.dolphin.desktop").read_text()
    assert "Name=Nexus Vault" in text and "Keywords=Dolphin;" in text


def test_invalid_ids_are_skipped(tmp_path):
    names = tmp_path / "names.conf"
    names.write_text("../evil|Bad\n$(id)|Bad\n# comment\n\norg.kde.kate|Nexus Code\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src/org.kde.kate.desktop").write_text("[Desktop Entry]\nName=Kate\nExec=kate\n")
    out = _run(tmp_path, names)
    assert [p.name for p in out.glob("*.desktop")] == ["org.kde.kate.desktop"]


def test_names_table_uses_the_chosen_names():
    table = dict(line.split("|", 1) for line in NAMES.read_text().splitlines() if line and not line.startswith("#"))
    assert table["org.kde.konsole"] == "Nexus Shell"
    assert "org.kde.falkon" not in table  # Nexus Browser replaced Falkon
    # "Nexus Forge" is the Private Cloud portal's name, so the editor is Nexus Code.
    assert table["org.kde.kate"] == "Nexus Code"
    assert table["org.kde.dolphin"] == "Nexus Vault"
    assert all(name.startswith("Nexus ") for name in table.values())


def test_keywords_before_name(tmp_path):
    # the real Konsole file lists Keywords= before Name=, without a trailing ";"
    (tmp_path / "src").mkdir()
    (tmp_path / "src/org.kde.konsole.desktop").write_text(
        "[Desktop Entry]\nKeywords=terminal;command prompt\nKeywords[de]=Terminal\nName=Konsole\nExec=konsole\n"
    )
    text = (_run(tmp_path) / "org.kde.konsole.desktop").read_text()
    assert "Keywords=terminal;command prompt;Konsole;" in text
    assert "Keywords[de]=Terminal;Konsole;" in text
    assert "X-NexusOS-Upstream-Name=Konsole" in text
