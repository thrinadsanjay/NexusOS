"""SSH Connections page controller: saving sign-in secrets to the wallet and cleaning them up."""

from __future__ import annotations

import importlib.util
import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from nexus_core.ssh import credentials, profiles, tools
from PySide6.QtGui import QGuiApplication

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Tasks:
    def submit(self, fn, done, failed, *_):
        try:
            done(fn())
        except Exception as exc:
            failed(str(exc), "")


class Wallet:
    def __init__(self):
        self.items = {}

    def store(self, ref, kind, secret, label):
        self.items[ref] = secret

    def lookup(self, ref):
        return self.items.get(ref)

    def delete(self, ref):
        self.items.pop(ref, None)


@pytest.fixture
def ctl(tmp_path, monkeypatch):
    QGuiApplication.instance() or QGuiApplication([])
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home" / ".ssh").mkdir(parents=True)
    spec = importlib.util.spec_from_file_location("ssh_ctl", os.path.join(ROOT, "modules", "terminal", "controller.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    wallet = Wallet()
    mod.CredentialManager = lambda: credentials.CredentialManager(backend=wallet)
    c = mod.Controller(Tasks())
    c.wallet = wallet
    return c


BASE = {"name": "srv", "host": "10.0.0.9", "port": 22, "user": "u", "auth": "password", "forwards": [], "options": {}}


def test_password_then_key_then_agent(ctl):
    ctl.saveConnection(json.dumps(BASE), "", "")
    assert "password" in ctl.error and not profiles.list_profiles()
    ctl.saveConnection(json.dumps(BASE), "s3cret", "")
    p = profiles.get("srv")
    assert ctl.wallet.items == {p.credential_ref: "s3cret"} and p.credential_ref == f"ssh-{p.id}"
    assert "s3cret" not in p.model_dump_json()
    # switch to a protected key: the passphrase is remembered, the old password removed
    tools.generate_key("id_t", "", "pp")
    d = {**p.model_dump(), "auth": "key", "key_path": "~/.ssh/id_t", "rememberPassphrase": True}
    ctl.saveConnection(json.dumps(d), "", "pp")
    p = profiles.get("srv")
    assert ctl.wallet.items == {f"sshkey-{p.id}": "pp"} and p.credential_ref == f"sshkey-{p.id}"
    # agent with forwarding: consent recorded, nothing left in the wallet
    d = {**p.model_dump(), "auth": "agent", "agent_forwarding": True}
    ctl.saveConnection(json.dumps(d), "", "")
    p = profiles.get("srv")
    assert p.credential_ref is None and p.agent_forwarding_consent and ctl.wallet.items == {}
    ctl.deleteProfile(p.id)
    assert profiles.list_profiles() == []


def test_delete_removes_its_password(ctl):
    ctl.saveConnection(json.dumps(BASE), "pw", "")
    ctl.deleteProfile(profiles.get("srv").id)
    assert ctl.wallet.items == {}


def test_parse_command_slot(ctl):
    assert ctl.parseCommand("ssh -p 2 a@b.lan")["port"] == 2
    assert "error" in ctl.parseCommand("ssh")
