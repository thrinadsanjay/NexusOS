# Release process

## Versioning

| Thing | Scheme | Current |
|-------|--------|---------|
| Repository | SemVer `MAJOR.MINOR.PATCH[-pre]` | `0.2.0-dev` |
| Product identity (os-release `VERSION_ID`) | `MAJOR.MINOR` per Ubuntu LTS base | `1.0` (on 26.04) |
| Build (os-release `BUILD_ID`) | repository version | `0.2.0-dev` |
| Debian packages (9 sources) | `<semver>` with `~` for pre-releases | `0.2.0~dev1` |
| nexus-cli, nexus-core, nexus-center, nexus-agent | SemVer, tracks the repository | `0.2.0` |

All NexusOS packages share one version and are released together. Development
changelog entries use the `UNRELEASED` distribution; release entries use `resolute`.

## Release checklist

1. **Freeze** — create `release/X.Y.Z` from `develop`; only fixes land there.
2. **Bump versions** — `dch -v X.Y.Z -D resolute` in each `packages/*/debian/changelog`,
   `nexus_cli/__init__.py`, `packages/nexus-cli/pyproject.toml`, `configs/os-release/*`
   (`BUILD_ID`/`NEXUSOS_BUILD`), `CHANGELOG.md`. `validate_debian.py` checks alignment.
3. **Validate** — `scripts/validation/run-all.sh` and
   `validate_manifests.py --check-archive` must pass.
4. **Build packages** — `scripts/package/build-in-container.sh`; lintian without errors;
   `test-packages-container.sh` passes.
5. **Build ISO** — production pipeline (once implemented) in CI from the release tag only.
6. **Validate ISO** — `inspect-iso.sh --deep`; VM checklist in `docs/installation.md`
   (UEFI, Secure Boot, BIOS, install to virtual disk, encrypted install, removal tests);
   ISO size budget ≤ 5 GB.
7. **Checksums and signatures** — `scripts/build/checksums.sh generate`; sign
   `SHA256SUMS` with the offline NexusOS release key (`gpg --detach-sign --armor`).
   Publish the key fingerprint in the README and over a second channel.
8. **GitHub release** — a maintainer tags `vX.Y.Z` (signed tag) on `main` after the
   release PR is reviewed and merged, creates a **draft** release, attaches the ISO,
   `.deb`s, `SHA256SUMS`, `SHA256SUMS.asc`, package manifest and SBOM, and publishes
   after a second maintainer verifies the checksums.

CI never publishes releases or uploads ISOs from feature branches. The one exception is the
NexusOS APT repository's `testing` channel (below), which every development build updates.

## Releasing NexusOS Smart Edition 2.0

The repository is at `2.0.0~rc1` (product identity `2.0`). A test ISO of it boots to the live
desktop in QEMU (BIOS and UEFI with Secure Boot, `iso-boot-smoke.sh`, all checks pass). To make
the final release, on a machine with privileged Docker and about 35 GB free:

```bash
# 1. Wait until the "testing" channel has published 2.0.0~rc1 (APT repository workflow green),
#    install the rc ISO in a VM or on a spare PC, and check it with docs/installation.md.
# 2. Set the release version, commit, merge the release PR, and tag (signed) on main:
python3 scripts/release/set-version.py 2.0.0
python3 scripts/release/set-version.py 2.0.0 --check
git commit -am "NexusOS Smart Edition 2.0.0"     # then PR -> main
git tag -s v2.0.0 -m "NexusOS Smart Edition 2.0.0" && git push origin v2.0.0
# 3. Approve the nexusos-stable deployment: the stable channel is published with 2.0.0.
# 4. Build from the tag (a release build stops if the update repository is missing):
git checkout v2.0.0
scripts/package/build-in-container.sh
scripts/package/build-calamares.sh
iso/production/build.sh                       # build/iso/nexusos-2.0.0-amd64.iso
scripts/validation/iso-boot-smoke.sh build/iso/nexusos-2.0.0-amd64.iso
scripts/validation/iso-install-test.sh build/iso/nexusos-2.0.0-amd64.iso --scenario encrypted --uefi
# 5. Checksums, signature and the draft GitHub release (checklist above, steps 7-8).
```

Build the ISO after step 3: a `2.0.0` system follows `stable`, and `apt update` reports a
missing Release file until that channel exists. Installing on a PC: `docs/release-notes-2.0.md`.

## APT repository (updates)

Installed NexusOS systems update the NexusOS packages from a signed APT repository on GitHub
Pages: `https://thrinadsanjay.github.io/NexusOS/apt`. It carries **only NexusOS's own packages**
(our changes, tools, scripts and branding). Ubuntu packages (kernel, libraries, applications)
and Ubuntu's security patches keep coming from the Ubuntu archive, installed automatically by
`unattended-upgrades` as on Ubuntu. This is enforced twice:

- `build-apt-repo.sh` refuses to publish any package that is not a NexusOS package;
- `/etc/apt/preferences.d/nexusos.pref` (from `nexusos-archive-keyring`) gives every other
  package name from the NexusOS repository priority 100, so it can never replace an Ubuntu
  package, whatever version it claims.

| Channel | Published by | Versions | Used by |
|---|---|---|---|
| `stable` | a version tag `vX.Y.Z` on any branch, after a maintainer approves the `nexusos-stable` environment | the committed changelog version (must equal the tag) | systems installed from a release ISO (`1.0.0`) |
| `testing` | every push to `develop` or `feature/**` that changes packaged files | changelog version + build number (`0.2.0~dev1.57`) | systems installed from a release candidate or test ISO (`1.0.0~rc2`), and systems switched to testing |

What updates through it: the Command Center, `nexus` CLI, management agent, gateway, desktop
layout, launcher and status panel, themes, wallpapers, login screen, boot splash, GRUB naming
and default settings. New software arrives by adding it to `nexusos-desktop`'s dependencies.
Still needs a new ISO: changes to the installer (Calamares) and the live session, which only
matter for new installations.

### Pieces

- `packages/nexusos-archive-keyring`: the public key (`/usr/share/keyrings/nexusos-archive-keyring.asc`),
  `/etc/apt/sources.list.d/nexusos.sources` (deb822, `Signed-By`) and the APT pin. The channel
  comes from the package's own version: a release (`1.0.0`) follows `stable`, a pre-release or
  testing build (`1.0.0~rc2`, `…+testing.N`) follows `testing`. It is built only once the key exists.
- The ISO build (`iso/production/build-in-container.sh`) installs it **in every image** next to
  the Ubuntu archive (`ubuntu.sources`), so the NexusOS repository is enabled by default. A test
  image without the key gets a warning; a **release** build stops without it
  (`NEXUSOS_ALLOW_NO_UPDATE_REPO=1` overrides). The build also warns when the image's channel is
  not published yet, because installed systems would then report a missing Release file on
  `apt update`. The live checks verify the sources and the pin.
- `scripts/release/build-version.py`: build versions for testing, the tag check for stable.
- `scripts/release/build-apt-repo.sh`: builds the Pages site for one channel. The other channel
  is downloaded from the live site, its signature and every file's SHA256 are verified, and the
  build stops rather than drop it. It signs only with the key matching the committed public key.
- `.github/workflows/apt-repository.yml`: build, test, sign, deploy to Pages. The signing key
  reaches only the signing step.

### One-time setup (maintainer)

1. **Create the key** on a trusted machine: `scripts/release/create-archive-key.sh`. It writes
   the public key to `packages/nexusos-archive-keyring/keys/nexusos-archive.asc` (commit it)
   and the private key to `~/nexusos-archive-signing-key.asc`.
2. **Secret**: GitHub → Settings → Secrets and variables → Actions → New repository secret
   `NEXUSOS_ARCHIVE_SIGNING_KEY` = the whole private key file. Back the file up offline
   (encrypted), then `shred -u` it. Never commit it; `check_secrets.py` rejects PGP private keys.
3. **Pages**: Settings → Pages → Build and deployment → Source: **GitHub Actions**.
4. **Environments**: Settings → Environments →
   - `github-pages` → Deployment branches and tags → Selected branches and tags: add the
     branch rules `develop` and `feature/**`, and `v*` with **Ref type: Tag** (a `v*` branch
     rule does not let release tags deploy; the list header should read "… branches and 1 tag
     allowed"). By default only the default branch may deploy;
   - create `nexusos-stable` → Required reviewers: the maintainers who approve releases.
5. Commit the public key and push: the workflow publishes the first testing build. Publish the
   key fingerprint in the README.

### Using it

- New installations from an ISO built after step 5 have the repository enabled: a release ISO
  follows `stable`, a release candidate `testing`. Build the ISO after the channel has been
  published (step 5 for testing; the `vX.Y.Z` tag for stable).
- Older installations, once: `curl -fLO https://thrinadsanjay.github.io/NexusOS/apt/nexusos-archive-keyring.deb && sudo apt install ./nexusos-archive-keyring.deb`.
- Switch a system to testing: `sudo sed -i 's/^Suites: .*/Suites: testing/' /etc/apt/sources.list.d/nexusos.sources && sudo apt update && sudo apt upgrade`.
  Back to stable: the same with `stable`; APT keeps the newer testing versions until stable
  passes them (or `sudo apt install <package>/stable` to go back now).
- Check that updates work on a system: `nexus system repo` (`--json` for scripts) shows the
  channel, the signing key fingerprint, whether the last `apt update` fetched and verified the
  signed index (and when it was published), and each NexusOS package's installed and available
  version with where it comes from. `nexus version` and the Command Center window footer show
  the installed package version and channel, e.g. `1.0.0~rc2.15 (testing)`.
- A stable release: set the version in every changelog (`validate_debian.py` checks they
  match), merge, tag `vX.Y.Z`, push the tag, approve the `nexusos-stable` deployment.

### Key rotation

The key is valid for 5 years. To rotate: create a new key, ship a keyring package containing
both public keys, wait until systems have it, then sign with the new key only.
