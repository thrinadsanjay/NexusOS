"""``nexus apps`` -- Nexus application registry and lifecycle (Docker Compose)."""

from __future__ import annotations

from pathlib import Path

import typer
from nexus_core import activity, agent_client
from nexus_core.apps import health, lifecycle, registry
from nexus_core.errors import AbortedError, DependencyMissingError, ValidationError

from nexus_cli.core.decorators import handle_errors
from nexus_cli.core.output import confirm, console, print_json, run_agent, table

app = typer.Typer(help="Optional Nexus applications.", no_args_is_help=True)


@app.command("list")
@handle_errors
def list_cmd(json_output: bool = typer.Option(False, "--json")) -> None:
    """Application catalogue with install state."""
    items = lifecycle.catalog(include_replaced=True)
    if json_output:
        print_json([{"app": a.model_dump(), "state": s.model_dump()} for a, s in items])
        return
    table(
        "Nexus applications",
        ["Id", "Name", "Status", "Installed", "Version"],
        [[a.id, a.name, a.status, s.status if s.installed else "no", a.version] for a, s in items],
    )


@app.command("status")
@handle_errors
def status(app_id: str, json_output: bool = typer.Option(False, "--json")) -> None:
    """Status, health, services and URLs of one application."""
    st = lifecycle.status(app_id)
    if json_output:
        print_json(st)
        return
    a = registry.get(app_id)
    console.print(f"[accent]{a.name}[/accent] {a.version} -- {a.status}: {a.status_reason or a.summary}")
    if not st.installed:
        problems = lifecycle.check_dependencies(a)
        console.print("not installed" + ("; blocked by: " + "; ".join(problems) if problems else ""))
        return
    table("Services", ["Service", "State", "Health"], [[s["name"], s["state"], s["health"]] for s in st.services])
    console.print(f"health: {st.health}  urls: {', '.join(st.urls)}")


@app.command("health")
@handle_errors
def health_cmd(
    app_id: str | None = typer.Argument(None, help="Default: every installed application"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """End-to-end health: containers, endpoints, Gateway route and the route through NGINX.

    Exit status 1 if an application is unhealthy (for scripts and monitoring)."""
    ids = [app_id] if app_id else lifecycle.installed_ids()
    reports = [health.report(registry.get(i), lifecycle.status(i)) for i in ids]
    if json_output:
        print_json(reports)
    else:
        for rep in reports:
            console.print(f"[accent]{rep['app']}[/accent]: {rep['overall']} -- {rep['summary']}")
            table(
                "",
                ["Check", "State", "Detail", "ms"],
                [[c["label"], c["state"], c["detail"], c["latency_ms"] or ""] for c in rep["checks"]],
            )
        if not reports:
            console.print("no applications installed")
    if any(r["overall"] == "failed" for r in reports):
        raise typer.Exit(1)


@app.command("components")
@handle_errors
def components_cmd(
    app_id: str,
    enable: str | None = typer.Argument(None, help="the parts to run, comma separated ('' for none); omit to list"),
) -> None:
    """List or change an installed application's optional parts (e.g. Open WebUI in Nexus AI)."""
    a = registry.get(app_id)
    if enable is None:
        on = set(lifecycle.enabled_components(a))
        table(
            "Components", ["Id", "Name", "On"], [[c.id, c.label, "yes" if c.id in on else "no"] for c in a.components]
        )
        return
    st = lifecycle.set_components(app_id, [c.strip() for c in enable.split(",") if c.strip()], on_event=_print_event)
    activity.record("apps.components", f"{app_id}: {enable or 'none'}", "ok")
    console.print(f"[ok]{app_id}[/ok] status={st.status} urls={', '.join(st.urls)}")


@app.command("install")
@handle_errors
def install(
    app_id: str,
    set_value: list[str] = typer.Option([], "--set", help="KEY=VALUE configuration override"),
    yes: bool = typer.Option(False, "--yes", "-y"),
    propose_route: bool = typer.Option(True, help="with --access lan|external: propose the Gateway route"),
    access: str = typer.Option(
        "local", "--access", help="who may reach it: local (127.0.0.1), lan or external (both via the Gateway)"
    ),
    hostname: str = typer.Option("", "--hostname", help="Gateway hostname for lan/external access"),
    model: list[str] = typer.Option([], "--model", "-m", help="model to download after the install (repeatable)"),
    default_models: bool = typer.Option(False, "--default-models", help="download the registry's default models"),
    components: str | None = typer.Option(
        None, "--components", help="optional parts, comma separated (e.g. webui); '' for none. Default: the registry's"
    ),
    no_confinement: bool = typer.Option(
        False, "--no-confinement", help="turn AppArmor/SELinux confinement off for this application (not recommended)"
    ),
) -> None:
    """Install an application (fetches the pinned version, generates secrets, loopback-only ports)."""
    a = registry.get(app_id)
    chosen = None if components is None else [c.strip() for c in components.split(",") if c.strip()]
    route = lifecycle.exposure_route(
        lifecycle.effective(a, chosen), access, hostname
    )  # validated before anything is installed
    console.print(f"{a.name} {a.version}: {a.summary}")
    console.print(f"access: {lifecycle.EXPOSURES[access]}" + (f" at https://{route['hostname']}" if route else ""))
    if a.deployment and a.deployment.source_repo:
        console.print(f"source {a.deployment.source_repo} @ {a.deployment.source_ref}")
    problems, plan = lifecycle.install_plan(a, chosen)
    if problems:
        raise DependencyMissingError(f"cannot install {a.name}", hint="; ".join(problems))
    if a.components:
        on = lifecycle.default_components(a) if chosen is None else chosen
        console.print("components: " + (", ".join(c.label for c in a.components if c.id in on) or "none"))
    for other in lifecycle.replaced_installed(a):
        console.print(f"replaces {registry.get(other).name} (removed; its data volumes are kept)")
    for step in plan.steps:
        console.print(f"first: {step}")
    models = list(model)
    if default_models and a.models:
        models += [c.name for c in a.models.choices if c.default and c.name not in models]
    for name in models:
        console.print(f"then download model: {name}")
    if no_confinement:
        console.print("[warn]AppArmor/SELinux confinement: off for this application[/warn]")
    if not yes and not confirm(f"Install {a.name}?"):
        raise AbortedError("cancelled")
    overrides = dict(v.split("=", 1) for v in set_value)
    st = lifecycle.install(
        app_id,
        overrides,
        on_event=_print_event,
        models=models,
        components=chosen,
        relax_confinement=no_confinement,
    )
    activity.record("apps.install", app_id, "ok")
    console.print(f"[ok]installed[/ok] status={st.status} urls={', '.join(st.urls)}")
    route = lifecycle.set_exposure(app_id, access, hostname)
    if propose_route and route and agent_client.available():
        run_agent("gateway.route.save", {"route": route})
        console.print(
            f"gateway route {route['hostname']} proposed (pending approval: nexus gateway routes approve {app_id})"
        )


def _print_event(event: dict) -> None:
    """Steps and output lines as they happen; download percentages in steps of 10."""
    kind = event.get("type")
    if kind == "step":
        console.print(f"==> {event.get('message', '')}", markup=False, highlight=False)
        _print_event.last = -10  # type: ignore[attr-defined]
    elif kind == "log":
        console.print(event.get("line", ""), markup=False, highlight=False)
    elif kind == "progress":
        percent = int(event.get("percent", -1))
        if percent >= getattr(_print_event, "last", -10) + 10 or percent == 100:
            _print_event.last = percent  # type: ignore[attr-defined]
            console.print(f"   {percent}%  {event.get('message', '')}", markup=False, highlight=False)


@app.command("models")
@handle_errors
def models_cmd(
    app_id: str,
    add: list[str] = typer.Option([], "--add", help="model to download (repeatable)"),
    remove: list[str] = typer.Option([], "--remove", help="model to delete (repeatable)"),
    yes: bool = typer.Option(False, "--yes", "-y"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """List the models of an AI application (Ollama), or download/delete some."""
    a = registry.get(app_id)
    if not a.models:
        raise DependencyMissingError(f"{a.name} has no models")
    if add or remove:
        for name in remove:
            console.print(f"delete: {name}")
        for name in add:
            console.print(f"download: {name}")
        if not yes and not confirm("Change these models?"):
            raise AbortedError("cancelled")
        lifecycle.set_models(app_id, list(add), list(remove), on_event=_print_event)
        activity.record("apps.models", app_id, "ok")
    have = lifecycle.installed_models(app_id)
    if json_output:
        print_json({"installed": have, "choices": [c.model_dump() for c in a.models.choices]})
        return
    names = {c.name for c in a.models.choices} | {f"{c.name}:latest" for c in a.models.choices}
    got = set(have)
    rows = [[c.name, c.label, c.size, "yes" if {c.name, f"{c.name}:latest"} & got else ""] for c in a.models.choices]
    rows += [[n, "", "", "yes"] for n in have if n not in names]
    table(f"{a.name} models", ["Model", "Name", "Size", "Downloaded"], rows)


def _verb(app_id: str, verb: str) -> None:
    lifecycle.action(app_id, verb)
    activity.record(f"apps.{verb}", app_id, "ok")
    console.print(f"[ok]{app_id}: {verb}[/ok]")


@app.command("start")
@handle_errors
def start(app_id: str) -> None:
    """Start an installed application."""
    _verb(app_id, "start")


@app.command("stop")
@handle_errors
def stop(app_id: str) -> None:
    """Stop an installed application."""
    _verb(app_id, "stop")


@app.command("restart")
@handle_errors
def restart(app_id: str) -> None:
    """Restart an installed application."""
    _verb(app_id, "restart")


@app.command("logs")
@handle_errors
def logs(app_id: str, tail: int = 200) -> None:
    """Application logs (secrets redacted)."""
    console.print(lifecycle.logs(app_id, tail), markup=False, highlight=False)


@app.command("config")
@handle_errors
def config_cmd(
    app_id: str,
    set_value: list[str] = typer.Option([], "--set", help="KEY=VALUE (repeatable; KEY= clears an optional value)"),
    reset: list[str] = typer.Option([], "--reset", help="KEY back to its default, or a newly generated secret"),
    yes: bool = typer.Option(False, "--yes", "-y"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show or change an application's settings (its .env); changes recreate the containers."""
    if not set_value and not reset:
        rows = lifecycle.settings(app_id)
        if json_output:
            print_json(rows)
            return
        shown = [
            [
                r["key"],
                ("(hidden)" if r["is_set"] else "(empty)") if r["secret"] else (r["value"] or ""),
                r["description"],
            ]
            for r in rows
        ]
        table(f"{app_id} settings", ["Key", "Value", "Description"], shown)
        return
    values = {}
    for item in set_value:
        key, sep, value = item.partition("=")
        if not sep:
            raise typer.BadParameter(f"expected KEY=VALUE, got {item!r}")
        values[key.strip()] = value
    keys = sorted(set(values) | set(reset))
    if not yes and not confirm(f"Change {', '.join(keys)} of {app_id} and recreate its containers?"):
        raise AbortedError("cancelled")
    st = lifecycle.configure(app_id, values, reset)
    activity.record("apps.configure", f"{app_id}: {', '.join(keys)}", "ok")
    console.print(f"[ok]{app_id}: settings saved[/ok] ({st.status})")


@app.command("confinement")
@handle_errors
def confinement_cmd(
    app_id: str,
    state: str = typer.Argument("", help="on or off; empty shows the current state"),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Show, or turn off/on, AppArmor/SELinux confinement for an installed application."""
    info = lifecycle.confinement_state(app_id)
    if not state:
        console.print(("off" if info["relaxed"] else "on") + f"  ({info['text']})")
        return
    if state not in ("on", "off"):
        raise ValidationError("state must be on or off")
    if state == "off" and not yes and not confirm(f"Turn AppArmor/SELinux off for {app_id} and recreate it?"):
        raise AbortedError("cancelled")
    st = lifecycle.set_confinement(app_id, state == "off", on_event=_print_event)
    activity.record("apps.confinement", f"{app_id} {state}", "ok")
    console.print(f"[ok]confinement {state}[/ok] ({st.status})")


@app.command("update")
@handle_errors
def update(app_id: str) -> None:
    """Re-deploy at the version pinned in the registry."""
    st = lifecycle.update(app_id)
    console.print(f"[ok]updated[/ok] {st.version} ({st.status})")


@app.command("uninstall")
@handle_errors
def uninstall(
    app_id: str, delete_data: bool = typer.Option(False, "--delete-data", help="Also delete volumes and config.")
) -> None:
    """Uninstall an application (data kept unless --delete-data)."""
    if not confirm(f"Uninstall {app_id}{' AND DELETE ITS DATA' if delete_data else ''}?"):
        raise AbortedError("cancelled")
    lifecycle.uninstall(app_id, delete_data)
    activity.record("apps.uninstall", app_id, "ok")


@app.command("backup")
@handle_errors
def backup(app_id: str, destination: Path | None = typer.Option(None, help="Default: ~/NexusOS-Backups")) -> None:
    """Back up configuration and data volumes to a tar.gz (mode 600)."""
    path = lifecycle.backup(app_id, destination or Path.home() / "NexusOS-Backups")
    console.print(f"[ok]backup written:[/ok] {path}")


@app.command("restore")
@handle_errors
def restore(app_id: str, archive: Path) -> None:
    """Restore from a backup (overwrites data)."""
    if not confirm(f"Restore {app_id} from {archive}? Current data is overwritten."):
        raise AbortedError("cancelled")
    lifecycle.restore(app_id, archive, confirmed=True)
