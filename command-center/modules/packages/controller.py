"""Software Center: the Nexus Software app catalogue (embedded), plus APT/dpkg packages,
updates, history and repositories through nexus_core.packages (queries) and the agent (changes)."""

from __future__ import annotations

import json
import logging

from nexus_center.base import ModuleController
from nexus_core import activity, agent_client, notifications, packages
from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtQml import qmlEngine

log = logging.getLogger(__name__)


def _software_backend(toast):
    """Nexus Software's controller, registered for QML; None when nexus-software is missing."""
    try:
        from nexus_software import service
        from nexus_software.app import qml_dir
    except ImportError:
        return None, ""
    if not service.registered():  # the Command Center registers it at startup (nexus_center.app)
        return None, ""
    try:
        backend = service.backend()
    except Exception:  # a broken catalogue must not take the APT tabs down with it
        log.exception("Nexus Software could not start")
        return None, ""
    backend.toast.connect(toast)
    return backend, str(qml_dir())


def _updates_backend(toast):
    """Nexus Updates' controller, registered for QML; None when nexus-updates is missing."""
    try:
        from nexus_updates import service
        from nexus_updates.app import qml_dir
    except ImportError:
        return None, ""
    if not service.registered():
        return None, ""
    try:
        backend = service.backend()
    except Exception:  # never let it take the package tabs down
        log.exception("Nexus Updates could not start")
        return None, ""
    backend.toast.connect(toast)
    return backend, str(qml_dir())


class Controller(ModuleController):
    def __init__(self, tasks, app=None) -> None:
        super().__init__(tasks, app)
        self._session = None  # AgentSession or privilege.SudoSession while an operation runs
        self.set(
            results=[],
            details=None,
            rdeps=[],
            installed=[],
            updates=None,
            history=[],
            repos=[],
            sections=[],
            plan=None,
            op={"running": False, "percent": 0, "phase": "", "log": ""},
            agent=agent_client.available(),
        )
        self._software, self._software_qml = _software_backend(self.toast)
        self.set(software=bool(self._software))
        self._updates, self._updates_qml = _updates_backend(self.toast)
        self.set(nexusUpdates=bool(self._updates))

    @Slot(QObject, result=str)
    def attachSoftware(self, item: QObject) -> str:
        """Prepare the page's QML engine for Nexus Software (import path, theme icons) and
        return the URL of its view, or "" when it is not installed."""
        if not self._software:
            return ""
        engine = qmlEngine(item)
        if engine is None:
            return ""
        from nexus_software.service import add_theme_icons

        if self._software_qml not in engine.importPathList():
            engine.addImportPath(self._software_qml)
        add_theme_icons(engine)
        return QUrl.fromLocalFile(self._software_qml + "/SoftwareView.qml").toString()

    @Slot(QObject, result=str)
    def attachUpdates(self, item: QObject) -> str:
        """Like attachSoftware, for Nexus Updates (which uses Nexus Software's controls)."""
        if not self._updates or not self._software:
            return ""
        engine = qmlEngine(item)
        if engine is None:
            return ""
        for path in (self._software_qml, self._updates_qml):
            if path not in engine.importPathList():
                engine.addImportPath(path)
        return QUrl.fromLocalFile(self._updates_qml + "/UpdatesView.qml").toString()

    @Slot()
    def refresh(self) -> None:
        self.run(packages.lock_status, lambda lock: self.set(lock=lock, agent=agent_client.available()))

    # ------------------------------------------------------------ browse/search
    @Slot(str)
    def search(self, term: str) -> None:
        self.run(lambda: packages.search(term, limit=150), lambda r: self.set(results=r))

    @Slot(str)
    def browse(self, section: str) -> None:
        self.run(lambda: packages.search("", limit=300, section=section), lambda r: self.set(results=r))

    @Slot()
    def loadSections(self) -> None:
        self.run(packages.sections, lambda s: self.set(sections=[{"name": n, "count": c} for n, c in s]))

    @Slot(str)
    def select(self, name: str) -> None:
        def load() -> dict:
            return {"details": packages.details(name), "rdeps": packages.reverse_dependencies(name)}

        self.run(load, lambda d: self.set(**d))

    @Slot(bool)
    def loadInstalled(self, apps_only: bool) -> None:
        self.run(
            packages.installed_applications if apps_only else packages.installed_packages,
            lambda r: self.set(installed=r),
        )

    @Slot()
    def loadUpdates(self) -> None:
        self.run(lambda: packages.plan("upgrade"), lambda p: self.set(updates=p))

    @Slot()
    def loadHistory(self) -> None:
        self.run(lambda: packages.history(200), lambda h: self.set(history=h))

    @Slot()
    def loadRepos(self) -> None:
        self.run(packages.repositories, lambda r: self.set(repos=r))

    # ------------------------------------------------------------ operations
    @Slot(str, str)
    def plan(self, operation: str, names_json: str) -> None:
        """Simulate first; the page shows the exact changes and command before anything runs."""
        names = json.loads(names_json or "[]")
        self.run(lambda: packages.plan(operation, names), lambda p: self.set(plan=p))

    @Slot()
    def execute(self) -> None:
        plan = self._data.get("plan")
        if not plan:
            return
        op, names = plan["operation"], plan["requested"]
        expected = [f"{c['action']}:{c['name']}" for c in plan["changes"]]
        self.set(op={"running": True, "percent": 0, "phase": "starting", "log": ""}, plan=None)
        lines: list[str] = []

        def work(emit, cancel) -> dict:
            label = f"{op.title()} {' '.join(names)}".strip() if names else "Refresh package lists"
            session = agent_client.open_session(
                f"apt.{op}",
                {"packages": names, "expected": expected} if op != "update" else {"packages": []},
                label=label,
            )
            self._session = session
            for event in session.events():
                if event.get("type") == "result":
                    return event.get("data") or {}
                emit(event)
            return {}

        def progress(event: dict) -> None:
            if event.get("type") == "log":
                lines.append(event["line"])
                del lines[:-300]  # bounded log in memory
            current = dict(self._data["op"])
            if event.get("type") == "progress":
                current.update(
                    percent=event.get("percent", 0), phase=event.get("phase", ""), message=event.get("message", "")
                )
            current["log"] = "\n".join(lines)
            self.set(op=current)

        def done(result: dict) -> None:
            self._session = None
            cancelled = result.get("cancelled")
            self.set(
                op={
                    **self._data["op"],
                    "running": False,
                    "percent": 100 if not cancelled else self._data["op"]["percent"],
                    "phase": "cancelled" if cancelled else "done",
                }
            )
            activity.record(f"packages.{op}", " ".join(names) or op, "cancelled" if cancelled else "ok")
            notifications.notify(
                f"Package {op} {'cancelled' if cancelled else 'completed'}",
                " ".join(names)[:200],
                severity="info" if cancelled else "success",
                category="packages",
                source="software-center",
            )
            self.toast.emit("success", f"{op} finished")
            self.refresh()

        def failed(message: str, hint: str) -> None:
            self._session = None
            self.set(op={**self._data["op"], "running": False, "phase": "failed"})
            activity.record(f"packages.{op}", " ".join(names) or op, "failed", message)
            notifications.notify(
                f"Package {op} failed",
                message,
                severity="error",
                category="packages",
                source="software-center",
                dedupe_key=f"apt-fail:{op}",
            )

        self.run(work, done, progress=progress, on_error=failed)

    @Slot()
    def cancel(self) -> None:
        if self._session is not None:
            self._session.cancel()

    @Slot()
    def dismissPlan(self) -> None:
        self.set(plan=None)

    @Slot(str, str, str, str, str)
    def addRepository(self, name: str, uri: str, suites: str, components: str, signed_by: str) -> None:
        params = {
            "name": name,
            "uri": uri,
            "suites": suites.split(),
            "components": components.split(),
            "signed_by": signed_by,
        }
        self.run(
            lambda: agent_client.call("apt.repo.add", params, label=f"Add repository {name}"),
            lambda r: (self.toast.emit("success", f"repository added: {r.get('file')}"), self.loadRepos()),
            record=("packages.repo.add", name),
        )

    @Slot(str)
    def removeRepository(self, name: str) -> None:
        self.run(
            lambda: agent_client.call("apt.repo.remove", {"name": name}, label=f"Remove repository {name}"),
            lambda r: (self.toast.emit("success", "repository removed"), self.loadRepos()),
            record=("packages.repo.remove", name),
        )
