#!/usr/bin/env python3
"""Set the NexusOS version everywhere it is recorded (one command per release step).

usage: set-version.py VERSION [--repo DIR] [--check]

VERSION is the Debian form: 1.0.0~rc1 (release candidate), 1.0.0 (release), 1.1.0~dev1.
It is written as:

  Debian changelogs (all NexusOS packages)  1.0.0~rc1   new top entry; "resolute" for a release,
                                                        UNRELEASED otherwise
  Python packages (__init__, pyproject)     1.0.0rc1    PEP 440
  os-release BUILD_ID, nexusos-release      1.0.0-rc1
  nexus-center(1) man page, README          1.0.0-rc1

--check only verifies that every place already carries VERSION (exit 1 if not).
The product identity (os-release VERSION_ID "1.0") is separate and not changed here.
"""

from __future__ import annotations

import argparse
import email.utils
import re
import sys
from pathlib import Path

VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(~(rc|dev|beta|alpha)\d+)?$")
PY_FILES = [
    "packages/nexus-cli/nexus_cli/__init__.py",
    "command-center/frontend/nexus_center/__init__.py",
    "command-center/backend/nexus_core/__init__.py",
    "command-center/privileged-agent/nexus_agent/__init__.py",
    "authentication/nexus_auth/__init__.py",
    *(
        f"desktop-apps/nexus-{a}/nexus_{a}/__init__.py"
        for a in ("browser", "files", "media", "software", "tasks", "updates")
    ),
]
PYPROJECTS = [
    "packages/nexus-cli/pyproject.toml",
    "command-center/frontend/pyproject.toml",
    "command-center/backend/pyproject.toml",
    "command-center/privileged-agent/pyproject.toml",
    "authentication/pyproject.toml",
    *(f"desktop-apps/nexus-{a}/pyproject.toml" for a in ("browser", "files", "media", "software", "tasks", "updates")),
]
SKIP_CHANGELOGS = {"calamares"}  # rebuilt Ubuntu package, versioned by build-calamares.sh
MAINTAINER = "NexusOS Maintainers <maintainers@nexusos.invalid>"


def python_version(v: str) -> str:
    """1.0.0~rc1 -> 1.0.0rc1, 1.1.0~dev1 -> 1.1.0.dev1 (PEP 440)."""
    base, _, pre = v.partition("~")
    if not pre:
        return base
    kind, num = re.match(r"([a-z]+)(\d+)", pre).groups()
    return f"{base}.dev{num}" if kind == "dev" else f"{base}{ {'alpha': 'a', 'beta': 'b', 'rc': 'rc'}[kind] }{num}"


def build_id(v: str) -> str:
    """1.0.0~rc1 -> 1.0.0-rc1 (os-release BUILD_ID, nexusos-release, docs)."""
    return v.replace("~", "-")


def changelogs(repo: Path) -> list[Path]:
    return sorted(p for p in (repo / "packages").glob("*/debian/changelog") if p.parts[-3] not in SKIP_CHANGELOGS)


def top_version(path: Path) -> str:
    return path.read_text(encoding="utf-8").split("(", 1)[1].split(")", 1)[0]


def places(repo: Path, v: str) -> list[tuple[Path, re.Pattern, str]]:
    """(file, pattern with one group around the version, expected version text)."""
    py, bid = python_version(v), build_id(v)
    out = [(repo / f, re.compile(r'^__version__ = "([^"]+)"', re.M), py) for f in PY_FILES]
    out += [(repo / f, re.compile(r'^version = "([^"]+)"', re.M), py) for f in PYPROJECTS]
    out += [
        (repo / "configs/os-release/os-release", re.compile(r'^BUILD_ID="([^"]+)"', re.M), bid),
        (repo / "configs/os-release/nexusos-release", re.compile(r'^NEXUSOS_BUILD="([^"]+)"', re.M), bid),
        (repo / "command-center/frontend/nexus-center.1", re.compile(r'"nexusos-command-center ([^"]+)"'), bid),
        (repo / "README.md", re.compile(r"^\| Version \| `([^`]+)`", re.M), bid),
    ]
    return out


def check(repo: Path, v: str) -> list[str]:
    errors = [f"{p.relative_to(repo)}: {top_version(p)}" for p in changelogs(repo) if top_version(p) != v]
    for path, pattern, want in places(repo, v):
        m = pattern.search(path.read_text(encoding="utf-8"))
        if not m or m.group(1) != want:
            errors.append(f"{path.relative_to(repo)}: {m.group(1) if m else 'no version found'} (want {want})")
    return errors


def apply(repo: Path, v: str) -> None:
    release = "~" not in v
    dist = "resolute" if release else "UNRELEASED"
    date = email.utils.format_datetime(email.utils.localtime())
    for path in changelogs(repo):
        if top_version(path) == v:
            continue
        text = path.read_text(encoding="utf-8")
        name = text.split(" ", 1)[0]
        what = "release" if release else "release candidate" if "~rc" in v else "development version"
        entry = (
            f"{name} ({v}) {dist}; urgency=medium\n\n  * NexusOS {build_id(v)} {what}.\n\n -- {MAINTAINER}  {date}\n\n"
        )
        path.write_text(entry + text, encoding="utf-8")
    for path, pattern, want in places(repo, v):
        text = path.read_text(encoding="utf-8")
        new, n = pattern.subn(lambda m, want=want: m.group(0).replace(m.group(1), want), text, count=1)
        if n != 1:
            raise SystemExit(f"set-version: no version found in {path}")
        path.write_text(new, encoding="utf-8")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version")
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    if not VERSION_RE.match(args.version):
        print(f"set-version: {args.version!r} is not like 1.0.0, 1.0.0~rc1 or 1.1.0~dev1", file=sys.stderr)
        return 2
    if not args.check:
        apply(args.repo, args.version)
    errors = check(args.repo, args.version)
    for e in errors:
        print(f"set-version: {e}", file=sys.stderr)
    if not errors:
        py, bid = python_version(args.version), build_id(args.version)
        print(f"version {args.version} everywhere (Python {py}, build {bid})")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
