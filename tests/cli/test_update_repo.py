"""``nexus system repo``: the NexusOS update repository status."""

from __future__ import annotations

import json

from nexus_core import runner, update_repo

URI = "https://thrinadsanjay.github.io/NexusOS/apt"
SOURCES = f"""# NexusOS updates
Types: deb
URIs: {URI}
Suites: testing
Components: main
Signed-By: /usr/share/keyrings/nexusos-archive-keyring.asc
"""
POLICY = f"""nexus-cli:
  Installed: 1.0.0~rc2
  Candidate: 1.0.0~rc2.15
  Version table:
     1.0.0~rc2.15 500
        500 {URI} testing/main amd64 Packages
 *** 1.0.0~rc2 100
        100 /var/lib/dpkg/status
nexusos-command-center:
  Installed: 1.0.0~rc2.15
  Candidate: 1.0.0~rc2.15
  Version table:
 *** 1.0.0~rc2.15 500
        500 {URI} testing/main amd64 Packages
        100 /var/lib/dpkg/status
nexusos-theme:
  Installed: 1.0.0~rc2
  Candidate: 1.0.0~rc2
  Version table:
 *** 1.0.0~rc2 100
        100 /var/lib/dpkg/status
"""
DPKG = "ii \tnexus-cli\nii \tnexusos-command-center\nii \tnexusos-theme\nrc \tnexusos-gateway\n"
INRELEASE = "Origin: NexusOS\nSuite: testing\nDate: Fri, 11 Dec 2026 12:40:00 UTC\n"


def test_parse_sources_and_list_prefix():
    fields = update_repo.parse_sources(SOURCES)
    assert fields["uris"] == URI and fields["suites"] == "testing"
    assert (
        update_repo.list_prefix(URI, "testing") + "InRelease"
        == "thrinadsanjay.github.io_NexusOS_apt_dists_testing_InRelease"
    )


def test_parse_policy_and_origin():
    policy = update_repo.parse_policy(POLICY)
    cli = policy["nexus-cli"]
    assert cli["installed"] == "1.0.0~rc2" and cli["candidate"] == "1.0.0~rc2.15"
    assert update_repo.origin_of(cli["sources"]["1.0.0~rc2.15"], URI) == "NexusOS repository"
    assert update_repo.origin_of(cli["sources"]["1.0.0~rc2"], URI) == "installed image"
    ubuntu = ["500 http://archive.ubuntu.com/ubuntu resolute-updates/main amd64 Packages"]
    assert update_repo.origin_of(ubuntu, URI) == "Ubuntu archive"


def _setup(monkeypatch, tmp_path, *, fetched=True, sources=True):
    src = tmp_path / "nexusos.sources"
    if sources:
        src.write_text(SOURCES)
    pref = tmp_path / "nexusos.pref"
    pref.write_text("Package: *\n")
    lists = tmp_path / "lists"
    lists.mkdir()
    if fetched:
        (lists / "thrinadsanjay.github.io_NexusOS_apt_dists_testing_InRelease").write_text(INRELEASE)
    monkeypatch.setattr(update_repo, "SOURCES", src)
    monkeypatch.setattr(update_repo, "PREFERENCES", pref)
    monkeypatch.setattr(update_repo, "APT_LISTS", lists)
    monkeypatch.setattr(update_repo, "KEYRING", tmp_path / "missing.asc")

    def run(args, timeout=None, env=None):
        if args[0] == "dpkg-query" and "${Version}" in args:
            return runner.CommandResult(tuple(args), 0, "1.0.0~rc2.15", "")
        if args[0] == "dpkg-query":
            return runner.CommandResult(tuple(args), 0, DPKG, "")
        if args[0] == "apt-cache":
            return runner.CommandResult(tuple(args), 0, POLICY, "")
        return runner.CommandResult(tuple(args), 1, "", "")

    monkeypatch.setattr(runner, "run", run)


def test_collect_reports_updates_from_the_repository(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    status = update_repo.collect()
    assert status.configured and status.channel == "testing" and status.uri == URI
    assert status.index_published_at == "2026-12-11 12:40 UTC"
    by_name = {p.name: p for p in status.packages}
    assert set(by_name) == {"nexus-cli", "nexusos-command-center", "nexusos-theme"}  # rc = removed
    assert by_name["nexus-cli"].upgradable and by_name["nexus-cli"].candidate_origin == "NexusOS repository"
    assert not by_name["nexusos-command-center"].upgradable
    findings = {f.name: f for f in status.findings}
    assert findings["Signed index"].status == "ok"
    assert findings["Signing key"].status == "fail"  # keyring path missing in this test
    assert findings["NexusOS updates"].detail == "1 package(s) can be upgraded"
    assert update_repo.version_label() == "1.0.0~rc2.15 (testing)"


def test_collect_not_fetched_and_not_configured(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, fetched=False)
    findings = {f.name: f for f in update_repo.collect().findings}
    assert findings["Signed index"].status == "warn" and "apt update" in findings["Signed index"].hint

    other = tmp_path / "other"
    other.mkdir()
    _setup(monkeypatch, other, sources=False)
    status = update_repo.collect()
    assert not status.configured and status.findings[0].status == "fail"


def test_repo_cli(cli, monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    keyring = tmp_path / "key.asc"
    keyring.write_text("key")
    monkeypatch.setattr(update_repo, "KEYRING", keyring)
    result = cli("system", "repo", "--json")
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["channel"] == "testing" and len(data["packages"]) == 3
    text = cli("system", "repo")
    assert text.exit_code == 0 and "NexusOS repository" in text.output and "1.0.0~rc2.15" in text.output
    version = cli("version")
    assert "1.0.0~rc2.15 (testing)" in version.output
