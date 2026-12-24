"""Update history from every source, newest first, with how to undo each change where that is
possible: Flatpak (the previous commit), Snap (snapd's revert), and the system snapshot taken
before a large APT upgrade (restoring it is done in the snapshot tool, never automatically).

Nexus Updates keeps its own log (~/.local/share/nexus-updates/history.json) for what APT, snapd
and fwupd do not record: the snapshot taken before an upgrade and the Flatpak commit replaced."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path

log = logging.getLogger("nexus-updates")
MAX_LOG = 300
COMMIT_RE = re.compile(r"^[0-9a-f]{64}$")


def log_path() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nexus-updates" / "history.json"


def read_log() -> list[dict]:
    try:
        data = json.loads(log_path().read_text())
    except (OSError, ValueError):
        return []
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []


def record(entry: dict) -> dict:
    """Append to Nexus Updates' own log (never secrets: titles, versions, commits, snapshot names)."""
    entry = {"time": time.time(), **entry}
    entries = [*read_log(), entry][-MAX_LOG:]
    p = log_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, indent=1))
    tmp.replace(p)
    return entry


# ------------------------------------------------------------------ sources
def _apt_time(text: str) -> float:
    try:
        return datetime.strptime(" ".join(text.split()), "%Y-%m-%d %H:%M:%S").timestamp()
    except ValueError:
        return 0.0


def apt_entries(entries: list) -> list[dict]:
    """nexus_core.packages.history() → rows."""
    out = []
    for e in entries:
        changed = len(e.upgrade) + len(e.install)
        removed = len(e.remove) + len(e.purge)
        if not changed and not removed:
            continue
        auto = "unattended-upgrade" in (e.command or "")
        if changed == 1 and not removed:
            name = (e.upgrade or e.install)[0]
            title = ("Security: " if auto else "") + name
        else:
            parts = [f"{changed} package{'s' if changed != 1 else ''}"] if changed else []
            if removed:
                parts.append(f"{removed} removed")
            title = ("Automatic updates · " if auto else "System upgrade · ") + ", ".join(parts)
        who = "Automatic · unattended-upgrades" if auto else (e.requested_by or "").split(" (")[0] or "root"
        out.append(
            {
                "kind": "apt",
                "time": _apt_time(e.start),
                "title": title,
                "detail": f"{who} · APT",
                "status": "failed" if e.error else "ok",
                "error": e.error or "",
                "undo": {},
            }
        )
    return out


def snap_entries(changes: list[dict]) -> list[dict]:
    """snapd /v2/changes?select=all → refresh rows (Revert while snapd keeps the old revision)."""
    out = []
    for ch in changes:
        if ch.get("kind") not in ("refresh-snap", "auto-refresh"):
            continue
        names = (ch.get("data") or {}).get("snap-names") or []
        try:
            t = datetime.fromisoformat(str(ch.get("spawn-time", ""))[:19]).timestamp()
        except ValueError:
            t = 0.0
        ok = ch.get("status") == "Done"
        out.append(
            {
                "kind": "snap",
                "time": t,
                "title": "Snap: " + (", ".join(names) or ch.get("summary", "refresh")),
                "detail": ("Automatic · " if ch.get("kind") == "auto-refresh" else "") + "Snap",
                "status": "ok" if ok else ("failed" if ch.get("status") in ("Error", "Undone") else "running"),
                "error": ch.get("err", ""),
                "undo": {"type": "snap-revert", "names": names, "label": "Revert"} if ok and len(names) == 1 else {},
            }
        )
    return out


def fwupd_entries(data: dict) -> list[dict]:
    out = []
    for dev in data.get("Devices") or []:
        rel = (dev.get("Releases") or [{}])[0]
        state = int(dev.get("UpdateState") or 0)
        if state == 0:
            continue
        out.append(
            {
                "kind": "fwupd",
                "time": float(dev.get("Modified") or dev.get("Created") or 0),
                "title": f"Firmware: {dev.get('Name', 'device')} {rel.get('Version', '')}".strip(),
                "detail": "fwupd" + (" · " + str(dev.get("UpdateError")) if dev.get("UpdateError") else ""),
                "status": {2: "ok", 3: "failed", 4: "restart", 1: "pending"}.get(state, "ok"),
                "error": str(dev.get("UpdateError") or ""),
                "undo": {},
            }
        )
    return out


def log_entries(log: list[dict]) -> list[dict]:
    """Nexus Updates' own records: Flatpak updates (with the commit to go back to), Nexus
    Applications, and the snapshot taken before an APT upgrade."""
    out = []
    for e in log:
        kind = e.get("kind")
        undo: dict = {}
        if kind == "flatpak" and e.get("ok") and COMMIT_RE.match(str(e.get("previous_commit", ""))):
            undo = {
                "type": "flatpak-rollback",
                "ref": e.get("ref", ""),
                "commit": e["previous_commit"],
                "label": "Roll back",
            }
        elif kind == "snapshot" and e.get("ok"):
            undo = {"type": "snapshot", "label": "Restore snapshot", "name": e.get("name", "")}
        elif kind not in ("flatpak", "nexus", "snapshot", "rollback"):
            continue
        out.append(
            {
                "kind": kind,
                "time": float(e.get("time", 0)),
                "title": str(e.get("title", "")),
                "detail": str(e.get("detail", "")),
                "status": "ok" if e.get("ok") else "failed",
                "error": str(e.get("error", ""))[:300],
                "undo": undo,
            }
        )
    return out


def day_label(t: float, now: float | None = None) -> str:
    if not t:
        return "Earlier"
    d = datetime.fromtimestamp(t).date()
    today = datetime.fromtimestamp(now if now is not None else time.time()).date()
    if d == today:
        return "Today"
    if (today - d).days == 1:
        return "Yesterday"
    return d.strftime("%-d %B") if d.year == today.year else d.strftime("%-d %B %Y")


def merge(*groups: list[dict], now: float | None = None, limit: int = 120) -> list[dict]:
    rows = sorted((r for g in groups for r in g), key=lambda r: r["time"], reverse=True)[:limit]
    for i, r in enumerate(rows):
        r["key"] = f"h{i}"
        r["day"] = day_label(r["time"], now)
        r["clock"] = datetime.fromtimestamp(r["time"]).strftime("%H:%M") if r["time"] else ""
    return rows


def collect(enabled: dict) -> list[dict]:
    """Every source's history (sources that are missing are skipped)."""
    from nexus_updates import sources

    groups: list[list[dict]] = [log_entries(read_log())]
    try:
        from nexus_core import packages

        groups.append(apt_entries(packages.history(limit=60)))
    except Exception as exc:  # APT history unreadable: the rest still shows
        log.info("APT history unavailable: %s", exc)
    if enabled.get("snap", True):
        try:
            from nexus_software import snap

            if snap.available():
                groups.append(snap_entries(snap.request("GET", "/v2/changes?select=all").get("result") or []))
        except Exception as exc:
            log.info("snap history unavailable: %s", exc)
    if enabled.get("firmware", True):
        result = sources._run(["fwupdmgr", "get-history", "--json"], timeout=30)
        if result and result.stdout.strip().startswith("{"):
            with contextlib.suppress(ValueError):
                groups.append(fwupd_entries(json.loads(result.stdout)))
    return merge(*groups)
