"""Applications page: copying sign-in details puts passwords on the clipboard with KDE's
password-manager hint (Klipper does not keep them) and never into the page data."""

from __future__ import annotations

import importlib.util
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from PySide6.QtGui import QGuiApplication

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DETAILS = {
    "username": "admin",
    "password": "test-admin-Pw1",
    "first_run_only": True,
    "extra": [{"label": "Gateway password", "value": "test-gate-Pw2"}],
}


class Tasks:
    def submit(self, fn, done, failed, *_):
        done(fn())


@pytest.fixture
def ctl(monkeypatch):
    QGuiApplication.instance() or QGuiApplication([])
    path = os.path.join(ROOT, "modules", "applications", "controller.py")
    spec = importlib.util.spec_from_file_location("apps_ctl", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod.lifecycle, "signin", lambda app_id: dict(DETAILS) if app_id == "cloud-desktop" else None)
    c = mod.Controller(Tasks())
    c.toasts = []
    c.toast.connect(lambda sev, msg: c.toasts.append((sev, msg)))
    return c


def _clipboard():
    mime = QGuiApplication.clipboard().mimeData()
    return mime.text(), bytes(mime.data("x-kde-passwordManagerHint"))


def test_copy_password_carries_the_secret_hint(ctl):
    ctl.copySignIn("cloud-desktop", "password")
    assert _clipboard() == ("test-admin-Pw1", b"secret")
    ctl.copySignIn("cloud-desktop", "extra:0")
    assert _clipboard() == ("test-gate-Pw2", b"secret")
    assert ctl.toasts == [("success", "Password copied"), ("success", "Gateway password copied")]
    assert "test-admin-Pw1" not in repr(ctl._data)  # nothing kept in the page's data


def test_copy_username_is_plain(ctl):
    ctl.copySignIn("cloud-desktop", "username")
    assert _clipboard() == ("admin", b"")


def test_unknown_fields_and_apps(ctl):
    ctl.copySignIn("cloud-desktop", "extra:7")
    ctl.copySignIn("cloud-desktop", "nonsense")
    assert ctl.toasts == []
    ctl.copySignIn("ollama", "password")
    assert ctl.toasts[-1][0] == "error"
    assert ctl.signIn("ollama") == {}
