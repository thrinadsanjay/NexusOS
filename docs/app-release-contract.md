# Image releases for Nexus Applications

NexusOS deploys the maintainer's own applications (AnsibleUI, CloudDesk, NexusOps, ForgeCloud)
from **image releases**: the application repository keeps its code on a development branch and
publishes, on `main`, only what is needed to run the released images.

```
main (release branch, written by CI only)      develop (code, tests, Dockerfiles, CI)
├── compose.yml      images pinned by digest     ├── src/ ...  Dockerfile ...
├── .env.example     every variable, documented  ├── deploy/   templates for main
├── README.md        install, variables, ports   └── .github/workflows/
└── config/          optional, mounted read-only
```

NexusOS pins a `main` commit in its registry, downloads that commit and keeps only its release
files (compose file, .env.example, README.md, LICENSE, config/; no source code, no git history), writes the app's private `.env`, and runs
`docker compose -p nexus-<id> -f compose.yml -f compose.nexusos.yaml --env-file .env up -d`.

## Contract for `main` (checked by NexusOS before anything starts)

* Every service has `image: name:tag@sha256:<digest>`, third-party images included. No `build:`.
* No Docker socket mount, no `privileged: true`.
* No writable bind mount inside the repository directory: the directory is replaced on update.
  Persistent data goes in named volumes; `./config/...` may be mounted `:ro`.
* Variables come from `--env-file`: use `${VAR}` / `${VAR:-default}` in `environment:` and
  `ports:`, not `env_file: .env` (NexusOS does not create a `.env` next to `compose.yml`).
* Published ports default to loopback: `"${WEB_BIND:-127.0.0.1}:${WEB_PORT:-9080}:9080"`.
  NexusOS also overrides them to `127.0.0.1` and refuses to start an app listening elsewhere.
* Stable service names (NexusOS overrides refer to them), no `container_name`, a
  `healthcheck` on the web service, `restart: unless-stopped`.
* `.env.example` lists every variable with a comment: what it is, whether it is a secret, its
  format or exact length (e.g. `TOKEN_KEY` 32 characters: `openssl rand -hex 16`), default.
  Secret values are empty.

`nexus_core.apps.lifecycle.release_problems` implements the checks that can be read from
`docker compose config`; the rest is review.

## Switching an application to its image release

When the repository's release workflow has published a release, it prints a handoff block
(repository, `main` commit SHA, version, variables, ports, volumes, health URL). The NexusOS
registry entry then changes to:

```yaml
deployment:
  method: compose
  project: nexus-<id>
  source_repo: https://github.com/thrinadsanjay/<Repo>
  source_ref: <main commit SHA, 40 characters>
  upstream_compose: compose.yml
  files: [compose.nexusos.yaml]
```

with `config:` matching `.env.example` and `status: experimental` (or `available`). Update in Command Center then pulls the new images and
recreates the containers; data in named volumes is kept.

## Prompt for each application repository

Run this in a Claude Code session on the application repository (AnsibleUI, CloudDesk, NexusOps,
ForgeCloud). Replace `<APP>` and `<Repo>`; the application notes at the end list known issues.

```text
Set up the release process for this repository (<Repo>, application <APP>) so that NexusOS
can deploy it from prebuilt images. Target layout:

* Branch `develop` (create it from the current default branch if missing) holds all code,
  Dockerfiles, tests and CI. Make `develop` the branch new work goes to.
* Branch `main` becomes a release branch written only by CI. It contains exactly:
  compose.yml, .env.example, README.md, LICENSE (if the repository has one), and config/
  only if the application needs configuration files (or a small host helper script such as
  NexusOps' `nexusops`). No source code, no Dockerfiles, no
  .github directory. Create it as an orphan branch from the first release (do not merge code
  history into it). Do not delete anything from `develop`.

Release files: keep their templates on `develop` in deploy/ (deploy/compose.yml,
deploy/.env.example, deploy/README.md, deploy/config/...); every other file in deploy/ except
render-release.py and nexusos.yml is released as it is. The release job copies them to
`main` and replaces the image references with the pushed digests.

compose.yml rules (NexusOS refuses a release that breaks the first four):
1. Every service uses `image: <name>:<tag>@sha256:<digest>`; third-party images too
   (resolve digests with `docker buildx imagetools inspect`). No `build:` keys.
2. No Docker socket mount and no `privileged: true`. If a feature needs the Docker API,
   make it optional and off by default.
3. No writable bind mounts into the repository directory: persistent data (databases,
   uploads, generated certificates, logos, state) goes into named volumes. Read-only
   `./config/...:ro` mounts are fine. Host paths outside the repository (e.g.
   /run/systemd/sessions:ro) are fine when needed and documented.
4. Configuration only through `${VAR}` / `${VAR:-default}` interpolation in `environment:`
   and `ports:`; do not use `env_file: .env`. Every variable the app reads must appear.
5. Published ports: `"${<NAME>_BIND:-127.0.0.1}:${<NAME>_PORT:-<port>}:<port>"`.
6. Keep the existing service names, no `container_name`, `restart: unless-stopped`, a
   `healthcheck` on every long-running service, a health HTTP endpoint on the web service.
7. The application must start from an empty volume with only the variables set: create
   schemas, admin users and certificates at first start, and fail with a clear message
   when a required variable is missing or has the wrong format.

.env.example: every variable, grouped, with a comment line each: meaning, secret or not,
format or exact length and how to generate it (e.g. `openssl rand -hex 16` for a
32-character key), default. Secret values empty. README.md on main: what the app is,
requirements, quick start (`cp .env.example .env`, fill secrets, `docker compose up -d`),
variable table, ports, volumes and backup, upgrade (`docker compose pull && up -d`),
link to `develop` for development.

CI/CD (GitHub Actions on `develop`, using GITHUB_TOKEN only, actions pinned by commit SHA):
* ci.yml, on pull requests and pushes to `develop`: lint and tests; build every image
  (no push on pull requests); on `develop` push to GHCR as `:edge` and `:sha-<short>`;
  validate deploy/compose.yml with `docker compose config` using deploy/.env.example
  filled with dummy values.
* release.yml, on tags `v*.*.*` pushed on `develop` (and workflow_dispatch with a version
  input): run the tests; build linux/amd64 (and linux/arm64 if the images support it)
  with docker/build-push-action, provenance and SBOM on, push
  `ghcr.io/thrinadsanjay/<image>:<X.Y.Z>` and `:<X.Y>`, OCI labels including
  org.opencontainers.image.source and .version; read each pushed digest; render deploy/
  into a clean directory with `name:X.Y.Z@sha256:digest` references and third-party
  digests; check it: no `build:`, every image has a digest, `docker compose config`
  passes; commit it to `main` as "Release vX.Y.Z" with the github-actions bot identity
  (permissions: contents write, packages write); create a GitHub Release vX.Y.Z whose
  notes end with the NexusOS handoff block below. Never force-push `main` after the
  first release; each release is a new commit.
* Make the GHCR packages public (document the one-time setting in the README of
  `develop`), because NexusOS pulls without logging in.
* Optional: Dependabot for GitHub Actions, Docker base images and dependencies.

NexusOS handoff block (in the release notes and the job summary), exactly this shape:
  repository: https://github.com/thrinadsanjay/<Repo>
  version: X.Y.Z
  main_commit: <40-character SHA of the release commit on main>
  compose: compose.yml
  services: [<names>]
  ports: [{name: web, port: <container port>, variable: <NAME>_PORT, default: <port>}]
  health_url: http://127.0.0.1:<port>/<path>
  volumes: [<named volumes to back up>]
  variables:
    - {key: <KEY>, secret: true|false, required: true|false, length: <n or null>,
       generate: password|token|hex16|hex32|none, default: <value or null>,
       description: <one line>}
  host_requirements: [<host packages or services, e.g. xrdp on 3389>]

Work on a feature branch from `develop`, open a pull request to `develop`, and show me
the plan before the first release. Do not push to `main` by hand; the first `main`
appears with the first tag. Do not put secrets in the repository; use GitHub secrets only
if a step really needs one.
```

### Application notes for the prompt

* **CloudDesk**: `./data`, `./logos` and `./certs` become named volumes (generate a self-signed
  certificate at first start when none is mounted). `TOKEN_KEY` must be exactly 32 characters
  (`generate: hex16`, `length: 32`). Keep `/run/systemd/sessions:/host/sessions:ro`. Default
  `DESKTOP_NAME`/`DISPLAY_HOSTNAME` should not say Debian/pve.
* **AnsibleUI**: no development reload or source mounts; data in named volumes
  (`ansible_data`, `app_data`, `app_config`, as NexusOS backs up today).
* **NexusOps**: remove the Docker socket mount (the "manage compose services" feature becomes
  optional and off); images move from `:latest` to version tags with digests; the DHCP
  service's `network_mode: host` and its capabilities must be documented.
* **ForgeCloud**: database in the `forge-db` volume; Proxmox credentials only as variables.
