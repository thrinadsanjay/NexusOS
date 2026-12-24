"""Nexus Updates: parsers, grouping, history, settings, notifications and the controller flow."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import update_fixtures as fixtures  # noqa: E402

from nexus_updates import history, settings, sources, system  # noqa: E402

REPO = HERE.parents[2]


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    return tmp_path


# ------------------------------------------------------------------ sources
def test_apt_rows_group_the_way_people_think():
    rows = sources.apt_rows(fixtures.UPGRADABLE, fixtures.META)
    keys = [r["key"] for r in rows]
    assert keys == ["apt:kernel", "apt:src:openssl", "apt:pkg:nexus-browser", "apt:other"]
    kernel, ssl, browser, other = rows
    assert kernel["restart"] and kernel["security"] and kernel["new"] == "6.18.12.14"
    assert kernel["size"] == 118_012_000 and kernel["sizeText"] == "118 MB"
    assert ssl["title"] == "OpenSSL" and ssl["ids"] == ["openssl", "libssl3t64"] and ssl["security"]
    assert ssl["origin"] == "resolute-security" and not ssl["restart"]
    assert browser["title"] == "Nexus Browser" and browser["source"] == "NexusOS repository"
    assert other["title"] == "3 other system packages" and other["restart"]  # libc6
    assert other["summary"].startswith("libc6, mesa-vulkan-drivers")


def test_many_security_fixes_collapse_into_one_row():
    many = [fixtures.pkg(f"lib{i}", "1", "2", fixtures.SEC, True) for i in range(12)]
    rows = sources.apt_rows(many, {})
    assert [r["key"] for r in rows] == ["apt:security"]
    assert rows[0]["title"] == "12 security updates" and len(rows[0]["ids"]) == 12


def test_parse_apt_meta_and_sizes():
    text = "Package: libssl3t64\nSource: openssl (3.5.1-1ubuntu1.2)\nSize: 1700000\n\nPackage: pipewire\nSize: 9\n"
    assert sources.parse_apt_meta(text) == {
        "libssl3t64": {"size": 1_700_000, "source": "openssl"},
        "pipewire": {"size": 9, "source": "pipewire"},
    }
    assert sources.human_size(0) == "" and sources.human_size(3_100_000) == "3.1 MB"
    assert sources.human_size(796_000_000) == "796 MB" and sources.human_size(512) == "512 B"


def test_changelog_shows_only_the_newest_entry():
    text = (
        "openssl (3.5.1-1ubuntu1.2) resolute-security; urgency=medium\n\n"
        "  * SECURITY UPDATE: timing side channel\n    - CVE-2026-0412\n\n"
        " -- Ubuntu Security <security@ubuntu.invalid>  Mon, 21 Dec 2026 10:00:00 +0000\n\n"
        "openssl (3.5.1-1ubuntu1.1) resolute; urgency=medium\n"
    )
    out = sources.parse_changelog(text)
    assert "CVE-2026-0412" in out and "1ubuntu1.1" not in out


def test_flatpak_snap_fwupd_and_nexus_rows():
    (gimp,) = sources.flatpak_rows(
        [*fixtures.FLATPAK, ["org.gnome.Platform", "", "49", "1 MB", "runtime/x"]], fixtures.FLATPAK_INSTALLED
    )
    assert gimp["old"] == "3.0.4" and gimp["new"] == "3.0.6" and gimp["sizeText"] == "41.2 MB"
    assert gimp["ids"] == ["app/org.gimp.GIMP/x86_64/stable"]
    snaps = sources.snap_rows(
        [{"name": "core24", "version": "20261201", "download-size": 70_000_000}, {}], {"core24": "20261101"}
    )
    assert [s["key"] for s in snaps] == ["snap:core24"] and snaps[0]["old"] == "20261101"
    fw = sources.fwupd_rows(fixtures.FWUPD)
    assert len(fw) == 1  # the device with an invalid id is skipped
    assert fw[0]["atRestart"] and fw[0]["restart"] and "• Sleep on AC" in fw[0]["changelog"]
    nx = sources.nexus_rows(
        {"nextcloud": fixtures.App("Nextcloud", "29.0.6"), "x": fixtures.App("X", "1")},
        {"nextcloud": "29.0.4", "x": "1"},
    )
    assert [n["key"] for n in nx] == ["nexus:nextcloud"] and nx[0]["new"] == "29.0.6"


def test_suite_and_pretty():
    assert sources.suite("Ubuntu:26.04/resolute-security [amd64]") == "resolute-security"
    assert sources.suite(None) == ""
    assert sources.pretty("nexus-browser") == "Nexus Browser"
    assert sources.pretty("nexusos-desktop") == "NexusOS Desktop"


# ------------------------------------------------------------------ system
def test_auto_updates_reads_apt_config(tmp_path):
    conf, binary = tmp_path / "20auto-upgrades", tmp_path / "uu"
    assert system.auto_updates(conf, binary) == {"available": False, "enabled": False}
    binary.write_text("")
    conf.write_text('APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n')
    assert system.auto_updates(conf, binary) == {"available": True, "enabled": True}
    conf.write_text('APT::Periodic::Unattended-Upgrade "0";\n')
    assert system.auto_updates(conf, binary)["enabled"] is False


def test_reboot_required_and_snapshot_rule(tmp_path):
    flag = tmp_path / "reboot-required"
    assert system.reboot_required(flag) == {"required": False, "packages": []}
    flag.write_text("*** System restart required ***\n")
    (tmp_path / "reboot-required.pkgs").write_text("linux-base\nlibc6\nlibc6\n")
    assert system.reboot_required(flag) == {"required": True, "packages": ["libc6", "linux-base"]}
    small = [{"name": "pipewire"}]
    assert not system.needs_big_snapshot(small, 20)
    assert system.needs_big_snapshot([{"name": "linux-image-6.18"}], 20)
    assert system.needs_big_snapshot([{"name": f"p{i}"} for i in range(21)], 20)


def test_restart_is_only_reachable_from_the_restart_slot():
    """Nothing but Updates.restart (the confirmed "Restart" button) calls system.restart."""
    src = (REPO / "desktop-apps/nexus-updates/nexus_updates/service.py").read_text()
    assert src.count("system.restart()") == 1
    restart_slot = src[src.index("    def restart(self)") :].split("\n\n")[0]
    assert "system.restart()" in restart_slot
    qml = "\n".join(p.read_text() for p in (REPO / "desktop-apps/nexus-updates/qml").glob("*.qml"))
    assert qml.count("Updates.restart()") == 1 and "RestartDialog" in qml


# ------------------------------------------------------------------ history
class Entry:
    def __init__(self, start, command="", requested_by="", install=(), upgrade=(), remove=(), purge=(), error=None):
        self.start, self.command, self.requested_by, self.error = start, command, requested_by, error
        self.install, self.upgrade, self.remove, self.purge = list(install), list(upgrade), list(remove), list(purge)


def test_history_from_every_source():
    apt = history.apt_entries(
        [
            Entry("2026-12-24  06:12:00", "/usr/bin/unattended-upgrade", upgrade=["openssl"]),
            Entry(
                "2026-12-23  18:02:00", "apt-get full-upgrade", "sanjay (1000)", upgrade=[f"p{i}" for i in range(38)]
            ),
            Entry("2026-12-23  17:00:00"),
        ]
    )
    assert [a["title"] for a in apt] == ["Security: openssl", "System upgrade · 38 packages"]
    assert apt[0]["detail"].startswith("Automatic") and apt[1]["detail"] == "sanjay · APT"
    snaps = history.snap_entries(
        [
            {
                "kind": "auto-refresh",
                "status": "Done",
                "spawn-time": "2026-12-18T04:10:00Z",
                "data": {"snap-names": ["core24"]},
            },
            {"kind": "install-snap", "status": "Done"},
        ]
    )
    assert len(snaps) == 1 and snaps[0]["undo"] == {"type": "snap-revert", "names": ["core24"], "label": "Revert"}
    log = history.log_entries(
        [
            {
                "kind": "flatpak",
                "ok": True,
                "ref": "app/org.kde.kdenlive/x86_64/stable",
                "previous_commit": "a" * 64,
                "title": "kdenlive updated",
                "time": 1,
            },
            {
                "kind": "flatpak",
                "ok": True,
                "ref": "app/x.y/x86_64/stable",
                "previous_commit": "not-a-commit",
                "time": 2,
            },
            {"kind": "snapshot", "ok": True, "name": "42", "title": "Snapshot before upgrade", "time": 3},
            {"kind": "something-else", "ok": True},
        ]
    )
    assert [r["undo"].get("type") for r in log] == ["flatpak-rollback", None, "snapshot"]
    fw = history.fwupd_entries(
        {
            "Devices": [
                {"Name": "Touchpad", "UpdateState": 3, "UpdateError": "device busy", "Releases": [{"Version": "1.4"}]},
                {"Name": "idle"},
            ]
        }
    )
    assert len(fw) == 1 and fw[0]["status"] == "failed"


def test_history_merge_groups_by_day():
    now = time.mktime((2026, 12, 24, 12, 0, 0, 0, 0, -1))
    rows = history.merge(
        [{"time": now - 3600, "title": "a"}, {"time": now - 86400, "title": "b"}],
        [{"time": now - 6 * 86400, "title": "c"}, {"time": 0, "title": "d"}],
        now=now,
    )
    assert [(r["title"], r["day"]) for r in rows] == [
        ("a", "Today"),
        ("b", "Yesterday"),
        ("c", "18 December"),
        ("d", "Earlier"),
    ]
    assert [r["key"] for r in rows] == ["h0", "h1", "h2", "h3"]


def test_history_log_is_bounded_and_private(home):
    for i in range(history.MAX_LOG + 5):
        history.record({"kind": "nexus", "ok": True, "title": f"t{i}"})
    log = history.read_log()
    assert len(log) == history.MAX_LOG and log[-1]["title"] == f"t{history.MAX_LOG + 4}"
    assert history.log_path().is_relative_to(home)


# ------------------------------------------------------------------ settings and notifications
def test_settings_ignore_unknown_and_wrong_types(home):
    assert settings.load()["flatpak"] is True
    settings.save({"flatpak": False, "snapshot_threshold": 5000, "nope": 1, "snap": "yes"})
    prefs = settings.load()
    assert prefs["flatpak"] is False and prefs["snapshot_threshold"] == 1000 and prefs["snap"] is True
    assert "nope" not in json.loads(settings.path().read_text())


def test_notification_text_and_signature():
    from nexus_updates import app

    items = fixtures.items()
    title, body = app.notification_text(items)
    assert title == f"{len(items)} updates available" and "security" in body
    assert app.signature(items) == app.signature(list(reversed(items)))
    assert app.signature(items) != app.signature(items[:-1])


def test_check_notifies_once_per_set_of_updates(monkeypatch, capsys):
    from nexus_updates import app

    sent = []
    monkeypatch.setattr(app, "find_updates", lambda prefs: fixtures.items())
    monkeypatch.setattr(app, "notify", lambda t, b: sent.append(t) or True)
    app.check_and_notify(True)
    app.check_and_notify(True)
    assert len(sent) == 1
    assert json.loads(capsys.readouterr().out.splitlines()[0])["updates"] == len(fixtures.items())
    settings.save({"notify": False, "notified": ""})
    app.check_and_notify(True)
    assert len(sent) == 1


# ------------------------------------------------------------------ controller
class FakeSession:
    def __init__(self, op, params, log):
        self.op, self.params = op, params
        log.append((op, params))

    def events(self):
        yield {"type": "progress", "phase": "download", "percent": 50, "message": "Downloading"}
        yield {"type": "result", "data": {"ok": True, "tool": "snapper", "name": "7"}}

    def cancel(self):
        pass


class FakePackages:
    def __init__(self):
        self.planned = []

    def plan(self, op, names):
        from nexus_core.packages import OperationPlan, PlannedChange

        self.planned.append((op, names))
        return OperationPlan(
            operation=op,
            requested=names,
            changes=[
                PlannedChange(action="upgrade", name="openssl", old_version="1", new_version="2"),
                PlannedChange(action="install", name="linux-image-6.18.12-14-generic", new_version="6.18.12-14.14"),
            ],
            command=[],
            destructive=False,
        )


def wait_for(qapp, cond, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def controller(qt_core_app, monkeypatch):
    from nexus_updates import service

    sessions: list = []
    pk = FakePackages()

    class AgentClient:
        @staticmethod
        def open_session(op, params, label=""):
            return FakeSession(op, params, sessions)

    monkeypatch.setattr(service, "_core", lambda: (pk, AgentClient, None))
    monkeypatch.setattr(system, "snapshot_tool", lambda: "snapper")
    monkeypatch.setattr(system, "snapshot_viewer", lambda: [])
    monkeypatch.setattr(system, "auto_updates", lambda: {"available": True, "enabled": False})
    monkeypatch.setattr(sources, "apt_items", lambda: sources.apt_rows(fixtures.UPGRADABLE, fixtures.META))
    monkeypatch.setattr(
        sources, "flatpak_items", lambda: sources.flatpak_rows(fixtures.FLATPAK, fixtures.FLATPAK_INSTALLED)
    )
    monkeypatch.setattr(sources, "snap_items", lambda: [])
    monkeypatch.setattr(sources, "fwupd_items", lambda: sources.fwupd_rows(fixtures.FWUPD))
    monkeypatch.setattr(sources, "nexus_items", lambda: [])
    monkeypatch.setattr(sources, "apt_lists_age_hours", lambda: 2.0)
    monkeypatch.setattr(history, "collect", lambda prefs: [])
    u = service.Updates(load=False, own_password_prompt=False)
    u.sessions, u.pk = sessions, pk
    u.check()
    assert wait_for(qt_core_app, lambda: not u.property("checking"))
    yield u
    u._tick.stop()
    u.deleteLater()
    qt_core_app.processEvents()


def test_check_selects_everything_but_firmware(controller):
    items = controller.property("items")
    assert {i["kind"] for i in items} == {"apt", "flatpak", "fwupd"}
    assert [i["selected"] for i in items if i["kind"] == "fwupd"] == [False]
    s = controller.property("summary")
    assert s["security"] == 2 and s["restart"] and s["snapshot"]  # the kernel brings a snapshot
    assert controller.property("counts")["apt"] == 4


def test_full_update_runs_snapshot_then_apt_then_flatpak(controller, qt_core_app, monkeypatch):
    ran = []
    monkeypatch.setattr(type(controller), "_flatpak_update", lambda self, ref, progress: ran.append(ref))
    monkeypatch.setattr(system, "restart", lambda: pytest.fail("never restart on its own"))
    controller.review()
    assert wait_for(qt_core_app, lambda: bool(controller.property("plan")))
    plan = controller.property("plan")
    assert plan["title"] == "Install 3 updates?" and plan["others"][0]["title"] == "GIMP"
    assert any("restart" in n["text"].lower() for n in plan["notes"])
    assert controller.pk.planned == [("full-upgrade", [])]
    controller.confirm()
    assert wait_for(
        qt_core_app, lambda: not controller.property("job")["running"] and controller.property("job")["title"]
    )
    assert controller.property("job")["ok"], controller.property("job")
    assert [s[0] for s in controller.sessions] == ["system.snapshot", "apt.full-upgrade"]
    assert controller.sessions[1][1]["expected"] == ["upgrade:openssl", "install:linux-image-6.18.12-14-generic"]
    assert ran == ["app/org.gimp.GIMP/x86_64/stable"]
    assert history.read_log()[0]["kind"] == "snapshot" and history.read_log()[0]["name"] == "7"


def test_partial_update_uses_upgrade_selected(controller, qt_core_app):
    controller.toggle("apt:other")
    controller.toggle("flatpak:app/org.gimp.GIMP/x86_64/stable")
    controller.toggle("unknown-key")  # ignored
    controller.review()
    assert wait_for(qt_core_app, lambda: bool(controller.property("plan")))
    op, names = controller.pk.planned[-1]
    assert op == "upgrade-selected"
    assert names == sorted(
        ["linux-image-generic", "linux-modules-6.18.12-14-generic", "openssl", "libssl3t64", "nexus-browser"]
    )
    controller.dismissPlan()
    assert not controller.property("plan") and not controller._pending


def test_failed_snapshot_stops_the_apt_upgrade(controller, qt_core_app, monkeypatch):
    def boom(self, op, params, progress):
        controller.sessions.append((op, params))
        if op == "system.snapshot":
            raise RuntimeError("no space")
        return {}

    monkeypatch.setattr(type(controller), "_agent", boom)
    monkeypatch.setattr(type(controller), "_flatpak_update", lambda self, ref, progress: None)
    controller.review()
    assert wait_for(qt_core_app, lambda: bool(controller.property("plan")))
    controller.confirm()
    assert wait_for(
        qt_core_app, lambda: not controller.property("job")["running"] and controller.property("job")["title"]
    )
    assert not controller.property("job")["ok"] and "snapshot failed" in controller.property("job")["message"]
    assert [s[0] for s in controller.sessions] == ["system.snapshot"]


def test_auto_updates_and_offline_go_through_confirmation(controller, qt_core_app):
    controller.setAutoUpdates(True)
    assert controller.property("plan")["button"] == "Turn on" and not controller.sessions
    controller.confirm()
    assert wait_for(
        qt_core_app, lambda: not controller.property("job")["running"] and controller.property("job")["title"]
    )
    assert controller.sessions[-1] == ("updates.auto", {"enabled": True})


def test_undo_validates_history_rows(controller, monkeypatch):
    controller._history = [
        {
            "key": "h0",
            "undo": {"type": "flatpak-rollback", "ref": "app/../../x/y", "commit": "a" * 64, "label": "Roll back"},
        },
        {
            "key": "h1",
            "undo": {
                "type": "flatpak-rollback",
                "ref": "app/org.kde.kdenlive/x86_64/stable",
                "commit": "a" * 64,
                "label": "Roll back",
            },
        },
        {"key": "h2", "undo": {"type": "snap-revert", "names": ["core24; rm -rf"], "label": "Revert"}},
    ]
    controller.requestUndo("h0")
    assert not controller.property("plan")
    controller.requestUndo("h2")
    assert not controller.property("plan")
    controller.requestUndo("h1")
    assert controller.property("plan")["title"] == "Go back to the previous version of org.kde.kdenlive?"


def test_step_validation(controller):
    with pytest.raises(RuntimeError):
        controller._flatpak_update("app/../x/y/z", lambda *a: None)
    with pytest.raises(RuntimeError):
        controller._fwupd_update("--force", lambda *a: None)
    with pytest.raises(RuntimeError):
        controller._nexus_update(("../etc", "x", "1", "2"), lambda *a: None)


def test_preferences(controller):
    controller.setPreference("snapshot_threshold", "30")
    controller.setPreference("notified", "x")  # not settable from QML
    controller.setPreference("bogus", True)
    assert settings.load()["snapshot_threshold"] == 30 and settings.load()["notified"] == ""


# ------------------------------------------------------------------ the window
def test_qml_never_runs_commands():
    qml = "\n".join(p.read_text() for p in (REPO / "desktop-apps/nexus-updates/qml").glob("*.qml"))
    for word in ("apt-get", "sudo ", "Qt.openUrlExternally", "pkexec", "XMLHttpRequest"):
        assert word not in qml


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "linux", reason="needs Qt")
def test_window_smoke(tmp_path):
    harness = tmp_path / "harness.py"
    harness.write_text(
        "import sys\n"
        f"sys.path.insert(0, {str(HERE)!r})\n"
        "import update_fixtures as fixtures\n"
        "from PySide6.QtCore import QTimer\n"
        "def inject():\n"
        "    if updates.property('checking'):\n"
        "        QTimer.singleShot(100, inject); return\n"
        "    updates._items = fixtures.items(); updates._selected = {}; updates.changed.emit()\n"
        "    for v in ('history', 'schedule', 'settings', 'available'):\n"
        "        window.setProperty('view', v); app.processEvents()\n"
        "inject()\n"
    )
    env = {
        **os.environ,
        "QT_QPA_PLATFORM": "offscreen",
        "XDG_CONFIG_HOME": str(tmp_path / "c"),
        "XDG_DATA_HOME": str(tmp_path / "d"),
        "PYTHONPATH": os.pathsep.join(
            str(REPO / p)
            for p in ("command-center/backend", "desktop-apps/nexus-updates", "desktop-apps/nexus-software")
        ),
    }
    out = subprocess.run(
        [sys.executable, "-m", "nexus_updates", "--smoke", "--smoke-seconds", "4", "--harness", str(harness)],
        capture_output=True,
        text=True,
        timeout=90,
        env=env,
        check=False,
    )
    assert out.returncode == 0, out.stderr[-2000:]
    report = json.loads(out.stdout[out.stdout.index("{") :])
    assert report["ok"] and report["qml_warnings"] == []


def test_command_center_embeds_nexus_updates(tmp_path):
    """The Command Center's Software Center loads Nexus Updates (Updates and History tabs) cleanly."""
    (tmp_path / "cfg/nexusos").mkdir(parents=True)
    (tmp_path / "cfg/nexusos/software.json").write_text('{"online_extras": false}')  # no network in tests
    env = dict(
        os.environ,
        QT_QPA_PLATFORM="offscreen",
        XDG_CACHE_HOME=str(tmp_path / "c"),
        XDG_CONFIG_HOME=str(tmp_path / "cfg"),
        XDG_DATA_HOME=str(tmp_path / "d"),
        PYTHONPATH=os.pathsep.join(
            str(REPO / p)
            for p in (
                "command-center/backend",
                "command-center/frontend",
                "desktop-apps/nexus-software",
                "desktop-apps/nexus-updates",
            )
        ),
    )
    proc = subprocess.run(
        [sys.executable, "-m", "nexus_center", "--smoke"],
        capture_output=True,
        text=True,
        timeout=240,
        env=env,
        check=False,
    )
    out = proc.stdout
    assert "{" in out, proc.stderr[-2000:]
    report = json.loads(out[out.index("{") :])
    assert report["qml_warnings"] == [], report["qml_warnings"]
    assert "page:packages" in report["timings_ms"]


def test_command_center_controller_attaches_updates(qt_core_app):
    import nexus_center.app as center

    meta = {"id": "packages", "dir": str(REPO / "command-center/modules/packages")}
    module_globals = center.load_controller_class(meta).__init__.__globals__
    from nexus_updates import service

    backend, qml = module_globals["_updates_backend"](lambda *a: None)
    if not service.registered():  # not registered in this process: the APT tables stay
        assert backend is None and qml == ""
    else:  # another test registered the QML types in this process
        assert backend is service.backend() and Path(qml, "UpdatesView.qml").exists()
