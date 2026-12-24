"""Managed PAM integration for the sign-in screen (SDDM) and the lock screen (kscreenlocker).

Rules:
- only ``sddm`` and ``kde-fingerprint`` are touched; common-auth (sudo, ssh, TTY logins)
  never is;
- package-owned files in /usr/lib/pam.d are never edited: a managed override is written to
  /etc/pam.d, which PAM reads first;
- every change is backed up first, validated before it is moved into place (atomically),
  and can be undone (``disable``) or rolled back to any backup (``restore``);
- the added line can only ever *add* a way in; every failure of it falls through to the
  password.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nexus_auth import paths, storage

BEGIN = "# BEGIN nexus-auth: managed by NexusOS. Undo with: sudo nexus-auth-pam disable"
END = "# END nexus-auth"
TARGETS = {
    "sddm": ("login", "default=ignore"),
    "kde-fingerprint": ("lock", "default=die"),
}
KEEP_BACKUPS = 10
TYPES = {"auth", "account", "password", "session"}
CONTROLS = {"required", "requisite", "sufficient", "optional", "include", "substack"}
ACTIONS = {"ignore", "bad", "die", "ok", "done", "reset"}
RETURN_CODES = {
    "success", "open_err", "symbol_err", "service_err", "system_err", "buf_err", "perm_denied", "auth_err",
    "cred_insufficient", "authinfo_unavail", "user_unknown", "maxtries", "new_authtok_reqd", "acct_expired",
    "session_err", "cred_unavail", "cred_expired", "cred_err", "no_module_data", "conv_err", "authtok_err",
    "authtok_recover_err", "authtok_lock_busy", "authtok_disable_aging", "try_again", "ignore", "abort",
    "authtok_expired", "module_unknown", "bad_item", "conv_again", "incomplete", "default",
}  # fmt: skip
LEADING_MODULES = {"pam_nologin.so", "pam_succeed_if.so"}


def vendor_dir() -> Path:
    return Path(os.environ.get("NEXUS_AUTH_ROOT", "/")) / "usr/lib/pam.d"


def module_dirs() -> list[Path]:
    root = Path(os.environ.get("NEXUS_AUTH_ROOT", "/"))
    return [root / p for p in ("usr/lib/x86_64-linux-gnu/security", "usr/lib/aarch64-linux-gnu/security",
                               "usr/lib/security", "lib/security")]  # fmt: skip


def managed_line(service: str) -> str:
    mode, default = TARGETS[service]
    return f"auth    [success=done authinfo_unavail=ignore ignore=ignore {default}]    pam_nexus.so mode={mode}"


class PamConfigError(Exception):
    pass


@dataclass
class Target:
    service: str
    etc: Path
    vendor: Path

    def source(self) -> Path | None:
        if self.etc.exists():
            return self.etc
        if self.vendor.exists():
            return self.vendor
        return None


def targets() -> list[Target]:
    return [Target(s, paths.pam_dir() / s, vendor_dir() / s) for s in TARGETS]


# ---------------------------------------------------------------- text handling
def strip_block(text: str) -> str:
    lines = text.splitlines()
    out, inside = [], False
    for line in lines:
        if line.strip() == BEGIN:
            inside = True
            continue
        if inside and line.strip() == END:
            inside = False
            continue
        if not inside:
            out.append(line)
    if inside:
        raise PamConfigError("unterminated nexus-auth block")
    return "\n".join(out) + ("\n" if text.endswith("\n") or out else "")


def has_block(text: str) -> bool:
    return any(line.strip() == BEGIN for line in text.splitlines())


def insert_block(text: str, service: str) -> str:
    """Put the managed line before the first auth rule that isn't a leading guard."""
    clean = strip_block(text)
    lines = clean.splitlines()
    at = None
    for i, raw in enumerate(lines):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("@include"):
            if line.split()[1:2] == ["common-auth"]:
                at = i
                break
            continue
        fields = _fields(line)
        if fields and fields[0].lstrip("-") == "auth" and _module_name(fields) not in LEADING_MODULES:
            at = i
            break
    if at is None:
        raise PamConfigError(f"{service}: no auth rule found to insert before")
    block = [BEGIN, managed_line(service), END]
    return "\n".join(lines[:at] + block + lines[at:]) + "\n"


def _fields(line: str) -> list[str]:
    # A bracketed control may contain spaces: keep it as one field.
    m = re.match(r"^(-?\w+)\s+(\[[^\]]*\]|\S+)\s+(\S+)(.*)$", line)
    if not m:
        return []
    return [m.group(1), m.group(2), m.group(3), *m.group(4).split()]


def _module_name(fields: list[str]) -> str:
    return os.path.basename(fields[2]) if len(fields) > 2 else ""


# ---------------------------------------------------------------- validation
def validate(text: str, service: str, original: str | None = None) -> list[str]:
    """Problems with *text* as a PAM service file; empty means it's safe to install."""
    problems: list[str] = []
    blocks = sum(1 for line in text.splitlines() if line.strip() == BEGIN)
    if blocks > 1:
        problems.append("more than one nexus-auth block")
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("@include"):
            parts = line.split()
            if len(parts) != 2 or not _include_exists(parts[1]):
                problems.append(f"line {n}: include target missing: {line}")
            continue
        fields = _fields(line)
        if len(fields) < 3:
            problems.append(f"line {n}: not a PAM rule")
            continue
        optional_module = fields[0].startswith("-")
        if fields[0].lstrip("-") not in TYPES:
            problems.append(f"line {n}: unknown type {fields[0]}")
        control = fields[1]
        if control.startswith("["):
            for item in control.strip("[]").split():
                key, _, value = item.partition("=")
                if key not in RETURN_CODES or not (value in ACTIONS or value.isdigit()):
                    problems.append(f"line {n}: bad control {item}")
        elif control not in CONTROLS:
            problems.append(f"line {n}: bad control {control}")
        if control in ("include", "substack"):
            if not _include_exists(fields[2]):
                problems.append(f"line {n}: include target missing: {fields[2]}")
        elif not optional_module and not _module_exists(fields[2]):
            problems.append(f"line {n}: module not installed: {fields[2]}")
    if service == "sddm" and not any(
        line.strip().startswith("@include common-auth") or "pam_unix.so" in line for line in text.splitlines()
    ):
        problems.append("the password check (common-auth) is missing")
    if original is not None and strip_block(text).splitlines() != strip_block(original).splitlines():
        problems.append("lines outside the nexus-auth block would change")
    return problems


def _unnumbered(problem: str) -> str:
    return re.sub(r"^line \d+: ", "", problem)


def _module_exists(name: str) -> bool:
    if name.startswith("/"):
        return Path(os.environ.get("NEXUS_AUTH_ROOT", "/")).joinpath(name.lstrip("/")).exists()
    return any((d / name).exists() for d in module_dirs())


def _include_exists(name: str) -> bool:
    return (paths.pam_dir() / name).exists() or (vendor_dir() / name).exists()


# ---------------------------------------------------------------- backups
def backup_root() -> Path:
    return paths.state_dir() / "pam-backup"


def _state_file() -> Path:
    return paths.state_dir() / "pam-state.json"


def backup(reason: str) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() % 1_000_000:06d}"
    dest = storage.ensure_dir(backup_root() / stamp)
    manifest: dict[str, Any] = {"reason": reason, "created": time.time(), "files": {}}
    for t in targets():
        if t.etc.exists():
            shutil.copy2(t.etc, dest / t.service)
            manifest["files"][t.service] = "present"
        else:
            manifest["files"][t.service] = "absent"
    storage.write_json(dest / "manifest.json", manifest)
    _prune()
    return stamp


def backups() -> list[dict[str, Any]]:
    out = []
    root = backup_root()
    if root.exists():
        for d in sorted(root.iterdir(), reverse=True):
            m = storage.read_json(d / "manifest.json", None)
            if isinstance(m, dict):
                out.append({"id": d.name, "reason": m.get("reason", ""), "created": m.get("created", 0),
                            "files": m.get("files", {})})  # fmt: skip
    return out


def _prune() -> None:
    for old in backups()[KEEP_BACKUPS:]:
        shutil.rmtree(backup_root() / old["id"], ignore_errors=True)


# ---------------------------------------------------------------- operations
def _install(path: Path, text: str) -> None:
    storage.write_bytes(path, text.encode(), 0o644)


def status() -> dict[str, Any]:
    state = storage.read_json(_state_file(), {})
    services = {}
    for t in targets():
        src = t.source()
        text = src.read_text(encoding="utf-8") if src else ""
        services[t.service] = {
            "present": src is not None,
            "override": t.etc.exists(),
            "enabled": has_block(text),
            "problems": validate(text, t.service) if src else ["not installed"],
        }
    return {
        "module": _module_exists("pam_nexus.so"),
        "services": services,
        "enabled": any(s["enabled"] for s in services.values()),
        "created": state.get("created", []),
        "backups": backups()[:5],
    }


def enable() -> dict[str, Any]:
    if not _module_exists("pam_nexus.so"):
        raise PamConfigError("pam_nexus.so is not installed")
    plans: list[tuple[Target, str, str]] = []
    for t in targets():
        src = t.source()
        if src is None:
            continue  # e.g. kscreenlocker not installed
        original = src.read_text(encoding="utf-8")
        new = insert_block(original, t.service)
        if new == original:
            continue
        # Only problems this change would introduce count (a vendor stack may already list a
        # module that isn't installed, such as pam_fprintd without fprintd).
        before = {_unnumbered(p) for p in validate(original, t.service)}
        problems = [
            p for p in validate(new, t.service, original) if _unnumbered(p) not in before or "password check" in p
        ]
        if problems:
            raise PamConfigError(f"{t.service}: " + "; ".join(problems))
        plans.append((t, original, new))
    if not plans:
        return status()
    stamp = backup("before enable")
    state = storage.read_json(_state_file(), {})
    created = set(state.get("created", []))
    for t, _original, new in plans:
        if not t.etc.exists():
            created.add(t.service)
        _install(t.etc, new)
    storage.write_json(_state_file(), {"created": sorted(created), "backup": stamp})
    return status()


def disable() -> dict[str, Any]:
    state = storage.read_json(_state_file(), {})
    created = set(state.get("created", []))
    touched = [t for t in targets() if t.etc.exists() and has_block(t.etc.read_text(encoding="utf-8"))]
    if not touched:
        return status()
    backup("before disable")
    for t in touched:
        text = strip_block(t.etc.read_text(encoding="utf-8"))
        vendor = t.vendor.read_text(encoding="utf-8") if t.vendor.exists() else None
        if t.service in created and vendor is not None and text.splitlines() == vendor.splitlines():
            t.etc.unlink()  # our override was a copy of the vendor file: go back to it
        else:
            problems = validate(text, t.service)
            if any("include target missing" in p or "not a PAM rule" in p for p in problems):
                raise PamConfigError(f"{t.service}: " + "; ".join(problems))
            _install(t.etc, text)
        created.discard(t.service)
    storage.write_json(_state_file(), {"created": sorted(created)})
    return status()


def restore(backup_id: str) -> dict[str, Any]:
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9]{6}", backup_id or ""):
        raise PamConfigError("bad backup id")
    src = backup_root() / backup_id
    manifest = storage.read_json(src / "manifest.json", None)
    if not isinstance(manifest, dict):
        raise PamConfigError("no such backup")
    backup(f"before restoring {backup_id}")
    for t in targets():
        state = manifest.get("files", {}).get(t.service)
        if state == "present":
            text = (src / t.service).read_text(encoding="utf-8")
            problems = [p for p in validate(text, t.service) if "module not installed: pam_nexus.so" not in p]
            if problems:
                raise PamConfigError(f"{t.service}: backup is not valid: " + "; ".join(problems))
            _install(t.etc, text)
        elif state == "absent" and t.etc.exists():
            t.etc.unlink()
    return status()


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="nexus-auth-pam", description="Turn NexusOS face/phone sign-in "
                                     "on or off in the SDDM and lock-screen PAM stacks.")  # fmt: skip
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("enable")
    sub.add_parser("disable")
    sub.add_parser("backups")
    r = sub.add_parser("restore")
    r.add_argument("backup")
    args = parser.parse_args(argv)
    if args.cmd != "status" and args.cmd != "backups" and os.geteuid() != 0:
        parser.error("run as root (sudo)")
    try:
        result: Any = {
            "status": status, "enable": enable, "disable": disable, "backups": backups,
            "restore": lambda: restore(args.backup),
        }[args.cmd]()  # fmt: skip
    except PamConfigError as exc:
        print(f"nexus-auth-pam: {exc}")
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
