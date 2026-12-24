# Security policy

## Supported versions

| Version | Security fixes |
|---|---|
| 1.0.x (`stable` channel) | yes |
| release candidates, `testing` channel | best effort, fixed in the next build |
| 0.x development builds | no |

Ubuntu packages (kernel, libraries, applications from the Ubuntu archive) get their security
updates from Ubuntu. Report problems in them to Ubuntu
(<https://ubuntu.com/security/disclosure-policy>). This policy covers what NexusOS adds: the
Command Center, the management agent, the `nexus` command, the installer configuration,
NexusOS packages and the update repository.

## Reporting a vulnerability

Please **do not open a public issue**. Use GitHub's private reporting: the repository's
**Security** tab → **Report a vulnerability**.

Include what is affected (package and version: `nexus version`), how to reproduce it and the
impact you see. Do not include real passwords, keys or personal data; redact logs.

What to expect:

- acknowledgement within 7 days;
- an assessment and a plan within 30 days;
- a fix in the `testing` channel first, then `stable`, with a security advisory that credits
  you (unless you prefer not to be named).

## Scope highlights

Especially interesting: privilege escalation through the management agent or polkit
policy, command injection through the Command Center or `nexus`, secrets exposed in logs or
diagnostic reports, the APT repository signature or pinning, and the installer handling of
disks and the encryption passphrase.
