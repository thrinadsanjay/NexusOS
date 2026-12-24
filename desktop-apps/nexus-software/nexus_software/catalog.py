"""One catalogue across sources: an app appears once, with every source that offers it.

APT (DEP-11) entries are always present; Flathub entries only when the user turned Flathub on.
Snaps have no local catalogue, so the app page asks snapd for a matching snap on demand.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from nexus_software.appstream import CATEGORIES, Component

# Shown on Discover when present in the catalogue (first one with screenshots is the banner).
FEATURED = [
    "org.gimp.gimp",
    "org.kde.kdenlive",
    "org.inkscape.inkscape",
    "com.obsproject.studio",
    "org.kde.krita",
    "org.videolan.vlc",
    "org.audacityteam.audacity",
    "org.blender.blender",
    "org.libreoffice.libreoffice",
    "libreoffice-writer",
    "org.gnome.meld",
    "org.kde.kdevelop",
    "org.keepassxc.keepassxc",
    "org.qbittorrent.qbittorrent",
    "org.darktable.darktable",
    "org.shotcut.shotcut",
    "com.github.tchx84.flatseal",
    "org.mozilla.thunderbird",
]
CATEGORY_NAMES = {key: label for key, label, _ in CATEGORIES}


@dataclass
class Source:
    kind: str  # apt | flatpak | snap | nexus
    ident: str  # package, flatpak ref, snap name, nexus app id
    origin: str = ""
    installed_version: str = ""

    def as_dict(self) -> dict:
        return {"kind": self.kind, "id": self.ident, "origin": self.origin, "installedVersion": self.installed_version}


@dataclass
class App:
    key: str
    name: str
    summary: str = ""
    description: str = ""
    category: str = ""
    icon: str = ""
    icon_name: str = ""
    developer: str = ""
    license: str = ""
    homepage: str = ""
    keywords: list[str] = field(default_factory=list)
    screenshots: list[str] = field(default_factory=list)
    launchable: str = ""
    sources: list[Source] = field(default_factory=list)

    @property
    def installed(self) -> Source | None:
        return next((s for s in self.sources if s.installed_version), None)

    def card(self, ratings: dict | None = None) -> dict:
        r = (ratings or {}).get(self.key) or {}
        inst = self.installed
        return {
            "key": self.key,
            "name": self.name,
            "summary": self.summary,
            "category": self.category,
            "icon": Path(self.icon).as_uri() if self.icon else "",
            "iconName": self.icon_name,
            "stars": r.get("stars", 0),
            "ratings": r.get("count", 0),
            "sources": [s.kind for s in self.sources],
            "installed": inst.kind if inst else "",
            "hasShots": bool(self.screenshots),
        }

    def page(self, ratings: dict | None = None, online: bool = True) -> dict:
        d = self.card(ratings)
        d.update(
            description=self.description,
            developer=self.developer,
            license=self.license,
            homepage=self.homepage,
            screenshots=self.screenshots if online else [],
            sourceList=[s.as_dict() for s in self.sources],
            categoryName=CATEGORY_NAMES.get(self.category, ""),
        )
        return d


def _origin_label(origin: str) -> str:
    return "NexusOS" if "nexusos" in origin.lower() else "Ubuntu"


def build(
    apt: list[Component],
    flathub: list[Component],
    apt_installed: dict[str, str],
    flatpak_installed: dict[str, str],
) -> dict[str, App]:
    """Merge APT and Flathub components by AppStream id. *apt_installed* maps package →
    version, *flatpak_installed* maps ref → version."""
    apps: dict[str, App] = {}

    def add(c: Component, source: Source) -> None:
        app = apps.get(c.key)
        if app is None:
            app = apps[c.key] = App(
                key=c.key,
                name=c.name or c.id,
                summary=c.summary,
                description=c.description,
                category=c.category,
                icon=c.icon,
                icon_name=c.icon_name,
                developer=c.developer,
                license=c.license,
                homepage=c.homepage,
                keywords=c.keywords,
                screenshots=c.screenshots,
                launchable=c.launchable,
            )
        else:  # fill gaps from the second source (Flathub metadata is often richer)
            for attr in (
                "summary",
                "description",
                "icon",
                "icon_name",
                "developer",
                "license",
                "homepage",
                "launchable",
            ):
                if not getattr(app, attr) and getattr(c, attr):
                    setattr(app, attr, getattr(c, attr))
            if not app.screenshots and c.screenshots:
                app.screenshots = c.screenshots
        if not any(s.kind == source.kind and s.ident == source.ident for s in app.sources):
            app.sources.append(source)

    for c in apt:
        add(c, Source("apt", c.package, _origin_label(c.origin), apt_installed.get(c.package, "")))
    for c in flathub:
        add(c, Source("flatpak", c.flatpak_ref, "Flathub", flatpak_installed.get(c.flatpak_ref, "")))
    for app in apps.values():
        app.sources.sort(key=lambda s: {"apt": 0, "flatpak": 1, "snap": 2}.get(s.kind, 3))
    return apps


def search(apps: dict[str, App], term: str, category: str = "", limit: int = 200) -> list[App]:
    term = term.strip().lower()[:100]
    pool = [a for a in apps.values() if not category or a.category == category]
    if not term:
        return sorted(pool, key=lambda a: (not a.screenshots, not a.icon, a.name.lower()))[:limit]
    scored = []
    for a in pool:
        name = a.name.lower()
        pkgs = " ".join(s.ident.lower() for s in a.sources)
        if name == term:
            score = 0
        elif name.startswith(term):
            score = 1
        elif term in name or term in pkgs:
            score = 2
        elif any(term in k.lower() for k in a.keywords):
            score = 3
        elif term in a.summary.lower():
            score = 4
        else:
            continue
        scored.append((score, not a.icon, len(name), a))
    return [t[-1] for t in sorted(scored, key=lambda t: t[:3])[:limit]]


def featured(apps: dict[str, App], count: int = 8) -> list[App]:
    picked = [apps[k] for k in FEATURED if k in apps]
    if len(picked) < count:  # small catalogues: fill with apps that have icons and screenshots
        rest = [a for a in search(apps, "") if a not in picked and a.icon]
        picked += rest[: count - len(picked)]
    return picked[:count]
