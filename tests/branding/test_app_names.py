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
    assert "Name=Terminal" in entry and "Name[de]" not in entry  # translations would show "Konsole"
    assert "Icon=nexus-terminal" in entry
    assert "Keywords=terminal;console;Konsole;" in entry  # still found by its upstream name
    assert "Keywords[de]=Terminal;Konsole;" in entry
    assert "Exec=konsole" in entry and "Actions=NewWindow;" in entry
    assert "Name=Open a New Window" in action and "Name[de]=Neues Fenster" in action  # actions untouched


def test_only_installed_apps_and_stale_copies_removed(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/org.kde.filelight.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Filelight\nExec=filelight\n"
    )
    (tmp_path / "src/org.kde.dolphin.desktop").write_text("[Desktop Entry]\nName=Dolphin\nExec=dolphin\n")
    (tmp_path / "out").mkdir()
    (tmp_path / "out/org.kde.konsole.desktop").write_text("old")  # Konsole was removed since
    (tmp_path / "out/org.kde.dolphin.desktop").write_text("Name=Files")  # renamed by an older NexusOS
    out = _run(tmp_path)
    assert sorted(p.name for p in out.glob("*.desktop")) == ["org.kde.filelight.desktop"]
    text = (out / "org.kde.filelight.desktop").read_text()
    assert "Name=Disk Usage" in text and "Keywords=Filelight;" in text


def test_invalid_ids_are_skipped(tmp_path):
    names = tmp_path / "names.conf"
    names.write_text("../evil|Bad\n$(id)|Bad\n# comment\n\norg.kde.kate|Nexus Code\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src/org.kde.kate.desktop").write_text("[Desktop Entry]\nName=Kate\nExec=kate\n")
    out = _run(tmp_path, names)
    assert [p.name for p in out.glob("*.desktop")] == ["org.kde.kate.desktop"]


def test_names_table_uses_the_chosen_names():
    table = dict(line.split("|", 1) for line in NAMES.read_text().splitlines() if line and not line.startswith("#"))
    names = {k: v.split("|")[0] for k, v in table.items()}
    assert names["org.kde.konsole"] == "Terminal"
    assert "org.kde.falkon" not in table  # Nexus Browser replaced Falkon
    # "Nexus Forge" is the Private Cloud portal's name, so the editor is Nexus Code.
    assert names["org.kde.kate"] == "Nexus Code"
    assert "org.kde.dolphin" not in table  # "Files" is Nexus Files now; Dolphin keeps its own name
    assert names["org.kde.filelight"] == "Disk Usage"
    assert names["org.kde.kinfocenter"] == "System Information"
    assert names["org.kde.plasma-systemmonitor"] == "System Monitor"
    assert names["org.kde.partitionmanager"] == "Partitions"


def test_nexusos_icons_exist_and_are_installed():
    icons = [v.split("|")[1] for v in (line.split("|", 1)[1] for line in NAMES.read_text().splitlines()
             if line and not line.startswith("#")) if "|" in v]  # fmt: skip
    assert len(icons) == 5
    assets = (REPO / "packages/nexusos-desktop/assets.txt").read_text()
    for icon in [*icons, "nexus-files", "nexus-tasks"]:  # the Files and Tasks icons ship here too
        assert (REPO / f"branding/icons/{icon}.svg").is_file(), icon
        assert f"branding/icons/{icon}.svg" in assets


def test_icon_is_replaced_and_bad_icons_ignored(tmp_path):
    names = tmp_path / "names.conf"
    names.write_text("org.kde.dolphin|Files|nexus-files\norg.kde.kate|Code|../../evil\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src/org.kde.dolphin.desktop").write_text(
        "[Desktop Entry]\nName=Dolphin\nIcon=system-file-manager\nExec=dolphin\n"
        "\n[Desktop Action new]\nName=New\nIcon=window-new\n"
    )
    (tmp_path / "src/org.kde.kate.desktop").write_text("[Desktop Entry]\nName=Kate\nIcon=kate\nExec=kate\n")
    out = _run(tmp_path, names)
    dolphin = (out / "org.kde.dolphin.desktop").read_text()
    assert "Icon=nexus-files" in dolphin and "Icon=window-new" in dolphin  # actions keep theirs
    assert "Icon=kate" in (out / "org.kde.kate.desktop").read_text()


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
