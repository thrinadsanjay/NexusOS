"""Nexus Applications (Docker apps from the Command Center registry) as catalogue entries.

Installing one is the Command Center's job (ports, gateway, confinement), so the software
centre only lists them and opens the Command Center on the app.
"""

from __future__ import annotations

import re
import shutil
import subprocess


def entries() -> list[dict]:
    try:
        from nexus_core.apps import lifecycle, registry
    except ImportError:  # python3-nexus-core / the Command Center not installed
        return []
    try:
        apps = registry.load_registry(deployed=False)
        installed = set(lifecycle.installed_ids())
    except Exception:  # a broken registry never breaks the software centre
        return []
    out = []
    for app in apps.values():
        if app.status not in ("available", "experimental"):
            continue
        out.append(
            {
                "key": f"nexus:{app.id}",
                "id": app.id,
                "name": app.name,
                "summary": app.summary,
                "description": app.description or app.summary,
                "category": app.category,
                "version": app.version,
                "homepage": app.homepage or "",
                "installed": app.id in installed,
                "experimental": app.status == "experimental",
            }
        )
    return sorted(out, key=lambda a: a["name"].lower())


def open_in_command_center(app_id: str) -> bool:
    exe = shutil.which("nexus-center")
    if not exe or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,40}", app_id):
        return False
    subprocess.Popen([exe, "--page", "applications", "--intent", f"app:{app_id}"], start_new_session=True)
    return True
