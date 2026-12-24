# Nexus Tasks

Nexus Tasks (`nexus-tasks`, package `nexus-tasks`) shows what is running and what it uses, and
ends what isn't responding. **Ctrl+Shift+Esc** opens it in Plasma (the desktop entry's
`X-KDE-Shortcuts`); pressing it again brings the open window forward.

## Pages

| Page | What it shows | Actions |
|------|---------------|---------|
| Processes | Apps, background processes and system processes, with CPU, memory (private) and disk use. The headings show totals. Busy cells are tinted. Apps with several processes expand | End task, End process tree, Priority, Open file location, Run new task |
| Performance | 60-second graphs for the CPU (overall or each logical processor), memory, each disk (active time), each network adapter (receive, and send dashed) and each GPU, with figures under each | — |
| App history | CPU time and disk traffic per app since the date shown, counted while Nexus Tasks is open | Delete usage history |
| Startup apps | Programs that start when you sign in (XDG autostart), yours and everyone's | On/off switch, Remove (your own entries) |
| Users | People with processes or a sign-in session, with what their processes use | Sign out |
| Services | systemd services, the system's or your own (**Mine**), with PID, status and startup type | Start, Stop, Restart, Start automatically |

Keyboard: Ctrl+1 … Ctrl+6 switch pages · Ctrl+F search · Del end task · Enter expand ·
Ctrl+R run new task · F5 refresh. **Update speed** (bottom left): High 0.5 s, Normal 1 s,
Low 4 s, or Paused.

## How processes are grouped

An app is whatever the desktop started from a `.desktop` file. systemd gives each one its own
unit (`app-[<launcher>-]<desktop id>[@<random>].service` or `…-<random>.scope`), so the
process's cgroup names the app, its name and its icon. Where that's missing (an app started from
a terminal) the command is matched against the desktop entries' `Exec`, and an interpreter's
script counts (`python3 /usr/bin/nexus-files` is Files). Child processes join their parent's
app, as a terminal's shell shows under the terminal.

Everything else you run is a background process, grouped by its systemd unit where it has one.
Other users' processes and system services are system processes. Kernel threads are left out.

## Privileges

Nexus Tasks runs as you. Nothing in it is privileged; what needs an administrator goes through
polkit, which asks for a password:

| Action | How |
|--------|-----|
| End your own process, lower its priority | Directly (`kill`, `setpriority`) |
| End another user's or a system process, raise priority | `pkexec /usr/bin/kill -s TERM -- <pids>` or `pkexec /usr/bin/renice -n <n> -p <pid>`: fixed programs, numeric arguments only |
| Start, stop, restart, enable or disable a system service | systemd's D-Bus API (`busctl call … StartUnit`, `EnableUnitFiles` + `Reload`) with interactive authorization allowed; systemd asks polkit |
| Your own services (**Mine**) | The same calls on your user manager (`--user`); no password |
| Sign out another session | logind's `TerminateSession`; logind asks polkit |
| Turn a startup app off | Writes your own copy in `~/.config/autostart` with `Hidden=true`; system files are never changed |

Every process action names the process by PID **and** start time, so a PID that was reused
since the list was drawn is never touched. Ending a process sends TERM, then KILL after three
seconds to anything still running. Ending a system process or a whole process tree asks first.

## Data

| What | Source |
|------|--------|
| Processes, CPU, memory, disk, threads | psutil (`/proc`). Disk rates only for your own processes (the kernel hides others') |
| CPU, memory, disks, network | psutil and sysfs (`/sys/block`, `/sys/class/net`) |
| GPU | AMD: `gpu_busy_percent`, VRAM and temperature in sysfs. NVIDIA: `nvidia-smi`. Others (Intel): name only, because reading their load needs root |
| Services, sessions | systemd and logind over D-Bus (`busctl --json`) |
| App history | `~/.local/share/nexus-tasks/app-history.json` (0600): totals per app only, no command lines |

## Tests

`desktop-apps/nexus-tasks/tests/test_tasks.py` covers:
- App ids from systemd unit names (KDE, GNOME, Flatpak, escaped).
- Grouping: Exec matching, children joining their app, other users' processes, sorting and search.
- Real sampling, with a running program recognised as its desktop app.
- sysfs disks, GPUs and network adapters.
- Startup toggles that never touch system files.
- Services and sessions through a fake `busctl`, including a polkit refusal and rejected names.
- Process actions: start-time check, PID 1 and Tasks itself refused, other users' processes and
  priority through a fake `pkexec`.
- App history, and the list model updating in place.
- The backend end to end (ending an app), and every page in the window with no QML warnings.

CI also installs the package on Ubuntu 26.04 and opens the window.
