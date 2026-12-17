# Ansible UI (awaiting its first image release)

Source: [thrinadsanjay/AnsibleUI](https://github.com/thrinadsanjay/AnsibleUI). NexusOS never
downloads or builds the code: it installs the release branch (`main`: `compose.yml`,
`.env.example`, README) at a pinned commit, pulls the images it names (pinned by digest) and
applies `compose.nexusos.yaml` (loopback-only port). Data lives in the named volumes
`ansible_data`, `app_data` and `app_config` (backed up).

Execution identity: Ansible runs inside the container. With rootless Docker the container's
root is the desktop user; with the system Docker it is real root on the host. Give the
application only the SSH keys and vault passwords for the machines it should manage.
