# Ansible UI (experimental)

Source: [thrinadsanjay/AnsibleUI](https://github.com/thrinadsanjay/AnsibleUI), Development
branch, pinned in `applications/registry/ansible-ui.yaml`. NexusOS builds the image from that
commit (`docker compose up --build`) and applies `compose.nexusos.yaml`:

| Upstream (development setup) | NexusOS |
|---|---|
| `8088` on every interface | `127.0.0.1:8088`; LAN only through an approved gateway route |
| `uvicorn --reload`, `./app` mounted | the image's code, no reload |
| `./data`, `./config`, `../Ansible_Data` | named volumes `app_data`, `app_config`, `ansible_data` (backed up) |
| SSH key from a Windows path | none; add keys inside the application |
| `SECRET_KEY=change-this…`, `admin123` | generated into the application's `.env` (mode 600) |

Execution identity: Ansible runs inside the container. With rootless Docker the container's
root is the desktop user; with the system Docker it is real root on the host (Docker's usual
model). Give the application only the SSH keys and vault passwords for the machines it should
manage.
