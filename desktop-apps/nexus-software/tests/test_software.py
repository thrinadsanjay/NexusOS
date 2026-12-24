"""Nexus Software: AppStream parsing, catalogue merge, Flatpak/Snap backends, the controller's
plan → confirm flow, input validation, packaging, and a windowed smoke run."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
from pathlib import Path
from typing import ClassVar

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixtures

from nexus_software import appstream, catalog, flatpak, ratings, settings, snap

HERE = Path(__file__).resolve().parents[1]
REPO = HERE.parents[1]


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


@pytest.fixture
def dep11(tmp_path, monkeypatch):
    lists, icons = fixtures.write_dep11(tmp_path / "data", with_icons=False)
    monkeypatch.setattr(appstream, "DEP11_DIRS", [lists])
    monkeypatch.setattr(appstream, "ICON_DIRS", [icons])
    return lists


# ------------------------------------------------------------------ AppStream
def test_dep11_parsing(dep11):
    comps = appstream.apt_components()
    by_pkg = {c.package: c for c in comps}
    assert len(comps) == len(fixtures.APPS)  # the "generic" library entry is skipped
    gimp = by_pkg["gimp"]
    assert gimp.name == "GIMP" and gimp.category == "graphics" and gimp.key == "org.gimp.gimp"
    assert gimp.description == "GIMP is a great app.\n• Fast\n• Free & open"
    assert gimp.screenshots == ["https://appstream.ubuntu.com/media/resolute/gimp/screenshot.png"]
    assert gimp.launchable == "org.gimp.gimp.desktop" and gimp.icon_name == "gimp"
    assert by_pkg["supertuxkart"].category == "games" and by_pkg["keepassxc"].category == "system"


def test_catalogue_cache_reused_until_lists_change(dep11, monkeypatch):
    assert appstream.apt_components()
    calls = []
    monkeypatch.setattr(appstream, "parse_dep11", lambda p, icon_dirs=None: calls.append(p) or [])
    assert len(appstream.apt_components()) == len(fixtures.APPS)  # cache hit, parser not called
    assert calls == []
    f = next(dep11.iterdir())
    os.utime(f, (1, 1))
    assert appstream.apt_components() == [] and calls  # changed list → parsed again


def test_flathub_xml(tmp_path):
    path = fixtures.write_flathub(tmp_path / "home")
    comps = appstream.parse_appstream_xml(path)
    assert [c.flatpak_ref for c in comps] == [
        "app/org.gimp.GIMP/x86_64/stable",
        "app/com.github.tchx84.Flatseal/x86_64/stable",
    ]
    assert comps[0].name == "GNU Image Manipulation Program"  # untranslated name, not the German one
    assert comps[0].origin == "flathub" and comps[0].screenshots == ["https://example.org/gimp.png"]


def test_xml_with_entities_is_not_expanded(tmp_path):
    p = tmp_path / "x/flathub/x86_64/active/appstream.xml"
    p.parent.mkdir(parents=True)
    p.write_text(
        '<?xml version="1.0"?><!DOCTYPE c [<!ENTITY e SYSTEM "file:///etc/passwd">]><components>'
        '<component type="desktop-application"><id>a.b.C</id><name>&e;</name>'
        '<bundle type="flatpak">app/a.b.C/x86_64/stable</bundle></component></components>'
    )
    try:
        comps = appstream.parse_appstream_xml(p)
    except Exception:  # refusing the document is fine too
        return
    assert all("root:" not in c.name for c in comps)


def test_description_markup():
    assert appstream.plain("<p>One &amp; two</p><ul><li>A</li><li>B</li></ul>") == "One & two\n• A\n• B"


# ------------------------------------------------------------------ catalogue
def test_merge_by_appstream_id(dep11, tmp_path):
    flat = appstream.parse_appstream_xml(fixtures.write_flathub(tmp_path / "home"))
    apps = catalog.build(
        appstream.apt_components(), flat, {"vlc": "3.0.21"}, {"app/org.gimp.GIMP/x86_64/stable": "3.0.4"}
    )
    gimp = apps["org.gimp.gimp"]
    assert [s.kind for s in gimp.sources] == ["apt", "flatpak"]  # APT first: the default source
    assert gimp.installed.kind == "flatpak"
    assert apps["org.videolan.vlc"].installed.kind == "apt"
    assert apps["com.github.tchx84.flatseal"].sources[0].kind == "flatpak"
    card = gimp.card({"org.gimp.gimp": {"stars": 4.4, "count": 1284}})
    assert card["stars"] == 4.4 and card["sources"] == ["apt", "flatpak"] and card["installed"] == "flatpak"
    assert gimp.page(online=False)["screenshots"] == []  # no remote images when online extras are off


def test_search_ranking_and_categories(dep11):
    apps = catalog.build(appstream.apt_components(), [], {}, {})
    assert catalog.search(apps, "krita")[0].name == "Krita"
    assert [a.name for a in catalog.search(apps, "video")][:1] == ["Kdenlive"]  # summary match
    assert {a.category for a in catalog.search(apps, "", "graphics")} == {"graphics"}
    assert catalog.featured(apps)[0].key == "org.gimp.gimp"


# ------------------------------------------------------------------ settings / ratings
def test_settings_default_off_and_typed():
    assert settings.load() == {"flathub": False, "snap": False, "online_extras": True, "nexus_apps": True}
    settings.save({"flathub": True, "snap": "yes", "evil": 1})
    assert settings.load()["flathub"] is True and settings.load()["snap"] is False
    assert "evil" not in json.loads(settings.path().read_text())


def test_ratings_summary_and_cache(monkeypatch):
    raw = {"org.gimp.gimp.desktop": {"star1": 0, "star2": 0, "star3": 1, "star4": 1, "star5": 2}, "few": {"star5": 1}}
    s = ratings.summarize(raw)
    assert s == {"org.gimp.gimp": {"stars": 4.2, "count": 4}}
    monkeypatch.setattr(ratings.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    assert ratings.load(fetch=True) == {}  # offline: nothing, no exception
    assert ratings.load(fetch=False) == {}


# ------------------------------------------------------------------ Flatpak
def test_flatpak_ref_validation():
    assert flatpak.check_ref("app/org.gimp.GIMP/x86_64/stable")
    for bad in ("runtime/org.x.Y/x86_64/1", "app/org.gimp.GIMP/x86_64/stable; rm -rf /", "--help", "app/../x/y"):
        with pytest.raises(flatpak.FlatpakError):
            flatpak.check_ref(bad)


def test_flatpak_permissions():
    perms = flatpak.permissions_from_metadata(
        "[Application]\nname=org.x.Y\n[Context]\nshared=network;ipc;\nsockets=x11;wayland;pulseaudio;system-bus;\n"
        "devices=all;\nfilesystems=home;xdg-pictures:ro;!host;\n"
    )
    by = {p["label"]: p for p in perms}
    assert by["Your home folder"]["value"] == "Read and write" and by["Your home folder"]["risk"] == "high"
    assert by["Pictures folder"]["value"] == "Read only"
    assert "All files on this computer" not in by  # negated entries are not permissions
    assert by["Network"]["value"] == "Allowed" and by["Devices"]["value"] == "All devices"
    assert by["Unrestricted D-Bus"]["risk"] == "high"
    assert flatpak.permissions_from_metadata("[Context]\n")[0]["label"] == "Display"


def test_flatpak_commands_are_per_user(monkeypatch, tmp_path):
    calls = []
    exe = tmp_path / "flatpak"
    exe.write_text("#!/bin/sh\necho 50%\nexit 0\n")
    exe.chmod(0o755)
    monkeypatch.setattr(flatpak.shutil, "which", lambda n: str(exe))
    real = subprocess.Popen
    monkeypatch.setattr(flatpak.subprocess, "Popen", lambda argv, **kw: calls.append(argv) or real(argv, **kw))
    lines = []
    flatpak.install("app/org.gimp.GIMP/x86_64/stable", lambda line, pc: lines.append(pc))
    flatpak.uninstall("app/org.gimp.GIMP/x86_64/stable", True, lambda *a: None)
    assert calls[0][1:] == ["install", "--user", "--noninteractive", "-y", "flathub", "app/org.gimp.GIMP/x86_64/stable"]
    assert "--delete-data" in calls[1] and "--user" in calls[1]
    assert lines == [50.0]


# ------------------------------------------------------------------ Snap (fake snapd)
class FakeSnapd(threading.Thread):
    def __init__(self, path: Path) -> None:
        super().__init__(daemon=True)
        self.path, self.requests = path, []
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(str(path))
        self.sock.listen(8)

    def run(self) -> None:
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                data += chunk
            head_b, _, rest = data.partition(b"\r\n\r\n")
            length = next(
                (int(h.split(b":")[1]) for h in head_b.split(b"\r\n") if h.lower().startswith(b"content-length:")), 0
            )
            while len(rest) < length:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                rest += chunk
            data = (head_b + b"\r\n\r\n" + rest).decode()
            head, _, body = data.partition("\r\n\r\n")
            line = head.split("\r\n")[0]
            self.requests.append((line, head, body))
            if line.startswith("GET /v2/find"):
                res = {
                    "type": "sync",
                    "result": [
                        {
                            "name": "gimp",
                            "title": "GIMP",
                            "summary": "s",
                            "version": "3.0.4",
                            "confinement": "strict",
                            "publisher": {"display-name": "Snapcrafters", "validation": "starred"},
                            "channels": {
                                "latest/stable": {"version": "3.0.4", "size": 276000000, "confinement": "strict"}
                            },
                        }
                    ],
                }
            elif line.startswith("POST /v2/snaps/"):
                res = {"type": "async", "change": "7"}
            elif line.startswith("GET /v2/changes/7"):
                res = {
                    "type": "sync",
                    "result": {"ready": True, "status": "Done", "tasks": [{"progress": {"done": 1, "total": 1}}]},
                }
            elif line.startswith("GET /v2/connections"):
                res = {
                    "type": "sync",
                    "result": {
                        "plugs": [
                            {"snap": "gimp", "plug": "home", "interface": "home"},
                            {"snap": "gimp", "plug": "camera", "interface": "camera"},
                        ],
                        "established": [{"plug": {"plug": "home"}}],
                    },
                }
            else:
                res = {"type": "error", "result": {"message": "nope"}}
            payload = json.dumps(res).encode()
            conn.sendall(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n%s"
                % (len(payload), payload)
            )
            conn.close()


@pytest.fixture
def snapd():
    d = Path(f"/tmp/nxsw-{os.getpid()}-{threading.get_ident()}")
    d.mkdir(exist_ok=True)
    srv = FakeSnapd(d / "snapd.socket")
    srv.start()
    yield srv
    srv.sock.close()
    shutil.rmtree(d, ignore_errors=True)


def test_snap_find_install_permissions(snapd):
    info = snap.info("gimp", sock=snapd.path)
    assert info["size"] == 276000000 and info["verified"] and info["confinement"] == "strict"
    change = snap.change("gimp", "remove", purge=True, sock=snapd.path)
    snap.wait(change, sock=snapd.path, poll=0)
    post = next(r for r in snapd.requests if r[0].startswith("POST"))
    assert "X-Allow-Interaction: true" in post[1]  # snapd asks polkit, never us as root
    assert json.loads(post[2]) == {"action": "remove", "purge": True}
    perms = snap.connections("gimp", sock=snapd.path)
    assert perms == [
        {"label": "home", "value": "Allowed", "interface": "home"},
        {"label": "camera", "value": "Not connected", "interface": "camera"},
    ]


def test_snap_name_validation(snapd):
    for bad in ("../v2/snaps", "Gimp", "gimp?x=1", "a" * 50):
        with pytest.raises(snap.SnapError):
            snap.change(bad, "install", sock=snapd.path)
    with pytest.raises(snap.SnapError):
        snap.change("gimp", "disable", sock=snapd.path)


# ------------------------------------------------------------------ controller
@pytest.fixture
def qapp(qt_core_app):
    return qt_core_app


def _wait(qapp, cond, timeout=10.0):
    import time

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


class FakeSession:
    instances: ClassVar[list] = []

    def __init__(self, op, params, label=None):
        self.op, self.params = op, params
        FakeSession.instances.append(self)

    def events(self):
        yield {"type": "progress", "phase": "download", "percent": 50.0, "message": "Downloading gimp"}
        yield {"type": "result", "ok": True, "data": {"ok": True}}

    def cancel(self):
        pass


@pytest.fixture
def controller(qapp, dep11, monkeypatch):
    from nexus_core import agent_client, packages
    from nexus_core.packages import OperationPlan, PackageDetails, PlannedChange

    from nexus_software import service

    monkeypatch.setattr(packages, "installed_versions", lambda: {})
    monkeypatch.setattr(packages, "simulate_upgrade", lambda: [])
    monkeypatch.setattr(
        packages, "details", lambda n: PackageDetails(name=n, candidate_version="2.10", installed_size_kib=1000)
    )
    monkeypatch.setattr(
        packages,
        "plan",
        lambda op, names: OperationPlan(
            operation=op,
            requested=names,
            command=[],
            destructive=op != "install",
            changes=[
                PlannedChange(
                    action="purge" if op == "purge" else ("remove" if op == "remove" else "install"), name=names[0]
                )
            ],
        ),
    )
    FakeSession.instances = []
    monkeypatch.setattr(agent_client, "open_session", FakeSession)
    monkeypatch.setattr(service.nexus_apps, "entries", lambda: [])
    monkeypatch.setattr(service.ratings, "load", lambda fetch=True: {})
    sw = service.Software()
    assert _wait(qapp, lambda: not sw.property("loading"))
    return sw


def test_controller_lists_and_plan_confirm(qapp, controller):
    sw = controller
    assert len(sw.property("featured")) == 8 and sw.property("featured")[0]["key"] == "org.gimp.gimp"
    sw.showCategory("games")
    assert [c["name"] for c in sw.property("results")] == ["SuperTuxKart"]
    sw.openApp("org.gimp.gimp")
    assert _wait(qapp, lambda: sw.property("page").get("sourceList", [{}])[0].get("details"))
    src = sw.property("page")["sourceList"][0]
    assert src["version"] == "2.10" and src["size"] == "1.0 MB" and src["sandbox"] == "No sandbox"

    sw.requestInstall("org.gimp.gimp", "apt")
    assert _wait(qapp, lambda: sw.property("plan").get("title"))
    plan = sw.property("plan")
    assert plan["title"] == "Install GIMP?" and plan["changes"][0]["name"] == "gimp"
    assert not FakeSession.instances  # nothing runs before confirmation

    sw.confirm(False)
    assert _wait(qapp, lambda: FakeSession.instances and not sw.property("job")["running"])
    s = FakeSession.instances[0]
    assert s.op == "apt.install" and s.params == {"packages": ["gimp"], "expected": ["install:gimp"]}
    assert sw.property("job")["ok"]


def test_remove_with_data_purges_and_reverifies(qapp, controller):
    sw = controller
    sw.openApp("org.gimp.gimp")
    sw.requestRemove("org.gimp.gimp", "apt")
    assert _wait(qapp, lambda: sw.property("plan").get("title"))
    assert sw.property("plan")["dataOption"].startswith("Also remove")
    sw.confirm(True)
    assert _wait(qapp, lambda: FakeSession.instances and not sw.property("job")["running"])
    assert FakeSession.instances[0].op == "apt.purge"
    assert FakeSession.instances[0].params["expected"] == ["purge:gimp"]  # planned again for purge


def test_controller_refuses_unknown_kinds_and_keys(qapp, controller):
    sw = controller
    sw.openApp("org.gimp.gimp")
    for key, kind in (("org.gimp.gimp", "docker"), ("org.gimp.gimp", "apt; rm -rf /"), ("other.app", "apt")):
        sw.requestInstall(key, kind)
    qapp.processEvents()
    assert not sw.property("plan")
    sw.requestInstall("org.gimp.gimp", "flatpak")  # Flathub is off: no source, nothing planned
    qapp.processEvents()
    assert not sw.property("plan")
    sw.confirm(False)  # nothing pending: no-op
    assert not FakeSession.instances


def test_sources_off_by_default_and_snapd_planned_first(qapp, controller, monkeypatch):
    sw = controller
    assert sw.property("sources")["flathub"]["enabled"] is False and sw.property("sources")["snap"]["enabled"] is False
    monkeypatch.setattr(snap, "available", lambda sock=None: False)
    sw.setSource("snap", True)
    assert _wait(qapp, lambda: sw.property("plan").get("title"))
    assert sw.property("plan")["title"] == "Install snapd to use the Snap Store?"
    assert settings.load()["snap"] is False  # only after the install


def test_qml_never_builds_commands():
    """QML passes keys and kinds only; no apt/flatpak/snap command text or repository adds."""
    for qml in (HERE / "qml").rglob("*.qml"):
        text = qml.read_text()
        for needle in (
            "apt-get",
            "apt install",
            "flatpak install",
            "snap install",
            'Qt.openUrlExternally("file',
            "sudo ",
        ):
            assert needle not in text, (qml.name, needle)
    src = "".join(p.read_text() for p in (HERE / "nexus_software").glob("*.py"))
    assert "apt.repo.add" not in src and "add-apt-repository" not in src  # no PPAs, ever
    assert "shell=True" not in src


# ------------------------------------------------------------------ packaging
def test_packaging_files():
    desktop = (HERE / "org.nexusos.Software.desktop").read_text()
    assert "Exec=nexus-software" in desktop and "Icon=nexus-software" in desktop and "Name=Nexus Software" in desktop
    control = (REPO / "packages/nexus-software/debian/control").read_text()
    assert "python3-nexus-core" in control and "Package: nexus-software" in control
    assert "flatpak" in control.split("Suggests:")[1] if "Suggests:" in control else True
    assets = (REPO / "packages/nexus-software/assets.txt").read_text()
    assert "branding/icons/nexus-software.svg" in assets
    assert (REPO / "branding/icons/nexus-software.svg").is_file()


# ------------------------------------------------------------------ GUI smoke
@pytest.mark.skipif(not shutil.which("xvfb-run"), reason="needs xvfb-run")
def test_window_smoke(tmp_path):
    env = dict(os.environ)
    data = tmp_path / "gui"
    lists, icons = fixtures.write_dep11(data, with_icons=False)
    (tmp_path / "cfg/nexusos").mkdir(parents=True)
    (tmp_path / "cfg/nexusos/software.json").write_text('{"online_extras": false}')
    env.update(
        NEXUS_SOFTWARE_DEP11=str(lists),
        NEXUS_SOFTWARE_ICONS=str(icons),
        XDG_CACHE_HOME=str(tmp_path / "c"),
        XDG_CONFIG_HOME=str(tmp_path / "cfg"),
        PYTHONPATH=os.pathsep.join([str(HERE), str(REPO / "command-center/backend")]),
    )
    proc = subprocess.run(
        [
            "xvfb-run",
            "-a",
            "-s",
            "-screen 0 1280x800x24",
            sys.executable,
            "-m",
            "nexus_software",
            "--smoke",
            "--smoke-seconds",
            "3",
            "--app",
            "org.gimp.gimp",
            "--screenshot",
            str(tmp_path / "shot.png"),
        ],
        capture_output=True,
        text=True,
        timeout=90,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    report = json.loads(proc.stdout[proc.stdout.index("{") :])
    assert report["apps"] == len(fixtures.APPS) and report["view"] == "app"
    assert report["qml_warnings"] == [], report["qml_warnings"]
    assert (tmp_path / "shot.png").stat().st_size > 10_000


# ------------------------------------------------------------------ Command Center (embedded)
def test_command_center_controller_without_registration(monkeypatch):
    """The Software Center's package tabs work when Nexus Software is missing or not registered."""
    from nexus_center.app import load_controller_class, register_optional_qml

    from nexus_software import service

    monkeypatch.setattr(service, "_REGISTERED", False)
    meta = {"id": "packages", "dir": str(REPO / "command-center/modules/packages"), "controller": "controller.py"}
    software_backend = load_controller_class(meta).__init__.__globals__["_software_backend"]
    assert software_backend(lambda *a: None) == (None, "")

    monkeypatch.setitem(sys.modules, "nexus_software.service", None)  # import fails like a missing package
    register_optional_qml()  # must not raise


@pytest.mark.skipif(not shutil.which("xvfb-run"), reason="needs xvfb-run")
def test_command_center_embeds_nexus_software(tmp_path):
    """Every Command Center page loads without QML warnings with the app catalogue embedded."""
    lists, icons = fixtures.write_dep11(tmp_path / "data", with_icons=False)
    (tmp_path / "cfg/nexusos").mkdir(parents=True)
    (tmp_path / "cfg/nexusos/software.json").write_text('{"online_extras": false}')  # no network in tests
    env = dict(
        os.environ,
        QT_QPA_PLATFORM="offscreen",
        NEXUS_SOFTWARE_DEP11=str(lists),
        NEXUS_SOFTWARE_ICONS=str(icons),
        XDG_CACHE_HOME=str(tmp_path / "c"),
        XDG_CONFIG_HOME=str(tmp_path / "cfg"),
        PYTHONPATH=os.pathsep.join(
            str(REPO / p) for p in ("command-center/backend", "command-center/frontend", "desktop-apps/nexus-software")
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
