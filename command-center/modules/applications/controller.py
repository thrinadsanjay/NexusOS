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
        self.set(apps=[], selected=None, deps=[], setup=[], logs="", state=None, op=None, models=[], settings=[])

    @Slot()
    def refresh(self) -> None:
        def load() -> list:
            return [{"app": a, "state": s} for a, s in lifecycle.catalog()]

        def loaded(apps: list) -> None:
            self.set(apps=apps)
            if self.app is not None and hasattr(self.app, "refreshModules"):
                self.app.refreshModules()  # installed tools appear in the navigation and favourites

        self.run(load, loaded)

    @Slot(str)
    def select(self, app_id: str) -> None:
        def load() -> dict:
            app = registry.get(app_id)
            deps, setup, models, settings = [], [], [], []
            if app_id not in lifecycle.installed_ids():
                # blockers disable Install; host preparation steps are listed and confirmed with it
                deps, plan = lifecycle.install_plan(app)
                setup = plan.steps
            else:
                settings = lifecycle.settings(app_id)
                if app.models:
                    models = lifecycle.installed_models(app_id)  # the checkboxes' current state
            return {
                "selected": app,
                "deps": deps,
                "setup": setup,
                "state": lifecycle.status(app_id),
                "models": models,
                "settings": settings,
            }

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
        self.installWith(app_id, [])

    @Slot(str, list)
    def installWith(self, app_id: str, models: list) -> None:
        """Install with live progress (each step, apt's or a model download's percentage and
        the compose output); *models* are the ticked model checkboxes."""
        names = [str(m) for m in models]
        self._tracked(
            app_id,
            "install",
            "Installing",
            lambda emit: lifecycle.install(app_id, on_event=emit, models=names),
            "installed",
        )

    @Slot(str, list, list)
    def setModels(self, app_id: str, add: list, remove: list) -> None:
        """Download and delete models of an installed application (confirmed in the page)."""
        add, remove = [str(m) for m in add], [str(m) for m in remove]
        self._tracked(
            app_id,
            "models",
            "Updating models",
            lambda emit: lifecycle.set_models(app_id, add, remove, on_event=emit),
            "models updated",
        )

    def _tracked(self, app_id: str, label: str, title: str, fn, finished: str) -> None:
        """Run *fn(emit)* with its progress in ``op``: {app, title, running, step, percent, detail, log}."""
        lines: list[str] = []
        self.set(op={"app": app_id, "title": title, "running": True, "step": "starting", "percent": -1, "log": ""})

        def work(emit, cancel):
            return fn(emit)

        def progress(event: dict) -> None:
            current = dict(self._data.get("op") or {})
            kind = event.get("type")
            if kind == "step":
                current.update(step=event.get("message", ""), percent=-1, detail="")
                lines.append("==> " + event.get("message", ""))
            elif kind == "progress":  # apt through the admin operation, or a model download
                current["percent"] = event.get("percent", -1)
                if event.get("message"):
                    current["detail"] = event["message"]
            elif kind == "log":
                lines.append(event.get("line", ""))
            del lines[:-400]  # bounded log in memory
            current["log"] = "\n".join(lines)
            self.set(op=current)

        def done(_result) -> None:
            self.set(op={**(self._data.get("op") or {}), "running": False, "step": finished, "percent": 100})
            self.toast.emit("success", f"{label}: {app_id}")
            self.refresh()
            self.select(app_id)

        def failed(message: str, hint: str) -> None:
            current = dict(self._data.get("op") or {})
            lines.append(f"FAILED: {message}" + (f" ({hint})" if hint else ""))
            self.set(op={**current, "running": False, "step": "failed: " + message, "log": "\n".join(lines)})
            self.select(app_id)

        self.run(
            work,
            done,
            progress=progress,
            on_error=failed,
            record=(f"apps.{label}", app_id),
            notify_category="applications",
            label=f"{label} {app_id}",
        )

    @Slot(str, str)
    def action(self, app_id: str, verb: str) -> None:
        self._op(verb, app_id, lambda: lifecycle.action(app_id, verb))

    @Slot(str, "QVariantMap", list)
    def configure(self, app_id: str, values: dict, reset: list) -> None:
        """Save changed settings into the app's .env and recreate its containers."""
        changes = {str(k): str(v) for k, v in values.items()}
        keys = sorted(set(changes) | {str(k) for k in reset})
        self.run(
            lambda: lifecycle.configure(app_id, changes, [str(k) for k in reset]),
            lambda _: (self.toast.emit("success", f"{app_id}: settings saved"), self.refresh(), self.select(app_id)),
            record=("apps.configure", f"{app_id}: {', '.join(keys)}"),  # names only, never values
            notify_category="applications",
            label=f"configure {app_id}",
        )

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
