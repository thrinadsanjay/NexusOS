# SSH Connections and local terminals

Local terminals and remote sessions run in **Konsole**, using **OpenSSH**; NexusOS adds
profile management, secure credentials, host-key verification and SFTP on top. No terminal
emulator or SSH protocol is implemented by NexusOS.

## Local terminals (Home → Terminal)

**Terminal** at the top of Home (or Ctrl+Alt+T, or "terminal" in search) opens a small popup:
a folder (typed, browsed, or one of the five most recent), the shell (only installed ones:
Bash, Zsh, fish) and **Open**, which starts a Konsole tab (`konsole --new-tab --workdir …
-p tabtitle=… --profile Nexus`). Recent folders are kept in the local store; folders that no
longer exist are not offered. Tabs, split panes (Ctrl+( / Ctrl+)), search (Ctrl+Shift+F),
copy/paste, fonts, colour schemes and output export are Konsole features.

**Status:** launching implemented; verified by unit tests and screenshots — needs a Plasma session (VM).

## SSH Connections page

Saved servers only. The list is grouped (Production first), filtered by chips (All,
Favorites, each group) and search; the dot shows whether the server's SSH port answers now
(TCP connect, 1.5 s; for a server behind a jump host, the state of the jump host). Selecting
one shows **Overview** (address, user, sign-in, jump host, last connection, tunnels, trusted
host key, notes), **Files** (SFTP) and **History**; **Connect** opens a Konsole tab.

Ways to add a connection:

* **Add** — a dialog with tabs *Connection* (paste `ssh -p 2222 admin@host`, `user@host:port`
  or `ssh://` to fill host, port, user, key and jump host; name, group, tags, notes,
  favorite, *Production server*), *Sign-in*, *Jump & tunnels* and *Advanced* (keep-alive,
  connect timeout, compression, Konsole profile, reconnect on session restore).
* **Import ~/.ssh/config** — concrete `Host` entries (no wildcards, `Match` blocks skipped)
  with `HostName`, `User`, `Port`, `IdentityFile`, `ProxyJump`; entries that already exist or
  have problems (bad host, missing key file) are shown but not selectable. The file is not changed.

**Production servers** have a red tag, ask before connecting and never reconnect
automatically (`reconnect_on_restore` is forced off).

### Sign-in

* **SSH key** — the keys in `~/.ssh` that have a `.pub` (type, size, comment, whether a
  passphrase protects them, how many connections use them; RSA < 3072 and DSA are marked
  *Weak*), or any file. **Create a new key** writes an Ed25519 key in OpenSSH format
  (`~/.ssh/<name>`, 0600, passphrase-encrypted with bcrypt KDF when given) in-process — the
  passphrase is never on a command line. **Copy public key to server** runs `ssh-copy-id`
  in a Konsole tab, where the server's password is typed. **Remember the key passphrase**
  stores it in KDE Wallet (`sshkey-<id>`); askpass answers the passphrase prompt.
* **Password** — stored in KDE Wallet (`ssh-<id>`); replaced when typed again, removed when
  the connection switches to another method or is deleted.
* **SSH agent** — the keys in `ssh-agent`; nothing is stored.

### First connection

Before the first **Connect**, `ssh-keyscan` fetches the server's keys and compares them with
`~/.ssh/known_hosts`:

| Result | What happens |
|--------|--------------|
| known (a scanned key is trusted) | connects |
| new | dialog with the SHA256 fingerprint and *Trust and connect* |
| changed (keys trusted for this host, none match) | red stop, no Trust button; remove the old key with `ssh-keygen -R` |
| behind a jump host | OpenSSH asks in the terminal (never for saved passwords: those force `StrictHostKeyChecking yes`) |
| unreachable | error with the reason |

## Connection profiles

Stored in `~/.local/share/nexusos/command-center.db` (0600). A profile holds name,
host/IP, port, user, auth method (`agent`, `key`, `password`), key **path** reference,
credential **reference**, jump host (another profile → `ProxyJump`), port forwards
(local, remote, SOCKS), allowed OpenSSH options, group (Favorites, Production,
Development, Homelab, Cloud servers, Custom), tags, favorite, Konsole profile, notes.

Validation rejects anything that could inject commands: only allow-listed options
(`ServerAliveInterval`, `Compression`, `StrictHostKeyChecking` = yes/ask/accept-new — never
`no` — …); `ProxyCommand`, `LocalCommand` and friends are refused; jump-host loops are
refused; agent forwarding requires explicit, recorded consent.

## Sessions

A per-session OpenSSH config is generated into `$XDG_RUNTIME_DIR/nexusos/ssh_config`
(0600, includes `~/.ssh/config` last) and used with `ssh -F <config> nexus-<id>` in a
Konsole tab. Connection events feed history and "Recent".

## Credentials

* Stored in the **Secret Service** (KDE Wallet on Plasma; GNOME Keyring also works) via
  `python3-secretstorage`, attributes `application=nexusos, ref=<name>`.
* **No plaintext fallback**: without a Secret Service, saving fails (tested).
* Profiles store only a reference. Metadata (kind, username, rotation reminder) is in SQLite.
* Password and key-passphrase prompts are answered by `/usr/lib/nexusos/nexus-askpass`
  (`SSH_ASKPASS_REQUIRE=force`). It answers only password/passphrase prompts and **refuses
  host-key and other questions**; every profile with a saved secret also forces `StrictHostKeyChecking yes`,
  so a stored password can never silently accept an unknown host.
* Private keys are referenced by path and never copied.

## Host keys

The first Connect, **Check again** on the Overview and `nexus ssh trust` run `ssh-keyscan`,
show SHA256 fingerprints and, after the user confirms they match, append them to
`~/.ssh/known_hosts` (0600).

## SFTP

Paramiko with `RejectPolicy` and the user's `known_hosts`: list, navigate, upload, download
(progress, cancellation), mkdir, rename, delete (confirmation; refuses `/`; directories
must be empty). Credentials come from the Secret Service. SFTP through jump hosts is not
supported yet (use `sftp -J` in a terminal). The connection is closed when the page is hidden.

## Status

| Feature | Status |
|---------|--------|
| Profiles CRUD, groups, favorites, tags, search, history, recent | Implemented, tested |
| Generated OpenSSH config: ports, users, ProxyJump, forwards, options | Implemented, tested |
| Agent forwarding with consent | Implemented, tested |
| Secret Service credentials (per connection, cleaned up on change/delete), no plaintext | Implemented, tested (memory backend + fail-closed) |
| askpass behaviour | Implemented, tested |
| Known-host verification | Implemented, tested (ssh-keygen) |
| SFTP operations | Implemented, tested with a fake client; **experimental** against real servers |
| Konsole tabs / split panes | Experimental (needs Plasma VM) |
| Paste an ssh command, import ~/.ssh/config, key list, create key, reachability, host key states | Implemented, tested |
| Copy public key (ssh-copy-id in Konsole) | Implemented, tested (argv); experimental against real servers |
| Embedded terminal widget | Planned |
| KDE Wallet as Secret Service on Plasma 6.6 | To verify in the VM |

## CLI

```bash
nexus ssh add homelab admin@192.168.1.10:2222 --group Homelab --tag nas --forward L:127.0.0.1:8080:127.0.0.1:80
nexus ssh list [query] / profiles / config
nexus ssh trust homelab
nexus ssh connect homelab [--here]
nexus ssh credentials set homelab-root --kind ssh-password   # prompts without echo
nexus ssh credentials list|delete
nexus ssh remove homelab
```
