"""The QML-facing browser controller: settings, bookmarks, history, permissions, downloads,
passwords, tracker blocking and imports. One instance per process, shared by all windows."""

from __future__ import annotations

import contextlib
import os
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWebEngineCore import QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor

from nexus_browser import importers, lists, nexus_apps, risk, search
from nexus_browser.adblock import Blocker, registrable
from nexus_browser.passwords import Vault, origin_of
from nexus_browser.store import PERMISSIONS, Store, cache_dir, host_of

DESKTOP_ID = "org.nexusos.Browser.desktop"
ACCENTS = ["#31C6BD", "#3A9BEA", "#8A6FD1", "#D96BB0", "#F08A3C", "#3DBE7A"]
_RT = QWebEngineUrlRequestInfo.ResourceType
RESOURCE_TYPES = {
    _RT.ResourceTypeScript: "script", _RT.ResourceTypeImage: "image", _RT.ResourceTypeStylesheet: "stylesheet",
    _RT.ResourceTypeXhr: "xmlhttprequest", _RT.ResourceTypeSubFrame: "subdocument", _RT.ResourceTypeMedia: "media",
    _RT.ResourceTypeFontResource: "font", _RT.ResourceTypeObject: "object", _RT.ResourceTypePing: "ping",
    _RT.ResourceTypeMainFrame: "document", _RT.ResourceTypeWebSocket: "websocket",
}  # fmt: skip
_LOCAL_SUFFIXES = (".local", ".lan", ".home.arpa", ".internal", ".test", ".localhost")


def is_local_host(host: str) -> bool:
    if host in ("localhost", "") or host.endswith(_LOCAL_SUFFIXES):
        return True
    parts = host.split(".")
    if len(parts) == 4 and all(p.isdigit() for p in parts):
        a, b = int(parts[0]), int(parts[1])
        return a in (10, 127) or (a == 192 and b == 168) or (a == 172 and 16 <= b <= 31) or (a == 169 and b == 254)
    return ":" in host  # IPv6 literal: leave alone


class Interceptor(QWebEngineUrlRequestInterceptor):
    """Runs on the network thread: blocks trackers, adds DNT/GPC, upgrades http navigations."""

    def __init__(self, browser: Browser, private: bool = False) -> None:
        super().__init__()
        self.browser = browser
        self.private = private

    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:
        b = self.browser
        url = info.requestUrl().toString()
        page = info.firstPartyUrl().toString()
        if b.dnt:
            info.setHttpHeader(b"DNT", b"1")
            info.setHttpHeader(b"Sec-GPC", b"1")
        rtype = RESOURCE_TYPES.get(info.resourceType(), "other")
        if rtype == "document":
            if b.https_upgrade and url.startswith("http://"):
                host = host_of(url)
                if not is_local_host(host) and host not in b.https_failed:
                    info.redirect(QUrl("https://" + url[7:]))
            return
        page_host = host_of(page)
        if not b.block_trackers or (page_host and page_host in b.allowed_sites):
            return
        blocker = b.blocker
        if blocker is None or (page and b.page_allowed(page, blocker)):
            return
        if blocker.match(url, page, rtype) is not None:
            info.block(True)
            b.note_blocked(page_host)


class Browser(QObject):
    settingsChanged = Signal()
    bookmarksChanged = Signal()
    historyChanged = Signal()
    downloadsChanged = Signal()
    blockedChanged = Signal()
    appsChanged = Signal()
    siteSettingsChanged = Signal()
    cookiesChanged = Signal()
    passwordsChanged = Signal()
    importsChanged = Signal()
    message = Signal(str)
    openUrlsRequested = Signal(list, bool)  # urls, new window
    _blockedTick = Signal()
    _listsLoaded = Signal(object)
    _appsLoaded = Signal(object)
    _importDone = Signal(str)

    def __init__(self, store: Store | None = None, vault: Vault | None = None, nexus_dark: bool = True) -> None:
        super().__init__()
        self.store = store or Store()
        self.vault = vault or Vault()
        self._nexus_dark = nexus_dark
        self._s = self.store.settings()
        self.blocker: Blocker | None = Blocker.from_text(__import__("nexus_browser.adblock").adblock.BUILTIN)
        self._page_allow_cache: dict[str, bool] = {}
        self.blocked: dict[str, int] = {}
        self._blocked_new = 0
        self.https_failed: set[str] = set()
        self.allowed_sites: set[str] = {
            s["host"] for s in self.store.sites_with_settings() if s["settings"].get("trackers") == "allow"
        }
        self.nonce = secrets.token_hex(12)  # authenticates login messages from our isolated script world
        self._pending_logins: dict[str, dict[str, str]] = {}
        self._cookies: dict[str, dict[tuple[str, str, str], int]] = {}
        self._cookie_stores: list[Any] = []
        self._downloads: dict[int, dict[str, Any]] = {}
        self._dl_objects: dict[int, Any] = {}
        self._apps: list[dict[str, Any]] = []
        self._passwords_available: bool | None = None
        self._password_count = 0
        self._import_sources: list[dict[str, Any]] | None = None
        self._is_default: bool | None = None
        self._apply_flags()
        self._blockedTick.connect(self._flush_blocked)
        self._listsLoaded.connect(self._set_blocker)
        self._appsLoaded.connect(self._set_apps)
        self._importDone.connect(self._import_finished)
        self._tick = QTimer(self, interval=1000, timeout=self._flush_blocked)
        self._tick.start()
        threading.Thread(target=self._load_lists, daemon=True).start()
        self.refreshApps()
        self._check_vault()

    # cached flags read on the network thread ------------------------------------------------
    def _apply_flags(self) -> None:
        s = self._s
        self.dnt = bool(s["do_not_track"])
        self.block_trackers = bool(s["block_trackers"])
        self.https_upgrade = bool(s["https_upgrade"])

    def page_allowed(self, page: str, blocker: Blocker) -> bool:
        cached = self._page_allow_cache.get(page)
        if cached is None:
            cached = blocker.page_allowed(page)
            if len(self._page_allow_cache) > 500:
                self._page_allow_cache.clear()
            self._page_allow_cache[page] = cached
        return cached

    def note_blocked(self, page_host: str) -> None:  # network thread
        self.blocked[page_host] = self.blocked.get(page_host, 0) + 1
        self._blocked_new += 1

    @Slot()
    def _flush_blocked(self) -> None:
        if self._blocked_new:
            n, self._blocked_new = self._blocked_new, 0
            self.store.count_blocked(n)
            self.blockedChanged.emit()

    @Slot(str, result=int)
    def blockedFor(self, url: str) -> int:
        return self.blocked.get(host_of(url), 0)

    @Slot(str)
    def resetBlocked(self, url: str) -> None:
        self.blocked.pop(host_of(url), None)
        self.blockedChanged.emit()

    def _load_lists(self) -> None:
        try:
            self._listsLoaded.emit(lists.load())
            fetch = self._s["block_trackers"] and lists.stale() and not os.environ.get("NEXUS_BROWSER_OFFLINE")
            if fetch and lists.update():
                self.store.set_setting("adblock_updated", time.time())
                self._listsLoaded.emit(lists.load())
        except Exception as exc:
            self._listsLoaded.emit(None)
            self.message.emit(f"Tracker lists could not be loaded: {exc}")

    @Slot(object)
    def _set_blocker(self, blocker: Blocker | None) -> None:
        if blocker is not None:
            self.blocker = blocker
            self._page_allow_cache.clear()
            self.settingsChanged.emit()

    @Slot()
    def updateLists(self) -> None:
        def work() -> None:
            n = lists.update()
            if n:
                self.store.set_setting("adblock_updated", time.time())
            self._listsLoaded.emit(lists.load())
            self.message.emit("Tracker lists updated" if n else "Could not reach easylist.to")

        threading.Thread(target=work, daemon=True).start()

    def _rule_count(self) -> int:
        return self.blocker.count if self.blocker else 0

    def _filter_info(self) -> str:
        updated = float(self._s.get("adblock_updated") or 0)
        when = time.strftime("%d %b", time.localtime(updated)) if updated else "not yet downloaded"
        return f"{self._rule_count():,} rules · EasyList and EasyPrivacy · updated {when}"

    filterInfo = Property(str, _filter_info, notify=settingsChanged)

    ruleCount = Property(int, _rule_count, notify=settingsChanged)

    # settings ------------------------------------------------------------------------------
    def _settings(self) -> dict[str, Any]:
        return dict(self._s)

    settings = Property("QVariantMap", _settings, notify=settingsChanged)

    @Slot(str, "QVariant")
    def setSetting(self, key: str, value: Any) -> None:
        if key not in self._s:
            return
        if isinstance(self._s[key], bool):
            value = bool(value)
        elif isinstance(self._s[key], int) and not isinstance(self._s[key], bool):
            value = int(value)
        elif isinstance(self._s[key], float):
            value = float(value)
        self.store.set_setting(key, value)
        self._s[key] = value
        self._apply_flags()
        self.settingsChanged.emit()

    def _theme(self) -> str:
        t = self._s["theme"]
        return ("dark" if self._nexus_dark else "light") if t == "system" else t

    theme = Property(str, _theme, notify=settingsChanged)
    dark = Property(bool, lambda s: s._theme() in ("dark", "contrast"), notify=settingsChanged)
    accents = Property("QVariantList", lambda s: ACCENTS, constant=True)
    engines = Property("QVariantList", lambda s: search.engine_list(), constant=True)
    engineName = Property(
        str,
        lambda s: search.ENGINES.get(s._s["search_engine"], search.ENGINES["duckduckgo"])[0],
        notify=settingsChanged,
    )

    @Slot(str, result=str)
    def toUrl(self, text: str) -> str:
        return search.to_url(text, self._s["search_engine"])

    @Slot(str, result="QVariantList")
    def displayParts(self, url: str) -> list[str]:
        return list(search.display_parts(url))

    @Slot(str, result=str)
    def hostOf(self, url: str) -> str:
        return host_of(url)

    @Slot(str, result="QVariantList")
    def suggest(self, text: str) -> list[dict[str, Any]]:
        out = self.store.suggest(text, 6)
        t = text.strip()
        if t:
            target = search.to_url(t, self._s["search_engine"])
            if target.startswith(search.ENGINES[self._s["search_engine"]][1].split("{q}")[0][:20]):
                out.insert(0, {"title": t, "url": target, "kind": "search"})
            else:
                out.insert(0, {"title": target, "url": target, "kind": "go"})
        return out[:7]

    # history ------------------------------------------------------------------------------
    @Slot(str, str)
    def addVisit(self, url: str, title: str) -> None:
        self.store.add_visit(url, title)
        self.historyChanged.emit()

    @Slot(str, str)
    def setTitle(self, url: str, title: str) -> None:
        self.store.set_title(url, title)

    @Slot(str, result="QVariantList")
    def history(self, query: str) -> list[dict[str, Any]]:
        return self.store.history(query)

    @Slot(str)
    def deleteHistory(self, url: str) -> None:
        self.store.delete_history(url=url)
        self.historyChanged.emit()

    @Slot(str)
    def clearHistory(self, span: str) -> None:
        since = {"hour": time.time() - 3600, "day": time.time() - 86400, "week": time.time() - 7 * 86400}.get(span)
        self.store.delete_history(since=since)
        self.historyChanged.emit()

    def _top_sites(self) -> list[dict[str, Any]]:
        return self.store.top_sites(8)

    topSites = Property("QVariantList", _top_sites, notify=historyChanged)

    @Slot(str, str)
    def pin(self, url: str, title: str) -> None:
        self.store.pin(url, title)
        self.historyChanged.emit()

    @Slot(str)
    def unpin(self, url: str) -> None:
        self.store.unpin(url)
        self.historyChanged.emit()

    def _stats(self) -> dict[str, Any]:
        return self.store.week_stats() | {"passwords": self._password_count}

    stats = Property("QVariantMap", _stats, notify=blockedChanged)

    # bookmarks ----------------------------------------------------------------------------
    @Slot(str, result=int)
    def bookmarkOf(self, url: str) -> int:
        return self.store.bookmark_of(url)

    @Slot(str, str, result=int)
    def toggleBookmark(self, url: str, title: str) -> int:
        bid = self.store.bookmark_of(url)
        if bid:
            self.store.remove_bookmark(bid)
            bid = 0
        elif url and not url.startswith("nexus://newtab"):
            bid = self.store.add_bookmark(url, title or url)
        self.bookmarksChanged.emit()
        return bid

    @Slot(int, str, str, int)
    def editBookmark(self, bid: int, title: str, url: str, parent: int) -> None:
        self.store.update_bookmark(bid, title=title, url=url or None, parent=parent or None)
        self.bookmarksChanged.emit()

    @Slot(int)
    def removeBookmark(self, bid: int) -> None:
        self.store.remove_bookmark(bid)
        self.bookmarksChanged.emit()

    @Slot(str, result=int)
    def addFolder(self, title: str) -> int:
        bid = self.store.add_bookmark("", title or "New folder", folder=True)
        self.bookmarksChanged.emit()
        return bid

    def _bar(self) -> list[dict[str, Any]]:
        return self.store.bookmarks()

    bookmarksBar = Property("QVariantList", _bar, notify=bookmarksChanged)

    @Slot(int, result="QVariantList")
    def bookmarksIn(self, parent: int) -> list[dict[str, Any]]:
        return self.store.bookmarks(parent)

    @Slot(str, result="QVariantList")
    def allBookmarks(self, query: str) -> list[dict[str, Any]]:
        return self.store.all_bookmarks(query)

    folders = Property("QVariantList", lambda s: s.store.folders(), notify=bookmarksChanged)

    # site settings and permissions --------------------------------------------------------
    @Slot(str, result="QVariantMap")
    def siteSettings(self, url: str) -> dict[str, Any]:
        host = host_of(url)
        out: dict[str, Any] = dict(self.store.site_settings(host))
        out["trackers"] = "allow" if host in self.allowed_sites else "block"
        out["zoom"] = float(self.store.site_setting(host, "zoom", "0") or 0)
        return out

    @Slot(str, str, str)
    def setSiteSetting(self, url: str, key: str, value: str) -> None:
        host = host_of(url) or url
        if key == "trackers":
            if value == "allow":
                self.allowed_sites.add(host)
                self.store.set_site_setting(host, "trackers", "allow")
            else:
                self.allowed_sites.discard(host)
                self.store._q("DELETE FROM site_settings WHERE host=? AND key='trackers'", (host,))
        elif key == "zoom":
            self.store.set_site_setting(host, "zoom", value)
        elif key in PERMISSIONS:
            self.store.set_site_setting(host, key, value)
        self.siteSettingsChanged.emit()

    @Slot(str, str, result=str)
    def permission(self, url: str, key: str) -> str:
        return self.store.site_setting(host_of(url), key) if key in PERMISSIONS else "ask"

    def _sites(self) -> list[dict[str, Any]]:
        return self.store.sites_with_settings()

    sites = Property("QVariantList", _sites, notify=siteSettingsChanged)

    @Slot(str)
    def forgetSite(self, host: str) -> None:
        self.store.forget_site(host)
        self.allowed_sites.discard(host)
        self.siteSettingsChanged.emit()

    @Slot(str)
    def httpsFailed(self, url: str) -> None:
        self.https_failed.add(host_of(url))

    # cookies ------------------------------------------------------------------------------
    def attach_cookie_store(self, store: Any, private: bool) -> None:
        self._cookie_stores.append((store, private))
        store.cookieAdded.connect(lambda c, p=private: self._cookie(c, True, p))
        store.cookieRemoved.connect(lambda c, p=private: self._cookie(c, False, p))
        store.loadAllCookies()

    def _cookie(self, cookie: Any, added: bool, private: bool) -> None:
        domain = cookie.domain().lstrip(".").lower()
        key = (bytes(cookie.name()).decode(errors="replace"), domain, cookie.path())
        bucket = self._cookies.setdefault(registrable(domain) + ("#p" if private else ""), {})
        if added:
            bucket[key] = len(bytes(cookie.name())) + len(bytes(cookie.value()))
        else:
            bucket.pop(key, None)
        self.cookiesChanged.emit()

    @Slot(str, bool, result="QVariantMap")
    def cookiesFor(self, url: str, private: bool) -> dict[str, int]:
        bucket = self._cookies.get(registrable(host_of(url)) + ("#p" if private else ""), {})
        return {"count": len(bucket), "bytes": sum(bucket.values())}

    @Slot(str, bool)
    def clearCookies(self, url: str, private: bool) -> None:
        site = registrable(host_of(url))
        for store, is_private in self._cookie_stores:
            if is_private != private:
                continue
            for name, domain, path in list(self._cookies.get(site + ("#p" if private else ""), {})):
                from PySide6.QtNetwork import QNetworkCookie

                c = QNetworkCookie(name.encode(), b"")
                c.setDomain(domain)
                c.setPath(path)
                for scheme in ("https", "http"):
                    store.deleteCookie(c, QUrl(f"{scheme}://{domain}{path}"))
        self._cookies.pop(site + ("#p" if private else ""), None)
        self.cookiesChanged.emit()
        self.message.emit(f"Cookies for {site} cleared")

    # downloads ----------------------------------------------------------------------------
    downloadDir = Property(str, lambda s: str(s._download_dir()), notify=settingsChanged)

    @Slot()
    def openDownloadsFolder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._download_dir())))

    def _download_dir(self) -> Path:
        custom = self._s["download_dir"]
        if custom:
            return Path(custom)
        try:
            got = subprocess.run(
                ["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True, timeout=3, check=False
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            got = ""
        return Path(got) if got and got != os.path.expanduser("~") else Path.home() / "Downloads"

    @Slot(QObject, str)
    def startDownload(self, request: Any, page_url: str) -> None:
        """Called from QML's WebEngineProfile.onDownloadRequested: decide where it goes and accept."""
        name = request.property("downloadFileName") or "download"
        url = request.property("url").toString()
        warning = risk.assess(name, url, page_url)
        final_dir = self._download_dir()
        final_dir.mkdir(parents=True, exist_ok=True)
        # Risky files go to a private quarantine folder first; "Keep" moves them to Downloads.
        target_dir = cache_dir() / "quarantine" if warning else final_dir
        target_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        unique = _unique(target_dir, name) if not warning else _unique(final_dir, name)
        request.setProperty("downloadDirectory", str(target_dir))
        request.setProperty("downloadFileName", unique.name if not warning else unique.name + ".held")
        did = self.store.add_download(url, str(unique), warning)
        self._downloads[did] = {
            "id": did, "name": unique.name, "path": str(unique), "url": url, "risk": warning, "state": "progress",
            "received": 0, "total": 0, "speed": 0.0,
            "held": str(target_dir / (unique.name + ".held")) if warning else "",
        }  # fmt: skip
        self._dl_objects[did] = request
        last = {"t": time.monotonic(), "b": 0}

        def progress() -> None:
            d = self._downloads.get(did)
            if d is None:
                return
            rec = int(request.property("receivedBytes") or 0)
            now = time.monotonic()
            if now - last["t"] >= 0.5:
                d["speed"] = (rec - last["b"]) / (now - last["t"])
                last.update(t=now, b=rec)
            d["received"], d["total"] = rec, int(request.property("totalBytes") or 0)
            self.downloadsChanged.emit()

        def finished() -> None:
            d = self._downloads.get(did)
            if d is None:
                return
            st = _enum_int(request.property("state"))  # 2 completed, 3 cancelled, 4 interrupted
            d["state"] = {2: "held" if d["risk"] else "done", 3: "cancelled", 4: "failed"}.get(st, "failed")
            if d["state"] == "failed":
                d["error"] = str(request.property("interruptReasonString") or "")
            self.store.finish_download(did, d["state"], int(request.property("receivedBytes") or 0))
            self.downloadsChanged.emit()

        request.receivedBytesChanged.connect(progress)
        request.isFinishedChanged.connect(finished)
        request.accept()
        self.downloadsChanged.emit()
        self.message.emit(f"Downloading {unique.name}" if not warning else f"Check {unique.name} before keeping it")

    def _download_list(self) -> list[dict[str, Any]]:
        live = sorted(self._downloads.values(), key=lambda d: -d["id"])
        ids = {d["id"] for d in live}
        old = [
            {"id": r["id"], "name": Path(r["path"]).name, "path": r["path"], "url": r["url"], "risk": r["risk"],
             "state": r["state"] if r["state"] != "progress" else "failed", "received": r["size"], "total": r["size"],
             "speed": 0.0, "held": ""}
            for r in self.store.downloads(50) if r["id"] not in ids
        ]  # fmt: skip
        out = live + old
        for d in out:
            d["exists"] = Path(d["path"]).exists()
        return out

    downloads = Property("QVariantList", _download_list, notify=downloadsChanged)
    activeDownloads = Property(
        int, lambda s: sum(1 for d in s._downloads.values() if d["state"] == "progress"), notify=downloadsChanged
    )

    @Slot(int)
    def cancelDownload(self, did: int) -> None:
        req = self._dl_objects.get(did)
        if req is not None:
            req.cancel()

    @Slot(int)
    def keepDownload(self, did: int) -> None:
        d = self._downloads.get(did)
        if not d or d["state"] != "held":
            return
        final = _unique(Path(d["path"]).parent, d["name"])
        shutil.move(d["held"], final)
        d.update(state="done", path=str(final), risk="", held="")
        self.store.finish_download(did, "done", d["received"])
        self.store._q("UPDATE downloads SET path=?, risk='' WHERE id=?", (str(final), did))
        self.downloadsChanged.emit()

    @Slot(int)
    def discardDownload(self, did: int) -> None:
        d = self._downloads.get(did)
        if not d:
            return
        if d.get("held"):
            with contextlib.suppress(OSError):
                os.unlink(d["held"])
        d["state"] = "discarded"
        self.store.finish_download(did, "discarded", 0)
        self.downloadsChanged.emit()

    @Slot(int)
    def openDownload(self, did: int) -> None:
        d = self._downloads.get(did) or next((x for x in self._download_list() if x["id"] == did), None)
        if d and d["state"] == "done" and not d.get("risk"):
            QDesktopServices.openUrl(QUrl.fromLocalFile(d["path"]))

    @Slot(int)
    def showDownload(self, did: int) -> None:
        d = next((x for x in self._download_list() if x["id"] == did), None)
        if d:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(d["path"]).parent)))

    @Slot()
    def clearDownloads(self) -> None:
        self._downloads = {k: v for k, v in self._downloads.items() if v["state"] in ("progress", "held")}
        self.store.clear_downloads()
        self.downloadsChanged.emit()

    # passwords (KDE Wallet) ---------------------------------------------------------------
    def _check_vault(self) -> None:
        def work() -> None:
            self._passwords_available = self.vault.available()
            self._password_count = self.vault.count() if self._passwords_available else 0
            self.passwordsChanged.emit()

        threading.Thread(target=work, daemon=True).start()

    passwordsAvailable = Property(bool, lambda s: bool(s._passwords_available), notify=passwordsChanged)
    passwordCount = Property(int, lambda s: s._password_count, notify=passwordsChanged)

    @Slot(str, str, result=bool)
    def loginSubmitted(self, page_url: str, message: str) -> bool:
        """A login form was submitted (message from our isolated script); True to offer saving."""
        import json

        if not self._s["save_passwords"] or not self._passwords_available:
            return False
        prefix = f"nexus-login:{self.nonce}:"
        if not message.startswith(prefix):
            return False
        try:
            data = json.loads(message[len(prefix) :])
        except ValueError:
            return False
        origin = origin_of(page_url)
        user, pw = str(data.get("u", ""))[:256], str(data.get("p", ""))[:1024]
        if not origin or not pw or self.store.site_setting(host_of(page_url), "passwords", "") == "never":
            return False
        if any(x["username"] == user and x["password"] == pw for x in self.vault.logins(page_url)):
            return False
        self._pending_logins[origin] = {"u": user, "p": pw}
        return True

    @Slot(str, result=str)
    def pendingLoginUser(self, page_url: str) -> str:
        return self._pending_logins.get(origin_of(page_url), {}).get("u", "")

    @Slot(str, str)
    def answerSaveLogin(self, page_url: str, answer: str) -> None:
        """answer: save | never | later. The password is dropped from memory either way."""
        pending = self._pending_logins.pop(origin_of(page_url), None)
        if answer == "save" and pending:
            try:
                self.vault.save(page_url, pending["u"], pending["p"])
                self.message.emit("Password saved in KDE Wallet")
            except Exception as exc:
                self.message.emit(f"Could not save to KDE Wallet: {exc}")
            self._check_vault()
        elif answer == "never":
            self.store.set_site_setting(host_of(page_url), "passwords", "never")

    @Slot(str, result="QVariantList")
    def loginsFor(self, page_url: str) -> list[str]:
        """Usernames only; the password is fetched at fill time."""
        if not self._passwords_available:
            return []
        try:
            return [x["username"] for x in self.vault.logins(page_url)]
        except Exception:
            return []

    @Slot(str, str, result=str)
    def fillScript(self, page_url: str, username: str) -> str:
        """JavaScript (for the isolated world) that fills one saved login into the page's form."""
        import json

        try:
            match = next((x for x in self.vault.logins(page_url) if x["username"] == username), None)
        except Exception:
            match = None
        if not match:
            return ""
        return f"window.__nexusFill && window.__nexusFill({json.dumps(username)}, {json.dumps(match['password'])})"

    def _saved_logins(self) -> list[dict[str, str]]:
        try:
            return self.vault.all_logins() if self._passwords_available else []
        except Exception:
            return []

    savedLogins = Property("QVariantList", _saved_logins, notify=passwordsChanged)

    @Slot()
    def openWalletManager(self) -> None:
        _spawn(["kwalletmanager5"]) or _spawn(["kwalletmanager"])

    @Slot(str, str)
    def removeLogin(self, origin: str, username: str) -> None:
        self.vault.remove(origin, username)
        self._check_vault()

    @Slot(str, result=str)
    def importPasswordsCsv(self, path: str) -> str:
        p = Path(QUrl(path).toLocalFile() if path.startswith("file:") else path)
        try:
            n = self.vault.import_csv(p.read_text(errors="replace"))
        except Exception as exc:
            msg = f"Could not import: {exc}"
        else:
            self._check_vault()
            msg = f"{n} passwords saved in KDE Wallet. Delete the exported file: it is not encrypted."
        self.message.emit(msg)
        return msg

    def login_script(self) -> str:
        return LOGIN_SCRIPT.replace("__NONCE__", self.nonce)

    # imports ------------------------------------------------------------------------------
    def _sources(self) -> list[dict[str, Any]]:
        if self._import_sources is None:
            self._import_sources = importers.available()
        return self._import_sources

    importSources = Property("QVariantList", _sources, notify=importsChanged)

    @Slot(str)
    def importFrom(self, browser: str, history: bool = True) -> None:
        def work() -> None:
            try:
                c = importers.import_from(self.store, browser, history)
                msg = f"Imported {c['bookmarks']} bookmarks and {c['history']} history entries"
            except Exception as exc:
                msg = f"Import failed: {exc}"
            self._importDone.emit(msg)

        threading.Thread(target=work, daemon=True).start()

    @Slot(str)
    def _import_finished(self, msg: str) -> None:
        self.bookmarksChanged.emit()
        self.historyChanged.emit()
        self.message.emit(msg)

    # Nexus Applications -------------------------------------------------------------------
    @Slot()
    def refreshApps(self) -> None:
        threading.Thread(target=lambda: self._appsLoaded.emit(nexus_apps.installed()), daemon=True).start()

    @Slot(object)
    def _set_apps(self, apps: list[dict[str, Any]]) -> None:
        self._apps = apps
        self.appsChanged.emit()

    nexusApps = Property("QVariantList", lambda s: s._apps, notify=appsChanged)

    @Slot()
    def openCommandCenter(self) -> None:
        _spawn(["nexus-center", "--page", "apps"])

    # default browser and data ------------------------------------------------------------
    def _default(self) -> bool:
        if self._is_default is None:
            try:
                got = subprocess.run(
                    ["xdg-settings", "get", "default-web-browser"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                ).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                got = ""
            self._is_default = got == DESKTOP_ID
        return self._is_default

    isDefault = Property(bool, _default, notify=settingsChanged)

    @Slot(result=str)
    def makeDefault(self) -> str:
        if not shutil.which("xdg-settings"):
            return "xdg-settings is not installed"
        try:
            subprocess.run(["xdg-settings", "set", "default-web-browser", DESKTOP_ID], timeout=20, check=True)
            for mime in ("x-scheme-handler/http", "x-scheme-handler/https", "text/html", "application/xhtml+xml"):
                subprocess.run(["xdg-mime", "default", DESKTOP_ID, mime], timeout=10, check=False)
        except (OSError, subprocess.SubprocessError):
            return "Could not change the default browser"
        self._is_default = None
        self.settingsChanged.emit()
        return "Nexus Browser is now your default browser"

    @Slot(bool, bool, bool)
    def clearBrowsingData(self, history: bool, cookies: bool, cache: bool) -> None:
        self.store.clear_browsing_data(history=history, downloads=history)
        for store, private in self._cookie_stores:
            if cookies and not private:
                store.deleteAllCookies()
        if cookies:
            self._cookies = {k: v for k, v in self._cookies.items() if k.endswith("#p")}
            self.cookiesChanged.emit()
        if cache:
            self.clearCacheRequested.emit()
        self.historyChanged.emit()
        self.downloadsChanged.emit()
        self.message.emit("Browsing data cleared")

    clearCacheRequested = Signal()

    @Slot(str)
    def openSystemSettings(self, module: str) -> None:
        _spawn(["systemsettings", module]) or _spawn(["kcmshell6", module])

    def _engine_version(self) -> str:
        try:
            from PySide6.QtWebEngineCore import qWebEngineChromiumVersion

            return qWebEngineChromiumVersion()
        except ImportError:
            return "?"

    engineVersion = Property(str, _engine_version, constant=True)

    @Slot(str)
    def openExternal(self, url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))

    @Slot(list, bool)
    def openUrls(self, urls: list[str], new_window: bool) -> None:
        self.openUrlsRequested.emit([str(u) for u in urls], new_window)

    # session ------------------------------------------------------------------------------
    @Slot(list)
    def saveSession(self, tabs: list[Any]) -> None:
        self.store.save_session([dict(t) for t in tabs])

    @Slot(result="QVariantList")
    def restoreSession(self) -> list[dict[str, Any]]:
        return self.store.session() if self._s["startup"] == "restore" else []

    version = Property(str, lambda s: __import__("nexus_browser").__version__, constant=True)


def _enum_int(value: Any) -> int:
    """A Qt enum from QObject.property() as int (PySide gives an enum member, not an int)."""
    return int(getattr(value, "value", value) or 0)


def _spawn(cmd: list[str]) -> bool:
    if not shutil.which(cmd[0]):
        return False
    try:
        subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    return True


def _unique(folder: Path, name: str) -> Path:
    name = Path(name).name or "download"
    p = folder / name
    if not p.exists() and not (folder / (name + ".held")).exists():
        return p
    stem, _, suffix = name.partition(".")
    ext = f".{suffix}" if suffix else ""
    for i in range(2, 1000):
        cand = folder / f"{stem} ({i}){ext}"
        if not cand.exists() and not (folder / (cand.name + ".held")).exists():
            return cand
    return folder / f"{stem}-{int(time.time())}{ext}"


# Injected into every page in an isolated world (the page's scripts cannot see it). It reports
# submitted login forms with the session nonce and fills a login the user picked.
LOGIN_SCRIPT = r"""
(function () {
  if (window.__nexusLogin) return; window.__nexusLogin = true;
  function fields(form) {
    var pw = form.querySelector('input[type=password]'); if (!pw || !pw.value) return null;
    var inputs = Array.prototype.slice.call(form.querySelectorAll('input'));
    var user = null;
    for (var i = inputs.indexOf(pw) - 1; i >= 0; i--) {
      var t = (inputs[i].type || 'text').toLowerCase();
      if (['text', 'email', 'tel', ''].indexOf(t) >= 0 && inputs[i].value) { user = inputs[i]; break; }
    }
    return { u: user ? user.value : '', p: pw.value };
  }
  function report(form) {
    var f = fields(form); if (f) console.info('nexus-login:__NONCE__:' + JSON.stringify(f));
  }
  document.addEventListener('submit', function (e) { if (e.target && e.target.querySelector) report(e.target); }, true);
  document.addEventListener('click', function (e) {
    var b = e.target && e.target.closest && e.target.closest('button,input[type=submit]');
    if (b && b.form) report(b.form);
  }, true);
  window.__nexusFill = function (user, pass) {
    var pw = document.querySelector('input[type=password]'); if (!pw) return false;
    var inputs = Array.prototype.slice.call(document.querySelectorAll('input'));
    for (var i = inputs.indexOf(pw) - 1; i >= 0; i--) {
      var t = (inputs[i].type || 'text').toLowerCase();
      if (['text', 'email', 'tel', ''].indexOf(t) >= 0) { set(inputs[i], user); break; }
    }
    set(pw, pass); return true;
  };
  function set(el, v) {
    var d = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
    d.set.call(el, v); el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }
})();
"""
