"""Thumbnails, icons and text previews.

Thumbnails follow the freedesktop.org thumbnail specification, so Files, Dolphin and other apps
share ``~/.cache/thumbnails``: a cached one is used while its ``Thumb::MTime`` matches the file.
Pictures are scaled with Qt; videos use ``ffmpegthumbnailer`` and PDFs ``pdftoppm`` when they're
installed. Files on network places and phones are only thumbnailed when they're small pictures.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote, unquote

from PySide6.QtCore import QCoreApplication, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QImage, QImageReader, QPainter, QPainterPath, QPen
from PySide6.QtQuick import QQuickImageProvider

IMAGE_MIMES = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp", "image/x-bmp", "image/tiff",
               "image/svg+xml", "image/x-portable-pixmap", "image/avif", "image/heif", "image/x-icon",
               "image/vnd.microsoft.icon", "image/x-xcf", "image/jxl"}  # fmt: skip
MAX_IMAGE = 60 * 1024 * 1024
MAX_REMOTE_IMAGE = 8 * 1024 * 1024
TEXT_MIMES = ("text/", "application/json", "application/xml", "application/x-yaml", "application/x-shellscript",
              "application/javascript", "application/x-desktop", "application/toml", "application/sql")  # fmt: skip


def remote(path: str) -> bool:
    return "/gvfs/" in path


def can_thumbnail(mime: str, path: str, size: int) -> bool:
    if remote(path):
        return mime in IMAGE_MIMES and size <= MAX_REMOTE_IMAGE
    if mime in IMAGE_MIMES:
        return size <= MAX_IMAGE
    if mime.startswith("video/"):
        return bool(shutil.which("ffmpegthumbnailer"))
    if mime == "application/pdf":
        return bool(shutil.which("pdftoppm"))
    return False


def is_text(mime: str, size: int) -> bool:
    return size < 50 * 1024 * 1024 and mime.startswith(TEXT_MIMES)


def text_head(path: str, limit: int = 8192) -> str:
    try:
        with open(path, "rb") as fh:
            raw = fh.read(limit)
    except OSError:
        return ""
    if b"\0" in raw:
        return ""
    text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines()[:120]
    return "\n".join(line[:240] for line in lines)


# ------------------------------------------------------------------ thumbnail cache
def cache_root() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "thumbnails"


def file_uri(path: str) -> str:
    return "file://" + quote(os.path.abspath(path))


def cache_path(path: str, large: bool) -> Path:
    digest = hashlib.md5(file_uri(path).encode(), usedforsecurity=False).hexdigest()  # the spec's name
    return cache_root() / ("large" if large else "normal") / f"{digest}.png"


def fail_path(path: str) -> Path:
    digest = hashlib.md5(file_uri(path).encode(), usedforsecurity=False).hexdigest()
    return cache_root() / "fail" / "nexus-files" / f"{digest}.png"


def cached(path: str, mtime: int, large: bool) -> QImage | None:
    for candidate in (cache_path(path, large), cache_path(path, not large) if not large else None):
        if candidate and candidate.exists():
            img = QImage(str(candidate))
            if not img.isNull() and img.text("Thumb::MTime") == str(mtime):
                return img
    return None


def store(path: str, mtime: int, size: int, img: QImage, large: bool) -> None:
    if remote(path):
        return
    target = cache_path(path, large)
    with contextlib.suppress(OSError):
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        img.setText("Thumb::URI", file_uri(path))
        img.setText("Thumb::MTime", str(mtime))
        img.setText("Thumb::Size", str(size))
        img.setText("Software", "NexusOS Files")
        tmp = target.with_name(f".{target.name}.{os.getpid()}")
        if img.save(str(tmp), "PNG"):
            os.chmod(tmp, 0o600)
            os.replace(tmp, target)


def _mark_failed(path: str, mtime: int) -> None:
    if remote(path):
        return
    target = fail_path(path)
    with contextlib.suppress(OSError):
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        img = QImage(1, 1, QImage.Format.Format_ARGB32)
        img.fill(0)
        img.setText("Thumb::URI", file_uri(path))
        img.setText("Thumb::MTime", str(mtime))
        img.save(str(target), "PNG")


def _failed(path: str, mtime: int) -> bool:
    p = fail_path(path)
    if not p.exists():
        return False
    img = QImage(str(p))
    return img.text("Thumb::MTime") == str(mtime)


def generate(path: str, mime: str, edge: int) -> QImage | None:
    if mime in IMAGE_MIMES:
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid() and (size.width() > edge or size.height() > edge):
            reader.setScaledSize(size.scaled(edge, edge, Qt.AspectRatioMode.KeepAspectRatio))
        img = reader.read()
        return None if img.isNull() else img
    tool = None
    with tempfile.TemporaryDirectory(prefix="nexus-thumb-") as tmp:
        out = os.path.join(tmp, "t.png")
        if mime.startswith("video/") and shutil.which("ffmpegthumbnailer"):
            tool = ["ffmpegthumbnailer", "-i", path, "-o", out, "-s", str(edge), "-f", "-c", "png"]
        elif mime == "application/pdf" and shutil.which("pdftoppm"):
            tool = ["pdftoppm", "-png", "-singlefile", "-f", "1", "-l", "1", "-scale-to", str(edge), path,
                    os.path.join(tmp, "t")]  # fmt: skip
        if not tool:
            return None
        try:
            subprocess.run(tool, capture_output=True, timeout=20, check=False)  # fixed programs, file as an argument
        except (OSError, subprocess.TimeoutExpired):
            return None
        img = QImage(out)
        return None if img.isNull() else img


def thumbnail(path: str, mime: str, edge: int) -> QImage | None:
    large = edge > 128
    try:
        st = os.stat(path)
    except OSError:
        return None
    mtime = int(st.st_mtime)
    hit = cached(path, mtime, large)
    if hit is not None:
        return hit
    if _failed(path, mtime):
        return None
    img = generate(path, mime, 256 if large else 128)
    if img is None:
        _mark_failed(path, mtime)
        return None
    if img.width() > (256 if large else 128) or img.height() > (256 if large else 128):
        img = img.scaled(256 if large else 128, 256 if large else 128, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)  # fmt: skip
    store(path, mtime, st.st_size, img, large)
    return img


# ------------------------------------------------------------------ icons
CATEGORY_COLORS = {
    "folder": "#31C6BD", "image": "#B7A3EE", "video": "#E0645B", "audio": "#E0A84A", "text": "#7DBBF2",
    "package": "#E0A84A", "x-office": "#3DBE7A", "pdf": "#E0645B", "code": "#7DBBF2", "other": "#9EB3B7",
}  # fmt: skip


def _category(name: str) -> str:
    if name.startswith("folder") or name in ("inode-directory", "user-home", "user-desktop"):
        return "folder"
    if "pdf" in name:
        return "pdf"
    for key in ("image", "video", "audio", "package", "x-office"):
        if name.startswith(key) or key in name:
            return key
    if name.startswith(("text-x-", "application-x-shellscript", "application-json", "text-html")):
        return "code"
    if name.startswith("text"):
        return "text"
    if "zip" in name or "tar" in name or "compressed" in name or "archive" in name:
        return "package"
    return "other"


def drawn_icon(name: str, edge: int, label: str = "") -> QImage:
    """A clean flat icon when the icon theme has none (also used in tests and screenshots)."""
    img = QImage(edge, edge, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    cat = _category(name)
    color = QColor(CATEGORY_COLORS[cat])
    s = edge / 48.0
    if cat == "folder":
        back = QPainterPath()
        back.addRoundedRect(QRectF(4 * s, 9 * s, 40 * s, 32 * s), 4 * s, 4 * s)
        tab = QPainterPath()
        tab.addRoundedRect(QRectF(4 * s, 6 * s, 17 * s, 8 * s), 3 * s, 3 * s)
        p.fillPath(back.united(tab), color.darker(135))
        front = QPainterPath()
        front.addRoundedRect(QRectF(4 * s, 14 * s, 40 * s, 27 * s), 4 * s, 4 * s)
        p.fillPath(front, color)
    else:
        page = QPainterPath()
        page.moveTo(10 * s, 4 * s)
        page.lineTo(30 * s, 4 * s)
        page.lineTo(40 * s, 14 * s)
        page.lineTo(40 * s, 42 * s)
        page.quadTo(40 * s, 44 * s, 38 * s, 44 * s)
        page.lineTo(10 * s, 44 * s)
        page.quadTo(8 * s, 44 * s, 8 * s, 42 * s)
        page.lineTo(8 * s, 6 * s)
        page.quadTo(8 * s, 4 * s, 10 * s, 4 * s)
        p.fillPath(page, QColor("#E8F1F2"))
        fold = QPainterPath()
        fold.moveTo(30 * s, 4 * s)
        fold.lineTo(30 * s, 14 * s)
        fold.lineTo(40 * s, 14 * s)
        fold.closeSubpath()
        p.fillPath(fold, QColor("#B9C9CC"))
        band = QPainterPath()
        band.addRoundedRect(QRectF(8 * s, 28 * s, 26 * s, 11 * s), 2 * s, 2 * s)
        p.fillPath(band, color)
        # text needs fonts, which only a QGuiApplication has (tests may run under a QCoreApplication)
        if label and edge >= 32 and isinstance(QCoreApplication.instance(), QGuiApplication):
            f = QFont("Inter")
            f.setPixelSize(max(int(7 * s), 7))
            f.setBold(True)
            p.setFont(f)
            p.setPen(QPen(QColor("#0B171B")))
            p.drawText(QRectF(8 * s, 28 * s, 26 * s, 11 * s), Qt.AlignmentFlag.AlignCenter, label[:4].upper())
    p.end()
    return img


# ------------------------------------------------------------------ QML image providers
class IconProvider(QQuickImageProvider):
    """image://icon/<name>|<generic name>|<extension label>: the theme's icon, else a drawn one."""

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)

    def requestImage(self, ident: str, size: QSize, requested: QSize) -> QImage:
        parts = [*unquote(ident).split("|"), "", ""][:3]
        edge = max(requested.width(), requested.height(), 16) if requested.isValid() else 64
        for name in parts[:2]:
            if name and QIcon.hasThemeIcon(name):
                img = QIcon.fromTheme(name).pixmap(edge, edge).toImage()
                if not img.isNull():
                    size.setWidth(img.width())
                    size.setHeight(img.height())
                    return img
        img = drawn_icon(parts[0] or parts[1], edge, parts[2])
        size.setWidth(edge)
        size.setHeight(edge)
        return img


class ThumbProvider(QQuickImageProvider):
    """image://thumb/<mime>|<path>: a cached or new thumbnail (empty image when there's none)."""

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)

    def requestImage(self, ident: str, size: QSize, requested: QSize) -> QImage:
        mime, _, path = unquote(ident).partition("|")
        edge = max(requested.width(), requested.height()) if requested.isValid() else 128
        img = None
        with contextlib.suppress(Exception):  # a broken file must not take the window down
            img = thumbnail(path, mime, edge)
        if img is None:
            img = QImage(1, 1, QImage.Format.Format_ARGB32)
            img.fill(0)
        size.setWidth(img.width())
        size.setHeight(img.height())
        return img
