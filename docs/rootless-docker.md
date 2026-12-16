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
gives the daemon and containers their network.

## 2. Check your sub-ID range

```sh
grep "^$USER:" /etc/subuid /etc/subgid
```

Both files should list your user (for example `sanjay:100000:65536`). Users created by the
installer and by `adduser` have one. If a line is missing:

```sh
sudo usermod --add-subuids 100000-165535 --add-subgids 100000-165535 "$USER"
```

Also check that your primary group in `/etc/passwd` is the one your session runs with; the
two numbers must be equal:

```sh
id -g; getent passwd "$USER" | cut -d: -f4
```

If they differ, `newuidmap` refuses to start the daemon (*Target process is owned by a different
user … gid:1000 pw_gid:113*). See **Troubleshooting** below.

## 3. Set up the daemon for your user

```sh
PATH=/usr/share/docker.io/contrib:$PATH dockerd-rootless-setuptool.sh install
systemctl --user daemon-reload
systemctl --user enable --now docker
```

This keeps Docker's default rootless network, **slirp4netns** with the builtin port driver,
which publishes a port exactly where you ask: `-p 127.0.0.1:8080:80` is on `127.0.0.1` only.

> **Do not switch the rootless network to pasta** (`DOCKERD_ROOTLESS_ROOTLESSKIT_NET=pasta`).
> rootlesskit's pasta network only works with the *implicit* port driver, which opens every
> published port on **all** network interfaces: `-p 127.0.0.1:8080:80` becomes reachable from
> your whole network. An earlier version of this guide recommended pasta; see **Coming from the
> pasta setup** below. Nexus Applications refuse to keep running with a port open beyond
> `127.0.0.1`, and their Install switches a pasta setup back to slirp4netns.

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

## Coming from the pasta setup

If you followed an earlier version of this guide, `~/.config/systemd/user/docker.service.d/network.conf`
selects pasta. Check what is active:

```sh
systemctl --user show docker -p Environment | tr ' ' '\n' | grep ROOTLESSKIT_NET
```

`…=pasta` means every published port is on your network. Switch back to slirp4netns:

```sh
sudo apt install slirp4netns
rm ~/.config/systemd/user/docker.service.d/network.conf
systemctl --user daemon-reload && systemctl --user restart docker
docker run -d --name porttest -p 127.0.0.1:18088:80 busybox:1.37 httpd -f
ss -ltn 'sport = :18088'       # must show 127.0.0.1:18088, not 0.0.0.0 or *
docker rm -f porttest
```

Installing a Nexus Application does the same for you: it writes
`~/.config/systemd/user/docker.service.d/nexusos-network.conf` (slirp4netns, builtin port
driver), which overrides `network.conf`, and restarts Docker after showing the step.

## Host loopback (Cloud Desktop)

Rootless Docker keeps containers away from this computer's `127.0.0.1` services by default.
Installing **Cloud Desktop** asks to turn that off (it shows the step first): it writes
`~/.config/systemd/user/docker.service.d/nexusos-host-loopback.conf` with
`DOCKERD_ROOTLESS_ROOTLESSKIT_DISABLE_HOST_LOOPBACK=false` and restarts Docker. Your
containers can then reach loopback-only services at `10.0.2.2` (Cloud Desktop uses it for
xrdp, which then never listens on the network). Undo: delete that file, then
`systemctl --user daemon-reload && systemctl --user restart docker`.

## Differences from the system daemon

* **Ports below 1024** cannot be published (`-p 80:80` fails). Use a higher port
  (`-p 8080:80`); the NexusOS gateway publishes Nexus applications on 80/443 for you.
* `--privileged` containers get only your own privileges: no loading kernel modules, no raw
  disk access. Most development containers are unaffected.
* Data lives in `~/.local/share/docker` and counts against your home directory.

## Troubleshooting

**`newuidmap: Target process is owned by a different user … gid:1000 pw_gid:113`**: your
primary group in `/etc/passwd` (here 113) was changed after you logged in; your session still
runs with the old one (1000). This usually comes from `usermod -g <group>` typed where
`usermod -aG <group>` (add a supplementary group) was meant. Look at both groups:

```sh
getent group 1000 113
```

Set the primary group back to your own group (the one named like your user, normally 1000),
log out and back in, then repeat step 3:

```sh
sudo usermod -g "$USER" "$USER"
```

If you had changed it to `docker` on purpose and want to keep `docker` access, add it as a
supplementary group instead (`sudo usermod -aG docker "$USER"`); that is root-equivalent, and
rootless Docker does not need it. Files created while the primary group was wrong belong to
that group; `find ~ -group 113 -exec sudo chgrp "$USER" {} +` returns them.

**`dial tcp: lookup registry-1.docker.io on 10.0.2.3:53: … i/o timeout`**: slirp4netns's DNS
forwarder (10.0.2.3) got no answer. It forwards to the servers in `/etc/resolv.conf`; on
Ubuntu that is systemd-resolved's `127.0.0.53`. Check these, in order:

```sh
resolvectl query registry-1.docker.io                   # the host itself resolves
systemctl --user show docker -p Environment | tr ' ' '\n' | grep ROOTLESSKIT
sudo journalctl -k --since -10min | grep -i 'apparmor.*denied'
journalctl --user -u docker --since -10min | grep -i -e slirp -e dns
```

Then turn host loopback on (the Cloud Desktop setting below; slirp4netns then reaches
`127.0.0.53` without restriction) and restart Docker. Do not fix it by switching to pasta
(see step 3). If it still times out, send the output of the four commands above.

**`/usr/share/docker.io/contrib/docker: not found`** during step 3: harmless; Ubuntu's copy of
the tool looks for the CLI next to itself (the reason for step 4).

**`Failed to enable unit: Unit docker.service does not exist`**: step 3's first command did not
finish; fix the error it printed and run it again.

## Undo

```sh
systemctl --user disable --now docker
rm -r ~/.config/systemd/user/docker.service.d   # network.conf and the NexusOS drop-ins
PATH=/usr/share/docker.io/contrib:$PATH dockerd-rootless-setuptool.sh uninstall
docker context use default && docker context rm rootless
rm -rf ~/.local/share/docker        # deletes your rootless images and containers
```

## How this was checked

On a real NexusOS install (1.0.0~rc2.23, docker.io 29.1.3, pasta): `docker run --rm
hello-world` worked and the Command Center's Containers page listed the user's containers
from the rootless daemon, with the system daemon still installed. On that install slirp4netns
had timed out on DNS once, before host loopback was turned on; not yet re-checked.

Ports, on Ubuntu 26.04 packages (docker.io 29.1.3, rootlesskit 2.0.2, passt 2026-01-20,
slirp4netns 1.3.3) in a disposable systemd container: with pasta (implicit port driver)
`-p 127.0.0.1:18088:8000` listened on `0.0.0.0:18088`; rootlesskit refuses pasta with the
builtin driver (*network "pasta" requires port driver "none" or "implicit"*). With slirp4netns
and the builtin driver the same container listened on `127.0.0.1:18088` only, with an old
pasta `network.conf` still present next to `nexusos-network.conf`. With `/etc/resolv.conf` on
systemd-resolved's stub, slirp4netns resolved `github.com` from the daemon's namespace with
host loopback both disabled and enabled, and `10.0.2.2` reached a service on the host's
`127.0.0.1`.

In the same container a
fresh user ran steps 1–5; the daemon reported `name=rootless`, the service was enabled,
and a container ran with root inside mapped to the user outside. Container-only adjustments
that a real desktop does not need: `/dev/net/tun` opened to users (udev does this on a
desktop), a tmpfs for `~/.local/share/docker` (overlay on overlay), and `--skip-iptables`
(the test kernel had no `nf_tables`).
