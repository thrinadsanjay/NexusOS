"""Containers: Docker Engine (local socket) and Compose. Stats are fetched on demand only."""

from __future__ import annotations

import json
import os
from pathlib import Path

from nexus_center.base import ModuleController
from nexus_core import compose, compose_editor, terminal
from nexus_core import docker as engine
from nexus_core.errors import NexusError
from PySide6.QtCore import Slot


class Controller(ModuleController):
    poll_interval_ms = 10_000  # container list only, while visible

    def __init__(self, tasks, app=None) -> None:
        super().__init__(tasks, app)
        self.set(
            available=None,
            containers=[],
            images=[],
            volumes=[],
            networks=[],
            projects=[],
            logs="",
            inspect="",
            stats=None,
            note=engine.DOCKER_SECURITY_NOTE,
            pull=None,
            composeCheck="",
            editor=None,
        )

    def _client(self) -> engine.DockerClient:
        return engine.DockerClient()

    @Slot()
    def refresh(self) -> None:
        def load() -> dict:
            status = engine.docker_status(include_containers=False)
            if not status.reachable:
                return {"available": False, "status": status}
            with self._client() as c:
                return {
                    "available": True,
                    "status": status,
                    "containers": c.containers(),
                    "projects": c.compose_projects(),
                }

        self.run(load, lambda d: self.set(**d))

    @Slot(str)
    def loadTab(self, tab: str) -> None:
        def load() -> dict:
            with self._client() as c:
                if tab == "images":
                    return {"images": c.images()}
                if tab == "volumes":
                    return {"volumes": c.volumes()}
                if tab == "networks":
                    return {"networks": c.networks()}
                return {"diskUsage": c.disk_usage()}

        self.run(load, lambda d: self.set(**d))

    @Slot(str, str)
    def containerAction(self, ident: str, action: str) -> None:
        def act() -> None:
            with self._client() as c:
                if action == "remove":
                    c.remove_container(ident, force=True)
                else:
                    c.container_action(ident, action)

        self.run(
            act,
            lambda _: self.refresh(),
            record=(f"container.{action}", ident),
            notify_category="containers",
            label=f"{action} {ident}",
        )

    @Slot(str)
    def logs(self, ident: str) -> None:
        self.run(lambda: self._client().logs(ident, 500), lambda t: self.set(logs=t))

    @Slot(str)
    def inspect(self, ident: str) -> None:
        self.run(lambda: json.dumps(self._client().inspect_container(ident), indent=2), lambda t: self.set(inspect=t))

    @Slot(str)
    def environment(self, ident: str) -> None:
        self.run(lambda: {"id": ident, "vars": self._client().container_env(ident)}, lambda e: self.set(env=e))

    @Slot(str)
    def stats(self, ident: str) -> None:
        self.run(lambda: {"id": ident, **self._client().stats(ident)}, lambda s: self.set(stats=s))

    @Slot(str)
    def openShell(self, ident: str) -> None:
        tab = terminal.TerminalTab(
            title=f"docker {ident}",
            command=["docker", "exec", "-it", ident, "sh", "-c", "command -v bash >/dev/null && exec bash || exec sh"],
        )
        self.run(lambda: terminal.open_terminal(tab), lambda _: None, record=("container.shell", ident))

    @Slot(str)
    def pullImage(self, ref: str) -> None:
        def work(emit, cancel):
            with self._client() as c:
                for event in c.pull(ref):
                    if cancel.is_set():
                        break
                    emit(event)

        self.set(pull={"ref": ref, "status": "starting"})
        self.run(
            work,
            lambda _: (self.set(pull=None), self.loadTab("images")),
            progress=lambda e: self.set(
                pull={"ref": ref, "status": e.get("status", ""), "progress": e.get("progress", "")}
            ),
            record=("image.pull", ref),
        )

    @Slot(str, bool)
    def removeImage(self, ident: str, force: bool) -> None:
        self.run(
            lambda: self._client().remove_image(ident, force),
            lambda _: self.loadTab("images"),
            record=("image.remove", ident),
        )

    @Slot(str, str, str)
    def tagImage(self, ident: str, repo: str, tag: str) -> None:
        self.run(lambda: self._client().tag_image(ident, repo, tag), lambda _: self.loadTab("images"))

    @Slot(str)
    def searchImages(self, term: str) -> None:
        self.run(lambda: self._client().search(term), lambda r: self.set(searchResults=r))

    @Slot(str)
    def createVolume(self, name: str) -> None:
        self.run(lambda: self._client().create_volume(name), lambda _: self.loadTab("volumes"))

    @Slot(str)
    def removeVolume(self, name: str) -> None:
        self.run(
            lambda: self._client().remove_volume(name),
            lambda _: self.loadTab("volumes"),
            record=("volume.remove", name),
        )

    @Slot()
    def pruneVolumes(self) -> None:
        self.run(
            lambda: self._client().prune_volumes(), lambda _: self.loadTab("volumes"), record=("volume.prune", "*")
        )

    @Slot(str)
    def createNetwork(self, name: str) -> None:
        self.run(lambda: self._client().create_network(name), lambda _: self.loadTab("networks"))

    @Slot(str)
    def removeNetwork(self, name: str) -> None:
        self.run(lambda: self._client().remove_network(name), lambda _: self.loadTab("networks"))

    @Slot(str, str, bool)
    def networkConnect(self, network: str, container: str, connect: bool) -> None:
        self.run(
            lambda: (self._client().connect if connect else self._client().disconnect)(network, container),
            lambda _: self.loadTab("networks"),
        )

    @Slot()
    def pruneNetworks(self) -> None:
        self.run(lambda: self._client().prune_networks(), lambda _: self.loadTab("networks"))

    # ------------------------------------------------------------ compose
    def _project_files(self, project: dict) -> list[Path]:
        return [Path(f) for f in (project.get("config_files") or "").split(",") if f]

    @Slot(str, str)
    def composeAction(self, name: str, action: str) -> None:
        project = next((p for p in self._data.get("projects", []) if p["name"] == name), None)
        if not project:
            return
        self.run(
            lambda: compose.run_action(name, self._project_files(project), action),
            lambda _: self.refresh(),
            record=(f"compose.{action}", name),
            notify_category="containers",
            label=f"compose {action} {name}",
        )

    @Slot(str)
    def composeLogs(self, name: str) -> None:
        project = next((p for p in self._data.get("projects", []) if p["name"] == name), None)
        if project:
            self.run(lambda: compose.logs(name, self._project_files(project)), lambda t: self.set(logs=t))

    @Slot(str, str)
    def composeValidate(self, name: str, file_url: str) -> None:
        path = Path(file_url.replace("file://", ""))
        self.run(
            lambda: compose.validate(name or path.parent.name.lower(), [path]),
            lambda r: self.set(composeCheck=("valid" if r[0] else "invalid: " + r[1])),
        )

    @Slot(str, str)
    def composeDeploy(self, name: str, file_url: str) -> None:
        path = Path(file_url.replace("file://", ""))
        self.run(
            lambda: compose.run_action(name, [path], "up"),
            lambda _: self.refresh(),
            record=("compose.deploy", f"{name} ({path})"),
            notify_category="containers",
            label=f"deploy {name}",
        )

    # ------------------------------------------------------------ compose editor
    # editor: {project, target, files, app_id, app_name, loopback_only, exists, original, text,
    #          model, problems, warnings, preview, backups}. Secret values never reach `model`
    #          and are masked in `preview.diff`; activity records name the project only.
    def _editor(self) -> dict:
        return dict(self._data.get("editor") or {})

    def _located(self) -> dict:
        e = self._editor()
        return compose_editor.locate(e["project"], ",".join(e.get("files") or []))

    @Slot(str)
    def openEditor(self, project: str) -> None:
        """Load a project's Compose file (a Nexus Application: its override file) into the editor."""
        proj = next((p for p in self._data.get("projects", []) if p["name"] == project), None)

        def load() -> dict:
            where = compose_editor.locate(project, (proj or {}).get("config_files"))
            target: Path = where["target"]
            exists = target.is_file()
            text = compose_editor.read_text(target) if exists else where["template"]
            problems, warnings = compose_editor.check(text, loopback_only=where["loopback_only"])
            return {
                "project": project,
                "target": str(target),
                "files": [str(f) for f in where["files"]],
                "app_id": where["app_id"],
                "app_name": where["app_name"],
                "loopback_only": where["loopback_only"],
                "exists": exists,
                "original": text if exists else "",
                "text": text,
                "model": compose_editor.model(text),
                "problems": problems,
                "warnings": warnings,
                "preview": None,
                "backups": compose_editor.backups(project),
                "writable": os.access(target if exists else target.parent, os.W_OK),
            }

        self.run(load, lambda e: self.set(editor=e))

    @Slot()
    def closeEditor(self) -> None:
        self.set(editor=None)

    def _update_text(self, text: str, model: dict | None = None) -> None:
        e = self._editor()
        e["text"] = text
        e["preview"] = None
        try:
            e["model"] = model if model is not None else compose_editor.model(text)
            e["problems"], e["warnings"] = compose_editor.check(text, loopback_only=e.get("loopback_only", False))
            e["parse_error"] = ""
        except NexusError as exc:
            e["parse_error"] = f"{exc}" + (f": {exc.hint}" if exc.hint else "")
        self.set(editor=e)

    @Slot(str)
    def editorSetText(self, text: str) -> None:
        """The YAML tab changed the text: refresh the form and the checks."""
        self._update_text(text)

    @Slot(str)
    def editorApplyForm(self, form_json: str) -> None:
        """The form changed: write its values into the YAML (only the fields it edits)."""
        e = self._editor()
        try:
            form = json.loads(form_json)
            text = compose_editor.apply_model(e.get("text", ""), form, override=bool(e.get("app_id")))
        except (ValueError, NexusError) as exc:
            hint = getattr(exc, "hint", "") or ""
            self.toast.emit("error", f"{exc}" + (f": {hint}" if hint else ""))
            return
        self._update_text(text, compose_editor.model(text))

    @Slot()
    def editorPreview(self) -> None:
        """Validate with docker compose and show the diff (secrets masked) before applying."""
        e = self._editor()
        if not e:
            return

        def work() -> dict:
            text = e["text"]
            problems, warnings = compose_editor.check(text, loopback_only=e.get("loopback_only", False))
            error = ""
            if not problems:
                env = None
                if e.get("app_id"):
                    from nexus_core.apps import lifecycle

                    env = lifecycle.app_dir(e["app_id"]) / ".env"
                error = compose_editor.validate(
                    e["project"], [Path(f) for f in e["files"]], Path(e["target"]), text, env
                )
            removed = compose_editor.removed_volumes(e.get("original", ""), text)
            return {
                "valid": not problems and not error,
                "problems": problems + ([error] if error else []),
                "warnings": warnings
                + [
                    f"volume {v} is no longer in the file; its data stays in Docker (never deleted here)"
                    for v in removed
                ],
                "diff": compose_editor.diff(e.get("original", ""), text, Path(e["target"]).name),
                "changed": text != e.get("original", ""),
            }

        def done(preview: dict) -> None:
            current = self._editor()
            current["preview"] = preview
            self.set(editor=current)

        self.run(work, done)

    @Slot(bool)
    def editorApply(self, recreate: bool) -> None:
        """Back up the file, write the new text and (optionally) run ``docker compose up -d``."""
        e = self._editor()
        preview = e.get("preview") or {}
        if not preview.get("valid"):
            self.toast.emit("error", "Preview the changes first; they must be valid")
            return
        project, target, text = e["project"], Path(e["target"]), e["text"]

        def work(emit, cancel):
            emit({"type": "log", "line": "==> backing up " + target.name})
            saved = compose_editor.backup(project, target)
            if saved:
                emit({"type": "log", "line": f"    saved as {saved}"})
            emit({"type": "log", "line": "==> writing " + str(target)})
            compose_editor.write(target, text)
            if not recreate:
                return "saved"
            if e.get("app_id"):
                from nexus_core.apps import lifecycle

                lifecycle.redeploy(
                    e["app_id"],
                    on_event=lambda ev: emit(
                        {"type": "log", "line": ev.get("line") or ("==> " + ev.get("message", ""))}
                    ),
                )
            else:
                emit({"type": "log", "line": "==> docker compose up -d"})
                compose.run_action(
                    project,
                    [Path(f) for f in e["files"]],
                    "up",
                    on_line=lambda line: emit({"type": "log", "line": line}),
                )
            return "applied"

        lines: list[str] = []

        def progress(event) -> None:
            lines.append(str(event.get("line", "")))
            current = self._editor()
            current["applying"] = {"running": True, "log": "\n".join(lines[-300:])}
            self.set(editor=current)

        def done(result) -> None:
            current = self._editor()
            current.update(
                original=current.get("text", ""),
                exists=True,
                preview=None,
                backups=compose_editor.backups(project),
                applying={"running": False, "ok": True, "result": result, "log": "\n".join(lines[-300:])},
            )
            self.set(editor=current)
            self.toast.emit("success", f"{project}: Compose file {result}")
            self.refresh()

        def failed(message: str, hint: str) -> None:
            current = self._editor()
            lines.append(f"FAILED: {message}" + (f"\n{hint}" if hint else ""))
            current["applying"] = {"running": False, "ok": False, "log": "\n".join(lines[-300:])}
            self.set(editor=current)

        self.run(
            work,
            done,
            progress=progress,
            on_error=failed,
            record=("compose.edit", f"{project} ({target.name})"),
            notify_category="containers",
            label=f"apply compose {project}",
        )

    @Slot(str)
    def editorLoadBackup(self, path: str) -> None:
        """Put a backup's text into the editor (preview and apply it to restore)."""
        e = self._editor()
        allowed = {b["path"] for b in compose_editor.backups(e.get("project", ""))}
        if path not in allowed:
            return
        self._update_text(Path(path).read_text(encoding="utf-8"))

    @Slot()
    def editorRevert(self) -> None:
        e = self._editor()
        self._update_text(e.get("original") or e.get("text", ""))
