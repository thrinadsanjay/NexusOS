"""A desktop session to point Nexus Tasks at: desktop entries for running programs, autostart
entries and a fake ``busctl`` on PATH (tests and screenshots)."""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def build(home: Path) -> dict[str, str]:
    """Write the fixture under *home*; returns the environment to run Nexus Tasks with."""
    data, config, bindir = home / ".local/share", home / ".config", home / "bin"
    apps = data / "applications"
    apps.mkdir(parents=True, exist_ok=True)
    (apps / "org.example.Sleeper.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Sleeper\nIcon=nexus-tasks\nExec=sleep 600\n"
    )
    (apps / "org.example.Hidden.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Hidden\nExec=hidden-tool\n"
    )
    autostart = config / "autostart"
    autostart.mkdir(parents=True, exist_ok=True)
    (autostart / "test-notes.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Notes\nExec=test-notes --minimized\nIcon=accessories-text-editor\n"
    )
    (autostart / "test-gnome-only.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=GNOME only\nExec=x\nOnlyShowIn=GNOME;\n"
    )
    xdg = home / "etc-xdg"
    (xdg / "autostart").mkdir(parents=True, exist_ok=True)
    (xdg / "autostart/test-sync.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Sync client\nExec=test-sync --daemon\n"
    )
    (xdg / "autostart/test-off.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Updater tray\nExec=test-updater\nX-GNOME-Autostart-enabled=false\n"
    )
    bindir.mkdir(exist_ok=True)
    fake = bindir / "busctl"
    fake.write_text(f'#!/bin/sh\nexec {sys.executable} {HERE / "fake_busctl.py"} "$@"\n')
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    return {
        "HOME": str(home), "XDG_DATA_HOME": str(data), "XDG_CONFIG_HOME": str(config),
        "XDG_CONFIG_DIRS": str(xdg), "XDG_CURRENT_DESKTOP": "KDE",
        "PATH": f"{bindir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
    }  # fmt: skip


if __name__ == "__main__":
    print("\n".join(f"export {k}='{v}'" for k, v in build(Path(sys.argv[1])).items()))
