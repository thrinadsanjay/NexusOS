#!/usr/bin/env python3
"""Software bill of materials for a NexusOS image: every installed package and its licences.

usage: sbom.py ROOTFS --name NAME --version VERSION [--out DIR]

ROOTFS is an unpacked image root (for example `unsquashfs -d root casper/filesystem.squashfs
var/lib/dpkg/status usr/share/doc`). Only files are read: var/lib/dpkg/status and
usr/share/doc/<package>/copyright; nothing from the image is executed.

Writes to DIR (default: the current directory):
  NAME.spdx.json     SPDX 2.3 (packages, versions, source packages, declared licences, purls)
  NAME.licenses.txt  licence -> packages, for people
Licences come from machine-readable (DEP-5) copyright files; others are NOASSERTION and are
counted in the summary.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

# Debian short names -> SPDX identifiers (the common ones; the rest become LicenseRef-…)
SPDX = {
    "gpl-1": "GPL-1.0-only",
    "gpl-1+": "GPL-1.0-or-later",
    "gpl-2": "GPL-2.0-only",
    "gpl-2+": "GPL-2.0-or-later",
    "gpl-2.0": "GPL-2.0-only",
    "gpl-2.0+": "GPL-2.0-or-later",
    "gpl-3": "GPL-3.0-only",
    "gpl-3+": "GPL-3.0-or-later",
    "gpl-3.0": "GPL-3.0-only",
    "gpl-3.0+": "GPL-3.0-or-later",
    "lgpl-2": "LGPL-2.0-only",
    "lgpl-2+": "LGPL-2.0-or-later",
    "lgpl-2.1": "LGPL-2.1-only",
    "lgpl-2.1+": "LGPL-2.1-or-later",
    "lgpl-3": "LGPL-3.0-only",
    "lgpl-3+": "LGPL-3.0-or-later",
    "agpl-3": "AGPL-3.0-only",
    "agpl-3+": "AGPL-3.0-or-later",
    "fdl-1.2+": "GFDL-1.2-or-later",
    "gfdl-1.2+": "GFDL-1.2-or-later",
    "gfdl-1.3+": "GFDL-1.3-or-later",
    "bsd-2-clause": "BSD-2-Clause",
    "bsd-3-clause": "BSD-3-Clause",
    "bsd-4-clause": "BSD-4-Clause",
    "expat": "MIT",
    "mit": "MIT",
    "x11": "X11",
    "isc": "ISC",
    "zlib": "Zlib",
    "libpng": "Libpng",
    "apache-2.0": "Apache-2.0",
    "apache-2": "Apache-2.0",
    "mpl-1.1": "MPL-1.1",
    "mpl-2.0": "MPL-2.0",
    "cc0-1.0": "CC0-1.0",
    "cc0": "CC0-1.0",
    "cc-by-sa-3.0": "CC-BY-SA-3.0",
    "cc-by-sa-4.0": "CC-BY-SA-4.0",
    "cc-by-3.0": "CC-BY-3.0",
    "cc-by-4.0": "CC-BY-4.0",
    "public-domain": "LicenseRef-public-domain",
    "psf-2": "PSF-2.0",
    "python": "Python-2.0",
    "artistic": "Artistic-1.0-Perl",
    "openssl": "OpenSSL",
    "ofl-1.1": "OFL-1.1",
    "sil-ofl-1.1": "OFL-1.1",
    "unicode": "Unicode-DFS-2016",
    "curl": "curl",
    "bsl-1.0": "BSL-1.0",
    "boost-1.0": "BSL-1.0",
    "wtfpl": "WTFPL",
    "unlicense": "Unlicense",
}
NEXUSOS_MAINTAINER = re.compile(r"nexusos", re.I)


def paragraphs(text: str) -> list[dict[str, str]]:
    """Debian control-style paragraphs (continuation lines appended)."""
    out = []
    for block in re.split(r"\n\s*\n", text):
        fields: dict[str, str] = {}
        key = None
        for line in block.splitlines():
            if line[:1] in (" ", "\t") and key:
                fields[key] += "\n" + line.strip()
            elif ":" in line:
                key, _, value = line.partition(":")
                fields[key] = value.strip()
        if fields:
            out.append(fields)
    return out


def inside(root: Path, path: Path) -> Path | None:
    """Resolve PATH (may contain absolute symlinks) within ROOT, never outside it."""
    current = root
    parts = list(path.relative_to(root).parts) if path.is_absolute() else list(path.parts)
    hops = 0
    while parts:
        part = parts.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            current = current.parent if current != root else root
            continue
        nxt = current / part
        if nxt.is_symlink():
            hops += 1
            if hops > 40:
                return None
            target = Path(nxt.readlink().as_posix())
            parts = list(target.parts[1:] if target.is_absolute() else target.parts) + parts
            current = root if target.is_absolute() else current
            continue
        current = nxt
    return current if current.exists() else None


def spdx_id(name: str) -> str:
    key = name.strip().lower()
    if key in SPDX:
        return SPDX[key]
    return "LicenseRef-" + (re.sub(r"[^A-Za-z0-9.-]+", "-", name.strip()).strip("-") or "unknown")


def licences(root: Path, package: str) -> list[str]:
    """Debian licence short names from a DEP-5 copyright file ([] when not machine-readable)."""
    path = inside(root, Path("usr/share/doc") / package / "copyright")
    if path is None or not path.is_file():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    if not re.match(r"\s*Format:", text):
        return []
    found: list[str] = []
    for para in paragraphs(text):
        if "Files" not in para or "License" not in para:
            continue
        expr = para["License"].splitlines()[0]
        for name in re.split(r"\s+(?:or|and)\s+|\s*[|,]\s*", expr, flags=re.I):
            name = name.strip(" ()")
            if name and name not in found:
                found.append(name)
    return found


def installed(root: Path) -> list[dict[str, str]]:
    status = root / "var/lib/dpkg/status"
    if not status.is_file():
        raise SystemExit(f"sbom: {status} not found (is {root} an unpacked image root?)")
    pkgs = [
        p
        for p in paragraphs(status.read_text(encoding="utf-8", errors="replace"))
        if p.get("Status", "").endswith(" installed")
    ]
    return sorted(pkgs, key=lambda p: (p["Package"], p.get("Architecture", "")))


def build(root: Path, name: str, version: str) -> tuple[dict, dict[str, list[str]], int]:
    created = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    packages, by_licence, unknown = [], defaultdict(list), 0
    for p in installed(root):
        pkg, ver, arch = p["Package"], p.get("Version", ""), p.get("Architecture", "all")
        source = p.get("Source", pkg).split(" ")[0]
        own = bool(NEXUSOS_MAINTAINER.search(p.get("Maintainer", "")))
        names = licences(root, pkg)
        for n in names:
            by_licence[n].append(pkg)
        if not names:
            unknown += 1
            by_licence["(not machine-readable: see /usr/share/doc/<package>/copyright)"].append(pkg)
        declared = " AND ".join(dict.fromkeys(spdx_id(n) for n in names)) if names else "NOASSERTION"
        if " AND " in declared:
            declared = " AND ".join(f"({x})" if " " in x else x for x in declared.split(" AND "))
        ns = "nexusos" if own else "ubuntu"
        ref = re.sub(r"[^A-Za-z0-9.-]", "-", f"{pkg}-{arch}")
        packages.append(
            {
                "SPDXID": f"SPDXRef-Package-{ref}",
                "name": pkg,
                "versionInfo": ver,
                "supplier": f"Organization: {'NexusOS' if own else 'Ubuntu'}",
                "downloadLocation": "NOASSERTION",
                "filesAnalyzed": False,
                "licenseConcluded": "NOASSERTION",
                "licenseDeclared": declared,
                "copyrightText": "NOASSERTION",
                "sourceInfo": f"built from the Debian source package {source}",
                "externalRefs": [
                    {
                        "referenceCategory": "PACKAGE-MANAGER",
                        "referenceType": "purl",
                        "referenceLocator": f"pkg:deb/{ns}/{pkg}@{quote(ver, safe='.~-_')}?arch={arch}",
                    }
                ],
            }
        )
    extra = sorted({x for p in packages for x in re.findall(r"LicenseRef-[A-Za-z0-9.-]+", p["licenseDeclared"])})
    digest = hashlib.sha256(f"{name}{version}{created}".encode()).hexdigest()[:16]
    doc = {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": f"{name}-{version}",
        "documentNamespace": f"https://github.com/thrinadsanjay/NexusOS/sbom/{name}-{version}-{digest}",
        "creationInfo": {"created": created, "creators": ["Tool: nexusos-sbom.py", "Organization: NexusOS"]},
        "packages": packages,
        "hasExtractedLicensingInfos": [
            {
                "licenseId": x,
                "extractedText": "See /usr/share/doc/<package>/copyright in the image.",
                "name": x.removeprefix("LicenseRef-"),
            }
            for x in extra
        ],
        "relationships": [
            {"spdxElementId": "SPDXRef-DOCUMENT", "relationshipType": "DESCRIBES", "relatedSpdxElement": p["SPDXID"]}
            for p in packages
        ],
    }
    return doc, by_licence, unknown


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rootfs", type=Path)
    ap.add_argument("--name", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--out", type=Path, default=Path("."))
    args = ap.parse_args(argv)
    doc, by_licence, unknown = build(args.rootfs.resolve(), args.name, args.version)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{args.name}.spdx.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    total = len(doc["packages"])
    lines = [f"{args.name} {args.version}: {total} packages, {total - unknown} with machine-readable licences", ""]
    for lic in sorted(by_licence, key=lambda k: (-len(by_licence[k]), k.lower())):
        lines.append(f"{lic} ({len(by_licence[lic])})")
        lines.append("    " + " ".join(sorted(by_licence[lic])))
    (args.out / f"{args.name}.licenses.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"sbom: {total} packages ({unknown} without machine-readable licences) -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
