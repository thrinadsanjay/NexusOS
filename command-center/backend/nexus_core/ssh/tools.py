"""Helpers behind SSH Connections: parse an ssh command, import ~/.ssh/config, list and
create keys, copy a public key to a server, reachability and the first-connect host key check.

Nothing here prints or logs a secret; a new key's passphrase goes straight into the
key file's encryption and (if asked) into the Secret Service.
"""

from __future__ import annotations

import base64
import os
import re
import shlex
import socket
import struct
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from nexus_core import runner, terminal, validation
from nexus_core.errors import NexusError, ValidationError
from nexus_core.ssh import config, hostkeys, profiles
from nexus_core.store import Store

KEY_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SSH_FLAGS_WITH_VALUE = set("bcDEeFIiJLlmOoPpQRSWw")


def ssh_dir() -> Path:
    return Path.home() / ".ssh"


# ---------------------------------------------------------------- paste an ssh command
def parse_command(text: str) -> dict:
    """``ssh -p 2222 -i ~/.ssh/k admin@host`` / ``admin@host:2222`` / ``host`` → profile fields."""
    text = (text or "").strip()
    if not text:
        raise ValidationError("paste an ssh command or user@host")
    try:
        words = shlex.split(text)
    except ValueError as exc:
        raise ValidationError(f"cannot read the command: {exc}") from None
    if words and words[0].endswith("ssh"):
        words = words[1:]
    out: dict = {}
    target = None
    i = 0
    while i < len(words):
        w = words[i]
        if w.startswith("-") and len(w) >= 2:
            flag, rest = w[1], w[2:]
            if flag in _SSH_FLAGS_WITH_VALUE:
                value = rest or (words[i + 1] if i + 1 < len(words) else "")
                i += 1 if rest else 2
                if flag == "p":
                    out["port"] = int(value) if value.isdigit() else None
                elif flag == "l":
                    out["user"] = value
                elif flag == "i":
                    out["key_path"] = value
                elif flag == "J":
                    out["jump"] = value
                elif flag == "o" and "=" in value:
                    k, v = value.split("=", 1)
                    if k.lower() == "port" and v.isdigit():
                        out["port"] = int(v)
                    elif k.lower() == "user":
                        out["user"] = v
                continue
            i += 1
            continue
        if target is None:
            target = w
            i += 1
            continue
        break  # a remote command follows; it is not part of the connection
    if not target:
        raise ValidationError("no host in the command")
    if target.startswith("ssh://"):
        target = target[6:].rstrip("/")
    if "@" in target:
        user, target = target.rsplit("@", 1)
        out.setdefault("user", user)
    m = re.match(r"^\[([^\]]+)\](?::(\d+))?$", target) or re.match(r"^([^:]+):(\d+)$", target)
    if m:
        target = m.group(1)
        if m.group(2):
            out.setdefault("port", int(m.group(2)))
    out["host"] = validation.host_or_ip(target)
    if out.get("port") is not None:
        out["port"] = validation.port(out["port"])
    else:
        out.pop("port", None)
    if out.get("user"):
        out["user"] = validation.ssh_user(out["user"])
    out["name"] = out["host"].split(".")[0] if not re.match(r"^[\d.:]+$", out["host"]) else out["host"]
    return out


# ---------------------------------------------------------------- import ~/.ssh/config
def read_config(path: Path | None = None) -> list[dict]:
    """Concrete ``Host`` entries (no wildcards) of an OpenSSH client config."""
    path = path or ssh_dir() / "config"
    if not path.is_file():
        return []
    entries: list[dict] = []
    current: list[dict] = []
    for raw in path.read_text(errors="replace").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        m = re.match(r"^(\S+)\s*(?:=\s*|\s+)(.+)$", line)
        if not m:
            continue
        key, value = m.group(1).lower(), m.group(2).strip().strip('"')
        if key == "match":
            current = []
            continue
        if key == "host":
            current = [{"alias": a, "options": {}} for a in value.split() if not re.search(r"[*?!]", a)]
            entries += current
            continue
        for e in current:
            e["options"].setdefault(key, value)
    out = []
    for e in entries:
        o = e["options"]
        item = {"name": e["alias"], "host": o.get("hostname", e["alias"]), "port": 22, "user": o.get("user", "")}
        if o.get("port", "").isdigit():
            item["port"] = int(o["port"])
        if o.get("identityfile"):
            item["key_path"] = o["identityfile"]
        if o.get("proxyjump") and o["proxyjump"].lower() != "none":
            item["jump"] = o["proxyjump"].split(",")[0]
        if o.get("forwardagent", "").lower() == "yes":
            item["agent_forwarding_wanted"] = True
        out.append(item)
    return out


def import_candidates(store: Store | None = None, path: Path | None = None) -> list[dict]:
    """Config entries with whether they can be imported and whether a profile already exists."""
    existing = {(p.host, p.port, p.user) for p in profiles.list_profiles(store=store)}
    names = {p.name for p in profiles.list_profiles(store=store)}
    out = []
    for e in read_config(path):
        problem = ""
        try:
            validation.host_or_ip(e["host"])
            if e["user"]:
                validation.ssh_user(e["user"])
            if e.get("key_path") and not Path(os.path.expanduser(e["key_path"])).is_file():
                problem = f"key file not found: {e['key_path']}"
        except (ValueError, NexusError) as exc:
            problem = str(exc)
        if not e["user"]:
            e["user"] = os.environ.get("USER", "") or "root"
        e["exists"] = (e["host"], e["port"], e["user"]) in existing or e["name"] in names
        e["problem"] = problem
        out.append(e)
    return out


def import_config(names: list[str], store: Store | None = None, path: Path | None = None) -> list[str]:
    """Create profiles for the chosen config aliases (jump hosts linked when imported too)."""
    chosen = [e for e in import_candidates(store, path) if e["name"] in set(names) and not e["problem"]]
    by_name = {p.name: p for p in profiles.list_profiles(store=store)}
    saved: dict[str, profiles.SSHProfile] = {}
    # jump hosts first so their profiles exist when linking
    chosen.sort(key=lambda e: 1 if e.get("jump") else 0)
    for e in chosen:
        jump = e.get("jump")
        jump_profile = saved.get(jump) or by_name.get(jump) if jump else None
        p = profiles.SSHProfile(
            name=e["name"],
            host=e["host"],
            port=e["port"],
            user=e["user"],
            auth="key" if e.get("key_path") else "agent",
            key_path=e.get("key_path"),
            jump_profile_id=jump_profile.id if jump_profile else None,
            group="Imported",
            notes="Imported from ~/.ssh/config",
        )
        saved[e["name"]] = profiles.save(p, store)
    return [p.name for p in saved.values()]


# ---------------------------------------------------------------- keys in ~/.ssh
def _openssh_cipher(text: str) -> str | None:
    body = "".join(ln for ln in text.splitlines() if ln and not ln.startswith("-----"))
    try:
        blob = base64.b64decode(body)
    except ValueError:
        return None
    magic = b"openssh-key-v1\x00"
    if not blob.startswith(magic):
        return None
    (n,) = struct.unpack(">I", blob[len(magic) : len(magic) + 4])
    return blob[len(magic) + 4 : len(magic) + 4 + n].decode(errors="replace")


def _protected(private: Path) -> bool | None:
    try:
        text = private.read_text(errors="replace")[:20000]
    except OSError:
        return None
    if "BEGIN OPENSSH PRIVATE KEY" in text:
        cipher = _openssh_cipher(text)
        return None if cipher is None else cipher != "none"
    return "ENCRYPTED" in text


def list_keys(store: Store | None = None) -> list[dict]:
    """Private keys in ~/.ssh that have a .pub next to them (type, size, comment, passphrase)."""
    folder = ssh_dir()
    if not folder.is_dir():
        return []
    used: dict[str, int] = {}
    for p in profiles.list_profiles(store=store):
        if p.key_path:
            k = str(Path(p.key_path).expanduser())
            used[k] = used.get(k, 0) + 1
    out = []
    for pub in sorted(folder.glob("*.pub")):
        private = pub.with_suffix("")
        if not private.is_file():
            continue
        parts = pub.read_text(errors="replace").split()
        if len(parts) < 2:
            continue
        info = runner.run(["ssh-keygen", "-lf", str(pub)], timeout=10)
        bits, fp, kind = "", "", parts[0]
        if info.ok and info.stdout.split():
            f = info.stdout.split()
            bits, fp = f[0], f[1]
            kind = f[-1].strip("()") if f[-1].startswith("(") else kind
        kind = kind.upper().replace("SSH-", "")
        weak = kind in {"DSA", "DSS"} or (kind == "RSA" and bits.isdigit() and int(bits) < 3072)
        out.append(
            {
                "name": private.name,
                "path": "~/.ssh/" + private.name,
                "type": kind,
                "bits": int(bits) if bits.isdigit() else 0,
                "fingerprint": fp,
                "comment": " ".join(parts[2:]),
                "protected": _protected(private),
                "weak": weak,
                "usedBy": used.get(str(private), 0),
            }
        )
    return out


def generate_key(name: str, comment: str = "", passphrase: str = "") -> str:
    """Create ~/.ssh/<name> (Ed25519, OpenSSH format) and its .pub. Returns ``~/.ssh/<name>``."""
    if not KEY_NAME_RE.match(name or ""):
        raise ValidationError("key name: letters, digits, '.', '_' and '-'")
    comment = validation.single_line(comment or "", max_len=120, field="comment") if comment else ""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    folder = ssh_dir()
    folder.mkdir(mode=0o700, exist_ok=True)
    private, public = folder / name, folder / f"{name}.pub"
    if private.exists() or public.exists():
        raise ValidationError(f"~/.ssh/{name} already exists")
    key = Ed25519PrivateKey.generate()
    encryption = (
        serialization.BestAvailableEncryption(passphrase.encode()) if passphrase else serialization.NoEncryption()
    )
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, encryption)
    pub = key.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
    fd = os.open(private, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(pem)
    public.write_text(pub.decode() + (f" {comment}" if comment else "") + "\n")
    public.chmod(0o644)
    return f"~/.ssh/{name}"


def copy_id(profile_id: str, key_path: str | None = None, store: Store | None = None) -> int:
    """Run ssh-copy-id in a Konsole tab; the server's password is typed there, not here."""
    profile = profiles.get(profile_id, store)
    chosen = key_path or profile.key_path
    if not chosen:
        raise ValidationError("choose a key that has a .pub file next to it")
    key = Path(os.path.expanduser(chosen))
    pub = key.with_name(key.name + ".pub")
    if not pub.is_file():
        raise ValidationError(f"{chosen}.pub not found")
    if runner.which("ssh-copy-id") is None:
        raise NexusError("ssh-copy-id not found", hint="sudo apt install openssh-client")
    cfg = config.write(profiles.list_profiles(store=store))
    tab = terminal.TerminalTab(
        title=f"Copy key to {validation.display_name(profile.name)}",
        command=["ssh-copy-id", "-i", str(pub), "-F", str(cfg), profile.alias],
        konsole_profile=profile.konsole_profile,
    )
    return terminal.launch(terminal.konsole_argv(tab))


# ---------------------------------------------------------------- reachability
def _reachable(host: str, port: int, timeout: float) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def reachability(store: Store | None = None, timeout: float = 1.5) -> dict[str, str]:
    """``up`` / ``down`` per profile; ``via`` for hosts behind a jump host (state of the jump host)."""
    all_profiles = profiles.list_profiles(store=store)
    direct = [p for p in all_profiles if not p.jump_profile_id]
    with ThreadPoolExecutor(max_workers=min(16, len(direct) or 1)) as pool:
        states = dict(
            zip(
                [p.id for p in direct],
                pool.map(lambda p: "up" if _reachable(p.host, p.port, timeout) else "down", direct),
                strict=True,
            )
        )
    by_id = {p.id: p for p in all_profiles}
    for p in all_profiles:
        if p.jump_profile_id:
            root, seen = p, set()
            while root.jump_profile_id and root.jump_profile_id in by_id and root.id not in seen:
                seen.add(root.id)
                root = by_id[root.jump_profile_id]
            states[p.id] = "via-" + states.get(root.id, "down")
    return states


# ---------------------------------------------------------------- first connect
def known_fingerprint(host: str, port: int = 22) -> dict:
    """The trusted key of a host (Ed25519 first) as {type, fingerprint}; {} when not trusted yet."""
    try:
        keys = hostkeys.known_keys(host, port)
    except (ValueError, NexusError):
        return {}
    if not keys:
        return {}
    order = ["ssh-ed25519", "ecdsa-sha2-nistp256", "rsa-sha2-512", "ssh-rsa"]
    kind, blob = sorted(keys, key=lambda k: order.index(k[0]) if k[0] in order else 99)[0]
    label = {"ssh-ed25519": "ED25519", "ssh-rsa": "RSA"}.get(kind, kind.split("-")[0].upper())
    return {"type": label, "fingerprint": hostkeys._fingerprint(f"{host} {kind} {blob}")}


def host_check(profile_id: str, store: Store | None = None) -> dict:
    """``known`` / ``new`` (show the fingerprints) / ``changed`` (stop) / ``unreachable``."""
    p = profiles.get(profile_id, store)
    known = hostkeys.known_keys(p.host, p.port)
    try:
        scanned = hostkeys.scan(p.host, p.port)
    except NexusError as exc:
        if p.jump_profile_id:
            # only reachable through the jump host: OpenSSH asks in the terminal (never for passwords)
            return {"state": "via", "keys": [], "known": bool(known), "detail": str(exc)}
        return {"state": "unreachable", "keys": [], "known": bool(known), "detail": str(exc)}
    blobs = {(k.line.split()[1], k.line.split()[2]) for k in scanned}
    if known and blobs & known:
        state = "known"
    elif known:
        state = "changed"
    else:
        state = "new"
    return {"state": state, "keys": [k.model_dump() for k in scanned], "known": bool(known)}
