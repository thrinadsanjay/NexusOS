"""NexusApps overview: counts, what needs attention, installed applications with their
resources and address, and what can be installed. Read-only."""

from __future__ import annotations

import json
import re
from collections.abc import Callable

from nexus_core import runner
from nexus_core.apps import lifecycle
from nexus_core.apps.registry import AppDefinition

UNITS = {
    "b": 1,
    "kb": 1e3,
    "mb": 1e6,
    "gb": 1e9,
    "tb": 1e12,
    "kib": 1024,
    "mib": 1024**2,
    "gib": 1024**3,
    "tib": 1024**4,
}


def _bytes(text: str) -> float:
    m = re.match(r"\s*([\d.]+)\s*([a-zA-Z]*)", text or "")
    if not m:
        return 0.0
    return float(m.group(1)) * UNITS.get(m.group(2).lower() or "b", 1)


def container_stats() -> dict[str, dict]:
    """{container name: {cpu (percent), memory (bytes)}} of the running containers (one sample)."""
    result = runner.run(["docker", "stats", "--no-stream", "--format", "{{json .}}"], timeout=20)
    out: dict[str, dict] = {}
    if not result.ok:
        return out
    for line in result.stdout.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        try:
            cpu = float(str(row.get("CPUPerc", "0")).rstrip("%") or 0)
        except ValueError:
            cpu = 0.0
        out[row.get("Name", "")] = {"cpu": cpu, "memory": _bytes(str(row.get("MemUsage", "")).split("/")[0])}
    return out


def memory_total() -> float:
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return float(line.split()[1]) * 1024
    except OSError:
        pass
    return 0.0


def _address(app: AppDefinition, access: dict) -> dict:
    mode = access.get("mode", "local")
    if mode != "local" and access.get("hostname"):
        scheme = "http" if mode == "lan" and access.get("https") is False else "https"
        return {"text": f"{scheme}://{access['hostname']}", "scope": "network" if mode == "lan" else "internet"}
    port = app.gateway.backend_port if app.gateway else (app.ports[0].host_port if app.ports else None)
    return {"text": f"127.0.0.1:{port}" if port else "", "scope": "local"}


def _attention(app: AppDefinition, state, health: dict | None) -> dict | None:
    """The one thing to fix for an application, with the action that fixes it."""
    running = state.status == "running"
    exited = [s for s in state.services if s.get("state") == "exited" and s.get("exit_code")]
    if not running and (exited or (state.last_op and state.last_op.get("result") == "failed")):
        who = f"{exited[0]['name']} " if exited and len(state.services) > 1 else ""
        detail = (
            f"{who}stopped (exit code {exited[0]['exit_code']})"
            if exited
            else f"{state.last_op['verb']} failed: {state.last_op.get('message', '')}"
        )
        return {"app": app.id, "name": app.name, "text": detail, "action": "start"}
    if state.status in ("partial", "unhealthy", "restarting"):
        return {"app": app.id, "name": app.name, "text": f"containers {state.status}", "action": "open"}
    if health and health.get("overall") in ("warning", "failed"):
        gateway = any(
            c.get("id") in ("route", "nginx", "certificate", "proxy") and c.get("state") != "ok"
            for c in health.get("checks", [])
        )
        return {
            "app": app.id,
            "name": app.name,
            "text": health.get("summary", ""),
            "action": "gateway" if gateway else "open",
            "severity": health["overall"],
        }
    return None


def summary(
    pairs: list[tuple[AppDefinition, lifecycle.AppState]],
    health: dict[str, dict],
    stats: dict[str, dict] | None = None,
    exposure: Callable[[str], dict] | None = None,
    total_memory: float | None = None,
) -> dict:
    stats = stats if stats is not None else {}
    exposure = exposure or lifecycle.exposure
    installed, available, attention = [], [], []
    for app, state in pairs:
        if not state.installed:
            if app.installable:
                available.append(
                    {
                        "id": app.id,
                        "name": app.name,
                        "category": app.category,
                        "summary": app.summary,
                        "memory": app.resources.get("memory", ""),
                        "experimental": app.status == "experimental",
                    }
                )
            continue
        names = [s.get("container", "") for s in state.services]
        used = [stats[n] for n in names if n in stats]
        h = health.get(app.id)
        item = _attention(app, state, h)
        if item:
            attention.append({"severity": "warning", **item})
        installed.append(
            {
                "id": app.id,
                "name": app.name,
                "category": app.category,
                "status": state.status,
                "health": (h or {}).get("overall", ""),
                "cpu": round(sum(u["cpu"] for u in used), 1) if used else None,
                "memory": sum(u["memory"] for u in used) if used else None,
                "address": _address(app, exposure(app.id)),
                "version": state.version or "",
                "update": bool(state.version and state.version != app.version),
                "latest": app.version,
            }
        )
    mem = sum(i["memory"] or 0 for i in installed)
    total = memory_total() if total_memory is None else total_memory
    return {
        "counts": {
            "installed": len(installed),
            "total": len(installed) + len(available),
            "running": sum(1 for i in installed if i["status"] == "running"),
            "attention": len(attention),
            "published": sum(1 for i in installed if i["address"]["scope"] != "local"),
        },
        "memory": {"used": mem, "total": total},
        "attention": attention,
        "installed": installed,
        "available": available,
    }
