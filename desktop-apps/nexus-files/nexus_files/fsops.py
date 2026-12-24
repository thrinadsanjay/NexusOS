"""Folder listing and file operations (copy, move, delete, new, rename) without Qt.

Long operations run as :class:`Job` objects in a worker thread: they report progress, can be
cancelled between chunks, and ask what to do when a name already exists (replace, skip, keep
both; optionally for the rest of the job). Nothing here follows a symlink out of what was
selected: links are copied as links and removed as links.
"""

from __future__ import annotations

import contextlib
import errno
import os
import shutil
import stat
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CHUNK = 1024 * 1024


class FileOpError(Exception):
    """A user-facing failure ("Not enough space on the drive", ...)."""


class Cancelled(Exception):
    pass


def friendly(exc: OSError, path: str | os.PathLike = "") -> FileOpError:
    name = Path(path).name if path else ""
    messages = {
        errno.EACCES: "You don't have permission",
        errno.EPERM: "You don't have permission",
        errno.ENOSPC: "Not enough space on the drive",
        errno.EROFS: "The drive is read-only",
        errno.ENOENT: "It no longer exists",
        errno.EEXIST: "Something with that name already exists",
        errno.ENAMETOOLONG: "The name is too long",
        errno.ENOTEMPTY: "The folder isn't empty",
        errno.EXDEV: "It's on another drive",
        errno.EBUSY: "It's in use",
    }
    text = messages.get(exc.errno or 0, exc.strerror or str(exc))
    return FileOpError(f"{text}: {name}" if name else text)


# ------------------------------------------------------------------ listing
@dataclass
class Entry:
    name: str
    path: str
    is_dir: bool
    is_link: bool
    size: int
    mtime: float
    hidden: bool
    readable: bool
    writable: bool
    target: str = ""  # symlink target
    children: int = -1  # folders: number of entries (-1 = not counted)

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def entry(path: str | os.PathLike) -> Entry:
    p = os.fspath(path)
    name = os.path.basename(p.rstrip("/")) or p
    lst = os.lstat(p)
    is_link = stat.S_ISLNK(lst.st_mode)
    try:
        st = os.stat(p) if is_link else lst
    except OSError:
        st = lst  # dangling link
    is_dir = stat.S_ISDIR(st.st_mode)
    return Entry(
        name=name,
        path=p,
        is_dir=is_dir,
        is_link=is_link,
        size=0 if is_dir else st.st_size,
        mtime=st.st_mtime,
        hidden=name.startswith(".") or name.endswith("~"),
        readable=os.access(p, os.R_OK),
        writable=os.access(p, os.W_OK),
        target=os.readlink(p) if is_link else "",
    )


def list_dir(path: str | os.PathLike, show_hidden: bool = False, count_children: bool = True) -> list[Entry]:
    """The folder's entries; folders first is left to the view's sorting."""
    out = []
    try:
        names = os.listdir(path)
    except OSError as exc:
        raise friendly(exc, path) from exc
    for name in names:
        if not show_hidden and (name.startswith(".") or name.endswith("~")):
            continue
        try:
            e = entry(os.path.join(path, name))
        except OSError:
            continue  # vanished between listdir and stat
        if e.is_dir and count_children and e.readable:
            with contextlib.suppress(OSError):
                e.children = sum(1 for n in os.listdir(e.path) if show_hidden or not n.startswith("."))
        out.append(e)
    return out


def folder_size(path: str, cancel: threading.Event | None = None) -> tuple[int, int, int]:
    """(bytes, files, folders) under *path*, links not followed."""
    total = files = folders = 0
    for root, dirs, names in os.walk(path, onerror=lambda e: None):
        if cancel is not None and cancel.is_set():
            break
        folders += len(dirs)
        for n in names:
            try:
                total += os.lstat(os.path.join(root, n)).st_size
                files += 1
            except OSError:
                pass
    return total, files, folders


# ------------------------------------------------------------------ names
def validate_name(name: str) -> str:
    name = name.strip()
    if not name or name in (".", "..") or "/" in name or "\0" in name:
        raise FileOpError("Enter a name without /")
    if len(name.encode()) > 255:
        raise FileOpError("The name is too long")
    return name


def unique_name(folder: str, name: str) -> str:
    """name, or "name (2).ext", "name (3).ext", ... whichever doesn't exist in *folder*."""
    if not os.path.lexists(os.path.join(folder, name)):
        return name
    stem, ext = _split_ext(name)
    n = 2
    while True:
        candidate = f"{stem} ({n}){ext}"
        if not os.path.lexists(os.path.join(folder, candidate)):
            return candidate
        n += 1


def _split_ext(name: str) -> tuple[str, str]:
    for double in (".tar.gz", ".tar.xz", ".tar.bz2", ".tar.zst"):
        if name.lower().endswith(double) and len(name) > len(double):
            return name[: -len(double)], name[-len(double) :]
    stem, ext = os.path.splitext(name)
    return (stem, ext) if stem else (name, "")


def new_folder(parent: str, name: str = "New folder") -> str:
    name = unique_name(parent, validate_name(name))
    path = os.path.join(parent, name)
    try:
        os.mkdir(path)
    except OSError as exc:
        raise friendly(exc, path) from exc
    return path


def new_file(parent: str, name: str, content: bytes = b"") -> str:
    name = unique_name(parent, validate_name(name))
    path = os.path.join(parent, name)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
        with os.fdopen(fd, "wb") as fh:
            fh.write(content)
    except OSError as exc:
        raise friendly(exc, path) from exc
    return path


def rename(path: str, new_name: str) -> str:
    new_name = validate_name(new_name)
    target = os.path.join(os.path.dirname(path), new_name)
    if target == path:
        return path
    if os.path.lexists(target) and os.path.normcase(target) != os.path.normcase(path):
        raise FileOpError(f"{new_name} already exists here")
    try:
        os.rename(path, target)
    except OSError as exc:
        raise friendly(exc, path) from exc
    return target


# ------------------------------------------------------------------ jobs
REPLACE, SKIP, KEEP_BOTH, CANCEL = "replace", "skip", "keep_both", "cancel"


@dataclass
class Progress:
    done_bytes: int = 0
    total_bytes: int = 0
    done_items: int = 0
    total_items: int = 0
    current: str = ""
    started: float = field(default_factory=time.monotonic)

    def as_dict(self) -> dict[str, Any]:
        elapsed = max(time.monotonic() - self.started, 0.001)
        rate = self.done_bytes / elapsed
        left = (self.total_bytes - self.done_bytes) / rate if rate > 0 and self.total_bytes else -1
        return {
            "done_bytes": self.done_bytes,
            "total_bytes": self.total_bytes,
            "done_items": self.done_items,
            "total_items": self.total_items,
            "current": self.current,
            "fraction": (self.done_bytes / self.total_bytes) if self.total_bytes else
                        (self.done_items / self.total_items if self.total_items else 0.0),
            "rate": rate,
            "seconds_left": left,
        }  # fmt: skip


class Job:
    """One copy / move / delete. *ask(conflict) -> (choice, apply_to_all)* answers name clashes."""

    def __init__(
        self,
        kind: str,
        sources: Iterable[str],
        destination: str = "",
        ask: Callable[[dict[str, Any]], tuple[str, bool]] | None = None,
        report: Callable[[Progress], None] | None = None,
    ) -> None:
        self.kind = kind
        self.sources = [os.path.abspath(s) for s in sources]
        self.destination = os.path.abspath(destination) if destination else ""
        self.ask = ask or (lambda c: (KEEP_BOTH, True))
        self.report = report or (lambda p: None)
        self.cancel = threading.Event()
        self.progress = Progress()
        self.created: list[str] = []  # top-level results (to select them afterwards)
        self.errors: list[str] = []
        self._always: str | None = None
        self._last_report = 0.0

    # -------------------------------------------------- helpers
    def _tick(self, force: bool = False) -> None:
        if self.cancel.is_set():
            raise Cancelled()
        now = time.monotonic()
        if force or now - self._last_report > 0.1:
            self._last_report = now
            self.report(self.progress)

    def _resolve(self, src: str, dst: str) -> str | None:
        """Where *src* goes when *dst* exists: dst (replace), another name, or None (skip)."""
        if not os.path.lexists(dst):
            return dst
        if os.path.realpath(src) == os.path.realpath(dst):
            return os.path.join(os.path.dirname(dst), unique_name(os.path.dirname(dst), os.path.basename(dst)))
        choice = self._always
        if choice is None:
            choice, for_all = self.ask(
                {"name": os.path.basename(dst), "source": src, "target": dst,
                 "source_is_dir": os.path.isdir(src), "target_is_dir": os.path.isdir(dst),
                 "source_size": _size(src), "target_size": _size(dst),
                 "source_mtime": _mtime(src), "target_mtime": _mtime(dst)}
            )  # fmt: skip
            if for_all:
                self._always = choice
        if choice == CANCEL:
            raise Cancelled()
        if choice == SKIP:
            return None
        if choice == KEEP_BOTH:
            return os.path.join(os.path.dirname(dst), unique_name(os.path.dirname(dst), os.path.basename(dst)))
        if os.path.isdir(dst) and not os.path.islink(dst) and os.path.isdir(src):
            return dst  # replace = merge into the existing folder
        _remove(dst)
        return dst

    def _plan(self) -> None:
        total = items = 0
        for s in self.sources:
            if os.path.isdir(s) and not os.path.islink(s):
                b, f, d = folder_size(s, self.cancel)
                total += b
                items += f + d + 1
            else:
                total += _size(s)
                items += 1
        self.progress.total_bytes, self.progress.total_items = total, items
        self._tick(force=True)

    # -------------------------------------------------- run
    def run(self) -> None:
        try:
            if self.kind in ("copy", "move"):
                self._check_destination()
                self._plan()
                for s in self.sources:
                    target = os.path.join(self.destination, os.path.basename(s))
                    resolved = self._resolve(s, target)
                    if resolved is None:
                        continue
                    if self.kind == "move" and _same_device(s, self.destination) and not os.path.lexists(resolved):
                        os.rename(s, resolved)
                        self.progress.done_bytes += _tree_bytes(resolved)
                        self.progress.done_items += 1
                    else:
                        self._copy(s, resolved)
                        if self.kind == "move":
                            _remove(s)
                    self.created.append(resolved)
                    self._tick()
            elif self.kind == "delete":
                self.progress.total_items = len(self.sources)
                for s in self.sources:
                    self.progress.current = os.path.basename(s)
                    self._tick()
                    _remove(s)
                    self.progress.done_items += 1
            else:
                raise FileOpError(f"unknown operation {self.kind}")
        except OSError as exc:
            raise friendly(exc, getattr(exc, "filename", "") or "") from exc
        finally:
            self._tick_safe()

    def _tick_safe(self) -> None:
        with contextlib.suppress(Exception):  # reporting must not mask the job's own result
            self.report(self.progress)

    def _check_destination(self) -> None:
        if not os.path.isdir(self.destination):
            raise FileOpError("The destination folder doesn't exist")
        dest_real = os.path.realpath(self.destination)
        for s in self.sources:
            real = os.path.realpath(s)
            if (
                os.path.isdir(s)
                and not os.path.islink(s)
                and (dest_real == real or dest_real.startswith(real + os.sep))
            ):
                raise FileOpError(f"Can't put {os.path.basename(s)} inside itself")
            if self.kind == "move" and os.path.dirname(real) == dest_real:
                raise FileOpError(f"{os.path.basename(s)} is already here")

    def _copy(self, src: str, dst: str) -> None:
        st = os.lstat(src)
        self.progress.current = os.path.basename(src)
        if stat.S_ISLNK(st.st_mode):
            if os.path.lexists(dst):
                _remove(dst)
            os.symlink(os.readlink(src), dst)
            self.progress.done_bytes += st.st_size
        elif stat.S_ISDIR(st.st_mode):
            os.makedirs(dst, exist_ok=True)
            for name in sorted(os.listdir(src)):
                s, d = os.path.join(src, name), os.path.join(dst, name)
                target = self._resolve(s, d) if os.path.lexists(d) else d
                if target is not None:
                    self._copy(s, target)
            shutil.copystat(src, dst, follow_symlinks=False)
        elif stat.S_ISREG(st.st_mode):
            self._copy_file(src, dst)
        else:  # sockets, fifos, devices: not copied
            self.errors.append(f"skipped {os.path.basename(src)} (special file)")
        self.progress.done_items += 1
        self._tick()

    def _copy_file(self, src: str, dst: str) -> None:
        partial = dst + ".nexus-part"
        try:
            with open(src, "rb") as fin, open(partial, "wb") as fout:
                while True:
                    chunk = fin.read(CHUNK)
                    if not chunk:
                        break
                    fout.write(chunk)
                    self.progress.done_bytes += len(chunk)
                    self._tick()
            shutil.copystat(src, partial)
            os.replace(partial, dst)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(partial)
            raise


def _size(path: str) -> int:
    try:
        return os.lstat(path).st_size
    except OSError:
        return 0


def _mtime(path: str) -> float:
    try:
        return os.lstat(path).st_mtime
    except OSError:
        return 0.0


def _tree_bytes(path: str) -> int:
    if os.path.isdir(path) and not os.path.islink(path):
        return folder_size(path)[0]
    return _size(path)


def _same_device(a: str, folder: str) -> bool:
    try:
        return os.lstat(a).st_dev == os.stat(folder).st_dev
    except OSError:
        return False


def _remove(path: str) -> None:
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    else:
        os.unlink(path)
