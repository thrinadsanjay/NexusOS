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

| id | status | source |
|----|--------|--------|
| private-cloud | unavailable | waiting for the first ForgeCloud image release |
| nexusops | unavailable | waiting for the first NexusOps image release |
| cloud-desktop | unavailable | waiting for the first CloudDesk image release |
| open-webui | available | ghcr.io/open-webui/open-webui:v0.13.3 |
| ansible-ui | unavailable | waiting for the first AnsibleUI image release |
| ollama | available | ollama/ollama:0.40.22; model checkboxes (`models` block) |
