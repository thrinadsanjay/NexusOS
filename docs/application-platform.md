# Nexus Application Platform

Nexus applications are optional, independently developed projects deployed with Docker
Compose. NexusOS never installs them automatically and never copies their source code:
the repository holds only the **registry** (`applications/registry/<id>.yaml`),
deployment definitions (`applications/<id>/`), version pins, configuration schemas,
health checks, gateway metadata and integration contracts.

## Applications (as found in their repositories, 2026-11-13)

| App | Source (pinned) | What the source actually is | Status |
|-----|-----------------|-----------------------------|--------|
| Private Cloud | `thrinadsanjay/ForgeCloud` release `main` | "Forge" (now Nexus Forge) self-service portal, Node.js + PostgreSQL, port 4100, `/health`; **Proxmox VE provider only** | experimental |
| NexusOps | `thrinadsanjay/NexusOps` release `main` | IPAM/DNS/DHCP/LDAP/PKI/SMTP platform; FastAPI + Celery + Postgres + Redis + OpenLDAP | experimental |
| Cloud Desktop | `thrinadsanjay/CloudDesk` release `main` | guacamole-lite Node gateway + guacd → RDP → host `xrdp 127.0.0.1:3389` (rootless Docker, `10.0.2.2`) | experimental |
| Open WebUI (separate) | — | replaced by Nexus AI, which includes it | unavailable |
| Ansible UI | `thrinadsanjay/AnsibleUI` release `main` | FastAPI app; Ansible runs in the container (local mode) or on an SSH server (remote mode) | experimental |
| Nexus AI (`ollama`) | `ollama/ollama:0.40.22` + `ghcr.io/open-webui/open-webui:v0.13.3` | one project and network; Open WebUI → `http://ollama:11434`; API on `127.0.0.1:11434`, web chat on `127.0.0.1:3000`; models chosen with checkboxes | available |

Notes taken from the source, not invented:

* **Private Cloud** — the pinned release is Proxmox VE only. ForgeCloud's development branch
  (renamed Nexus Forge) adds a KVM/libvirt provider over SSH; it reaches NexusOS when the pin
  moves to the first Nexus Forge release. Container lifecycle beyond Proxmox and Cloud Desktop
  integration are not in the code yet; the registry says so.
* **NexusOps** — the release never mounts the Docker socket (NexusOps' "manage compose
  services" feature is therefore unavailable); the NexusOS override publishes everything on
  loopback, and its secrets are generated. Its DHCP service uses host
  networking with `NET_ADMIN` and stays disabled until enabled in NexusOps. The overlay drops
  the release's `domainname` on OpenLDAP: rootless Docker cannot write the `kernel.domainname`
  sysctl ("open sysctl kernel.domainname file: reopen fd 8: permission denied"); the hostname
  `ldap.<LDAP_DOMAIN>` keeps `hostname --fqdn` working. The release already runs these
  containers with `apparmor:unconfined`, so AppArmor is not involved. LDAP is published on
  `127.0.0.1:1389` (`LDAP_PORT`), not the release's 389: rootless Docker cannot bind ports
  below 1024, and Install refuses such ports for every application before starting anything.
* **Cloud Desktop** — Install prepares the host after showing each step: installs `xrdp`,
  `xorgxrdp`, `plasma-session-x11` and `kwin-x11` (admin, password box), makes xrdp listen on
  **127.0.0.1:3389 only** and start **KDE Plasma (X11)** for its sessions (admin operation
  `xrdp.loopback`: `xrdp.ini` port and a NexusOS `/etc/xrdp/startwm.sh` that runs
  `startplasma-x11`; the originals are kept as `*.nexusos-orig`, and the original
  `startwm.sh` is the fallback if Plasma X11 is missing), and lets the user's **rootless Docker** reach the host's loopback
  at `10.0.2.2` (`~/.config/systemd/user/docker.service.d/nexusos-host-loopback.conf`,
  Docker restarted). `RDP_HOST` is then `10.0.2.2`. With the system Docker Install is blocked
  and says why: that Docker could only reach xrdp if xrdp listened on the network. The
  upstream default `host.docker.internal` does not reach the host from rootless Docker at all.
  Plasma does not run two sessions of one user at once: sign in through Cloud Desktop with an
  account that is not logged in on the screen. Plasma on Wayland (the NexusOS default on the
  screen) cannot run inside xrdp, so xrdp sessions always use Plasma on X11. Updating Cloud
  Desktop applies the session step to installations made before it existed.
* **Ansible UI** — the release keeps data in named volumes and mounts no SSH key; the NexusOS
  override publishes on `127.0.0.1:8088`, and `SECRET_KEY` and `ADMIN_PASSWORD` are generated. Ansible runs as the container's root: the desktop user with rootless Docker,
  real root with the system Docker (see `applications/ansible-ui/README.md`).
* **Ollama** — the upstream image, API on `127.0.0.1:11434` (Ollama has no authentication, so
  it is never published further; no gateway route). The registry's `models` block lists the
  models offered as checkboxes (name, size, note, default). Install downloads the ticked ones
  through the Ollama API (`/api/pull`, progress shown on the page) after the application is
  running and recorded, so a failed download leaves a working Ollama. Once installed, the page
  shows the downloaded models ticked; **Apply model changes** downloads newly ticked and
  deletes unticked ones after a confirmation. CLI: `nexus apps install ollama --model
  llama3.2:3b` (or `--default-models`), `nexus apps models ollama [--add M] [--remove M]`. The
  Command Center's AI page uses the same address. CPU inference only; the image is about
  9 GB. Port 11434 must be free (an Ollama installed on the host uses it too).

## Lifecycle (`nexus_core.apps.lifecycle`, `nexus apps …`, Command Center)

| Step | What happens |
|------|--------------|
| Dependency check | Docker + Compose plugin, git for source builds, required host ports, port conflicts, app dependencies; what cannot be fixed blocks Install |
| Host preparation | missing `host_packages` (never Docker itself) through `apt.install`, and fixed `host_setup` steps (`xrdp-loopback`, `docker-host-loopback`), and moving a rootless Docker on pasta to slirp4netns (pasta opens loopback ports on every interface); listed on the page and in the confirmation, run before the deployment |
| Install | copies deployment files to `~/.local/share/nexusos/apps/<id>/`; fetches the pinned commit (`git fetch --depth 1 <sha>`); generates secrets into `.env` (0600); `docker compose config` validation; `up -d [--build]`; checks with `ss` that the ports listen on loopback only (stops the app otherwise, also after start/restart/update); downloads chosen models (`models` apps); proposes a pending gateway route |
| Start / stop / restart | `docker compose` on project `nexus-<id>` |
| Settings | the registry's `config` keys, stored in `~/.local/share/nexusos/apps/<id>/.env` (0600) and passed with `docker compose --env-file`; a `.env` shipped by the application is never read. Command Center → Nexus Applications → Settings or `nexus apps config <id> [--set KEY=VALUE] [--reset KEY]`: secrets are never shown, only replaced or regenerated; `length` keys must have exactly that many characters (a stored value of the wrong length is regenerated on the next save or update); values with `$`, `#` or spaces are single-quoted so Compose reads them literally. Saving runs `up -d` (recreates containers); restart alone keeps the old values. Only declared keys can be set: they are the variables the Compose files read |
| Update | re-copies definitions, re-fetches if the pin changed, keeps existing secrets (except values of the wrong `length`), pull/rebuild, `up -d` |
| Status / health | compose services + HTTP health check on loopback |
| About | README (`release/README.md` once installed; before that `raw.githubusercontent.com` at `source_ref`, or the default branch for image-only entries with a GitHub homepage; cached in `~/.local/share/nexusos/cache/readme/`, max 256 KiB; images, badges and raw HTML removed; rendered with markdown-it, raw HTML escaped) and the registry's details |
| Logs | `docker compose logs` (secrets redacted) |
| Backup / restore | config archive + named volumes via a `busybox:1.37` helper container; archive 0600; restore requires confirmation |
| Uninstall | `down` (data kept) or `down --volumes` + delete (`--delete-data`) |
| Confinement | on by default. *Turn off AppArmor/SELinux for this application* (install dialog → Review, the installed app's page, `nexus apps install --no-confinement`, `nexus apps confinement <id> on\|off`) writes `compose.confinement.yaml` (0600) giving every service, optional components included, `apparmor=unconfined` and/or `label=disable` — only for the modules Docker reports in `docker info` SecurityOptions — and recreates the containers. Nothing else is relaxed (seccomp, capabilities, privileged, Docker socket). Rootless Docker applies no AppArmor profile, so on a default NexusOS the switch is disabled with that reason. A new install without the choice removes the file |

No application code on disk: neither this repository nor the ISO contains application code,
and NexusOS never downloads or builds it. `source_repo` + `source_ref` pin a commit of the
app's `main` release branch; Install and Update download it and keep only the release files
(compose file, .env.example, README.md, LICENSE, config/) in
`~/.local/share/nexusos/apps/<id>/release/`, delete the temporary checkout and any `src/`
source tree left by older NexusOS versions, pull the images, and refuse a release that builds, uses an image without a digest, mounts the Docker socket,
runs privileged or writes into the release directory. See `docs/app-release-contract.md`.

Registry rules (schema + `scripts/validation/validate_apps.py`): full 40-char commit SHA
for source repos, loopback-only ports and health URLs, reasons for planned/unavailable
apps, no Docker socket mounts, no `0.0.0.0` publishing.

## Integration contract

Each registry entry declares `contract`: API and health endpoints, authentication
(`none`, `local`, `oidc`, `keycloak-optional`), navigation entries, UI integration mode
(`window` = open in the browser; `webview` = embedded, only for apps that support it),
permissions and capabilities. The Command Center owns navigation, status and lifecycle;
each application owns its business logic and data. All current apps use `window`;
QtWebEngine is not loaded. Keycloak is optional and not required by the core OS.

`contract.signin` names the account to sign in with: `username` (or `username_key`, a
configuration key), `password_key` and optional `extra` passwords, all secret configuration
keys (checked when the registry loads). An installed application's page then shows
**Sign-in details**: the values stay hidden until **Show**, are read from the app's `.env` at
that moment and are not kept in the page's data, logs or activity. **Copy** puts a password on
the clipboard with KDE's `x-kde-passwordManagerHint: secret`, so the clipboard history does not
keep it. `first_run_only: true` marks applications that create the account on their first start
only (Cloud Desktop, NexusOps, Private Cloud): the page says that changing the value under
Settings later does not change the account.

## Status

| Feature | Status |
|---------|--------|
| Registry schema + validation | Implemented, tested |
| Lifecycle (install/start/stop/restart/update/uninstall/status/logs) | Implemented; tested with mocked Compose |
| Backup / restore | Implemented; backup tested (config); volume export needs Docker |
| Gateway route proposal | Implemented, tested |
| Real deployment of each app | **Not yet executed** (Docker Hub/GHCR pulls and source builds in the VM) |
| Embedded web UIs | Planned |
| Native service / KVM deployment adapters | Planned |
| Keycloak SSO | Planned (per app) |
