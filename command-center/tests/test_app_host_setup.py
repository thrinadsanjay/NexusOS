"""Install prepares the host: missing packages, xrdp on loopback, rootless Docker host loopback."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml
from nexus_agent import ops
from nexus_core import compose, runner
from nexus_core.apps import host_setup, lifecycle, registry
from nexus_core.errors import NexusError, ValidationError
from nexus_core.runner import CommandResult

XRDP_INI = """[Globals]
; ports to listen on
;   port=tcp://.:3389                           127.0.0.1:3389
port=3389
tcp_nodelay=true

[Xorg]
name=Xorg
port=-1
"""


def _result(stdout: str = "", ok: bool = True) -> CommandResult:
    return CommandResult(args=(), returncode=0 if ok else 1, stdout=stdout, stderr="")


# ------------------------------------------------------------------ admin operation
def test_xrdp_loopback_config_changes_only_the_globals_port():
    new = ops.xrdp_loopback_config(XRDP_INI)
    assert "port=tcp://.:3389\n" in new and "\nport=3389\n" not in new
    assert ";   port=tcp://.:3389                           127.0.0.1:3389" in new  # comment untouched
    assert "[Xorg]\nname=Xorg\nport=-1\n" in new  # session sections keep their port=-1
    assert ops.xrdp_loopback_config(new) == new  # idempotent
    assert "port=tcp://.:3389" in ops.xrdp_loopback_config("[Globals]\nfork=true\n[Xorg]\n")  # no port= line
    with pytest.raises(ValidationError):
        ops.xrdp_loopback_config("[Xorg]\nport=-1\n")


def test_xrdp_loopback_operation(monkeypatch, tmp_path):
    ini = tmp_path / "xrdp.ini"
    ini.write_text(XRDP_INI)
    monkeypatch.setattr(ops, "XRDP_INI", ini)
    startwm = tmp_path / "startwm.sh"
    startwm.write_text("#!/bin/sh\nexec /bin/sh /etc/X11/Xsession\n")
    monkeypatch.setattr(ops, "XRDP_STARTWM", startwm)
    calls = []
    monkeypatch.setattr(ops.runner, "run", lambda cmd, timeout=0: calls.append(cmd) or _result())
    monkeypatch.setattr(ops.services, "is_active", lambda unit: "active")
    events = []
    ctx = ops.Context(emit=events.append, cancelled=None, uid=1000)
    result = ops.REGISTRY["xrdp.loopback"].handler(ops.NoParams(), ctx)
    assert result == {"port": "tcp://.:3389", "session": "plasma-x11", "changed": True, "state": "active"}
    assert host_setup.xrdp_port(ini) == "tcp://.:3389"
    assert (tmp_path / "xrdp.ini.nexusos-orig").read_text() == XRDP_INI
    # sessions start Plasma (X11); the original startwm.sh is kept and used as the fallback
    assert host_setup.xrdp_starts_plasma(startwm) and startwm.stat().st_mode & 0o777 == 0o755
    assert "exec /usr/bin/startplasma-x11" in startwm.read_text()
    assert (tmp_path / "startwm.sh.nexusos-orig").read_text().endswith("Xsession\n")
    again = ops.REGISTRY["xrdp.loopback"].handler(ops.NoParams(), ctx)
    assert again["changed"] is False  # idempotent; the first backup is never overwritten
    assert (tmp_path / "startwm.sh.nexusos-orig").read_text().endswith("Xsession\n")
    assert calls[:2] == [["systemctl", "enable", "xrdp.service"], ["systemctl", "restart", "xrdp.service"]]
    assert ops.REGISTRY["xrdp.loopback"].action == ops.ACTION_SYSTEM


# ------------------------------------------------------------------ plan
@pytest.fixture
def cloud_desktop():
    return registry.get("cloud-desktop")


def _fake_host(
    monkeypatch, tmp_path, *, installed, port, rootless, host_loopback, listening=False, net="slirp4netns", plasma=True
):
    startwm = tmp_path / "startwm.sh"
    startwm.write_text(ops.XRDP_STARTWM_PLASMA if plasma else "#!/bin/sh\nexec /bin/sh /etc/X11/Xsession\n")
    monkeypatch.setenv("NEXUSOS_XRDP_STARTWM", str(startwm))
    ini = tmp_path / "xrdp.ini"
    if port is not None:
        ini.write_text(XRDP_INI.replace("port=3389", f"port={port}"))
    monkeypatch.setenv("NEXUSOS_XRDP_INI", str(ini))

    def run(cmd, timeout=0, env=None):
        if cmd[0] == "dpkg-query":
            return _result("".join(f"{n} ii \n" for n in cmd[4:] if n in installed))
        if cmd[:3] == ["systemctl", "--user", "show"]:
            env_line = host_setup.HOST_LOOPBACK_ENV if host_loopback else ""
            return _result(f"Environment=DOCKERD_ROOTLESS_ROOTLESSKIT_NET={net} {env_line}\n")
        return _result()

    monkeypatch.setattr(runner, "run", run)
    monkeypatch.setattr(host_setup, "rootless_docker", lambda: rootless)
    monkeypatch.setattr(host_setup, "_port_listening", lambda port: listening)


def test_plan_on_a_fresh_rootless_machine(cloud_desktop, monkeypatch, tmp_path):
    _fake_host(monkeypatch, tmp_path, installed={"docker.io", "git"}, port=None, rootless=True, host_loopback=False)
    p = host_setup.plan(cloud_desktop)
    # Docker packages are never installed from here, the session packages are
    assert p.packages == ["xrdp", "xorgxrdp", "plasma-session-x11", "kwin-x11"]
    assert p.xrdp_loopback and p.docker_host_loopback and p.rdp_host == "10.0.2.2"
    assert not p.blockers and len(p.steps) == 3
    assert "127.0.0.1:3389 only" in p.steps[1] and "restart" in p.steps[2]


def test_plan_when_everything_is_ready(cloud_desktop, monkeypatch, tmp_path):
    names = set(cloud_desktop.dependencies.host_packages)
    _fake_host(
        monkeypatch, tmp_path, installed=names, port="tcp://.:3389", rootless=True, host_loopback=True, listening=True
    )
    p = host_setup.plan(cloud_desktop)
    assert not p.needed and p.steps == [] and p.rdp_host == "10.0.2.2"


def test_plan_with_system_docker_is_blocked(cloud_desktop, monkeypatch, tmp_path):
    # xrdp on the network would be the only way for the system Docker: not done, explained
    _fake_host(monkeypatch, tmp_path, installed=set(), port=None, rootless=False, host_loopback=False)
    p = host_setup.plan(cloud_desktop)
    assert len(p.blockers) == 1 and "needs rootless Docker" in p.blockers[0]
    assert "rootless-docker.md" in p.blockers[0]


def test_port_3389_is_not_a_blocker_when_install_sets_up_xrdp(cloud_desktop, monkeypatch):
    monkeypatch.setattr(lifecycle, "_port_listening", lambda port: False)
    monkeypatch.setattr(runner, "which", lambda p: "/usr/bin/" + p)
    monkeypatch.setattr(runner, "run", lambda *a, **k: _result())
    assert not any("3389" in p for p in lifecycle.check_dependencies(cloud_desktop))


def test_plan_switches_pasta_to_slirp4netns(cloud_desktop, monkeypatch, tmp_path):
    # pasta's implicit port driver opens "127.0.0.1:PORT" on every interface
    names = set(cloud_desktop.dependencies.host_packages)
    _fake_host(
        monkeypatch,
        tmp_path,
        installed=names,
        port="tcp://.:3389",
        rootless=True,
        host_loopback=True,
        listening=True,
        net="pasta",
    )
    p = host_setup.plan(cloud_desktop)
    assert p.needed and p.docker_port_isolation and not p.docker_host_loopback
    assert len(p.steps) == 1 and "slirp4netns" in p.steps[0] and "whole network" in p.steps[0]


def test_rootless_environment_last_assignment_wins(monkeypatch):
    out = "Environment=A=1 DOCKERD_ROOTLESS_ROOTLESSKIT_NET=pasta DOCKERD_ROOTLESS_ROOTLESSKIT_NET=slirp4netns\n"
    monkeypatch.setattr(runner, "run", lambda *a, **k: _result(out))
    env = host_setup.rootless_environment()
    assert env["A"] == "1" and not host_setup.ports_leak_to_network(env)


def test_configure_rootless_writes_user_dropins(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    calls = []
    monkeypatch.setattr(runner, "run", lambda cmd, timeout=0, env=None: calls.append(cmd) or _result())
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    (tmp_path / "docker.sock").touch()
    host_setup._configure_rootless(host_loopback=True, port_isolation=True, timeout=5)
    d = tmp_path / "systemd/user/docker.service.d"
    assert (
        f"[Service]\nEnvironment={host_setup.HOST_LOOPBACK_ENV}\n" in (d / host_setup.HOST_LOOPBACK_DROPIN).read_text()
    )
    network = (d / host_setup.NETWORK_DROPIN).read_text()
    assert "NET=slirp4netns\n" in network and "PORT_DRIVER=builtin\n" in network
    # a user's own network.conf (the old guide: pasta) sorts first, so ours wins
    assert sorted(["network.conf", host_setup.NETWORK_DROPIN])[-1] == host_setup.NETWORK_DROPIN
    assert calls == [
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "restart", "docker.service"],
        ["docker", "info"],
    ]


# ------------------------------------------------------------------ install
@pytest.fixture
def released_registry(tmp_path):
    """The real registry with Cloud Desktop pointing at an (imaginary) image release."""
    root = tmp_path / "registry-copy"
    shutil.copytree(registry.registry_dir(), root)
    path = root / "registry" / "cloud-desktop.yaml"
    data = yaml.safe_load(path.read_text())
    data["status"] = "experimental"
    data["deployment"].update(
        source_repo="https://github.com/thrinadsanjay/CloudDesk", source_ref="a" * 40, upstream_compose="compose.yml"
    )
    path.write_text(yaml.safe_dump(data))
    return root


def _fake_release(app, d):
    (Path(d) / "release").mkdir(parents=True)
    (Path(d) / "release" / "compose.yml").write_text("services: {}\n")


def test_install_prepares_the_host_then_deploys(monkeypatch, tmp_path, released_registry):
    order = []
    plan = host_setup.HostPlan(packages=["xrdp"], xrdp_loopback=True, rdp_host="10.0.2.2", steps=["x"])
    monkeypatch.setattr(lifecycle, "install_plan", lambda app, components=None: ([], plan))
    monkeypatch.setattr(host_setup, "apply", lambda p, on_event=None: order.append("host"))
    monkeypatch.setattr(lifecycle, "_wait_listening", lambda port, seconds=20.0: order.append(f"port {port}") or True)
    monkeypatch.setattr(lifecycle, "_fetch_release", _fake_release)
    monkeypatch.setattr(lifecycle, "_check_release", lambda *a: None)
    monkeypatch.setattr(compose, "validate", lambda *a, **k: (True, ""))
    monkeypatch.setattr(compose, "resolved", lambda *a, **k: {"services": {}})
    monkeypatch.setattr(compose, "run_action", lambda *a, **k: order.append("compose up"))
    lifecycle.install("cloud-desktop", root=released_registry)
    assert order == ["host", "port 3389", "compose up"]
    env = (lifecycle.app_dir("cloud-desktop") / ".env").read_text()
    assert "RDP_HOST=10.0.2.2" in env


def test_docker_commands_use_the_rootless_daemon(monkeypatch, tmp_path):
    # compose (install/start of applications) must reach the same daemon as the Containers page
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert "DOCKER_HOST" not in runner.safe_env()
    (tmp_path / "docker.sock").touch()
    assert runner.safe_env()["DOCKER_HOST"] == f"unix://{tmp_path}/docker.sock"
    monkeypatch.setenv("DOCKER_HOST", "unix:///custom.sock")
    assert runner.safe_env()["DOCKER_HOST"] == "unix:///custom.sock"


def test_stream_passes_lines_live_and_reports_failures():
    seen = []
    ok = runner.stream(["sh", "-c", "echo one; echo two >&2; echo three"], seen.append, timeout=10)
    assert ok.ok and seen == ["one", "two", "three"]
    bad = runner.stream(["sh", "-c", "echo building; echo 'boom' >&2; exit 3"], lambda line: None, timeout=10)
    assert not bad.ok and bad.returncode == 3 and bad.stderr.splitlines()[-1] == "boom"
    slow = runner.stream(["sh", "-c", "echo start; sleep 5"], lambda line: None, timeout=0.5)
    assert slow.timed_out and not slow.ok


def test_install_reports_its_steps(monkeypatch, released_registry):
    events = []
    plan = host_setup.HostPlan()
    monkeypatch.setattr(lifecycle, "install_plan", lambda app, components=None: ([], plan))
    monkeypatch.setattr(lifecycle, "_wait_listening", lambda port, seconds=20.0: True)
    monkeypatch.setattr(lifecycle, "_fetch_release", _fake_release)
    monkeypatch.setattr(lifecycle, "_check_release", lambda *a: None)
    monkeypatch.setattr(compose, "validate", lambda *a, **k: (True, ""))
    monkeypatch.setattr(compose, "resolved", lambda *a, **k: {"services": {}})

    def up(*a, on_line=None, **k):
        on_line("#5 [web 3/7] RUN npm ci")

    monkeypatch.setattr(compose, "run_action", up)
    lifecycle.install("cloud-desktop", root=released_registry, on_event=events.append)
    steps = [e["message"] for e in events if e["type"] == "step"]
    assert steps[0] == "checking requirements" and steps[-1] == "done"
    assert "downloading and starting the containers" in steps
    assert any(s.startswith("downloading the release files") for s in steps)
    assert {"type": "log", "line": "#5 [web 3/7] RUN npm ci"} in events


# ------------------------------------------------------------------ loopback-only ports
def _ss(lines):
    return _result("".join(f"LISTEN 0 4096 {a} 0.0.0.0:*\n" for a in lines))


@pytest.mark.parametrize(
    ("listeners", "exposed"),
    [
        (["127.0.0.1:8088"], False),
        (["[::1]:8088", "127.0.0.1:8088"], False),
        ([], False),
        (["0.0.0.0:8088"], True),
        (["*:8088"], True),
        (["[::]:8088"], True),
        (["192.168.1.20:8088"], True),
    ],
)
def test_ports_beyond_loopback_stop_the_app(monkeypatch, tmp_path, listeners, exposed):
    app = registry.get("ansible-ui")
    calls = []
    monkeypatch.setattr(runner, "which", lambda p: "/usr/bin/" + p)
    monkeypatch.setattr(runner, "run", lambda cmd, timeout=0, env=None: _ss(listeners))
    monkeypatch.setattr(compose, "run_action", lambda project, files, action, env, on_line=None: calls.append(action))
    if exposed:
        with pytest.raises(NexusError, match="whole network"):
            lifecycle._ensure_loopback_only(app, [], tmp_path / ".env", seconds=0)
        assert calls == ["stop"]
    else:
        lifecycle._ensure_loopback_only(app, [], tmp_path / ".env", seconds=0)
        assert calls == []


def test_plan_sets_up_the_plasma_session_when_missing(cloud_desktop, monkeypatch, tmp_path):
    _fake_host(
        monkeypatch, tmp_path, installed=cloud_desktop.dependencies.host_packages, port="tcp://.:3389", rootless=True, host_loopback=True,
        listening=True, plasma=False,
    )  # fmt: skip
    p = host_setup.plan(cloud_desktop)
    assert p.xrdp_loopback and any("KDE Plasma (X11)" in s for s in p.steps)


def test_plasma_startwm_script_is_valid_shell(tmp_path):
    import subprocess

    script = tmp_path / "startwm.sh"
    script.write_text(ops.XRDP_STARTWM_PLASMA)
    assert subprocess.run(["sh", "-n", str(script)], check=False).returncode == 0
    assert ops.XRDP_STARTWM_PLASMA.startswith("#!/bin/sh\n" + host_setup.XRDP_PLASMA_MARKER)


def test_update_applies_the_plasma_session(monkeypatch):
    from nexus_core.apps import lifecycle

    applied = []
    monkeypatch.setattr(host_setup, "xrdp_starts_plasma", lambda: False)
    monkeypatch.setattr(host_setup, "apply", lambda plan, emit: applied.append(plan.xrdp_loopback))

    class Stop(Exception):
        pass

    def stop(*a, **k):
        raise Stop

    app = registry.get("cloud-desktop")
    monkeypatch.setattr(lifecycle, "_require_installed", lambda app_id, root: app)
    monkeypatch.setattr(lifecycle, "_deployment", lambda a: None)
    monkeypatch.setattr(lifecycle, "port_conflicts", lambda a, root: [])
    monkeypatch.setattr(lifecycle, "files_dir", stop)
    with pytest.raises(Stop):
        lifecycle._update("cloud-desktop", None, lambda e: None)
    assert applied == [True]
