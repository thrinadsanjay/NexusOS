#!/usr/bin/env python3
"""Set the version of every NexusOS package for a repository build (CI only; not committed).

usage: build-version.py testing BUILD_NUMBER [--repo DIR]
       build-version.py stable TAG [--repo DIR]

APT installs a package only when its version is higher than the installed one, and every
development build carries the same changelog version (e.g. 0.2.0~dev1). So:

  testing N   appends the build number to each package's current changelog version:
              0.2.0~dev1 -> 0.2.0~dev1.N, and a released 0.2.0 -> 0.2.0+testing.N.
              Both sort above the version they come from and below the next one.
              The first entry's date becomes the build time. dpkg-buildpackage derives
              SOURCE_DATE_EPOCH from it and every file in the package gets that mtime;
              with the committed date, each testing build would ship QML with the same
              mtime as the last, and Qt's QML disk cache (~/.cache/plasmashell/qmlcache),
              which checks only the mtime, would keep running the old widget code.
  stable TAG  checks that every package's changelog version equals the tag (v0.2.0 ->
              0.2.0) and changes nothing: a stable release is the committed version.

Only the first changelog entry is touched, in the working tree of a CI checkout.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

TRAILER = re.compile(r"^(?P<who> -- .+>)  .*$")
HEAD = re.compile(r"^(?P<name>[a-z0-9][a-z0-9+.-]*) \((?P<version>[^)]+)\)(?P<rest>.*)$")
SKIP = {"calamares"}  # rebuilt Ubuntu package (installer only), versioned by its own script


def changelogs(repo: Path) -> list[Path]:
    return sorted(p for p in (repo / "packages").glob("*/debian/changelog") if p.parts[-3] not in SKIP)


def testing_version(version: str, build: int) -> str:
    return f"{version}.{build}" if "~" in version else f"{version}+testing.{build}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("channel", choices=["testing", "stable"])
    ap.add_argument("value", help="build number (testing) or release tag (stable)")
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    args = ap.parse_args(argv)

    errors = []
    stamp = time.strftime("%a, %d %b %Y %H:%M:%S +0000", time.gmtime())  # the build time
    for path in changelogs(args.repo):
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        m = HEAD.match(lines[0].rstrip("\n"))
        if not m:
            errors.append(f"{path}: unexpected first line {lines[0]!r}")
            continue
        version = m["version"]
        if args.channel == "stable":
            want = args.value.removeprefix("v")
            if version != want:
                errors.append(f"{m['name']}: changelog version {version} does not match the tag {args.value}")
            continue
        if not args.value.isdigit():
            errors.append(f"build number must be a positive integer, not {args.value!r}")
            break
        new = testing_version(version, int(args.value))
        lines[0] = f"{m['name']} ({new}){m['rest']}\n"
        for i, line in enumerate(lines):  # the first entry's trailer: " -- Name <mail>  date"
            t = TRAILER.match(line.rstrip("\n"))
            if t:
                lines[i] = f"{t['who']}  {stamp}\n"
                break
        path.write_text("".join(lines), encoding="utf-8")
        print(f"{m['name']}: {version} -> {new}")
    for e in errors:
        print(f"build-version: {e}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
