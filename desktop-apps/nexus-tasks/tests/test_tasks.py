"""Nexus Tasks: grouping, sampling, performance, startup apps, services and sessions (with a
fake busctl), process actions (pkexec faked), app history, the Qt models and the window."""

from __future__ import annotations

import json
import os
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest
from nexus_tasks import backend, history, perf, procs, system

HERE = Path(__file__).resolve().parent
APP_DIR = HERE.parent
sys.path.insert(0, str(HERE))
import fixture  # noqa: E402 — the test helper lives next to this file


@pytest.fixture
def session(tmp_path, monkeypatch):
    env = fixture.build(tmp_path)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("FAKE_BUSCTL_LOG", str(tmp_path / "busctl.log"))
    procs.desktop_apps(refresh=True)
    yield tmp_path
    procs.desktop_apps(refresh=True)


def known(*apps):
    return {a[0]: procs.DesktopApp(a[0], a[1], a[2] if len(a) > 2 else "", tuple(a[3]) if len(a) > 3 else ())
            for a in apps}  # fmt: skip


def proc(pid, ppid=1, name="x", uid=1000, cgroup="", cmdline=None, **kw):
    return procs.Proc(pid=pid, ppid=ppid, name=name, user=f"u{uid}", uid=uid, cmdline=cmdline or [name], exe=f"/usr/bin/{name}",
                      status="sleeping", nice=0, threads=1, started=1000.0 + pid, cgroup=cgroup, **kw)  # fmt: skip


# ------------------------------------------------------------------ grouping
def test_app_ids_from_systemd_units():
    apps = known(("org.kde.konsole", "Terminal"), ("org.gnome.Nautilus", "Files"), ("org.mozilla.firefox", "Firefox"),
                 ("nexus-media", "Nexus Media"))  # fmt: skip
    assert procs.app_id_from_unit("app-org.kde.konsole@3c1b2a.service", apps) == "org.kde.konsole"
    assert procs.app_id_from_unit("app-gnome-org.gnome.Nautilus-4321.scope", apps) == "org.gnome.Nautilus"
    assert procs.app_id_from_unit("app-flatpak-org.mozilla.firefox-98765.scope", apps) == "org.mozilla.firefox"
    assert procs.app_id_from_unit(r"app-nexus\x2dmedia@ab12.service", apps) == "nexus-media"
    assert procs.app_id_from_unit("app-kde-org.kde.konsole@1.service", apps) == "org.kde.konsole"
    assert procs.app_id_from_unit("app-dbus-:1.2-org.kde.kded6@0.service", apps) == ""
    assert procs.app_id_from_unit("plasma-plasmashell.service", apps) == ""
    assert procs.unit_of("/user.slice/user-1000.slice/user@1000.service/app.slice/app-x@1.service") == "app-x@1.service"
    assert procs.unit_of("/") == ""


def test_exec_names_and_command_names():
    assert procs._exec_names("env A=1 konsole --new-tab %U") == ("konsole",)
    assert procs._exec_names("python3 /usr/bin/nexus-files %U") == ("python3", "nexus-files")
    assert procs._exec_names("flatpak run org.x.App") == ("flatpak", "run")
    assert procs.command_names(["/usr/bin/python3.13", "/usr/bin/nexus-files"], "nexus-files") == [
        "python3.13",
        "nexus-files",
    ]
    assert procs.command_names(["/usr/bin/kate", "-n"], "kate") == ["kate"]


def test_classify_apps_background_and_system():
    apps = known(
        ("org.kde.konsole", "Terminal", "utilities-terminal", ["konsole"]),
        ("org.kde.kate", "Nexus Code", "kate", ["kate"]),
    )
    cg = "/user.slice/user-1000.slice/user@1000.service/app.slice/"
    ps = {
        10: proc(10, name="konsole", cgroup=cg + "app-org.kde.konsole@a1.service"),
        11: proc(11, ppid=10, name="bash", cgroup=cg + "app-org.kde.konsole@a1.service"),
        12: proc(12, ppid=11, name="htop", cgroup=cg + "app-org.kde.konsole@a1.service"),
        20: proc(
            20,
            name="kate",
            cmdline=["/usr/bin/kate", "notes.txt"],
            cgroup="/user.slice/user-1000.slice/session-2.scope",
        ),
        21: proc(21, ppid=20, name="kate-helper", cgroup="/user.slice/user-1000.slice/session-2.scope"),
        30: proc(30, name="plasmashell", cgroup=cg + "../session.slice/plasma-plasmashell.service"),
        31: proc(
            31, name="kded6", cgroup="/user.slice/user-1000.slice/user@1000.service/session.slice/plasma-kded6.service"
        ),
        32: proc(
            32,
            name="kded-child",
            ppid=31,
            cgroup="/user.slice/user-1000.slice/user@1000.service/session.slice/plasma-kded6.service",
        ),
        40: proc(40, name="cupsd", uid=0, cgroup="/system.slice/cups.service"),
        41: proc(41, name="agetty", uid=0, cgroup="/system.slice/system-getty.slice/getty@tty1.service"),
        42: proc(
            42,
            name="other-users-kate",
            uid=1001,
            cmdline=["kate"],
            cgroup="/user.slice/user-1001.slice/session-5.scope",
        ),
    }
    procs.classify(ps, 1000, apps)
    assert [ps[p].group for p in (10, 11, 12)] == ["app:org.kde.konsole"] * 3
    assert ps[20].app == "org.kde.kate" and ps[21].app == "org.kde.kate"  # matched by Exec, child inherits
    assert ps[31].group == ps[32].group == "unit:plasma-kded6.service"
    assert ps[30].section == "background"
    assert ps[40].section == ps[42].section == "system" and ps[40].group == "unit:cups.service"
    assert ps[42].app == ""  # another user's process is never one of "my apps"
    assert ps[10].children == [11] and procs.descendants(ps, 10) == [12, 11, 10]

    rows = procs.group_rows(ps, apps, {"app:org.kde.konsole"}, "name")
    kinds = [(r["kind"], r["name"]) for r in rows]
    assert kinds[0] == ("header", "Apps (2)")
    assert kinds[1:5] == [("group", "Nexus Code"), ("group", "Terminal"), ("process", "konsole"), ("process", "bash")]
    terminal = rows[2]
    assert terminal["count"] == 3 and terminal["pids"] == [10, 11, 12] and terminal["icon"] == "utilities-terminal"
    assert rows[3]["iconLabel"] == "Terminal" and rows[3]["depth"] == 1
    assert ("header", "Background processes (2)") in kinds and ("header", "System processes (3)") in kinds

    ps[20].cpu, ps[10].cpu = 40.0, 5.0
    by_cpu = [r["name"] for r in procs.group_rows(ps, apps, set(), "cpu", True) if r["kind"] == "group"]
    assert by_cpu[:2] == ["Nexus Code", "Terminal"]
    found = procs.group_rows(ps, apps, set(), query="htop")
    assert [r["name"] for r in found if r["kind"] == "group"] == ["Terminal"]
    assert [r["name"] for r in procs.group_rows(ps, apps, set(), query="40") if r["kind"] == "group"] == ["cupsd"]


def test_sampler_reads_real_processes(session):
    child = subprocess.Popen(["sleep", "30"])
    try:
        s = procs.Sampler()
        s.sample()
        time.sleep(0.3)
        current = s.sample()
        assert os.getpid() in current and child.pid in current
        assert 2 not in current and all(p.ppid != 2 for p in current.values())
        me = current[os.getpid()]
        assert me.memory > 0 and me.cpu_time > 0 and me.threads >= 1
        procs.classify(current, s.uid)
        assert current[child.pid].app == "org.example.Sleeper"  # Exec=sleep in the fixture's desktop entry
        rows = procs.group_rows(current, procs.desktop_apps(), set())
        assert any(r["name"] == "Sleeper" for r in rows)
    finally:
        child.kill()
        child.wait()


# ------------------------------------------------------------------ performance
def test_disks_gpus_and_nics_from_sysfs(tmp_path):
    block = tmp_path / "block"
    for name, size, rot, model in (("nvme0n1", "1000215216", "0", "Samsung SSD 980"), ("sda", "3907029168", "1", "WDC  WD20"),
                                   ("loop0", "100", "0", ""), ("sdb", "0", "0", "empty reader")):  # fmt: skip
        d = block / name
        (d / "queue").mkdir(parents=True)
        (d / "device").mkdir()
        (d / "size").write_text(size)
        (d / "queue/rotational").write_text(rot)
        (d / "device/model").write_text(model)
        (d / "removable").write_text("0")
    found = perf.disks(block)
    assert sorted(found) == ["nvme0n1", "sda"]
    assert (
        found["nvme0n1"]["type"] == "NVMe SSD" and found["sda"]["type"] == "HDD" and found["sda"]["model"] == "WDC WD20"
    )
    assert found["sda"]["size"] == 3907029168 * 512

    drm = tmp_path / "drm"
    dev = drm / "card0/device"
    (dev / "hwmon/hwmon3").mkdir(parents=True)
    (dev / "uevent").write_text("DRIVER=amdgpu\nPCI_SLOT_NAME=0000:03:00.0\n")
    (dev / "gpu_busy_percent").write_text("37\n")
    (dev / "mem_info_vram_used").write_text("1073741824")
    (dev / "mem_info_vram_total").write_text("8589934592")
    (dev / "hwmon/hwmon3/temp1_input").write_text("54000")
    (drm / "card0-DP-1").mkdir()
    g = perf.gpus(drm, nvidia=False)
    assert len(g) == 1 and g[0]["load"] == 37.0 and g[0]["memTotal"] == 8589934592 and g[0]["temp"] == 54.0
    assert g[0]["driver"] == "amdgpu"

    net = tmp_path / "net"
    (net / "wlp2s0/wireless").mkdir(parents=True)
    (net / "enp3s0").mkdir()
    assert perf.nic_kind("wlp2s0", net) == "Wi-Fi" and perf.nic_kind("enp3s0", net) == "Ethernet"
    assert perf.cpu_model() != ""


def test_perf_sample_shape():
    p = perf.Perf()
    time.sleep(0.2)
    d = p.sample(10, 20)
    assert set(d) == {"cpu", "memory", "disks", "networks", "gpus"}
    assert len(d["cpu"]["history"]) == perf.HISTORY and len(d["cpu"]["cores"]) == p.logical
    assert 0 <= d["cpu"]["usage"] <= 100 and d["cpu"]["processes"] == 10 and d["cpu"]["threads"] == 20
    assert d["memory"]["total"] > d["memory"]["used"] > 0 and len(d["memory"]["history"]) == perf.HISTORY
    for n in d["networks"]:
        assert not n["name"].startswith(("lo", "veth", "docker"))


# ------------------------------------------------------------------ startup apps
def test_startup_apps_toggle_without_touching_system_files(session):
    xdg = session / "etc-xdg/autostart"
    before = {p.name: p.read_text() for p in xdg.iterdir()}
    rows = {r["id"]: r for r in system.startup_apps()}
    assert set(rows) == {"test-notes.desktop", "test-sync.desktop", "test-off.desktop"}  # GNOME-only left out
    assert rows["test-notes.desktop"]["isEnabled"] and not rows["test-notes.desktop"]["system"]
    assert rows["test-notes.desktop"]["removable"] and not rows["test-sync.desktop"]["removable"]
    assert not rows["test-off.desktop"]["isEnabled"]

    system.set_startup("test-sync.desktop", False)
    override = session / ".config/autostart/test-sync.desktop"
    assert "Hidden=true" in override.read_text() and "Exec=test-sync --daemon" in override.read_text()
    assert not {r["id"]: r for r in system.startup_apps()}["test-sync.desktop"]["isEnabled"]
    system.set_startup("test-sync.desktop", True)
    assert "Hidden" not in override.read_text()
    assert {r["id"]: r for r in system.startup_apps()}["test-sync.desktop"]["isEnabled"]

    system.set_startup("test-off.desktop", True)  # X-GNOME-Autostart-enabled=false is flipped in the user's copy
    assert "X-GNOME-Autostart-enabled=true" in (session / ".config/autostart/test-off.desktop").read_text()
    assert {p.name: p.read_text() for p in xdg.iterdir()} == before  # system entries untouched

    with pytest.raises(system.ActionError):
        system.remove_startup("test-sync.desktop")
    system.remove_startup("test-notes.desktop")
    assert "test-notes.desktop" not in {r["id"] for r in system.startup_apps()}
    for bad in ("../x.desktop", "x", "a/b.desktop"):
        with pytest.raises(system.ActionError):
            system.set_startup(bad, False)


def test_set_keys_keeps_other_groups():
    text = "[Desktop Entry]\nName=A\nHidden=false\n\n[Desktop Action x]\nName=X\nHidden=keep\n"
    out = system._set_keys(text, {"Hidden": "true", "New": "1"})
    assert out.count("Hidden=true") == 1 and "Hidden=keep" in out and "New=1" in out
    assert out.index("New=1") < out.index("[Desktop Action x]")
    assert system._set_keys("Name=A\n", {"Hidden": "true"}).startswith("[Desktop Entry]\nHidden=true")


# ------------------------------------------------------------------ services and sessions (fake busctl)
def test_services_list_and_actions(session):
    rows = {r["name"]: r for r in system.services()}
    assert "gone.service" not in rows and "getty@.service" not in rows
    assert rows["cups.service"]["status"] == "Running" and rows["cups.service"]["startup"] == "Automatic"
    assert rows["ssh.service"]["status"] == "Stopped" and rows["ssh.service"]["startup"] == "Manual"
    assert rows["bluetooth.service"]["status"] == "Failed"
    assert rows["apport.service"]["startup"] == "Disabled" and not rows["apport.service"]["canToggle"]
    assert rows["apport.service"]["description"] == "apport"  # not loaded: the name stands in

    system.service_action("ssh.service", "start")
    system.service_action("ssh.service", "enable")
    system.service_action("cups.service", "restart", user=True)
    log = (session / "busctl.log").read_text().splitlines()
    assert any(
        "--allow-interactive-authorization=yes" in line and "StartUnit ss ssh.service replace" in line for line in log
    )
    assert any("EnableUnitFiles asbb 1 ssh.service false false" in line for line in log)
    assert any(line.endswith("Reload") for line in log)
    assert any("--user" in line and "RestartUnit ss cups.service replace" in line for line in log)

    os.environ["FAKE_BUSCTL_DENY"] = "bluetooth.service"
    try:
        with pytest.raises(system.ActionError, match="Not allowed"):
            system.service_action("bluetooth.service", "start")
    finally:
        del os.environ["FAKE_BUSCTL_DENY"]
    for bad, action in (("x; rm -rf /", "start"), ("ssh", "start"), ("ssh.service", "mask")):
        with pytest.raises(system.ActionError):
            system.service_action(bad, action)


def test_sessions_and_sign_out(session):
    s = system.sessions()
    assert [x["user"] for x in s] == ["test-alex", "test-sam"]  # the greeter session is left out
    assert s[1]["remote"] and s[1]["remoteHost"] == "192.0.2.7" and s[0]["state"] == "active"
    system.sign_out("5")
    assert "TerminateSession s 5" in (session / "busctl.log").read_text()
    with pytest.raises(system.ActionError):
        system.sign_out("5; reboot")


def test_busctl_missing(monkeypatch):
    monkeypatch.setenv("PATH", "/nonexistent")
    with pytest.raises(system.ActionError, match="systemd isn't available"):
        system.services()


# ------------------------------------------------------------------ process actions
@pytest.fixture
def fake_pkexec(tmp_path, monkeypatch):
    log = tmp_path / "pkexec.log"
    script = tmp_path / "bin/pkexec"
    script.parent.mkdir()
    script.write_text(f'#!/bin/sh\necho "$@" >> {log}\nexit ${{FAKE_PKEXEC_EXIT:-0}}\n')
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{script.parent}:{os.environ['PATH']}")
    return log


def test_end_own_process_checks_start_time():
    child = subprocess.Popen(["sleep", "30"])
    try:
        started = psutil.Process(child.pid).create_time()
        assert system.send_signal([(child.pid, started + 5)]) == []  # a reused PID is left alone
        assert (
            system.send_signal([(1, psutil.Process(1).create_time()), (os.getpid(), psutil.Process().create_time())])
            == []
        )
        assert system.send_signal([(child.pid, started)]) == [child.pid]
        assert child.wait(5) == -signal.SIGTERM
        with pytest.raises(system.ActionError):
            system.send_signal([(child.pid, started)], signal.SIGHUP)
    finally:
        if child.poll() is None:
            child.kill()


def test_other_users_processes_go_through_pkexec(fake_pkexec, monkeypatch):
    child = subprocess.Popen(["sleep", "30"])
    try:
        started = psutil.Process(child.pid).create_time()
        monkeypatch.setattr(system.os, "getuid", lambda: 54321)  # the child now belongs to "someone else"
        assert system.send_signal([(child.pid, started)], signal.SIGKILL) == [child.pid]
        assert fake_pkexec.read_text().split() == [system.shutil.which("kill", path="/usr/bin:/bin") or "/usr/bin/kill",
                                                   "-s", "KILL", "--", str(child.pid)]  # fmt: skip
        system.set_priority(child.pid, started, 5)
        assert fake_pkexec.read_text().splitlines()[-1].split()[1:] == ["-n", "5", "-p", str(child.pid)]
        monkeypatch.setenv("FAKE_PKEXEC_EXIT", "126")
        with pytest.raises(system.ActionError, match="Not allowed"):
            system.send_signal([(child.pid, started)])
    finally:
        child.kill()
        child.wait()


def test_priority_own_process():
    child = subprocess.Popen(["sleep", "30"])
    try:
        started = psutil.Process(child.pid).create_time()
        system.set_priority(child.pid, started, 5)
        assert psutil.Process(child.pid).nice() == 5
        with pytest.raises(system.ActionError):
            system.set_priority(child.pid, started, 7)
        with pytest.raises(system.ActionError, match="ended"):
            system.set_priority(child.pid, started + 9, 0)
        assert system.priority_name(5) == "Below normal" and system.priority_name(0) == "Normal"
        assert system.priority_name(19) == "Low" and system.priority_name(-20) == "High"
    finally:
        child.kill()
        child.wait()


# ------------------------------------------------------------------ app history
def test_app_history_counts_and_persists(tmp_path):
    h = history.AppHistory(tmp_path / "h.json")
    p = proc(5, name="kate")
    p.app, p.cpu_time, p.disk_total = "org.kde.kate", 10.0, 1000
    h.add({5: p}, {"org.kde.kate": ("Nexus Code", "kate")})
    assert h.rows() == []  # first sight: nothing counted yet
    p.cpu_time, p.disk_total = 12.5, 5000
    h.add({5: p}, {"org.kde.kate": ("Nexus Code", "kate")})
    assert h.rows() == [{"id": "org.kde.kate", "name": "Nexus Code", "icon": "kate", "cpu": 2.5, "disk": 4000}]
    h.save()
    assert stat.S_IMODE((tmp_path / "h.json").stat().st_mode) == 0o600
    data = json.loads((tmp_path / "h.json").read_text())
    assert set(data["apps"]["org.kde.kate"]) == {"name", "icon", "cpu", "disk"}  # totals only, no command lines
    again = history.AppHistory(tmp_path / "h.json")
    assert again.rows()[0]["cpu"] == 2.5
    again.clear()
    assert history.AppHistory(tmp_path / "h.json").rows() == []
    (tmp_path / "bad.json").write_text("{not json")
    assert history.AppHistory(tmp_path / "bad.json").rows() == []


# ------------------------------------------------------------------ formatting and the Qt models
def test_formatting():
    assert (
        backend.human_bytes(0) == "0 B"
        and backend.human_bytes(1536) == "1.5 KB"
        and backend.human_bytes(3 * 1024**3) == "3.0 GB"
    )
    assert (
        backend.human_rate(0) == "0 MB/s"
        and backend.human_rate(20_000) == "20 KB/s"
        and backend.human_rate(5 * 1048576) == "5.0 MB/s"
    )
    assert backend.human_bits(125_000) == "1.0 Mbps" and backend.human_bits(10) == "80 bps"
    assert backend.human_duration(90061) == "1:01:01:01" and backend.cpu_time_text(3725) == "1:02:05"


@pytest.fixture
def qapp(qt_core_app):
    return qt_core_app  # one Qt application for the whole run (see conftest.py)


def test_rows_model_updates_in_place(qapp):
    m = backend.RowsModel(["key", "v"])
    events = []
    m.rowsInserted.connect(lambda _p, a, b: events.append(("ins", a, b)))
    m.rowsRemoved.connect(lambda _p, a, b: events.append(("rem", a, b)))
    m.modelReset.connect(lambda: events.append(("reset",)))
    m.apply([{"key": k, "v": 1} for k in "abcde"])
    m.apply([{"key": k, "v": 2} for k in "abxde"])  # c replaced by x
    m.apply([{"key": k, "v": 3} for k in "eabxd"])  # e moved to the top
    assert [m.get(i)["key"] for i in range(m.count)] == list("eabxd") and m.get(0)["v"] == 3
    assert ("reset",) not in events and m.rowOf("x") == 3 and m.rowOf("c") == -1
    m.apply([])
    assert m.count == 0 and m.get(0) == {}


def wait_for(qapp, cond, timeout=15.0):
    from PySide6.QtCore import QCoreApplication

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QCoreApplication.processEvents()
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_tasks_backend(qapp, session):
    child = subprocess.Popen(["sleep", "60"])
    t = backend.Tasks()
    toasts = []
    t.toast.connect(lambda k, s: toasts.append((k, s)))
    try:
        t.setSpeed("high")
        t.start()
        m = t._processes
        assert wait_for(qapp, lambda: any(r.get("name") == "Sleeper" for r in m.rows()))
        assert t.perf["cpu"]["logical"] >= 1 and "cpu" in t.totals
        key = next(r["key"] for r in m.rows() if r.get("name") == "Sleeper")
        row = m.get(m.rowOf(key))
        assert row["section"] == "apps" and row["cpuText"].endswith("%") and row["priority"] == "Normal"

        t.setSort("memory")
        assert t.sortKey == "memory" and t.sortDescending
        t.setSort("memory")
        assert not t.sortDescending
        t.setQuery("sleeper")
        assert [r["name"] for r in m.rows() if r["kind"] == "group"] == ["Sleeper"]
        t.setQuery("")

        t.setPage("services")
        assert wait_for(qapp, lambda: t._services.count > 0)
        assert t._services.rowOf("cups.service") >= 0 and t.servicesError == ""
        t.setPage("startup")
        assert t._startup.count == 3
        t.setStartup("test-sync.desktop", False)
        assert not t._startup.get(t._startup.rowOf("test-sync.desktop"))["isEnabled"]
        t.setPage("users")
        assert wait_for(qapp, lambda: any(r["name"] == "test-alex" for r in t._users.rows()))

        assert t.runTask("") == "Type a program" and t.runTask("'unbalanced") == "Check the quotes"
        assert t.runTask("definitely-not-a-program-xyz").startswith("Can't find")

        t.endTask(key, False)
        assert child.wait(10) == -signal.SIGTERM
        assert wait_for(qapp, lambda: not any(r.get("name") == "Sleeper" for r in m.rows()))
        assert not [x for x in toasts if x[0] == "error"]
    finally:
        t.stop()
        if child.poll() is None:
            child.kill()


def test_window_smoke(tmp_path):
    """The window opens on every page with no QML warnings (needs a Qt platform plugin)."""
    pytest.importorskip("PySide6.QtQuick")
    env = {**os.environ, **fixture.build(tmp_path / "home"), "QT_QPA_PLATFORM": "offscreen",
           "PYTHONPATH": f"{APP_DIR}:{os.environ.get('PYTHONPATH', '')}"}  # fmt: skip
    sleeper = subprocess.Popen(["sleep", "60"])
    try:
        res = subprocess.run([sys.executable, "-m", "nexus_tasks", "--smoke", "--smoke-seconds", "0.8", "--screenshots",
                              str(tmp_path / "shots")], env=env, capture_output=True, text=True, timeout=180, cwd=APP_DIR)  # fmt: skip
    finally:
        sleeper.kill()
        sleeper.wait()
    assert res.returncode == 0, res.stderr[-2000:]
    report = json.loads(res.stdout[res.stdout.index("{") :])
    assert report["ok"] and report["qml_warnings"] == [] and report["processes"] > 0
    assert len(report["screenshots"]) == 10


def test_desktop_entry():
    text = (APP_DIR / "org.nexusos.Tasks.desktop").read_text()
    assert "X-KDE-Shortcuts=Ctrl+Shift+Esc" in text  # Plasma registers the global shortcut from this line
    assert "Exec=nexus-tasks\n" in text and "Icon=nexus-tasks" in text
    assert (APP_DIR.parents[1] / "branding/icons/nexus-tasks.svg").is_file()
