"""The image SBOM: SPDX packages and licences from the dpkg database and copyright files."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "release"))
import sbom  # noqa: E402

STATUS = """Package: nexus-cli
Status: install ok installed
Maintainer: NexusOS Maintainers <maintainers@nexusos.invalid>
Architecture: all
Version: 1.0.0~rc1

Package: libfoo1
Status: install ok installed
Maintainer: Ubuntu Developers <ubuntu-devel-discuss@lists.ubuntu.com>
Architecture: amd64
Source: foo (1.2-3)
Version: 1:1.2-3ubuntu1
Description: foo
 more text

Package: removed-thing
Status: deinstall ok config-files
Architecture: all
Version: 1
"""

DEP5 = """Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/

Files: *
Copyright: someone
License: GPL-2+ or BSD-3-clause

Files: debian/*
License: Expat
 Permission is hereby granted...

License: GPL-2+
 standalone licence text paragraph (no Files)
"""


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    (root / "var/lib/dpkg").mkdir(parents=True)
    (root / "var/lib/dpkg/status").write_text(STATUS)
    (root / "usr/share/doc/libfoo1").mkdir(parents=True)
    (root / "usr/share/doc/libfoo1/copyright").write_text(DEP5)
    # an absolute symlink inside the image must resolve inside the image, not on this machine
    (root / "usr/share/doc/nexus-cli").symlink_to("/usr/share/doc/libfoo1")
    return root


def test_sbom_lists_installed_packages_with_licences(tmp_path):
    out = tmp_path / "out"
    assert sbom.main([str(_root(tmp_path)), "--name", "nexusos", "--version", "1.0.0", "--out", str(out)]) == 0
    doc = json.loads((out / "nexusos.spdx.json").read_text())
    assert doc["spdxVersion"] == "SPDX-2.3" and doc["dataLicense"] == "CC0-1.0"
    pkgs = {p["name"]: p for p in doc["packages"]}
    assert set(pkgs) == {"nexus-cli", "libfoo1"}  # removed packages are not in the image
    foo = pkgs["libfoo1"]
    assert foo["licenseDeclared"] == "GPL-2.0-or-later AND BSD-3-Clause AND MIT"
    assert foo["sourceInfo"].endswith("package foo") and foo["supplier"] == "Organization: Ubuntu"
    assert foo["externalRefs"][0]["referenceLocator"] == "pkg:deb/ubuntu/libfoo1@1%3A1.2-3ubuntu1?arch=amd64"
    assert pkgs["nexus-cli"]["supplier"] == "Organization: NexusOS"
    assert len(doc["relationships"]) == 2
    summary = (out / "nexusos.licenses.txt").read_text()
    assert "2 packages, 2 with machine-readable licences" in summary and "GPL-2+ (2)" in summary


def test_symlinks_never_leave_the_image_root(tmp_path):
    root = _root(tmp_path)
    (root / "usr/share/doc/escape").symlink_to("../../../../../../etc")
    assert sbom.inside(root, Path("usr/share/doc/escape/passwd")) in (None, root / "passwd")
