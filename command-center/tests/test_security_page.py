"""Security page: ufw parsing, port firewall state, SSH options, posture tiles, agent firewall
rules, and the Applications/navigation changes that came with it (HTTP on the LAN, NexusApps)."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest
from nexus_agent import ops
from nexus_core import runner, security
from nexus_core.errors import NexusError

VERBOSE = """Status: active
Logging: on (low)
Default: deny (incoming), allow (outgoing), disabled (routed)
New profiles: skip
"""
NUMBERED = """Status: active

     To                         Action      From
     --                         ------      ----
[ 1] 22/tcp                     ALLOW IN    192.168.0.0/16
[ 2] Nginx Full                 ALLOW IN    Anywhere                   # gateway
[ 3] 3389/tcp                   DENY IN     Anywhere
[ 4] 6000:6010/udp              ALLOW IN    Anywhere
[ 5] 53                         ALLOW OUT   Anywhere on eth0
[ 6] 22/tcp (v6)                ALLOW IN    Anywhere (v6)
"""


def fw() -> dict:
    return security.parse_ufw(VERBOSE, NUMBERED)


def test_parse_ufw():
    f = fw()
    assert f["active"] and f["logging"] == "on (low)"
    assert f["defaults"] == {"incoming": "deny", "outgoing": "allow", "routed": "disabled"}
    assert [r["number"] for r in f["rules"]] == [1, 2, 3, 4, 5, 6]
    r1, r2, r3, _, r5, r6 = f["rules"]
    assert r1["action"] == "allow" and r1["lan"] and r1["text"] == "22/tcp ALLOW IN 192.168.0.0/16"
    assert r2["to"] == "Nginx Full" and r2["comment"] == "gateway"
    assert r3["action"] == "deny" and r5["direction"] == "out" and r6["v6"]
    assert not security.parse_ufw("Status: inactive\n")["active"]


@pytest.mark.parametrize(
    ("port", "proto", "address", "expected"),
    [
        (22, "tcp", "0.0.0.0", "lan"),
        (443, "tcp", "0.0.0.0", "allowed"),  # the Nginx Full profile
        (3389, "tcp", "0.0.0.0", "denied"),
        (6005, "udp", "0.0.0.0", "allowed"),
        (6005, "tcp", "0.0.0.0", "blocked"),  # range is udp only: default deny
        (8080, "tcp", "192.168.1.5", "blocked"),
        (11434, "tcp", "127.0.0.1", "local"),
        (53, "udp", "0.0.0.0", "blocked"),  # outgoing rules do not count
    ],
)
def test_port_firewall(port, proto, address, expected):
    assert security.port_firewall(port, proto, address, fw()) == expected


def test_port_firewall_off_and_unknown():
    assert security.port_firewall(22, "tcp", "0.0.0.0", {"active": False, "rules": [], "defaults": {}}) == "off"
    assert security.port_firewall(22, "tcp", "0.0.0.0", {"installed": True, "locked": True}) == "unknown"
    allow_all = security.parse_ufw("Status: active\nDefault: allow (incoming), allow (outgoing)\n")
    assert security.port_firewall(9999, "tcp", "0.0.0.0", allow_all) == "allowed"


def test_ports_with_firewall_merges_v4_and_v6(monkeypatch):
    monkeypatch.setattr(
        security,
        "listening_ports",
        lambda: [
            {"proto": "tcp", "address": "0.0.0.0", "port": "22", "exposed": True},
            {"proto": "tcp6", "address": "::", "port": "22", "exposed": True},
            {"proto": "tcp", "address": "127.0.0.1", "port": "3000", "exposed": False},
            {"proto": "udp", "address": "0.0.0.0", "port": "*", "exposed": True},
        ],
    )
    rows = security.ports_with_firewall(fw())
    assert [(r["port"], r["proto"], r["firewall"]) for r in rows] == [(22, "tcp", "lan"), (3000, "tcp", "local")]
    assert rows[0]["service"] == "SSH" and rows[0]["scope"] == "All networks"
    assert rows[1]["scope"] == "This computer"


def test_sshd_options_first_value_wins(tmp_path):
    (tmp_path / "sshd_config.d").mkdir()
    (tmp_path / "sshd_config.d" / "50-cloud.conf").write_text("PasswordAuthentication no\n")
    (tmp_path / "sshd_config").write_text(
        "Include /etc/ssh/sshd_config.d/*.conf\n# Port 2222\nPort 2200\nPasswordAuthentication yes\n"
        "PermitRootLogin=no\nMatch User backup\n  PasswordAuthentication yes\n  PermitRootLogin yes\n"
    )
    opts = security._sshd_options(str(tmp_path))
    assert opts["port"] == "2200" and opts["passwordauthentication"] == "no" and opts["permitrootlogin"] == "no"


def test_posture_tiles():
    ports = [
        {"port": 22, "proto": "tcp", "exposed": True, "firewall": "lan"},
        {"port": 8080, "proto": "tcp", "exposed": True, "firewall": "allowed"},
    ]
    mac = {"apparmor": {"enabled": True, "enforce": 40, "complain": 0}, "selinux": None}
    ssh = {"installed": True, "active": True, "port": "22", "root_login": "no", "passwords": "yes", "keys": "yes"}
    upd = {"unattended": True, "pending": 3, "security": 1, "reboot": False}
    boot = {"secure_boot": None, "root_encrypted": True}
    tiles = {t["id"]: t for t in security.posture(fw(), ports, mac, ssh, upd, boot)}
    assert tiles["firewall"]["state"] == "ok" and "5 rules" in tiles["firewall"]["detail"]
    assert tiles["ports"]["state"] == "warning" and tiles["ports"]["detail"].startswith("2 ")
    assert tiles["protection"]["state"] == "ok" and tiles["ssh"]["state"] == "warning"
    assert tiles["updates"]["detail"] == "1 security updates waiting"
    assert tiles["privileges"]["state"] == "ok"
    locked = security.posture({"installed": True, "locked": True}, [], mac, {**ssh, "active": False}, upd, boot)
    assert locked[0]["state"] == "unknown"


def _ctx():
    return ops.Context(lambda e: None, threading.Event(), 0)


def test_agent_allow_from_lan_covers_private_ranges(monkeypatch):
    calls = []

    def fake(args, timeout=0, env=None):
        calls.append(list(args))
        return runner.CommandResult(args=tuple(args), returncode=0, stdout="Rule added", stderr="")

    monkeypatch.setattr(ops.runner, "run", fake)
    ops.REGISTRY["firewall.set"].handler(ops.FirewallParams(action="allow", port=8080), _ctx())
    assert [c[3] for c in calls] == list(ops.LAN_RANGES)
    assert all(c[:2] == ["ufw", "allow"] and c[-4:] == ["port", "8080", "proto", "tcp"] for c in calls)
    calls.clear()
    ops.REGISTRY["firewall.set"].handler(
        ops.FirewallParams(action="allow", port=53, proto="udp", from_lan_only=False), _ctx()
    )
    assert calls == [["ufw", "allow", "53/udp"]]


def test_agent_delete_rule_checks_the_rule_text(monkeypatch):
    calls = []

    def fake(args, timeout=0, env=None):
        calls.append(list(args))
        return runner.CommandResult(args=tuple(args), returncode=0, stdout=NUMBERED, stderr="")

    monkeypatch.setattr(ops.runner, "run", fake)
    op = ops.REGISTRY["firewall.set"].handler
    with pytest.raises(NexusError, match="changed"):
        op(ops.FirewallParams(action="delete-rule", number=1, expect="3389/tcp DENY IN Anywhere"), _ctx())
    assert ["ufw", "--force", "delete", "1"] not in calls
    op(ops.FirewallParams(action="delete-rule", number=3, expect="3389/tcp   DENY IN Anywhere"), _ctx())
    assert calls[-1] == ["ufw", "--force", "delete", "3"]
    with pytest.raises(ValueError):
        ops.FirewallParams(action="delete-rule", number=0)


# ------------------------------------------------------------------ Applications: HTTP on the LAN
def test_lan_route_can_be_plain_http(repo_root: Path):
    from nexus_core.apps import lifecycle, registry

    ai = registry.get("ollama", repo_root / "applications")
    https = lifecycle.exposure_route(ai, "lan")
    assert https["tls"] == "internal-ca" and https["redirect_http"]
    http = lifecycle.exposure_route(ai, "lan", https=False)
    assert http["tls"] == "none" and not http["redirect_http"]
    ext = lifecycle.exposure_route(ai, "external", "ai.example.com", https=False)
    assert ext["tls"] == "letsencrypt" and ext["redirect_http"]  # the internet is always HTTPS


def test_set_exposure_records_the_scheme(repo_root: Path, tmp_path, monkeypatch):
    from nexus_core.apps import lifecycle, registry

    ai = registry.get("ollama", repo_root / "applications")
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"id": "ollama"}))
    monkeypatch.setattr(lifecycle, "_require_installed", lambda app_id, root=None: ai)
    monkeypatch.setattr(lifecycle, "_state_file", lambda app_id: state)
    lifecycle.set_exposure("ollama", "lan", "ai.nexus.lan", https=False)
    assert lifecycle.exposure("ollama") == {"mode": "lan", "hostname": "ai.nexus.lan", "https": False}
    lifecycle.set_exposure("ollama", "local")
    assert lifecycle.exposure("ollama")["https"] is True


# ------------------------------------------------------------------ navigation
def test_navigation_categories():
    from nexus_center.app import NAV_CATEGORIES, app_glyph

    assert [c["id"] for c in NAV_CATEGORIES][-1] == "apps"
    assert NAV_CATEGORIES[-1]["title"] == "NexusApps"
    modules = Path(__file__).resolve().parents[1] / "modules"
    cat = {p.parent.name: json.loads(p.read_text())["category"] for p in modules.glob("*/module.json")}
    assert [m for m, c in cat.items() if c == "home" and m != "notifications"] == ["overview"]
    assert cat["activity"] == "system" and cat["ai"] == "workspace"
    assert [m for m, c in cat.items() if c == "apps"] == ["applications"]  # Apps opens it directly
    assert app_glyph("AI") == "spark" and app_glyph("Something else") == "apps"
