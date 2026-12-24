"""AppStream catalogue: the applications APT (DEP-11 YAML) and Flathub (AppStream XML) describe.

Only metadata is read here; nothing is installed. Entries become :class:`Component` records
with the fields the software centre shows. Parsing the whole Ubuntu catalogue takes a few
seconds, so the result is cached per source file state in the user's cache directory.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

try:
    _Loader: Any = yaml.CSafeLoader
except AttributeError:  # libyaml missing: the pure-Python loader is slower but equivalent
    _Loader = yaml.SafeLoader

CACHE_VERSION = 4
# Where APT's DEP-11 metadata lands (apt downloads it; appstream unpacks icons).
DEP11_DIRS = [Path("/var/lib/apt/lists"), Path("/usr/share/swcatalog/yaml"), Path("/var/lib/swcatalog/yaml")]
ICON_DIRS = [Path("/var/lib/swcatalog/icons"), Path("/usr/share/swcatalog/icons"), Path("/var/lib/app-info/icons")]
# Test and development overrides (colon-separated directories).
if os.environ.get("NEXUS_SOFTWARE_DEP11"):
    DEP11_DIRS = [Path(p) for p in os.environ["NEXUS_SOFTWARE_DEP11"].split(":") if p]
if os.environ.get("NEXUS_SOFTWARE_ICONS"):
    ICON_DIRS = [Path(p) for p in os.environ["NEXUS_SOFTWARE_ICONS"].split(":") if p]
DESKTOP_TYPES = {"desktop-application", "desktop", "console-application", "web-application"}

# AppStream main categories → the software centre's categories (first match wins).
CATEGORIES: list[tuple[str, str, tuple[str, ...]]] = [
    ("development", "Development", ("Development", "IDE", "Debugger")),
    ("office", "Office", ("Office", "WordProcessor", "Spreadsheet", "Presentation", "Finance")),
    ("graphics", "Graphics", ("Graphics", "Photography", "2DGraphics", "3DGraphics", "VectorGraphics")),
    ("media", "Audio & Video", ("AudioVideo", "Audio", "Video", "Music", "Player", "Recorder")),
    ("internet", "Internet", ("Network", "WebBrowser", "Email", "Chat", "InstantMessaging", "FileTransfer")),
    ("games", "Games", ("Game",)),
    ("education", "Education", ("Education", "Science", "Math")),
    ("system", "System", ("System", "Utility", "Settings", "Security", "Monitor")),
]


@dataclass
class Component:
    id: str
    name: str
    summary: str = ""
    description: str = ""
    package: str = ""  # APT package (DEP-11) — empty for Flathub entries
    flatpak_ref: str = ""  # app/<id>/<arch>/<branch> (Flathub)
    categories: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    developer: str = ""
    license: str = ""
    homepage: str = ""
    icon: str = ""  # local file path, or "" (the UI falls back to a generic icon)
    icon_name: str = ""  # stock icon name from the icon theme
    screenshots: list[str] = field(default_factory=list)  # image URLs (loaded only when allowed)
    origin: str = ""
    launchable: str = ""  # desktop file id used to start the installed app

    @property
    def key(self) -> str:
        """Identity across sources: the AppStream id without a trailing .desktop."""
        return app_key(self.id)

    @property
    def category(self) -> str:
        return category_of(self.categories)


def app_key(app_id: str) -> str:
    return re.sub(r"\.desktop$", "", app_id.strip()).lower()


def category_of(categories: list[str]) -> str:
    for key, _, names in CATEGORIES:
        if any(c in names for c in categories):
            return key
    return "system" if categories else ""


def _text(value: Any) -> str:
    """AppStream localized field: prefer C/en."""
    if isinstance(value, dict):
        for lang in ("C", "en", "en_US", "en_GB"):
            if value.get(lang):
                return str(value[lang])
        return str(next(iter(value.values()), ""))
    return str(value or "")


_TAG = re.compile(r"<[^>]+>")
_ITEM = re.compile(r"<li>\s*", re.I)


def plain(markup: str) -> str:
    """AppStream description markup (<p>, <ul>, <li>) as plain paragraphs."""
    text = _ITEM.sub("• ", markup)
    text = re.sub(r"</p>|</li>|<br\s*/?>", "\n", text, flags=re.I)
    text = _TAG.sub("", text)
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


# ------------------------------------------------------------------ DEP-11 (APT)
def dep11_files(dirs: list[Path] | None = None) -> list[Path]:
    out: list[Path] = []
    for d in dirs if dirs is not None else DEP11_DIRS:
        if d.is_dir():
            out += sorted(p for p in d.iterdir() if re.search(r"Components-[^/]*\.yml(\.gz)?$", p.name))
    return out


def _open(path: Path):
    return gzip.open(path, "rt", encoding="utf-8") if path.suffix == ".gz" else path.open(encoding="utf-8")


def _dep11_icon(doc: dict, origin: str, icon_dirs: list[Path]) -> tuple[str, str]:
    icons = doc.get("Icon") or {}
    stock = str(icons.get("stock") or "")
    cached = icons.get("cached") or []
    if isinstance(cached, dict):  # old format: {name: ..}
        cached = [cached]
    for entry in sorted(cached, key=lambda e: -int(e.get("width", 0) or 0)):
        name = entry.get("name")
        width = entry.get("width", 64)
        if not name:
            continue
        for base in icon_dirs:
            for size in (f"{width}x{width}", "128x128", "64x64"):
                path = base / origin / size / name
                if path.is_file():
                    return str(path), stock
    for entry in icons.get("remote") or []:
        if entry.get("url", "").startswith("https://"):
            return "", stock
    return "", stock


def _screens(items: list) -> list[str]:
    urls: list[str] = []
    for shot in items or []:
        imgs = (shot.get("source-image") and [shot["source-image"]]) or []
        thumbs = sorted(shot.get("thumbnails") or [], key=lambda t: -int(t.get("width", 0) or 0))
        pick = next((t for t in thumbs if 600 <= int(t.get("width", 0) or 0) <= 1300), None) or (
            imgs[0] if imgs else None
        )
        url = (pick or {}).get("url", "")
        if url:
            urls.append(url)
    return urls[:6]


def parse_dep11(path: Path, icon_dirs: list[Path] | None = None) -> list[Component]:
    icon_dirs = ICON_DIRS if icon_dirs is None else icon_dirs
    out: list[Component] = []
    with _open(path) as fh:
        docs = yaml.load_all(fh, Loader=_Loader)
        header = next(docs, None) or {}
        origin = str(header.get("Origin", ""))
        base = str(header.get("MediaBaseUrl", "")).rstrip("/")
        for doc in docs:
            if not isinstance(doc, dict) or doc.get("Type") not in DESKTOP_TYPES or not doc.get("Package"):
                continue
            icon, stock = _dep11_icon(doc, origin, icon_dirs)
            shots = []
            for url in _screens(doc.get("Screenshots") or []):
                shots.append(
                    url if url.startswith("https://") else (f"{base}/{url}" if base.startswith("https://") else "")
                )
            urls = doc.get("Url") or {}
            out.append(
                Component(
                    id=str(doc.get("ID", "")),
                    name=_text(doc.get("Name")),
                    summary=_text(doc.get("Summary")),
                    description=plain(_text(doc.get("Description"))),
                    package=str(doc["Package"]),
                    categories=[str(c) for c in doc.get("Categories") or []],
                    keywords=[str(k) for k in (doc.get("Keywords") or {}).get("C", [])][:20]
                    if isinstance(doc.get("Keywords"), dict)
                    else [],
                    developer=_text((doc.get("Developer") or {}).get("name")) or _text(doc.get("DeveloperName")),
                    license=str(doc.get("ProjectLicense", "")),
                    homepage=str(urls.get("homepage", "")),
                    icon=icon,
                    icon_name=stock,
                    screenshots=[s for s in shots if s],
                    origin=origin,
                    launchable=str(((doc.get("Launchable") or {}).get("desktop-id") or [""])[0]),
                )
            )
    return out


# ------------------------------------------------------------------ AppStream XML (Flathub)
def flatpak_appstream_files(home: Path | None = None) -> list[Path]:
    roots = [(home or Path.home()) / ".local/share/flatpak/appstream", Path("/var/lib/flatpak/appstream")]
    out: list[Path] = []
    for root in roots:
        if root.is_dir():
            out += sorted(root.glob("*/*/active/appstream.xml.gz")) or sorted(root.glob("*/*/active/appstream.xml"))
    return out


def _xml_text(el: ET.Element, tag: str) -> str:
    for child in el.findall(tag):
        if not child.get("{http://www.w3.org/XML/1998/namespace}lang"):
            return "".join(child.itertext()).strip()
    return ""


def parse_appstream_xml(path: Path) -> list[Component]:
    remote = path.parents[2].name  # .../appstream/<remote>/<arch>/active/appstream.xml(.gz)
    icons_dir = path.parent / "icons"
    with _open(path) as fh:
        root = ET.parse(fh).getroot()  # noqa: S314 — local file written by flatpak; no DTDs/entities expanded
    out: list[Component] = []
    for el in root.iter("component"):
        if el.get("type") not in DESKTOP_TYPES:
            continue
        bundle = next((b.text or "" for b in el.findall("bundle") if b.get("type") == "flatpak"), "")
        if not bundle.startswith("app/"):
            continue
        icon = stock = ""
        for ic in el.findall("icon"):
            if ic.get("type") == "cached" and not icon:
                for size in ("128x128", "64x64"):
                    p = icons_dir / size / (ic.text or "")
                    if p.is_file():
                        icon = str(p)
                        break
            elif ic.get("type") == "stock":
                stock = ic.text or ""
        desc = el.find("description")
        shots = []
        for shot in el.iter("screenshot"):
            img = next((i.text for i in shot.findall("image") if i.get("type") == "source"), None) or next(
                (i.text for i in shot.findall("image")), None
            )
            if img and img.startswith("https://"):
                shots.append(img)
        dev = el.find("developer")
        out.append(
            Component(
                id=_xml_text(el, "id"),
                name=_xml_text(el, "name"),
                summary=_xml_text(el, "summary"),
                description=plain(ET.tostring(desc, encoding="unicode")) if desc is not None else "",
                flatpak_ref=bundle,
                categories=[c.text or "" for c in el.iter("category")],
                keywords=[k.text or "" for k in el.iter("keyword")][:20],
                developer=(_xml_text(dev, "name") if dev is not None else "") or _xml_text(el, "developer_name"),
                license=_xml_text(el, "project_license"),
                homepage=next((u.text or "" for u in el.findall("url") if u.get("type") == "homepage"), ""),
                icon=icon,
                icon_name=stock,
                screenshots=shots[:6],
                origin=remote,
                launchable=next((x.text or "" for x in el.findall("launchable") if x.get("type") == "desktop-id"), ""),
            )
        )
    return out


# ------------------------------------------------------------------ cache
def cache_dir() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "nexus-software"


def _signature(files: list[Path]) -> list[list]:
    out = []
    for f in files:
        try:
            st = f.stat()
        except OSError:
            continue
        out.append([str(f), st.st_size, int(st.st_mtime)])
    return out


def load(kind: str, files: list[Path], parser) -> list[Component]:
    """Components from *files*, re-parsed only when one of them changed."""
    cache = cache_dir() / f"{kind}.json"
    sig = _signature(files)
    try:
        data = json.loads(cache.read_text())
        if data.get("v") == CACHE_VERSION and data.get("sig") == sig:
            return [Component(**c) for c in data["items"]]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    items: list[Component] = []
    for f in files:
        try:
            items += parser(f)
        except (OSError, yaml.YAMLError, ET.ParseError, ValueError):
            continue  # a damaged list never hides the rest of the catalogue
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".tmp")
        tmp.write_text(json.dumps({"v": CACHE_VERSION, "sig": sig, "items": [asdict(c) for c in items]}))
        tmp.replace(cache)
    except OSError:
        pass
    return items


def apt_components() -> list[Component]:
    return load("apt", dep11_files(), parse_dep11)


def flatpak_components() -> list[Component]:
    return load("flathub", flatpak_appstream_files(), parse_appstream_xml)
