# Nexus Updates

Nexus Updates (`nexus-updates`, package `nexus-updates`) shows every update on one screen and
installs the ones you choose. It also appears in the Command Center's Software Center, as its
Updates and History tabs.

## Sources

| Source | What is listed | How it is installed | Undo |
|--------|----------------|---------------------|------|
| APT | Upgradable packages, grouped: Linux kernel, each security fix (per source package; more than 8 become one row), each NexusOS app, "N other system packages" | NexusOS admin helper: `apt.full-upgrade` when every APT row is ticked, otherwise `apt.upgrade-selected` (`apt-get install --only-upgrade`) | Snapshot taken first (below) |
| Flatpak | Per-user Flathub apps with a newer commit (runtimes update with them) | `flatpak update --user <ref>` | **Roll back** to the previous commit (`--commit=<hash>`) |
| Snap | Snaps with a refresh (`/v2/find?select=refresh`) | snapd REST; snapd asks polkit | **Revert** (snapd keeps the previous revision) |
| Firmware | `fwupdmgr get-updates --json` | `fwupdmgr update <device-id> --no-reboot-check`; fwupd asks polkit. Firmware is unticked by default and most of it is written during the next restart | fwupd |
| Nexus Applications | Installed apps whose registry version is newer | The same update as the Command Center (new release files, `docker compose pull` and `up`, ports stay on 127.0.0.1) | — |

Flatpak, Snap, Firmware and Nexus Applications can be turned off in **Settings**; APT is always
on. Each row shows its size, the version change, **Security** and **Restart needed** labels, and
its changelog: the newest Debian changelog entry for APT (`apt-get changelog`), fwupd's release
notes, or the list of packages for a grouped row.

## Installing

**Update N selected** simulates the APT part (unprivileged `apt-get --simulate`) and shows one
confirmation listing every package that is upgraded, newly installed or removed, plus every
Flatpak, snap, firmware and Nexus Application. Nothing changes before you press **Update**.
The admin helper plans again and refuses to run if the plan differs from what you confirmed.
QML only passes row keys; it never builds a command.

Order: snapshot → APT → Flatpak → Snap → firmware → Nexus Applications. If the snapshot fails,
APT is not upgraded. The other sources do not depend on it and still run.

`apt.upgrade-selected` names packages on the `apt-get install` command line. APT would mark them
as manually installed, so the helper records which were automatic (`apt-mark showauto`) and
restores those marks afterwards. `autoremove` keeps working.

## Snapshots

Before an APT upgrade that brings a new kernel, or that changes more packages than the threshold
(20 by default; **Settings → Snapshot before large upgrades**), the admin helper's
`system.snapshot` operation creates a snapshot. It uses Snapper (`snapper -c root create`) when
`/etc/snapper/configs/root` exists, otherwise Timeshift (`timeshift --create --scripted`). Without
either tool, no snapshot is taken and the summary card says so. Snapshots are never restored
automatically: **Restore snapshot** in History opens the snapshot tool.

## Restarting

NexusOS never restarts the computer without asking:

- `52nexusos-no-auto-reboot` sets `Unattended-Upgrade::Automatic-Reboot "false"`.
- Nexus Updates restarts only from **Restart now…** followed by **Restart** in its dialog.
- When `/run/reboot-required` exists, the Available page shows "Restart to finish installing updates".

## Schedule

- **Install security updates automatically**: the admin helper's `updates.auto` writes
  `/etc/apt/apt.conf.d/20auto-upgrades` (unattended-upgrades, daily). It needs the
  `unattended-upgrades` package.
- **Tell me when updates are available**: the user timer `nexus-updates-check.timer` (daily, on
  for every user) runs `nexus-updates --check --notify`. That only lists updates. It shows one
  notification per new set of updates and installs nothing. Turn it off per user with
  `systemctl --user disable nexus-updates-check.timer`.
- **Install system updates at the next restart**: PackageKit offline updates
  (`pkcon update --only-download`, then `pkcon offline-trigger`). They install during the next
  restart, which you start yourself.

## History

History merges APT's log (`/var/log/apt/history.log*`), snapd changes, fwupd history and Nexus
Updates' own log (`~/.local/share/nexus-updates/history.json`: the snapshot taken and the Flatpak
commit replaced, so they can be undone). It is grouped by day and can be filtered by source.

## Privileges

| Action | How |
|--------|-----|
| APT upgrade, automatic updates | NexusOS admin helper (`apt.full-upgrade`, `apt.upgrade-selected`, `updates.auto`; polkit `org.nexusos.agent.packages.manage`) |
| Snapshot | Admin helper `system.snapshot` (polkit `org.nexusos.agent.system.manage`); the label is validated, and the tool and arguments are fixed |
| Flatpak | Per user, no privileges |
| Snap, firmware, offline updates, restart | snapd, fwupd, PackageKit and logind ask polkit themselves |

## Files

| Path | Purpose |
|------|---------|
| `~/.config/nexusos/updates.json` | Preferences (sources, notifications, snapshot threshold) |
| `~/.local/share/nexus-updates/history.json` | Nexus Updates' own history (no secrets) |
| `/usr/lib/systemd/user/nexus-updates-check.{service,timer}` | Daily check and notification |
| `/etc/apt/apt.conf.d/52nexusos-no-auto-reboot` | unattended-upgrades never restarts |

## Command line

```
nexus-updates                      open the window (a second launch raises the first)
nexus-updates --view history       open on History (also: schedule, settings)
nexus-updates --check [--notify]   list updates as JSON, optionally notify; changes nothing
```
