"""Users & Sign-in accounts (Phase 6): validation, rendering, parsing and the agent's guard rails.

The commands that change accounts (useradd, chpasswd, usermod, userdel, pam-auth-update) are
faked here; scripts/validation/integration-container.sh runs them for real as root in a
throwaway Ubuntu 26.04 container.
"""

from __future__ import annotations

import os
import stat
import textwrap
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from nexus_agent import ops, users_ops
from nexus_core import accounts
from nexus_core.errors import NexusError, ValidationError
from nexus_core.redact import redact
from pydantic import ValidationError as PydanticError


def _ok(stdout: str = "", code: int = 0, stderr: str = ""):
    return SimpleNamespace(ok=code == 0, returncode=code, stdout=stdout, stderr=stderr)


def _ctx(uid: int = 1000, events: list | None = None) -> ops.Context:
    return ops.Context((events.append if events is not None else (lambda e: None)), threading.Event(), uid)


# ------------------------------------------------------------------ validation
@pytest.mark.parametrize("name", ["alex", "a", "build_bot", "x-1", "_svc"])
def test_valid_usernames(name):
    assert accounts.validate_username(name) == name


@pytest.mark.parametrize("name", ["", "Alex", "1abc", "a b", "root", "docker", "sudo", "a" * 33, "al:ex", "../x"])
def test_invalid_usernames(name):
    with pytest.raises(ValidationError):
        accounts.validate_username(name)


@pytest.mark.parametrize("text", ["a:b", "a,b", "x\ny", "a=b"])
def test_full_name_rejects_gecos_separators(text):
    with pytest.raises(ValidationError):
        accounts.validate_full_name(text)


def test_password_rejects_line_breaks():
    with pytest.raises(ValidationError):
        accounts.validate_password("abc\ndef")
    assert accounts.validate_password("pässwörd: with colon") == "pässwörd: with colon"


def test_docker_and_sudo_are_never_offered_as_groups():
    assert "docker" not in accounts.OPTIONAL_GROUPS and "sudo" not in accounts.OPTIONAL_GROUPS
    with pytest.raises(PydanticError):
        users_ops.UpdateParams(name="alex", groups=["docker"])
    with pytest.raises(PydanticError):
        users_ops.CreateParams(name="alex", password="x" * 10, groups=["shadow"])


def test_create_params_reject_unknown_fields_and_bad_names():
    with pytest.raises(PydanticError):
        users_ops.CreateParams(name="alex", password="pw12345678", uid=0)
    with pytest.raises((PydanticError, ValidationError)):
        users_ops.CreateParams(name="root", password="pw12345678")


# ------------------------------------------------------------------ rendering and parsing
def test_pwquality_and_faillock_text():
    p = accounts.Policy(min_length=12, min_classes=3, lockout_attempts=5, lockout_minutes=15)
    q = accounts.pwquality_text(p)
    assert "minlen = 12" in q and "minclass = 3" in q
    existing = "# comment kept\n# deny = 3\nsilent\nunlock_time = 600\n"
    f = accounts.faillock_text(existing, p)
    assert "# comment kept" in f and "silent" in f
    assert "deny = 5" in f and "unlock_time = 900" in f
    assert f.count("deny =") == 1 and f.count("unlock_time") == 1
    assert accounts.faillock_text(f, p) == f  # idempotent


def test_policy_bounds():
    with pytest.raises(PydanticError):
        accounts.Policy(min_length=4)
    with pytest.raises(PydanticError):
        accounts.Policy(lockout_attempts=99)


def test_parse_sessions_keeps_people_only():
    text = textwrap.dedent(
        """\
        Id=3
        Name=alice
        User=1000
        Class=user
        Type=wayland
        State=active
        Active=yes
        Remote=no
        Seat=seat0

        Id=c1
        Name=sddm
        User=110
        Class=greeter
        Type=x11

        Id=7
        Name=bob
        User=1001
        Class=user
        Type=tty
        State=online
        Active=no
        Remote=yes
        RemoteHost=192.168.1.9
        """
    )
    got = accounts.parse_sessions(text)
    assert [s["user"] for s in got] == ["alice", "bob"]
    assert got[0]["active"] and got[0]["where"] == "seat0"
    assert got[1]["remote"] and got[1]["where"] == "192.168.1.9"


def test_autologin_text_and_effective(tmp_path, monkeypatch):
    from nexus_core import login_screen as ls

    monkeypatch.setattr(ls, "SYSTEM_DROPINS", tmp_path / "sys")
    monkeypatch.setattr(ls, "DROPINS", tmp_path / "etc")
    monkeypatch.setattr(ls, "MAIN_CONF", tmp_path / "sddm.conf")
    (tmp_path / "etc").mkdir()
    assert accounts.autologin_user() == ""
    (tmp_path / "etc" / accounts.AUTOLOGIN_DROPIN).write_text(accounts.autologin_text("alice", "plasma"))
    assert accounts.autologin_user() == "alice"
    (tmp_path / "sddm.conf").write_text("[Autologin]\nUser=\n")  # read last: wins
    assert accounts.autologin_user() == ""


def test_pam_methods_reads_common_auth(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts.runner, "which", lambda name: "/usr/bin/" + name)
    auth = tmp_path / "common-auth"
    auth.write_text(
        "auth requisite pam_faillock.so preauth\n# pam_u2f.so commented out\nauth [success=1] pam_unix.so\n"
    )
    configs = tmp_path / "pam-configs"
    configs.mkdir()
    (configs / "nexusos-u2f").write_text("x")
    m = accounts.pam_methods(auth, configs)
    assert m["lockout"] and not m["security_key"] and not m["fingerprint"]
    assert m["security_key_available"] and not m["fingerprint_available"]


# ------------------------------------------------------------------ security keys and fingerprints (your own)
def _fake_bin(tmp_path: Path, name: str, body: str) -> None:
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    f = b / name
    f.write_text("#!/bin/sh\n" + body)
    f.chmod(0o755)


def test_security_keys_register_list_remove(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    _fake_bin(tmp_path, "pamu2fcfg", 'echo "alex:KH$$,PUBKEY,es256,+presence+pin"\n')
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    assert accounts.register_u2f("alex", str(home)) == 1
    assert accounts.register_u2f("alex", str(home)) == 2  # another key ($$ differs per run)
    path = accounts.u2f_file(str(home))
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    keys = accounts.u2f_keys("alex", str(home))
    assert [k["index"] for k in keys] == [0, 1] and all(len(k["id"]) == 8 for k in keys)
    assert "PUBKEY" not in str(keys)  # only a short id is shown
    accounts.remove_u2f("alex", str(home), 0)
    assert len(accounts.u2f_keys("alex", str(home))) == 1
    accounts.remove_u2f("alex", str(home), 0)
    assert accounts.u2f_keys("alex", str(home)) == []


def test_security_key_duplicate_refused(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    _fake_bin(tmp_path, "pamu2fcfg", 'echo "alex:SAMEKH,PK,es256,+presence"\n')
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    accounts.register_u2f("alex", str(home))
    with pytest.raises(NexusError, match="already registered"):
        accounts.register_u2f("alex", str(home))


def test_fingerprints_parse_fprintd_list(tmp_path, monkeypatch):
    _fake_bin(
        tmp_path,
        "fprintd-list",
        'echo "found 1 devices"; echo "Device at /net/reactivated/Fprint/Device/0"; '
        'echo "Fingerprints for user alex on Synaptics (press):"; echo " - #0: right-index-finger"; '
        'echo " - #1: left-thumb"\n',
    )
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    assert accounts.fingerprints("alex") == {
        "reader": True,
        "fingers": ["right-index-finger", "left-thumb"],
        "installed": True,
    }
    _fake_bin(tmp_path, "fprintd-list", 'echo "No devices available"; exit 1\n')
    assert accounts.fingerprints("alex")["reader"] is False


def test_enroll_finger_reports_stages_and_failure(tmp_path, monkeypatch):
    _fake_bin(
        tmp_path,
        "fprintd-enroll",
        'for i in 1 2 3; do echo "Enroll result: enroll-stage-passed"; done; echo "Enroll result: enroll-completed"\n',
    )
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    stages = []
    accounts.enroll_finger("right-index-finger", stages.append)
    assert stages[-1] == {"stage": "enroll-completed"} and len(stages) == 4
    _fake_bin(tmp_path, "fprintd-enroll", 'echo "Enroll result: enroll-failed"; exit 1\n')
    with pytest.raises(NexusError):
        accounts.enroll_finger("right-index-finger")
    with pytest.raises(ValidationError):
        accounts.enroll_finger("nose")


# ------------------------------------------------------------------ your own password (passwd in a pty)
FAKE_PASSWD = """\
import sys, getpass
cur = getpass.getpass("Current password: ")
if cur != "old-Secret-1":
    print("passwd: Authentication token manipulation error"); sys.exit(10)
new = getpass.getpass("New password: ")
again = getpass.getpass("Retype new password: ")
if len(new) < 8:
    print("BAD PASSWORD: The password is shorter than 8 characters"); sys.exit(10)
if new != again:
    print("Sorry, passwords do not match."); sys.exit(10)
print("passwd: password updated successfully")
"""


def test_change_own_password_answers_passwd_prompts(tmp_path):
    script = tmp_path / "passwd.py"
    script.write_text(FAKE_PASSWD)
    argv = ["python3", "-I", str(script)]
    accounts.change_own_password("old-Secret-1", "new-Secret-2", argv=argv, timeout=10)
    with pytest.raises(NexusError) as wrong:
        accounts.change_own_password("nope", "new-Secret-2", argv=argv, timeout=10)
    assert "current password is wrong" in (wrong.value.hint or "")
    with pytest.raises(NexusError) as short:
        accounts.change_own_password("old-Secret-1", "short", argv=argv, timeout=10)
    assert "shorter than 8" in (short.value.hint or "")
    assert "old-Secret-1" not in (short.value.hint or "") and "short" not in str(short.value.message)


# ------------------------------------------------------------------ agent operations
@pytest.fixture
def fake_system(monkeypatch):
    """Two people (alice admin, bob standard) and a recorder for every command the agent runs."""
    import grp
    import pwd

    users = {"alice": 1000, "bob": 1001}
    members = {"sudo": ["alice"], "users": ["alice", "bob"], "docker": ["bob"]}
    calls: list[list[str]] = []
    stdin: list[str] = []

    def getpwnam(name):
        if name not in users:
            raise KeyError(name)
        return SimpleNamespace(pw_name=name, pw_uid=users[name], pw_dir=f"/home/{name}")

    def getpwuid(uid):
        for n, u in users.items():
            if u == uid:
                return getpwnam(n)
        raise KeyError(uid)

    def getgrnam(name):
        if name in members or name in ("lpadmin", "plugdev"):
            return SimpleNamespace(gr_name=name, gr_mem=members.get(name, []))
        raise KeyError(name)

    def getgrall():
        return [SimpleNamespace(gr_name=g, gr_mem=m) for g, m in members.items()]

    monkeypatch.setattr(pwd, "getpwnam", getpwnam)
    monkeypatch.setattr(pwd, "getpwuid", getpwuid)
    monkeypatch.setattr(grp, "getgrnam", getgrnam)
    monkeypatch.setattr(grp, "getgrall", getgrall)

    def run(argv, timeout=0, env=None):
        calls.append(list(argv))
        if argv[0] == "useradd":
            users[argv[-1]] = 1002
        return _ok()

    def sub_run(argv, input=None, **kw):
        calls.append(list(argv))
        stdin.append(input)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(users_ops.runner, "run", run)
    monkeypatch.setattr(accounts.runner, "run", run)
    monkeypatch.setattr(users_ops.subprocess, "run", sub_run)
    monkeypatch.setattr(accounts, "sessions", lambda: [{"id": "3", "user": "alice", "uid": 1000}])
    monkeypatch.setattr(accounts, "autologin_user", lambda: "")
    return SimpleNamespace(calls=calls, stdin=stdin, users=users, members=members)


def test_create_user_puts_the_password_on_stdin_only(fake_system):
    p = users_ops.CreateParams(name="carol", full_name="Carol C", administrator=True, password="Sup3r-secret!")
    out = users_ops._create(p, _ctx(1000))
    useradd = fake_system.calls[0]
    assert useradd[0] == "useradd" and useradd[-1] == "carol" and "--" in useradd
    groups = useradd[useradd.index("--groups") + 1].split(",")
    assert "sudo" in groups and "docker" not in groups
    assert fake_system.calls[1] == ["/usr/sbin/chpasswd"] and fake_system.stdin == ["carol:Sup3r-secret!\n"]
    assert not any("Sup3r-secret!" in " ".join(c) for c in fake_system.calls)
    assert out["name"] == "carol"


def test_create_user_rolls_back_when_the_password_fails(fake_system, monkeypatch):
    monkeypatch.setattr(
        users_ops.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr="chpasswd: PAM")
    )
    with pytest.raises(NexusError, match="password was not set"):
        users_ops._create(users_ops.CreateParams(name="dave", password="pw-123456789"), _ctx())
    assert fake_system.calls[-1] == ["userdel", "--remove", "dave"]


def test_existing_user_or_group_refused(fake_system):
    with pytest.raises(NexusError, match="already exists"):
        users_ops._create(users_ops.CreateParams(name="bob", password="pw-123456789"), _ctx())
    with pytest.raises(NexusError, match="group"):
        users_ops._create(users_ops.CreateParams(name="lpadmin", password="pw-123456789"), _ctx())


def test_guard_rails(fake_system, monkeypatch):
    # you can't demote, lock or delete yourself; the last administrator stays
    with pytest.raises(NexusError, match="your own account"):
        users_ops._update(users_ops.UpdateParams(name="alice", administrator=False), _ctx(1000))
    with pytest.raises(NexusError, match="your own account"):
        users_ops._update(users_ops.UpdateParams(name="alice", locked=True), _ctx(1000))
    with pytest.raises(NexusError, match="last administrator"):
        users_ops._update(users_ops.UpdateParams(name="alice", administrator=False), _ctx(1001))
    with pytest.raises(NexusError, match="own account"):
        users_ops._delete(users_ops.DeleteParams(name="alice"), _ctx(1000))
    with pytest.raises(NexusError, match="last administrator"):
        users_ops._delete(users_ops.DeleteParams(name="alice"), _ctx(1001))
    monkeypatch.setattr(accounts, "sessions", lambda: [{"id": "9", "user": "bob", "uid": 1001}])
    with pytest.raises(NexusError, match="signed in"):
        users_ops._delete(users_ops.DeleteParams(name="bob"), _ctx(1000))
    assert not any(c[0] in ("usermod", "userdel") for c in fake_system.calls)


def test_system_accounts_are_refused(fake_system, monkeypatch):
    fake_system.users["geoclue"] = 110
    with pytest.raises(NexusError, match="system account"):
        users_ops._password(users_ops.PasswordParams(name="geoclue", password="x" * 12), _ctx())


def test_update_keeps_other_groups_and_never_adds_docker(fake_system):
    users_ops._update(users_ops.UpdateParams(name="bob", groups=["plugdev"], administrator=True), _ctx(1000))
    usermod = next(c for c in fake_system.calls if c[0] == "usermod")
    groups = set(usermod[usermod.index("--groups") + 1].split(","))
    assert groups == {"plugdev", "sudo", "docker"}  # docker kept (already a member), users dropped (offered)


def test_delete_user_with_home(fake_system):
    users_ops._delete(users_ops.DeleteParams(name="bob", remove_home=True), _ctx(1000))
    assert fake_system.calls[-1] == ["userdel", "--remove", "--", "bob"]


def test_password_is_redacted_in_the_audit_log():
    params = {"name": "bob", "password": "Sup3r-secret!", "must_change": True}
    assert "Sup3r-secret!" not in str(redact(params))


def test_every_account_operation_needs_the_users_action():
    names = [n for n in ops.REGISTRY if n.split(".")[0] in ("users", "sessions") or n in ("login.autologin",
             "auth.policy", "auth.methods")]  # fmt: skip
    assert len(names) == 11
    assert all(ops.REGISTRY[n].action == users_ops.ACTION_USERS for n in names)


def test_avatar_accepts_only_small_pictures(fake_system):
    import base64

    with pytest.raises(ValidationError):
        users_ops._avatar(users_ops.AvatarParams(name="bob", image=base64.b64encode(b"GIF89a....").decode()), _ctx())
    png = b"\x89PNG\r\n\x1a\n" + b"\0" * 100
    users_ops._avatar(users_ops.AvatarParams(name="bob", image=base64.b64encode(png).decode()), _ctx())
    call = fake_system.calls[-1]
    assert call[:3] == ["busctl", "--system", "call"] and "SetIconFile" in call and call[-1].endswith("/avatar")


def test_pam_profiles_are_shipped_and_well_formed(repo_root):
    configs = repo_root / "authentication" / "pam-configs"
    for name in ("nexusos-u2f", "nexusos-faillock", "nexusos-faillock-notify"):
        text = (configs / name).read_text()
        assert text.startswith("Name: ") and "Default: no" in text
    assert "nouserok" in (configs / "nexusos-u2f").read_text()  # accounts without a key are not affected
    rules = (repo_root / "packages" / "nexus-auth" / "debian" / "rules").read_text()
    assert "pam-configs/$$f" in rules and "nexusos-faillock-notify" in rules


def test_shell_free_subprocess_for_chpasswd():
    src = Path(users_ops.__file__).read_text()
    assert "shell=True" not in src
