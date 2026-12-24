"""Snap through the snapd REST API (/run/snapd.socket).

snapd authorizes changes itself (polkit, ``X-Allow-Interaction``), so Nexus Software never
runs anything as root for snaps. Only read queries and install/remove of a validated name.
"""

from __future__ import annotations

import http.client
import json
import re
import socket
import time
import urllib.parse
from pathlib import Path
from typing import Any

SOCKET = Path("/run/snapd.socket")
NAME_RE = re.compile(r"^[a-z0-9](?:-?[a-z0-9])*$")


class SnapError(Exception):
    pass


class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: Path, timeout: float = 30) -> None:
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(str(self._path))
        self.sock = sock


def check_name(name: str) -> str:
    if not NAME_RE.match(name) or len(name) > 40:
        raise SnapError(f"invalid snap name: {name!r}")
    return name


def available(sock: Path | None = None) -> bool:
    return (sock or SOCKET).exists()


def request(
    method: str, path: str, body: dict | None = None, sock: Path | None = None, interactive: bool = False
) -> Any:
    conn = _UnixConnection(sock or SOCKET)
    headers = {"Content-Type": "application/json"}
    if interactive:
        headers["X-Allow-Interaction"] = "true"  # snapd may ask polkit for the user's password
    try:
        conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
        resp = conn.getresponse()
        data = json.loads(resp.read() or b"{}")
    except (OSError, ValueError) as exc:
        raise SnapError(f"snapd is not reachable: {exc}") from exc
    finally:
        conn.close()
    if data.get("type") == "error":
        raise SnapError((data.get("result") or {}).get("message", "snapd error"))
    return data


def _summary(item: dict) -> dict:
    channels = item.get("channels") or {}
    stable = channels.get("latest/stable") or {}
    return {
        "name": item.get("name", ""),
        "title": item.get("title") or item.get("name", ""),
        "summary": item.get("summary", ""),
        "version": stable.get("version") or item.get("version", ""),
        "size": stable.get("size") or item.get("download-size") or item.get("installed-size") or 0,
        "confinement": stable.get("confinement") or item.get("confinement", "strict"),
        "publisher": (item.get("publisher") or {}).get("display-name", ""),
        "verified": (item.get("publisher") or {}).get("validation") in ("verified", "starred"),
    }


def find(query: str, sock: Path | None = None) -> list[dict]:
    q = urllib.parse.quote(query[:80])
    return [_summary(i) for i in request("GET", f"/v2/find?q={q}", sock=sock).get("result") or []]


def info(name: str, sock: Path | None = None) -> dict | None:
    try:
        res = request("GET", f"/v2/find?name={check_name(name)}", sock=sock).get("result") or []
    except SnapError:
        return None
    return _summary(res[0]) if res else None


def installed(sock: Path | None = None) -> list[dict]:
    if not available(sock):
        return []
    return [_summary(i) for i in request("GET", "/v2/snaps", sock=sock).get("result") or []]


def connections(name: str, sock: Path | None = None) -> list[dict[str, str]]:
    """Plugs of *name* and whether each is connected (the Snap permissions view)."""
    data = request("GET", f"/v2/connections?snap={check_name(name)}&select=all", sock=sock).get("result") or {}
    connected = {(c.get("plug") or {}).get("plug") for c in data.get("established") or []}
    return [
        {
            "label": p.get("plug", ""),
            "value": "Allowed" if p.get("plug") in connected else "Not connected",
            "interface": p.get("interface", ""),
        }
        for p in data.get("plugs") or []
        if p.get("snap") == name
    ]


def change(name: str, action: str, purge: bool = False, sock: Path | None = None) -> str:
    """Start install/remove; returns the change id. snapd checks authorization (polkit)."""
    if action not in ("install", "remove", "refresh"):
        raise SnapError(f"unsupported snap action {action}")
    body: dict[str, Any] = {"action": action}
    if action == "remove" and purge:
        body["purge"] = True
    data = request("POST", f"/v2/snaps/{check_name(name)}", body, sock=sock, interactive=True)
    return str(data.get("change", ""))


def wait(
    change_id: str, on_progress=None, cancelled=lambda: False, sock: Path | None = None, poll: float = 0.5
) -> None:
    if not re.fullmatch(r"\d+", change_id):
        raise SnapError("invalid change id")
    while True:
        res = request("GET", f"/v2/changes/{change_id}", sock=sock).get("result") or {}
        tasks = res.get("tasks") or []
        done = sum((t.get("progress") or {}).get("done", 0) for t in tasks)
        total = sum((t.get("progress") or {}).get("total", 0) for t in tasks) or 1
        if on_progress:
            on_progress(res.get("summary", ""), 100.0 * done / total)
        if res.get("ready"):
            if res.get("status") != "Done":
                raise SnapError(res.get("err") or f"snap change {res.get('status')}")
            return
        if cancelled():
            request("POST", f"/v2/changes/{change_id}", {"action": "abort"}, sock=sock)
        time.sleep(poll)
