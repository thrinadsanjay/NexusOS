"""Users & Sign-in: per-account Security & Authentication (face unlock, Phone Key, proximity, remote unlock).

Everything about sign-in methods goes to nexus-authd over its socket, which checks who is asking
(SO_PEERCRED) and asks polkit: your own methods need your password, another account's need an
administrator. Starting services, the firewall rule for Phone Key and the PAM lines go through
the admin helper with fixed operations. Nothing here runs as root or edits PAM files itself.
"""

from __future__ import annotations

import os
import time
from typing import Any

from nexus_center.base import ModuleController
from nexus_core import agent_client, auth_client, logs, settings
from nexus_core.errors import NexusError
from PySide6.QtCore import Slot

UNIT_FOR = {
    "face": "nexus-face-auth.service",
    "phone": "nexus-phone-key.service",
    "proximity": "nexus-proximity.service",
}


def _users() -> list[dict[str, Any]]:
    return [u.model_dump() for u in settings.users()]


class Controller(ModuleController):
    def __init__(self, tasks, app=None) -> None:
        super().__init__(tasks, app)
        self._uid = os.getuid()
        self.set(
            installed=auth_client.installed(),
            me=self._uid,
            uid=self._uid,
            users=[],
            status={},
            history=[],
            services=[],
            pam={},
            pairing={},
            qr=[],
            preview={},
            cameras=[],
            models={},
            face_test={},
            check=[],
            backups=[],
            logs="",
        )

    # ------------------------------------------------------------ loading
    def _args(self) -> dict[str, Any]:
        return {} if self._uid == os.getuid() else {"uid": self._uid}

    def _load(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "installed": auth_client.installed(),
            "users": _users(),
            "uid": self._uid,
            "pam": auth_client.pam_state(),
        }
        if not out["installed"]:
            return out
        out["status"] = auth_client.call("status", self._args())
        out["history"] = auth_client.call("history", {**self._args(), "limit": 40})
        out["services"] = auth_client.call("services")
        return out

    @Slot()
    def refresh(self) -> None:
        self.run(self._load, lambda d: self.set(**d))

    @Slot(int)
    def selectUser(self, uid: int) -> None:
        """Another account: authd asks polkit for an administrator before showing it."""
        previous = self._uid
        self._uid = uid
        self.set(status={}, history=[], uid=uid)

        def back(message: str, hint: str) -> None:
            self._uid = previous
            self.set(uid=previous)
            self.refresh()

        self.run(self._load, lambda d: self.set(**d), on_error=back)

    # ------------------------------------------------------------ policy, devices
    def _change(self, fn, label: str, then=None) -> None:
        def work() -> Any:
            result = fn()
            return result, self._load()

        def done(pair: tuple[Any, dict]) -> None:
            result, data = pair
            self.set(**data)
            if label:
                self.toast.emit("success", label)
            if then:
                then(result)

        self.run(work, done, record=("users.signin", label) if label else None, label=label)

    @Slot(str, bool)
    def setMethod(self, key: str, on: bool) -> None:
        """face / phone_key / proximity / remote_unlock / lock_screen / sign_in. Password can't be turned off."""
        names = {
            "face": "Face unlock",
            "phone_key": "Phone Key",
            "proximity": "Bluetooth proximity",
            "remote_unlock": "Remote unlock",
            "lock_screen": "Lock screen",
            "sign_in": "Sign-in screen",
        }
        if key not in names:
            return

        def work() -> Any:
            result = auth_client.call("set_policy", {**self._args(), "changes": {key: on}})
            if on:
                if key == "proximity":
                    self._ensure_unit(UNIT_FOR["proximity"])
                self._ensure_pam()
            return result

        self._change(work, f"{names[key]} {'on' if on else 'off'}")

    @Slot(float)
    def setFaceThreshold(self, value: float) -> None:
        self._change(
            lambda: auth_client.call("set_policy", {**self._args(), "changes": {"face_threshold": round(value, 2)}}),
            "Face match level saved",
        )

    @Slot(str, str)
    def revoke(self, device: str, name: str) -> None:
        self._change(lambda: auth_client.call("revoke", {**self._args(), "device": device}), f"{name} revoked")

    @Slot(str, str)
    def rename(self, device: str, name: str) -> None:
        self._change(
            lambda: auth_client.call("rename", {**self._args(), "device": device, "name": name.strip()}), "Renamed"
        )

    # ------------------------------------------------------------ helpers needing an administrator
    def _ensure_unit(self, unit: str) -> None:
        def running() -> bool:
            return any(s["unit"] == unit and s["active"] == "active" for s in auth_client.call("services"))

        if running():
            return
        for action in ("enable", "start"):
            agent_client.call("service.control", {"unit": unit, "action": action}, label=f"{action} {unit}")
        for _ in range(20):  # give the service a moment to answer
            if running():
                return
            time.sleep(0.25)

    def _ensure_pam(self) -> None:
        state = auth_client.pam_state()
        if not any(state.values()):
            agent_client.call(
                "auth.pam", {"action": "enable"}, label="Use NexusOS sign-in methods on the sign-in and lock screens"
            )

    # ------------------------------------------------------------ Add phone wizard
    @Slot()
    def startPairing(self) -> None:
        """Start Phone Key (local network only), allow it in the firewall, then show a one-time QR code."""

        def work() -> dict[str, Any]:
            self._ensure_unit(UNIT_FOR["phone"])
            firewall_note = ""
            try:
                agent_client.call(
                    "firewall.set",
                    {"action": "allow", "port": auth_client.PHONE_KEY_PORT, "proto": "tcp", "from_lan_only": True},
                    label="Allow Phone Key from the local network",
                )
            except NexusError as exc:
                firewall_note = str(exc)
            for _ in range(20):
                status = auth_client.call("status")
                if status.get("phone_key_ready"):
                    break
                time.sleep(0.25)
            started = auth_client.call("pair_start")
            self._qr_text = started["qr"]
            return {
                "pairing": {**started["session"], "firewall": firewall_note, "pc_id": status.get("pc_id", "")},
                "qr": auth_client.qr_matrix(started["qr"]),
            }

        self.run(work, lambda d: self.set(**d), label="Add phone")

    @Slot()
    def copyPairingCode(self) -> None:
        """For phones without Google Play services: the same one-time code as the QR, to paste.

        Like the QR code it expires in 5 minutes and still needs the 6-digit confirmation here.
        """
        from PySide6.QtGui import QGuiApplication

        app = QGuiApplication.instance()
        if self.pairingCode() and isinstance(app, QGuiApplication):
            app.clipboard().setText(self.pairingCode())
            self.toast.emit("success", "Pairing code copied; it expires in 5 minutes")

    @Slot(result=str)
    def pairingCode(self) -> str:
        return getattr(self, "_qr_text", "")

    @Slot()
    def pollPairing(self) -> None:
        sid = (self.data.get("pairing") or {}).get("id")
        if not sid:
            return
        current = self.data.get("pairing") or {}

        def done(s: dict) -> None:
            self.set(pairing={**current, **s})

        self.tasks.submit(
            lambda: auth_client.call("pair_status", {"session": sid}, timeout=10), done, lambda m, h: None
        )

    @Slot(bool)
    def confirmPairing(self, accept: bool) -> None:
        sid = (self.data.get("pairing") or {}).get("id")
        current = self.data.get("pairing") or {}
        self._change(
            lambda: auth_client.call("pair_confirm", {"session": sid, "accept": accept}),
            "Phone paired" if accept else "",
            lambda s: self.set(pairing={**current, **s}),
        )

    @Slot()
    def cancelPairing(self) -> None:
        self._qr_text = ""
        sid = (self.data.get("pairing") or {}).get("id")
        self.set(pairing={}, qr=[])
        if sid:
            self.tasks.submit(
                lambda: auth_client.call("pair_cancel", {"session": sid}, timeout=10), lambda _: None, lambda m, h: None
            )

    # ------------------------------------------------------------ face
    @Slot()
    def openFace(self) -> None:
        """Start the camera service and list cameras and the model state."""

        def work() -> dict[str, Any]:
            self._ensure_unit(UNIT_FOR["face"])
            info = auth_client.call("cameras", {}, timeout=20)
            return {
                "cameras": info.get("cameras", []),
                "models": info.get("models", {}),
                "preview": {},
                "face_test": {},
            }

        self.run(work, lambda d: self.set(**d), label="Face unlock")

    @Slot()
    def downloadModels(self) -> None:
        self.run(
            lambda: auth_client.call("face_download", {}, timeout=660),
            lambda m: (self.set(models=m), self.toast.emit("success", "Face models downloaded and verified")),
            label="Download face models",
        )

    @Slot(str)
    def preview(self, camera: str) -> None:
        """One frame for the setup screen (never stored); errors show in the preview, not as toasts."""
        self.tasks.submit(
            lambda: auth_client.call("face_preview", {**self._args(), "camera": camera}, timeout=20),
            lambda p: self.set(preview=p),
            lambda m, h: self.set(preview={"error": m}),
        )

    @Slot(str, bool)
    def enrollFace(self, camera: str, replace: bool) -> None:
        self._change(
            lambda: auth_client.call("face_enroll", {**self._args(), "camera": camera, "replace": replace}, timeout=60),
            "Face samples saved",
        )

    @Slot(str)
    def testFace(self, camera: str) -> None:
        self.set(face_test={"running": True})
        self.run(
            lambda: auth_client.call("face_test", {**self._args(), "camera": camera}, timeout=30),
            lambda r: (self.set(face_test=r), self.refresh()),
            on_error=lambda m, h: self.set(face_test={"error": m}),
        )

    @Slot()
    def removeFace(self) -> None:
        self._change(lambda: auth_client.call("face_remove", self._args()), "Face data removed")

    # ------------------------------------------------------------ services, recovery
    @Slot(str, str)
    def controlService(self, unit: str, action: str) -> None:
        if unit not in auth_client.UNITS or action not in ("start", "stop", "restart"):
            return
        self._change(
            lambda: agent_client.call("service.control", {"unit": unit, "action": action}, label=f"{action} {unit}"),
            f"{unit}: {action}",
        )

    @Slot(str)
    def loadLogs(self, unit: str) -> None:
        if unit in auth_client.UNITS:
            self.run(lambda: logs.journal("info", 200, unit), lambda text: self.set(logs=text))

    @Slot()
    def signInCheck(self) -> None:
        """Daemon, services, PAM lines and validation (the password check must still be there)."""

        def work() -> dict[str, Any]:
            checks = []
            try:
                auth_client.call("ping", timeout=5)
                checks.append({"label": "Sign-in service answers", "state": "ok", "detail": ""})
            except NexusError as exc:
                checks.append({"label": "Sign-in service answers", "state": "failed", "detail": str(exc)})
            pam = agent_client.call("auth.pam", {"action": "status"}, label="Check sign-in configuration")
            checks.append(
                {"label": "pam_nexus.so installed", "state": "ok" if pam.get("module") else "failed", "detail": ""}
            )
            names = {"sddm": "Sign-in screen", "kde-fingerprint": "Lock screen"}
            for svc, info in (pam.get("services") or {}).items():
                problems = info.get("problems") or []
                state = "failed" if problems else "ok" if info.get("enabled") else "info"
                detail = (
                    "; ".join(problems)
                    if problems
                    else ("NexusOS methods on, password kept" if info.get("enabled") else "password only")
                )
                checks.append({"label": names.get(svc, svc), "state": state, "detail": detail})
            return {"check": checks, "backups": pam.get("backups") or []}

        self.run(work, lambda d: self.set(**d), label="Sign-in check")

    @Slot()
    def loadBackups(self) -> None:
        self.run(
            lambda: agent_client.call("auth.pam", {"action": "backups"}, label="List PAM backups"),
            lambda b: self.set(backups=b),
        )

    @Slot(str)
    def restorePam(self, backup: str) -> None:
        self._change(
            lambda: agent_client.call(
                "auth.pam", {"action": "restore", "backup": backup}, label=f"Restore PAM files {backup}"
            ),
            "PAM files restored",
        )

    @Slot(bool)
    def setPam(self, on: bool) -> None:
        self._change(
            lambda: agent_client.call(
                "auth.pam", {"action": "enable" if on else "disable"}, label="Sign-in screen integration"
            ),
            "NexusOS methods on the sign-in and lock screens"
            if on
            else "Password only on the sign-in and lock screens",
        )
