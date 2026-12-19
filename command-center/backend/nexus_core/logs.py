"""Log sources for the Logs page: the system journal, installed Nexus Applications (Compose
logs) and system services (journal per unit). Sources are discovered when asked, so
applications and services installed later appear without changes here. Read-only; every
text is redacted."""

from __future__ import annotations

from typing import Literal

from nexus_core import runner, services, validation
from nexus_core.errors import NexusError
from nexus_core.redact import redact_text

Level = Literal["error", "warning", "info", "all"]
PRIORITY = {"error": "err", "warning": "warning", "info": "info"}
MAX_LINES = 5000


def _lines(n: int) -> int:
    return max(1, min(int(n), MAX_LINES))


def _no_access_note(text: str) -> str:
    from nexus_core import privilege

    if text.strip() and "No journal files were found" not in text and "-- No entries --" not in text:
        return text
    profile = privilege.access()
    if not profile.journal:
        return (
            f"No system log lines are visible to {profile.user}.\n"
            "System logs are readable by members of the 'adm' or 'systemd-journal' group."
        )
    return "No entries"


def journal(level: Level = "warning", lines: int = 500, unit: str = "", this_boot: bool = True) -> str:
    """The system journal (or one unit's), newest last, at *level* and more severe."""
    argv = ["journalctl", "--no-pager", "-o", "short-iso", "-n", str(_lines(lines))]
    if level in PRIORITY:
        argv += ["-p", PRIORITY[level]]
    if this_boot:
        argv.append("-b")
    if unit:
        argv += ["-u", validation.unit_name(unit)]
    result = runner.run(argv, timeout=30)
    if not result.found:
        raise NexusError("journalctl not available")
    return redact_text(_no_access_note(result.stdout or result.stderr))


def app_sources() -> list[dict]:
    """Installed Nexus Applications with their Compose services (for the service filter)."""
    from nexus_core.apps import lifecycle, registry

    out = []
    for app_id in lifecycle.installed_ids():
        try:
            app = registry.get(app_id)
            state = lifecycle.status(app_id)
        except Exception as exc:  # a broken application is still listed
            out.append({"id": app_id, "name": app_id, "status": "unknown", "services": [], "error": str(exc)})
            continue
        out.append(
            {
                "id": app_id,
                "name": app.name,
                "category": app.category,
                "status": state.status,
                "services": sorted({s.get("name", "") for s in state.services if s.get("name")}),
            }
        )
    return sorted(out, key=lambda a: a["name"].lower())


def app_logs(app_id: str, lines: int = 500, service: str = "") -> str:
    from nexus_core.apps import lifecycle

    return lifecycle.logs(app_id, _lines(lines), service=service or None)


def service_sources(show_all: bool = False) -> list[dict]:
    """System services present on this computer: the ones NexusOS knows (Docker, NGINX, SSH,
    the admin helper…) and, with *show_all*, every loaded service."""
    units = []
    for kind in ("service", "socket", "timer"):
        try:
            units += services.list_units(kind)
        except NexusError:
            continue
    out = [
        {"unit": u.name, "description": u.description, "active": u.active, "sub": u.sub, "known": u.approved}
        for u in units
        if u.load == "loaded" and (show_all or u.approved)
    ]
    return sorted(out, key=lambda u: (not u["known"], u["unit"]))


def gateway_logs(kind: str = "error", lines: int = 500) -> str:
    """NGINX access or error log through the admin helper (/var/log/nginx is root-only)."""
    from nexus_core import agent_client

    data = agent_client.call(
        "gateway.logs", {"kind": kind, "lines": min(_lines(lines), 2000)}, label="Read gateway logs", prompt=True
    )
    return "\n".join(data.get("lines", [])) or "No entries"
