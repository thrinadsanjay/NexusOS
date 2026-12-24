# Nexus Software

Nexus Software (`nexus-software`, package `nexus-software`) is the NexusOS app centre. It
replaces Plasma Discover, which the image does not install.

## Sources

| Source | Default | How apps are installed | Updates |
|--------|---------|------------------------|---------|
| APT: Ubuntu archive | Always on | NexusOS admin helper (`apt.install`, `apt.remove`, `apt.purge`) | With the system |
| APT: NexusOS repository | Always on | Same | With the system |
| Flathub | Off | `flatpak --user` (no password; only for the signed-in user) | Separately |
| Snap Store | Off | snapd REST API (`/run/snapd.socket`); snapd asks polkit itself | Automatic (snapd) |
| Nexus Applications | On (listing only) | Opens the Command Center, which installs them | Command Center |

Turning on Flathub or the Snap Store when `flatpak` or `snapd` is missing first shows the APT
plan that installs it; the source is enabled only once that succeeds. Flathub is added per user
(`flatpak remote-add --user --if-not-exists flathub`). Nexus Software never adds APT
repositories or PPAs. Use the Command Center's Software Center to manage repositories.

## One app, several sources

Apps from AppStream (DEP-11 for APT, AppStream XML for Flathub) are merged by AppStream id. The
app page lists each source with version, size, sandboxing ("No sandbox" for APT packages,
"Sandboxed" or "Classic" for Flatpak/Snap) and how it updates. APT is selected by default.
Before installing a Flatpak or snap, its permissions are shown (home folder access, devices,
D-Bus, network; high-risk ones are marked).

## Install and remove

1. Nexus Software simulates the change (`apt-get --simulate` as the user) and shows every
   package that will be added, upgraded or removed.
2. Nothing runs until the user confirms.
3. APT changes are sent to the admin helper as a typed operation with the package name and the
   expected change list. The helper plans again as root and refuses to run if the plan differs.
   QML only passes an app key and a source kind; it never builds a command.

Removing an app offers "Also remove its settings and data" as a separate choice (APT: `purge`,
planned and confirmed again; Flatpak: `--delete-data`; Snap: `purge`).

## In the Command Center

The Command Center's Software Center embeds the same interface and controller (no copy): its
Apps, Installed and Sources tabs are Nexus Software, without the app's own sidebar (categories
appear as a row of pills). Password requests go to the Command Center's password box, and
Nexus Applications open on the Command Center's Applications page. The remaining tabs are the
Command Center's own: Updates, History, Repositories (signed NexusOS repositories) and
Packages (every APT package with dependencies, Purge, and an Installed list).

`nexusos-command-center` depends on `nexus-software`. If it is missing anyway, the Software
Center says so and shows only the package tabs. The QML type `NexusSoftware.Backend` is
registered before the Command Center's QML engine starts; the controller is created the first
time the page is opened.

## Privacy

Screenshots come from the app's AppStream metadata, and star ratings are one anonymous request
to the Open Desktop Ratings Service, cached for 7 days. Both can be turned off in
Sources → Privacy; the catalogue itself is read from local AppStream files.

## Files

| Path | Contents |
|------|----------|
| `~/.config/nexusos/software.json` | Source and privacy preferences |
| `~/.cache/nexus-software/` | Parsed catalogue and ratings cache |

## Command line

```bash
nexus-software                         # open
nexus-software --app org.gimp.GIMP     # open an app page
nexus-software --search "video editor"
```

A second launch hands the request to the running window (D-Bus `org.nexusos.Software`).
