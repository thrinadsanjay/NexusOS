"""Nexus Browser: storage, address bar, risky downloads, tracker rules, imports, passwords,
the QML controller, packaging, and a windowed smoke run against a local page."""

from __future__ import annotations

import configparser
import http.server
import io
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from nexus_browser import adblock, importers, lists, risk, search
from nexus_browser.adblock import Blocker
from nexus_browser.passwords import Vault, origin_of
from nexus_browser.store import BAR, OTHER, Store, host_of

HERE = Path(__file__).resolve().parents[1]
REPO = HERE.parents[1]


@pytest.fixture(autouse=True)
def browser_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_BROWSER_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("NEXUS_BROWSER_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("NEXUS_BROWSER_OFFLINE", "1")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()


@pytest.fixture
def store():
    s = Store()
    yield s
    s.close()


# address bar -------------------------------------------------------------------------------
def test_duckduckgo_is_the_default_and_google_is_available():
    assert search.DEFAULT_ENGINE == "duckduckgo"
    assert search.to_url("nexus os") == "https://duckduckgo.com/?q=nexus+os"
    assert search.to_url("nexus os", "google").startswith("https://www.google.com/search?q=nexus+os")
    ids = [e["id"] for e in search.engine_list()]
    assert ids[0] == "duckduckgo" and "google" in ids


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("kde.org", "https://kde.org"),
        ("https://kde.org/x", "https://kde.org/x"),
        ("localhost:8080", "http://localhost:8080"),
        ("192.168.1.1", "http://192.168.1.1"),
        ("router.lan", "https://router.lan"),
        ("/etc/hosts", "file:///etc/hosts"),
        ("what is kde", "https://duckduckgo.com/?q=what+is+kde"),
        ("python.org docs", "https://duckduckgo.com/?q=python.org+docs"),
    ],
)
def test_to_url(typed, expected):
    assert search.to_url(typed) == expected


def test_display_parts_dims_everything_after_the_host():
    assert search.display_parts("https://www.kde.org/news?a=1") == ("kde.org", "/news?a=1")
    assert search.display_parts("nexus://settings/privacy")[0] == "nexus://settings"


# risky downloads ---------------------------------------------------------------------------
def test_risky_downloads():
    assert "PDF" in risk.assess("report.pdf.exe", "https://example.com/report.pdf.exe")
    assert risk.assess("setup.sh", "https://example.com/setup.sh")
    assert risk.assess("photo.jpg", "http://example.com/photo.jpg")  # not encrypted
    assert risk.assess("photo.jpg", "https://example.com/photo.jpg") == ""
    assert risk.assess("notes.txt", "http://192.168.1.10/notes.txt") == ""  # home network


# storage -----------------------------------------------------------------------------------
def test_database_is_private(store):
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600


def test_settings_defaults_and_unknown_keys(store):
    assert store.setting("search_engine") == "duckduckgo"
    assert store.setting("block_trackers") is True
    store.set_setting("theme", "light")
    assert store.settings()["theme"] == "light"
    with pytest.raises(KeyError):
        store.set_setting("nope", 1)


def test_history_suggestions_and_top_sites(store):
    for _ in range(3):
        store.add_visit("https://github.com/", "GitHub")
    store.add_visit("https://kde.org/", "KDE")
    store.add_visit("nexus://settings", "Settings")  # internal pages are not history
    assert [h["url"] for h in store.history()][:2] == ["https://kde.org/", "https://github.com/"]
    assert not any(h["url"].startswith("nexus:") for h in store.history())
    store.add_bookmark("https://gitlab.com/", "GitLab")
    got = [s["url"] for s in store.suggest("git")]
    assert got[0] == "https://gitlab.com/" and "https://github.com/" in got  # bookmarks first
    store.pin("http://router.lan/", "Router")
    top = store.top_sites()
    assert top[0]["url"] == "http://router.lan/" and top[0]["pinned"]
    assert store.delete_history(since=0) >= 2 and store.history() == []


def test_bookmarks_folders_cannot_lose_the_roots(store):
    f = store.add_bookmark("", "Work", parent=OTHER, folder=True)
    b = store.add_bookmark("https://kde.org/", "KDE", parent=f)
    assert store.bookmark_of("https://kde.org/") == b
    store.remove_bookmark(f)
    assert store.bookmark_of("https://kde.org/") == 0
    store.remove_bookmark(BAR)
    assert {x["id"] for x in store.folders()} >= {BAR, OTHER}
    with pytest.raises(ValueError):
        store.add_bookmark("", "no url")


def test_site_permissions(store):
    assert store.site_settings("kde.org")["camera"] == "ask"
    store.set_site_setting("kde.org", "camera", "allow")
    store.set_site_setting("kde.org", "location", "block")
    assert store.site_settings("kde.org")["camera"] == "allow"
    assert store.sites_with_settings()[0]["host"] == "kde.org"
    with pytest.raises(ValueError):
        store.set_site_setting("kde.org", "camera", "sometimes")
    store.forget_site("kde.org")
    assert store.sites_with_settings() == []
    assert host_of("https://www.kde.org/x") == "kde.org"


def test_session_and_weekly_stats(store):
    store.save_session([{"url": "https://kde.org/", "title": "KDE", "pinned": True, "group": ""}])
    assert store.session()[0]["pinned"]
    store.count_blocked(40)
    store.add_visit("https://kde.org/")
    store.add_visit("http://neverssl.com/")
    st = store.week_stats()
    assert st["blocked"] == 40 and st["https_percent"] == 50


# tracker blocking --------------------------------------------------------------------------
RULES = """[Adblock Plus 2.0]
||tracker.example^
||cdn.example/ads/*$image
/pixel.gif$third-party
@@||tracker.example/consent.js
@@||trusted.example^$document
##.banner
"""


def test_filter_rules():
    b = Blocker.from_text(RULES)
    assert b.match("https://tracker.example/t.js", "https://news.test/")
    assert b.match("https://sub.tracker.example/t.js", "https://news.test/")
    assert not b.match("https://tracker.example/consent.js", "https://news.test/")  # exception
    assert b.match("https://cdn.example/ads/x.png", "https://a.test/", "image")
    assert not b.match("https://cdn.example/ads/x.js", "https://a.test/", "script")  # type option
    assert b.match("https://img.other/pixel.gif", "https://a.test/")
    assert not b.match("https://a.test/pixel.gif", "https://a.test/")  # first party
    assert not b.match("https://nottracker.example/x", "https://a.test/")  # host anchor
    assert not b.page_allowed("https://news.test/") and b.page_allowed("https://trusted.example/")
    assert adblock.registrable("a.b.example.co.uk") == "example.co.uk"


def test_builtin_list_blocks_well_known_trackers():
    b = Blocker.from_text(adblock.BUILTIN)
    assert b.match("https://www.google-analytics.com/analytics.js", "https://site.test/")
    assert b.match("https://connect.facebook.net/en_US/fbevents.js", "https://site.test/")
    assert not b.match("https://site.test/app.js", "https://site.test/")


def test_matching_is_fast_with_many_rules():
    text = (
        "\n".join(f"||ads{i}.example^" for i in range(20000)) + "\n" + "\n".join(f"/banner{i}/*" for i in range(5000))
    )
    b = Blocker.from_text(text)
    start = time.perf_counter()
    for i in range(2000):
        b.match(f"https://cdn{i}.site.test/static/app{i}.js", "https://site.test/", "script")
    assert time.perf_counter() - start < 1.0
    assert b.match("https://ads19999.example/x", "https://site.test/")


def test_list_update_rejects_non_lists_and_keeps_old_copy():
    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    assert lists.update(opener=lambda url, timeout: Resp(b"<html>captive portal</html>")) == 0
    assert lists.stale()
    good = b"[Adblock Plus 2.0]\n||fresh-tracker.example^\n"
    assert lists.update(opener=lambda url, timeout: Resp(good)) == len(lists.LISTS)
    assert not lists.stale()
    assert lists.load().match("https://fresh-tracker.example/x.js", "https://a.test/")

    def offline(url, timeout):
        raise OSError("offline")

    assert lists.update(opener=offline) == 0
    assert lists.load().match("https://fresh-tracker.example/x.js", "https://a.test/")


# imports -----------------------------------------------------------------------------------
def _firefox_profile(home: Path) -> None:
    base = home / ".mozilla/firefox"
    prof = base / "abc.default-release"
    prof.mkdir(parents=True)
    (base / "profiles.ini").write_text("[Profile0]\nName=default\nIsRelative=1\nPath=abc.default-release\n")
    con = sqlite3.connect(prof / "places.sqlite")
    con.executescript(
        "CREATE TABLE moz_places(id INTEGER PRIMARY KEY, url TEXT, title TEXT, visit_count INT, last_visit_date INT);"
        "CREATE TABLE moz_bookmarks(id INTEGER PRIMARY KEY, type INT, fk INT, parent INT, position INT, title TEXT);"
        "INSERT INTO moz_places VALUES (1, 'https://kde.org/', 'KDE', 5, 1700000000000000);"
        "INSERT INTO moz_places VALUES (2, 'place:sort=8', 'Recent', 0, 0);"
        "INSERT INTO moz_bookmarks VALUES (10, 1, 1, 3, 0, 'KDE home');"
        "INSERT INTO moz_bookmarks VALUES (11, 1, 2, 3, 1, 'Smart folder');"
    )
    con.commit()
    con.close()


def _chrome_profile(home: Path) -> None:
    prof = home / ".config/google-chrome/Default"
    prof.mkdir(parents=True)
    (prof / "Bookmarks").write_text(json.dumps({"roots": {
        "bookmark_bar": {"type": "folder", "children": [{"type": "url", "name": "GitHub", "url": "https://github.com/"}]},
        "other": {"type": "folder", "children": [{"type": "folder", "name": "Docs", "children": [
            {"type": "url", "name": "Python", "url": "https://docs.python.org/"}]}]},
    }}))  # fmt: skip
    con = sqlite3.connect(prof / "History")
    con.executescript(
        "CREATE TABLE urls(id INTEGER PRIMARY KEY, url TEXT, title TEXT, visit_count INT, last_visit_time INT);"
        "INSERT INTO urls VALUES (1, 'https://github.com/', 'GitHub', 9, 13350000000000000);"
    )
    con.commit()
    con.close()


def test_imports_from_firefox_and_chrome(store, tmp_path):
    home = tmp_path / "home"
    _firefox_profile(home)
    _chrome_profile(home)
    assert {s["id"] for s in importers.available()} == {"firefox", "chrome"}
    got = importers.import_from(store, "firefox")
    assert got == {"bookmarks": 1, "history": 1}
    got = importers.import_from(store, "chrome")
    assert got["bookmarks"] == 2 and got["history"] == 1
    assert store.bookmark_of("https://github.com/") in {b["id"] for b in store.bookmarks(BAR)}
    assert store.bookmark_of("https://kde.org/")
    assert importers.import_from(store, "chrome")["bookmarks"] == 0  # no duplicates
    visits = {h["url"]: h for h in store.history()}
    assert visits["https://kde.org/"]["visits"] == 5
    assert abs(visits["https://github.com/"]["last_visit"] - (13350000000000000 / 1e6 - 11644473600)) < 1
    with pytest.raises(ValueError):
        importers.import_from(store, "netscape")


# passwords ---------------------------------------------------------------------------------
def test_vault_keeps_passwords_out_of_the_browser_files(store):
    backend: list = []
    v = Vault(backend=backend)
    assert v.available()
    v.save("https://accounts.example.com/login?next=/", "sam", "correct horse")
    v.save("https://accounts.example.com/other", "sam", "battery staple")  # replaces
    assert v.count() == 1 and v.logins("https://accounts.example.com/x")[0]["password"] == "battery staple"
    assert v.all_logins() == [{"origin": "https://accounts.example.com", "username": "sam"}]
    assert v.logins("https://evil.example.net/") == []
    assert origin_of("http://a.test:8080/p") == "http://a.test:8080"
    n = v.import_csv("name,url,username,password\nKDE,https://kde.org/login,kim,pw1\nbad,,x,y\n")
    assert n == 1 and v.count() == 2
    v.remove("https://kde.org", "kim")
    assert v.count() == 1
    raw = store.path.read_bytes() + b"".join(p.read_bytes() for p in store.path.parent.glob("*"))
    assert b"battery staple" not in raw and b"pw1" not in raw


# controller --------------------------------------------------------------------------------
@pytest.fixture
def controller(qapp):
    from nexus_browser.browser import Browser

    b = Browser(vault=Vault(backend=[]))
    yield b
    b._tick.stop()  # no timer may fire into a closed store after the test
    b.store.close()
    b.deleteLater()
    qapp.processEvents()


@pytest.fixture(scope="module")
def qapp(qt_core_app):
    pytest.importorskip("PySide6.QtWebEngineCore")
    return qt_core_app


def _settle(app, seconds=1.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)


def test_controller_settings_and_address_bar(controller):
    b = controller
    assert b.engineName == "DuckDuckGo"
    b.setSetting("search_engine", "google")
    assert b.engineName == "Google" and b.toUrl("kde plasma").startswith("https://www.google.com/")
    b.setSetting("zoom", "1.25")
    assert b.settings["zoom"] == 1.25
    b.setSetting("theme", "light")
    assert b.theme == "light" and not b.dark
    assert b.suggest("kde")[0]["kind"] == "search"
    first = b.suggest("kde.org")[0]
    assert first["kind"] == "go" and first["url"] == "https://kde.org"


def test_controller_bookmarks_permissions_and_trackers(controller):
    b = controller
    bid = b.toggleBookmark("https://kde.org/", "KDE")
    assert bid and b.bookmarkOf("https://kde.org/") == bid and b.bookmarksBar[0]["title"] == "KDE"
    assert b.toggleBookmark("https://kde.org/", "KDE") == 0
    b.setSiteSetting("https://kde.org/", "camera", "allow")
    assert b.permission("https://kde.org/call", "camera") == "allow"
    assert b.permission("https://kde.org/call", "microphone") == "ask"
    b.setSiteSetting("https://kde.org/", "trackers", "allow")
    assert "kde.org" in b.allowed_sites and b.siteSettings("https://kde.org/")["trackers"] == "allow"
    b.forgetSite("kde.org")
    assert "kde.org" not in b.allowed_sites


def test_login_messages_need_the_session_nonce(controller, qapp):
    b = controller
    _settle(qapp, 0.5)
    assert b.passwordsAvailable
    forged = 'nexus-login:wrong:{"u":"sam","p":"x"}'
    assert not b.loginSubmitted("https://a.test/login", forged)
    good = f"nexus-login:{b.nonce}:" + json.dumps({"u": "sam", "p": "s3cret"})
    assert b.loginSubmitted("https://a.test/login", good)
    assert b.pendingLoginUser("https://a.test/") == "sam"
    b.answerSaveLogin("https://a.test/login", "save")
    assert b.loginsFor("https://a.test/") == ["sam"]
    assert "s3cret" in b.fillScript("https://a.test/", "sam")
    assert b.fillScript("https://b.test/", "sam") == ""  # other sites get nothing
    assert "__NONCE__" not in b.login_script() and b.nonce in b.login_script()
    good2 = f"nexus-login:{b.nonce}:" + json.dumps({"u": "kim", "p": "pw"})
    assert b.loginSubmitted("https://c.test/", good2)
    b.answerSaveLogin("https://c.test/", "never")
    assert not b.loginSubmitted("https://c.test/", good2)


def test_downloads_folder_and_unique_names(tmp_path):
    from nexus_browser.netutil import _unique

    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "b.exe.held").write_text("x")
    assert _unique(tmp_path, "a.txt").name == "a (2).txt"
    assert _unique(tmp_path, "b.exe").name == "b (2).exe"
    assert _unique(tmp_path, "../../etc/passwd").parent == tmp_path


def test_interceptor_local_hosts():
    from nexus_browser.netutil import is_local_host

    assert is_local_host("192.168.1.4") and is_local_host("router.lan") and is_local_host("localhost")
    assert not is_local_host("kde.org") and not is_local_host("8.8.8.8")


# packaging ---------------------------------------------------------------------------------
def _desktop() -> configparser.SectionProxy:
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    cp.read(HERE / "org.nexusos.Browser.desktop")
    return cp


def test_desktop_entry():
    cp = _desktop()
    entry = cp["Desktop Entry"]
    assert entry["Exec"] == "nexus-browser %U" and entry["Icon"] == "nexus-browser"
    assert "x-scheme-handler/https" in entry["MimeType"] and "WebBrowser" in entry["Categories"]
    assert cp["Desktop Action private-window"]["Exec"] == "nexus-browser --private"
    assert (REPO / "branding/icons/nexus-browser.svg").is_file()


def test_package_wiring():
    assets = (REPO / "packages/nexus-browser/assets.txt").read_text().split()
    for src in assets[0::2]:
        assert (REPO / src).exists(), src
    assert "nexus-browser" in (REPO / "scripts/package/build-deb.sh").read_text()
    manifest = (REPO / "manifests/desktop.yaml").read_text()
    assert "- nexus-browser" in manifest and "falkon" not in manifest.lower().split("notes:")[0]
    control = (REPO / "packages/nexus-browser/debian/control").read_text()
    for dep in ("python3-pyside6.qtwebenginequick", "qml6-module-qtwebengine", "python3-secretstorage"):
        assert dep in control


def test_qml_module_lists_its_files():
    qmldir = (HERE / "qml/NexusBrowser/qmldir").read_text()
    for line in qmldir.splitlines():
        parts = line.split()
        if parts and parts[-1].endswith(".qml"):
            assert (HERE / "qml/NexusBrowser" / parts[-1]).is_file(), parts[-1]


# windowed smoke run ------------------------------------------------------------------------
@pytest.fixture
def local_site(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>Local test page</title>"
        '<script src="https://www.google-analytics.com/analytics.js"></script><h1>Hello</h1>'
    )
    handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)  # noqa: E731
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.RequestHandlerClass.log_message = lambda *a: None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()


@pytest.mark.gui
def test_opens_a_page_and_blocks_its_tracker(tmp_path, local_site):
    pytest.importorskip("PySide6.QtWebEngineQuick")
    runner: list[str] = []
    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        if not shutil.which("xvfb-run"):
            pytest.skip("needs a display or xvfb-run")
        runner = ["xvfb-run", "-a", "-s", "-screen 0 1280x800x24"]
    env = dict(os.environ, PYTHONPATH=str(HERE))
    env.pop("QT_QPA_PLATFORM", None)
    if os.geteuid() == 0:  # Chromium refuses to sandbox as root: CI containers only
        env["QTWEBENGINE_CHROMIUM_FLAGS"] = "--no-sandbox"
    shot = tmp_path / "shot.png"
    out = subprocess.run(
        [*runner, sys.executable, "-m", "nexus_browser", "--smoke", "--smoke-seconds", "6", "--screenshot", str(shot), local_site],
        capture_output=True, text=True, timeout=120, env=env, cwd=HERE, check=False,
    )  # fmt: skip
    assert "{" in out.stdout, out.stderr[-3000:]
    report = json.loads(out.stdout[out.stdout.index("{") :])
    assert report["windows"] == 1 and report["title"].startswith("Local test page"), report
    assert report["blocked"] >= 1, report
    assert [w for w in report["warnings"] if "WebEngineProfilePrototype" not in w] == []
    assert shot.stat().st_size > 10000
    assert out.returncode == 0, out.stderr[-2000:]


@pytest.mark.gui
def test_passkey_request_shows_the_dialog_and_cancel_ends_it(tmp_path):
    """Qt WebEngine leaves WebAuthn prompts to the browser: without the dialog a site's passkey
    request waited forever (GitHub's "Waiting for input from browser interaction")."""
    pytest.importorskip("PySide6.QtWebEngineQuick")
    runner: list[str] = []
    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        if not shutil.which("xvfb-run"):
            pytest.skip("needs a display or xvfb-run")
        runner = ["xvfb-run", "-a", "-s", "-screen 0 1280x800x24"]
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>Passkey test</title><script>"
        "navigator.credentials.create({publicKey: {challenge: new Uint8Array(32), rp: {name: 'Test'},"
        " user: {id: new Uint8Array(16), name: 'test-user', displayName: 'Test'},"
        " pubKeyCredParams: [{type: 'public-key', alg: -7}], timeout: 60000}})"
        ".then(() => document.title = 'created', e => document.title = 'rejected: ' + e.name);</script>"
    )
    handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)  # noqa: E731
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.RequestHandlerClass.log_message = lambda *a: None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    harness = tmp_path / "harness.py"
    harness.write_text(
        "import json\n"
        "from PySide6.QtCore import QMetaObject, QObject, QTimer\n"
        "held = []\n"
        "def find():\n"
        "    for w in app.topLevelWindows():\n"
        "        d = w.findChild(QObject, 'passkeyDialog')\n"
        "        if d is not None:\n"
        "            held[:] = [w, d]\n"
        "            return d\n"
        "def cancel():\n"
        "    d = find()\n"
        "    print('BEFORE ' + json.dumps({'visible': bool(d.property('visible'))}), flush=True)\n"
        "    QMetaObject.invokeMethod(d, 'cancelRequest')\n"
        "def after():\n"
        "    d = find()\n"
        "    print('AFTER ' + json.dumps({'visible': bool(d.property('visible'))}), flush=True)\n"
        "QTimer.singleShot(5000, cancel)\n"
        "QTimer.singleShot(8000, after)\n"
    )
    env = dict(os.environ, PYTHONPATH=str(HERE))
    env.pop("QT_QPA_PLATFORM", None)
    if os.geteuid() == 0:
        env["QTWEBENGINE_CHROMIUM_FLAGS"] = "--no-sandbox"
    url = f"http://localhost:{server.server_address[1]}/"  # WebAuthn refuses IP addresses as the site
    try:
        out = subprocess.run(
            [*runner, sys.executable, "-m", "nexus_browser", "--smoke", "--smoke-seconds", "10", "--harness", str(harness), url],
            capture_output=True, text=True, timeout=120, env=env, cwd=HERE, check=False,
        )  # fmt: skip
    finally:
        server.shutdown()
    lines = {
        line.split(" ", 1)[0]: json.loads(line.split(" ", 1)[1])
        for line in out.stdout.splitlines()
        if line.startswith(("BEFORE ", "AFTER "))
    }
    assert lines.get("BEFORE") == {"visible": True}, out.stdout[-2000:] + out.stderr[-2000:]
    assert lines.get("AFTER") == {"visible": False}
    report = json.loads(out.stdout[out.stdout.index('{"windows"') :])
    assert report["title"].startswith("rejected: NotAllowedError"), report  # the site hears "cancelled"
    assert [w for w in report["warnings"] if "WebEngineProfilePrototype" not in w] == [], report
