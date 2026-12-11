# NexusOS 1.0 — release checklist

The first production release: **NexusOS Engineering Edition 1.0**, packages and tools
version **1.0.0**, git tag **`v1.0.0`**, based on Ubuntu 26.04 LTS. Release candidates are
`1.0.0~rc1`, `1.0.0~rc2`, … (`scripts/release/set-version.py`), tagged `v1.0.0-rc1`, … and
published to the `testing` channel only.

Status: ✅ done · 🔄 in progress · ⬜ open. Owner: **M** = maintainer (needs your accounts,
keys, hardware or a decision) · **C** = can be done in the repository.

## 1. Blocking bugs

| | Item | Owner | Notes |
|---|---|---|---|
| ⬜ | "Install bootloader" hang (seen once, VirtualBox) | M + C | Not reproduced in QEMU (BIOS 26 s). Re-test in VirtualBox with EFI on; if it hangs, collect `/root/.cache/calamares/session.log` and the `grub`/`os-prober` process list. |
| ✅ | Black screen after GRUB in VirtualBox | — | 16 MB video memory; documented (128 MB, VMSVGA). Installer warning: §4. |
| ✅ | Boot menu and text-mode splash said Ubuntu | — | Fixed (NexusOS GNU/Linux; NexusOS text splash). |

## 2. Test matrix (one release-candidate ISO, every row green)

Automated rows run with `scripts/validation/iso-install-test.sh` (QEMU); manual rows follow
`docs/installation.md`.

| Firmware | Scenario | How | Status |
|---|---|---|---|
| BIOS | erase disk, LVM (default) | automated `auto-lvm` | ✅ rc1 (install, bootloader < 2 min; first boot covered by the UEFI and reinstall rows) |
| BIOS | encrypted (LUKS2) + passphrase at boot | automated `encrypted` | ✅ rc1 (passphrase prompt, login, desktop, panel, lock/unlock); ✅ rc2 with on-demand NGINX and opt-in apport: `nexus system boot-report` runs, no device waits, resume setting valid; neither nginx nor apport in the slowest units (software emulation: 130 s total) |
| BIOS | custom: new mount point with its own size | automated `custom` | ✅ before rc1 |
| BIOS | reinstall over an existing NexusOS (reuse/resize LVs) | automated `reinstall` | ✅ rc1 (standard install over the `nexus` VG + first boot: login, desktop, panel, lock/unlock) |
| UEFI | erase disk, LVM | automated `auto-lvm --uefi` | ✅ rc1 (install + first boot: login, desktop, panel, lock/unlock) |
| UEFI + Secure Boot | boots shim → signed GRUB → NexusOS | `iso-boot-smoke.sh` (OVMF secboot) | ✅ rc1 (17/18 smoke checks; the login-greeting check was added after rc1 was built: rc2) |
| BIOS | live session: apps, Command Center, install from desktop | automated `live-apps` | ✅ rc1 (installer starts from the desktop icon; Terminal and Files open beside it) |
| VirtualBox (EFI, VMSVGA 128 MB) | erase + encrypted + custom by hand | manual | ⬜ M |
| Spare physical machine (optional, disk you can wipe) | erase disk | manual | ⬜ M |
| Installed system | update from the `testing` channel with `apt upgrade` | manual after §3 | ⬜ M |

Every first boot checks: unlock prompt (encrypted), NexusOS login screen, desktop, status
panel, launcher, lock and unlock.

rc1 results (2026-12-07): every automated row passed; no "Install bootloader" hang in four
installs (bootloader step 90 s – 2 min). Fixed after rc1, to verify on rc2 with
`iso-boot-smoke.sh` and one install: NexusOS console/SSH login greeting, the installer's
video-memory warning (VirtualBox only, check by hand with 16 MB), the versioned ISO name.

rc2 results (2026-12-07, `nexusos-1.0.0-rc2-20261207-amd64.iso`): boot smoke 18/18 (BIOS,
UEFI Secure Boot, live session, NexusOS login greeting); live-apps passes (the installer starts
from the desktop icon with the new video-memory check in front of it). Still by hand: the
VirtualBox rows, including the video-memory warning with 16 MB.

## 3. Updates

| | Item | Owner |
|---|---|---|
| ✅ | Signed APT repository, `stable` + `testing`, Ubuntu packages only from Ubuntu | — |
| ✅ | The repository is enabled by default in every image next to the Ubuntu archive (release ISO → `stable`, release candidate → `testing`); a release build stops without the archive key | — |
| ⬜ | Archive key, `NEXUSOS_ARCHIVE_SIGNING_KEY` secret, Pages, environments (`docs/release-process.md`) | M |
| ⬜ | First `testing` publication; an installed VM upgrades from it | M |
| ⬜ | Decide: NexusOS updates automatic (unattended-upgrades origin) or manual (today) | M |

## 4. Installer and first run

| | Item | Owner |
|---|---|---|
| ✅ | Warns about too little video memory (VirtualBox/VMware, before Calamares starts), RAM (< 4 GB) and disk (< 25 GB, blocks) — from rc2 | — |
| ✅ | Dark installer pages, NexusOS failure dialog, NexusOS login and lock screens | — |

## 5. Identity, legal, security

| | Item | Owner |
|---|---|---|
| ✅ | One version everywhere (`set-version.py --check` in the tests) | — |
| ⬜ | Public maintainer contact instead of `maintainers@nexusos.invalid` (38 files) | M (choose the address) |
| ✅ | No Ubuntu logos or artwork shown; login greeting fixed; trademark wording ([audit](branding-license-audit-1.0.md)) | — |
| ✅ | Licences of everything shipped: SPDX SBOM (`scripts/release/iso-sbom.sh`) | — |
| ⬜ | Decide: keep Ubuntu's "new release available" prompt (`Prompt=lts`) or turn it off until NexusOS supports the next base | M |
| ✅ | `SECURITY.md`; enable GitHub private vulnerability reporting (Settings → Security) | C ✅ / M ⬜ |
| ⬜ | Release key (offline, separate from the archive key) for `SHA256SUMS.asc`; fingerprint in the README | M |

## 6. Build and publish (maintainer)

1. Merge the release branch into `main` through a reviewed pull request.
2. `scripts/release/set-version.py 1.0.0`, commit, tag `v1.0.0` (signed tag), push the tag.
3. Approve the `nexusos-stable` deployment: the `stable` channel gets 1.0.0.
4. On a clean build machine, from the tag: `nexusos-build --full` (no saved base system).
5. `scripts/build/checksums.sh generate`, sign `SHA256SUMS` with the release key;
   `scripts/release/iso-sbom.sh <iso>` for the SBOM.
6. GitHub release (draft first): ISO, `SHA256SUMS`, `SHA256SUMS.asc`, package manifest,
   SBOM, release notes (`docs/release-notes-1.0.md`). A second person verifies the checksums,
   then publish.

## 7. Documentation

| | Item | Owner |
|---|---|---|
| ✅ | Release notes and known issues (`docs/release-notes-1.0.md`) | — |
| ✅ | README: download, verify, requirements, VirtualBox settings | — |
| ✅ | Issue templates (bug report, feature request) | — |
