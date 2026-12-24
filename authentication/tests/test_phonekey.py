"""Phone Key over real HTTPS: pinned certificate, pairing, signed requests, approval, remote unlock."""

from __future__ import annotations

import hashlib
import http.client
import json
import socket
import ssl
import threading
import time

import pytest

import nexus_auth.server as server_mod
from auth_fixtures import ALICE, BOB, Phone, decode_qr
from nexus_auth import phonekey
from nexus_auth.server import Server
from nexus_auth.service import PamWait


@pytest.fixture
def stack(svc, tmp_path, monkeypatch):
    monkeypatch.setattr(server_mod, "role_for", lambda uid: "root")
    authd_path = str(tmp_path / "authd.sock")
    sock = server_mod.listening_socket(authd_path)
    srv = Server(svc, sock, authorize=lambda *a: True)
    threading.Thread(target=srv.serve, daemon=True).start()
    cert, key, fp = phonekey.ensure_certificate(tmp_path / "pk")
    authd = phonekey.Authd(authd_path)
    assert authd.call("register_pc", {"pc_id": fp})["ok"]
    https = phonekey.PhoneKeyServer(("127.0.0.1", 0), phonekey.tls_context(cert, key), authd)
    threading.Thread(target=https.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
    yield https.server_address[1], fp
    https.shutdown()
    srv.stopping.set()
    sock.close()


class PinnedClient:
    """What the app does: TLS with no CA, then compare the server certificate's SHA-256."""

    def __init__(self, port: int, pin: str) -> None:
        self.port, self.pin = port, pin

    def request(self, method: str, path: str, body: dict | None = None, headers: dict | None = None):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE  # trust comes from the pin below, checked before sending anything
        conn = http.client.HTTPSConnection("127.0.0.1", self.port, context=ctx, timeout=10)
        conn.connect()
        der = conn.sock.getpeercert(binary_form=True)
        if hashlib.sha256(der).hexdigest() != self.pin:
            conn.close()
            raise ssl.SSLError("certificate does not match the paired computer")
        data = json.dumps(body).encode() if body is not None else b""
        conn.request(method, path, body=data, headers={"Content-Type": "application/json", **(headers or {})})
        resp = conn.getresponse()
        out = json.loads(resp.read())
        conn.close()
        return resp.status, out

    def signed(self, phone: Phone, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else b""
        return self.request(method, path, body, phone.headers(method, path, data))


def https_pair(svc, client, caller, phone):
    qr = decode_qr(svc.pair_start(caller, ["127.0.0.1"], client.port)["qr"])
    assert qr["fp"] == client.pin
    status, reply = client.request("POST", "/v1/pair", phone.pair_body(qr))
    assert status == 200, reply
    code = reply["result"]["code"]
    assert svc.pair_status(caller, qr["id"])["code"] == code  # the two screens show the same code
    svc.pair_confirm(caller, qr["id"], True)
    from nexus_auth import pairing

    mac = pairing.proof(__import__("nexus_auth.keys", fromlist=["b64d"]).b64d(qr["s"]), b"status\n" + qr["id"].encode())
    status, reply = client.request("POST", "/v1/pair/status", {"id": qr["id"], "mac": mac})
    assert reply["result"]["state"] == "paired"
    phone.device_id = reply["result"]["device_id"]


def test_pairing_and_unlock_over_https(svc, stack):
    port, fp = stack
    client = PinnedClient(port, fp)
    phone = Phone()
    https_pair(svc, client, ALICE, phone)
    wait = svc.pam_begin(server_mod.Caller(0, 1, "root"), "alice", "kde-fingerprint")
    assert isinstance(wait, PamWait)
    result = {}
    t = threading.Thread(target=lambda: result.setdefault("m", list(svc.pam_wait(wait, tick=0.02))))
    t.start()
    status, st = client.signed(phone, "GET", "/v1/status")
    assert status == 200 and st["result"]["locked"] is True
    ch = st["result"]["pending"][0]
    assert ch["pc_id"] == fp and ch["user"] == "alice"
    status, r = client.signed(phone, "POST", "/v1/approve", {"challenge": ch["id"], "signature": phone.approve(ch)})
    assert status == 200 and r["result"]["state"] == "approved", r
    t.join(2)
    assert wait.result == "success"


def test_unsigned_and_unknown_requests_are_refused(svc, stack):
    port, fp = stack
    client = PinnedClient(port, fp)
    assert client.request("GET", "/v1/status")[0] == 403
    assert client.request("GET", "/admin")[0] == 404
    assert client.request("POST", "/v1/pair", {"id": "nope"})[0] in (400, 403)


def test_wrong_pin_is_detected_by_the_phone(stack):
    port, _ = stack
    with pytest.raises(ssl.SSLError):
        PinnedClient(port, "0" * 64).request("GET", "/v1/status")


def test_remote_unlock_over_https(svc, stack):
    port, fp = stack
    client = PinnedClient(port, fp)
    phone = Phone()
    https_pair(svc, client, ALICE, phone)
    status, r = client.signed(phone, "POST", "/v1/unlock", {})
    assert status == 403 and "off" in r["error"]
    svc.set_policy(ALICE, {"remote_unlock": True})
    status, r = client.signed(phone, "POST", "/v1/unlock", {})
    assert status == 200 and r["result"]["session"] == "remote"
    ch = r["result"]
    status, r = client.signed(phone, "POST", "/v1/approve", {"challenge": ch["id"], "signature": phone.approve(ch)})
    assert r["result"]["state"] == "waking"
    # replaying the same signed approval fails
    status, r = client.signed(phone, "POST", "/v1/approve", {"challenge": ch["id"], "signature": phone.approve(ch)})
    assert status == 403 and "used" in r["error"]


def test_two_users_two_phones_each_limited_to_its_account(svc, stack):
    port, fp = stack
    client = PinnedClient(port, fp)
    pa, pb = Phone("Alice's Pixel"), Phone("Bob's Galaxy")
    https_pair(svc, client, ALICE, pa)
    https_pair(svc, client, BOB, pb)
    _, sa = client.signed(pa, "GET", "/v1/status")
    _, sb = client.signed(pb, "GET", "/v1/status")
    assert sa["result"]["user"] == "alice" and sb["result"]["user"] == "bob"
    wait = svc.pam_begin(server_mod.Caller(0, 1, "root"), "bob", "kde-fingerprint")
    _, sa = client.signed(pa, "GET", "/v1/status")
    assert sa["result"]["pending"] == []
    _, sb = client.signed(pb, "GET", "/v1/status")
    ch = sb["result"]["pending"][0]
    status, r = client.signed(pa, "POST", "/v1/approve", {"challenge": ch["id"], "signature": pa.approve(ch)})
    assert status == 403
    status, r = client.signed(pb, "POST", "/v1/approve", {"challenge": ch["id"], "signature": pb.approve(ch)})
    assert status == 200
    list(svc.pam_wait(wait, tick=0.02))
    assert wait.result == "success" and wait.device == "Bob's Galaxy"
    # revoke Bob's phone: its next request fails at once
    svc.revoke(BOB, pb.device_id)
    assert client.signed(pb, "GET", "/v1/status")[0] == 403


def test_public_addresses_are_refused():
    assert phonekey.allowed_peer("192.168.1.4") and phonekey.allowed_peer("::ffff:10.0.0.2")
    assert not phonekey.allowed_peer("8.8.8.8") and not phonekey.allowed_peer("2001:4860::1")


def test_certificate_and_key_permissions(tmp_path):
    cert, key, fp = phonekey.ensure_certificate(tmp_path / "pk")
    assert oct(key.stat().st_mode & 0o777) == "0o600" and len(fp) == 64
    assert phonekey.ensure_certificate(tmp_path / "pk")[2] == fp  # stable across restarts
    _ = socket, time
