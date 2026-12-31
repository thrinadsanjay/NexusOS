"""Security overview: privilege boundaries and exposure, read-only."""

from __future__ import annotations

import grp
import re
from pathlib import Path

from pydantic import BaseModel

from nexus_core import agent_client, runner
from nexus_core.errors import NexusError


class Check(BaseModel):
    id: str
    title: str
    status: str  # ok | warn | info | unknown
    detail: str


def _group_members(name: str) -> list[str]:
    try:
        return list(grp.getgrnam(name).gr_mem)
    except KeyError:
        return []


SS_PROCESS = re.compile(r'\("([^"]{1,64})",pid=(\d+)')


def listening_ports() -> list[dict]:
    """TCP/UDP listeners. ``ss -p`` names the program for your own sockets only; the admin
    helper's read (``firewall.status``) adds the others once the firewall is unlocked."""
    result = runner.run(["ss", "-H", "-tulnp"], timeout=10)
    out = []
    for line in result.stdout.splitlines():
        p = line.split()
        if len(p) >= 5:
            local = p[4]
            addr, _, port = local.rpartition(":")
            out.append(
                {
                    "proto": p[0],
                    "address": addr.strip("[]"),
                    "port": port,
                    "exposed": addr.strip("[]") not in ("127.0.0.1", "::1", "127.0.0.53%lo", "127.0.0.54"),
                    "processes": sorted({m.group(1) for m in SS_PROCESS.finditer(line)}),
                }
            )
    return out


def parse_listeners(text: str) -> dict[str, list[str]]:
    """``ss -H -tulnp`` (as root) -> {"tcp/22": ["sshd"], ...}: program names only, no PIDs."""
    out: dict[str, set[str]] = {}
    for line in text.splitlines():
        p = line.split()
        if len(p) < 5:
            continue
        port = p[4].rpartition(":")[2]
        names = {m.group(1) for m in SS_PROCESS.finditer(line)}
        if port.isdigit() and names:
            out.setdefault(f"{p[0].replace('6', '')}/{port}", set()).update(names)
    return {k: sorted(v) for k, v in out.items()}


def secret_service_available() -> bool:
    try:
        import secretstorage

        conn = secretstorage.dbus_init()
        return secretstorage.check_service_availability(conn)
    except Exception:
        return False


def overview() -> list[Check]:
    checks = []
    from nexus_core import privilege

    profile = privilege.access()
    helper = agent_client.available()
    if profile.admin == "none":
        status, detail = (
            "info",
            f"{profile.user} is a standard user: administrative actions are hidden ({profile.reason})",
        )
    elif not helper:
        status, detail = "warn", "admin helper not installed: package, service and gateway changes are unavailable"
    else:
        how = {"not-required": "no password (NOPASSWD)", "required": "password", "unknown": "password if sudo asks"}
        status = "warn" if profile.auth == "not-required" and profile.admin != "root" else "ok"
        detail = f"{profile.user} via sudo · {how[profile.auth]} · audited by nexus-admin"
    checks.append(Check(id="agent", title="Administrative access", status=status, detail=detail))
    checks.append(
        Check(
            id="polkit",
            title="polkit",
            status="ok" if runner.which("pkcheck") else "warn",
            detail="pkcheck present" if runner.which("pkcheck") else "pkcheck missing: agent denies all",
        )
    )
    docker_users = _group_members("docker")
    checks.append(
        Check(
            id="docker-group",
            title="Docker group",
            status="warn" if docker_users else "ok",
            detail=("root-equivalent access for: " + ", ".join(docker_users))
            if docker_users
            else "no users in the docker group",
        )
    )
    ss = secret_service_available()
    checks.append(
        Check(
            id="secrets",
            title="Secret Service (KDE Wallet)",
            status="ok" if ss else "warn",
            detail="available for SSH credentials" if ss else "unavailable: saving passwords is disabled",
        )
    )
    exposed = [p for p in listening_ports() if p["exposed"]]
    checks.append(
        Check(
            id="exposure",
            title="Network listeners",
            status="info" if exposed else "ok",
            detail=f"{len(exposed)} port(s) listening on non-loopback addresses"
            if exposed
            else "no services listening beyond loopback",
        )
    )
    return checks


# ------------------------------------------------------------------ firewall (ufw)
# well-known services, so a port list reads as names
SERVICES = {
    22: "SSH",
    53: "DNS",
    80: "HTTP",
    443: "HTTPS",
    631: "Printing (CUPS)",
    3000: "Web app",
    3389: "Remote desktop (RDP)",
    5353: "mDNS (local names)",
    5900: "VNC",
    8080: "Web app",
    11434: "Ollama API",
}
UFW_PROFILES = {
    "openssh": [(22, "tcp")],
    "nginx full": [(80, "tcp"), (443, "tcp")],
    "nginx http": [(80, "tcp")],
    "nginx https": [(443, "tcp")],
    "cups": [(631, "tcp")],
}
LAN_NETS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
LOOPBACK = ("127.", "::1")


def _ports_of(target: str) -> list[tuple[int, int, str]] | None:
    """ufw "To" column -> [(first, last, proto or "")]; None when it is not a port rule."""
    spec = target.split(" on ")[0].replace("(v6)", "").strip()
    if spec.lower() in UFW_PROFILES:
        return [(p, p, proto) for p, proto in UFW_PROFILES[spec.lower()]]
    if spec.lower().startswith("anywhere"):
        return [(1, 65535, "")]
    m = re.fullmatch(r"([\d,:]+)(?:/(tcp|udp))?", spec)
    if not m:
        return None
    out = []
    for part in m.group(1).split(","):
        lo, _, hi = part.partition(":")
        out.append((int(lo), int(hi or lo), m.group(2) or ""))
    return out


def parse_ufw(verbose: str, numbered: str = "") -> dict:
    """``ufw status verbose`` (+ ``numbered``) -> {active, logging, defaults, rules}."""
    active = bool(re.search(r"^Status:\s*active", verbose, re.M))
    logging = (re.search(r"^Logging:\s*(.+)$", verbose, re.M) or [None, ""])[1]
    defaults = {}
    m = re.search(r"^Default:\s*(.+)$", verbose, re.M)
    if m:
        for policy, chain in re.findall(r"(\w+) \((\w+)\)", m.group(1)):
            defaults[chain] = policy
    rules = []
    for line in numbered.splitlines():
        m = re.match(r"\[\s*(\d+)\]\s+(.*)$", line)
        if not m:
            continue
        cols = re.split(r"\s{2,}", m.group(2).strip())
        if len(cols) < 3:
            continue
        to, action, source = cols[0], cols[1], cols[2]
        rules.append(
            {
                "number": int(m.group(1)),
                "text": " ".join(m.group(2).split()),
                "to": to,
                "action": action.split()[0].lower(),  # allow | deny | reject | limit
                "direction": "out" if action.upper().endswith(" OUT") else "in",
                "from": source,
                "v6": "(v6)" in to or "(v6)" in source,
                "lan": any(source.startswith(n) for n in LAN_NETS),
                "comment": cols[3].lstrip("# ") if len(cols) > 3 else "",
            }
        )
    return {"active": active, "logging": logging.strip(), "defaults": defaults, "rules": rules}


def port_firewall(port: int, proto: str, address: str, fw: dict | None) -> str:
    """Whether other machines get through the firewall to a listener:
    local (loopback only) | off (firewall inactive) | allowed | lan | blocked (default policy) |
    denied (a deny/reject rule: ufw takes the first matching rule, so adding an allow does not help) |
    unknown."""
    if address.startswith(LOOPBACK) or address.startswith("127"):
        return "local"
    if not fw or "active" not in fw:
        return "unknown"
    if not fw["active"]:
        return "off"
    proto = proto.replace("6", "")
    for rule in fw["rules"]:
        if rule["direction"] != "in" or rule["v6"]:
            continue
        ports = _ports_of(rule["to"])
        if not ports or not any(lo <= port <= hi and (not p or p == proto) for lo, hi, p in ports):
            continue
        if rule["action"] in ("allow", "limit"):
            return "lan" if rule["lan"] else "allowed"
        return "denied"
    return "allowed" if fw["defaults"].get("incoming") == "allow" else "blocked"


def ports_with_firewall(fw: dict | None) -> list[dict]:
    """Listening ports (one row per port and protocol) with service name and firewall state."""
    rows: dict[tuple[str, str], dict] = {}
    for p in listening_ports():
        if not p["port"].isdigit():
            continue
        proto = p["proto"].replace("6", "")
        key = (proto, p["port"])
        row = rows.setdefault(
            key,
            {"proto": proto, "port": int(p["port"]), "addresses": [], "exposed": False, "processes": []},
        )
        row["addresses"].append(p["address"])
        row["exposed"] = row["exposed"] or p["exposed"]
        row["processes"] = sorted({*row["processes"], *p.get("processes", [])})
    known = (fw or {}).get("processes") or {}
    out = []
    for row in rows.values():
        row["processes"] = sorted({*row["processes"], *known.get(f"{row['proto']}/{row['port']}", [])})
        addr = next((a for a in row["addresses"] if not a.startswith(LOOPBACK)), row["addresses"][0])
        row["service"] = SERVICES.get(row["port"], "")
        row["scope"] = (
            "This computer"
            if not row["exposed"]
            else "All networks"
            if addr in ("0.0.0.0", "*", "::", "[::]")  # noqa: S104 -- classifying, not binding
            else addr
        )
        row["firewall"] = port_firewall(row["port"], row["proto"], addr if row["exposed"] else "127.0.0.1", fw)
        out.append(row)
    return sorted(out, key=lambda r: (not r["exposed"], r["port"], r["proto"]))


def firewall(prompt: bool = False) -> dict:
    """{installed, locked?, denied?, active, logging, defaults, rules} (read through the agent)."""
    from nexus_core import network

    raw = network.firewall_status(prompt=prompt)
    out = {k: raw.get(k) for k in ("installed", "locked", "denied") if k in raw}
    if raw.get("installed") and not raw.get("locked") and not raw.get("denied") and raw.get("output"):
        out.update(parse_ufw(raw.get("output", ""), raw.get("numbered", "")))
    if raw.get("listeners"):
        out["processes"] = parse_listeners(raw["listeners"])
    return out


# ------------------------------------------------------------------ other protections (read-only)
def _read(path: str) -> str:
    try:
        return Path(path).read_text(errors="replace")
    except OSError:
        return ""


def mac_status() -> dict:
    """Mandatory access control: AppArmor (Ubuntu) and SELinux."""
    aa_enabled = _read("/sys/module/apparmor/parameters/enabled").strip() == "Y"
    profiles = _read("/sys/kernel/security/apparmor/profiles")
    enforce = complain = None
    if profiles:
        enforce = profiles.count("(enforce)")
        complain = profiles.count("(complain)")
    selinux = None
    if Path("/sys/fs/selinux").is_dir():
        mode = _read("/sys/fs/selinux/enforce").strip()
        selinux = "enforcing" if mode == "1" else "permissive" if mode == "0" else "unknown"
    return {
        "apparmor": {"enabled": aa_enabled, "enforce": enforce, "complain": complain},
        "selinux": selinux,  # None: not used on this system
    }


def _sshd_options(root: str = "/etc/ssh") -> dict[str, str]:
    """sshd uses the first value it reads; Include'd sshd_config.d files come first on Ubuntu."""
    opts: dict[str, str] = {}
    base = Path(root)
    files = [*sorted((base / "sshd_config.d").glob("*.conf")), base / "sshd_config"]
    for f in files:
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            low = line.lower()
            if low.startswith("match "):
                break  # options after Match apply to some connections only
            if not line or low.startswith("include "):
                continue
            key, _, value = line.replace("=", " ", 1).partition(" ")
            opts.setdefault(key.lower(), value.strip())
    return opts


def ssh_status(root: str = "/etc/ssh") -> dict:
    installed = Path(root, "sshd_config").exists()
    active = installed and runner.run(["systemctl", "is-active", "--quiet", "ssh"], timeout=5).returncode == 0
    opts = _sshd_options(root) if installed else {}
    return {
        "installed": installed,
        "active": active,
        "port": opts.get("port", "22"),
        "root_login": opts.get("permitrootlogin", "prohibit-password"),
        "passwords": opts.get("passwordauthentication", "yes"),
        "keys": opts.get("pubkeyauthentication", "yes"),
    }


def updates_status() -> dict:
    periodic = ""
    for f in sorted(Path("/etc/apt/apt.conf.d").glob("*")) if Path("/etc/apt/apt.conf.d").is_dir() else []:
        periodic += _read(str(f))
    auto = bool(re.search(r'APT::Periodic::Unattended-Upgrade\s+"1"', periodic))
    pending = security = None
    check = runner.run(["/usr/lib/update-notifier/apt-check"], timeout=60)
    m = re.match(r"(\d+);(\d+)", (check.stderr or check.stdout).strip())
    if check.found and m:
        pending, security = int(m.group(1)), int(m.group(2))
    stamp = Path("/var/lib/apt/periodic/update-success-stamp")
    return {
        "unattended": auto,
        "unattended_installed": runner.which("unattended-upgrade") is not None,
        "pending": pending,
        "security": security,
        "reboot": Path("/var/run/reboot-required").exists(),
        "last_refresh": stamp.stat().st_mtime if stamp.exists() else None,
    }


def boot_and_disk() -> dict:
    sb = runner.run(["mokutil", "--sb-state"], timeout=10)
    secure_boot = None
    if sb.found:
        text = (sb.stdout + sb.stderr).lower()
        secure_boot = True if "secureboot enabled" in text else False if "disabled" in text else None
    src = runner.run(["findmnt", "-no", "SOURCE", "/"], timeout=5).stdout.strip()
    encrypted = None
    if src.startswith("/dev/"):
        chain = runner.run(["lsblk", "-nso", "TYPE", src], timeout=5)
        if chain.ok:
            encrypted = "crypt" in chain.stdout.split()
    return {"secure_boot": secure_boot, "root_encrypted": encrypted}


def sudo_members() -> list[str]:
    return sorted(set(_group_members("sudo")) | set(_group_members("admin")))


def posture(fw: dict, ports: list[dict], mac: dict, ssh: dict, updates: dict, boot: dict) -> list[dict]:
    """Overview tiles: {id, tab (the tab it opens), title, state ok|warning|failed|info|unknown,
    value (the short status shown large), detail}."""
    tiles = []
    if fw.get("installed") is False:
        tiles.append(
            {"id": "firewall", "title": "Firewall", "state": "warning", "value": "Not installed", "detail": "ufw"}
        )
    elif "active" not in fw:
        tiles.append(
            {"id": "firewall", "title": "Firewall", "state": "unknown", "value": "Locked", "detail": "Unlock to read"}
        )
    else:
        n = len([r for r in fw["rules"] if not r["v6"]])
        tiles.append(
            {
                "id": "firewall",
                "title": "Firewall",
                "state": "ok" if fw["active"] else "failed",
                "value": "On" if fw["active"] else "Off",
                "detail": f"{n} {'rule' if n == 1 else 'rules'}"
                if fw["active"]
                else "Every listening port is reachable",
            }
        )
    open_ = [p for p in ports if p["exposed"] and p["firewall"] in ("allowed", "lan", "off")]
    tiles.append(
        {
            "id": "ports",
            "title": "Open ports",
            "state": "warning" if any(p["firewall"] in ("allowed", "off") for p in open_) else "ok",
            "value": f"{len(open_)} reachable" if open_ else "None reachable",
            "detail": "from the network",
        }
    )
    aa = mac["apparmor"]
    tiles.append(
        {
            "id": "protection",
            "title": "App protection",
            "state": "ok" if aa["enabled"] or mac["selinux"] == "enforcing" else "warning",
            "value": "AppArmor on" if aa["enabled"] else f"SELinux {mac['selinux']}" if mac["selinux"] else "Off",
            "detail": f"{aa['enforce']} profiles enforced" if aa["enabled"] and aa["enforce"] is not None else "",
        }
    )
    if not ssh["active"]:
        tiles.append({"id": "ssh", "title": "SSH server", "state": "ok", "value": "Not running", "detail": ""})
    else:
        weak = ssh["root_login"] == "yes" or ssh["passwords"] == "yes"
        tiles.append(
            {
                "id": "ssh",
                "title": "SSH server",
                "state": "warning" if weak else "ok",
                "value": "Running",
                "detail": f"Port {ssh['port']} · "
                + ("passwords allowed" if ssh["passwords"] == "yes" else "keys only"),
            }
        )
    sec = updates["security"]
    tiles.append(
        {
            "id": "updates",
            "title": "Updates",
            "state": "warning" if sec or updates["reboot"] else "ok" if updates["unattended"] else "info",
            "value": f"{sec} security"
            if sec
            else "Restart needed"
            if updates["reboot"]
            else "Automatic"
            if updates["unattended"]
            else "Manual",
            "detail": "updates waiting"
            if sec
            else "to finish updating"
            if updates["reboot"]
            else "No security updates waiting"
            if updates["unattended"]
            else "Automatic security updates off",
        }
    )
    enc, sb = boot["root_encrypted"], boot["secure_boot"]
    tiles.append(
        {
            "id": "boot",
            "tab": "protection",  # disk encryption and Secure Boot are on the App protection tab
            "title": "Disk and boot",
            "state": "ok" if enc and sb is not False else "info" if enc is None and sb is None else "warning",
            "value": "Encrypted" if enc else "Not encrypted" if enc is False else "Unknown",
            "detail": "Secure Boot on" if sb else "Secure Boot off" if sb is False else "Secure Boot unknown",
        }
    )
    for t in tiles:
        t.setdefault("tab", t["id"])
    return tiles


# ------------------------------------------------------------------ sign-in and confinement
def signin_status() -> dict:
    """Password rules, lockout and the extra sign-in methods that are on (no secrets read)."""
    from nexus_core import accounts, auth_client

    pol = accounts.read_policy()
    out = {
        "min_length": pol["min_length"],
        "min_classes": pol["min_classes"],
        "lockout_attempts": pol["lockout_attempts"],
        "lockout_minutes": pol["lockout_minutes"],
        "rules_available": pol["rules_available"],
        "fingerprint": pol["fingerprint"],
        "security_key": pol["security_key"],
        "nexus_auth": None,  # None: the sign-in service isn't installed or didn't answer
    }
    if auth_client.installed():
        try:
            st = auth_client.call("status", timeout=5)
            login, lock = st["effective"]["login"], st["effective"]["lock"]
            out["nexus_auth"] = {
                "face": bool(login["face"] or lock["face"]),
                "phone_key": bool(login["phone_key"] or lock["phone_key"]),
                "remote_unlock": bool(login["remote_unlock"] or lock["remote_unlock"]),
                "proximity_lock": bool(lock["proximity_wake"]),
            }
        except (NexusError, KeyError, TypeError):
            pass
    return out


def unconfined_apps() -> list[dict]:
    """Nexus applications whose AppArmor/SELinux confinement the user turned off."""
    from nexus_core.apps import confinement, lifecycle

    out = []
    for app_id in lifecycle.installed_ids():
        if confinement.enabled(lifecycle.app_dir(app_id)):
            try:
                name = lifecycle.get(app_id).name
            except Exception:  # registry entry gone: show the id
                name = app_id
            out.append({"id": app_id, "name": name})
    return out


# ------------------------------------------------------------------ the score
def _item(id_: str, title: str, earned: float | None, most: int, advice: str = "", tab: str = "") -> dict:
    """earned None: not known here, so it doesn't count either way."""
    state = "unknown" if earned is None else "ok" if earned >= most else "warning" if earned > 0 else "failed"
    return {
        "id": id_,
        "title": title,
        "earned": earned,
        "max": most,
        "state": state,
        "advice": "" if state in ("ok", "unknown") else advice,
        "tab": tab or id_,
    }


def score(
    fw: dict, ports: list[dict], mac: dict, ssh: dict, updates: dict, boot: dict, signin: dict, unconfined: list[dict]
) -> dict:
    """0-100 from what is known. Each check has a weight; checks that can't be read here (a
    locked firewall, Secure Boot on a machine without mokutil) are left out rather than
    counted against the computer."""
    items = []
    if fw.get("installed") is False:
        items.append(_item("firewall", "Firewall", 0, 20, "Install ufw and turn the firewall on"))
    elif "active" not in fw:
        items.append(_item("firewall", "Firewall", None, 20))
    else:
        items.append(_item("firewall", "Firewall", 20 if fw["active"] else 0, 20, "Turn the firewall on"))

    sec, pending = updates.get("security"), updates.get("pending")
    if sec is None and pending is None:
        items.append(_item("updates", "Security updates", None, 10))
    else:
        items.append(
            _item(
                "updates",
                "Security updates",
                0 if sec else 10,
                10,
                f"Install {sec} security update{'s' if sec != 1 else ''}",
            )
        )
    items.append(
        _item(
            "auto-updates",
            "Automatic security updates",
            5 if updates.get("unattended") else 0,
            5,
            "Turn on automatic security updates",
            "updates",
        )
    )
    if updates.get("reboot"):
        items.append(_item("reboot", "Restart for updates", 0, 3, "Restart to finish installing updates", "updates"))

    enc = boot.get("root_encrypted")
    items.append(
        _item(
            "encryption",
            "Disk encryption",
            None if enc is None else 15 if enc else 0,
            15,
            "The system disk isn't encrypted (choose encryption when installing)",
            "protection",
        )
    )
    sb = boot.get("secure_boot")
    items.append(
        _item(
            "secure-boot",
            "Secure Boot",
            None if sb is None else 10 if sb else 0,
            10,
            "Turn Secure Boot on in the firmware settings",
            "protection",
        )
    )

    aa = mac.get("apparmor", {})
    on = aa.get("enabled") or mac.get("selinux") == "enforcing"
    items.append(_item("mac", "AppArmor / SELinux", 10 if on else 0, 10, "Turn AppArmor on", "protection"))
    names = ", ".join(a["name"] for a in unconfined[:3]) + ("…" if len(unconfined) > 3 else "")
    items.append(
        _item(
            "confinement",
            "App confinement",
            0 if unconfined else 5,
            5,
            f"Turn confinement back on for {names}",
            "protection",
        )
    )

    exposed = [p for p in ports if p.get("exposed")]
    if any(p["firewall"] == "unknown" for p in exposed):
        items.append(_item("ports", "Open ports", None, 10))
    else:
        wide = [p for p in exposed if p["firewall"] in ("allowed", "off")]
        items.append(
            _item(
                "ports",
                "Open ports",
                10 if not wide else 5 if len(wide) <= 2 else 0,
                10,
                f"{len(wide)} port{'s' if len(wide) != 1 else ''} reachable from anywhere",
            )
        )

    if ssh.get("active"):
        weak = (ssh.get("root_login") == "yes") + (ssh.get("passwords") == "yes")
        items.append(
            _item(
                "ssh",
                "SSH server",
                5 - 2.5 * weak,
                5,
                "Allow SSH sign-in with keys only"
                if ssh.get("passwords") == "yes"
                else "Don't allow root to sign in over SSH",
            )
        )

    items.append(
        _item(
            "lockout",
            "Lockout after wrong passwords",
            6 if signin.get("lockout_attempts") else 0,
            6,
            "Turn on lockout after wrong passwords",
            "signin",
        )
    )
    strong = signin.get("min_length", 8) >= 10 or signin.get("min_classes", 1) >= 3
    items.append(
        _item(
            "password-rules",
            "Password rules",
            4 if strong else 0,
            4,
            "Require longer passwords (10+ characters or 3 kinds of character)",
            "signin",
        )
    )

    known = [i for i in items if i["earned"] is not None]
    most = sum(i["max"] for i in known)
    value = round(100 * sum(i["earned"] for i in known) / most) if most else 0
    level, label = ("ok", "Good") if value >= 80 else ("warning", "Fair") if value >= 60 else ("failed", "At risk")
    todo = sorted((i for i in items if i["advice"]), key=lambda i: i["earned"] - i["max"])
    return {
        "score": value,
        "level": level,
        "label": label,
        "items": items,
        "todo": todo,
        "unknown": [i["title"] for i in items if i["earned"] is None],
    }


def signin_tile(signin: dict) -> dict:
    na = signin.get("nexus_auth") or {}
    extra = [
        name
        for name, on in (
            ("fingerprint", signin.get("fingerprint")),
            ("security key", signin.get("security_key")),
            ("face", na.get("face")),
            ("Phone Key", na.get("phone_key")),
        )
        if on
    ]
    lock = signin.get("lockout_attempts")
    return {
        "id": "signin",
        "tab": "signin",
        "title": "Sign-in",
        "state": "ok" if lock else "warning",
        "value": "Password" + (f" + {len(extra)} {'method' if len(extra) == 1 else 'methods'}" if extra else " only"),
        "detail": (", ".join(extra) + " · " if extra else "")
        + (f"lockout after {lock} tries" if lock else "lockout off"),
    }
