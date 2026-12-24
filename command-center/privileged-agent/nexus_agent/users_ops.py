"""Account administration for Users & Sign-in (all behind org.nexusos.agent.users.manage).

Create, change and delete people's accounts (UID 1000-59999 only; system accounts are refused),
administrator rights through the sudo group, a fixed list of optional groups (never docker),
passwords (fed to chpasswd on stdin, never on a command line, redacted from the audit log),
lock and expiry, avatars (through AccountsService), signing out sessions, automatic sign-in,
password rules, lockout after failed sign-ins, and the fingerprint / security-key PAM profiles.

Guard rails: you can't delete, lock or demote yourself, the last administrator can't be
removed or demoted, and an account that is signed in can't be deleted.
"""

from __future__ import annotations

import base64
import contextlib
import grp
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Literal

from nexus_core import accounts, runner
from nexus_core.errors import NexusError, ValidationError
from pydantic import BaseModel, Field, field_validator

from nexus_agent.ops import Context, _write_atomic, op

ACTION_USERS = "org.nexusos.agent.users.manage"
_ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"}


def _run(argv: list[str], what: str, timeout: float = 60) -> None:
    result = runner.run(argv, timeout=timeout)
    if not result.ok:
        raise NexusError(what, hint=runner.first_line(result.stderr or result.stdout) or None)


def _chpasswd(name: str, password: str) -> None:
    """The password goes to chpasswd's stdin (hashed with the system's method, e.g. yescrypt)."""
    proc = subprocess.run(  # noqa: S603 — fixed argv; the secret is on stdin only
        ["/usr/sbin/chpasswd"],
        input=f"{name}:{password}\n",
        capture_output=True,
        text=True,
        timeout=60,
        env=_ENV,
        check=False,
    )
    if proc.returncode != 0:
        # chpasswd's messages don't include the password; keep only its first line anyway.
        raise NexusError("the password was not set", hint=runner.first_line(proc.stderr) or None)


def _self_name(ctx: Context) -> str:
    import pwd

    try:
        return pwd.getpwuid(ctx.uid).pw_name
    except KeyError:
        return ""


def _signed_in(name: str) -> bool:
    return any(s["user"] == name for s in accounts.sessions())


def _supplementary(name: str) -> set[str]:
    return {g.gr_name for g in grp.getgrall() if name in g.gr_mem}


def _existing(groups: list[str] | tuple[str, ...]) -> list[str]:
    out = []
    for g in groups:
        with contextlib.suppress(KeyError):
            grp.getgrnam(g)
            out.append(g)
    return out


class _Name(BaseModel):
    model_config = {"extra": "forbid"}
    name: str

    @field_validator("name")
    @classmethod
    def _valid(cls, v: str) -> str:
        return accounts.validate_username(v)


def _groups(v: list[str]) -> list[str]:
    bad = [g for g in v if g not in accounts.OPTIONAL_GROUPS]
    if bad:
        raise ValueError("these groups can't be given here: " + ", ".join(bad))
    return sorted(set(v))


# ------------------------------------------------------------------ create
class CreateParams(_Name):
    full_name: str = ""
    administrator: bool = False
    password: str = Field(min_length=1, max_length=512)
    must_change: bool = False
    groups: list[str] | None = None

    @field_validator("full_name")
    @classmethod
    def _full(cls, v: str) -> str:
        return accounts.validate_full_name(v)

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str) -> str:
        return accounts.validate_password(v)

    @field_validator("groups")
    @classmethod
    def _g(cls, v: list[str] | None) -> list[str] | None:
        return v if v is None else _groups(v)


@op("users.create", ACTION_USERS, CreateParams)
def _create(p: CreateParams, ctx: Context) -> dict[str, Any]:
    import pwd

    with contextlib.suppress(KeyError):
        pwd.getpwnam(p.name)
        raise NexusError(f"{p.name} already exists")
    with contextlib.suppress(KeyError):
        grp.getgrnam(p.name)
        raise NexusError(f"there is already a group called {p.name}", hint="choose another user name")
    groups = _existing(p.groups if p.groups is not None else accounts.DEFAULT_GROUPS)
    if p.administrator:
        groups = sorted({*groups, *_existing([accounts.ADMIN_GROUP])})
    argv = ["useradd", "--create-home", "--user-group", "--shell", "/bin/bash", "--comment", p.full_name]
    if groups:
        argv += ["--groups", ",".join(groups)]
    _run([*argv, "--", p.name], f"{p.name} was not created")
    try:
        _chpasswd(p.name, p.password)
        if p.must_change:
            _run(["chage", "--lastday", "0", p.name], "could not ask for a new password at the first sign-in")
    except NexusError:
        runner.run(["userdel", "--remove", p.name], timeout=120)  # roll back: no account without a password
        raise
    ctx.emit({"type": "log", "line": f"created {p.name}" + (" (administrator)" if p.administrator else "")})
    return {"name": p.name, "uid": pwd.getpwnam(p.name).pw_uid, "groups": groups}


# ------------------------------------------------------------------ change
class UpdateParams(_Name):
    full_name: str | None = None
    administrator: bool | None = None
    groups: list[str] | None = None
    locked: bool | None = None
    expires: str | None = Field(default=None, pattern=r"^(\d{4}-\d{2}-\d{2})?$")  # "" = never

    @field_validator("full_name")
    @classmethod
    def _full(cls, v: str | None) -> str | None:
        return v if v is None else accounts.validate_full_name(v)

    @field_validator("groups")
    @classmethod
    def _g(cls, v: list[str] | None) -> list[str] | None:
        return v if v is None else _groups(v)


@op("users.update", ACTION_USERS, UpdateParams)
def _update(p: UpdateParams, ctx: Context) -> dict[str, Any]:
    accounts.human(p.name)
    me = _self_name(ctx)
    admins = accounts.administrators()
    if p.name == me and (p.administrator is False or p.locked or (p.expires not in (None, ""))):
        raise NexusError("you can't lock, expire or remove administrator rights from your own account")
    if p.administrator is False and p.name in admins and admins <= {p.name}:
        raise NexusError("this is the last administrator", hint="make another account an administrator first")
    changed = []
    if p.full_name is not None:
        _run(["usermod", "--comment", p.full_name, "--", p.name], "the name was not changed")
        changed.append("name")
    if p.groups is not None or p.administrator is not None:
        current = _supplementary(p.name)
        wanted = set(current)
        if p.groups is not None:  # only the optional groups are replaced; any other membership stays
            wanted = (wanted - set(accounts.OPTIONAL_GROUPS)) | set(_existing(p.groups))
        if p.administrator is not None:
            admin_groups = {accounts.ADMIN_GROUP, accounts.LEGACY_ADMIN_GROUP}
            wanted = (wanted | set(_existing([accounts.ADMIN_GROUP]))) if p.administrator else wanted - admin_groups
        if "docker" in wanted - current:  # never added here (root-equivalent)
            wanted.discard("docker")
        if wanted != current:
            _run(["usermod", "--groups", ",".join(sorted(wanted)), "--", p.name], "the groups were not changed")
            changed.append("groups")
    if p.locked is not None:
        _run(["usermod", "--lock" if p.locked else "--unlock", "--", p.name], "the account was not changed")
        changed.append("locked" if p.locked else "unlocked")
    if p.expires is not None:
        _run(["chage", "--expiredate", p.expires or "-1", p.name], "the expiry date was not changed")
        changed.append("expiry")
    ctx.emit({"type": "log", "line": f"{p.name}: " + (", ".join(changed) or "no changes")})
    return {"name": p.name, "changed": changed}


class PasswordParams(_Name):
    password: str = Field(min_length=1, max_length=512)
    must_change: bool = False

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str) -> str:
        return accounts.validate_password(v)


@op("users.password", ACTION_USERS, PasswordParams)
def _password(p: PasswordParams, ctx: Context) -> dict[str, Any]:
    accounts.human(p.name)
    _chpasswd(p.name, p.password)
    if p.must_change:
        _run(["chage", "--lastday", "0", p.name], "could not ask for a new password at the next sign-in")
    return {"name": p.name, "must_change": p.must_change}


class DeleteParams(_Name):
    remove_home: bool = False


@op("users.delete", ACTION_USERS, DeleteParams)
def _delete(p: DeleteParams, ctx: Context) -> dict[str, Any]:
    accounts.human(p.name)
    if p.name == _self_name(ctx):
        raise NexusError("you can't delete your own account")
    admins = accounts.administrators()
    if p.name in admins and admins <= {p.name}:
        raise NexusError("this is the last administrator")
    if _signed_in(p.name):
        raise NexusError(f"{p.name} is signed in", hint="sign the session out first (Sessions)")
    if accounts.autologin_user() == p.name:
        _autologin_off()
    _run(["userdel", *(["--remove"] if p.remove_home else []), "--", p.name], f"{p.name} was not deleted", 300)
    return {"name": p.name, "home_removed": p.remove_home}


class FailuresParams(_Name):
    pass


@op("users.info", ACTION_USERS, FailuresParams)
def _info(p: FailuresParams, ctx: Context) -> dict[str, Any]:
    """Lock, expiry and failed sign-ins of one account (from shadow/faillock; never the hash)."""
    accounts.human(p.name)
    status = runner.run(["passwd", "--status", p.name], timeout=10).stdout.split()
    expires = ""
    for line in runner.run(["chage", "--list", p.name], timeout=10, env={**_ENV, "LC_ALL": "C"}).stdout.splitlines():
        if line.startswith("Account expires") and "never" not in line:
            expires = line.split(":", 1)[1].strip()
    failures = runner.run(["faillock", "--user", p.name], timeout=10).stdout
    count = sum(1 for ln in failures.splitlines() if re.match(r"^\d{4}-\d{2}-\d{2}", ln.strip()))
    return {"name": p.name, "locked": len(status) > 1 and status[1] == "L", "expires": expires, "failures": count}


@op("users.reset_failures", ACTION_USERS, FailuresParams)
def _reset_failures(p: FailuresParams, ctx: Context) -> dict[str, Any]:
    accounts.human(p.name)
    _run(["faillock", "--user", p.name, "--reset"], "the failed sign-ins were not cleared")
    return {"name": p.name}


class AvatarParams(_Name):
    image: str = Field(max_length=700_000)  # base64 PNG/JPEG, ≤ 512 KB


@op("users.avatar", ACTION_USERS, AvatarParams)
def _avatar(p: AvatarParams, ctx: Context) -> dict[str, Any]:
    entry = accounts.human(p.name)
    try:
        data = base64.b64decode(p.image, validate=True)
    except ValueError as exc:
        raise ValidationError("not a picture") from exc
    if len(data) > 512 * 1024 or not (data.startswith(b"\x89PNG\r\n\x1a\n") or data.startswith(b"\xff\xd8\xff")):
        raise ValidationError("use a PNG or JPEG picture up to 512 KB")
    with tempfile.TemporaryDirectory(prefix="nexus-avatar-") as d:
        path = Path(d) / "avatar"
        path.write_bytes(data)
        os.chmod(path, 0o644)
        os.chmod(d, 0o755)  # noqa: S103 — accounts-daemon must read the picture; removed right after
        _run(
            ["busctl", "--system", "call", "org.freedesktop.Accounts", f"/org/freedesktop/Accounts/User{entry.pw_uid}",
             "org.freedesktop.Accounts.User", "SetIconFile", "s", str(path)],
            "the picture was not changed",
        )  # fmt: skip
    return {"name": p.name}


# ------------------------------------------------------------------ sessions, automatic sign-in
class SessionParams(BaseModel):
    model_config = {"extra": "forbid"}
    session: str = Field(pattern=r"^[A-Za-z0-9]{1,16}$")


@op("sessions.terminate", ACTION_USERS, SessionParams)
def _terminate(p: SessionParams, ctx: Context) -> dict[str, Any]:
    found = next((s for s in accounts.sessions() if s["id"] == p.session), None)
    if not found:
        raise NexusError("that session has already ended")
    _run(["loginctl", "terminate-session", p.session], "the session was not signed out")
    return {"session": p.session, "user": found["user"]}


class AutologinParams(BaseModel):
    model_config = {"extra": "forbid"}
    name: str = ""  # "" = off

    @field_validator("name")
    @classmethod
    def _valid(cls, v: str) -> str:
        return v and accounts.validate_username(v)


def _autologin_off() -> None:
    from nexus_core import login_screen as ls

    with contextlib.suppress(FileNotFoundError):
        (ls.DROPINS / accounts.AUTOLOGIN_DROPIN).unlink()


@op("login.autologin", ACTION_USERS, AutologinParams)
def _autologin(p: AutologinParams, ctx: Context) -> dict[str, Any]:
    from nexus_core import login_screen as ls

    if not p.name:
        _autologin_off()
    else:
        entry = accounts.human(p.name)
        if accounts.details(entry.pw_uid).get("locked"):
            raise NexusError(f"{p.name} is locked")
        ls.DROPINS.mkdir(parents=True, exist_ok=True)
        _write_atomic(
            ls.DROPINS / accounts.AUTOLOGIN_DROPIN, accounts.autologin_text(p.name, accounts.default_session())
        )
    effective = accounts.autologin_user()
    if effective != p.name:
        raise NexusError(
            "another SDDM setting overrides automatic sign-in",
            hint=f"[Autologin] User={effective or '(empty)'} in a later file under /etc/sddm.conf.d or /etc/sddm.conf",
        )
    return {"user": p.name}


# ------------------------------------------------------------------ password rules, lockout, methods
@op("auth.policy", ACTION_USERS, accounts.Policy)
def _policy(p: accounts.Policy, ctx: Context) -> dict[str, Any]:
    accounts.PWQUALITY_DROPIN.parent.mkdir(parents=True, exist_ok=True)
    _write_atomic(accounts.PWQUALITY_DROPIN, accounts.pwquality_text(p))
    try:
        existing = accounts.FAILLOCK_CONF.read_text(encoding="utf-8")
    except FileNotFoundError:
        existing = ""
    _write_atomic(accounts.FAILLOCK_CONF, accounts.faillock_text(existing, p))
    _pam_profile("lockout", p.lockout_attempts > 0)
    return accounts.read_policy()


class MethodsParams(BaseModel):
    model_config = {"extra": "forbid"}
    method: Literal["fingerprint", "security_key"]
    enabled: bool


def _pam_profile(key: str, enabled: bool) -> None:
    """pam-auth-update --enable/--disable one profile, then check it really changed common-auth."""
    profiles = [accounts.PAM_PROFILES[key]] + (["nexusos-faillock-notify"] if key == "lockout" else [])
    if enabled and not (accounts.PAM_CONFIGS / profiles[0]).exists():
        raise NexusError(
            "not installed", hint={"fingerprint": "sudo apt install libpam-fprintd"}.get(key, "nexus-auth")
        )
    if accounts.pam_methods()[key] == enabled:
        return
    result = runner.run(
        ["pam-auth-update", "--enable" if enabled else "--disable", *profiles],
        timeout=60,
        env={**_ENV, "DEBIAN_FRONTEND": "noninteractive"},
    )
    if not result.ok or accounts.pam_methods()[key] != enabled:
        raise NexusError(
            "the sign-in configuration was not changed",
            hint=runner.first_line(result.stderr)
            or "/etc/pam.d/common-auth has local changes; run 'sudo pam-auth-update' to review",
        )


@op("auth.methods", ACTION_USERS, MethodsParams)
def _methods(p: MethodsParams, ctx: Context) -> dict[str, Any]:
    """Fingerprint (pam_fprintd) or security key (pam_u2f, accounts without a key are not affected)."""
    _pam_profile(p.method, p.enabled)
    return accounts.pam_methods()
