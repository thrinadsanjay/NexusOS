# NexusOS desktop: launcher rail and System Status panel

The Engineering Edition desktop has two persistent elements and nothing else:

```
 ┌──┐                                                                   ┌──┐
 │N │  NexusOS logo → Command Center                         status  ●  │N │
 │⌂ │  Show Desktop                                          clock  11:39│  │
 │▦ │  Application menu (Kickoff)                                  Thu 30│  │
 │▭ │  Files                                                   Wi-Fi  ◉  │◉ │
 │>_│  Terminal                        wallpaper              Bluetooth  │ᛒ │
 │⬡ │  Containers   (only if Docker is installed)                  VPN  │⛨ │
 │▣ │  Virtual Machines (only if virt-manager is installed)    battery  │▮ │
 │☁ │  Cloud Platform                                        CPU/RAM/disk│% │
 │AI│  AI Assistant (only if Ollama is installed)                  expand│‹ │
 │──│
 │◆²│  Open applications without a shortcut (window count)
 │──│
 │› │  All shortcuts (expanded launcher)                notification bell │🔔│
 └──┘                                                                   └──┘
```

* **Left: launcher rail.** Icon-only, floating, centred vertically. Hover shows the name, click
  starts the application or brings its window forward, a dot marks running applications. The
  last icon opens the expanded launcher (every shortcut with its name and description).
  **Add or remove apps:** right-click an icon → *Add application…* (search every installed
  application), *Remove from panel*, *Move up/down*; or the same in the launcher settings.
  Added applications are stored as `app:<desktop id>` in the widget's `items`. In a horizontal
  panel the icons form a row.
  **Open applications:** applications that are running but have no shortcut appear under the
  shortcuts (before *All shortcuts*), between two thin lines, with a badge when they have two or
  more windows. Hovering any running application, shortcut or not, shows its windows: a live
  picture of each (Wayland; the application icon on X11 or for a minimised window), the title and
  a close button. Click a picture to switch to that window. Clicking the icon brings the last used
  window forward; when the application is already in front it moves to its next window, and a
  single window in front is minimised. Middle-click opens a new window. **Keep on panel** (in
  the preview or the right-click menu) turns an open application into a shortcut. The section is
  the `showRunning` setting of the lower launcher (*Shortcut settings… → Open applications*);
  `runningSkip` (default `logo,home`) names the shortcuts of the upper launcher, so the Command
  Center is not listed twice.
* **Right: System Status rail.** Clock, date, network, Bluetooth, VPN, battery, CPU, memory, disk,
  expand, and the notification bell. A click (or Meta+Alt+S) opens the **System Status panel**:
  header with calendar, pin and settings; Wi-Fi/Bluetooth/VPN/notification tiles; the
  **Networks** list (one row per interface: wired, Wi-Fi with its on/off switch, mobile); the
  Wi-Fi tile or row opens the **Wi-Fi box** (current network with Disconnect and Forget, other
  networks with Connect, a password field for a new secured one); battery;
  CPU/RAM/GPU/disk rings; health and alerts; storage; services; Focus, Settings, Lock, Power.
* **Centre:** the wallpaper. There is no top bar, taskbar or system tray.

## Architecture

Everything is native Plasma 6: two panels from the look-and-feel layout script, two Plasma applets
written in QML, and Plasma's own Kickoff and notifications applets. There is no replacement shell
and no extra daemon.

| Part | Where | What it uses |
|------|-------|--------------|
| Layout | `desktop/panels/org.kde.plasma.desktop-layout.js` | two floating vertical panels (`left`, `right`), `lengthMode: fit`, `hiding: dodgewindows` (maximized windows use the full screen; the rail returns when the pointer touches its edge) |
| Launcher rail | `desktop/plasmoids/org.nexusos.launcher` | TaskManager model (running dots, open applications, activation), KWin screencasting through PipeWire (window previews, `Thumbnail.qml`), `kioclient exec` (launch), .desktop + `TryExec` (availability) |
| Application menu | `org.kde.plasma.kickoff` | upstream, NexusOS grid icon |
| System Status | `desktop/plasmoids/org.nexusos.status` | see data sources |
| Notification bell | `org.kde.plasma.notifications` | upstream; Plasma shows pop-ups only while this applet exists |
| Health/alerts backend | `nexus system desktop-status --json` (`nexus_core.desktop_status`) | systemd, cached APT simulation, `df` |
| Optional tools | `org.nexusos.{containers,cloud,ai-assistant}.desktop` | `TryExec=docker` / `nexus-center` / `ollama` |

### System Status data sources

| Indicator | Source | Updates |
|-----------|--------|---------|
| Clock, date | QML timer aligned to the minute | once a minute |
| CPU, memory, GPU, disk | KSystemStats sensors (`cpu/all/usage`, `memory/physical/usedPercent`, `gpu/all/usage`, `disk/all/usedPercent`) | pushed by ksystemstats, rate-limited to 2 s |
| Network, Wi-Fi switch | plasma-nm (`NetworkStatus`, `EnabledConnections`, `Handler.enableWireless`) | event-driven; connection names re-read with `nmcli` when NetworkManager reports a change |
| Networks list (interfaces) | `nmcli -t -f DEVICE,TYPE,STATE,CONNECTION device`, read with the active connections when NetworkManager reports a change; loopback, bridges, veth, tunnels and Wi-Fi P2P are left out | wired Connect/Disconnect runs `nmcli device connect|disconnect <interface>` with the interface name checked against `[A-Za-z0-9_.-]{1,15}` |
| Wi-Fi box | plasma-nm (`NetworkModel` + `AppletProxyModel`, `Handler.activateConnection` / `addAndActivateConnection` / `deactivateConnection` / `removeConnection` / `requestScan`), as Plasma's own network applet | created only while the box is open; a Wi-Fi password goes to NetworkManager (stored like any plasma-nm connection), never to a shell; enterprise (802.1X) networks open NetworkManager's own dialog. Turning Wi-Fi on lets NetworkManager connect to a saved network; if none is connected after 12 s the box opens by itself |
| VPN | active `vpn` / `wireguard` connections (same `nmcli` read) | on change |
| Bluetooth, switch | BluezQt `Manager` (`bluetoothOperational`, `bluetoothBlocked`, devices) | event-driven |
| Battery, charging, time, health | PowerDevil/UPower via the `powermanagement` data engine | event-driven; hidden without a battery |
| Notifications, Focus mode | notification server model (`unreadNotificationsCount`) and settings (`notificationsInhibitedUntil`) | event-driven |
| Health, alerts, storage, services | `nexus system desktop-status --json` | every 5 min (configurable) and whenever the panel opens; APT part cached 30 min |

GPU, battery and Bluetooth sections disappear when the hardware is not there. Docker, Ollama, the
Command Center and a browser are never required for the desktop to work.

### Behaviour

* Click the rail (not hover) to open; click outside or press Escape to close; the pin keeps it open.
  The open/pinned state is stored in the applet configuration and restored at login. Closing the
  System Status panel folds it back: calendar, Networks, Health and Storage closed, scrolled to the
  top, the Wi-Fi box closed.
* Every section links to its Command Center page (`nexus-center --page …`); the panel itself stays
  a control surface.
* Switches run as the logged-in user through NetworkManager and BlueZ polkit rules; nothing in the
  desktop widgets uses sudo.
* A rail dragged to another edge comes back with `nexus system restore-panels --reset` (both
  rails recreated in their default places; launcher shortcuts and added applications kept).
* A missing rail (removed by accident in edit mode) comes back with `nexus system restore-panels`
  or the **Restore NexusOS Panels** application (KRunner: Alt+Space, "restore panels"). It runs
  the layout script in restore mode: only the missing rail is created again; the wallpaper,
  other panels and the other rail stay. A rail hidden under a maximized window is not missing:
  touch that screen edge with the pointer.
* Keyboard: Meta+Alt+A expanded launcher, Meta+Alt+S System Status, Meta+N notification history;
  Tab and arrow keys move between rail icons, Enter activates.

### Conflicts resolved

* **Notification pop-ups** need Plasma's notifications applet, so it stays, as the rail's bell.
* **Volume and brightness keys** are handled by Plasma services (`audioshortcutsservice`, PowerDevil)
  and keep working without the tray.
* **Removed with the tray:** application tray icons (StatusNotifierItem), clipboard history and the
  removable-device popup. The network and Bluetooth applets' full menus remain one click away in
  System Settings from the panel tiles.

## Application names

The bundled applications carry NexusOS names in menus, the launcher, KRunner and the task
switcher. The list is `desktop/apps/app-names.conf` (installed as
`/usr/share/nexusos/app-names.conf`):

| Application | Shown as | Icon |
| --- | --- | --- |
| Dolphin | Files | `nexus-files` |
| Konsole | Terminal | `nexus-terminal` |
| Filelight | Disk Usage | `nexus-disk-usage` |
| KInfoCenter | System Information | `nexus-system-info` |
| System Monitor | System Monitor | `nexus-system-monitor` |
| Partition Manager | Partitions | `nexus-partitions` |
| Kate | Nexus Code | upstream |
| Ark | Nexus Pack | upstream |
| Gwenview | Nexus Lens | upstream |
| Okular | Nexus Docs | upstream |
| Spectacle | Nexus Snap | upstream |
| System Settings | Nexus Control | upstream |

The web browser is Nexus Browser, a NexusOS application (see `docs/nexus-browser.md`).

* The upstream packages are not changed. `/usr/lib/nexusos/nexusos-app-names` writes renamed
  copies of their `.desktop` files (same desktop id) to `/var/lib/nexusos/xdg-data/applications`:
  `Name=` replaced, translated names dropped, `Icon=` set when the table names a NexusOS icon
  (installed by nexusos-desktop in `hicolor/scalable/apps`), the upstream name added to
  `Keywords` (searching "Konsole" still finds Terminal), everything else unchanged.
* The applications themselves are not patched, so their own About dialogs and any title that
  the program sets itself keep the upstream name.
* The session's `nexusos-xdg.sh` puts `/var/lib/nexusos/xdg-data` first in `XDG_DATA_DIRS`, so the
  copy wins over `/usr/share/applications`. Log out and back in after the first install.
* The nexusos-desktop postinst runs the generator, and a dpkg trigger on `/usr/share/applications`
  runs it again whenever an application is installed, updated or removed. Removing nexusos-desktop
  removes the copies and the original names come back.
* Window titles and the applications' own About dialogs still show the upstream name.

## Wallpapers and lock screen

`branding/tools/generate-wallpapers.py` generates the landscape masters (deterministic, design-token
colours only): **NexusOS** (default, logo and wordmark), **Aurora** (no branding), **Summit** (dawn),
**Hex Grid** (minimal); plus the existing Abstract and Engineering. The lock screen shows a slideshow
of them (`/usr/share/nexusos/xdg/kscreenlockerrc`). Application-menu category icons are generated by
`branding/tools/generate-category-icons.py` into the Nexus icon theme.

## Colors & Themes: three Nexus looks

System Settings → Colors & Themes offers three NexusOS looks on every page. **Nexus** (dark teal)
is the default; **Nexus Midnight** (navy with the teal accent) and **Nexus Light** (light surfaces,
deeper teal) apply only when chosen. Picking a **Global Theme** sets all the pages below at once;
each page can also be changed on its own.

| Page | Nexus | Nexus Midnight | Nexus Light |
| --- | --- | --- | --- |
| Global Theme | `org.nexusos.nexus.desktop` | `org.nexusos.midnight.desktop` | `org.nexusos.light.desktop` |
| Colors | Nexus | NexusMidnight | NexusLight |
| Plasma Style | `nexus` | `nexus-midnight` | `nexus-light` |
| Window Decorations | Nexus (Aurorae) | Nexus Midnight | Nexus Light |
| Icons | Nexus (over Breeze Dark) | Nexus Midnight (over Breeze Dark) | Nexus Light (over Breeze) |
| Cursors | Nexus Cursors | Nexus Midnight Cursors | Nexus Light Cursors |
| System Sounds | Nexus | Nexus Midnight | Nexus Light |
| Splash Screen | Nexus | Nexus Midnight | Nexus Light |
| Wallpaper (Global Theme) | NexusOS | Aurora | Summit |

* **Application Style** stays Breeze: Qt widget styles are compiled plugins, so Breeze draws the
  widgets and the colour scheme gives them the Nexus colours.
* **Login Screen (SDDM)** already has four NexusOS screens, chosen in Command Center → System
  Settings → Login screen.
* The colours come from `branding/design-tokens.json` (`variants`). Two generators write the
  committed sources: `scripts/build/generate_theme_colors.py` (colour schemes, Konsole) and
  `scripts/build/generate_theme_packages.py` (global themes and splash screens, Plasma styles,
  Aurorae decorations, the Midnight and Light icon sets, cursor SVGs with hotspots, and the sound
  themes' note lists). `validate_branding.py` fails when they are out of date.
* The package build renders the previews (`rsvg-convert`), turns the cursor SVGs into X cursors at
  24–64 px (`desktop/cursors/build-cursors.sh`, `xcursorgen`) and plays the sound notes into
  Ogg Vorbis files (`desktop/sounds/synth-sounds.py`, `oggenc`). The artwork and the chimes are
  original; cursors fall back to Breeze and sounds to Ocean for anything not drawn.
* Plasma 6.3 and later ship Aurorae separately, so `nexusos-theme` depends on `kwin-style-aurorae`.

## Verification

`scripts/validation/plasma-session-container.sh --screenshots DIR` boots a real Plasma 6 Wayland
session in a container and checks the layout (left rail, right rail, no top/bottom panel, no tray or
taskbar), that both widgets load without QML errors, the status backend, the lock-screen default, and
takes screenshots of the desktop, the open System Status panel and the expanded launcher.
