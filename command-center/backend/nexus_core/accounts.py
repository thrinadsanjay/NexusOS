"""User accounts, sessions and sign-in options (Users & Sign-in).

Read-only queries and the pieces that need no root live here: listing sessions, the account
details AccountsService publishes, your own fingerprints (fprintd) and security keys (pam_u2f),
and changing your own password through ``passwd`` (which checks the current password and the
password rules itself). Everything that changes another account or the system goes through
the privileged agent (``nexus_agent.users_ops``), which validates with the functions below.

Passwords are only ever passed on stdin or a pty, never on a command line, and never logged.
"""

from __future__ import annotations

import configparser
import contextlib
import json
import os
import pty
import pwd
import re
import select
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from nexus_core import runner
from nexus_core.errors import NexusError, ValidationError

USERNAME_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
RESERVED = {
    "root", "daemon", "bin", "sys", "sync", "games", "man", "lp", "mail", "news", "uucp", "proxy",
    "www-data", "backup", "list", "irc", "nobody", "systemd-network", "messagebus", "sddm", "admin",
    "sudo", "docker", "nexus-auth", "nexusos", "polkitd", "syslog", "adm", "shadow", "disk", "kmem",
}  # fmt: skip
ADMIN_GROUP = "sudo"
LEGACY_ADMIN_GROUP = "admin"
# Groups an administrator may hand out here. docker (root-equivalent), sudo (use "Administrator"),
# disk, shadow, adm and other system groups are never offered.
OPTIONAL_GROUPS = (
    "lpadmin", "plugdev", "netdev", "bluetooth", "scanner", "dialout", "cdrom", "audio", "video",
    "render", "sambashare", "users",
)  # fmt: skip
DEFAULT_GROUPS = ("users", "lpadmin", "plugdev")
HUMAN_UIDS = range(1000, 60000)

PWQUALITY_DROPIN = Path("/etc/security/pwquality.conf.d/50-nexusos.conf")
FAILLOCK_CONF = Path("/etc/security/faillock.conf")
COMMON_AUTH = Path("/etc/pam.d/common-auth")
PAM_CONFIGS = Path("/usr/share/pam-configs")
PAM_PROFILES = {"fingerprint": "fprintd", "security_key": "nexusos-u2f", "lockout": "nexusos-faillock"}
PAM_MODULES = {"fingerprint": "pam_fprintd.so", "security_key": "pam_u2f.so", "lockout": "pam_faillock.so"}
AUTOLOGIN_DROPIN = "70-nexusos-autologin.conf"
FINGERS = (
    "right-index-finger", "left-index-finger", "right-thumb", "left-thumb", "right-middle-finger",
    "left-middle-finger", "right-ring-finger", "left-ring-finger", "right-little-finger", "left-little-finger",
)  # fmt: skip


# ------------------------------------------------------------------ validation
def validate_username(name: str) -> str:
    if not USERNAME_RE.fullmatch(name or "") or name in RESERVED:
        raise ValidationError(
            f"{name!r} can't be used as a user name",
            hint="lowercase letters, digits, - and _, starting with a letter; up to 32 characters",
        )
    return name


def validate_full_name(text: str) -> str:
    text = (text or "").strip()
    if len(text) > 100 or any(c in text for c in ":,=\n\r\t\0"):
        raise ValidationError("the full name can't contain : , = or line breaks (100 characters at most)")
    return text


def validate_password(password: str) -> str:
    if not password or len(password) > 512 or any(c in password for c in "\n\r\0"):
        raise ValidationError("enter a password (no line breaks, 512 characters at most)")
    return password


def human(name: str) -> pwd.struct_passwd:
    """The account *name*, which must be a person's account (UID 1000-59999), never a system one."""
    try:
        entry = pwd.getpwnam(name)
    except KeyError as exc:
        raise NexusError(f"there is no user {name!r}") from exc
    if entry.pw_uid not in HUMAN_UIDS:
        raise NexusError(f"{name} is a system account and can't be changed here")
    return entry


def administrators(groups_by_name: dict[str, list[str]] | None = None) -> set[str]:
    import grp

    out: set[str] = set()
    for gname in (ADMIN_GROUP, LEGACY_ADMIN_GROUP):
        with contextlib.suppress(KeyError):
            out.update(grp.getgrnam(gname).gr_mem)
    return {u for u in out if _is_human(u)}


def _is_human(name: str) -> bool:
    try:
        return pwd.getpwnam(name).pw_uid in HUMAN_UIDS
    except KeyError:
        return False


# ------------------------------------------------------------------ AccountsService (no root)
def details(uid: int) -> dict[str, Any]:
    """Locked, avatar and last sign-in as AccountsService publishes them ({} without it)."""
    path = f"/org/freedesktop/Accounts/User{int(uid)}"
    names = ["Locked", "IconFile", "LoginTime", "PasswordMode"]
    result = runner.run(
        ["busctl", "--system", "--json=short", "get-property", "org.freedesktop.Accounts", path,
         "org.freedesktop.Accounts.User", *names],
        timeout=5,
    )  # fmt: skip
    if not result.ok:
        return {}
    values = []
    for line in result.stdout.splitlines():
        with contextlib.suppress(ValueError):
            values.append(json.loads(line).get("data"))
    if len(values) != len(names):
        return {}
    locked, icon, login, mode = values
    return {
        "locked": bool(locked),
        "icon": icon if icon and os.access(icon, os.R_OK) else "",
        "last_login": int(login or 0),
        "must_change_password": mode == 1,
    }


def set_own(uid: int, method: str, value: str) -> None:
    """SetRealName / SetIconFile on your own account (AccountsService lets the active user)."""
    if method not in ("SetRealName", "SetIconFile"):
        raise ValidationError("unsupported change")
    result = runner.run(
        ["busctl", "--system", "call", "org.freedesktop.Accounts", f"/org/freedesktop/Accounts/User{int(uid)}",
         "org.freedesktop.Accounts.User", method, "s", value],
        timeout=60,
    )  # fmt: skip
    if not result.ok:
        raise NexusError("the account was not changed", hint=runner.first_line(result.stderr) or None)


# ------------------------------------------------------------------ sessions
def sessions() -> list[dict[str, Any]]:
    """Signed-in sessions of people (class user): who, where, since when, active or not."""
    listed = runner.run(["loginctl", "list-sessions", "--no-legend", "--no-pager"], timeout=10)
    if not listed.ok:
        return []
    ids = [line.split()[0] for line in listed.stdout.splitlines() if line.split()]
    ids = [i for i in ids if re.fullmatch(r"[A-Za-z0-9]{1,16}", i)]
    if not ids:
        return []
    props = ["Id", "Name", "User", "Class", "Type", "State", "Active", "Remote", "RemoteHost", "Seat", "TTY",
             "Timestamp", "Desktop"]  # fmt: skip
    shown = runner.run(["loginctl", "show-session", *ids, *[a for p in props for a in ("-p", p)]], timeout=10)
    return parse_sessions(shown.stdout if shown.ok else "")


def parse_sessions(text: str) -> list[dict[str, Any]]:
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        f = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if not f.get("Id") or f.get("Class", "user") != "user":
            continue
        out.append(
            {
                "id": f["Id"],
                "user": f.get("Name", ""),
                "uid": int(f.get("User", "0") or 0),
                "type": f.get("Type", ""),
                "state": f.get("State", ""),
                "active": f.get("Active") == "yes",
                "remote": f.get("Remote") == "yes",
                "where": f.get("RemoteHost") or f.get("Seat") or f.get("TTY") or "",
                "since": f.get("Timestamp", ""),
                "desktop": f.get("Desktop", ""),
            }
        )
    return out


def terminate_own_session(session_id: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9]{1,16}", session_id):
        raise ValidationError("unknown session")
    result = runner.run(["loginctl", "terminate-session", session_id], timeout=30)
    if not result.ok:
        raise NexusError("the session was not signed out", hint=runner.first_line(result.stderr) or None)


# ------------------------------------------------------------------ automatic sign-in (SDDM)
def autologin_text(user: str, session: str) -> str:
    return (
        "# Written by NexusOS (Command Center > Users & Sign-in). Remove to turn automatic sign-in off.\n"
        f"[Autologin]\nUser={user}\nSession={session}\nRelogin=false\n"
    )


def autologin_user() -> str:
    """The account SDDM signs in automatically ("" when none)."""
    from nexus_core import login_screen as ls

    user = ""
    for path in ls.config_files():
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            parser.read_string(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, configparser.Error):
            continue
        if parser.has_option("Autologin", "User"):
            user = parser.get("Autologin", "User").strip()
    return user


def default_session(root: Path = Path("/usr/share")) -> str:
    for d, name in (("wayland-sessions", "plasma"), ("xsessions", "plasmax11"), ("xsessions", "plasma")):
        if (root / d / f"{name}.desktop").exists():
            return name
    return "plasma"


# ------------------------------------------------------------------ password rules and lockout
class Policy(BaseModel):
    model_config = {"extra": "forbid"}
    min_length: int = Field(default=8, ge=6, le=64)
    min_classes: int = Field(default=1, ge=0, le=4)  # lowercase, uppercase, digits, symbols
    lockout_attempts: int = Field(default=0, ge=0, le=20)  # 0 = never lock
    lockout_minutes: int = Field(default=10, ge=1, le=1440)


def pwquality_text(p: Policy) -> str:
    return (
        "# Written by NexusOS (Command Center > Users & Sign-in > Password rules).\n"
        f"minlen = {p.min_length}\nminclass = {p.min_classes}\ndictcheck = 1\nusercheck = 1\n"
    )


def faillock_text(existing: str, p: Policy) -> str:
    """faillock.conf with deny/unlock_time set; every other line (comments included) kept."""
    wanted = {"deny": str(max(p.lockout_attempts, 1)), "unlock_time": str(p.lockout_minutes * 60)}
    out, seen = [], set()
    for line in existing.splitlines():
        key = line.split("=", 1)[0].strip().lstrip("#").strip()
        if key in wanted and (not line.lstrip().startswith("#") or "=" in line):
            if key not in seen:
                out.append(f"{key} = {wanted[key]}")
                seen.add(key)
            continue
        out.append(line)
    out += [f"{k} = {v}" for k, v in wanted.items() if k not in seen]
    return "\n".join(out).rstrip("\n") + "\n"


def _conf_values(path: Path) -> dict[str, str]:
    out = {}
    with contextlib.suppress(OSError):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.split("#", 1)[0]
            if "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def pam_methods(common_auth: Path = COMMON_AUTH, configs: Path = PAM_CONFIGS) -> dict[str, Any]:
    """Which system-wide sign-in options are on (fingerprint, security key, lockout) and available."""
    try:
        text = common_auth.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    lines = [ln.split("#", 1)[0] for ln in text.splitlines()]
    out: dict[str, Any] = {}
    for key, module in PAM_MODULES.items():
        out[key] = any(module in ln for ln in lines)
        out[key + "_available"] = (configs / PAM_PROFILES[key]).exists()
    out["security_key_available"] = out["security_key_available"] and bool(runner.which("pamu2fcfg"))
    out["fingerprint_available"] = out["fingerprint_available"] and bool(runner.which("fprintd-enroll"))
    return out


def read_policy(dropin: Path = PWQUALITY_DROPIN, faillock: Path = FAILLOCK_CONF) -> dict[str, Any]:
    q, f = _conf_values(dropin), _conf_values(faillock)
    methods = pam_methods()

    def num(d: dict[str, str], key: str, default: int) -> int:
        try:
            return int(d.get(key, default))
        except ValueError:
            return default

    return {
        "min_length": num(q, "minlen", 8),
        "min_classes": num(q, "minclass", 1),
        "lockout_attempts": num(f, "deny", 3) if methods["lockout"] else 0,
        "lockout_minutes": max(1, num(f, "unlock_time", 600) // 60),
        "rules_available": any(Path("/usr/lib").glob("*/security/pam_pwquality.so"))
        or any(Path("/lib").glob("*/security/pam_pwquality.so")),
        **methods,
    }


# ------------------------------------------------------------------ fingerprints (fprintd, your own)
def fingerprints(user: str) -> dict[str, Any]:
    """{"reader": bool, "fingers": [...]} for *user* (fprintd lets you see your own)."""
    if not runner.which("fprintd-list"):
        return {"reader": False, "fingers": [], "installed": False}
    result = runner.run(["fprintd-list", user], timeout=15)
    text = result.stdout + result.stderr
    if "No devices available" in text or (not result.ok and "found" not in text):
        return {"reader": False, "fingers": [], "installed": True}
    fingers = re.findall(r"#\d+:\s*([a-z-]+)", text)
    return {"reader": True, "fingers": [f for f in fingers if f in FINGERS], "installed": True}


def enroll_finger(finger: str, emit=None) -> None:
    """Touch the reader until fprintd says it's done (about 5-15 touches)."""
    if finger not in FINGERS:
        raise ValidationError("choose a finger")
    events = []

    def line(text: str) -> None:
        events.append(text)
        m = re.search(r"Enroll result:\s*(\S+)", text)
        if m and emit:
            emit({"stage": m.group(1)})

    result = runner.stream(["fprintd-enroll", "-f", finger], on_line=line, timeout=180)
    final = next((e for e in reversed(events) if "enroll-completed" in e or "enroll-failed" in e), "")
    if not result.ok or "enroll-completed" not in final:
        reason = next((e for e in reversed(events) if e.strip()), "") or "the reader did not finish"
        raise NexusError("the fingerprint was not saved", hint=reason.strip()[:200])


def delete_finger(user: str, finger: str) -> None:
    if finger not in FINGERS:
        raise ValidationError("choose a finger")
    result = runner.run(["fprintd-delete", user, "-f", finger], timeout=30)
    if not result.ok:
        raise NexusError("the fingerprint was not removed", hint=runner.first_line(result.stderr) or None)


# ------------------------------------------------------------------ security keys (pam_u2f, your own)
def u2f_file(home: str) -> Path:
    return Path(home) / ".config" / "Yubico" / "u2f_keys"


def u2f_keys(user: str, home: str) -> list[dict[str, Any]]:
    """Registered keys of *user* as {"index", "id"} (a short, non-secret fingerprint of the key handle)."""
    import hashlib

    try:
        text = u2f_file(home).read_text(encoding="utf-8")
    except OSError:
        return []
    for line in text.splitlines():
        name, _, rest = line.partition(":")
        if name == user and rest:
            entries = [e for e in rest.split(":") if e]
            return [
                {"index": i, "id": hashlib.sha256(e.split(",")[0].encode()).hexdigest()[:8].upper()}
                for i, e in enumerate(entries)
            ]
    return []


def _write_u2f(user: str, home: str, entries: list[str]) -> None:
    path = u2f_file(home)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        others = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith(user + ":")]
    except OSError:
        others = []
    lines = others + ([user + ":" + ":".join(entries)] if entries else [])
    tmp = path.with_name(".u2f_keys.new")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + ("\n" if lines else ""))
    os.replace(tmp, path)


def _u2f_entries(user: str, home: str) -> list[str]:
    try:
        for line in u2f_file(home).read_text(encoding="utf-8").splitlines():
            if line.startswith(user + ":"):
                return [e for e in line.split(":")[1:] if e]
    except OSError:
        pass
    return []


def register_u2f(user: str, home: str) -> int:
    """Touch the key when it blinks. Returns how many keys the account has now."""
    if not runner.which("pamu2fcfg"):
        raise NexusError("security key support is not installed", hint="sudo apt install pamu2fcfg libpam-u2f")
    result = runner.run(["pamu2fcfg", "-u", user, "-N"], timeout=60)  # -N: needs PIN or presence per key
    line = result.stdout.strip()
    if not result.ok or not line.startswith(user + ":"):
        raise NexusError(
            "the security key was not registered",
            hint=runner.first_line(result.stderr) or "touch the key when it blinks (within 30 seconds)",
        )
    new = [e for e in line.split(":")[1:] if e]
    entries = _u2f_entries(user, home)
    for e in new:
        if e.split(",")[0] in {x.split(",")[0] for x in entries}:
            raise NexusError("that key is already registered")
        entries.append(e)
    _write_u2f(user, home, entries)
    return len(entries)


def remove_u2f(user: str, home: str, index: int) -> None:
    entries = _u2f_entries(user, home)
    if not 0 <= index < len(entries):
        raise ValidationError("unknown key")
    del entries[index]
    _write_u2f(user, home, entries)


# ------------------------------------------------------------------ your own password
_PROMPTS = [
    (re.compile(rb"(current|old)[^:\n]*password[^:\n]*:\s*$", re.I), "current"),
    (re.compile(rb"(retype|again|re-enter)[^:\n]*password[^:\n]*:\s*$", re.I), "new"),
    (re.compile(rb"new[^:\n]*password[^:\n]*:\s*$", re.I), "new"),
]


def change_own_password(current: str, new: str, argv: list[str] | None = None, timeout: float = 30) -> None:
    """``passwd`` in a pty: it checks the current password and the password rules itself."""
    validate_password(current)
    validate_password(new)
    argv = argv or ["passwd"]
    pid, fd = pty.fork()
    if pid == 0:  # child
        try:
            os.environ.update({"LC_ALL": "C", "LANG": "C"})
            os.execvp(argv[0], argv)  # noqa: S606 — fixed argv (passwd), no shell
        finally:
            os._exit(127)
    buf, said = b"", []
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            ready, _, _ = select.select([fd], [], [], 0.5)
            if not ready:
                continue
            try:
                chunk = os.read(fd, 4096)
            except OSError:
                break
            if not chunk:
                break
            buf += chunk
            tail = buf.rsplit(b"\n", 1)[-1]
            for pattern, which in _PROMPTS:
                if pattern.search(tail):
                    os.write(fd, ((current if which == "current" else new) + "\n").encode())
                    said.append(which)
                    buf += b"\n"
                    break
        else:
            os.kill(pid, 9)
    finally:
        _, status = os.waitpid(pid, 0)
        os.close(fd)
    text = buf.decode(errors="replace")
    if os.waitstatus_to_exitcode(status) != 0:
        lines = [
            ln.strip()
            for ln in text.splitlines()
            if ln.strip() and not any(p.search(ln.encode()) for p, _ in _PROMPTS) and "passwd:" not in ln[:7]
        ]
        reason = next((ln for ln in lines if "BAD PASSWORD" in ln or "Authentication token" in ln), "")
        reason = reason or next(iter(lines), "") or "the current password may be wrong"
        if "Authentication token manipulation error" in text or "Authentication failure" in text:
            reason = "the current password is wrong"
        raise NexusError("the password was not changed", hint=reason.replace("BAD PASSWORD: ", "")[:200])
