# NexusOS Smart Edition 2.0 — release notes

**Version** 2.0.0 (release candidate 2.0.0~rc1) · **Base** Ubuntu 26.04 LTS "resolute", amd64 ·
**Desktop** KDE Plasma 6 (Wayland)

NexusOS is an independent project based on Ubuntu. It is not an official Ubuntu product and
is not affiliated with or endorsed by Canonical Ltd.

## What is new in 2.0

Everything in [1.0](release-notes-1.0.md), plus:

- **Nexus apps** for everyday work, installed by default:
  - **Files**: the default file manager. Tabs, Quick access, previews, archives, network
    places, phones and drives. Dolphin stays installed.
  - **Software**: Ubuntu (APT), Flathub and Snap in one store, with updates and repositories.
  - **Updates**: Ubuntu and NexusOS updates, firmware (fwupd) and update history.
  - **Tasks**: processes grouped by app, performance graphs, app history, startup apps, users
    and services. Ctrl+Shift+Esc opens it.
  - **Media**: video and music player (mpv).
  - **Browser**: a Chromium-based web browser (Qt WebEngine).
- **Sign in your way** (`nexus-auth`): face unlock, Nexus Phone Key (approve on your Android
  phone), fingerprint and FIDO2 security keys, set up under Command Center → Users & Sign-in.
  Every method goes through PAM and the password always works. Bluetooth proximity can wake
  the screen and lock it, never unlock it.
- **Phone camera**: a paired Android phone as the webcam for every app on the computer
  (Users & Sign-in → Phone camera; in the app, Use as camera).
- **Users & Sign-in**: add, edit and delete accounts, passwords, sessions, automatic sign-in,
  password rules and lockout after wrong passwords.
- **Security**: a 0–100 score with the things to improve, the firewall (ufw) with rules, open
  ports with the program listening, AppArmor/SELinux, Secure Boot, disk encryption, SSH,
  updates and app confinement.
- KDE apps show plain names (for example *Text Editor*, *Screenshot*) with NexusOS icons.

## Install on your PC

1. **Download** the ISO, `SHA256SUMS` and `SHA256SUMS.asc` and verify them (below).
2. **Back up** everything on the PC first. Installing with *Erase disk* deletes the whole disk.
3. **Write the ISO to a USB stick** (8 GB or more; its contents are erased):
   - Linux: `sudo dd if=nexusos-2.0.0-amd64.iso of=/dev/sdX bs=4M status=progress oflag=sync`,
     where `/dev/sdX` is the **USB stick** (check with `lsblk`; the wrong device loses its data),
     or use GNOME Disks / KDE ISO Image Writer.
   - Windows or macOS: balenaEtcher or Rufus (DD mode).
4. **Boot from the stick**: the boot menu key is usually F12, F11, F10, F8 or Esc. UEFI with
   Secure Boot on works.
5. Choose **Try or Install NexusOS Smart Edition**, then **Install NexusOS** on the desktop.
6. In the installer: language, keyboard, then the disk. **Erase disk** (LVM; tick *Encrypt
   system* for LUKS2, recommended on laptops) or **Manual** to keep other systems. Create your
   account: it is the administrator.
7. Restart, remove the stick, and sign in. Open Command Center → **Security** to check the
   score, and **Updates** to install the latest updates.

Dual boot with Windows: shrink the Windows partition from Windows first (Disk Management), then
choose *Install alongside* or *Manual* in the installer. Turn off Windows Fast Startup and
BitLocker suspends before changing partitions.

## System requirements

| | Minimum | Recommended |
|---|---|---|
| CPU | 64-bit x86 (amd64), 2 cores | 4 cores, virtualization enabled |
| Memory | 4 GB | 8 GB or more |
| Disk | 25 GB | 50 GB or more (containers, AI models) |
| Firmware | BIOS or UEFI (Secure Boot supported) | UEFI |
| Graphics | 128 MB video memory in a VM | any GPU with a Mesa or vendor driver |

Face unlock needs a camera; Phone Key needs an Android phone on the same network; fingerprint
needs a reader supported by fprintd.

## Updates

Ubuntu packages and security patches come from Ubuntu, unchanged. NexusOS packages come from
the signed NexusOS repository: a release (2.0.0) follows `stable`, a release candidate
(2.0.0~rc1) follows `testing`. NexusOS packages never replace Ubuntu packages.

## Known issues

| Issue | Workaround |
|---|---|
| VirtualBox shows a black screen right after the boot menu | Set video memory to 128 MB. At the boot menu, `e` and add `nomodeset` also works. |
| Without network during installation, language packs and updates are skipped | Run `sudo apt update && sudo apt upgrade` after the first boot. |
| Guest sessions and parental time limits | Not in 2.0 (planned). |
| Face unlock, Phone Key and fingerprint were tested with unit, container and VM tests, not on every camera, phone and reader | The password always works; report hardware that doesn't. |
| Some Command Center functions need real hardware (SMART, network rollback, format) | They show a clear message in VMs. |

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
