"""Search engines and turning address-bar text into a URL."""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import quote_plus, urlsplit

# id -> (name, search URL with {q}, home page). DuckDuckGo is the default.
ENGINES: dict[str, tuple[str, str, str]] = {
    "duckduckgo": ("DuckDuckGo", "https://duckduckgo.com/?q={q}", "https://duckduckgo.com"),
    "google": ("Google", "https://www.google.com/search?q={q}", "https://www.google.com"),
    "bing": ("Bing", "https://www.bing.com/search?q={q}", "https://www.bing.com"),
    "brave": ("Brave Search", "https://search.brave.com/search?q={q}", "https://search.brave.com"),
    "startpage": ("Startpage", "https://www.startpage.com/do/search?query={q}", "https://www.startpage.com"),
    "ecosia": ("Ecosia", "https://www.ecosia.org/search?q={q}", "https://www.ecosia.org"),
    "wikipedia": ("Wikipedia", "https://en.wikipedia.org/w/index.php?search={q}", "https://en.wikipedia.org"),
}
DEFAULT_ENGINE = "duckduckgo"
INTERNAL_PAGES = ("newtab", "settings", "history", "bookmarks", "downloads", "about")

_TLDISH = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}$", re.I)
_SCHEMES = ("http", "https", "file", "ftp", "nexus", "view-source", "data", "about")


def search_url(text: str, engine: str = DEFAULT_ENGINE) -> str:
    _name, template, _home = ENGINES.get(engine) or ENGINES[DEFAULT_ENGINE]
    return template.replace("{q}", quote_plus(text.strip()))


def engine_list() -> list[dict[str, str]]:
    return [{"id": k, "name": v[0], "home": v[2]} for k, v in ENGINES.items()]


def _is_host(text: str) -> bool:
    host = text.split("/", 1)[0].split("?", 1)[0]
    name, _, port = host.rpartition(":") if host.count(":") == 1 else (host, "", "")
    if port and not port.isdigit():
        return False
    name = name or host
    if name.lower() == "localhost" or name.lower().endswith((".local", ".lan", ".home.arpa", ".internal", ".test")):
        return True
    try:
        ipaddress.ip_address(name.strip("[]"))
        return True
    except ValueError:
        pass
    return bool(_TLDISH.match(name))


def to_url(text: str, engine: str = DEFAULT_ENGINE) -> str:
    """What the address bar opens for ``text``: a URL as typed, a host with https://, or a search."""
    t = text.strip()
    if not t:
        return ""
    if t.startswith("/") or t.startswith("~/"):
        return "file://" + t
    scheme = t.split(":", 1)[0].lower() if ":" in t else ""
    if scheme in _SCHEMES and (t.lower().startswith(scheme + "://") or scheme in {"about", "data", "view-source"}):
        return t
    if " " not in t and _is_host(t):
        host = t.split("/", 1)[0]
        local = host.split(":")[0] in {"localhost", "127.0.0.1"} or host.startswith(("192.168.", "10.", "127."))
        return ("http://" if local else "https://") + t
    return search_url(t, engine)


def display_parts(url: str) -> tuple[str, str]:
    """(host, rest) for the address bar: the host stands out, path and query are dimmed."""
    if url.startswith("nexus://"):
        page, _, rest = url[8:].partition("/")
        return "nexus://" + page, ("/" + rest) if rest else ""
    parts = urlsplit(url)
    if parts.scheme in {"http", "https"} and parts.netloc:
        rest = parts.path if parts.path not in {"", "/"} else ""
        if parts.query:
            rest += "?" + parts.query
        host = parts.netloc[4:] if parts.netloc.startswith("www.") else parts.netloc
        return host, rest
    return url, ""
