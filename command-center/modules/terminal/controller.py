"""SSH Connections: saved servers, sign-in, host keys, tunnels and SFTP (sessions open in Konsole)."""

from __future__ import annotations

import contextlib
import json
import threading
import time
import uuid
from pathlib import Path

from nexus_center.base import ModuleController
from nexus_core.errors import NexusError, ValidationError
from nexus_core.ssh import hostkeys, profiles, sessions, tools
from nexus_core.ssh.credentials import CredentialManager
from nexus_core.ssh.sftp import SFTPSession
from PySide6.QtCore import QUrl, Slot
from PySide6.QtGui import QGuiApplication


class Controller(ModuleController):
    def __init__(self, tasks, app=None) -> None:
        super().__init__(tasks, app)
        self._sftp: SFTPSession | None = None
        self._transfer_cancel = threading.Event()
        self.set(
            loaded=False,
            profiles=[],
            groups=list(profiles.GROUPS),
            states={},
            keys=[],
            credentials=[],
            credentialsError="",
            history=[],
            hostcheck=None,
            importList=[],
            remote=[],
            remotePath=".",
            sftpFor="",
            transfers=[],
        )

    @Slot()
    def refresh(self) -> None:
        def load() -> dict:
            last = profiles.last_connected()
            items = []
            for p in profiles.list_profiles():
                d = p.model_dump()
                d["last"] = last.get(p.id)
                d["hostkey"] = tools.known_fingerprint(p.host, p.port)
                items.append(d)
            groups = list(dict.fromkeys([*profiles.GROUPS, *(p["group"] for p in items)]))
            out = {
                "loaded": True,
                "profiles": items,
                "groups": [g for g in groups if g != "Favorites"],
                "history": profiles.history(200),
                "keys": tools.list_keys(),
            }
            try:
                out["credentials"] = [c.model_dump() for c in CredentialManager().list()]
                out["credentialsError"] = ""
            except Exception as exc:
                out["credentialsError"] = str(exc)
            return out

        self.run(load, lambda d: (self.set(**d), self.checkReachable()))

    @Slot()
    def checkReachable(self) -> None:
        self.run(lambda: {"states": tools.reachability()}, lambda d: self.set(**d), on_error=lambda m, h: None)

    # ------------------------------------------------------------ small helpers for QML
    @Slot(result=str)
    def homeDir(self) -> str:
        return str(Path.home())

    @Slot(str, result=str)
    def localPath(self, url: str) -> str:
        local = QUrl(url).toLocalFile() if url.startswith("file:") else url
        home = str(Path.home())
        return "~" + local[len(home) :] if local.startswith(home + "/") else local

    @Slot(str)
    def copyText(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self.toast.emit("success", "Copied")

    # ------------------------------------------------------------ add / edit
    @Slot(str, result="QVariant")
    def parseCommand(self, text: str) -> dict:
        try:
            return tools.parse_command(text)
        except (ValueError, NexusError) as exc:
            return {"error": str(exc)}

    @Slot(str, str, str)
    def saveConnection(self, profile_json: str, password: str, passphrase: str) -> None:
        """Save a connection; a new password or key passphrase goes to the wallet first."""
        data = json.loads(profile_json)
        data["id"] = data.get("id") or uuid.uuid4().hex[:12]
        remember = bool(data.pop("rememberPassphrase", False))
        if data.get("agent_forwarding") and not data.get("agent_forwarding_consent"):
            data["agent_forwarding_consent"] = time.time()
        if not data.get("agent_forwarding"):
            data["agent_forwarding_consent"] = None

        def work() -> str:
            creds = CredentialManager
            ref = data.get("credential_ref")
            auth = data.get("auth")
            if auth == "password":
                ref = ref if ref and ref.startswith("ssh-") else None
                if password:
                    ref = ref or f"ssh-{data['id']}"
                    creds().save(ref, "ssh-password", password, data.get("user", ""))
                elif not ref:
                    raise ValidationError("enter the password")
            elif auth == "key" and remember:
                ref = ref if ref and ref.startswith("sshkey-") else None
                if passphrase:
                    ref = ref or f"sshkey-{data['id']}"
                    creds().save(ref, "ssh-key-passphrase", passphrase, data.get("user", ""))
                elif not ref:
                    raise ValidationError("enter the key passphrase to remember it")
            else:
                ref = None
            old = data.get("credential_ref")
            data["credential_ref"] = ref
            pid = profiles.save(profiles.SSHProfile(**data)).id
            if old and old != ref and old.startswith(("ssh-", "sshkey-")) and old.endswith(data["id"]):
                with contextlib.suppress(Exception):  # an entry this connection no longer uses
                    creds().delete(old)
            return pid

        self.run(
            work,
            lambda pid: self._saved(pid, data.get("name", "")),
            record=("ssh.profile.save", data.get("name", "?")),
        )

    def _saved(self, pid: str, name: str) -> None:
        self.set(savedId=pid, saveSeq=self._data.get("saveSeq", 0) + 1)
        self.toast.emit("success", f"{name} saved")
        self.refresh()

    @Slot(str, bool)
    def setFavorite(self, profile_id: str, on: bool) -> None:
        def work() -> None:
            p = profiles.get(profile_id)
            profiles.save(p.model_copy(update={"favorite": on}))

        self.run(work, lambda _: self.refresh())

    @Slot(str)
    def deleteProfile(self, profile_id: str) -> None:
        def work() -> None:
            p = profiles.get(profile_id)
            profiles.delete(profile_id)
            if p.credential_ref and p.credential_ref.endswith(p.id):
                with contextlib.suppress(Exception):  # the wallet may be closed; the profile is gone anyway
                    CredentialManager().delete(p.credential_ref)

        self.run(work, lambda _: self.refresh(), record=("ssh.profile.delete", profile_id))

    # ------------------------------------------------------------ connect (host key check first)
    @Slot(str)
    def connect(self, profile_id: str) -> None:
        def work() -> dict:
            check = tools.host_check(profile_id)
            check["profileId"] = profile_id
            if check["state"] in ("known", "via"):
                sessions.connect(profile_id)
                return {"hostcheck": None, "connected": profile_id}
            if check["state"] == "unreachable":
                raise NexusError(check["detail"], hint="check the address, the port and that the server is on")
            return {"hostcheck": {**check, "mode": "connect"}}

        self.run(work, self._after_connect, record=("ssh.connect", profile_id))

    def _after_connect(self, d: dict) -> None:
        self.set(hostcheck=d.get("hostcheck"))
        if d.get("connected"):
            self.refresh()

    @Slot(str)
    def checkHostKey(self, profile_id: str) -> None:
        def work() -> dict:
            check = tools.host_check(profile_id)
            return {"hostcheck": {**check, "profileId": profile_id, "mode": "check"}}

        self.run(work, lambda d: self.set(**d))

    @Slot(bool)
    def trustHostKeys(self, then_connect: bool) -> None:
        check = self._data.get("hostcheck") or {}
        if check.get("state") != "new":
            return
        keys = [hostkeys.HostKey(**k) for k in check.get("keys", [])]
        pid = check.get("profileId", "")

        def work() -> dict:
            hostkeys.trust(keys)
            if then_connect:
                sessions.connect(pid)
            return {"hostcheck": None, "connected": pid if then_connect else ""}

        self.run(work, self._after_connect, record=("ssh.hostkey.trust", pid))

    @Slot()
    def closeHostCheck(self) -> None:
        self.set(hostcheck=None)

    # ------------------------------------------------------------ keys
    @Slot(str, str, str)
    def generateKey(self, name: str, comment: str, passphrase: str) -> None:
        self.run(
            lambda: tools.generate_key(name, comment, passphrase),
            lambda path: (self.set(newKey=path, keys=tools.list_keys()), self.toast.emit("success", f"{path} created")),
            record=("ssh.key.create", name),
        )

    @Slot(str, str)
    def copyKey(self, profile_id: str, key_path: str) -> None:
        self.run(
            lambda: tools.copy_id(profile_id, key_path or None), lambda _: None, record=("ssh.key.copy", profile_id)
        )

    # ------------------------------------------------------------ import ~/.ssh/config
    @Slot()
    def loadImport(self) -> None:
        self.run(lambda: {"importList": tools.import_candidates()}, lambda d: self.set(**d))

    @Slot(list)
    def importConfig(self, names: list) -> None:
        self.run(
            lambda: tools.import_config([str(n) for n in names]),
            lambda done: (self.toast.emit("success", f"Imported {len(done)} connection(s)"), self.refresh()),
            record=("ssh.import", str(len(names))),
        )

    # ------------------------------------------------------------ saved passwords (Secret Service)
    @Slot(str)
    def deleteCredential(self, ref: str) -> None:
        self.run(lambda: CredentialManager().delete(ref), lambda _: self.refresh(), record=("credential.delete", ref))

    # ------------------------------------------------------------ SFTP
    @Slot(str)
    def sftpOpen(self, profile_id: str) -> None:
        def open_() -> dict:
            if self._sftp:
                self._sftp.close()
            self._sftp = None
            sftp = SFTPSession(profiles.get(profile_id))
            sftp.connect()
            self._sftp = sftp
            home = sftp.sftp.normalize(".")
            return {"remote": sftp.listdir(home), "remotePath": home, "sftpFor": profile_id}

        self.run(open_, lambda d: self.set(**d))

    @Slot(str)
    def sftpList(self, path: str) -> None:
        if self._sftp:
            self.run(lambda: {"remote": self._sftp.listdir(path), "remotePath": path}, lambda d: self.set(**d))

    @Slot(str)
    def sftpMkdir(self, path: str) -> None:
        if self._sftp:
            self.run(lambda: self._sftp.mkdir(path), lambda _: self.sftpList(self._data["remotePath"]))

    @Slot(str, str)
    def sftpRename(self, old: str, new: str) -> None:
        if self._sftp:
            self.run(lambda: self._sftp.rename(old, new), lambda _: self.sftpList(self._data["remotePath"]))

    @Slot(str)
    def sftpDelete(self, path: str) -> None:
        if self._sftp:
            self.run(
                lambda: self._sftp.delete(path, confirmed=True),
                lambda _: self.sftpList(self._data["remotePath"]),
                record=("sftp.delete", path),
            )

    def _transfer(self, kind: str, src: str, dst: str) -> None:
        self._transfer_cancel.clear()
        name = Path(src).name

        def work(emit, cancel):
            fn = self._sftp.download if kind == "download" else self._sftp.upload
            args = (src, Path(dst)) if kind == "download" else (Path(src), dst)
            fn(*args, progress=lambda done, total: emit({"done": done, "total": total}), cancel=self._transfer_cancel)
            return name

        def progress(ev):
            self.set(transfers=[{"name": name, "kind": kind, **ev}])

        self.run(
            work,
            lambda _: (self.set(transfers=[]), self.sftpList(self._data["remotePath"])),
            progress=progress,
            record=(f"sftp.{kind}", name),
        )

    @Slot(str, str)
    def sftpDownload(self, remote: str, local_dir: str) -> None:
        if self._sftp:
            self._transfer("download", remote, str(Path(local_dir.replace("file://", "")) / Path(remote).name))

    @Slot(str, str)
    def sftpUpload(self, local_file: str, remote_dir: str) -> None:
        if self._sftp:
            local = local_file.replace("file://", "")
            self._transfer("upload", local, f"{remote_dir.rstrip('/')}/{Path(local).name}")

    @Slot()
    def cancelTransfer(self) -> None:
        self._transfer_cancel.set()

    @Slot()
    def deactivate(self) -> None:
        super().deactivate()
        if self._sftp:  # free the SSH connection when the page is hidden
            self._sftp.close()
            self._sftp = None
            self.set(remote=[], sftpFor="")
