"""Installed Nexus Applications for the new-tab page (read-only, through python3-nexus-core)."""

from __future__ import annotations

from typing import Any


def installed() -> list[dict[str, Any]]:
    """[{id, name, url, running}] or [] when nexus-core is not installed or no app is."""
    try:
        from nexus_core.apps import lifecycle, overview, registry
    except ImportError:
        return []
    out = []
    try:
        ids = lifecycle.installed_ids()
    except OSError:
        return []
    for app_id in ids:
        try:
            app = registry.get(app_id)
            address = overview._address(app, lifecycle.exposure(app_id))["text"]
        except Exception:  # noqa: S112 - one broken app definition must not hide the others
            continue
        try:
            running = lifecycle.status(app_id).status == "running"
        except Exception:  # Docker not reachable: show the app without a state
            running = None
        url = address if "://" in address else (f"http://{address}" if address else "")
        out.append({"id": app_id, "name": app.name, "url": url, "address": address, "running": running})
    return out
