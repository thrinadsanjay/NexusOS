"""SSH Connections helpers: paste a command, import ~/.ssh/config, keys, reachability, host key check."""

from __future__ import annotations

import shutil
import socket
import stat
import subprocess

import pytest
from nexus_core import terminal
from nexus_core.errors import NexusError, ValidationError
from nexus_core.ssh import config, hostkeys, profiles, sessions, tools
from nexus_core.ssh.profiles import SSHProfile

needs_keygen = pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="openssh-client not installed")


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    (h / ".ssh").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(h))
    return h


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ssh -p 2222 admin@10.0.0.5", {"host": "10.0.0.5", "port": 2222, "user": "admin", "name": "10.0.0.5"}),
        ("admin@nas.lan", {"host": "nas.lan", "user": "admin", "name": "nas"}),
        ("deploy@web.example.net:2200", {"host": "web.example.net", "port": 2200, "user": "deploy", "name": "web"}),
        (
            "ssh -i ~/.ssh/k -J bastion -l root db.lan uptime",
            {"host": "db.lan", "user": "root", "key_path": "~/.ssh/k", "jump": "bastion"},
        ),
        ("ssh -oPort=2022 -o User=pi pi.lan", {"host": "pi.lan", "port": 2022, "user": "pi"}),
        ("ssh://ops@[fd00::5]:2222", {"host": "fd00::5", "port": 2222, "user": "ops"}),
    ],
)
def test_parse_command(text, expected):
    got = tools.parse_command(text)
    assert {k: got[k] for k in expected} == expected


@pytest.mark.parametrize("text", ["", "ssh", "ssh -p 22", "ssh 'a b'@host", "ssh -oProxyCommand=x -- 'a;b'"])
def test_parse_command_rejects(text):
    with pytest.raises((ValidationError, ValueError)):
        tools.parse_command(text)


def test_import_config(home):
    key = home / ".ssh" / "id_test"
    key.write_text("x")
    (home / ".ssh" / "config").write_text(
        """
Host *
    ServerAliveInterval 30
Host bastion
    HostName bastion.example.net
    User jump
Host db db-alias
    HostName 10.0.0.5
    Port 2222
    User postgres
    IdentityFile ~/.ssh/id_test
    ProxyJump bastion
Host broken
    HostName "bad host"
Host nokey
    HostName nokey.lan
    IdentityFile ~/.ssh/missing
Match host x
    User ignored
"""
    )
    cands = {c["name"]: c for c in tools.import_candidates()}
    assert set(cands) == {"bastion", "db", "db-alias", "broken", "nokey"}
    assert cands["db"]["port"] == 2222 and cands["db"]["jump"] == "bastion"
    assert cands["broken"]["problem"] and "key file not found" in cands["nokey"]["problem"]
    done = tools.import_config(["db", "bastion", "broken"])
    assert sorted(done) == ["bastion", "db"]
    db = profiles.get("db")
    assert db.auth == "key" and db.jump_profile_id == profiles.get("bastion").id and db.group == "Imported"
    again = {c["name"]: c for c in tools.import_candidates()}
    assert again["db"]["exists"] and again["db-alias"]["exists"]  # same host/port/user


@needs_keygen
def test_generate_and_list_keys(home):
    path = tools.generate_key("id_lab", "me@lab", "correct horse")
    assert path == "~/.ssh/id_lab"
    private = home / ".ssh" / "id_lab"
    assert stat.S_IMODE(private.stat().st_mode) == 0o600
    assert "correct horse" not in private.read_text()
    tools.generate_key("id_plain")
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "rsa", "-b", "2048", "-N", "", "-f", str(home / ".ssh" / "id_rsa")], check=True
    )
    profiles.save(SSHProfile(name="a", host="a.lan", user="u", auth="key", key_path="~/.ssh/id_lab"))
    keys = {k["name"]: k for k in tools.list_keys()}
    assert keys["id_lab"] == {
        **keys["id_lab"],
        "type": "ED25519",
        "protected": True,
        "weak": False,
        "usedBy": 1,
        "comment": "me@lab",
    }
    assert keys["id_plain"]["protected"] is False
    assert keys["id_rsa"]["weak"] and keys["id_rsa"]["bits"] == 2048
    # the passphrase really protects the key
    ok = subprocess.run(
        ["ssh-keygen", "-y", "-P", "correct horse", "-f", str(private)], capture_output=True, check=False
    )
    bad = subprocess.run(["ssh-keygen", "-y", "-P", "wrong", "-f", str(private)], capture_output=True, check=False)
    assert ok.returncode == 0 and bad.returncode != 0
    with pytest.raises(ValidationError, match="already exists"):
        tools.generate_key("id_lab")
    with pytest.raises(ValidationError):
        tools.generate_key("../evil")


def test_reachability_and_jump_hosts():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    port = server.getsockname()[1]
    closed = socket.socket()
    closed.bind(("127.0.0.1", 0))
    dead_port = closed.getsockname()[1]
    closed.close()
    try:
        up = profiles.save(SSHProfile(name="up", host="127.0.0.1", port=port, user="u"))
        down = profiles.save(SSHProfile(name="down", host="127.0.0.1", port=dead_port, user="u"))
        behind = profiles.save(SSHProfile(name="behind", host="10.255.255.1", user="u", jump_profile_id=up.id))
        states = tools.reachability(timeout=0.5)
    finally:
        server.close()
    assert states == {up.id: "up", down.id: "down", behind.id: "via-up"}


@needs_keygen
def test_host_check_states(home, monkeypatch, tmp_path):
    key = tmp_path / "k"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    other = tmp_path / "o"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(other)], check=True)
    pub = key.with_suffix(".pub").read_text().split()
    opub = other.with_suffix(".pub").read_text().split()
    line = f"[10.9.8.7]:2200 {pub[0]} {pub[1]}"
    served = [hostkeys.HostKey(key_type=pub[0], fingerprint=hostkeys._fingerprint(line), line=line)]
    monkeypatch.setattr(hostkeys, "scan", lambda host, port: served)
    p = profiles.save(SSHProfile(name="s", host="10.9.8.7", port=2200, user="u"))
    check = tools.host_check(p.id)
    assert check["state"] == "new" and check["keys"][0]["fingerprint"].startswith("SHA256:")
    assert tools.known_fingerprint("10.9.8.7", 2200) == {}
    hostkeys.trust(served)
    assert tools.host_check(p.id)["state"] == "known"
    assert tools.known_fingerprint("10.9.8.7", 2200)["type"] == "ED25519"
    # the server now presents another key: stop, never offer to trust
    served[:] = [hostkeys.HostKey(key_type=opub[0], fingerprint="x", line=f"[10.9.8.7]:2200 {opub[0]} {opub[1]}")]
    assert tools.host_check(p.id)["state"] == "changed"

    def fail(host, port):
        raise NexusError("could not fetch host keys")

    monkeypatch.setattr(hostkeys, "scan", fail)
    assert tools.host_check(p.id)["state"] == "unreachable"
    jumped = profiles.save(SSHProfile(name="j", host="10.1.1.1", user="u", jump_profile_id=p.id))
    assert tools.host_check(jumped.id)["state"] == "via"


def test_key_passphrase_goes_through_askpass_never_the_command_line(home):
    (home / ".ssh" / "id_k").write_text("x")
    p = profiles.save(
        SSHProfile(name="k", host="k.lan", user="u", auth="key", key_path="~/.ssh/id_k", credential_ref="sshkey-1")
    )
    argv = sessions.ssh_command(p)
    assert "NEXUS_CREDENTIAL_REF=sshkey-1" in argv and "SSH_ASKPASS_REQUIRE=force" in argv
    rendered = config.render([p])
    assert "StrictHostKeyChecking yes" in rendered  # askpass must never meet a host key question
    plain = profiles.save(SSHProfile(name="plain", host="p.lan", user="u", auth="key", key_path="~/.ssh/id_k"))
    assert sessions.ssh_command(plain)[0] == "ssh"


def test_production_never_reconnects():
    p = SSHProfile(name="prod", host="p.lan", user="u", production=True, reconnect_on_restore=True)
    assert p.reconnect_on_restore is False


@needs_keygen
def test_copy_id_runs_in_a_terminal(home, monkeypatch):
    tools.generate_key("id_c")
    p = profiles.save(SSHProfile(name="c", host="c.lan", user="u", auth="key", key_path="~/.ssh/id_c"))
    seen = {}
    monkeypatch.setattr(terminal, "konsole_argv", lambda tab, new_tab=True: ["konsole", "-e", *tab.command])
    monkeypatch.setattr(terminal, "launch", lambda argv: seen.setdefault("argv", argv) and 42)
    monkeypatch.setattr(tools.runner, "which", lambda name: "/usr/bin/" + name)
    tools.copy_id(p.id)
    argv = seen["argv"]
    assert argv[2] == "ssh-copy-id" and argv[argv.index("-i") + 1].endswith("id_c.pub") and argv[-1] == p.alias
    bare = profiles.save(SSHProfile(name="b", host="b.lan", user="u"))
    with pytest.raises(ValidationError):
        tools.copy_id(bare.id)


def test_terminal_recent_folders_and_shells(home, monkeypatch, tmp_path):
    (home / "projects" / "nexusos").mkdir(parents=True)
    gone = tmp_path / "gone"
    gone.mkdir()
    for d in ("~", "~/projects/nexusos", str(gone), "~/projects/nexusos"):
        terminal.remember_folder(d)
    gone.rmdir()
    assert [r["path"] for r in terminal.recent_folders()] == ["~/projects/nexusos", "~"]
    monkeypatch.setenv("SHELL", "/bin/bash")
    assert terminal.shells()[0] == "bash"
