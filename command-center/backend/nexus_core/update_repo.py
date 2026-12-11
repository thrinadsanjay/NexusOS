"""Status of the NexusOS update repository (APT, GitHub Pages).

Read-only. Answers "are NexusOS updates working on this machine?": the source
file and its channel, the signing key, whether the last ``apt update`` fetched
and verified the repository's index, and for every installed NexusOS package
the installed version, the newest available version and where each comes
from. Used by ``nexus system repo`` and the Command Center version line.
"""

from __future__ import annotations

import os
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

from pydantic import BaseModel

from nexus_core import runner
from nexus_core.models import HealthCheck

SOURCES = Path(os.environ.get("NEXUSOS_REPO_SOURCES", "/etc/apt/sources.list.d/nexusos.sources"))
PREFERENCES = Path(os.environ.get("NEXUSOS_REPO_PREFERENCES", "/etc/apt/preferences.d/nexusos.pref"))
KEYRING = Path("/usr/share/keyrings/nexusos-archive-keyring.asc")
APT_LISTS = Path(os.environ.get("NEXUSOS_APT_LISTS", "/var/lib/apt/lists"))

# The package names the APT pin lets the NexusOS repository supply (nexusos.pref).
PACKAGE_PATTERNS = (
    "nexusos-*",
    "nexus-cli",
    "python3-nexus-core",
    "plymouth-theme-nexusos",
    "calamares-settings-nexusos",
)
# The package whose version is "the NexusOS version" shown to people.
VERSION_PACKAGE = "nexusos-command-center"


class RepoPackage(BaseModel):
    name: str
    installed: str | None = None
    candidate: str | None = None
    # Where the candidate comes from: "NexusOS repository", "Ubuntu archive", "installed image"
    candidate_origin: str | None = None
    upgradable: bool = False


class RepoStatus(BaseModel):
    configured: bool
    uri: str | None = None
    channel: str | None = None
    key_fingerprint: str | None = None
    index_fetched_at: str | None = None
    index_published_at: str | None = None
    packages: list[RepoPackage] = []
    findings: list[HealthCheck] = []


def parse_sources(text: str) -> dict[str, str]:
    """First deb822 stanza of a .sources file (field names lower-cased)."""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            if fields:
                break
            continue
        if line.startswith("#") or line[0].isspace() or ":" not in line:
            continue
        key, _, value = line.partition(":")
        fields[key.strip().lower()] = value.strip()
    return fields


def list_prefix(uri: str, suite: str) -> str:
    """APT's file name prefix in /var/lib/apt/lists for a suite of a repository."""
    bare = re.sub(r"^[a-z+]+://", "", uri.rstrip("/"))
    return f"{bare}/dists/{suite}/".replace("/", "_")


def parse_policy(output: str) -> dict[str, dict]:
    """Parse ``apt-cache policy PKG...``: installed, candidate and each version's sources."""
    result: dict[str, dict] = {}
    current: dict | None = None
    version: str | None = None
    for line in output.splitlines():
        if line and not line[0].isspace() and line.endswith(":"):
            current = {"installed": None, "candidate": None, "sources": {}}
            result[line[:-1]] = current
            version = None
            continue
        if current is None:
            continue
        stripped = line.strip()
        if stripped.startswith("Installed:"):
            value = stripped.split(":", 1)[1].strip()
            current["installed"] = None if value == "(none)" else value
        elif stripped.startswith("Candidate:"):
            value = stripped.split(":", 1)[1].strip()
            current["candidate"] = None if value == "(none)" else value
        elif stripped.startswith("Version table:"):
            continue
        else:
            match = re.match(r"^(?:\*\*\* )?(\S+) (-?\d+)$", stripped)
            if match:
                version = match.group(1)
                current["sources"].setdefault(version, [])
            elif version and re.match(r"^-?\d+ ", stripped):
                current["sources"][version].append(stripped.split(" ", 1)[1])
    return result


def origin_of(sources: list[str], uri: str | None) -> str:
    if uri and any(uri.rstrip("/") in s for s in sources):
        return "NexusOS repository"
    remote = [s for s in sources if "://" in s]
    if any("ubuntu" in s.split("/")[2] for s in remote):
        return "Ubuntu archive"
    if remote:
        return "other repository"
    return "installed image"


def installed_nexus_packages() -> list[str]:
    result = runner.run(["dpkg-query", "-W", "-f", "${db:Status-Abbrev}\t${Package}\n", *PACKAGE_PATTERNS])
    names = []
    for line in result.stdout.splitlines():
        status, _, name = line.partition("\t")
        if status.startswith("ii") and name:
            names.append(name)
    return sorted(set(names))


def installed_version(package: str = VERSION_PACKAGE) -> str | None:
    result = runner.run(["dpkg-query", "-W", "-f", "${Version}", package])
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def channel(sources: Path | None = None) -> str | None:
    try:
        return parse_sources((sources or SOURCES).read_text(encoding="utf-8")).get("suites") or None
    except OSError:
        return None


def version_label() -> str | None:
    """'1.0.0~rc2.15 (testing)': the installed NexusOS version and update channel."""
    version = installed_version()
    if not version:
        return None
    suite = channel()
    return f"{version} ({suite})" if suite else version


def _key_fingerprint() -> str | None:
    if not KEYRING.exists():
        return None
    result = runner.run(["gpg", "--batch", "--with-colons", "--show-keys", str(KEYRING)], timeout=15)
    for line in result.stdout.splitlines():
        if line.startswith("fpr:"):
            return line.split(":")[9] or None
    return None


def _release_date(path: Path) -> str | None:
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("Date:"):
                return parsedate_to_datetime(line[5:].strip()).astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    except (OSError, TypeError, ValueError):
        return None
    return None


def collect() -> RepoStatus:
    findings: list[HealthCheck] = []
    try:
        fields = parse_sources(SOURCES.read_text(encoding="utf-8"))
    except OSError:
        fields = {}
    if not fields.get("uris"):
        findings.append(
            HealthCheck(
                name="Update repository",
                status="fail",
                detail=f"not configured ({SOURCES} is missing)",
                hint="Install it with: sudo apt install nexusos-archive-keyring",
            )
        )
        return RepoStatus(configured=False, findings=findings)

    uri = fields["uris"].split()[0]
    suite = fields.get("suites", "").split()[0] if fields.get("suites") else None
    status = RepoStatus(configured=True, uri=uri, channel=suite)
    findings.append(HealthCheck(name="Update repository", status="ok", detail=f"{uri} ({suite} channel)"))

    status.key_fingerprint = _key_fingerprint()
    if KEYRING.exists():
        findings.append(HealthCheck(name="Signing key", status="ok", detail=status.key_fingerprint or str(KEYRING)))
    else:
        findings.append(HealthCheck(name="Signing key", status="fail", detail=f"{KEYRING} is missing"))

    findings.append(
        HealthCheck(
            name="APT pin",
            status="ok" if PREFERENCES.exists() else "warn",
            detail="only NexusOS packages come from this repository"
            if PREFERENCES.exists()
            else f"{PREFERENCES} is missing: the repository could replace Ubuntu packages",
        )
    )

    # APT keeps a repository's InRelease only after its signature verified.
    inrelease = APT_LISTS / (list_prefix(uri, suite or "") + "InRelease")
    if inrelease.exists():
        status.index_fetched_at = datetime.fromtimestamp(inrelease.stat().st_mtime, UTC).strftime("%Y-%m-%d %H:%M UTC")
        status.index_published_at = _release_date(inrelease)
        findings.append(
            HealthCheck(
                name="Signed index",
                status="ok",
                detail=f"verified and fetched {status.index_fetched_at}"
                + (f"; published {status.index_published_at}" if status.index_published_at else ""),
            )
        )
    else:
        findings.append(
            HealthCheck(
                name="Signed index",
                status="warn",
                detail="not fetched yet, or its signature did not verify",
                hint="Run: sudo apt update  (look for errors about thrinadsanjay.github.io)",
            )
        )

    names = installed_nexus_packages()
    policy = parse_policy(runner.run(["apt-cache", "policy", *names], timeout=30).stdout) if names else {}
    for name in names:
        info = policy.get(name, {})
        installed, candidate = info.get("installed"), info.get("candidate")
        origin = origin_of(info.get("sources", {}).get(candidate, []), uri) if candidate else None
        status.packages.append(
            RepoPackage(
                name=name,
                installed=installed,
                candidate=candidate,
                candidate_origin=origin,
                upgradable=bool(installed and candidate and installed != candidate),
            )
        )
    upgradable = [p.name for p in status.packages if p.upgradable]
    from_repo = [p.name for p in status.packages if p.candidate_origin == "NexusOS repository"]
    if upgradable:
        findings.append(
            HealthCheck(
                name="NexusOS updates",
                status="info",
                detail=f"{len(upgradable)} package(s) can be upgraded",
                hint="Install them with: sudo apt upgrade  (or nexus system update)",
            )
        )
    elif from_repo:
        findings.append(
            HealthCheck(name="NexusOS updates", status="ok", detail="up to date with the NexusOS repository")
        )
    else:
        findings.append(
            HealthCheck(
                name="NexusOS updates",
                status="warn" if inrelease.exists() else "info",
                detail="the repository offers none of the installed NexusOS packages",
                hint=f"Check that the {suite} channel has been published",
            )
        )
    status.findings = findings
    return status
