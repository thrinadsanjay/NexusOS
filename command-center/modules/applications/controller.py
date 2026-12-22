"""Nexus Applications: registry catalogue and Docker Compose lifecycle (nothing auto-installed)."""

from __future__ import annotations

import time
from pathlib import Path

from nexus_center.base import ModuleController
from nexus_core import agent_client
from nexus_core.apps import health, lifecycle, overview, registry
from PySide6.QtCore import QTimer, Slot

# Operation titles while running, and the step names lifecycle reports, as the UI shows them.
TITLES = {
    "start": "Starting",
    "stop": "Stopping",
    "restart": "Restarting",
    "update": "Updating",
    "backup": "Backing up",
    "uninstall": "Uninstalling",
    "install": "Installing",
    "models": "Updating models",
    "access": "Changing access",
    "components": "Changing components",
}
LOG_LINES = 2000


def _save_route(route: dict, emit) -> None:
    """Save a pending route through the privileged agent; without it, say how to add it."""
    if not agent_client.available():
        emit(
            {
                "type": "log",
                "line": "the privileged agent is not installed: add the route with nexus gateway routes add",
            }
        )
        return
    agent_client.call("gateway.route.save", {"route": route}, label="Save gateway route")
    emit({"type": "log", "line": f"route {route['hostname']} saved; approve and apply it in Gateway"})


def _health(app, state) -> dict | None:
    """The selected application's checks, live (the background monitor keeps the history)."""
    if not state or not state.installed:
        return None
    try:
        rep = health.report(app, state)
    except Exception as exc:  # the page must still show Docker's state
        return {"overall": "failed", "summary": str(exc), "checks": [], "events": []}
    hist = health.history(app.id)
    return {
        **rep,
        "since": hist.get("since") if hist.get("overall") == rep["overall"] else None,
        "events": hist.get("events", [])[-8:][::-1],
    }


def _components(app) -> list[dict]:
    """Optional parts with their current (or, before install, default) state."""
    on = set(lifecycle.enabled_components(app))
    return [
        {
            "id": c.id,
            "label": c.label,
            "description": c.description,
            "enabled": c.id in on,
            "gateway": c.gateway,
            "ports": c.ports,
        }
        for c in app.components
    ]


class Controller(ModuleController):
    poll_interval_ms = 5000  # Docker state of the catalogue and the selected app (Settings interval)

    def __init__(self, tasks, app=None) -> None:
        super().__init__(tasks, app)
        self.set(
            apps=[],
            selected=None,
            deps=[],
            setup=[],
            logs="",
            state=None,
            op=None,
            models=[],
            settings=[],
            ports={},
            following="",
            live="",
            health=None,
            overview=None,
        )
        self._polling = False
        self._follow_job: int | None = None
        self._live: list[str] = []
        self._live_dirty = False
        self._flush = QTimer(self)
        self._flush.setInterval(250)  # batch log lines: one UI update per 250 ms
        self._flush.timeout.connect(self._flush_live)

    @Slot()
    def refresh(self) -> None:
        """Ask Docker for the actual state (catalogue and selected app) without marking the page
        busy, so buttons stay usable; skipped while a previous check is still running."""
        if self._polling:
            return
        self._polling = True
        selected = (self._data.get("selected") or {}).get("id")
        # the background monitor's last results (Settings → health interval); none: no health items
        known = dict(getattr(self.app, "_health", None) or {})

        def load() -> dict:
            pairs = lifecycle.catalog()
            apps = [{"app": a, "state": s} for a, s in pairs]
            pair = next((x for x in apps if x["app"].id == selected), None)
            state = pair["state"] if pair else None
            summary = None
            if selected is None:  # the overview is shown while no application is selected
                running = any(s.installed and s.status != "exited" for _, s in pairs)
                summary = overview.summary(pairs, known, overview.container_stats() if running else {})
            return {
                "apps": apps,
                "state": state,
                "health": _health(pair["app"], state) if pair else None,
                "overview": summary,
            }

        def loaded(result: dict) -> None:
            self._polling = False
            current = (self._data.get("selected") or {}).get("id")
            values = {"apps": result["apps"]}
            if result["overview"] is not None and current is None:
                values["overview"] = result["overview"]
            if result["state"] is not None and current == selected:
                values["state"] = result["state"]
                values["health"] = result["health"]
            self.set(**values)
            if self.app is not None and hasattr(self.app, "refreshModules"):
                self.app.refreshModules()  # installed tools appear in the navigation and favourites

        def failed(message: str, hint: str) -> None:
            self._polling = False
            self.set_error(message, hint)

        self.tasks.submit(load, loaded, failed)

    @Slot()
    def checkHealth(self) -> None:
        """Run the background check of every application now (notifications, history)."""
        if self.app is not None and hasattr(self.app, "checkHealth"):
            self.app.checkHealth()
        self.refresh()

    @Slot()
    def deactivate(self) -> None:
        super().deactivate()
        self.stopLogs()

    @Slot()
    def deselect(self) -> None:
        """Back to the overview."""
        self.stopLogs()
        self.set(
            selected=None,
            state=None,
            health=None,
            access=None,
            components=[],
            deps=[],
            models=[],
            settings=[],
            ports={},
        )
        self.refresh()

    @Slot(str)
    def select(self, app_id: str) -> None:
        if (self._data.get("selected") or {}).get("id") != app_id:
            self.stopLogs()

        def load() -> dict:
            app = registry.get(app_id)
            deps, setup, models, settings = [], [], [], []
            if app_id not in lifecycle.installed_ids():
                # blockers disable Install; host preparation steps are listed and confirmed with it
                deps, plan = lifecycle.install_plan(app)
                setup = plan.steps
                settings = lifecycle.install_settings(app)  # ports and variables, editable before install
            else:
                settings = lifecycle.settings(app_id)
                if app.models:
                    models = lifecycle.installed_models(app_id)  # the checkboxes' current state
            return {
                "selected": app,
                "deps": deps,
                "setup": setup,
                "state": (state := lifecycle.status(app_id)),
                "health": _health(app, state),
                "access": lifecycle.exposure(app_id) if app_id in lifecycle.installed_ids() else None,
                "access_modes": [{"id": k, "label": v} for k, v in lifecycle.EXPOSURES.items()],
                "components": _components(app),
                "replaces": [registry.get(r).name for r in lifecycle.replaced_installed(app)],
                "models": models,
                "settings": settings,
                "ports": lifecycle.port_status(app),
            }

        self.run(load, lambda d: self.set(**d))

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

    @Slot(str, list, str, str, list, bool, "QVariantMap")
    def installWithAccess(
        self,
        app_id: str,
        models: list,
        mode: str,
        hostname: str,
        components: list,
        https: bool = True,
        values: dict | None = None,
    ) -> None:
        """Install with the edited ports and variables (*values*), then record the chosen access
        and propose its Gateway route (pending approval). The access is validated before
        anything is installed."""
        names = [str(m) for m in models]
        config = {str(k): str(v) for k, v in (values or {}).items()}
        app = registry.with_ports(registry.get(app_id), config)
        chosen = [str(c) for c in components] if app.components else None
        try:
            lifecycle.build_env(app, config)  # a bad port or value is named before any download
            lifecycle.exposure_route(lifecycle.effective(app, chosen), mode, hostname, https)
        except Exception as exc:  # shown before any download starts
            self.toast.emit("error", f"{exc}" + (f": {exc.hint}" if getattr(exc, "hint", None) else ""))
            return

        def work(emit):
            state = lifecycle.install(app_id, config, on_event=emit, models=names, components=chosen)
            route = lifecycle.set_exposure(app_id, mode, hostname, https=https)
            if route:
                emit({"type": "step", "message": f"proposing the Gateway route {route['hostname']}"})
                _save_route(route, emit)
            return state

        self._tracked(app_id, "install", "Installing", work, None)

    @Slot(str, list)
    def checkComponents(self, app_id: str, components: list) -> None:
        self.checkInstall(app_id, components, {})

    @Slot(str, list, "QVariantMap")
    def checkInstall(self, app_id: str, components: list, values: dict) -> None:
        """Before install: what blocks it with these components and ports (e.g. a port in use)."""
        config = {str(k): str(v) for k, v in (values or {}).items()}

        def load() -> dict:
            app = registry.get(app_id)
            ports = lifecycle.port_status(app, config)
            if app_id in lifecycle.installed_ids():
                return {"ports": ports}  # Settings of an installed app: port status only
            chosen = [str(c) for c in components] if app.components else None
            try:
                lifecycle.build_env(app, config)
            except Exception as exc:  # an invalid port is a blocker like a busy one
                return {"deps": [str(exc)], "ports": ports}
            return {"deps": lifecycle.install_plan(app, chosen, config)[0], "ports": ports}

        def done(result: dict) -> None:
            if (self._data.get("selected") or {}).get("id") == app_id:
                self.set(**result)

        self.tasks.submit(load, done, lambda m, h: None)

    @Slot(str, list)
    def setComponents(self, app_id: str, components: list) -> None:
        """Turn optional parts on or off (recreates the containers); a web interface turned off
        also loses its Gateway route."""
        chosen = [str(c) for c in components]

        def work(emit):
            was = lifecycle.exposure(app_id).get("mode", "local")
            state = lifecycle.set_components(app_id, chosen, on_event=emit)
            if was != "local" and lifecycle.exposure(app_id).get("mode") == "local" and agent_client.available():
                emit({"type": "step", "message": "removing the Gateway route"})
                try:
                    agent_client.call("gateway.route.delete", {"id": app_id}, label="Delete gateway route")
                except Exception as exc:  # no route (never saved) is fine
                    emit({"type": "log", "line": f"route not removed: {exc}"})
            return state

        self._tracked(app_id, "components", "Changing components", work, None)

    @Slot(str, str, str, bool)
    def setAccess(self, app_id: str, mode: str, hostname: str, https: bool = True) -> None:
        """Change who can reach an installed application: local only (the route is removed) or a
        Gateway route for the private network or the internet (proposed, pending approval)."""

        def work(emit):
            emit({"type": "step", "message": "checking the access"})
            route = lifecycle.set_exposure(app_id, mode, hostname, https=https)
            if route:
                emit({"type": "step", "message": f"proposing the Gateway route {route['hostname']}"})
                _save_route(route, emit)
                return f"route {route['hostname']} proposed: approve it in Gateway"
            emit({"type": "step", "message": "removing the Gateway route"})
            try:
                agent_client.call("gateway.route.delete", {"id": app_id}, label="Delete gateway route")
            except Exception as exc:  # no route (never published) is fine
                if "no route" not in str(exc):
                    raise
            return "this computer only"

        self._tracked(app_id, "access", "Changing access", work, None)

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

    def _tracked(self, app_id: str, label: str, title: str, fn, finished: str | None) -> None:
        """Run *fn(emit)* with its progress in ``op``: {app, verb, title, running, step, percent,
        detail, log, ok, started, ended}. *finished* None: the result is the actual Docker state."""
        if (self._data.get("op") or {}).get("running"):
            self.toast.emit("info", "Another operation is still running")
            return
        lines: list[str] = []
        now = time.time()
        self.set(
            op={
                "app": app_id,
                "verb": label,
                "title": title,
                "running": True,
                "step": TITLES.get(label, title).lower(),
                "percent": -1,
                "log": "",
                "started": now,
            }
        )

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

        def done(result) -> None:
            state = getattr(result, "status", None) if finished is None else None
            step = finished or (state or (result if isinstance(result, str) else "done"))
            if label == "backup" and isinstance(result, str):
                step, lines[:] = "saved", [*lines, f"==> backup written to {result}"]
            self.set(
                op={
                    **(self._data.get("op") or {}),
                    "running": False,
                    "ok": True,
                    "step": step,
                    "percent": 100,
                    "ended": time.time(),
                    "log": "\n".join(lines),
                }
            )
            self.toast.emit("success", f"{app_id}: {TITLES.get(label, label).lower()} finished ({step})")
            self._polling = False
            self.refresh()
            self.select(app_id)

        def failed(message: str, hint: str) -> None:
            current = dict(self._data.get("op") or {})
            lines.append(f"FAILED: {message}" + (f"\n{hint}" if hint else ""))
            self.set(
                op={
                    **current,
                    "running": False,
                    "ok": False,
                    "step": "failed",
                    "error": message,
                    "hint": hint,
                    "ended": time.time(),
                    "log": "\n".join(lines),
                }
            )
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
        """Start, stop or restart; done once Docker reports the containers running or stopped."""
        if verb not in lifecycle.PHASES:
            return
        self._tracked(app_id, verb, TITLES[verb], lambda emit: lifecycle.action(app_id, verb, on_event=emit), None)

    @Slot(str, "QVariantMap", list)
    def configure(self, app_id: str, values: dict, reset: list) -> None:
        """Save changed settings into the app's .env and recreate its containers."""
        changes = {str(k): str(v) for k, v in values.items()}
        keys = sorted(set(changes) | {str(k) for k in reset})

        def work() -> str:
            before = registry.get(app_id).gateway
            lifecycle.configure(app_id, changes, [str(k) for k in reset])
            after = registry.get(app_id).gateway
            access = lifecycle.exposure(app_id)
            if (
                before
                and after
                and before.backend_port != after.backend_port
                and access.get("mode", "local") != "local"
            ):
                # the Gateway route still points at the old port: propose it again (pending approval)
                route = lifecycle.set_exposure(
                    app_id, access["mode"], access.get("hostname", ""), https=access["https"]
                )
                if route:
                    _save_route(route, lambda event: None)
                    return f"{app_id}: settings saved; approve the updated route in Gateway"
            return f"{app_id}: settings saved"

        self.run(
            work,
            lambda message: (self.toast.emit("success", message), self.refresh(), self.select(app_id)),
            record=("apps.configure", f"{app_id}: {', '.join(keys)}"),  # names only, never values
            notify_category="applications",
            label=f"configure {app_id}",
        )

    @Slot(str)
    def update(self, app_id: str) -> None:
        """Pulling → recreating → checking, then the actual state."""
        self._tracked(app_id, "update", TITLES["update"], lambda emit: lifecycle.update(app_id, on_event=emit), None)

    @Slot(str, bool)
    def uninstall(self, app_id: str, delete_data: bool) -> None:
        self.stopLogs()
        self._tracked(
            app_id,
            "uninstall",
            TITLES["uninstall"],
            lambda emit: lifecycle.uninstall(app_id, delete_data, on_event=emit),
            "removed" + (" with its data" if delete_data else " (data kept)"),
        )

    @Slot(str)
    def logs(self, app_id: str) -> None:
        self.run(lambda: lifecycle.logs(app_id, 300), lambda t: self.set(logs=t))

    @Slot(str)
    def followLogs(self, app_id: str) -> None:
        """Stream the containers' logs live (redacted; last 2000 lines kept) until stopLogs()."""
        self.stopLogs()
        self._live = []
        self.set(following=app_id, live="", live_for=app_id)

        def work(emit, cancel):
            lifecycle.follow_logs(app_id, lambda line: emit(line), cancel, tail=200)

        def line(text) -> None:
            self._live.append(str(text))
            del self._live[:-LOG_LINES]
            self._live_dirty = True

        def ended(_result=None) -> None:
            self._flush_live()
            self._flush.stop()
            if self._data.get("following") == app_id:
                self.set(following="")

        def failed(message: str, hint: str) -> None:
            self._live.append(f"[logs ended: {message}]")
            ended()

        self._flush.start()
        self._follow_job = self.tasks.submit(work, ended, failed, line)

    @Slot()
    def stopLogs(self) -> None:
        if self._follow_job is not None:
            self.tasks.cancel(self._follow_job)
            self._follow_job = None
        if self._data.get("following"):
            self.set(following="")

    def _flush_live(self) -> None:
        if self._live_dirty:
            self._live_dirty = False
            self.set(live="\n".join(self._live))

    @Slot(str)
    def backup(self, app_id: str) -> None:
        dest = Path.home() / "NexusOS-Backups"
        self._tracked(
            app_id, "backup", TITLES["backup"], lambda emit: str(lifecycle.backup(app_id, dest, on_event=emit)), "saved"
        )
