"""nexus-authd core: policy, pairing, challenges, PAM waits, revocation, proximity, audit."""

from __future__ import annotations

import json
import threading
import time

import pytest

from auth_fixtures import ALICE, BOB, ROOT, SERVICE, Phone, decode_qr, pair
from nexus_auth import keys
from nexus_auth.challenges import ChallengeBook, VerifyError
from nexus_auth.policy import Enrollment, Policy, effective
from nexus_auth.ratelimit import RateLimiter
from nexus_auth.service import Denied, PamWait, proximity_token


# ---------------------------------------------------------------- policy
def test_policy_defaults_follow_the_spec():
    p = Policy()
    assert p.face is False and p.phone_key is True and p.proximity is False and p.remote_unlock is False
    assert p.password_fallback is True and p.to_dict()["password_fallback"] is True


def test_password_can_never_be_turned_off():
    with pytest.raises(ValueError, match="password"):
        Policy().update({"password_fallback": False})


def test_policy_rejects_unknown_and_bad_values():
    with pytest.raises(ValueError, match="unknown"):
        Policy().update({"unlock_with_bluetooth": True})
    with pytest.raises(ValueError):
        Policy().update({"face": "yes"})
    with pytest.raises(ValueError):
        Policy().update({"camera": "/etc/shadow"})
    assert Policy().update({"face_threshold": 5}).face_threshold == 0.70


def test_methods_only_count_once_set_up_and_proximity_never_unlocks():
    p = Policy(face=True, proximity=True, remote_unlock=True)
    none = effective(p, Enrollment(), "lock")
    assert not none["face"] and not none["phone_key"] and not none["remote_unlock"] and not none["proximity_wake"]
    full = effective(p, Enrollment(face_samples=2, phones=1, proximity_phones=1), "lock")
    assert full["face"] and full["phone_key"] and full["remote_unlock"] and full["proximity_wake"]
    assert full["proximity_unlock"] is False
    assert effective(Policy(sign_in=False), Enrollment(phones=1), "login")["phone_key"] is False


def test_cannot_enable_methods_before_setup(svc):
    for change, msg in (({"face": True}, "enroll"), ({"proximity": True}, "pair"), ({"remote_unlock": True}, "pair")):
        with pytest.raises(ValueError, match=msg):
            svc.set_policy(ALICE, change)


def test_users_manage_only_their_own_account(svc):
    with pytest.raises(Denied):
        svc.set_policy(ALICE, {"sign_in": False}, uid=1002)
    with pytest.raises(Denied):
        svc.status(BOB, uid=1001)
    svc.set_policy(ROOT, {"sign_in": False}, uid=1002)  # the admin helper may
    assert svc.policy(1002).sign_in is False
    with pytest.raises(Denied):
        svc.status(ALICE, uid=1)  # system accounts are not managed


# ---------------------------------------------------------------- pairing
def test_pairing_registers_phone_to_one_account(svc):
    phone = Phone()
    device_id = pair(svc, ALICE, phone)
    status = svc.status(ALICE)
    assert [d["id"] for d in status["devices"]] == [device_id]
    assert status["devices"][0]["user"] == "alice"
    assert svc.status(BOB)["devices"] == []
    text = json.dumps(status)
    assert phone.spki(phone.approval) not in text and keys.b64e(phone.proximity_secret) not in text
    assert "proximity_sealed" not in text


def test_pairing_rejects_wrong_secret_and_foreign_keys(svc):
    phone = Phone()
    qr = decode_qr(svc.pair_start(ALICE, ["10.0.0.2"], 47820)["qr"])
    body = phone.pair_body(qr)
    body["mac"] = keys.b64e(b"\0" * 32)
    with pytest.raises(ValueError, match="proof"):
        svc.phone_pair(SERVICE, body, "10.0.0.3")
    qr = decode_qr(svc.pair_start(ALICE, ["10.0.0.2"], 47820)["qr"])
    body = phone.pair_body(qr)
    body["approval_sig"] = phone.sign(Phone().approval, b"x")  # can't prove possession
    with pytest.raises(ValueError, match="signature"):
        svc.phone_pair(SERVICE, body, "10.0.0.3")


def test_same_phone_cannot_pair_with_two_accounts(svc):
    phone = Phone()
    pair(svc, ALICE, phone)
    qr = decode_qr(svc.pair_start(BOB, ["10.0.0.2"], 47820)["qr"])
    svc.phone_pair(SERVICE, phone.pair_body(qr), "10.0.0.3")
    with pytest.raises(ValueError, match="another account"):
        svc.pair_confirm(BOB, qr["id"], True)
    assert svc.status(BOB)["devices"] == []


def test_pairing_belongs_to_the_user_who_started_it(svc):
    qr = decode_qr(svc.pair_start(ALICE, ["10.0.0.2"], 47820)["qr"])
    with pytest.raises(Denied):
        svc.pair_status(BOB, qr["id"])
    with pytest.raises(Denied):
        svc.pair_confirm(BOB, qr["id"], True)


def test_declined_code_does_not_register(svc):
    phone = Phone()
    qr = decode_qr(svc.pair_start(ALICE, ["10.0.0.2"], 47820)["qr"])
    svc.phone_pair(SERVICE, phone.pair_body(qr), "10.0.0.3")
    assert svc.pair_confirm(ALICE, qr["id"], False)["state"] == "cancelled"
    assert svc.status(ALICE)["devices"] == []


def test_users_cannot_call_phone_side_operations(svc):
    with pytest.raises(Denied):
        svc.phone_pair(ALICE, {}, "x")
    with pytest.raises(Denied):
        svc.register_pc(ALICE, "0" * 64)


# ---------------------------------------------------------------- challenges
def _device(svc, caller=ALICE, name="Pixel 8"):
    phone = Phone(name)
    pair(svc, caller, phone)
    return phone, svc.devices.get(phone.device_id)


def test_challenge_verify_checks_every_binding(svc):
    phone, device = _device(svc)
    book = ChallengeBook()
    ch = book.issue(pc_id="a" * 64, pc_name="pc", device=device, session="lock")
    sig = phone.approve(ch.public())
    with pytest.raises(VerifyError, match="another computer"):
        book.verify(ch.id, device, sig, pc_id="b" * 64)
    with pytest.raises(VerifyError, match="bad signature"):
        book.verify(ch.id, device, phone.sign(phone.device, ch.canonical()), pc_id="a" * 64)  # wrong key
    assert book.verify(ch.id, device, sig, pc_id="a" * 64).id == ch.id
    with pytest.raises(VerifyError, match="already used"):
        book.verify(ch.id, device, sig, pc_id="a" * 64)


def test_challenge_expires():
    now = [1000.0]
    book = ChallengeBook(clock=lambda: now[0])
    phone = Phone()
    from nexus_auth.devices import Device

    device = Device(
        id="0" * 16,
        uid=1001,
        user="alice",
        name="p",
        platform="a",
        device_key=phone.spki(phone.device),
        approval_key=phone.spki(phone.approval),
        paired_at=0,
    )
    ch = book.issue(pc_id="a" * 64, pc_name="pc", device=device, session="lock")
    now[0] += 61
    with pytest.raises(VerifyError, match="expired"):
        book.verify(ch.id, device, phone.approve(ch.public()), pc_id="a" * 64)


def test_signed_request_freshness_and_replay(svc):
    phone, _ = _device(svc)
    h = phone.headers("GET", "/v1/status")
    assert svc.authenticate_request(h, "GET", "/v1/status", b"").id == phone.device_id
    with pytest.raises(Denied, match="replayed"):
        svc.authenticate_request(h, "GET", "/v1/status", b"")
    with pytest.raises(Denied, match="clock"):
        svc.authenticate_request(phone.headers("GET", "/v1/status", ts=time.time() - 600), "GET", "/v1/status", b"")
    h = phone.headers("POST", "/v1/approve", b'{"a":1}')
    with pytest.raises(Denied, match="signature"):
        svc.authenticate_request(h, "POST", "/v1/approve", b'{"a":2}')  # body swapped


# ---------------------------------------------------------------- PAM waits
def _begin(svc, user="alice", service="kde-fingerprint", caller=ROOT) -> PamWait:
    wait = svc.pam_begin(caller, user, service)
    assert isinstance(wait, PamWait), wait
    return wait


def _run(svc, wait):
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("msgs", list(svc.pam_wait(wait, tick=0.02))))
    t.start()
    return t, out


def test_nothing_set_up_means_unavailable(svc):
    assert svc.pam_begin(ROOT, "alice", "kde-fingerprint") == {"result": "unavailable", "reason": "no method set up"}
    assert svc.pam_begin(ROOT, "alice", "sudo")["result"] == "unavailable"


def test_pam_caller_must_be_root_or_the_user(svc):
    _device(svc)
    with pytest.raises(Denied):
        svc.pam_begin(BOB, "alice", "kde-fingerprint")
    assert isinstance(svc.pam_begin(ALICE, "alice", "kde-fingerprint"), PamWait)


def test_phone_approval_unlocks_through_pam(svc):
    phone, device = _device(svc)
    wait = _begin(svc)
    t, out = _run(svc, wait)
    pending = svc.phone_status(device)["pending"]
    assert len(pending) == 1 and pending[0]["user"] == "alice" and pending[0]["session"] == "lock"
    assert svc.phone_approve(device, pending[0]["id"], phone.approve(pending[0]))["state"] == "approved"
    t.join(2)
    assert wait.result == "success" and wait.method == "phone_key"
    assert "Approve on your phone" in out["msgs"]
    hist = svc.history(ALICE)
    assert hist[0]["result"] == "allowed" and hist[0]["method"] == "phone_key" and hist[0]["device"] == "Pixel 8"


def test_one_users_phone_never_authenticates_another(svc):
    phone_a, dev_a = _device(svc, ALICE, "Alice phone")
    phone_b, dev_b = _device(svc, BOB, "Bob phone")
    wait = _begin(svc, "alice")
    t, _ = _run(svc, wait)
    assert svc.phone_status(dev_b)["pending"] == []  # Bob's phone doesn't even see Alice's request
    ch = svc.phone_status(dev_a)["pending"][0]
    with pytest.raises(Denied, match="another device"):
        svc.phone_approve(dev_b, ch["id"], phone_b.approve(ch))
    with pytest.raises(Denied, match="bad signature"):
        svc.phone_approve(dev_a, ch["id"], phone_b.approve(ch))  # Bob's key on Alice's device id
    svc.pam_cancel(wait)
    t.join(2)
    assert wait.result != "success"


def test_revocation_takes_effect_immediately(svc):
    phone, device = _device(svc)
    wait = _begin(svc)
    t, _ = _run(svc, wait)
    ch = svc.phone_status(device)["pending"][0]
    svc.revoke(ALICE, phone.device_id)
    revoked = svc.devices.get(phone.device_id)
    with pytest.raises(Denied):
        svc.phone_approve(revoked, ch["id"], phone.approve(ch))
    with pytest.raises(Denied, match="revoked"):
        svc.authenticate_request(phone.headers("GET", "/v1/status"), "GET", "/v1/status", b"")
    svc.pam_cancel(wait)
    t.join(2)
    assert svc.pam_begin(ROOT, "alice", "kde-fingerprint")["result"] == "unavailable"


def test_wait_times_out_without_approval(svc, monkeypatch):
    import nexus_auth.service as service_mod

    monkeypatch.setattr(service_mod, "LOCK_WAIT", 0.2)
    _device(svc)
    wait = _begin(svc)
    list(svc.pam_wait(wait, tick=0.02))
    assert wait.result == "timeout"


def test_declining_on_the_phone_is_audited(svc):
    _, device = _device(svc)
    wait = _begin(svc)
    t, _ = _run(svc, wait)
    ch = svc.phone_status(device)["pending"][0]
    svc.phone_deny(device, ch["id"])
    svc.pam_cancel(wait)
    t.join(2)
    assert any(h["reason"] == "declined on phone" for h in svc.history(ALICE))


# ---------------------------------------------------------------- remote unlock
def test_remote_unlock_needs_opt_in_and_a_lock(svc):
    phone, device = _device(svc)
    with pytest.raises(Denied, match="off"):
        svc.phone_unlock_request(device)
    svc.set_policy(ALICE, {"remote_unlock": True})
    svc.is_locked = lambda uid: False
    with pytest.raises(Denied, match="not locked"):
        svc.phone_unlock_request(device)


def test_remote_unlock_grant_is_consumed_by_the_lock_screen_pam_stack(svc):
    phone, device = _device(svc)
    svc.set_policy(ALICE, {"remote_unlock": True})
    events = svc.watch(ALICE)
    ch = svc.phone_unlock_request(device)
    assert ch["session"] == "remote" and ch["user"] == "alice"
    assert svc.phone_approve(device, ch["id"], phone.approve(ch))["state"] == "waking"
    assert events.get(timeout=1)["event"] == "wake"
    wait = _begin(svc)  # the woken greeter starts its non-interactive stack
    list(svc.pam_wait(wait, tick=0.02))
    assert wait.result == "success" and wait.method == "remote_unlock"
    wait2 = _begin(svc)  # the grant is single-use
    svc.pam_cancel(wait2)
    assert wait2.result == "cancelled"


def test_remote_grant_is_not_usable_at_the_sign_in_screen(svc):
    phone, device = _device(svc)
    svc.set_policy(ALICE, {"remote_unlock": True})
    ch = svc.phone_unlock_request(device)
    svc.phone_approve(device, ch["id"], phone.approve(ch))
    wait = _begin(svc, service="sddm")
    svc.pam_cancel(wait)
    assert wait.result == "cancelled"


# ---------------------------------------------------------------- proximity
def test_proximity_token_marks_phone_near_but_never_authenticates(svc):
    phone, device = _device(svc)
    svc.set_policy(ALICE, {"proximity": True})
    token = proximity_token(phone.proximity_secret, int(time.time() // 30)).hex()
    assert svc.proximity_seen(SERVICE, token, -58) == phone.device_id
    st = svc.status(ALICE)
    assert st["devices"][0]["near"] and st["devices"][0]["rssi"] == -58
    assert st["effective"]["lock"]["proximity_unlock"] is False
    assert svc.proximity_seen(SERVICE, proximity_token(phone.proximity_secret, 5).hex(), -50) is None  # old token
    assert svc.proximity_seen(SERVICE, "00" * 16, -50) is None
    with pytest.raises(Denied):
        svc.proximity_seen(ALICE, token, -50)


def test_proximity_needs_the_owner_opt_in(svc):
    phone, _ = _device(svc)
    token = proximity_token(phone.proximity_secret, int(time.time() // 30)).hex()
    assert svc.proximity_seen(SERVICE, token, -58) is None


# ---------------------------------------------------------------- audit and limits
def test_audit_never_contains_secrets(svc, tmp_path):
    phone, device = _device(svc)
    wait = _begin(svc)
    t, _ = _run(svc, wait)
    ch = svc.phone_status(device)["pending"][0]
    sig = phone.approve(ch)
    svc.phone_approve(device, ch["id"], sig)
    t.join(2)
    text = (tmp_path / "log" / "audit.jsonl").read_text()
    for secret in (sig, ch["nonce"], phone.spki(phone.approval), keys.b64e(phone.proximity_secret)):
        assert secret not in text
    svc.audit.record(user="alice", uid=1001, method="pam", result="info", reason="password=hunter2")
    assert "hunter2" not in (tmp_path / "log" / "audit.jsonl").read_text()


def test_state_files_are_root_only(svc):
    _device(svc)
    for path in svc.state.rglob("*"):
        mode = path.stat().st_mode & 0o777
        assert mode & 0o077 == 0, (path, oct(mode))


def test_rate_limiter_locks_out():
    now = [0.0]
    rl = RateLimiter(limit=2, window=10, lockout=30, clock=lambda: now[0])
    assert rl.allow("k") and rl.allow("k") and not rl.allow("k")
    now[0] = 15
    assert not rl.allow("k")
    now[0] = 31
    assert rl.allow("k")
