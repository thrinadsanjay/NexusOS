# Nexus Command Center

`nexus-center` (package `nexusos-command-center`) is the native NexusOS management
application: Qt 6 / QML (PySide6) over the shared Python backend `nexus_core`. It is
installed by default (`nexusos-desktop` depends on it), runs as the logged-in user, and
needs no browser, no web server, no Electron and no Node.js.

Status legend: **Implemented** = code exists and is exercised by automated tests ·
**Tested** = additionally verified end-to-end in a disposable Ubuntu 26.04 container
(`scripts/validation/integration-container.sh`) or in a real Plasma 6.6 Wayland session
with systemd and polkit (`scripts/validation/plasma-session-container.sh`) ·
**Experimental** = implemented but not yet verified on a real Plasma session or real
hardware · **Planned** · **Unsupported**.

## Architecture

```
QML pages (modules/<id>/Page.qml)  ──slots/props──►  module controllers (modules/<id>/controller.py)
        │                                                     │  background TaskRunner (4 threads, idle-expiring)
        │ Nexus.Design (Theme, NxButton, NxTable, …)          ▼
        ▼                                               nexus_core  (same code as the `nexus` CLI)
   Main.qml shell: sidebar · header · palette             │            │                 │
                                                          │ polkit-protected services    └─► nexusos-management-agent
                                                          │ (systemd, udisks2, NetworkManager,     (socket-activated, polkit, audited)
                                                          │  hostnamed, timedated) used directly        APT · gateway · SMART · firewall
```

* **Lazy loading** — only the shell is created at start. A module's controller is
  imported the first time its page opens; pages are loaded by a single `Loader`, so a
  hidden page holds no QML objects.
* **Polling only while visible** — controllers get `activate()`/`deactivate()`; timers run
  only for the visible page (Overview: user interval, default 5 s; Containers: 10 s).
  `Sampler` computes CPU/network rates from two `/proc` reads; no monitoring daemon.
* **No permanent background services** — the agent is socket-activated and exits after
  120 s idle. The Command Center starts nothing (no Docker, Ollama or Compose apps).
* **Bounded state** — one SQLite file (`~/.local/share/nexusos/command-center.db`, 0600)
  with row limits: activity 5,000, notifications 1,000, SSH history 500, chat 20,000.
* **Failure isolation** — a module that fails to load shows a toast; Docker/Ollama/app
  failures surface as page-level error or empty states, never crash the shell.

## Modules

| # | Module | Backend | Status |
|---|--------|---------|--------|
| 1 | Overview (operations dashboard) | `dashboard`, `hardware`, `metrics`, `storage`, `packages` | **Tested** on Plasma Wayland with real systemd/APT data: 8 tiles with sparklines, hardware spec cards (CPU, memory modules, GPUs, drives) on (i) hover/click, attention list, 24 h chart (sysstat or session), services, infrastructure, activity, sar history, backups, certificates |
| 2 | Software Center | `packages` + agent `apt.*`; Apps/Installed/Sources tabs embed [Nexus Software](nexus-software.md), Updates/History embed [Nexus Updates](nexus-updates.md) | **Tested** (search 88k packages, plans, real install/remove via agent, progress, lock, cancel before dpkg) |
| 3 | System Settings | `settings`, `services` + KDE KCMs | **Tested** on Plasma 6.6: catalogue checked against `kcmshell6 --list`, KCMs open, missing ones name their package; service control refused without polkit authentication |
| 4 | SSH Connections (local terminal: Home → Terminal) | `terminal`, `ssh.*` | **Tested**: local and SSH sessions open as Konsole tabs with the Nexus profile on Plasma; KDE Wallet storage, SFTP and `ssh-copy-id` against a real server **Experimental** |
| 5 | Containers | `docker`, `compose` | Implemented (Engine API mocked in tests; CLI against a live daemon) |
| 6 | Nexus Applications | `apps.registry`, `apps.lifecycle` | Implemented; lifecycle tested with mocked Compose; real app installs **Experimental** |
| 7 | Gateway | `gateway.*` + agent `gateway.*` | **Tested** with real NGINX (HTTPS, redirect, SSRF, rollback) |
| 8 | Storage | `storage` (lsblk, UDisks2, smartctl via agent) | Inventory/usage Implemented; formatting **Experimental** (mocked only, by design) |
| 9 | Network | `network` (nmcli, iproute2, NM checkpoints) | Implemented; checkpoint rollback **Experimental** |
| 10 | Files | `files` (KIO, Dolphin, Baloo, Ark) | Implemented; KIO operations **Experimental** |
| 11 | Nexus AI | `ollama`, `chat` | Implemented (API mocked in tests); **Experimental** against a real Ollama |
| 12 | Notifications | `notifications` | Implemented (dedupe, preferences) |
| 13 | Security | `security` + agent `firewall.*` | Implemented (ufw parsing and rule changes tested with mocked commands) |
| 14 | Logs | `activity`, `logs` | Implemented |

Global search / command palette: **Ctrl+K** (or Ctrl+Shift+P). Pages, settings,
installed/available packages, SSH profiles, Nexus apps, files (Baloo) and quick actions
("restart nginx"). Actions never run on match; administrative ones always confirm.

## Who may do what

The sidebar shows the signed-in user and their role. Administrative actions (marked
`admin: true` on `NxButton`) are hidden for users without sudo rights. When a task needs the
user's sudo password, a floating password box appears (`NxPasswordPrompt`); passwordless
sudo runs immediately; no sudo means "access denied". Details: `docs/security.md`.

## Users & Sign-in and Profile

People's accounts (UID 1000–59999) and how they sign in. System accounts are never shown or
changed. Two pages share one controller:

- **Profile** (the user menu's Edit profile; not in the navigation): your picture, password,
  fingerprints, security keys, face unlock, Phone Key, proximity, remote unlock, paired phones
  and sign-in history.
- **Users & Sign-in** (administration): accounts, who is signed in, password rules and
  automatic sign-in, the sign-in services, recovery and the phone camera. **Sign-in methods…**
  opens the Profile page for another account (an administrator only).

The **user menu** (your picture at the bottom of the navigation) has Edit profile, Change
password, Users & Sign-in, Settings, Lock screen, Switch user, Sleep, Log out, Restart and
Shut down. They go to Plasma's own D-Bus services as you (log out, restart and shut down show
Plasma's confirmation) and to logind for sleep; nothing runs as root.

| What | Who | How |
|---|---|---|
| Your name, picture, password | you | AccountsService; `passwd` (checks the current password and the rules) |
| Your fingerprints, security keys | you | `fprintd-enroll`/`-delete`; `pamu2fcfg` → `~/.config/Yubico/u2f_keys` (0600) |
| Sign out your own session | you | `loginctl terminate-session` |
| Add, edit, delete accounts; set passwords; lock; expiry; groups; administrator | administrator | agent `users.*` (polkit `org.nexusos.agent.users.manage`) |
| Sign out other sessions, automatic sign-in | administrator | agent `sessions.terminate`, `login.autologin` (`/etc/sddm.conf.d/70-nexusos-autologin.conf`) |
| Password rules, lockout, fingerprint / security key on sign-in screens | administrator | agent `auth.policy`, `auth.methods` (`pam-auth-update` profiles `fprintd`, `nexusos-u2f`, `nexusos-faillock`) |

Rules the agent enforces:
- You can't delete, lock or expire your own account, or remove your own administrator rights.
- The last administrator can't be removed or demoted.
- A signed-in account can't be deleted.
- Only `lpadmin`, `plugdev`, `netdev`, `bluetooth`, `scanner`, `dialout`, `cdrom`, `audio`,
  `video`, `render`, `sambashare` and `users` can be given. Administrator means `sudo`.
  `docker` is never added.
- A password goes to `chpasswd` on stdin. It never appears on a command line, and the audit
  log redacts it.

After a PAM change, `pam-auth-update` must actually have rewritten `common-auth`. If
`common-auth` was edited by hand, the change is refused with a hint to run
`sudo pam-auth-update`. To undo by hand: `sudo pam-auth-update --disable nexusos-u2f
nexusos-faillock nexusos-faillock-notify fprintd`.

## Design system

`command-center/frontend/qml/Nexus/Design/` — `Theme` (dark default + light, tokens
from `branding/design-tokens.json`, spacing scale, typography), `NxButton` (primary,
secondary, danger, ghost), `NxTextField`, `NxTable`, `NxCard`, `NxPageHeader`
(breadcrumb/title/actions), `NxStatusBadge` (colour + label), `NxBanner`, `NxEmptyState`,
`NxErrorState`, `NxLoading`, `NxConfirmDialog` (shows exact command/plan; optional typed
confirmation token), `NxTabBar`, `NxMetric`, `NxProgress`, `NxLogView`, `NxFormRow`,
`NxIcon` (line icons recoloured per theme), `NxSparkline`, `NxPasswordPrompt`.
Toasts and the palette live in `Main.qml`, which also sets a complete Qt palette from the
tokens so Basic-style controls (combo boxes, spin boxes, check boxes, menus, dialogs) never
pick up the desktop's palette.

### Platform theme

`nexus-center` runs with Qt's `generic` platform theme by default: under Plasma the KDE
platform theme costs ~93 MiB RSS (measured, see `docs/performance.md`) and the UI draws its
own controls anyway. File pickers are then Qt Quick dialogs. For native KDE dialogs start it
with `NEXUS_CENTER_PLATFORMTHEME=kde`, or `desktop` to keep the session's setting.

## Navigation panel and separate windows

* **Two levels:** a category rail (Favourites, Home, System, Workspace, Infrastructure,
  NexusApps; each module names its `category` and a one-line `blurb` in `module.json`) and a
  pages panel listing that category's pages with their descriptions. Home holds the dashboard
  only; Logs (with the activity history) is under System; the AI chat is under Workspace. **Apps** (NexusApps)
  has no pages panel: it opens Nexus Applications on its overview.
* **Favourites:** the star next to a page, right-click → *Pin to Favourites*, or the star on a
  Nexus Application card pins it, installed or not (stored as `ui.favourites`). Pinned items are
  listed under *Favourites* and as icons under the category rail, so they are one click away
  even with the panel hidden. A pinned tool that is not installed shows *Not installed* and
  opens Nexus Applications.
* **Show / hide the pages panel:** the button next to the user's name at the bottom of the
  panel (with the panel hidden: above the avatar at the bottom of the rail), or **Ctrl+B**.
  With the panel hidden a category click opens it over the page. **Auto-hide** (Settings →
  Command Center) opens it while the pointer rests on a category and closes it when the pointer
  leaves. Both choices are remembered (`ui.nav_collapsed`, `ui.nav_autohide`).
* **In place by default:** inside the Command Center, the pages panel, Favourites, search
  (Ctrl+K), links between pages and application cards open pages in the same window.
* **Separate windows from the system:** Nexus AI, Containers and Nexus Applications
  (`"window": true` in `module.json`) started from the application menu or KRunner open as
  separate windows (`nexus-center --page ai` becomes `--page ai --standalone`). Turn it off with
  Settings → Command Center → *Separate windows from the system* (`ui.app_windows`).
* **Pages in their own window:** the pop-out button in the header, the pop-out button on a
  hovered entry, or right-click an entry → *Open in new window*, starts `nexus-center --page <id> --standalone`: a separate process
  with only that page, which keeps running when the Command Center closes. It shows in the task
  manager under its own name (desktop entry `org.nexusos.page.<id>` in
  `~/.local/share/applications`, hidden from the menu until you choose **Add to application
  menu**).
* **Nexus Applications in a window:** *Open in window* on an installed application with a web
  interface starts `nexus-center --app <id>`, a Qt WebEngine window (the engine Nexus Browser uses;
  package `python3-pyside6.qtwebenginequick`, recommended) on the application's loopback
  address. It stays on that address: other links open in the default browser; camera,
  microphone and location requests are refused. Site data is kept per application under
  `~/.local/share/nexusos/webapps/<id>`. Without WebEngine the address opens in the browser.
* Each window runs once per user: starting it again brings the open one forward (a per-user
  local socket); `nexus-center --page X` while the Command Center is open switches it to X.

## Application lifecycle (Nexus Applications)

The page shows what Docker reports, not what NexusOS last stored: the catalogue and the selected
application are re-read with `docker compose ps` at the monitoring interval (Settings), and each
container is listed with its state, Docker status text, health check, image and published ports.

| Operation | Phases shown | Done when |
|---|---|---|
| Start | Starting → checking | every long-lived container runs and none is unhealthy → *Running*, else *Failed* |
| Stop | Stopping → checking | no container runs → *Stopped* |
| Restart | Restarting → checking | as Start |
| Update | Pulling → recreating → checking | as Start |
| Back up | archiving configuration → each volume → compressing (percentage) | archive written (path shown) |
| Uninstall | confirmation → removing containers | removal status; data kept unless chosen |
| Live logs | `docker compose logs --follow`, redacted, last 2000 lines | until *Stop logs*, another app is selected or the page closes |

A container that exits with an error, keeps restarting for 15 s or reports *unhealthy* fails the
operation; the error shows Docker's message and the container's last log lines (secrets
redacted). The outcome is kept as the application's *last operation* (`last-op.json`, no
secrets) with its time. Buttons are disabled while an operation runs; Start and Stop follow the
actual state. The `nexus apps start|stop|restart|update` commands wait for the same checks.

### Install dialog

**Install** opens a dialog with a tab per decision: *Access*, *Components* (when the app has
optional parts), *Ports*, *Settings*, *Models* (AI runtimes) and *Review*. Tabs can be opened in
any order; *Next* walks through them. Each port shows whether it is free; a busy one is marked
on its card, the *Ports* tab carries a red count, and **Use N** picks the next free port. Plain
settings show a readable name with the variable under it; passwords and keys are generated and
folded away (*Set your own*). *Install* on the *Review* tab is enabled once nothing blocks it.

Ports are published as `127.0.0.1:${VAR:-default}` in the NexusOS Compose files (`env` on a port
in the registry entry; NexusOps uses its own `BACKEND_PORT`, `FRONTEND_PORT` and `SMTP_PORT`, so
the web UI's API address follows). Chosen ports are stored in the app's `.env`; the health
check, the Gateway backend, *Open* and the conflict checks read them from there. After install
the same sections are on the application page; a changed web port re-proposes the app's Gateway
route for approval.

### Adding and editing applications

**Add** (top of the application list) adds an application from a Docker Compose file:
*Upload files* (drop or browse a Compose file and its `.env` / `.env.example`), *Paste*, or
*Git repository* (an `https://` URL and a branch, tag or commit; only the Compose and variable
files of that commit are downloaded, and the commit is recorded). **Analyze** reads the files
(nothing is downloaded or started) and opens a form with tabs:

| Tab | What it holds |
|-----|---------------|
| Basics | name, id (folder and Compose project `nexus-<id>`), summary, category (icon), version, *Make available to all users* |
| Services | each service with its image (editable, e.g. to pin a version); untick one to leave it out (Compose profile `nexus-off`) |
| Ports | every published port becomes `127.0.0.1:${VAR:-port}:container`; ports below 1024 move up (80 → 8080); which port is the web interface, its health path and expected status, WebSockets, own sign-in, Gateway name |
| Settings | every `${VAR}` of the Compose file and every variable of its `.env` files: label, default and kind (*Text*, *Generate*, *Ask at install*). Names with PASSWORD, SECRET, KEY or TOKEN are generated and their example values dropped; passwords written in the Compose file become variables |
| Storage | folders (bind mounts) become Docker volumes by default, or a folder in the home folder; what is backed up |
| Safety | what NexusOS refuses to run, each with a one-click fix: the Docker socket, `privileged`, `network_mode`/`pid`/`ipc: host`, images built from source, files next to the Compose file; warnings to accept: `:latest` (or **Pin current version**: the digest the registry serves now), extra capabilities, devices, kept folders |
| Review | the files that will be written and the generated override |

**Create application** writes, for this user, `~/.local/share/nexusos/custom-apps/`
(`registry/<id>.yaml` and `<id>/compose.yaml`, `compose.nexusos.yaml`, `.env.example` with secret
values blanked, `draft.json`), mode 600. With *Make available to all users* the files go to
`/etc/nexusos/apps` through the privileged operation `apps.custom.save`, which checks them again
(definition, file names and sizes, and that the merged Compose files run nothing privileged,
mount no Docker socket and publish on 127.0.0.1 only). The application then appears in the list
tagged *Added by you* / *Added for everyone* and installs like the others; Install also refuses an
added application whose merged configuration does any of those things.

**Edit definition…** in an application's ⋮ menu opens the same form. For a built-in application
it holds the name, summary, category, version, default ports, web interface and health check,
setting labels, defaults and kinds, and backed-up volumes; the result is kept as a separate copy
(tag *Edited*) and **Restore original** removes it. Saving an installed application recreates its
containers (data kept); an installed application keeps its id. The menu also has **Show files**,
**Make available to all users** / **Only for me** and **Remove from list** (not installed only).

### Optional components

An application can have optional parts (Compose profiles, `components` in its registry entry).
Nexus AI has one: **Open WebUI**, the browser chat. Ollama always runs; the switch under
*Components* chooses Open WebUI before the install and turns it on or off later (its data is
kept while it is off; without it there is no web interface to publish, so Access stays on this
computer). The choice is stored as `COMPOSE_PROFILES` in the application's `.env`, so every
Compose command follows it. CLI: `nexus apps install ollama --components ''` (Ollama only),
`nexus apps components ollama webui`.

Superseded entries (`replaces`) are hidden from the catalogue: installing or updating Nexus AI
removes the separate Open WebUI (its volume is kept) and, with Open WebUI on, copies its chats
and settings into Nexus AI when Nexus AI has none yet. `nexus apps list` still shows it.

### Health monitoring

Each installed application is checked end to end, link by link, so the report says where it
breaks (Nexus Applications → **Health**, `nexus apps health [APP] [--json]`):

| Check | Source | Failed means |
| --- | --- | --- |
| Containers | Docker Engine (`docker compose ps`, container health checks) | a container exited, restarts or is unhealthy |
| Service endpoint | the registry's loopback health URL | the service answers with an error or not at all |
| Web interface | the port the Gateway forwards to | the web UI is down although the containers run |
| Gateway route | the route saved with Access, its approval and the last Apply | missing, waiting for approval, or not applied yet (warning) |
| NGINX / Certificate | `nginx.service`, the certificate listing the host name | NGINX stopped; certificate expiring or missing |
| Through the Gateway | HTTPS request to the local NGINX with the route's host name | 502/503/504: NGINX cannot reach the application |

"This computer only" applications skip the Gateway checks. Stopped applications are reported
as stopped, not unhealthy, and are not probed. The Command Center checks every installed
application in the background (default every 60 s, Settings → *Application health checks*,
0 turns it off) while it runs, keeps the last 50 changes in `health.json` in the application's
state directory, shows the result on the application cards and next to Gateway routes, and
sends one notification per change (unhealthy, needs attention, healthy again; category
*Applications*). `nexus apps health` exits with status 1 when an application is unhealthy, for
scripts and external monitoring. Checks only read: nothing is restarted automatically.

### Access (deployment target)

Installing an application with a web interface asks who may reach it; the choice can be changed
later on the same page (`nexus apps install <id> --access local|lan|external --hostname …`):

| Choice | What happens |
|---|---|
| This computer (default) | Ports on 127.0.0.1 only; no Gateway route (an existing one is deleted). |
| Private network | A Gateway route (NGINX on the host); only loopback and private (RFC 1918 / ULA) addresses are let in. The address field's protocol picker chooses `https://` (default, internal-CA certificate, HTTP redirected) or `http://` (no certificate, unencrypted: the page warns). |
| Internet | A Gateway route with a Let's Encrypt certificate for a public DNS name; always HTTPS. Offered only for applications with their own sign-in. |

Container ports are never published beyond 127.0.0.1, whatever the choice: external access never
means exposing Docker ports. Routes are saved as *pending*; approve and apply them on the Gateway
page.

### Overview

Shown when no application is selected (Apps in the navigation, or ← in an application's
header): tiles for installed (of installable), running, needing attention and the memory the
applications use; **Needs attention** with the action that fixes each item (*Start* and *Logs*
for an application that stopped with an error, *Open Gateway* for a route waiting for approval
or a failing Gateway check, *Details* otherwise); **Installed** with status, CPU and memory
(`docker stats`, one sample per poll), the address (local port, or the Gateway address with its
scheme) and an *update* badge when the registry pins a newer version; **Available to install**.
Health items come from the background monitor (Settings → health interval).

### Page layout

Each card shows the application's icon with a status dot, its name and status (e.g. *Running ·
Healthy*), the favourite star and a ⋮ menu (Start, Stop, Restart, Live logs, Edit Compose,
Uninstall…). The detail header repeats the icon, a status pill and a meta line (version,
containers running, installed and last operation), with **Open** (the Gateway address when
published, else the local web port), ☆ and ⋮ (Open in window, Start, Stop, Restart, Update,
Live logs, Edit Compose, Back up, Uninstall…; actions that do not apply are disabled). The
operation panel appears only while an operation runs or after one failed.

## Security

Tabs: **Overview** (a security score and tiles for the firewall, open ports, app protection,
SSH, updates, sign-in, disk and boot; a tile opens its tab), **Firewall**, **Open ports**,
**App protection** (AppArmor, SELinux, Secure Boot, disk encryption, and Nexus applications
whose confinement is off), **Sign-in** (lockout, password rules, fingerprint, security key,
face, Phone Key), **SSH** (server, port, root and password sign-in, read
from `sshd_config` with the first-value-wins rule), **Updates** (automatic security updates,
waiting updates from `apt-check`, restart needed) and **Privileges** (admin helper, polkit,
docker group, Secret Service, administrators).

* **Score:** 0–100 from weighted checks: firewall on (20), disk encryption (15), no waiting
  security updates (10), Secure Boot (10), AppArmor or SELinux (10), open ports not reachable
  from anywhere (10), lockout after wrong passwords (6), automatic security updates (5), every
  Nexus application confined (5), password rules (4), SSH keys only and no root login (5, only
  if SSH runs) and no pending restart (3, only when one is needed). A check that can't be read
  here (a locked firewall, Secure Boot without `mokutil`) is left out, not counted against the
  computer, and is named under the score. *Good* is 80 or more, *Fair* 60 or more, otherwise
  *At risk*. The things to improve are listed with what each adds; one opens its tab.
* **Confinement:** a Nexus application whose AppArmor/SELinux confinement was turned off (its
  ⋮ menu in Applications) is listed under App protection with **Turn back on**, which recreates
  its containers (data volumes are kept).
* **Firewall:** on/off, default policies, the numbered ufw rules (IPv4; delete per rule) and an
  *Add rule* form. `ufw status` needs root: the page asks to unlock. Every change goes through
  the admin helper (`firewall.set`, polkit, audited). A rule is deleted only if it still reads
  as shown (numbers shift when rules change).
* **Open ports:** each listening port with its service, where it listens and whether other
  machines get through the firewall, and the program listening on it (program names only; for
  other users' programs after the firewall is unlocked, read by the admin helper with
  `ss -tulnp`): *This computer only*, *Allowed · local network*, *Allowed ·
  anywhere*, *Blocked* (default policy), *Blocked by a rule* or *Firewall off* (ufw takes the
  first matching rule). A blocked port has **Allow ▾** → *From the local network* (rules for
  10.0.0.0/8, 172.16.0.0/12 and 192.168.0.0/16) or *From anywhere* (confirmed).

## Logs

System → **Logs** has tabs: **Activity** (operations started from the Command Center and the
`nexus` CLI, as before), **System** (the journal: errors, warnings, info or all; this boot or
earlier too), **Applications** (every installed Nexus Application, with a container filter),
**Services** (system services NexusOS knows that exist on this computer, e.g. Docker, NGINX,
SSH, the admin helper; *Show all services* lists every loaded unit) and **Gateway** (NGINX
errors or requests, through the admin helper). Applications and services are found each time
the page loads, so ones installed later appear on their own. Each log has a search box (filters
the lines shown), a line count, **Live** (refresh every 5 s) and Refresh. Every text is
redacted. System and service logs need membership of `adm` or `systemd-journal`.

## Compose editor

Containers → Compose → **Edit Compose…** (or **Edit Compose** on an installed Nexus
Application) opens the project's Compose file in three tabs:

- **Visual**: one form per service: service and container name, image and tag, restart
  policy, command and entrypoint, CPU and memory limits, environment variables, ports,
  volumes and bind mounts, networks (create, attach, detach), start order (`depends_on`),
  health check and labels. Services, networks and named volumes can be added and removed.
  The form writes only the fields it changed into the YAML (ruamel.yaml round trip), so
  comments, order and long-syntax entries are kept; long-syntax ports and volumes are shown
  read-only and are edited in YAML.
- **YAML**: the file as it will be written; syntax errors are shown with their line.
- **Preview & Apply**: `docker compose config` validates the result with the project's other
  files and `.env`, the checks below run, and a diff is shown. **Apply** backs the file up
  (`$NEXUSOS_DATA_DIR/compose-backups/<project>/`, mode 600), writes it atomically and,
  if asked, runs `docker compose up -d` (named volumes and their data are kept). Backups can
  be loaded back into the editor and applied to restore.

Safeguards: values of variables whose names look secret (`PASSWORD`, `TOKEN`, `KEY`, …) are
never sent to the form, are masked in the diff, and are kept unless a new value is typed; the
activity log names the project only. Checks refuse invalid ports, mounting the Docker socket
and undeclared networks, and warn about privileged containers, host networking and volumes
removed from the file (their data is never deleted here). Files the user cannot write are
read-only; the editor never uses sudo.

Nexus Applications keep their release files untouched: edits go to
`nexus.override.yaml` in the application's directory, which Compose reads after them and
updates keep, and their ports must stay on `127.0.0.1` (use Access/the Gateway for other
machines). Any other Compose project (one not created by NexusOS) is edited in place, using the
files Docker recorded in the containers' labels.

## Running

```bash
nexus-center                          # installed
nexus-center --page ai --standalone   # one page in its own window
nexus-center --app ansible-ui         # a Nexus Application's web interface in a window
QT_QPA_PLATFORM=offscreen nexus-center --smoke                 # load every module, report QML warnings
nexus-center --smoke --size 1680x980 --screenshots /tmp/shots # PNG of each page (+ page states, e.g. spec cards)
nexus-center --benchmark 20 [--no-visit --page overview]       # resource report (JSON)
# from a checkout:
PYTHONPATH=command-center/backend:command-center/frontend python3 -m nexus_center
```

## Known limitations

* Terminals are **Konsole tabs**, not embedded in the Command Center window. Embedding
  needs a C++ QML plugin around KPty/Konsole's terminal part (planned).
* Files embeds no Dolphin view (Dolphin's KPart is a QWidget; planned via KIO models).
* Application web UIs open in the default browser (`embed: window`); embedded
  QtWebEngine views are planned and will load only on demand.
* KCM pages open in `kcmshell6` windows rather than inside the Command Center.
* File dialogs are not KDE dialogs by default (see *Platform theme*).
* `qmllint` reports ~800 style warnings (mostly unqualified access in delegates); no errors.
