"""The NexusOS update repository: build versions, keyring package, workflow and secret rules."""

from __future__ import annotations

import email.utils
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
VERSION = ROOT / "scripts" / "release" / "build-version.py"
KEYRING = ROOT / "packages" / "nexusos-archive-keyring"
WORKFLOW = ROOT / ".github" / "workflows" / "apt-repository.yml"

sys.path.insert(0, str(VERSION.parent))
build_version = __import__("build-version")


def _copy_changelogs(tmp_path: Path, version: str) -> Path:
    for name in ("nexusos-defaults", "nexus-cli", "calamares"):
        log = tmp_path / "packages" / name / "debian" / "changelog"
        log.parent.mkdir(parents=True)
        log.write_text(f"{name} ({version}) UNRELEASED; urgency=medium\n\n  * x\n\n -- A <a@b>  date\n")
    return tmp_path


def _version(repo: Path, name: str) -> str:
    return (repo / "packages" / name / "debian" / "changelog").read_text().split("(")[1].split(")")[0]


def test_testing_builds_get_increasing_versions(tmp_path):
    repo = _copy_changelogs(tmp_path, "0.2.0~dev1")
    assert build_version.main(["testing", "57", "--repo", str(repo)]) == 0
    assert _version(repo, "nexusos-defaults") == "0.2.0~dev1.57"
    assert _version(repo, "calamares") == "0.2.0~dev1"  # rebuilt Ubuntu package: not touched
    assert build_version.testing_version("0.2.0", 3) == "0.2.0+testing.3"


def test_testing_builds_get_the_build_time(tmp_path):
    # the changelog date sets SOURCE_DATE_EPOCH, so every file's mtime: it must change per build,
    # or Qt's QML disk cache keeps the previous build's compiled widget code
    repo = _copy_changelogs(tmp_path, "0.2.0~dev1")
    assert build_version.main(["testing", "58", "--repo", str(repo)]) == 0
    text = (repo / "packages" / "nexusos-defaults" / "debian" / "changelog").read_text()
    trailer = text.splitlines()[-1]
    assert trailer.startswith(" -- A <a@b>  ") and trailer != " -- A <a@b>  date"
    stamp = email.utils.parsedate_to_datetime(trailer.split(">  ", 1)[1]).timestamp()
    assert abs(stamp - time.time()) < 60
    assert (repo / "packages/calamares/debian/changelog").read_text().endswith("date\n")  # untouched


@pytest.mark.skipif(shutil.which("dpkg") is None, reason="dpkg not installed")
def test_version_order_matches_the_channels():
    def lt(a: str, b: str) -> bool:
        return subprocess.run(["dpkg", "--compare-versions", a, "lt", b]).returncode == 0

    # committed < testing builds (in build order) < the release < testing builds after it
    assert lt("0.2.0~dev1", "0.2.0~dev1.1") and lt("0.2.0~dev1.9", "0.2.0~dev1.10")
    assert lt("0.2.0~dev1.250", "0.2.0") and lt("0.2.0", "0.2.0+testing.1")


def test_stable_requires_the_tag_to_match_every_package(tmp_path, capsys):
    repo = _copy_changelogs(tmp_path, "0.2.0")
    assert build_version.main(["stable", "v0.2.0", "--repo", str(repo)]) == 0
    assert build_version.main(["stable", "v0.3.0", "--repo", str(repo)]) == 1
    assert "does not match the tag" in capsys.readouterr().err
    assert _version(repo, "nexusos-defaults") == "0.2.0"  # stable never rewrites versions


def test_keyring_package_adds_a_signed_by_source():
    sources = (KEYRING / "nexusos.sources").read_text()
    fields = dict(line.split(": ", 1) for line in sources.splitlines() if ": " in line and not line.startswith("#"))
    assert fields["Suites"] == "stable" and fields["Components"] == "main"
    assert fields["URIs"].startswith("https://") and fields["URIs"].endswith("/apt")
    rules = (KEYRING / "debian" / "rules").read_text()
    assert fields["Signed-By"] == "/usr/share/keyrings/nexusos-archive-keyring.asc"
    assert "usr/share/keyrings/nexusos-archive-keyring.asc" in rules and "PRIVATE KEY" in rules
    desktop = (ROOT / "packages" / "nexusos-desktop" / "debian" / "control").read_text()
    assert "nexusos-archive-keyring" in desktop.split("Recommends:")[1].split("\n\n")[0]


def test_no_private_key_is_committed():
    for path in KEYRING.rglob("*"):
        if path.is_file():
            assert "PRIVATE KEY BLOCK" not in path.read_text(errors="ignore"), path


def test_workflow_channels_approval_and_secret_scope():
    wf = yaml.safe_load(WORKFLOW.read_text())
    on = wf[True] if True in wf else wf["on"]  # YAML 1.1 reads "on" as True
    assert "v*" in on["push"]["tags"] and "feature/**" in on["push"]["branches"]
    assert "main" not in on["push"]["branches"]
    jobs = wf["jobs"]
    assert jobs["approve"]["environment"] == "nexusos-stable" and "stable" in jobs["approve"]["if"]
    assert "approve" in jobs["publish"]["needs"]
    assert wf["permissions"] == {"contents": "read"}
    assert jobs["publish"]["permissions"]["pages"] == "write"
    # the signing key reaches exactly one step: the one that signs
    steps = [s for s in jobs["publish"]["steps"] if "NEXUSOS_ARCHIVE_SIGNING_KEY" in str(s)]
    assert len(steps) == 1 and "build-apt-repo.sh" in steps[0]["run"]
    assert wf.get("concurrency", {}).get("cancel-in-progress") is False


def test_secret_scan_catches_a_pgp_private_key(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts" / "validation"))
    import check_secrets

    sample = "-----BEGIN PGP " + "PRIVATE KEY BLOCK-----"
    assert any(p.search(sample) for p in check_secrets.PATTERNS.values())


def test_nexusos_repository_never_replaces_ubuntu_packages():
    pref = (KEYRING / "nexusos.pref").read_text()
    stanzas = [
        dict(ln.split(": ", 1) for ln in b.splitlines() if ": " in ln and not ln.startswith("#"))
        for b in pref.split("\n\n")
    ]
    host = (KEYRING / "nexusos.sources").read_text().split("URIs: https://")[1].split("/")[0]
    general = next(st for st in stanzas if st["Package"] == "*")
    assert general["Pin"] == f'origin "{host}"' and int(general["Pin-Priority"]) < 500
    own = next(st for st in stanzas if st["Package"] != "*")
    assert int(own["Pin-Priority"]) == 500 and own["Pin"] == general["Pin"]
    # every NexusOS binary package is in the pinned list, and the publisher allows the same names
    names = own["Package"].split()
    builder = (ROOT / "scripts" / "release" / "build-apt-repo.sh").read_text()
    allowed = [
        n for line in builder.splitlines() if line.strip().endswith(") ;;") and "nexus" in line
        for n in line.strip()[: -len(") ;;")].split("|")
    ]  # fmt: skip

    def matches(pkg: str, patterns: list[str]) -> bool:
        return pkg in patterns or any(n.endswith("*") and pkg.startswith(n[:-1]) for n in patterns)

    # every binary package built from packages/*/debian/control (except Ubuntu's rebuilt calamares)
    built = [
        line.split(":", 1)[1].strip()
        for control in (ROOT / "packages").glob("*/debian/control")
        if control.parts[-3] != "calamares"
        for line in control.read_text().splitlines()
        if line.startswith("Package:")
    ]
    assert len(built) >= 19
    for pkg in built:
        assert matches(pkg, names), f"{pkg} is missing from nexusos.pref"
        assert matches(pkg, allowed), f"{pkg} is missing from build-apt-repo.sh"
    assert "is not a NexusOS package" in builder
    assert "etc/apt/preferences.d/nexusos.pref" in (KEYRING / "debian" / "rules").read_text()


def test_keyring_channel_follows_the_package_version(tmp_path):
    """Release candidates and testing builds follow "testing", a release follows "stable"."""
    import shutil
    import subprocess

    import pytest

    if not shutil.which("make"):
        pytest.skip("make is not installed")
    rules = (KEYRING / "debian" / "rules").read_text()
    channel = next(line for line in rules.splitlines() if line.startswith("CHANNEL :="))
    probe = tmp_path / "Makefile"
    probe.write_text(f"{channel}\nall:\n\t@echo $(CHANNEL)\n")
    expected = {
        "1.0.0~rc2": "testing",
        "1.0.0~rc2.17": "testing",
        "1.0.0+testing.3": "testing",
        "1.0.0": "stable",
        "1.0.1": "stable",
    }
    for version, suite in expected.items():
        out = subprocess.run(["make", "-s", "-f", str(probe), f"DEB_VERSION={version}"], capture_output=True, text=True)
        assert out.stdout.strip() == suite, version
    assert "Suites: $(CHANNEL)" in rules
