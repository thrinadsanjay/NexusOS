"""Put back a missing NexusOS side panel (launcher rail on the left, System Status on the right).

Runs the NexusOS desktop layout script in Plasma's restore mode: only a rail that is missing is
created again; the wallpaper, other panels and the other rail stay as they are. Runs in the
user's own Plasma session (plasmashell scripting over D-Bus); never as root.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from pydantic import BaseModel

from nexus_core import runner
from nexus_core.errors import NexusError

LAYOUT_SCRIPT = Path(
    os.environ.get(
        "NEXUSOS_LAYOUT_SCRIPT",
        "/usr/share/plasma/look-and-feel/org.nexusos.nexus.desktop/contents/layouts/org.kde.plasma.desktop-layout.js",
    )
)
_RESULT = re.compile(r"nexus-restore: left=(true|false) right=(true|false)")


class PanelRestore(BaseModel):
    left_restored: bool
    right_restored: bool


def restore(reset: bool = False) -> PanelRestore:
    """Put back a missing rail; with ``reset``, recreate both rails in their default places."""
    if os.geteuid() == 0:
        raise NexusError("run this as your desktop user, not with sudo: it changes your own Plasma panels")
    try:
        layout = LAYOUT_SCRIPT.read_text(encoding="utf-8")
    except OSError as exc:
        raise NexusError(f"NexusOS desktop layout not found ({LAYOUT_SCRIPT}): is nexusos-theme installed?") from exc
    qdbus = runner.which("qdbus6") or runner.which("qdbus")
    if not qdbus:
        raise NexusError("qdbus6 not found (package qt6-tools-dev-tools)")
    script = "var nexusRestorePanels = true;\n" + ("var nexusResetPanels = true;\n" if reset else "") + layout
    result = runner.run(
        [qdbus, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", script], timeout=30
    )
    if result.returncode != 0:
        raise NexusError(
            "Plasma did not accept the layout script (is a Plasma session running?): "
            + runner.first_line(result.stderr or result.stdout)
        )
    match = _RESULT.search(result.stdout)
    if not match:
        raise NexusError(
            "Plasma ran the layout script but did not report the result: " + runner.first_line(result.stdout)
        )
    return PanelRestore(left_restored=match.group(1) == "true", right_restored=match.group(2) == "true")
