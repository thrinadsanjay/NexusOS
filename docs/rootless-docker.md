# Rootless Docker on NexusOS

Rootless Docker runs the Docker daemon and its containers as **your own user**. A container
that escapes can do only what your account can do; nothing gets root. The Containers page of
the Command Center and the `docker` command then work without `sudo` and without joining the
`docker` group, which is root-equivalent (see `security.md`).

Everything below uses packages from the Ubuntu archive. `docker-ce-rootless-extras` is a
Docker Inc. package and is not available; Ubuntu ships the same setup tool inside `docker.io`,
under `/usr/share/docker.io/contrib/`.

> Run every command as your **normal user**, in a terminal of your desktop session, not as
> root and not after `sudo -i` or `su`. Only the lines that start with `sudo` need the
> administrator password. Rootless Docker set up as root is not rootless.

## 1. Install the packages

```sh
sudo apt update
sudo apt install docker.io rootlesskit uidmap slirp4netns dbus-user-session iproute2
```

`rootlesskit` creates the user namespace (Ubuntu's AppArmor already has a profile that allows
it), `uidmap` maps the container's users onto a range of your own sub-IDs, and `slirp4netns`
gives the containers their network.

## 2. Check your sub-ID range

```sh
grep "^$USER:" /etc/subuid /etc/subgid
```

Both files should list your user (for example `sanjay:100000:65536`). Users created by the
installer and by `adduser` have one. If a line is missing:

```sh
sudo usermod --add-subuids 100000-165535 --add-subgids 100000-165535 "$USER"
```

## 3. Set up the daemon for your user

```sh
PATH=/usr/share/docker.io/contrib:$PATH dockerd-rootless-setuptool.sh install
systemctl --user enable --now docker
```

The `PATH=` prefix is needed: the tool looks for `dockerd-rootless.sh` on the PATH, and Ubuntu
installs it next to the tool, not in `/usr/bin`. It writes `~/.config/systemd/user/docker.service`
and starts the daemon; the socket is `$XDG_RUNTIME_DIR/docker.sock` (`/run/user/<uid>/docker.sock`).

If the tool stops with *Missing system requirements … modprobe nf_tables*, load the module and
run it again:

```sh
sudo modprobe nf_tables
```

## 4. Point the `docker` command at it

```sh
docker context create rootless --docker "host=unix://$XDG_RUNTIME_DIR/docker.sock"
docker context use rootless
```

(Ubuntu's copy of the setup tool cannot create the context itself, so this is a separate step.)
The Command Center needs nothing: it uses `$XDG_RUNTIME_DIR/docker.sock` whenever that socket
exists, before the system socket.

## 5. Check it

```sh
docker info --format '{{.SecurityOptions}}'   # lists name=rootless
docker run --rm hello-world
```

Then open **Command Center → Containers** and press **Refresh**. On a NexusOS version before
this change the page kept using the system socket while the system daemon was running; update
first (`sudo apt update && sudo apt upgrade`).

## Optional

* **Keep containers running after you log out, and start them at boot:**
  `sudo loginctl enable-linger "$USER"`.
* **Stop the system-wide daemon** if nothing else uses it (it still runs as root):
  `sudo systemctl disable --now docker.service docker.socket`. Images and containers of the
  system daemon (`/var/lib/docker`) are separate from yours (`~/.local/share/docker`) and stay
  where they are.

## Differences from the system daemon

* **Ports below 1024** cannot be published (`-p 80:80` fails). Use a higher port
  (`-p 8080:80`); the NexusOS gateway publishes Nexus applications on 80/443 for you.
* `--privileged` containers get only your own privileges: no loading kernel modules, no raw
  disk access. Most development containers are unaffected.
* Published ports are forwarded by RootlessKit; the container sees connections as coming
  from inside its network, not from the client's address.
* Data lives in `~/.local/share/docker` and counts against your home directory.

## Undo

```sh
systemctl --user disable --now docker
PATH=/usr/share/docker.io/contrib:$PATH dockerd-rootless-setuptool.sh uninstall
docker context use default && docker context rm rootless
rm -rf ~/.local/share/docker        # deletes your rootless images and containers
```

## How this was checked

On Ubuntu 26.04 packages (docker.io 29.1.3, rootlesskit 2.0.2): a fresh user ran steps 1–5 in
a disposable systemd container; the daemon reported `name=rootless`, the service was enabled,
and a container ran with root inside mapped to the user outside. Container-only adjustments
that a real desktop does not need: `/dev/net/tun` opened to users (udev does this on a
desktop), a tmpfs for `~/.local/share/docker` (overlay on overlay), and `--skip-iptables`
(the test kernel had no `nf_tables`).
