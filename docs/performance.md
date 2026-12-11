# Performance and resource policy

The Command Center must make the OS easier to manage without making it heavier. This
document defines the budgets and records **measured** numbers. Nothing here is estimated.

## Budgets (target: NexusOS on a Plasma 6 Wayland session)

| Metric | Budget | Notes |
|--------|--------|-------|
| Startup to first window (warm) | ≤ 1.0 s | Ryzen 9 9900X class; ≤ 2.0 s on a 4-core laptop |
| Idle RSS after launch (Overview) | ≤ 180 MiB | includes Qt Quick, PySide6, Python |
| Idle RSS after opening every module | ≤ 250 MiB | controllers stay cached, pages unloaded |
| Idle CPU, Command Center visible | ≤ 0.5 % | Overview polling at 5 s |
| Idle CPU, minimised / non-polling page | ≈ 0 % | timers stop on page change |
| Page load | ≤ 150 ms | per module, first open |
| Persistent background services added | 0 | agent is socket-activated, exits after 120 s idle |
| Processes left after quitting | 0 | measured by the benchmark |

## How to measure

```bash
scripts/benchmarks/command-center.sh --runs 3 --idle 20             # from a checkout
scripts/benchmarks/command-center.sh --installed --runs 5 --idle 30 # installed package, in the VM
```

Writes `build/benchmarks/<host>-<timestamp>.json` with medians of: plain launch (Overview),
all-modules visit, per-module controller/page load times, leftover processes, and whether
Docker/Ollama/the agent were running. Use a real Wayland session for representative
numbers; without a display the script uses `QT_QPA_PLATFORM=offscreen` (software rendering).

## Measured results

### Development container (2026-11-13)

Intel Xeon @ 2.10 GHz, 4 vCPU, 15.7 GiB, kernel 6.18, Python 3.13, PySide6 6.12 (pip),
`offscreen` platform, Docker daemon running with no containers, Ollama absent. 3 runs, medians.

| Metric | Result | Budget |
|--------|--------|--------|
| Startup to window (plain launch) | **508 ms** | ≤ 1.0 s ✔ |
| Idle RSS, plain launch | **131.5 MiB** | ≤ 180 MiB ✔ |
| Idle CPU, plain launch (10 s) | **0.29 %** | ≤ 0.5 % ✔ |
| Threads, plain launch | 3 | — |
| Idle RSS after all 14 modules | **149.9 MiB** | ≤ 250 MiB ✔ |
| Idle CPU after all modules | **0.31 %** | ≤ 0.5 % ✔ |
| Page load (first open) | **5 – 39 ms** (Terminal & SSH slowest) | ≤ 150 ms ✔ |
| Controller import | 0.7 – 14 ms; Overview 160 ms (first backend import) | — |
| Leftover processes | 0 | 0 ✔ |

### Ubuntu 26.04 container with the built packages (2026-11-13)

Same host, `ubuntu:26.04`, distribution PySide6 and Python 3.14, packages installed with
APT, `offscreen`, Docker and Ollama **not installed**, all 14 modules visited, 10 s idle
(`build/integration/benchmark-container.json`):

| Metric | Result |
|--------|--------|
| Startup to window | **646 ms** |
| Idle RSS after all modules | **177.5 MiB** |
| Idle CPU | **0.42 %** |
| Threads | 4 |
| Page loads | 7 – 68 ms |

### Plasma 6.6 Wayland session in a container (2026-11-14)

Same host. `scripts/validation/plasma-session-container.sh`: Ubuntu 26.04, systemd, Plasma 6.6,
KWin Wayland (virtual output, **software** rendering, no GPU), packages installed with APT,
`nexus-center` started from the session as user `nexus`. Single runs.

| Metric | KDE platform theme | Nexus default (`generic`) | Budget |
|--------|--------------------|---------------------------|--------|
| Startup to window, plain launch | 494 ms | **412 – 438 ms** | ≤ 1.0 s ✔ |
| Idle RSS, plain launch | 242.4 MiB ✘ | **149 – 155 MiB** | ≤ 180 MiB ✔ |
| Idle CPU, plain launch (8 s) | 0.25 % | **0.12 %** | ≤ 0.5 % ✔ |
| Threads, plain launch | 19 | 10 | — |
| Idle RSS after all 14 modules | 255.9 MiB ✘ | **200 – 203 MiB** | ≤ 250 MiB ✔ |
| QML warnings | 0 | 0 | 0 ✔ |

With the operations dashboard (0.2.0-dev, same harness): plain launch **343 ms**, idle RSS
**158.7 MiB**; after all modules **238.7 MiB** (≤ 250 ✔). The dashboard refreshes live values
every 5 s, services/mounts/infrastructure every minute and APT/sysstat every 30 minutes, each
in a background task, and only while the page is visible.

The KDE platform theme plugin (`plasma-integration`) loads KF6 configuration, KIO and the
Breeze style machinery into the process: about **93 MiB RSS and 9 threads** for a UI that
draws every control itself. `xdgdesktopportal` measured the same as `kde` (it wraps it).
`nexus-center` therefore sets `QT_QPA_PLATFORMTHEME=generic` by default. The trade-off is
that file pickers (gateway certificate import, compose files, SFTP) are Qt Quick dialogs
instead of KDE ones. Native dialogs: `NEXUS_CENTER_PLATFORMTHEME=kde nexus-center`
(or `desktop` to keep whatever the session exports).

### Not yet measured

* GPU-accelerated Qt Quick on real hardware — run the benchmark in the VM or on a workstation.
* The target Ryzen 9 9900X workstation.
* Long-running sessions (memory growth over hours).

## Boot time

`nexus system boot-report` (`--json` for scripts) shows where the last boot spent its
time: the `systemd-analyze` phases, the slowest units, the critical chain to the desktop
target, devices the kernel gave up waiting for, and whether the hibernation resume device
in `/etc/initramfs-tools/conf.d/resume` exists. Every finding has a hint.

What NexusOS does to keep the boot short:

| Change | Saves |
|--------|-------|
| NGINX is not started at boot until the gateway has a route (`nexusos-gateway` postinst; applying the first route starts and enables it) | `nginx.service` pulls in `network-online.target` and with it `NetworkManager-wait-online` (several seconds) |
| Crash reporting is opt-in: `apport.service` starts only when `/etc/nexusos/apport.enabled` exists (`nexusos-defaults`) | ~5–7 s measured in VirtualBox |
| The install test records `boot-report` on the first boot and fails on a boot that waits for a missing device | catches a stale resume device (~30 s on every boot) |

Reading the numbers:

- With an **encrypted disk**, the kernel/initramfs time and `dev-mapper-…-root.device`
  include the time the passphrase prompt waited for you.
- In **VirtualBox on Windows**, a green turtle in the VM's status bar means Hyper-V (or
  Virtualization-based security / Memory integrity) is on and VirtualBox runs through the
  slow Windows Hypervisor Platform: every phase is several times slower. Turn those off on
  the host, or accept the slowdown. Also: a fixed-size VDI on an SSD, *Use Host I/O Cache*
  on the SATA controller, *Solid-state Drive* ticked on the disk, and the VM folder excluded
  from anti-virus scanning.

## Design rules that keep it light

1. One process; QML pages load on demand through a single `Loader`.
2. Module controllers import their backend on first use.
3. Timers run only for the visible page; intervals are configurable (1–60 s).
4. Expensive data (package catalogue, updates) is cached and refreshed on request.
5. Docker stats are one-shot on demand; container lists poll at 10 s only while visible.
6. The agent is socket-activated with a 120 s idle exit; `TaskRunner` threads expire after 10 s idle.
7. No QtWebEngine is loaded; application UIs open in the existing browser.
8. All histories have hard row limits; logs shown in the UI are bounded.
