"""A small DEP-11 catalogue (as APT ships it) and a Flathub AppStream file for tests."""

from __future__ import annotations

import gzip
from pathlib import Path

APPS = [
    ("org.gimp.gimp", "gimp", "GIMP", "Create images and edit photographs", ["Graphics", "2DGraphics"], "#7A5C3E"),
    (
        "org.inkscape.Inkscape",
        "inkscape",
        "Inkscape",
        "Vector graphics editor",
        ["Graphics", "VectorGraphics"],
        "#333333",
    ),
    ("org.kde.kdenlive", "kdenlive", "Kdenlive", "Video editor", ["AudioVideo", "Video"], "#3A6EA5"),
    (
        "com.obsproject.Studio",
        "obs-studio",
        "OBS Studio",
        "Recording and live streaming",
        ["AudioVideo", "Recorder"],
        "#302E31",
    ),
    (
        "org.libreoffice.LibreOffice.writer",
        "libreoffice-writer",
        "LibreOffice Writer",
        "Word processor",
        ["Office", "WordProcessor"],
        "#1D9A5B",
    ),
    ("org.kde.krita", "krita", "Krita", "Digital painting", ["Graphics"], "#3B5998"),
    (
        "org.videolan.VLC",
        "vlc",
        "VLC media player",
        "Plays almost any video and audio",
        ["AudioVideo", "Player"],
        "#F08A3C",
    ),
    ("org.gnome.Meld", "meld", "Meld", "Compare files and folders", ["Development"], "#5C8A3C"),
    (
        "org.kde.kdevelop",
        "kdevelop",
        "KDevelop",
        "Integrated development environment",
        ["Development", "IDE"],
        "#2F80ED",
    ),
    ("org.keepassxc.KeePassXC", "keepassxc", "KeePassXC", "Password manager", ["Utility", "Security"], "#4A9F3E"),
    ("net.supertuxkart.SuperTuxKart", "supertuxkart", "SuperTuxKart", "Kart racing game", ["Game"], "#C0392B"),
    ("org.kde.kalzium", "kalzium", "Kalzium", "Periodic table of elements", ["Education", "Science"], "#8E44AD"),
    (
        "org.qbittorrent.qBittorrent",
        "qbittorrent",
        "qBittorrent",
        "BitTorrent client",
        ["Network", "FileTransfer"],
        "#2C6EB5",
    ),
]


def _icon_png(path: Path, color: str, letter: str) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter

    if QGuiApplication.instance() is None:
        return  # no Qt app (pure unit tests): icons are optional
    img = QImage(64, 64, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    f = QFont("Inter")
    f.setPixelSize(30)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("white"))
    p.drawText(img.rect(), Qt.AlignmentFlag.AlignCenter, letter)
    p.end()
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(path))


def write_dep11(root: Path, with_icons: bool = True) -> tuple[Path, Path]:
    """Return (lists dir, icons dir) holding an Ubuntu-style DEP-11 file."""
    lists = root / "lists"
    icons = root / "icons"
    lists.mkdir(parents=True, exist_ok=True)
    docs = [
        "---\nFile: DEP-11\nVersion: '1.0'\nOrigin: ubuntu-resolute-main\nMediaBaseUrl: https://appstream.ubuntu.com/media/resolute\n"
    ]
    for app_id, pkg, name, summary, cats, color in APPS:
        icon = f"{pkg}_{pkg}.png"
        if with_icons:
            _icon_png(icons / "ubuntu-resolute-main" / "64x64" / icon, color, name[0])
        docs.append(
            "---\nType: desktop-application\n"
            f"ID: {app_id}\nPackage: {pkg}\nName:\n  C: {name}\nSummary:\n  C: {summary}\n"
            f"Description:\n  C: <p>{name} is a great app.</p><ul><li>Fast</li><li>Free &amp; open</li></ul>\n"
            "ProjectLicense: GPL-3.0-or-later\nDeveloper:\n  name:\n    C: The Example Team\n"
            "Categories:\n" + "".join(f"  - {c}\n" for c in cats) + "Keywords:\n  C:\n    - example\n"
            f"Url:\n  homepage: https://example.org/{pkg}\n"
            f"Launchable:\n  desktop-id:\n    - {app_id}.desktop\n"
            f"Icon:\n  stock: {pkg}\n  cached:\n    - name: {icon}\n      width: 64\n      height: 64\n"
            "Screenshots:\n  - default: true\n    source-image:\n"
            f"      url: {pkg}/screenshot.png\n      width: 1600\n      height: 900\n"
        )
    docs.append("---\nType: generic\nID: libfoo\nPackage: libfoo1\nName:\n  C: libfoo\n")
    path = lists / "archive.ubuntu.com_ubuntu_dists_resolute_main_dep11_Components-amd64.yml.gz"
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        fh.write("".join(docs))
    return lists, icons


FLATHUB_XML = """<?xml version="1.0" encoding="UTF-8"?>
<components version="0.8" origin="flathub">
  <component type="desktop-application">
    <id>org.gimp.GIMP</id>
    <name>GNU Image Manipulation Program</name>
    <name xml:lang="de">GIMP</name>
    <summary>Create images and edit photographs</summary>
    <description><p>The GIMP from Flathub.</p></description>
    <project_license>GPL-3.0+</project_license>
    <bundle type="flatpak">app/org.gimp.GIMP/x86_64/stable</bundle>
    <categories><category>Graphics</category></categories>
    <launchable type="desktop-id">org.gimp.GIMP.desktop</launchable>
    <screenshots><screenshot type="default"><image type="source">https://example.org/gimp.png</image></screenshot></screenshots>
  </component>
  <component type="desktop-application">
    <id>com.github.tchx84.Flatseal</id>
    <name>Flatseal</name>
    <summary>Manage Flatpak permissions</summary>
    <bundle type="flatpak">app/com.github.tchx84.Flatseal/x86_64/stable</bundle>
    <categories><category>Utility</category></categories>
  </component>
  <component type="runtime">
    <id>org.freedesktop.Platform</id>
    <bundle type="flatpak">runtime/org.freedesktop.Platform/x86_64/24.08</bundle>
  </component>
</components>
"""


def write_flathub(home: Path) -> Path:
    path = home / ".local/share/flatpak/appstream/flathub/x86_64/active/appstream.xml.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        fh.write(FLATHUB_XML)
    return path
