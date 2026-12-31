# Changelog

All notable changes to NexusOS are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/) for repository releases (see
`docs/release-process.md` for how this maps to the product version `1.0`).

## [Unreleased] — 2.0.0 Smart Edition (release candidates 2.0.0~rc1, …)

NexusOS 1.0 was not released on its own: its release candidates and everything since ship as
**NexusOS Smart Edition 2.0** (os-release `VERSION_ID="2.0"`, `VARIANT_ID=smart`). Release
notes: `docs/release-notes-2.0.md`.

### Added
- Command Center user menu (your picture, bottom left): Edit profile, Change password, Users &
  Sign-in, Settings, Lock screen, Switch user, Sleep, Log out, Restart, Shut down (through
  Plasma's own confirmation).
- **Profile** page for your own sign-in methods, phones and history; Users & Sign-in keeps
  the administration (accounts, sessions, password rules, services, recovery, phone camera).
- Phone camera: a paired Android phone as the webcam for every app (v4l2loopback device
  "Nexus Phone Camera"); administrator switch under Users & Sign-in, **Use as camera** in
  Nexus Phone Key. One-time tokens from signed requests, pinned TLS, local network only;
  face unlock never reads from software cameras.
- Users & Sign-in: **Install** when `nexus-auth` is missing, instead of a hint.
- Applications: a **Sign-in details** card on installed apps that declare `contract.signin`
  (Cloud Desktop, Ansible UI, NexusOps, Private Cloud): username and generated passwords,
  hidden until Show, with Copy (kept out of the clipboard history) and a note where the
  password only applies on the app's first start.
- Command Center → Security: a **security score** (0–100) with the things to improve, a
  **Sign-in** tab (lockout, password rules, fingerprint, security key, face, Phone Key), the
  **program** listening on each open port, and Nexus applications whose confinement is off,
  with **Turn back on**. Checks that can't be read here are left out of the score.
- Sign-in methods (`nexus-auth`), per account, under Command Center → Users & Sign-in →
  Security & Authentication:
  - **Face unlock**: OpenCV YuNet and SFace, with models checksum-verified. Templates are
    encrypted and no pictures are kept. A 7-step setup has a camera preview and a test.
  - **Nexus Phone Key**: pairing by QR code over pinned TLS with a 6-digit confirmation, and
    approval with the phone's fingerprint or PIN on short-lived, single-use signed challenges.
  - **Bluetooth proximity**: rotating IDs. It can wake the screen and never unlocks.
  - **Remote tap-to-unlock**: through the lock screen's own PAM stack.

  Every decision goes through PAM (`pam_nexus.so` on SDDM and the Plasma lock screen) and the
  password always works. PAM files are backed up, validated and restorable (`nexus-auth-pam`),
  and services, logs, devices, revocation and sign-in history are shown on the page. See
  `docs/nexus-auth.md`.
- **Nexus Tasks** (`nexus-tasks`): the NexusOS task manager. Ctrl+Shift+Esc opens it.
  - Processes grouped by app (from the systemd app unit, or the desktop entry's Exec), plus
    background and system processes, with CPU, memory and disk use.
  - End task, end process tree, priority, and open file location. Processes are matched by PID
    and start time.
  - Performance: 60-second graphs for the CPU (and each logical processor), memory, disks,
    network adapters and GPUs.
  - App history, startup apps (per-user overrides only), users and sign-out, and systemd
    services (system and your own).
  - Anything needing an administrator goes through polkit (systemd/logind D-Bus calls,
    `pkexec kill|renice` with numeric arguments).
  See `docs/nexus-tasks.md`.
- **Files** (`nexus-files`): the NexusOS file manager. It replaces Dolphin as the default for
  folders; Dolphin stays installed under its own name.
  - Tabs, breadcrumbs, search, and a command bar.
  - Navigation pane with Quick access, This PC, Network and Trash.
  - Details and large-icon views with thumbnails, and a details pane with previews.
  - Background copy/move/delete with progress and replace/skip/keep-both questions.
  - Right-click menu with Open with, Compress/Extract, Send to, Checksums and Properties.
  - Windows shares, SFTP and WebDAV through GVfs (passwords typed into GIO's prompt, never
    stored), phones over MTP, and removable drives.
  - The trash, the thumbnail cache and the clipboard are shared with other desktop apps.
  See `docs/nexus-files.md`.
- Account management in Users & Sign-in:
  - Add, edit and delete accounts: name, picture, administrator rights, a fixed list of
    groups (never `docker`), lock, expiry and failed sign-ins.
  - Set or change passwords. Your own goes through `passwd`; others' go to `chpasswd` on stdin.
  - Sign sessions out; automatic sign-in.
  - Password rules (pwquality) and lockout after failed sign-ins (faillock).
  - Fingerprint (fprintd) and FIDO2 security keys (pam_u2f, with `nouserok` so accounts
    without a key keep their password).

  Changes go through the agent's new `org.nexusos.agent.users.manage` action. Guard rails:
  no self-delete, self-lock or self-demote, and the last administrator stays. CI checks it
  with the real tools as root in an Ubuntu 26.04 container
  (`scripts/validation/accounts-container.sh`).

### Fixed
- Security Overview: the Disk and boot tile opened Privileges; it opens App protection, where
  disk encryption and Secure Boot are shown.
- Phone camera: the service failed to start with only "control process exited". The module
  is now loaded by `nexus-phone-camera --load-module`, which explains a missing
  `linux-modules-v4l2loopback-generic` (now recommended) or a `v4l2loopback` already loaded by
  another program; the Command Center shows that reason and turns the switch back off.
- Nexus Browser: passkeys and security keys (WebAuthn) work. Qt WebEngine leaves the prompts to
  the browser and there were none, so sites such as GitHub waited forever ("Waiting for input
  from browser interaction"). A dialog now guides through the FIDO2 key: account choice, PIN
  (or setting one), touch, errors with Try again, and Cancel, which tells the site.
- Cloud Desktop: xrdp sessions now start KDE Plasma on X11. Install (and Update, for existing
  installations) writes a NexusOS `/etc/xrdp/startwm.sh` running `startplasma-x11`; the original
  is kept as `startwm.sh.nexusos-orig` and used if Plasma X11 is missing.
- A page whose Python code fails to load (e.g. the Command Center and python3-nexus-core from
  different builds) showed a blank page: it now shows the reason, with Retry.
- Compiled QML is cached per content (`~/.cache/nexusos/qmlcache/<hash>`), so a package built
  with the same file timestamps can no longer keep running an old page's QML.
- NexusOps install failed with "cannot expose privileged port 389": LDAP is now published on
  127.0.0.1:1389 (editable in the install dialog's Ports tab). Install now refuses any published
  port below `net.ipv4.ip_unprivileged_port_start` before a container starts, and the Docker
  error, if it still happens, says which port to change.
- NexusOps install failed with "open sysctl kernel.domainname file: reopen fd 8: permission
  denied": the NexusOS overlay removes `domainname` from OpenLDAP (rootless Docker cannot set it).
  The same error from any application now says which setting to remove; Add/Edit application
  flags `domainname` (blocking, one-click Remove) and `sysctls` (warning).
- After a failed install the application's own leftover containers no longer make its ports
  show as "in use"; the next install replaces them.
- Login screen: the SDDM drop-in asked for a Wayland greeter without naming a compositor, so
  SDDM tried `weston` (not installed) and fell back to a rootless X11 greeter that kept the GPU
  after login; Plasma (Wayland) then could not take the display and the machine looked frozen
  or was power-cycled. The greeter now runs in KWin (`[Wayland] CompositorCommand=kwin_wayland`).
- Local AI: "Nexus AI" in the menu opened a terminal with `nexus ai status` only; it now opens
  the Command Center AI page (chat and models) and is hidden in favour of "Nexus AI Assistant",
  which offers the terminal status as a right-click action. The AI page, its menu entry and its
  sidebar item no longer require an `ollama` program on the host: Ollama installed as a Nexus
  Application (a container) counts, and the "not installed" banner is gone while Ollama answers.
- Gateway: saving a route with an invalid field (e.g. an upper-case route id) failed silently and
  closed the dialog; the dialog now stays open and names the problem, and route ids are typed in
  lower case.
- Launcher rail: the shared window-preview item was drawn inside the panel (a window picture
  behind the icons) whenever another tooltip, such as the Application Launcher's, was showing.

### Changed
- Security page: Overview (each area's status shown large, then a detail; Sign-in counts the
  methods beyond the password), Firewall (status, defaults, logging, one tile per rule with Delete, Add a rule),
  Open ports (one tile per port with its firewall state and Allow), App protection, Sign-in,
  SSH, Updates and Privileges show tiles (icon, status,
  detail) instead of rows with button-like pills; a tile with a chevron opens the page where
  that setting is changed (Sign-in methods → Profile, password rules → Users & Sign-in).
- Renamed to **NexusOS Smart Edition 2.0**: os-release, `/usr/lib/nexusos/release`, console
  banners, logos, wallpapers, the installer, the boot menu and package descriptions. Version
  2.0.0~rc1 for every package; `scripts/release/set-version.py` now also covers the desktop apps
  and `nexus-auth`. The installer slideshow shows the Nexus apps and sign-in methods.
- Bundled KDE applications have plain names and NexusOS icons in menus, the launcher and
  KRunner: Files (Dolphin), Terminal (Konsole), Disk Usage (Filelight), System Information
  (KInfoCenter), System Monitor and Partitions (Partition Manager). `app-names.conf` takes an
  optional icon column; the upstream name stays searchable. The rail launcher uses the same
  names and opens Nexus Browser.
- Nexus Applications: Install opens a dialog with tabs (Access, Components, Ports, Settings,
  Models, Review) instead of listing every setting on the page. Ports show free / in use with a
  one-click next free port; settings have readable names; passwords and keys are folded away.
  NexusOps' SMTP port is a checked port like the web and API ports.
- Nexus Applications: host ports and configuration variables can be edited before install
  (*Settings before install*) and after (*Settings*). Ports are Compose variables
  (`127.0.0.1:${VAR:-default}`), so a port already in use no longer blocks an install; the health
  check, Gateway backend and *Open* follow the chosen port, and a changed web port re-proposes
  the Gateway route. Editing the Compose file did not clear the "port … is already in use" check,
  which read the registry's fixed ports.
- Activity History is now **Logs** with tabs: Activity, System (journal by level), Applications
  (every installed Nexus Application, per container), Services (system services found on this
  computer) and Gateway; search, line count and live refresh on each.
- NexusApps: the Apps category opens Nexus Applications directly (no pages panel) on a new
  overview: counts, memory used, what needs attention with a fix-it action, installed
  applications with status, CPU, memory, address and available updates, and what can be
  installed. The AI chat moved to Workspace.
- Command Center navigation: Home holds the dashboard only, Activity History moved to System,
  and the last category is now **NexusApps** with Nexus Applications, the AI chat and every
  installed application.
- Nexus Applications: cards with an icon and status dot, status text, ☆ and a ⋮ menu; the detail
  header has a status pill, a meta line, **Open**, ☆ and ⋮ (the button bar is gone); the
  operation panel shows only while an operation runs or after a failure.
- Private-network access can use `http://` (protocol picker in the address field, HTTPS by
  default, with a warning); internet access stays HTTPS.
- Security page rebuilt with tabs (Overview, Firewall, Open ports, App protection, SSH, Updates,
  Privileges). Listening ports show whether the firewall lets them through, with **Allow** from
  the local network or anywhere; firewall rules can be added and deleted.
- Admin helper: "from the local network" firewall rules cover all private IPv4 ranges (not only
  192.168.0.0/16); new `delete-rule` action that checks the rule text before deleting.
- Nexus AI: Open WebUI is optional (Components switch at install and later; CLI
  `--components`, `nexus apps components`). The separate Open WebUI card is gone: installing or
  updating Nexus AI replaces it and moves its chats in. Application cards show only the name,
  status and health.
- Command Center: pages and applications open in the same window by default; separate windows
  only from the application menu or KRunner, or with *Open in new window* (now a button on each
  hovered entry). The panel footer shows the user's name again with a plain hide button; the
  hint box is gone. Nexus Applications is less wordy (summary only, no integration details,
  shorter access and settings texts).
- Ollama and Open WebUI are one Nexus Application, **Nexus AI**: one Compose project and
  network (Open WebUI reaches Ollama as `http://ollama:11434`), one card with one
  Start/Stop/Restart and health view, health checks on both containers, persistent volumes for
  models and chats (chats are backed up). Ports stay on 127.0.0.1 (API 11434, web chat 3000);
  the Gateway picker offers only the web chat, never the unauthenticated Ollama API. Existing
  Ollama installs update in place and keep their models; the separate Open WebUI entry is
  marked replaced, and install/update name it if it still holds port 3000.

### Added
- Nexus Updates (`nexus-updates`): APT, Flatpak, Snap, firmware (fwupd) and Nexus Applications
  updates on one screen. Each update shows security and restart-needed labels, its changelog and
  its size. APT is grouped into the kernel, security fixes, NexusOS apps and "other packages".
  You tick what to install and confirm one plan. Large APT upgrades (a new kernel, or more than 20
  packages) take a Snapper or Timeshift snapshot first. Flatpak updates can be rolled back and
  snaps reverted from History. Automatic security updates (unattended-upgrades) and
  install-at-next-restart (PackageKit) are under Schedule. A daily user timer notifies about new
  updates and installs nothing. NexusOS never restarts the computer without asking: unattended-upgrades'
  automatic reboot is off, and the app restarts only after you confirm. The Command Center's
  Software Center shows Nexus Updates in its Updates and History tabs. New admin helper
  operations: `apt.upgrade-selected` (restores "automatically installed" marks),
  `updates.auto` and `system.snapshot`.
- Nexus Software (`nexus-software`), the NexusOS software centre: one card per app with a choice
  of source (version, size, sandboxing and how it updates), categories, search, screenshots,
  star ratings and an Installed list. APT (Ubuntu and the NexusOS repository) is always on;
  Flathub and the Snap Store stay off until turned on in Sources, which installs `flatpak` or
  `snapd` through the same confirmed APT plan. Nexus Applications are listed and open in the
  Command Center. Every install and removal is simulated first and confirmed with the full list
  of package changes; APT changes go through the admin helper's typed operations (re-planned and
  checked by the helper), Flatpak apps are installed per user and snaps through snapd's own
  authorization. Removal offers "also remove settings and data" separately, and Flatpak and Snap
  permissions are shown before installing. It never adds repositories or PPAs, and screenshots
  and ratings (one anonymous request, cached for a week) can be turned off.
- The Command Center's Software Center embeds Nexus Software (same interface and controller):
  Apps, Installed and Sources tabs, followed by its own Updates, History, Repositories and a new
  Packages tab (the package search with dependencies, Purge and an Installed list, which
  replaces the old "Search & browse" and "Installed" tabs).
- Nexus Browser (`nexus-browser`), the NexusOS web browser, replaces Falkon in the desktop image:
  Qt WebEngine with a QML interface in the NexusOS design. DuckDuckGo search by default (Google,
  Bing, Brave, Startpage, Ecosia, Wikipedia selectable); horizontal or vertical tabs with
  pinning, groups and session restore; EasyList/EasyPrivacy tracker and ad blocking, HTTPS
  upgrade, Do Not Track/GPC and third-party cookie blocking; a site panel with compact
  permission tiles and cookie clearing; private windows; downloads that hold programs and
  disguised files until kept; passwords in KDE Wallet only, filled on request; bookmarks,
  history, a new tab page with the Nexus Applications from Command Center; Appearance settings
  (theme, accent, dark pages, compact toolbar, zoom); PDF viewer; import from Firefox,
  Chromium-based browsers and Falkon; "Make default". See `docs/nexus-browser.md`.
- Nexus Media (`nexus-media`), the NexusOS video and music player: Qt 6/QML in the NexusOS
  design, libmpv/FFmpeg playback with hardware decoding. Library of watched folders (Continue
  watching, Recently added, Videos, Music by album or song, search); on-video controls with
  seek-bar previews, chapters, subtitle and audio track menus (delay, size, style, external
  files), speed, A-B loop, screenshots, queue, picture-in-picture and full screen; a Now Playing
  view for music with cover art, equalizer and ReplayGain; resume, MPRIS media keys, a single
  window for files opened from Dolphin, and an opt-in "Make default". Installed with the desktop
  (`manifests/desktop.yaml`). See `docs/nexus-media.md`.
- Nexus Applications: an application's page shows its README and a Details panel (source
  repository, pinned release commit, category, why it is experimental, memory, ports, what it
  provides and needs, notes) instead of empty space. The README is the installed release's copy,
  or GitHub's at the pinned commit (cached per commit; retried when offline); images, badges and
  raw HTML are removed, so the page loads nothing from other sites, and links open in the browser.
- Nexus Applications: *Turn off AppArmor/SELinux for this application*, off by default, in the
  install dialog's Review tab and on an installed application's page (confirmation, containers
  recreated), plus `nexus apps install --no-confinement` and `nexus apps confinement <id> on|off`.
  It adds `apparmor=unconfined` / `label=disable` only for what Docker here actually applies;
  with rootless Docker (no AppArmor profiles) the switch is disabled and says why.
- Home: a **Terminal** button (Ctrl+Alt+T) opens a popup with the folder, the five most recent
  folders and the installed shells; it replaces the "New local terminal" dialog.
- **SSH Connections** (was Terminal & SSH): grouped server list with reachability dots and
  favorites; Overview (connection, tunnels, trusted host key, notes), Files (SFTP with path
  bar, drag-and-drop upload, transfer progress) and History. Add a connection by pasting an
  ssh command or importing `~/.ssh/config`; a tabbed dialog (Connection, Sign-in, Jump &
  tunnels, Advanced) picks a key from `~/.ssh` (weak keys marked), creates an Ed25519 key,
  copies it to the server (`ssh-copy-id` in Konsole), or saves a password or key passphrase
  in KDE Wallet per connection. The first Connect checks the host key (new: fingerprint and
  *Trust and connect*; changed: stop). Production servers ask before connecting.
- Nexus Applications: **Add** an application from a Docker Compose file (upload, paste or a Git
  repository URL). The file is analysed into a form with tabs (Basics, Services, Ports, Settings,
  Storage, Safety, Review): ports move to 127.0.0.1 with port variables, folders become volumes,
  secrets are generated and example values dropped, and the Docker socket, privileged or
  host-namespace containers and builds are refused with one-click fixes; `:latest` images can be
  pinned to their current digest. Added for this user (`~/.local/share/nexusos/custom-apps`) or,
  with a toggle, for every user (`/etc/nexusos/apps`, privileged operation `apps.custom.save`).
  **Edit definition…** edits any application, built-in ones as a separate copy with
  **Restore original**.
- Command Center: end-to-end application health (containers, service endpoint, web interface,
  Gateway route and approval/apply state, NGINX, certificate, request through the Gateway),
  checked in the background while the Command Center runs, with a Health panel per application,
  health on the cards and next to Gateway routes, one notification per change, and
  `nexus apps health [APP] [--json]` (exit status 1 when unhealthy).
- Command Center: Compose editor (Containers → Compose → Edit Compose…, or Edit Compose on a
  Nexus Application) with a visual form per service (names, image and tag, environment,
  ports, volumes, networks, restart, depends_on, health check, command/entrypoint, CPU and
  memory, labels), a YAML tab and Preview & Apply (`docker compose config`, diff with secrets
  masked, backup before writing, optional `up -d`). Nexus Applications are changed through a
  `nexus.override.yaml` kept on updates; other Compose projects are edited in place.
- Install asks for the access (deployment target): this computer only (default), private network
  or internet, both through the Nexus Gateway (HTTPS; LAN-only rules or a public certificate;
  internet only for applications with their own sign-in). Container ports always stay on
  127.0.0.1. The choice can be changed after the install; `nexus apps install --access`.
  `nexus apps install` no longer proposes a LAN route unless `--access lan` is given.
- Nexus Applications lifecycle shows the actual Docker state: per-container state, health,
  image and ports, polled automatically; Start/Stop/Restart/Update show their phases
  (Starting/Stopping/Restarting, Pulling → Recreating, checking) and only finish once Docker
  reports the containers running or stopped, otherwise they fail with Docker's message and the
  container's last log lines. Back up shows progress, Uninstall its removal status, and the last
  operation with its time is kept. Live logs follow `docker compose logs` (redacted). Buttons
  are disabled while an operation runs.
- Applications open in their own window: Nexus AI, Containers, Nexus Applications and
  installed Nexus Applications (Ansible UI, Forge, Cloud Desktop, …) start as separate windows
  from the navigation, Favourites, search, page links, application cards and menu entries,
  while the Command Center keeps running. A setting turns this off.
- Command Center navigation in two levels: a category rail (Favourites, Home, System,
  Workspace, Infrastructure, AI) and a pages panel with a one-line description per page.
  **Favourites**: pin any page or Nexus Application (installed or not) with its star or a
  right-click; pinned items also sit as icons under the rail. The show/hide button for the
  pages panel moved to the bottom of the rail next to the user, away from the page icons.
- Command Center navigation: icons on every entry; the panel collapses to icons (button or
  Ctrl+B, names on hover) and has an **Auto-hide** setting (icons; the full panel slides over the
  page while pointed at). Both are remembered.
- Separate windows: any Command Center page opens in its own window (`--page <id>
  --standalone`, header pop-out button or right-click → *Open in new window*) that keeps running
  after the Command Center closes, and installed Nexus Applications with a web interface open in
  an app window (`--app <id>`, Qt WebEngine; external links go to the browser). Each can be
  added to the application menu. Windows are single-instance: a second start raises the open one,
  and `nexus-center --page X` switches a running Command Center to X.
- Nexus AI (formerly "Local AI" in the Command Center): redesigned chat. A message box of fixed
  height (about four lines; longer text scrolls inside it) with Enter to send and Shift+Enter for
  a new line, persona (system prompt) and creativity/context pop-ups, text-file attachments
  (up to four files of 256 KiB) and a Stop button. Chats are grouped by date with search, rename
  and delete; replies show code blocks with language, line numbers, syntax colours, Copy and
  Save as…, plus Copy/Regenerate and token speed for the latest reply; an estimated context
  gauge, model picker with loaded state, "jump to latest", Markdown export and a new-chat screen
  with suggestions. A reply stopped inside a code block keeps the block closed.
- Gateway route dialog: **Container** picker listing running containers that publish a port on
  this host; choosing one fills the backend (127.0.0.1:<port>) and, for Nexus Applications, the
  route id, suggested hostname and WebSocket option. Ollama is not offered (no authentication).

### Changed
- **No application code on disk.** Nexus Applications install only from release branches:
  NexusOS downloads the pinned commit, keeps just its release files (compose file,
  .env.example, README.md, LICENSE, config/) in `apps/<id>/release/` and deletes the
  temporary checkout and any `src/` source tree from earlier versions. Building from source
  (`build_from_source`, `up --build`) is removed. Ansible UI, Cloud Desktop, NexusOps and
  Private Cloud show as unavailable until their first image release; their overrides only
  force loopback ports. Uninstall stops a project by name, so older installs can be removed.
- First image releases: Ansible UI (`main` ec6355a, images sha-3ad4cea), Cloud Desktop
  (`main` b95faec, sha-b09a0de), NexusOps (`main` 7a0df1b, sha-d1ea7ab) and Private Cloud
  (ForgeCloud `main` 4602175, sha-924e6ec) are installable
  again from their release branches; Cloud Desktop data now lives in the `clouddesk-*` volumes.
- **Kate is now *Nexus Code*** (it was *Nexus Forge*): ForgeCloud, the Private Cloud portal, is
  renamed *Nexus Forge*, and two NexusOS names must not collide. The registry entry reads
  "Private Cloud (Nexus Forge)". It stays pinned to the current ForgeCloud release (4602175,
  Proxmox VE only) until the first Nexus Forge release is published; moving the pin then also
  means `NEXUS_FORGE_ADMIN_PASSWORD` instead of `FORGE_ADMIN_PASSWORD`, service `nexus-forge` in
  `compose.nexusos.yaml`, backup volume `nexus-forge-db`, and the new KVM/libvirt provider
  (capability `kvm-provider`, permission `network:ssh-hypervisors`).

### Added
- **Image releases for Nexus Applications**: an app's `main` branch
  holds only compose.yml, .env.example, README and config; NexusOS pulls the images (pinned by
  digest) instead of building, and checks the release before starting it. The contract and the
  CI/CD prompt for the application repositories are in `docs/app-release-contract.md`.
- **Settings for Nexus Applications**: Command Center → Nexus Applications → Settings (and
  `nexus apps config`) shows and changes an app's variables in its private `.env`, then recreates
  the containers. Secrets are never shown, only replaced or regenerated.
- **Container environment variables**: Containers → select a container → Variables (or the
  Environment tab) lists its variables. Values whose names look like credentials (password, token,
  secret, `*_KEY`, DSN, …) and passwords inside URLs are masked; the raw values never reach the UI.
- **Three Nexus looks in System Settings → Colors & Themes**: Nexus (default), Nexus Midnight
  and Nexus Light on every page: Global Theme, Colors, Plasma Style, Window Decorations (Aurorae),
  Icons, Cursors, System Sounds and Splash Screen. All are generated from the design tokens; the
  cursors and sounds are original and built at package time. The default desktop does not change
  until a look is chosen. `nexusos-theme` now depends on `kwin-style-aurorae`,
  `breeze-cursor-theme` and `ocean-sound-theme`.
- **Open applications on the launcher rail**: applications without a shortcut appear under the
  shortcuts with a window count, and hovering any running application shows live previews of its
  windows (switch, close, "Keep on panel"). Existing desktops get it through a one-time Plasma
  update (`nexusos-launcher-running-apps.js`).
- **Four login screens, chosen in Settings**: Aurora Glass (default), Centered Minimal,
  Engineering Console and User Spotlight, all from one SDDM greeter. Command Center → System
  Settings → Login screen shows a preview of each; the choice is written by the new admin
  operation `login.theme` and shows at the next sign-in.
- **Ollama** in Nexus Applications: `ollama/ollama:0.40.22` on `127.0.0.1:11434`, with
  checkboxes for the models to download (Llama 3.2, Gemma 3, Qwen 3, Qwen 2.5 Coder,
  DeepSeek-R1, Mistral, gpt-oss, Nomic Embed) and live download progress. After the install
  the same checkboxes add or delete models. CLI: `nexus apps install ollama --model …`,
  `nexus apps models ollama`.
- **Ansible UI** in Nexus Applications (experimental): `thrinadsanjay/AnsibleUI`, built from a
  pinned commit, on `127.0.0.1:8088` with generated admin password, named volumes and no
  development reload or source mount.
- **Install progress** for Nexus Applications: the current step, apt's percentage and the live
  `docker compose` output on the page, kept after the install ends or fails.
- **Nexus Applications install their host requirements**: Install lists what it will set up on
  the computer and does it after the confirmation, instead of refusing. Cloud Desktop: installs
  xrdp with an X11 Plasma session, makes xrdp listen on 127.0.0.1 only (new admin operation
  `xrdp.loopback`) and lets rootless Docker reach it at 10.0.2.2. Docker itself is never
  installed this way. The rootless Docker guide is installed with the Command Center.
- **Rootless Docker guide** (`docs/rootless-docker.md`): Docker for your own user with Ubuntu's
  packages, tested end to end. The Containers page now prefers the user's rootless daemon over
  the system socket, and its "permission denied" hint shows the setup command.
- **NexusOS application names**: Konsole is shown as *Nexus Shell*, Falkon *Nexus Navigator*,
  Dolphin *Nexus Vault*, Kate *Nexus Code*, Ark *Nexus Pack*, Gwenview *Nexus Lens*, Okular
  *Nexus Docs*, Spectacle *Nexus Snap*, System Monitor *Nexus Pulse* and System Settings
  *Nexus Control*, in menus, the launcher and KRunner. The upstream names still find them. The
  packages are not modified: renamed copies of the `.desktop` files, regenerated on every update.
- **Add or remove apps in the launcher rail**: right-click an icon for *Add application…*
  (search every installed application), *Remove from panel* and *Move up/down*; the same in the
  launcher settings. The rail lays its icons out in a row in a horizontal panel.
  `nexus system restore-panels --reset` puts rails dragged to another edge back in place.
- **Networks in the System Status panel**: one row per interface (wired with Connect/Disconnect,
  Wi-Fi with its on/off switch). The Wi-Fi tile or row opens a floating **Wi-Fi box**: the current
  network with Disconnect and Forget, the other networks in range with Connect (and a password
  field for a new secured one), scan again, and the settings for hidden networks. Turning Wi-Fi on
  connects to a saved network; when none connects, the box opens by itself. Uses Plasma's own
  NetworkManager models (plasma-nm).
- **`nexus system restore-panels`** (and the "Restore NexusOS Panels" application) puts back a
  side panel removed by accident, without resetting the rest of the desktop.
- **`nexus system repo`** checks that NexusOS updates work: channel, signing key, whether the
  last `apt update` fetched and verified the signed index, and each NexusOS package's
  installed and available version with where it comes from. `nexus version` and the Command
  Center footer show the installed package version and channel (`1.0.0~rc2.15 (testing)`)
  instead of the source version.
- **Side panels get out of the way of maximized windows**: the launcher and status rails
  hide under windows that touch them (Plasma "dodge windows") and slide back in when the
  pointer touches the screen edge. Existing users get the change once at their next login
  (Plasma update script `nexusos-rails-dodge-windows.js`).
- **Faster boot**: NGINX starts only once the gateway has a route (no
  `network-online.target` wait at boot otherwise); crash reporting (apport) is opt-in;
  `nexus system boot-report` explains where the boot spent its time; the install test
  records it and fails on a boot that waits for a missing device. See `docs/performance.md`.
- **NexusOS update repository enabled by default**: every image installs
  `nexusos-archive-keyring` next to the Ubuntu archive once the archive key exists; a release
  image follows `stable`, a release candidate `testing` (set from the package version). A
  release build stops without the key and warns while the channel is not published.
- **Release 1.0 preparation**: one version everywhere (`scripts/release/set-version.py`), the
  release checklist (`docs/release-1.0.md`), release notes and known issues, `SECURITY.md`
  (private vulnerability reporting), issue templates, README download/verify/requirements.
- **Branding and licence audit** (`docs/branding-license-audit-1.0.md`): the console/SSH login
  greeting now says "Welcome to NexusOS …" with NexusOS links (Ubuntu's diverted, restored on
  removal); SPDX 2.3 SBOM for an ISO (`scripts/release/iso-sbom.sh`); ISOs are named after the
  build version (`nexusos-1.0.0-rc1-<date>-amd64.iso`, release `nexusos-1.0.0-amd64.iso`).
- **Installer video-memory warning**: in VirtualBox and VMware VMs with less than 128 MB of video
  memory (black screen after installation) `nexusos-install` explains the fix before Calamares
  starts; Continue or Cancel (`nexusos-video-check`).
- **Updates without a new ISO**: a signed APT repository on GitHub Pages with `stable` (version
  tags, approved by a maintainer) and `testing` (every development build) channels
  (`.github/workflows/apt-repository.yml`, `scripts/release/`). The new `nexusos-archive-keyring`
  package adds it to installed systems with `Signed-By` and an APT pin: only NexusOS's own
  packages come from it, Ubuntu packages and security patches always from Ubuntu;
  `nexusos-desktop` recommends it. Setup:
  `docs/release-process.md`, "APT repository".
- **Boot menu and text-mode splash say NexusOS**: `update-grub` names the entries "NexusOS
  GNU/Linux" while `grub-install` still reads `GRUB_DISTRIBUTOR=Ubuntu`, so the EFI files stay in
  `/EFI/ubuntu` for the Canonical-signed GRUB (`/etc/default/grub.d/50-nexusos.cfg`).
  `/etc/grub.d/06_nexusos_theme` gives the menu NexusOS colours. `plymouth-theme-nexusos` adds a
  `text.plymouth` theme (NexusOS name and colours instead of Ubuntu's purple text splash), used
  when no graphical display is ready at boot, e.g. in some VirtualBox setups.
- **Installer and boot branding**: `calamares-settings-nexusos` (NexusOS Calamares branding and
  slides, erase-disk with optional LUKS2, first account in `sudo`/`adm`, Plasma Wayland/SDDM,
  Ubuntu's signed boot chain, installer and live tooling removed from the installed system,
  "Install NexusOS" in the live session) and `plymouth-theme-nexusos` (two-step splash with the
  NexusOS mark; dialog images and Inter fonts in the initrd for encryption prompts).
- **Test ISO build** (`iso/production/build.sh`): mmdebstrap root filesystem from the base and
  desktop manifests plus the NexusOS packages, casper live session, Calamares, zstd squashfs,
  hybrid BIOS/UEFI ISO with Canonical-signed shim and GRUB, on-disc pool for the installer's EFI
  step, checksums and package manifest. Test images only, not a release.
  `scripts/validation/iso-boot-smoke.sh` boots it in QEMU (BIOS, UEFI Secure Boot, live session):
  all 16 checks pass on the 2026-11-14 test image.
- **Operations dashboard** (Overview): CPU, memory, GPU, storage, vulnerabilities (packages
  with Ubuntu security fixes), updates, network and mount tiles with live sparklines and one
  hardware line each; (i) spec cards with CPU specification and per-core load, memory slots
  and modules (SMBIOS via udev, no root), GPU details (DRM sysfs, lspci, nvidia-smi) and
  every drive with interface link, temperature and mount usage; attention list; 24 h usage
  chart (sysstat, or since start); services, infrastructure, activity, sar 7-day history,
  backup timers and gateway certificates. Polls only while visible.
- **Administrative access through the user's own sudo rights**: `nexus-admin` helper run via
  `sudo` executes the same allow-listed, audited operations; NOPASSWD runs directly,
  password sudo shows a floating password box (retry, cancel, sudo's cache), no sudo is
  denied without a prompt and administrative actions are hidden. Tested with sudo-rs and
  sudo 1.9. Services, hostname, time zone and NTP now run through it too.
- `nexus_core.hardware`, `nexus_core.dashboard`, `nexus_core.privilege`; design components
  `NxIcon`, `NxSparkline`, `NxPasswordPrompt`; `nexus-center --size`.
- **Nexus Command Center** (`nexusos-command-center`, `nexus-center`): native Qt 6/QML
  application with 14 lazily loaded modules (Overview, Software Center, System Settings,
  Terminal & SSH, Containers, Nexus Applications, Gateway, Storage, Network, Files, Local AI,
  Notifications, Security, Activity History), Ctrl+K command palette, dark/light design
  system (`Nexus.Design`), `--smoke`, `--screenshots` and `--benchmark` modes.
- **nexus_core** (`python3-nexus-core`): single backend for CLI, Command Center and agent —
  APT/dpkg catalogue, plans, history, repositories, locks; systemd services; settings and KCM
  catalogue; real-time metrics; SSH profiles, OpenSSH config generation, Secret Service
  credentials, askpass, host keys, SFTP; Docker Engine client and Compose; application
  registry and lifecycle; gateway model/render/apply/certificates; storage (lsblk, UDisks2,
  guarded format); NetworkManager with checkpoint rollback; KIO files; Ollama models and
  streaming chat; notifications, activity, search, profiles, security overview; SQLite store.
- **Management agent** (`nexusos-management-agent`): socket-activated privileged helper,
  polkit per operation, allow-listed operations, APT progress with safe cancel, audit log.
- **Gateway** (`nexusos-gateway`): native NGINX integration, declarative routes in
  `/etc/nexusos/gateway`, internal CA / self-signed / Let's Encrypt / import, nginx -t +
  backup + automatic rollback, SSRF and injection protection.
- **Application platform**: registry for Private Cloud (ForgeCloud), NexusOps, Cloud Desktop
  (CloudDesk), Open WebUI and Ansible UI (unavailable), pinned to real upstream commits.
- CLI groups: `packages`, `ssh`, `containers`, `apps`, `gateway`, `storage`, `network`,
  `profiles`, `system services|settings`, `ai pull|rm|ps|chat`.
- Installation profiles (`manifests/profiles.yaml`), Command Center icon, login background.
- Tests: ~250 new unit tests, container integration suite (real APT, real NGINX), headless UI
  smoke test, benchmarks; CI for Command Center/QML, security and integration.

- `scripts/validation/plasma-session-container.sh`: boots systemd in a disposable privileged
  container and verifies the packages in a real Plasma 6.6 Wayland session — agent socket,
  polkit actions and authorization (denied without an agent, granted by a test rule, audited),
  theme/layout/wallpaper as applied by plasmashell, the Command Center on KWin Wayland with
  memory budgets, KCM catalogue vs `kcmshell6`, Konsole tabs and systemd service control.
- System Settings marks KDE modules that are not installed and names the package to install.

### Changed
- The image installs neither Plasma Discover nor Flatpak (Software Center for APT, `fwupd` for
  firmware, Flatpak opt-in); Falkon is the default browser until the Firefox snap is seeded.
- `nexusos-branding` keeps `GRUB_DISTRIBUTOR=Ubuntu` for `grub-install`
  (`/etc/default/grub.d/50-nexusos.cfg`): 26.04 derives it from os-release, which would move
  GRUB to `/EFI/nexusos` while the Canonical-signed GRUB looks in `/EFI/ubuntu` (Secure Boot).
  Only the menu entry names (`grub-mkconfig`) use NexusOS.
- `nexus-center` uses Qt's `generic` platform theme by default (−93 MiB RSS under Plasma);
  `NEXUS_CENTER_PLATFORMTHEME=kde` restores native KDE file dialogs.
- `nexusos-desktop` recommends the packages that provide the catalogued KCMs (kscreen,
  powerdevil, bluedevil, print-manager, kinfocenter, kde-config-screenlocker).
- Dock: Dolphin and the Command Center are pinned explicitly (Plasma 6.6 dropped the
  `preferred://filemanager` launcher).
- CLI services moved into `nexus_core`; `nexus-cli` depends on `python3-nexus-core`.
- `nexusos-desktop` depends on the Command Center and the management agent.
- Gateway renders IPv6 listeners only when the host has IPv6.

### Removed
- Unused code: `metrics.gpus`/`top_processes` (replaced by `nexus_core.hardware` and the
  dashboard), `network.proxy_settings`, `paths.config_dir`, `privilege.require_admin`,
  `terminal.save_layout`/`export_note`, `validation.path_within`; first-round Overview mockups.

### Fixed
- **Cloud Desktop restarted forever** with "TOKEN_KEY must be exactly 32 characters": the key
  was generated as 64 hex characters. New installs get 32; an existing install is repaired by
  Update or by saving its Settings.
- **Security: rootless Docker on pasta exposed "127.0.0.1" ports to the network.** The rootless
  guide had recommended the pasta network, whose only port driver listens on all interfaces.
  The guide now keeps slirp4netns (with a section for switching back), application Install
  switches pasta setups to slirp4netns, and applications whose ports listen beyond loopback
  are stopped after start with an explanation.
- `docker compose` for Nexus Applications used the docker CLI's default daemon; it now uses the
  same one as the Containers page (the user's rootless daemon when it runs).
- Containers page and `nexus containers`: "client version 1.43 is too old" with Docker 29
  (minimum API 1.44). The Engine API version is now negotiated with the daemon.
- Updated desktop widgets could keep running the previous version's code: every testing build
  gave its files the same timestamp (the committed changelog date), and Qt's QML cache checks only
  the timestamp. Testing builds now carry the build time.
- The System Status panel opened with whatever was unfolded last time (Networks, calendar…); it
  now closes back to its compact view.
- Command Center under Plasma: full Qt palette from the design tokens (light or unreadable
  controls), Overview header and cards clipped at the right edge, Nexus Applications detail
  pane squeezed by the header, the `palette` id shadowing the window palette, screenshots
  with a transparent content area, Local AI spin boxes (temperature shown as 7, context 0).
- Service states read `loaded` instead of `active` (systemd prints properties in its own order).
- Disk usage listed bind-mounted files such as `/etc/hosts`; Files listed Home twice.

### Known limitations
- Terminals open as Konsole tabs, Files uses Dolphin windows, app UIs open in the browser
  (embedding planned). Interactive polkit prompts, KDE Wallet, NetworkManager checkpoints and
  UDisks2 formatting still need the VM workflow; the Plasma container verifies polkit
  decisions, Konsole, KCMs, theme and layout without a GPU or an authentication agent.

## 0.1.0-dev "Foundation"

### Added
- Design tokens (`branding/design-tokens.json`) and original SVG artwork: primary,
  horizontal, monochrome, installer and terminal logos; geometric "N" icon; boot logo;
  default, abstract-technology and Engineering Edition wallpapers.
- `nexusos-branding` package: NexusOS os-release via `dpkg-divert` (Ubuntu original
  preserved and restored on removal), release metadata, default hostname for installers,
  terminal banner, ASCII logo, fastfetch configuration, KDE wallpaper packages, icons.
- `nexusos-theme` package: "Nexus" Plasma 6 global theme, generated Nexus colour scheme,
  Nexus icon theme (inherits Breeze Dark), Konsole profile and palette, top-panel +
  floating-dock layout.
- `nexusos-defaults` package: zsh template, shared aliases, NexusOS zsh prompt.
- `nexusos-desktop` package: Plasma/SDDM metapackage, NexusOS XDG defaults directory,
  SDDM drop-in, Nexus Dev/Infra/AI launchers.
- `nexus-cli` (`nexus`): version, help, system info/health/update/cleanup, dev
  list/create fastapi/create react, cloud status, infra status/containers, ai status/models.
- Package manifests for Ubuntu 26.04 "resolute" (base, desktop, development,
  infrastructure, ai) with archive verification.
- Build tooling: container-based `.deb` builds, branding renderer, checksums,
  read-only ISO inspector, Cubic prototype guide and chroot customisation script.
- Validators and tests for branding, manifests, Debian metadata, CLI and ISO tooling;
  GitHub Actions workflows.

### Known limitations
- No ISO has been built. SDDM and Plymouth themes are placeholders.
- The Plasma layout and XDG defaults have not been verified in a live Plasma session.
