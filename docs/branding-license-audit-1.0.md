# NexusOS 1.0 — branding and licence audit

Audited image: `1.0.0~rc1` test ISO (2026-12-07, 1889 packages), from its squashfs, read only.
Repeat for every release candidate; the SBOM step is scripted (below).

## Ubuntu name and artwork

NexusOS is based on Ubuntu and says so; it must never look like an official Ubuntu product.

| Where users see it | Finding | Status |
|---|---|---|
| Boot menu, boot splash (graphical and text) | "NexusOS GNU/Linux", NexusOS splash | ✅ |
| Login screen, lock screen, wallpapers, desktop | NexusOS (`nexus` SDDM theme, NexusOS wallpapers and look-and-feel) | ✅ |
| Installer | NexusOS branding, slides and pages | ✅ |
| `/etc/os-release`, `/etc/issue`, `/etc/issue.net` | NexusOS (Ubuntu originals diverted to `*.ubuntu`) | ✅ |
| Console/SSH login greeting (`/etc/update-motd.d/00-header`, `10-help-text`) | Said "Welcome to Ubuntu 26.04.1 LTS" with Ubuntu documentation and Ubuntu Pro links | ✅ fixed: NexusOS greeting and links (Ubuntu originals diverted, restored on removal) |
| Application menu | No entry named after Ubuntu | ✅ |
| `/usr/share/pixmaps/ubuntu-logo*` (base-files) | Files present, not referenced by any NexusOS screen | Kept: part of an essential Ubuntu package, never shown |
| `/usr/share/sddm/themes/ubuntu-theme` | An alternatives link that points to Breeze; the active theme is `nexus` | Kept: no Ubuntu artwork |
| `plymouth-theme-ubuntu-text` | Only the splash *module*; NexusOS's own text theme uses it with NexusOS colours and title | Kept (dependency) |
| `/etc/lsb-release` | `DISTRIB_ID=Ubuntu` | Kept on purpose: third-party installers test it to detect an Ubuntu-compatible system; `os-release` carries the NexusOS identity and `ID_LIKE=ubuntu debian` |
| Login greeting: Ubuntu Pro/ESM status, "new release available" | From `ubuntu-pro-client` and `update-manager-core`; factual messages about Ubuntu packages | Kept; release-upgrade prompt is a maintainer decision (`docs/release-1.0.md`) |
| KDE web shortcut "ubuntu" (kio) | A search shortcut for Ubuntu packages | Kept |

Trademark notice: README and release notes say NexusOS is not an official Ubuntu product and
is not affiliated with or endorsed by Canonical Ltd.; Ubuntu is a registered trademark of
Canonical Ltd.

## Package origins and licences

- **1878** packages from the Ubuntu archive, **11** NexusOS packages, nothing else (no
  third-party repositories in the image).
- Non-free items: `amd64-microcode`, `intel-microcode`, `firmware-sof-signed`
  (`non-free-firmware`, redistributable; the same firmware Ubuntu ships).
- **1653** packages have machine-readable (DEP-5) copyright files; the SBOM lists their
  declared licences in SPDX form. The other **236** say NOASSERTION in the SBOM; their
  licence text is in `/usr/share/doc/<package>/copyright` in the image.
- NexusOS code, configuration and artwork: GPL-2.0-or-later (`LICENSE`); every NexusOS
  package has a DEP-5 `debian/copyright`.

## SBOM

```bash
scripts/release/iso-sbom.sh build/iso/nexusos-1.0.0-amd64.iso      # next to the ISO:
#   nexusos-1.0.0-amd64.spdx.json      SPDX 2.3: every package, version, source, licences, purl
#   nexusos-1.0.0-amd64.licenses.txt   licence -> packages
```

Attach both to the GitHub release with the ISO, `SHA256SUMS` and the package manifest.
