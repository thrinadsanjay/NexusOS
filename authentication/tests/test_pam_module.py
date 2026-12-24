"""The C module end to end: pamtester + pam_wrapper (no system PAM files touched) + a live authd."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

import nexus_auth.server as server_mod
from auth_fixtures import ALICE, Phone, pair
from nexus_auth.server import Server
from nexus_auth.service import Denied

HERE = Path(__file__).resolve().parents[1]
WRAPPER = Path("/usr/lib/x86_64-linux-gnu/libpam_wrapper.so")

pytestmark = pytest.mark.skipif(
    not (
        WRAPPER.exists()
        and shutil.which("pamtester")
        and shutil.which("cc")
        and os.geteuid() == 0
        and Path("/usr/include/security/pam_modules.h").exists()
    ),
    reason="needs root, cc, libpam0g-dev, libpam-wrapper and pamtester",
)


@pytest.fixture(scope="module")
def module_so(tmp_path_factory):
    out = tmp_path_factory.mktemp("pam")
    subprocess.run(["make", "-s", "-C", str(HERE / "pam"), f"OUT={out}"], check=True)
    return out / "pam_nexus.so"


@pytest.fixture
def authd(svc, tmp_path, monkeypatch):
    monkeypatch.setattr(server_mod, "role_for", lambda uid: "root" if uid == 0 else "user")
    path = str(tmp_path / "authd.sock")
    sock = server_mod.listening_socket(path)
    srv = Server(svc, sock, authorize=lambda *a: True)
    threading.Thread(target=srv.serve, daemon=True).start()
    yield path
    srv.stopping.set()
    sock.close()


def pamtester(tmp_path, module_so, socket_path, mode, fallback, user="alice", password=None, timeout=20):
    services = tmp_path / "pam.d"
    services.mkdir(exist_ok=True)
    control = "default=die" if mode == "lock" else "default=ignore"
    service = "kde-fingerprint" if mode == "lock" else "sddm"
    (services / service).write_text(
        f"auth [success=done authinfo_unavail=ignore ignore=ignore {control}] {module_so} mode={mode} "
        f"timeout=10 socket={socket_path}\n"
        f"auth required pam_{fallback}.so\n"
    )
    env = dict(os.environ, LD_PRELOAD=str(WRAPPER), PAM_WRAPPER="1", PAM_WRAPPER_SERVICE_DIR=str(services))
    proc = subprocess.Popen(
        ["pamtester", "-v", service, user, "authenticate"],
        env=env,
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if password is not None:
        proc.stdin.write(password + "\n")
        proc.stdin.flush()
    return proc, password


def finish(proc_and_pw, timeout=20):
    proc, _ = proc_and_pw
    out, _ = proc.communicate(timeout=timeout)
    return proc.returncode, out


def approve_first_pending(svc, phone, deadline=10):
    device = svc.devices.get(phone.device_id)
    end = time.time() + deadline
    while time.time() < end:
        pending = svc.phone_status(device)["pending"]
        if pending:
            svc.phone_approve(device, pending[0]["id"], phone.approve(pending[0]))
            return
        time.sleep(0.05)
    raise AssertionError("no challenge was issued")


def test_lock_screen_unlocks_after_phone_approval(svc, authd, tmp_path, module_so):
    phone = Phone()
    pair(svc, ALICE, phone)
    running = pamtester(tmp_path, module_so, authd, "lock", "deny")
    approve_first_pending(svc, phone)
    code, out = finish(running)
    assert code == 0, out
    assert "Approve on your phone" in out and "successfully authenticated" in out


def test_without_setup_the_module_steps_aside(svc, authd, tmp_path, module_so):
    code, out = finish(pamtester(tmp_path, module_so, authd, "lock", "permit"))
    assert code == 0, out  # unavailable -> ignored -> the next module decides
    code, out = finish(pamtester(tmp_path, module_so, authd, "lock", "deny"))
    assert code != 0


def test_daemon_down_never_blocks_the_password(svc, tmp_path, module_so):
    start = time.time()
    code, out = finish(pamtester(tmp_path, module_so, str(tmp_path / "missing.sock"), "lock", "permit"))
    assert code == 0 and time.time() - start < 5, out


def test_a_user_owned_socket_is_not_trusted(svc, tmp_path, module_so):
    fake = tmp_path / "fake.sock"
    import socket

    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(str(fake))
    s.listen(1)
    os.chown(fake, 1001, 1001)

    def answer():
        conn, _ = s.accept()
        conn.recv(1024)
        conn.sendall(b'{"result":"success"}\n')
        conn.close()

    threading.Thread(target=answer, daemon=True).start()
    code, out = finish(pamtester(tmp_path, module_so, str(fake), "lock", "deny"))
    assert code != 0, out
    s.close()


def test_sign_in_with_typed_password_is_left_to_pam_unix(svc, authd, tmp_path, module_so):
    phone = Phone()
    pair(svc, ALICE, phone)
    code, out = finish(pamtester(tmp_path, module_so, authd, "login", "permit", password="typed"))
    assert code == 0 and "Approve" not in out, out
    assert not svc.waits


def test_sign_in_with_empty_password_waits_for_the_phone(svc, authd, tmp_path, module_so):
    phone = Phone()
    pair(svc, ALICE, phone)
    running = pamtester(tmp_path, module_so, authd, "login", "deny", password="")
    approve_first_pending(svc, phone)
    code, out = finish(running)
    assert code == 0 and "successfully authenticated" in out, out


def test_another_users_phone_cannot_unlock(svc, authd, tmp_path, module_so):
    from auth_fixtures import BOB

    alice_phone, bob_phone = Phone("A"), Phone("B")
    pair(svc, ALICE, alice_phone)
    pair(svc, BOB, bob_phone)
    running = pamtester(tmp_path, module_so, authd, "lock", "deny")
    bob_dev = svc.devices.get(bob_phone.device_id)
    time.sleep(0.5)
    assert svc.phone_status(bob_dev)["pending"] == []
    alice_dev = svc.devices.get(alice_phone.device_id)
    ch = svc.phone_status(alice_dev)["pending"][0]
    with pytest.raises(Denied):
        svc.phone_approve(bob_dev, ch["id"], bob_phone.approve(ch))
    running[0].kill()
    running[0].wait()
