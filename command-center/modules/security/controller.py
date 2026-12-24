"""Security: firewall, open ports, app protection, SSH, updates and privileges."""

from __future__ import annotations

from nexus_center.base import ModuleController
from nexus_core import agent_client, security
from PySide6.QtCore import Slot


def _load(prompt: bool = False) -> dict:
    fw = security.firewall(prompt=prompt)
    ports = security.ports_with_firewall(fw)
    mac = security.mac_status()
    ssh = security.ssh_status()
    updates = security.updates_status()
    boot = security.boot_and_disk()
    signin = security.signin_status()
    unconfined = security.unconfined_apps()
    tiles = security.posture(fw, ports, mac, ssh, updates, boot)
    tiles.insert(len(tiles) - 1, security.signin_tile(signin))
    return {
        "firewall": fw,
        "ports": ports,
        "mac": mac,
        "ssh": ssh,
        "updates": updates,
        "boot": boot,
        "tiles": tiles,
        "signin": signin,
        "unconfined": unconfined,
        "score": security.score(fw, ports, mac, ssh, updates, boot, signin, unconfined),
        "checks": [c.model_dump() for c in security.overview()],
        "sudoers": security.sudo_members(),
        "helper": agent_client.available(),
    }


class Controller(ModuleController):
    @Slot()
    def refresh(self) -> None:
        self.run(_load, lambda d: self.set(**d))

    @Slot()
    def unlock(self) -> None:
        """Read the firewall with a password prompt (ufw status needs root)."""
        self.run(lambda: _load(prompt=True), lambda d: self.set(**d))

    def _firewall(self, params: dict, label: str) -> None:
        """Firewall changes go through the admin helper (polkit, audited); never ufw from here."""

        def work() -> dict:
            agent_client.call("firewall.set", params, label=label, prompt=True)
            return _load()

        self.run(
            work,
            lambda d: (self.set(**d), self.toast.emit("success", label)),
            record=("security.firewall", label),
            label=label,
        )

    @Slot(int, str, bool)
    def allowPort(self, port: int, proto: str, lan_only: bool) -> None:
        """Add a firewall rule for a listening port: from the local network or from anywhere."""
        where = "the local network" if lan_only else "anywhere"
        self._firewall(
            {"action": "allow", "port": port, "proto": proto, "from_lan_only": lan_only},
            f"Allow {port}/{proto} from {where}",
        )

    @Slot(int, str)
    def deleteRule(self, number: int, text: str) -> None:
        self._firewall({"action": "delete-rule", "number": number, "expect": text}, f"Delete firewall rule {number}")

    @Slot(bool)
    def setFirewall(self, on: bool) -> None:
        self._firewall({"action": "enable" if on else "disable"}, "Turn the firewall " + ("on" if on else "off"))

    @Slot(str)
    def confineApp(self, app_id: str) -> None:
        """Turn AppArmor/SELinux confinement back on for a Nexus application."""
        from nexus_core.apps import lifecycle

        def work() -> dict:
            lifecycle.set_confinement(app_id, False)
            return _load()

        self.run(
            work,
            lambda d: (self.set(**d), self.toast.emit("success", "Confinement is back on")),
            record=("security.confinement", f"Confine {app_id}"),
            label="Turning confinement back on",
        )
