# NexusOS Engineering Edition 1.0 — release notes

**Version** 1.0.0 · **Base** Ubuntu 26.04 LTS "resolute", amd64 · **Desktop** KDE Plasma 6 (Wayland)

NexusOS is an independent project based on Ubuntu. It is not an official Ubuntu product and
is not affiliated with or endorsed by Canonical Ltd.

## What is in 1.0

- **Nexus Command Center** — one native application for software (APT), settings, terminals
  and SSH, containers (Docker), Nexus applications, the NGINX gateway, storage, network,
  files and local AI (Ollama, installed on request). Runs as your user; privileged actions go
  through a polkit-authorized agent with an allow-list and an audit log.
- **`nexus` command** — the same functions from a terminal.
- **NexusOS desktop** — Plasma 6 with the NexusOS theme, status panel, launcher, wallpapers,
  login and lock screens.
- **Installer** — NexusOS-branded Calamares with:
  - erase disk with LVM (default), optional LUKS2 encryption;
  - custom layouts: add mount points with their own sizes;
  - reinstall over an existing NexusOS.
- **Boot** — "NexusOS GNU/Linux" boot menu, NexusOS splash (graphical and text mode), works
  with UEFI Secure Boot (Ubuntu's signed shim and GRUB).
- **Updates** — Ubuntu packages and security patches come from Ubuntu. NexusOS packages come
  from the signed NexusOS repository (`stable` channel), with `apt upgrade` or the Command
  Center. NexusOS packages never replace Ubuntu packages.

## System requirements

| | Minimum | Recommended |
|---|---|---|
| CPU | 64-bit x86 (amd64), 2 cores | 4 cores, virtualization enabled |
| Memory | 4 GB | 8 GB or more |
| Disk | 25 GB | 50 GB or more (containers, AI models) |
| Firmware | BIOS or UEFI (Secure Boot supported) | UEFI |
| Graphics | 128 MB video memory in a VM | any GPU with a Mesa or vendor driver |

VirtualBox: EFI on, 2+ CPUs, graphics controller **VMSVGA** with **128 MB** video memory,
3D acceleration off. Details: [installation.md](installation.md).

## Known issues

| Issue | Workaround |
|---|---|
| VirtualBox shows a black screen right after the boot menu | Video memory is below 128 MB. Set 128 MB (Display settings). At the boot menu, `e` and add `nomodeset` also works. |
| The installer once stopped at "Install bootloader" in VirtualBox (not reproduced since) | Wait 5 minutes; if it stays, report it with `/root/.cache/calamares/session.log` (Bug report template). |
| The lock screen shows only the clock until you click or press a key | Click or press any key; the password field appears. |
| Without network during installation, language packs and updates are skipped | Run `sudo apt update && sudo apt upgrade` after the first boot. |
| Embedded terminal, Dolphin and web UIs inside the Command Center window | Not in 1.0 (planned); they open in their own windows. |
| Some Command Center functions need real hardware to be fully useful (SMART, network rollback, format) | They degrade to a clear message in VMs. |

## Verify your download

```bash
sha256sum -c SHA256SUMS --ignore-missing          # the ISO line must say OK
gpg --verify SHA256SUMS.asc SHA256SUMS            # signed with the NexusOS release key
```

The release key fingerprint is in the README. Do not install an ISO whose checksum or
signature does not verify.

## Reporting problems

Bugs: GitHub issues, "Bug report". Security problems: privately, see
[SECURITY.md](../SECURITY.md) — never in a public issue.
