"""Nexus Applications: registry catalogue and Docker Compose lifecycle (nothing auto-installed)."""

from __future__ import annotations

from pathlib import Path

from nexus_center.base import ModuleController
from nexus_core import agent_client
from nexus_core.apps import lifecycle, registry
from PySide6.QtCore import Slot


class Controller(ModuleController):
    def __init__(self, tasks, app=None) -> None:
        super().__init__(tasks, app)
        self.set(apps=[], selected=None, deps=[], setup=[], logs="", state=None, op=None)

    @Slot()
    def refresh(self) -> None:
        def load() -> list:
            return [{"app": a, "state": s} for a, s in lifecycle.catalog()]

        self.run(load, lambda apps: self.set(apps=apps))

    @Slot(str)
    def select(self, app_id: str) -> None:
        def load() -> dict:
            app = registry.get(app_id)
            deps, setup = [], []
            if app_id not in lifecycle.installed_ids():
                # blockers disable Install; host preparation steps are listed and confirmed with it
                deps, plan = lifecycle.install_plan(app)
                setup = plan.steps
            return {"selected": app, "deps": deps, "setup": setup, "state": lifecycle.status(app_id)}

        self.run(load, lambda d: self.set(**d))

    def _op(self, label: str, app_id: str, fn) -> None:
        self.run(
            fn,
            lambda _: (self.toast.emit("success", f"{label}: {app_id}"), self.refresh(), self.select(app_id)),
            record=(f"apps.{label}", app_id),
            notify_category="applications",
            label=f"{label} {app_id}",
        )

    @Slot(str)
    def install(self, app_id: str) -> None:
        """Install with live progress: each step, apt's percentage and the compose output."""
        lines: list[str] = []
        self.set(op={"app": app_id, "running": True, "step": "starting", "percent": -1, "log": ""})

        def work(emit, cancel):
            return lifecycle.install(app_id, on_event=emit)

        def progress(event: dict) -> None:
            current = dict(self._data.get("op") or {})
            kind = event.get("type")
            if kind == "step":
                current.update(step=event.get("message", ""), percent=-1)
                lines.append("==> " + event.get("message", ""))
            elif kind == "progress":  # apt through the admin operation
                current["percent"] = event.get("percent", -1)
                if event.get("message"):
                    current["detail"] = event["message"]
            elif kind == "log":
                lines.append(event.get("line", ""))
            del lines[:-400]  # bounded log in memory
            current["log"] = "\n".join(lines)
            self.set(op=current)

        def done(_state) -> None:
            self.set(op={**(self._data.get("op") or {}), "running": False, "step": "installed", "percent": 100})
            self.toast.emit("success", f"install: {app_id}")
            self.refresh()
            self.select(app_id)

        def failed(message: str, hint: str) -> None:
            current = dict(self._data.get("op") or {})
            lines.append(f"FAILED: {message}" + (f" ({hint})" if hint else ""))
            self.set(op={**current, "running": False, "step": "failed: " + message, "log": "\n".join(lines)})

        self.run(
            work,
            done,
            progress=progress,
            on_error=failed,
            record=("apps.install", app_id),
            notify_category="applications",
            label=f"install {app_id}",
        )

    @Slot(str, str)
    def action(self, app_id: str, verb: str) -> None:
        self._op(verb, app_id, lambda: lifecycle.action(app_id, verb))

    @Slot(str)
    def update(self, app_id: str) -> None:
        self._op("update", app_id, lambda: lifecycle.update(app_id))

    @Slot(str, bool)
    def uninstall(self, app_id: str, delete_data: bool) -> None:
        self._op("uninstall", app_id, lambda: lifecycle.uninstall(app_id, delete_data))

    @Slot(str)
    def logs(self, app_id: str) -> None:
        self.run(lambda: lifecycle.logs(app_id, 300), lambda t: self.set(logs=t))

    @Slot(str)
    def backup(self, app_id: str) -> None:
        dest = Path.home() / "NexusOS-Backups"
        self.run(
            lambda: str(lifecycle.backup(app_id, dest)),
            lambda path: self.toast.emit("success", f"backup written to {path}"),
            record=("apps.backup", app_id),
            notify_category="backup",
            label=f"backup {app_id}",
        )

    @Slot(str)
    def proposeRoute(self, app_id: str) -> None:
        """Register a *pending* gateway route; the user approves hostname and TLS in the Gateway page."""
        route = lifecycle.suggested_route(registry.get(app_id))
        if route:
            self.run(
                lambda: agent_client.call("gateway.route.save", {"route": route}, label="Save gateway route"),
                lambda _: self.toast.emit("success", f"route {route['hostname']} proposed; approve it in Gateway"),
                record=("gateway.route.propose", route["hostname"]),
            )
