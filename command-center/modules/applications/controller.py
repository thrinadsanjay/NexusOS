"""Nexus Applications: registry catalogue and Docker Compose lifecycle (nothing auto-installed)."""

from __future__ import annotations

import time
from pathlib import Path

from nexus_center.base import ModuleController
from nexus_core import agent_client
from nexus_core.apps import custom, health, lifecycle, overview, readme, registry
from nexus_core.errors import NexusError
from PySide6.QtCore import QMimeData, QTimer, QUrl, Slot
from PySide6.QtGui import QGuiApplication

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
    "confinement": "Changing confinement",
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


# Add dialog state. rev changes when the draft is replaced (analysis, a fix, an edit opened):
# the form then reloads it; background checks of the form's own edits leave rev alone.
_ADD_EMPTY = {
    "draft": None,
    "check": None,
    "files": {},
    "busy": "",
    "error": "",
    "git": None,
    "saved": "",
    "open": 0,
    "rev": 0,
}


def _file_kind(name: str, text: str) -> tuple[str, int]:
    """("compose", services) or ("env", 0) for a file the user chose."""
    if name.lower().endswith((".yml", ".yaml")):
        try:
            return "compose", len(custom.parse_compose(text)["services"])
        except Exception:
            return "invalid", 0
    return "env", 0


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
            add=_ADD_EMPTY,
        )
        self._git: dict = {}
        self._add_seq = 0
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
                "confinement": lifecycle.confinement_state(app_id),
            }

        self.run(load, lambda d: (self.set(**d), self._load_readme(app_id)))

    def _load_readme(self, app_id: str) -> None:
        """README and web links of the selected application; a slow network never delays the page."""
        current = self._data.get("readme") or {}
        if current.get("for") == app_id and current.get("text"):
            return
        self.set(readme={"for": app_id, "loading": True, "text": "", "links": {}})

        def load() -> dict:
            app = registry.get(app_id)
            installed = app_id in lifecycle.installed_ids()
            info = readme.read(app, lifecycle.app_dir(app_id) if installed else None)
            return {"for": app_id, "loading": False, "links": readme.links(app), **info}

        def done(result: dict) -> None:
            if (self._data.get("readme") or {}).get("for") == app_id:
                self.set(readme=result)

        def failed(message: str, hint: str) -> None:
            if (self._data.get("readme") or {}).get("for") == app_id:
                self.set(readme={"for": app_id, "loading": False, "text": "", "links": {}})

        self.tasks.submit(load, done, failed)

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

    @Slot(str, list, str, str, list, bool, "QVariantMap", bool)
    def installWithAccess(
        self,
        app_id: str,
        models: list,
        mode: str,
        hostname: str,
        components: list,
        https: bool = True,
        values: dict | None = None,
        relax_confinement: bool = False,
    ) -> None:
        """Install with the edited ports and variables (*values*), then record the chosen access
        and propose its Gateway route (pending approval). The access is validated before
        anything is installed. *relax_confinement*: the user turned AppArmor/SELinux off."""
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
            state = lifecycle.install(
                app_id, config, on_event=emit, models=names, components=chosen, relax_confinement=relax_confinement
            )
            route = lifecycle.set_exposure(app_id, mode, hostname, https=https)
            if route:
                emit({"type": "step", "message": f"proposing the Gateway route {route['hostname']}"})
                _save_route(route, emit)
            return state

        self._tracked(app_id, "install", "Installing", work, None)

    @Slot(str, bool)
    def setConfinement(self, app_id: str, relax: bool) -> None:
        """Turn AppArmor/SELinux confinement off or back on for an installed application."""
        self._tracked(
            app_id,
            "confinement",
            "Changing confinement",
            lambda emit: lifecycle.set_confinement(app_id, relax, on_event=emit),
            None,
        )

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

    # ------------------------------------------------------------ Add / edit an application
    def _add(self, **values) -> None:
        self.set(add={**(self._data.get("add") or _ADD_EMPTY), **values})

    @Slot()
    def addReset(self) -> None:
        self._git = {}
        self.set(add={**_ADD_EMPTY, "open": (self._data.get("add") or {}).get("open", 0)})

    @Slot(list, result="QVariantList")
    def readFiles(self, urls: list) -> list:
        """The files the user dropped or chose: name, text, kind (compose/env/invalid), services."""
        out = []
        for url in urls:
            path = Path(QUrl(str(url)).toLocalFile() or str(url))
            try:
                if path.stat().st_size > custom.MAX_FILE:
                    raise ValueError("larger than 512 KB")
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                out.append({"name": path.name, "text": "", "kind": "invalid", "services": 0, "error": str(exc)})
                continue
            kind, services = _file_kind(path.name, text)
            out.append(
                {"name": path.name, "text": text, "kind": kind, "services": services, "size": len(text), "error": ""}
            )
        return out

    def _rev(self) -> int:
        return (self._data.get("add") or {}).get("rev", 0) + 1

    def _analyzed(self, draft: dict) -> None:
        result = custom.preview(draft)
        self._add(
            draft=draft, check=result["check"], files=result["files"], busy="", error="", saved="", rev=self._rev()
        )

    @Slot(str, "QVariantMap", str, "QVariantMap")
    def analyze(self, compose_text: str, env_files: dict, hint: str, source: dict) -> None:
        self._add(busy="analyze", error="")

        def work() -> dict:
            draft = custom.analyze(
                compose_text,
                {str(k): str(v) for k, v in (env_files or {}).items()},
                hint,
                dict(source or {}),
                custom.taken_ids(),
            )
            return {"draft": draft, **custom.preview(draft)}

        def done(r: dict) -> None:
            self._add(draft=r["draft"], check=r["check"], files=r["files"], busy="", saved="", rev=self._rev())

        self.tasks.submit(work, done, lambda m, h: self._add(busy="", error=m))

    @Slot(str, str)
    def gitScan(self, url: str, ref: str) -> None:
        self._add(busy="git", error="", git=None)

        def done(r: dict) -> None:
            self._git = {"url": url.strip(), "ref": ref.strip(), **r}
            files = [{k: f[k] for k in ("path", "kind", "services")} for f in r["files"]]
            self._add(busy="", git={"commit": r["commit"], "files": files})

        self.tasks.submit(lambda: custom.git_files(url, ref), done, lambda m, h: self._add(busy="", error=m))

    @Slot(str, list)
    def analyzeGit(self, compose_path: str, env_paths: list) -> None:
        texts = {f["path"]: f["text"] for f in self._git.get("files", [])}
        if compose_path not in texts:
            self._add(error="choose a Compose file")
            return
        source = {
            "kind": "git",
            "repo": self._git["url"],
            "ref": self._git["ref"] or "default branch",
            "commit": self._git["commit"],
            "path": compose_path,
        }
        envs = {Path(p).name: texts[p] for p in env_paths if p in texts}
        hint = self._git["url"].rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")
        self.analyze(texts[compose_path], envs, hint, source)

    @Slot("QVariantMap")
    def updateDraft(self, draft: dict) -> None:
        """The form changed: check it again (the latest change wins)."""
        self._add_seq += 1
        seq = self._add_seq
        draft = _plain(draft)

        def done(r: dict) -> None:
            if seq == self._add_seq:
                self._add(draft=r["draft"], check=r["check"], files=r["files"])

        def work() -> dict:
            result = custom.preview(draft)
            return {"draft": draft, **result}

        self.tasks.submit(work, done, lambda m, h: self._add(error=m))

    @Slot(str, str, "QVariantMap")
    def fixIssue(self, issue_id: str, action: str, draft: dict) -> None:
        """A one-click fix of a problem, applied to the form as it is now."""
        draft = _plain(draft)
        self._add(busy="pin" if action == "pin" else "fix", error="")
        if action == "pin":
            service = issue_id.split(":", 1)[1]
            work = lambda: custom.pin(draft, service)  # noqa: E731
        else:
            work = lambda: custom.apply_action(draft, issue_id, action)  # noqa: E731
        self.tasks.submit(
            work,
            lambda d: self._analyzed(d),
            lambda m, h: self._add(busy="", error=f"{m}{': ' + h if h else ''}"),
        )

    @Slot("QVariantMap")
    def saveDraft(self, draft: dict) -> None:
        draft = _plain(draft)
        if not draft:
            return
        self._add(busy="save", error="")
        installed = draft.get("edits") in lifecycle.installed_ids()

        def done(app_id: str) -> None:
            self._add(busy="", saved=app_id)
            self.toast.emit("info", f"{draft['name']} saved")
            self.refresh()
            self.select(app_id)
            if installed:  # recreate with the new definition (data kept)
                self.update(app_id)

        def failed(message: str, hint: str) -> None:
            self._add(busy="", error=message + (f": {hint}" if hint else ""))

        self.tasks.submit(lambda: custom.save(draft), done, failed)

    @Slot(str)
    def editApp(self, app_id: str) -> None:
        """Open the form with an application's definition."""
        self._git = {}
        nonce = (self._data.get("add") or {}).get("open", 0) + 1

        def work() -> dict:
            draft = custom.load_draft(registry.get(app_id, deployed=False))
            return {"draft": draft, **custom.preview(draft)}

        def done(r: dict) -> None:
            self.set(add={**_ADD_EMPTY, **r, "open": nonce, "rev": self._rev()})

        self.tasks.submit(work, done, lambda m, h: self.toast.emit("error", m))

    @Slot(str, result=str)
    def filesDir(self, app_id: str) -> str:
        try:
            return str(registry.files_dir(registry.get(app_id, deployed=False)))
        except Exception:
            return ""

    @Slot(str, str)
    def setScope(self, app_id: str, scope: str) -> None:
        """Share an added application with every user, or keep it for this user only."""

        def work() -> str:
            draft = custom.load_draft(registry.get(app_id, deployed=False))
            draft["scope"] = "system" if scope == "system" else "user"
            return custom.save(draft)

        self.run(work, lambda _id: (self.refresh(), self.select(app_id)))

    @Slot(str)
    def removeAdded(self, app_id: str) -> None:
        """Remove an added application from the list, or undo the edits of a built-in one."""

        def done(_=None) -> None:
            self.refresh()
            try:
                registry.get(app_id)
                self.select(app_id)  # a built-in application again
            except Exception:
                self.deselect()

        self.run(lambda: custom.remove(app_id), done)

    # ---------------------------------------------------------------- sign-in details
    @Slot(str, result="QVariant")
    def signIn(self, app_id: str) -> dict:
        """The application's sign-in details, read now from its .env (for Show; not kept)."""
        try:
            return lifecycle.signin(app_id) or {}
        except (NexusError, OSError) as exc:
            return {"error": str(exc)}

    @Slot(str, str)
    def copySignIn(self, app_id: str, field: str) -> None:
        """Copy "username", "password" or "extra:N" to the clipboard. Passwords carry KDE's
        password-manager hint, so the clipboard history (Klipper) does not keep them."""
        details = self.signIn(app_id)
        if not details or details.get("error"):
            self.toast.emit("error", details.get("error") or "No sign-in details for this application")
            return
        if field == "username":
            value, label = details["username"], "Username"
        elif field == "password":
            value, label = details["password"], "Password"
        elif field.startswith("extra:") and field[6:].isdigit() and int(field[6:]) < len(details["extra"]):
            extra = details["extra"][int(field[6:])]
            value, label = extra["value"], extra["label"]
        else:
            return
        if not value:
            self.toast.emit("error", f"{label} is not set in the app's settings")
            return
        mime = QMimeData()
        mime.setText(value)
        if field != "username":
            mime.setData("x-kde-passwordManagerHint", b"secret")
        QGuiApplication.clipboard().setMimeData(mime)
        self.toast.emit("success", f"{label} copied")


def _plain(value):
    """QML's JS objects as plain Python values (QJSValue maps and lists)."""
    if hasattr(value, "toVariant"):
        value = value.toVariant()
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value
