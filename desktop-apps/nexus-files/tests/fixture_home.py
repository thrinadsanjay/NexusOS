"""A realistic home folder for tests and screenshots (pictures, documents, trash, recent files)."""

from __future__ import annotations

import os
import time
from pathlib import Path

DIRS = {"DESKTOP": "Desktop", "DOCUMENTS": "Documents", "DOWNLOAD": "Downloads", "PICTURES": "Pictures",
        "MUSIC": "Music", "VIDEOS": "Videos", "TEMPLATES": "Templates", "PUBLICSHARE": "Public"}  # fmt: skip


def picture(path: Path, hue: int, w: int = 640, h: int = 420) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QRadialGradient

    img = QImage(w, h, QImage.Format.Format_RGB32)
    p = QPainter(img)
    g = QLinearGradient(QPointF(0, 0), QPointF(w, h))
    g.setColorAt(0, QColor.fromHsv(hue % 360, 150, 210))
    g.setColorAt(1, QColor.fromHsv((hue + 60) % 360, 200, 90))
    p.fillRect(img.rect(), g)
    r = QRadialGradient(QPointF(w * 0.7, h * 0.35), h * 0.3)
    r.setColorAt(0, QColor(255, 244, 214, 230))
    r.setColorAt(1, QColor(255, 244, 214, 0))
    p.fillRect(img.rect(), r)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor.fromHsv((hue + 180) % 360, 120, 50))
    p.drawEllipse(QPointF(w * 0.3, h * 1.05), w * 0.55, h * 0.4)
    p.end()
    img.save(str(path))


def build(home: Path, with_trash: bool = True) -> Path:
    home.mkdir(parents=True, exist_ok=True)
    conf = home / ".config"
    conf.mkdir(exist_ok=True)
    (conf / "user-dirs.dirs").write_text("".join(f'XDG_{k}_DIR="$HOME/{v}"\n' for k, v in DIRS.items()))
    for v in DIRS.values():
        (home / v).mkdir(exist_ok=True)
    docs = home / "Documents"
    (docs / "Projects").mkdir(exist_ok=True)
    (docs / "Taxes 2026").mkdir(exist_ok=True)
    files = {
        "Budget 2026.ods": b"PK\x03\x04" + b"\0" * 48_000,
        "Meeting notes.md": b"# Planning\n\n- Ship Files in Smart Edition\n- Review the new Tasks app\n- Security dashboard\n"
        * 3,
        "Report Q4.pdf": b"%PDF-1.4\n" + b"\0" * 230_000,
        "Letter to the council.odt": b"PK\x03\x04" + b"\0" * 21_000,
        "backup.sh": b"#!/bin/sh\nrsync -a ~/Documents /media/backup/\n",
        "photo-list.csv": b"name,date\nlake.jpg,2026-07-01\n",
    }
    now = time.time()
    for i, (name, data) in enumerate(files.items()):
        p = docs / name
        p.write_bytes(data)
        os.utime(p, (now - i * 86400 * 3, now - i * 86400 * 3))
    (docs / ".hidden-settings").write_text("x")
    pics = home / "Pictures"
    for i, name in enumerate(["Lake at dawn.jpg", "Mountains.png", "Harbour.jpg", "Forest path.png", "City lights.jpg",
                              "Desert.png", "Garden.jpg", "Snow.png"]):  # fmt: skip
        if not (pics / name).exists():
            picture(pics / name, 20 + i * 41)
    (pics / "Screenshots").mkdir(exist_ok=True)
    (home / "Downloads" / "nexusos-wallpapers.zip").write_bytes(b"PK\x05\x06" + b"\0" * 18)
    (home / "Music" / "Morning playlist.m3u").write_text("#EXTM3U\n")
    (home / "Videos" / "Holiday.mp4").write_bytes(b"\0" * 1000)
    data = home / ".local" / "share"
    data.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 3600))
    entries = "".join(
        f'<bookmark href="file://{p}" added="{stamp}" modified="{stamp}" visited="{stamp}"/>'
        for p in (
            docs / "Meeting notes.md",
            docs / "Report Q4.pdf",
            pics / "Lake at dawn.jpg",
            docs / "Budget 2026.ods",
        )
    )
    (data / "recently-used.xbel").write_text(f'<?xml version="1.0"?><xbel version="1.0">{entries}</xbel>')
    if with_trash:
        from nexus_files import trash

        for name in ("old draft.txt", "unused logo.png", "Old photos"):
            p = home / name
            if name.endswith("photos"):
                p.mkdir(exist_ok=True)
            else:
                p.write_text("x" * 2000)
            trash.trash(str(p))
    return home
