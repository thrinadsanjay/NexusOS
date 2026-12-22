# Nexus application registry

One YAML file per application (`<id>.yaml`), validated by
`nexus_core.apps.registry.AppDefinition` (`scripts/validation/validate_apps.py`).
Deployment files live in `applications/<id>/`.

Rules enforced by the schema:

* `source_repo` + `source_ref` pin a commit of the application's **release branch** (`main`:
  compose.yml, .env.example, README, config/). NexusOS downloads only those files and pulls the
  images they name (pinned by digest); it never downloads or builds source code, and neither
  this repository nor the ISO contains application code. See `docs/app-release-contract.md`.
* Published ports bind to loopback only; LAN access goes through the NexusOS Gateway.
* Health checks target loopback URLs.
* Secrets are generated at install time into `~/.local/share/nexusos/apps/<id>/.env` (0600).
* `planned` / `unavailable` entries must explain why.

Users add their own entries from a Compose file in Nexus Applications (**Add**): they are read
from `~/.local/share/nexusos/custom-apps` (that user) and `/etc/nexusos/apps` (every user) after
this directory, in the same layout; an entry with the id of one here replaces it (an edit). See
`docs/command-center.md`, "Adding and editing applications".

| id | status | source |
|----|--------|--------|
| private-cloud | experimental | ForgeCloud release `main` @ 4602175 (image sha-924e6ec) |
| nexusops | experimental | NexusOps release `main` @ 7a0df1b (images sha-d1ea7ab) |
| cloud-desktop | experimental | CloudDesk release `main` @ b95faec (images sha-b09a0de) |
| open-webui | unavailable | replaced by Nexus AI (`ollama`), which includes Open WebUI |
| ansible-ui | experimental | AnsibleUI release `main` @ ec6355a (images sha-3ad4cea) |
| ollama (Nexus AI) | available | ollama/ollama:0.40.22 + ghcr.io/open-webui/open-webui:v0.13.3, one project and network; model checkboxes (`models` block) |
