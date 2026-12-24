"""nexus-authd socket protocol: roles from SO_PEERCRED, polkit gate, streamed PAM waits."""

from __future__ import annotations

import base64
import json
import socket
import threading

import pytest

import nexus_auth.server as server_mod
from auth_fixtures import ALICE, Phone, pair
from nexus_auth.server import Server


@pytest.fixture
def running(svc, tmp_path, monkeypatch):
    role = {"value": "root"}
    uid = {"value": 0}
    real_peer = server_mod.peer_creds
    monkeypatch.setattr(server_mod, "peer_creds", lambda c: (real_peer(c)[0], uid["value"], 0))
    monkeypatch.setattr(server_mod, "role_for", lambda u: role["value"])
    allowed = {"value": True}
    path = str(tmp_path / "authd.sock")
    sock = server_mod.listening_socket(path)
    srv = Server(svc, sock, authorize=lambda pid, u, action: allowed["value"])
    t = threading.Thread(target=srv.serve, daemon=True)
    t.start()
    yield path, role, uid, allowed
    srv.stopping.set()
    sock.close()


def call(path, request):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(5)
        s.connect(path)
        s.sendall(json.dumps(request).encode() + b"\n")
        return json.loads(s.makefile("rb").readline())


def test_user_reads_own_status_and_needs_polkit_to_change(running, svc):
    path, role, uid, allowed = running
    role["value"], uid["value"] = "user", 1001
    st = call(path, {"op": "status"})
    assert st["ok"] and st["result"]["user"] == "alice"
    allowed["value"] = False
    r = call(path, {"op": "set_policy", "args": {"changes": {"sign_in": False}}})
    assert not r["ok"] and r["denied"]
    allowed["value"] = True
    assert call(path, {"op": "set_policy", "args": {"changes": {"sign_in": False}}})["ok"]
    assert svc.policy(1001).sign_in is False


def test_other_accounts_need_the_admin_action(running):
    path, role, uid, allowed = running
    role["value"], uid["value"] = "user", 1001
    allowed["value"] = False
    assert call(path, {"op": "status", "args": {"uid": 1002}})["denied"]
    allowed["value"] = True
    assert call(path, {"op": "status", "args": {"uid": 1002}})["result"]["user"] == "bob"


def test_users_cannot_use_service_operations(running):
    path, role, uid, _ = running
    role["value"], uid["value"] = "user", 1001
    r = call(path, {"op": "register_pc", "args": {"pc_id": "0" * 64}})
    assert not r["ok"]
    r = call(path, {"op": "phone", "args": {"method": "GET", "path": "/v1/status"}})
    assert not r["ok"]


def test_bad_requests_are_rejected(running):
    path, *_ = running
    assert call(path, {"op": "nope"})["error"] == "unknown operation"
    assert not call(path, {"op": "status", "args": {"uid": True}})["ok"]


def test_pam_stream_succeeds_after_phone_approval(running, svc):
    path, role, uid, _ = running
    phone = Phone()
    pair(svc, ALICE, phone)
    role["value"], uid["value"] = "user", 1001  # kscreenlocker runs as the user
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(5)
        s.connect(path)
        s.sendall(json.dumps({"op": "pam", "user": "alice", "service": "kde-fingerprint"}).encode() + b"\n")
        reader = s.makefile("rb")
        assert json.loads(reader.readline())["info"] == "Approve on your phone"
        # The phone, through the Phone Key service relay:
        role["value"], uid["value"] = "service", 999
        h = phone.headers("GET", "/v1/status")
        st = call(path, {"op": "phone", "args": {"method": "GET", "path": "/v1/status", "headers": h, "body": ""}})
        ch = st["result"]["pending"][0]
        body = json.dumps({"challenge": ch["id"], "signature": phone.approve(ch)}).encode()
        h = phone.headers("POST", "/v1/approve", body)
        r = call(
            path,
            {
                "op": "phone",
                "args": {
                    "method": "POST",
                    "path": "/v1/approve",
                    "headers": h,
                    "body": base64.b64encode(body).decode(),
                },
            },
        )
        assert r["ok"], r
        assert json.loads(reader.readline()) == {"result": "success", "method": "phone_key"}


def test_pam_for_someone_else_is_refused(running, svc):
    path, role, uid, _ = running
    pair(svc, ALICE, Phone())
    role["value"], uid["value"] = "user", 1002
    assert call(path, {"op": "pam", "user": "alice", "service": "kde-fingerprint"})["result"] == "unavailable"


def test_closing_the_socket_cancels_the_wait(running, svc):
    path, *_ = running
    pair(svc, ALICE, Phone())
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.connect(path)
        s.sendall(json.dumps({"op": "pam", "user": "alice", "service": "kde-fingerprint"}).encode() + b"\n")
        s.makefile("rb").readline()
    import time

    for _ in range(50):
        if not svc.waits:
            break
        time.sleep(0.05)
    assert not svc.waits
