"""Users & Sign-in page controller against a real nexus-authd (socket, service, pairing protocol).

The page's Add phone flow end to end: start pairing (QR), the phone pairs over the real protocol,
the owner compares the code and confirms, the phone appears, gets renamed and revoked. Only the
peer identity (SO_PEERCRED → alice), polkit and the admin helper are stand-ins.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import socket
import sys
import threading

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("cryptography")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(ROOT), "authentication", "tests"))

from PySide6.QtGui import QGuiApplication  # noqa: E402

from auth_fixtures import FakePwd, Phone, decode_qr  # noqa: E402
from nexus_auth import server as server_mod  # noqa: E402
from nexus_auth import service as service_mod  # noqa: E402
from nexus_auth.audit import AuditLog  # noqa: E402
from nexus_auth.service import AuthService, Caller  # noqa: E402

SERVICE = Caller(uid=999, pid=3, role="service")


class Tasks:
    def submit(self, fn, done, failed, *_):
        try:
            done(fn())
        except Exception as exc:
            failed(str(exc), "")


@pytest.fixture
def authd(tmp_path, monkeypatch):
    monkeypatch.setattr(service_mod, "pwd", FakePwd)
    monkeypatch.setattr(server_mod, "peer_creds", lambda conn: (4242, 1001, 1001))  # alice
    svc = AuthService(state=tmp_path / "state", audit=AuditLog(tmp_path / "log" / "audit.jsonl"))
    svc.register_pc(Caller(0, 1, "root"), hashlib.sha256(b"cert").hexdigest())
    path = str(tmp_path / "authd.sock")
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.bind(path)
    sock.listen(8)
    srv = server_mod.Server(svc, sock, authorize=lambda pid, uid, action: True)
    monkeypatch.setattr(server_mod, "service_health", lambda: [{"unit": u, "active": "active"} for u in (
        "nexus-authd.service", "nexus-phone-key.service", "nexus-face-auth.service", "nexus-proximity.service")])  # fmt: skip
    thread = threading.Thread(target=srv.serve, daemon=True)
    thread.start()
    yield svc, path
    srv.stopping.set()
    thread.join(3)


@pytest.fixture
def ctl(authd, monkeypatch):
    QGuiApplication.instance() or QGuiApplication([])
    from nexus_core import auth_client

    monkeypatch.setattr(auth_client, "SOCKET", authd[1])
    monkeypatch.setattr(auth_client, "pam_state", lambda: {"sddm": True, "kde-fingerprint": True})
    spec = importlib.util.spec_from_file_location("users_ctl", os.path.join(ROOT, "modules", "users", "controller.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    agent_calls = []
    monkeypatch.setattr(mod.agent_client, "call", lambda op, params=None, **kw: agent_calls.append((op, params)) or {})
    monkeypatch.setattr(mod.settings, "users", lambda: [])
    c = mod.Controller(Tasks())
    c.agent_calls = agent_calls
    return c


def _qr_payload(svc) -> dict:
    sess = next(iter(svc.pairings.sessions.values()))
    return {"v": 1, "id": sess.id, "s": base64.urlsafe_b64encode(sess.secret).decode().rstrip("="), "fp": svc.pc_id}


def test_add_phone_wizard_end_to_end(ctl, authd):
    svc, _ = authd
    ctl.refresh()
    assert ctl.data["status"]["user"] == "alice" and ctl.data["status"]["devices"] == []

    ctl.startPairing()
    assert not ctl.error, ctl.error
    assert ctl.data["pairing"]["state"] == "waiting"
    rows = ctl.data["qr"]
    assert len(rows) >= 21 and all(len(r) == len(rows) and set(r) <= {"0", "1"} for r in rows)
    # Phone Key is allowed from the local network only
    assert (
        "firewall.set",
        {"action": "allow", "port": 47820, "proto": "tcp", "from_lan_only": True},
    ) in ctl.agent_calls

    # the code the phone gets (QR or Copy code) is exactly what authd issued
    ctl.copyPairingCode()  # no clipboard in a headless test process: must not crash
    qr = decode_qr(ctl.pairingCode())
    assert qr["u"] == "alice" and qr["fp"] == svc.pc_id and qr["p"] == 47820
    phone = Phone("Pixel 8")
    reply = svc.phone_pair(SERVICE, phone.pair_body(qr, True), "192.168.1.20")
    ctl.pollPairing()
    assert ctl.data["pairing"]["state"] == "confirm"
    assert ctl.data["pairing"]["code"] == reply["code"]  # the same 6 digits as on the phone

    ctl.confirmPairing(True)
    assert ctl.data["pairing"]["state"] == "paired"
    devices = ctl.data["status"]["devices"]
    assert [d["name"] for d in devices] == ["Pixel 8"] and devices[0]["user"] == "alice"
    assert "approval_key" not in json.dumps(devices) and "secret" not in json.dumps(devices)

    ctl.rename(devices[0]["id"], "Work phone")
    ctl.setMethod("remote_unlock", True)
    assert ctl.data["status"]["devices"][0]["name"] == "Work phone"
    assert ctl.data["status"]["policy"]["remote_unlock"] is True

    ctl.revoke(devices[0]["id"], "Work phone")
    st = ctl.data["status"]
    assert st["devices"][0]["active"] is False
    assert st["policy"]["remote_unlock"] is False  # nothing left to unlock with
    methods = [(h["method"], h["result"]) for h in ctl.data["history"]]
    assert ("pairing", "paired") in methods
    assert any(r == "revoked" for _, r in methods)


def test_codes_dont_match_cancels(ctl, authd):
    svc, _ = authd
    ctl.startPairing()
    svc.phone_pair(SERVICE, Phone().pair_body(_qr_payload(svc), False), "192.168.1.20")
    ctl.pollPairing()
    ctl.confirmPairing(False)
    assert ctl.data["pairing"]["state"] == "cancelled"
    assert ctl.data["status"]["devices"] == []


def test_password_fallback_cannot_be_switched_off(ctl):
    ctl.setMethod("password_fallback", False)  # not a method the page offers
    ctl.refresh()
    assert ctl.data["status"]["policy"]["password_fallback"] is True


def test_turning_on_a_method_adds_the_pam_lines_when_missing(ctl, monkeypatch):
    from nexus_core import auth_client

    monkeypatch.setattr(auth_client, "pam_state", lambda: {"sddm": False, "kde-fingerprint": False})
    ctl.setMethod("phone_key", True)
    assert ("auth.pam", {"action": "enable"}) in ctl.agent_calls


def test_service_control_only_for_the_four_units(ctl):
    ctl.controlService("ssh.service", "stop")
    ctl.controlService("nexus-face-auth.service", "rm -rf")
    assert ctl.agent_calls == []
    ctl.controlService("nexus-face-auth.service", "restart")
    assert ctl.agent_calls == [("service.control", {"unit": "nexus-face-auth.service", "action": "restart"})]


def test_phone_camera_switch_for_the_whole_computer(ctl):
    ctl.refresh()
    assert ctl.data["camera"] == {"available": False, "port": 0, "streaming": None}
    ctl.setPhoneCamera(True)
    assert not ctl.error, ctl.error
    rule = {"port": 47821, "proto": "tcp", "from_lan_only": True}
    assert ("service.control", {"unit": "nexus-phone-camera.service", "action": "enable"}) in ctl.agent_calls
    assert ("service.control", {"unit": "nexus-phone-camera.service", "action": "start"}) in ctl.agent_calls
    assert ("firewall.set", {"action": "allow", **rule}) in ctl.agent_calls  # local network only
    ctl.agent_calls.clear()
    ctl.setPhoneCamera(False)
    assert ctl.agent_calls == [
        ("service.control", {"unit": "nexus-phone-camera.service", "action": "stop"}),
        ("service.control", {"unit": "nexus-phone-camera.service", "action": "disable"}),
        ("firewall.set", {"action": "delete-allow", **rule}),
    ]


def test_install_button_installs_only_nexus_auth(ctl):
    ctl.installAuth()
    assert ctl.agent_calls == [("apt.install", {"packages": ["nexus-auth"]})]


def test_phone_camera_start_failure_shows_the_services_reason(ctl, monkeypatch):
    from nexus_core.errors import NexusError

    def call(op, params=None, **kw):
        ctl.agent_calls.append((op, params))
        if params and params.get("action") == "start" and params.get("unit") == "nexus-phone-camera.service":
            raise NexusError("Job for nexus-phone-camera.service failed because the control process exited")
        return {}

    from nexus_core import agent_client, logs

    monkeypatch.setattr(agent_client, "call", call)
    monkeypatch.setattr(
        logs,
        "journal",
        lambda *a, **k: (
            "Dec 31 nexus-phone-camera[9]: nexus.phone-camera: the v4l2loopback kernel module is missing: "
            "sudo apt install linux-modules-v4l2loopback-generic\n"
        ),
    )
    ctl.setPhoneCamera(True)
    assert "v4l2loopback kernel module is missing" in ctl.error
    assert ("service.control", {"unit": "nexus-phone-camera.service", "action": "disable"}) in ctl.agent_calls
