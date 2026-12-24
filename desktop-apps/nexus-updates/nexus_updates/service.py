"""The Nexus Updates controller (QML singleton ``Updates`` in ``import NexusUpdates.Backend``).

Flow: check() lists updates from every enabled source → the user ticks rows → review() simulates
the APT part and shows one confirmation with every change → confirm() runs, in order: a system
snapshot (large APT upgrades, when a tool is set up), APT through the admin helper (re-planned
and verified there), Flatpak (per user), snaps (snapd asks polkit), firmware (fwupd asks polkit)
and Nexus Applications. QML passes row keys only; it never builds a command.

Restarting: never automatic. restart() exists for the "Restart now" button and runs only after
the user confirms in the dialog."""

from __future__ import annotations

import contextlib
import logging
import re
import threading
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from nexus_updates import history, settings, sources, system

log = logging.getLogger("nexus-updates")

GROUP_KEYS = ("apt:kernel", "apt:security", "apt:other")  # rows listing packages, not one changelog
KINDS = ("apt", "flatpak", "snap", "fwupd", "nexus")
SOURCE_SETTING = {"flatpak": "flatpak", "snap": "snap", "fwupd": "firmware", "nexus": "nexus_apps"}
REF_RE = re.compile(r"^app/[A-Za-z][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)+/[A-Za-z0-9_]+/[A-Za-z0-9_][A-Za-z0-9_.-]*$")
SNAP_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$")
APP_ID_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{1,40}$")


def _core():
    try:
        from nexus_core import agent_client, packages, privilege

        return packages, agent_client, privilege
    except ImportError:
        return None


def logo_url() -> str:
    from pathlib import Path

    for p in (
        Path("/usr/share/icons/hicolor/scalable/apps/nexus-updates.svg"),
        Path(__file__).resolve().parents[3] / "branding/icons/nexus-updates.svg",
    ):
        if p.exists():
            return p.as_uri()
    return ""


def ago(t: float, now: float | None = None) -> str:
    if not t:
        return "never"
    s = max(0, int((now or time.time()) - t))
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{s // 60} minute{'s' if s // 60 != 1 else ''} ago"
    if s < 86400:
        return f"{s // 3600} hour{'s' if s // 3600 != 1 else ''} ago"
    return f"{s // 86400} day{'s' if s // 86400 != 1 else ''} ago"


class Updates(QObject):
    changed = Signal()
    planChanged = Signal()
    jobChanged = Signal()
    historyChanged = Signal()
    toast = Signal(str, str)
    authRequested = Signal("QVariantMap")
    _call = Signal(object)

    def __init__(self, parent: QObject | None = None, load: bool = True, own_password_prompt: bool = True) -> None:
        super().__init__(parent)
        self._call.connect(lambda fn: fn())
        self._settings = settings.load()
        self._items: list[dict] = []
        self._selected: dict[str, bool] = {}
        self._changelogs: dict[str, str] = {}
        self._problems: list[str] = []
        self._history: list[dict] = []
        self._system: dict = {}
        self._checking = False
        self._checked_at = 0.0
        self._plan: dict = {}
        self._pending: dict = {}  # what confirm() runs; never exposed to QML
        self._job = {"running": False, "title": "", "message": "", "percent": 0, "ok": True, "steps": []}
        self._cancel = threading.Event()
        self._session = None
        self._auth_answer: str | None = None
        self._auth_event = threading.Event()
        core = _core()
        if core and own_password_prompt:
            core[2].set_password_provider(self._ask_password)
        self._tick = QTimer(self, interval=60_000, timeout=self.changed.emit)  # "checked N minutes ago"
        self._tick.start()
        if load:
            self.check()
            self.loadHistory()

    # ------------------------------------------------------------------ threading
    def _bg(
        self, work: Callable[[], Any], done: Callable[[Any], None], fail: Callable[[str], None] | None = None
    ) -> None:
        def run() -> None:
            try:
                result = work()
            except Exception as exc:  # reported to the UI, never raised into Qt
                log.warning("background task failed: %s", exc)
                msg = str(exc) or exc.__class__.__name__
                self._call.emit(lambda: (fail or (lambda m: self.toast.emit("error", m)))(msg))
                return
            self._call.emit(lambda: done(result))

        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------------------------ properties
    def _rows(self) -> list[dict]:
        out = []
        for it in self._items:
            row = dict(it)
            row["selected"] = self._selected.get(it["key"], True)
            row["changelog"] = self._changelogs.get(it["key"], it.get("changelog", ""))
            out.append(row)
        return out

    def _counts(self) -> dict:
        counts = {k: 0 for k in KINDS}
        for it in self._items:
            counts[it["kind"]] += 1
        return counts

    def _summary(self) -> dict:
        chosen = [it for it in self._items if self._selected.get(it["key"], True)]
        security = [it for it in self._items if it["security"]]
        restart = [it for it in chosen if it["restart"]]
        apt_chosen = [it for it in chosen if it["kind"] == "apt"]
        apt_count = sum(len(it["ids"]) for it in apt_chosen)
        kernel = next((it for it in apt_chosen if it["key"] == "apt:kernel"), None)
        tool = self._system.get("snapshotTool", "")
        snapshot = bool(
            tool and self._settings["snapshot"] and (kernel or apt_count > int(self._settings["snapshot_threshold"]))
        )
        size = sum(int(it.get("size") or 0) for it in chosen)
        names = [
            n
            for it in security
            for n in ([p["name"] for p in it["packages"][:4]] if it["key"] == "apt:security" else [it["title"]])
        ]
        return {
            "selected": len(chosen),
            "size": sources.human_size(size),
            "security": sum(len(it["ids"]) if it["key"] == "apt:security" else 1 for it in security),
            "securityText": ", ".join(names[:3]) + (", …" if len(names) > 3 else ""),
            "restart": bool(restart),
            "restartText": (f"Kernel {kernel['new']}" if kernel else restart[0]["title"]) if restart else "",
            "snapshot": snapshot,
            "snapshotText": f"{'Btrfs (Snapper)' if tool == 'snapper' else 'Timeshift'} snapshot before this upgrade",
        }

    checking = Property(bool, lambda self: self._checking, notify=changed)
    items = Property("QVariantList", _rows, notify=changed)
    counts = Property("QVariantMap", _counts, notify=changed)
    summary = Property("QVariantMap", _summary, notify=changed)
    problems = Property("QVariantList", lambda self: self._problems, notify=changed)
    lastChecked = Property(str, lambda self: ago(self._checked_at), notify=changed)
    listsAge = Property(
        str,
        lambda self: (lambda h: "" if h is None else ago(time.time() - h * 3600))(self._system.get("listsAge")),
        notify=changed,
    )
    system = Property("QVariantMap", lambda self: self._system, notify=changed)
    prefs = Property("QVariantMap", lambda self: self._settings, notify=changed)
    history = Property("QVariantList", lambda self: self._history, notify=historyChanged)
    plan = Property("QVariantMap", lambda self: self._plan, notify=planChanged)
    job = Property("QVariantMap", lambda self: self._job, notify=jobChanged)
    logo = Property(str, lambda self: logo_url(), constant=True)

    # ------------------------------------------------------------------ checking
    def _system_state(self) -> dict:
        state = {
            "auto": system.auto_updates(),
            "snapshotTool": system.snapshot_tool(),
            "snapshotViewer": bool(system.snapshot_viewer()),
            "rootFs": system.root_fstype(),
            "offline": system.offline_available(),
            "offlinePrepared": system.offline_prepared(),
            "reboot": system.reboot_required(),
            "listsAge": None,
        }
        with contextlib.suppress(Exception):
            state["listsAge"] = sources.apt_lists_age_hours()
        return state

    @Slot()
    def check(self) -> None:
        if self._checking:
            return
        self._checking = True
        self.changed.emit()
        prefs = dict(self._settings)

        def work() -> tuple[list[dict], list[str], dict]:
            found: list[dict] = []
            problems: list[str] = []
            for kind, fn, label in (
                ("apt", sources.apt_items, "APT"),
                ("flatpak", sources.flatpak_items, "Flatpak"),
                ("snap", sources.snap_items, "Snap"),
                ("fwupd", sources.fwupd_items, "Firmware"),
                ("nexus", sources.nexus_items, "Nexus Applications"),
            ):
                if kind in SOURCE_SETTING and not prefs[SOURCE_SETTING[kind]]:
                    continue
                try:
                    found += fn()
                except Exception as exc:  # one broken source must not hide the others
                    problems.append(f"{label}: {exc}")
            return found, problems, self._system_state()

        def done(r) -> None:
            self._items, self._problems, self._system = r
            keys = {it["key"] for it in self._items}
            self._selected = {
                k: v for k, v in self._selected.items() if k in keys
            } | {  # new rows start ticked, except firmware (installed at a restart, on purpose)
                it["key"]: it["kind"] != "fwupd" for it in self._items if it["key"] not in self._selected
            }
            self._checking = False
            self._checked_at = time.time()
            self.changed.emit()

        def fail(msg: str) -> None:
            self._checking = False
            self._problems = [msg]
            self.changed.emit()

        self._bg(work, done, fail)

    @Slot()
    def loadHistory(self) -> None:
        prefs = dict(self._settings)
        self._bg(lambda: history.collect(prefs), self._set_history, lambda m: None)

    def _set_history(self, rows: list[dict]) -> None:
        self._history = rows
        self.historyChanged.emit()

    @Slot()
    def refreshLists(self) -> None:
        """Download the latest package lists (apt-get update through the admin helper), then check."""
        if self._job["running"]:
            return
        self._start_job(
            "Refreshing package lists", [("apt-update", lambda progress: self._agent("apt.update", {}, progress))]
        )

    # ------------------------------------------------------------------ selection and changelogs
    @Slot(str)
    def toggle(self, key: str) -> None:
        if any(it["key"] == key for it in self._items):
            self._selected[key] = not self._selected.get(key, True)
            self.changed.emit()

    @Slot(bool)
    def selectAll(self, on: bool) -> None:
        self._selected = {it["key"]: on for it in self._items}
        self.changed.emit()

    @Slot(str)
    def loadChangelog(self, key: str) -> None:
        it = next((i for i in self._items if i["key"] == key), None)
        if it is None or key in self._changelogs:
            return
        if it["kind"] != "apt":
            self._changelogs[key] = it.get("changelog") or "No release notes from this source."
            self.changed.emit()
            return
        if key in GROUP_KEYS:  # a group row: what changes, package by package
            self._changelogs[key] = "\n".join(f"{p['name']}  {p['old']} → {p['new']}" for p in it["packages"])
            self.changed.emit()
            return
        self._changelogs[key] = "Loading…"
        self.changed.emit()

        def done(text: str) -> None:
            self._changelogs[key] = text or "No changelog is available for this package."
            self.changed.emit()

        main = next((n for n in it["ids"] if key == f"apt:src:{n}"), it["ids"][0])  # the source's own package
        self._bg(lambda: sources.apt_changelog(main), done, lambda m: done(""))

    # ------------------------------------------------------------------ review → confirm
    def _chosen(self, kind: str) -> list[dict]:
        return [it for it in self._items if it["kind"] == kind and self._selected.get(it["key"], True)]

    @Slot()
    def review(self) -> None:
        if self._job["running"] or self._checking:
            return
        apt_rows = self._chosen("apt")
        all_apt = bool(apt_rows) and len(apt_rows) == len([i for i in self._items if i["kind"] == "apt"])
        names = sorted({n for it in apt_rows for n in it["ids"]})
        others = {k: self._chosen(k) for k in ("flatpak", "snap", "fwupd", "nexus")}
        if not names and not any(others.values()):
            self.toast.emit("info", "Nothing selected")
            return
        prefs = dict(self._settings)
        tool = self._system.get("snapshotTool", "")

        def work() -> dict:
            if not names:
                return {"op": "", "changes": [], "warnings": []}
            core = _core()
            if not core:
                raise RuntimeError("APT updates need python3-nexus-core")
            op = "full-upgrade" if all_apt else "upgrade-selected"
            plan = core[0].plan(op, [] if all_apt else names)
            return {
                "op": op,
                "changes": [c.model_dump() for c in plan.changes],
                "warnings": list(plan.warnings),
            }

        def done(apt: dict) -> None:
            snapshot = bool(
                apt["changes"]
                and tool
                and prefs["snapshot"]
                and system.needs_big_snapshot(apt["changes"], int(prefs["snapshot_threshold"]))
            )
            other_rows = [
                {
                    "title": it["title"],
                    "kind": it["kind"],
                    "old": it["old"],
                    "new": it["new"],
                    "atRestart": it["atRestart"],
                }
                for k in ("flatpak", "snap", "fwupd", "nexus")
                for it in others[k]
            ]
            restart = any(it["restart"] for it in apt_rows) or any(it["restart"] for it in others["fwupd"])
            total = len(apt["changes"]) + len(other_rows)
            self._pending = {
                "type": "update",
                "apt": {
                    "op": apt["op"],
                    "names": [] if apt["op"] == "full-upgrade" else names,
                    "expected": [f"{c['action']}:{c['name']}" for c in apt["changes"]],
                }
                if apt["op"]
                else None,
                "flatpak": [it["ids"][0] for it in others["flatpak"]],
                "snap": [it["ids"][0] for it in others["snap"]],
                "fwupd": [it["ids"][0] for it in others["fwupd"]],
                "nexus": [(it["ids"][0], it["title"], it["old"], it["new"]) for it in others["nexus"]],
                "snapshot": snapshot,
            }
            notes = []
            if snapshot:
                notes.append({"icon": "history", "text": f"A {tool} snapshot is taken first."})
            if restart:
                notes.append(
                    {"icon": "reload", "text": "A restart finishes this update. NexusOS asks first; you choose when."}
                )
            if any(it["atRestart"] for it in others["fwupd"]):
                notes.append({"icon": "desk", "text": "Firmware is written during the next restart."})
            self._plan = {
                "type": "update",
                "title": f"Install {total} update{'s' if total != 1 else ''}?",
                "changes": apt["changes"],
                "others": other_rows,
                "warnings": apt["warnings"],
                "notes": notes,
                "button": "Update",
                "auth": "Asks for your password once." if apt["changes"] else "",
            }
            self.planChanged.emit()

        self._bg(work, done)

    @Slot()
    def dismissPlan(self) -> None:
        self._plan, self._pending = {}, {}
        self.planChanged.emit()

    @Slot()
    def confirm(self) -> None:
        p, self._pending = self._pending, {}
        self._plan = {}
        self.planChanged.emit()
        if not p or self._job["running"]:
            return
        if p["type"] == "update":
            self._start_job("Installing updates", self._update_steps(p))
        elif p["type"] == "rollback":
            self._start_job(p["jobTitle"], [("rollback", p["run"])])
        elif p["type"] == "offline":
            self._start_job("Preparing updates for the next restart", [("offline", self._offline_step)])
        elif p["type"] == "auto":
            enabled = p["enabled"]
            self._start_job(
                "Turning automatic security updates " + ("on" if enabled else "off"),
                [("auto", lambda progress: self._agent("updates.auto", {"enabled": enabled}, progress))],
            )

    def _update_steps(self, p: dict) -> list[tuple[str, Callable]]:
        steps: list[tuple[str, Callable]] = []
        if p["apt"]:
            if p["snapshot"]:
                steps.append(("snapshot", self._snapshot_step))
            apt = p["apt"]
            steps.append(
                (
                    "apt",
                    lambda progress: self._agent(
                        f"apt.{apt['op']}", {"packages": apt["names"], "expected": apt["expected"]}, progress
                    ),
                )
            )
        for ref in p["flatpak"]:
            steps.append((f"flatpak {ref}", lambda progress, ref=ref: self._flatpak_update(ref, progress)))
        if p["snap"]:
            steps.append(("snap", lambda progress, names=p["snap"]: self._snap_refresh(names, progress)))
        for dev in p["fwupd"]:
            steps.append((f"firmware {dev}", lambda progress, dev=dev: self._fwupd_update(dev, progress)))
        for app in p["nexus"]:
            steps.append((f"app {app[0]}", lambda progress, app=app: self._nexus_update(app, progress)))
        return steps

    # ------------------------------------------------------------------ steps (worker thread)
    def _agent(self, op: str, params: dict, progress) -> dict:
        core = _core()
        if not core:
            raise RuntimeError("this needs python3-nexus-core and the NexusOS admin helper")
        session = core[1].open_session(op, params, label="Nexus Updates")
        self._session = session
        try:
            for event in session.events():
                if self._cancel.is_set():
                    session.cancel()
                if event.get("type") == "progress":
                    progress(event.get("message") or event.get("phase", ""), float(event.get("percent", 0) or 0))
                elif event.get("type") == "result":
                    data = event.get("data") or {}
                    if data.get("cancelled"):
                        raise RuntimeError("cancelled before anything changed")
                    return data
        finally:
            self._session = None
        return {}

    def _snapshot_step(self, progress) -> None:
        label = "before upgrade " + datetime.now().strftime("%Y-%m-%d %H:%M")
        try:
            data = self._agent("system.snapshot", {"label": label}, progress)
        except Exception as exc:
            history.record({"kind": "snapshot", "ok": False, "title": "Snapshot before upgrade", "error": str(exc)})
            raise RuntimeError(f"the snapshot failed, so nothing was upgraded: {exc}") from exc
        name = data.get("name") or label
        history.record(
            {
                "kind": "snapshot",
                "ok": True,
                "title": "Snapshot before upgrade",
                "name": name,
                "detail": f"{data.get('tool', '')} · {name}",
            }
        )

    def _flatpak_update(self, ref: str, progress) -> None:
        if not REF_RE.match(ref) or ".." in ref:
            raise RuntimeError(f"invalid Flatpak ref {ref!r}")
        info = sources._run(["flatpak", "info", "--user", "--show-commit", ref], timeout=30)
        previous = info.stdout.strip() if info and info.returncode == 0 else ""
        app = ref.split("/")[1]
        code = system.run_streamed(
            ["flatpak", "update", "--user", "--noninteractive", "-y", ref],
            lambda line: progress(line, None),
            self._cancel.is_set,
        )
        ok = code == 0
        history.record(
            {
                "kind": "flatpak",
                "ok": ok,
                "ref": ref,
                "previous_commit": previous,
                "title": f"{app} updated",
                "detail": "Flatpak",
                "error": "" if ok else f"flatpak exited with {code}",
            }
        )
        if not ok:
            raise RuntimeError(f"Flatpak could not update {app}")

    def _snap_refresh(self, names: list[str], progress) -> None:
        from nexus_software import snap

        for n in names:
            if not SNAP_RE.match(n):
                raise RuntimeError(f"invalid snap name {n!r}")
        progress("Refreshing " + ", ".join(names), 0)
        data = snap.request("POST", "/v2/snaps", {"action": "refresh", "snaps": names}, interactive=True)
        change = str(data.get("change", ""))
        if change:
            snap.wait(
                change,
                on_progress=lambda text, pc: progress(text or "Refreshing snaps", pc),
                cancelled=self._cancel.is_set,
            )

    def _fwupd_update(self, device_id: str, progress) -> None:
        if not sources.FWUPD_ID_RE.match(device_id):
            raise RuntimeError("invalid firmware device id")
        code = system.run_streamed(
            ["fwupdmgr", "update", device_id, "--assume-yes", "--no-reboot-check"], lambda line: progress(line, None)
        )
        if code != 0:
            raise RuntimeError("fwupd could not install the firmware update")

    def _nexus_update(self, app: tuple, progress) -> None:
        app_id, title, old, new = app
        if not APP_ID_RE.match(app_id):
            raise RuntimeError("invalid application id")
        from nexus_core.apps import lifecycle

        def on_event(event: dict) -> None:
            if event.get("type") in ("step", "log"):
                progress(f"{title}: {event.get('message') or event.get('line', '')}", None)

        try:
            lifecycle.update(app_id, on_event=on_event)
        except Exception as exc:
            history.record(
                {
                    "kind": "nexus",
                    "ok": False,
                    "title": f"{title} {old} → {new}",
                    "detail": "Nexus Applications",
                    "error": str(exc),
                }
            )
            raise
        history.record({"kind": "nexus", "ok": True, "title": f"{title} {old} → {new}", "detail": "Nexus Applications"})

    def _offline_step(self, progress) -> None:
        system.prepare_offline(lambda line: progress(line, None), self._cancel.is_set)

    # ------------------------------------------------------------------ job runner
    def _set_job(self, **fields) -> None:
        self._job = {**self._job, **fields}
        self.jobChanged.emit()

    def _start_job(self, title: str, steps: list[tuple[str, Callable]]) -> None:
        self._cancel.clear()
        self._set_job(running=True, title=title, message="Starting…", percent=0, ok=True, steps=[])

        def progress(message: str, percent: float | None = None) -> None:
            fields = {"message": str(message)[:160]}
            if percent is not None:
                fields["percent"] = percent
            self._call.emit(lambda: self._set_job(**fields))

        def work() -> list[str]:
            failures: list[str] = []
            for name, step in steps:
                if self._cancel.is_set():
                    failures.append("cancelled")
                    break
                try:
                    step(progress)
                except Exception as exc:
                    failures.append(str(exc) or name)
                    if name in ("snapshot", "apt-update"):
                        break  # no snapshot → no APT upgrade; the other sources need nothing from it
            return failures

        def done(failures: list[str]) -> None:
            ok = not failures
            self._set_job(
                running=False,
                ok=ok,
                percent=100 if ok else self._job["percent"],
                message="Done" if ok else "; ".join(failures)[:300],
            )
            self.toast.emit("success" if ok else "error", f"{title}: " + ("done" if ok else failures[0]))
            self.check()
            self.loadHistory()

        self._bg(work, done, lambda m: done([m]))

    @Slot()
    def cancelJob(self) -> None:
        self._cancel.set()
        if self._session is not None:
            with contextlib.suppress(Exception):
                self._session.cancel()

    @Slot()
    def dismissJob(self) -> None:
        if not self._job["running"]:
            self._set_job(title="", message="", percent=0, ok=True)

    # ------------------------------------------------------------------ undo
    @Slot(str)
    def requestUndo(self, key: str) -> None:
        row = next((r for r in self._history if r.get("key") == key), None)
        undo = (row or {}).get("undo") or {}
        if not undo or self._job["running"]:
            return
        if undo["type"] == "snapshot":
            if not system.open_snapshots():
                self.toast.emit("info", f"Restore snapshot {undo.get('name', '')} with your snapshot tool")
            return
        if undo["type"] == "flatpak-rollback":
            ref, commit = undo["ref"], undo["commit"]
            if not REF_RE.match(ref) or not history.COMMIT_RE.match(commit):
                return

            def run(progress) -> None:
                code = system.run_streamed(
                    ["flatpak", "update", "--user", "--noninteractive", "-y", f"--commit={commit}", ref],
                    lambda line: progress(line, None),
                )
                history.record(
                    {
                        "kind": "rollback",
                        "ok": code == 0,
                        "title": f"{ref.split('/')[1]} rolled back",
                        "detail": "Flatpak",
                    }
                )
                if code != 0:
                    raise RuntimeError("Flatpak could not go back to the previous version")

            text = f"Go back to the previous version of {ref.split('/')[1]}?"
        elif undo["type"] == "snap-revert":
            names = undo.get("names") or []
            if len(names) != 1 or not SNAP_RE.match(names[0]):
                return
            name = names[0]

            def run(progress) -> None:
                from nexus_software import snap

                data = snap.request("POST", f"/v2/snaps/{name}", {"action": "revert"}, interactive=True)
                if data.get("change"):
                    snap.wait(str(data["change"]))

            text = f"Go back to the previous revision of {name}?"
        else:
            return
        self._pending = {"type": "rollback", "run": run, "jobTitle": text.rstrip("?")}
        self._plan = {
            "type": "rollback",
            "title": text,
            "changes": [],
            "others": [],
            "warnings": [],
            "notes": [],
            "button": undo.get("label", "Roll back"),
            "auth": "",
        }
        self.planChanged.emit()

    # ------------------------------------------------------------------ restart-time and automatic updates
    @Slot()
    def requestOffline(self) -> None:
        if not self._system.get("offline"):
            self.toast.emit("info", "Installing at restart needs PackageKit (pkcon)")
            return
        self._pending = {"type": "offline"}
        self._plan = {
            "type": "offline",
            "title": "Install system updates at the next restart?",
            "changes": [],
            "others": [],
            "warnings": [],
            "button": "Prepare",
            "auth": "PackageKit may ask for your password.",
            "notes": [
                {
                    "icon": "reload",
                    "text": "They are downloaded now and installed while the computer restarts. "
                    "NexusOS does not restart it for you.",
                }
            ],
        }
        self.planChanged.emit()

    @Slot(bool)
    def setAutoUpdates(self, on: bool) -> None:
        self._pending = {"type": "auto", "enabled": bool(on)}
        self._plan = {
            "type": "auto",
            "title": "Install security updates automatically?"
            if on
            else "Stop installing security updates automatically?",
            "changes": [],
            "others": [],
            "warnings": [],
            "button": "Turn on" if on else "Turn off",
            "auth": "Asks for your password once.",
            "notes": [
                {
                    "icon": "shield",
                    "text": "unattended-upgrades installs security fixes every day. "
                    "The computer is never restarted automatically.",
                }
            ]
            if on
            else [],
        }
        self.planChanged.emit()

    @Slot(str, "QVariant")
    def setPreference(self, key: str, value: Any) -> None:
        if key not in settings.DEFAULTS or key == "notified":
            return
        if isinstance(settings.DEFAULTS[key], int) and not isinstance(settings.DEFAULTS[key], bool):
            with contextlib.suppress(TypeError, ValueError):
                value = int(value)
        self._settings = settings.save({key: value})
        self.changed.emit()
        if key in ("flatpak", "snap", "firmware", "nexus_apps"):
            self.check()

    @Slot()
    def restart(self) -> None:
        """ "Restart now" in the restart dialog, after the user confirmed. Never called otherwise."""
        try:
            system.restart()
        except Exception as exc:
            self.toast.emit("error", str(exc))

    @Slot()
    def openSnapshots(self) -> None:
        if not system.open_snapshots():
            self.toast.emit("info", "No snapshot tool with a window is installed (Timeshift, for example)")

    # ------------------------------------------------------------------ password box (admin helper)
    def _ask_password(self, request) -> str | None:
        if threading.current_thread() is threading.main_thread():
            return None
        self._auth_answer = None
        self._auth_event.clear()
        info = {"user": request.user, "action": request.action, "detail": request.detail, "error": request.error or ""}
        self._call.emit(lambda: self.authRequested.emit(info))
        if not self._auth_event.wait(timeout=300):
            return None
        answer, self._auth_answer = self._auth_answer, None
        return answer

    @Slot(str)
    def submitPassword(self, password: str) -> None:
        self._auth_answer = password or None
        self._auth_event.set()


# ---------------------------------------------------------------------- QML registration
_BACKEND: Updates | None = None
_OPTIONS: dict[str, bool] = {"own_password_prompt": True, "load": True}
_REGISTERED = False


def register_qml_type(own_password_prompt: bool = True, load: bool = True) -> None:
    """``import NexusUpdates.Backend`` provides the singleton ``Updates``. Call before the QML
    engine starts; the controller is created when QML first uses it."""
    global _REGISTERED
    _OPTIONS.update(own_password_prompt=own_password_prompt, load=load)
    if _REGISTERED:
        return
    from PySide6.QtQml import qmlRegisterSingletonType

    qmlRegisterSingletonType(Updates, "NexusUpdates.Backend", 1, 0, "Updates", lambda _engine: backend())
    _REGISTERED = True


def registered() -> bool:
    return _REGISTERED


def backend() -> Updates:
    global _BACKEND
    if _BACKEND is None:
        from PySide6.QtQml import QQmlEngine

        _BACKEND = Updates(**_OPTIONS)
        QQmlEngine.setObjectOwnership(_BACKEND, QQmlEngine.ObjectOwnership.CppOwnership)
    return _BACKEND


def register_qml(own_password_prompt: bool = True, load: bool = True) -> Updates:
    register_qml_type(own_password_prompt, load)
    return backend()
