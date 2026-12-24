"""Trash, as the freedesktop.org Trash specification describes it (shared with Dolphin and GNOME).

Files in your home go to ``$XDG_DATA_HOME/Trash``. Files on another drive go to that drive's
``.Trash-$UID`` (or ``.Trash/$UID`` when the drive has a sticky ``.Trash``), so trashing never
copies gigabytes across drives. Each trashed item has an ``.trashinfo`` with its original place
and the time, written with O_EXCL so two programs never claim the same name.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import stat
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from nexus_files.fsops import FileOpError, friendly, unique_name


def home_trash() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "Trash"


def _mount_top(path: str) -> str:
    """The mount point (top directory) holding *path*."""
    path = os.path.realpath(path)
    dev = os.lstat(path).st_dev
    while True:
        parent = os.path.dirname(path)
        if parent == path:
            return path
        try:
            if os.lstat(parent).st_dev != dev:
                return path
        except OSError:
            return path
        path = parent


def _ensure(trash: Path) -> Path:
    for sub in ("files", "info"):
        (trash / sub).mkdir(parents=True, exist_ok=True, mode=0o700)
    return trash


def trash_dir_for(path: str) -> tuple[Path, str | None]:
    """(trash directory, topdir or None for the home trash) for an item at *path*."""
    home = home_trash()
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        same = os.lstat(os.path.dirname(os.path.abspath(path)) or "/").st_dev == os.stat(home).st_dev
    except OSError:
        same = True
    if same:
        return _ensure(home), None
    top = _mount_top(os.path.dirname(os.path.abspath(path)))
    uid = os.getuid()
    shared = Path(top) / ".Trash"
    try:
        st = os.lstat(shared)
        if stat.S_ISDIR(st.st_mode) and not stat.S_ISLNK(st.st_mode) and st.st_mode & stat.S_ISVTX:
            return _ensure(shared / str(uid)), top
    except OSError:
        pass
    own = Path(top) / f".Trash-{uid}"
    try:
        own.mkdir(mode=0o700, exist_ok=True)
        st = os.lstat(own)
        if stat.S_ISLNK(st.st_mode) or st.st_uid != uid:
            raise FileOpError("This drive's trash folder isn't yours")
        return _ensure(own), top
    except OSError as exc:
        raise FileOpError("This drive has no trash. Delete permanently instead?") from exc


def trash(path: str) -> str:
    """Move *path* to the trash; returns the item's id (its path inside the trash's files/)."""
    path = os.path.abspath(path)
    if not os.path.lexists(path):
        raise FileOpError(f"It no longer exists: {os.path.basename(path)}")
    trash_dir, top = trash_dir_for(path)
    original = path if top is None else os.path.relpath(path, top)
    name = os.path.basename(path)
    while True:  # claim a name with O_EXCL on the info file
        candidate = unique_name(str(trash_dir / "files"), name)
        info = trash_dir / "info" / (candidate + ".trashinfo")
        try:
            fd = os.open(info, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            break
        except FileExistsError:
            name = candidate + "_"
            continue
        except OSError as exc:
            raise friendly(exc, path) from exc
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(f"[Trash Info]\nPath={quote(original, safe='/')}\nDeletionDate={time.strftime('%Y-%m-%dT%H:%M:%S')}\n")
    target = trash_dir / "files" / candidate
    try:
        os.rename(path, target)
    except OSError as exc:
        info.unlink(missing_ok=True)
        raise friendly(exc, path) from exc
    return str(target)


@dataclass
class Item:
    id: str  # path in files/
    name: str
    original: str
    deleted: float
    is_dir: bool
    size: int

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def _trash_dirs() -> list[tuple[Path, str | None]]:
    out: list[tuple[Path, str | None]] = [(home_trash(), None)]
    uid = os.getuid()
    try:
        mounts = [line.split()[1] for line in Path("/proc/self/mounts").read_text().splitlines()]
    except OSError:
        mounts = []
    for m in mounts:
        m = m.replace("\\040", " ")
        for candidate in (Path(m) / ".Trash" / str(uid), Path(m) / f".Trash-{uid}"):
            try:
                if candidate.is_dir() and os.lstat(candidate).st_uid == uid:
                    out.append((candidate, m))
            except OSError:
                pass
    return out


def _read_info(info: Path) -> tuple[str, float]:
    path, deleted = "", 0.0
    for line in info.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("Path="):
            path = unquote(line[5:])
        elif line.startswith("DeletionDate="):
            with contextlib.suppress(ValueError):
                deleted = time.mktime(time.strptime(line[13:].strip()[:19], "%Y-%m-%dT%H:%M:%S"))
    return path, deleted


def items() -> list[Item]:
    out = []
    for trash_dir, top in _trash_dirs():
        info_dir = trash_dir / "info"
        if not info_dir.is_dir():
            continue
        for info in info_dir.glob("*.trashinfo"):
            files_path = trash_dir / "files" / info.name[: -len(".trashinfo")]
            if not os.path.lexists(files_path):
                continue
            try:
                original, deleted = _read_info(info)
            except OSError:
                continue
            if top is not None and not original.startswith("/"):
                original = os.path.join(top, original)
            is_dir = files_path.is_dir() and not files_path.is_symlink()
            size = 0 if is_dir else files_path.lstat().st_size
            out.append(
                Item(str(files_path), os.path.basename(original) or files_path.name, original, deleted, is_dir, size)
            )
    return sorted(out, key=lambda i: -i.deleted)


def _info_for(item_id: str) -> Path:
    p = Path(item_id)
    if p.parent.name != "files":
        raise FileOpError("not a trashed item")
    info = p.parent.parent / "info" / (p.name + ".trashinfo")
    known = {str(t) for t, _ in _trash_dirs()}
    if str(p.parent.parent) not in known:
        raise FileOpError("not in a trash folder")
    return info


def restore(item_id: str) -> str:
    """Put an item back where it was (a new name if something is there now). Returns the new path."""
    info = _info_for(item_id)
    trash_root = info.parent.parent
    top = next((t for d, t in _trash_dirs() if d == trash_root), None)
    original, _ = _read_info(info)
    if top is not None and not original.startswith("/"):
        original = os.path.join(top, original)
    folder = os.path.dirname(original)
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, unique_name(folder, os.path.basename(original)))
    try:
        os.rename(item_id, target)
    except OSError as exc:
        raise friendly(exc, original) from exc
    info.unlink(missing_ok=True)
    return target


def delete(item_id: str) -> None:
    info = _info_for(item_id)
    p = Path(item_id)
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p)
    elif os.path.lexists(p):
        p.unlink()
    info.unlink(missing_ok=True)


def empty() -> int:
    n = 0
    for item in items():
        try:
            delete(item.id)
            n += 1
        except (OSError, FileOpError):
            pass
    return n


def count() -> int:
    return len(items())
