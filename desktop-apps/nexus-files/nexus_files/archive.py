"""Compress and extract (zip and tar built in; 7z, rar and others through 7z or unar when installed).

Extraction never writes outside the chosen folder: absolute paths, ``..`` components, links
that point outside and device files are refused (zip by checking every member, tar through
Python's ``data`` filter). Archives go into a folder named after them unless everything is
already inside a single top-level folder.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tarfile
import threading
import zipfile
from collections.abc import Callable
from pathlib import Path

from nexus_files.fsops import Cancelled, FileOpError, _split_ext, unique_name

FORMATS = {"zip": ".zip", "tar.gz": ".tar.gz", "tar.xz": ".tar.xz", "7z": ".7z"}
ARCHIVE_EXTS = (".zip", ".tar", ".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2", ".tar.zst",
                ".7z", ".rar", ".gz", ".xz", ".bz2", ".iso", ".cab", ".jar", ".apk", ".deb")  # fmt: skip


def is_archive(name: str) -> bool:
    return name.lower().endswith(ARCHIVE_EXTS)


def available_formats() -> list[str]:
    return [f for f in FORMATS if f != "7z" or shutil.which("7z") or shutil.which("7zz")]


# ------------------------------------------------------------------ compress
def compress(
    paths: list[str],
    folder: str,
    fmt: str = "zip",
    name: str = "",
    progress: Callable[[int, int], None] | None = None,
    cancel: threading.Event | None = None,
) -> str:
    """Pack *paths* (relative to their common folder) into folder/name.ext; returns the archive path."""
    if fmt not in FORMATS:
        raise FileOpError("unknown format")
    if not paths:
        raise FileOpError("nothing selected")
    base = name or (Path(paths[0]).name if len(paths) == 1 else Path(folder).name or "Archive")
    if len(paths) == 1 and not os.path.isdir(paths[0]) and not name:
        base = _split_ext(Path(paths[0]).name)[0]
    target = os.path.join(folder, unique_name(folder, base + FORMATS[fmt]))
    files = _walk(paths)
    total = len(files) or 1
    done = 0

    def tick() -> None:
        nonlocal done
        done += 1
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        if progress:
            progress(done, total)

    partial = target + ".nexus-part"
    try:
        if fmt == "zip":
            with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                for full, arc in files:
                    z.write(full, arc)
                    tick()
        elif fmt.startswith("tar"):
            mode = {"tar.gz": "w:gz", "tar.xz": "w:xz"}[fmt]
            with tarfile.open(partial, mode) as t:
                for full, arc in files:
                    t.add(full, arc, recursive=False)
                    tick()
        else:
            seven = shutil.which("7z") or shutil.which("7zz")
            parent = os.path.dirname(os.path.commonpath([os.path.abspath(p) for p in paths]))
            rel = [os.path.relpath(os.path.abspath(p), parent) for p in paths]
            proc = subprocess.run(
                [seven, "a", "-t7z", "-bd", "-y", partial, "--", *rel],
                cwd=parent, capture_output=True, text=True, check=False,
            )  # fmt: skip
            if proc.returncode != 0:
                raise FileOpError("7-Zip failed: " + (proc.stderr.strip().splitlines() or ["error"])[-1])
        os.replace(partial, target)
    except BaseException:
        Path(partial).unlink(missing_ok=True)
        raise
    return target


def _walk(paths: list[str]) -> list[tuple[str, str]]:
    """(full path, name inside the archive) for everything under *paths*, folders included."""
    out = []
    for p in paths:
        p = os.path.abspath(p)
        parent = os.path.dirname(p)
        out.append((p, os.path.relpath(p, parent)))
        if os.path.isdir(p) and not os.path.islink(p):
            for root, dirs, names in os.walk(p):
                dirs.sort()
                for n in sorted(dirs) + sorted(names):
                    full = os.path.join(root, n)
                    out.append((full, os.path.relpath(full, parent)))
    return out


# ------------------------------------------------------------------ extract
def _safe(name: str) -> bool:
    n = name.replace("\\", "/")
    return bool(n) and not n.startswith("/") and ".." not in n.split("/") and ":" not in n.split("/")[0]


def top_level(names: list[str]) -> set[str]:
    return {n.replace("\\", "/").strip("/").split("/")[0] for n in names if n.strip("/")}


def extract(
    archive: str,
    folder: str,
    smart: bool = True,
    progress: Callable[[int, int], None] | None = None,
    cancel: threading.Event | None = None,
) -> str:
    """Extract into *folder* (into a new subfolder named after the archive unless it has a single
    top-level folder and *smart*). Returns the folder or file that now holds the contents."""
    lower = archive.lower()
    stem = _split_ext(os.path.basename(archive))[0]
    if lower.endswith(".zip") or zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            members = z.infolist()
            bad = [m.filename for m in members if not _safe(m.filename) or _is_zip_link(m)]
            if bad:
                raise FileOpError(f"Unsafe path in the archive: {bad[0]}")
            dest = _destination(folder, stem, [m.filename for m in members], smart)
            for i, m in enumerate(members, 1):
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                z.extract(m, dest)
                if progress:
                    progress(i, len(members))
        return _result(dest, folder, [m.filename for m in members])
    if _is_tar(archive):
        with tarfile.open(archive) as t:
            members = t.getmembers()
            dest = _destination(folder, stem, [m.name for m in members], smart)
            for i, m in enumerate(members, 1):
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                try:
                    t.extract(m, dest, filter="data")
                except tarfile.FilterError as exc:
                    raise FileOpError(f"Unsafe entry in the archive: {m.name}") from exc
                if progress:
                    progress(i, len(members))
        return _result(dest, folder, [m.name for m in members])
    tool = shutil.which("7z") or shutil.which("7zz")
    if tool:
        dest = os.path.join(folder, unique_name(folder, stem))
        os.makedirs(dest)
        proc = subprocess.run(
            [tool, "x", "-bd", "-y", f"-o{dest}", "--", archive], capture_output=True, text=True, check=False
        )
        if proc.returncode != 0:
            shutil.rmtree(dest, ignore_errors=True)
            raise FileOpError("Couldn't extract: " + (proc.stderr.strip().splitlines() or ["7-Zip error"])[-1])
        return _flatten(dest) if smart else dest
    if shutil.which("unar"):
        proc = subprocess.run(
            ["unar", "-q", "-d", "-o", folder, "--", archive], capture_output=True, text=True, check=False
        )
        if proc.returncode != 0:
            raise FileOpError("Couldn't extract this archive")
        return folder
    raise FileOpError("This kind of archive needs 7-Zip")


def _is_tar(path: str) -> bool:
    try:
        return tarfile.is_tarfile(path)
    except OSError:
        return False


def _is_zip_link(info: zipfile.ZipInfo) -> bool:
    return (info.external_attr >> 16) & 0o170000 == 0o120000


def _destination(folder: str, stem: str, names: list[str], smart: bool) -> str:
    tops = top_level(names)
    if smart and len(tops) == 1 and any("/" in n.strip("/") for n in names):
        top = next(iter(tops))
        if not os.path.lexists(os.path.join(folder, top)):
            return folder  # the archive brings its own folder
    dest = os.path.join(folder, unique_name(folder, stem))
    os.makedirs(dest)
    return dest


def _result(dest: str, folder: str, names: list[str]) -> str:
    if dest == folder:
        return os.path.join(folder, next(iter(top_level(names))))
    return dest


def _flatten(dest: str) -> str:
    inside = os.listdir(dest)
    if len(inside) == 1 and os.path.isdir(os.path.join(dest, inside[0])):
        only = os.path.join(dest, inside[0])
        parent = os.path.dirname(dest)
        if not os.path.lexists(os.path.join(parent, inside[0])):
            final = os.path.join(parent, inside[0])
            os.rename(only, final)
            os.rmdir(dest)
            return final
    return dest


# ------------------------------------------------------------------ checksums
ALGORITHMS = ("md5", "sha1", "sha256", "sha512")


def checksums(path: str, algorithms: tuple[str, ...] = ("sha256",), cancel: threading.Event | None = None) -> dict:
    hashes = {a: hashlib.new(a) for a in algorithms if a in ALGORITHMS}
    with open(path, "rb") as fh:
        while chunk := fh.read(1024 * 1024):
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            for h in hashes.values():
                h.update(chunk)
    return {a: h.hexdigest() for a, h in hashes.items()}
