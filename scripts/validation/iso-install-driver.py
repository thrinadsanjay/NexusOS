#!/usr/bin/env python3
"""Install NexusOS from the ISO in a VM by using the installer like a person does.

Used by iso-install-test.sh inside its container (never on a host disk). Talks to QEMU's QMP
socket only: screenshots (screendump), an absolute-pointer tablet and the keyboard. Text on the
screen is located with tesseract OCR, so the test clicks "Next" or "Automatic installation" wherever the
installer draws them. Every step saves a screenshot to OUT/NN-name.png.

    iso-install-driver.py QMP_SOCKET OUT_DIR SCENARIO

Scenarios (NexusOS storage step): auto-lvm (automatic, LVM: the default), erase (automatic,
standard partitions), custom (custom partitioning, adds /var/lib/docker).
Phase "install" drives the live session and the installer; phase "firstboot" checks that the
installed system reaches its login screen.
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageOps

QMP, OUT, SCENARIO = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
PHASE = sys.argv[4] if len(sys.argv) > 4 else "install"
LUKS_PASSPHRASE = "Nexus-Disk-Test-2026"  # noqa: S105 - throwaway test VM disk, not a real credential
USER_FULL, USER_LOGIN, HOST, PASSWORD = "Nexus Tester", "tester", "nexus-test", "Nexus-Test-Only-2026"  # test VM only
step = 0


# ---------------------------------------------------------------------------- QMP
class Qmp:
    def __init__(self, path: str) -> None:
        for _ in range(300):
            try:
                self.s = socket.socket(socket.AF_UNIX)
                self.s.connect(path)
                break
            except OSError:
                time.sleep(1)
        self.f = self.s.makefile("rw")
        self.f.readline()
        self.cmd("qmp_capabilities")

    def cmd(self, name: str, **args) -> dict:
        self.f.write(json.dumps({"execute": name, "arguments": args} if args else {"execute": name}) + "\n")
        self.f.flush()
        while True:
            reply = json.loads(self.f.readline())
            if "return" in reply or "error" in reply:
                return reply


qmp = Qmp(QMP)


def screenshot(name: str | None = None) -> Image.Image:
    global step
    qmp.cmd("screendump", filename="/tmp/screen.ppm")
    img = Image.open("/tmp/screen.ppm").convert("RGB")
    if name:
        step += 1
        img.save(OUT / f"{SCENARIO}-{PHASE}-{step:02d}-{name}.png")
    return img


def move_click(x: int, y: int, img: Image.Image, double: bool = False) -> None:
    sx, sy = int(x * 32767 / img.width), int(y * 32767 / img.height)
    qmp.cmd(
        "input-send-event",
        events=[
            {"type": "abs", "data": {"axis": "x", "value": sx}},
            {"type": "abs", "data": {"axis": "y", "value": sy}},
        ],
    )
    for _ in range(2 if double else 1):
        qmp.cmd("input-send-event", events=[{"type": "btn", "data": {"down": True, "button": "left"}}])
        time.sleep(0.08)
        qmp.cmd("input-send-event", events=[{"type": "btn", "data": {"down": False, "button": "left"}}])
        time.sleep(0.12)
    # park the pointer on empty space so it never covers the next label OCR has to read
    qmp.cmd(
        "input-send-event",
        events=[
            {"type": "abs", "data": {"axis": "x", "value": 16000}},
            {"type": "abs", "data": {"axis": "y", "value": 32600}},
        ],
    )
    time.sleep(1.5)


def scroll_down(x: int, y: int, img: Image.Image, notches: int = 5) -> None:
    """Turn the mouse wheel over (x, y), for pages taller than the window."""
    sx, sy = int(x * 32767 / img.width), int(y * 32767 / img.height)
    qmp.cmd(
        "input-send-event",
        events=[
            {"type": "abs", "data": {"axis": "x", "value": sx}},
            {"type": "abs", "data": {"axis": "y", "value": sy}},
        ],
    )
    for _ in range(notches):
        for down in (True, False):
            qmp.cmd("input-send-event", events=[{"type": "btn", "data": {"down": down, "button": "wheel-down"}}])
        time.sleep(0.2)
    time.sleep(1)


KEYS = {
    " ": "spc",
    "-": "minus",
    ".": "dot",
    "\n": "ret",
    "\t": "tab",
    "/": "slash",
    "=": "equal",
    ";": "semicolon",
    ",": "comma",
    "'": "apostrophe",
}
SHIFTED = {
    "_": "minus",
    ":": "semicolon",
    "?": "slash",
    "!": "1",
    "@": "2",
    "#": "3",
    "$": "4",
    "&": "7",
    "*": "8",
    "(": "9",
    ")": "0",
    "|": "backslash",
    ">": "dot",
    "<": "comma",
    "+": "equal",
}


def key(*names: str) -> None:
    # held a little longer and spaced out: a busy emulated guest drops short key presses
    qmp.cmd("send-key", keys=[{"type": "qcode", "data": n} for n in names], **{"hold-time": 150})
    time.sleep(0.4)


def type_text(text: str) -> None:
    for ch in text:
        if ch.isupper():
            key("shift", ch.lower())
        elif ch.isalnum():
            key(ch)
        elif ch in SHIFTED:
            key("shift", SHIFTED[ch])
        else:
            key(KEYS[ch])


# ---------------------------------------------------------------------------- OCR
@dataclass
class Word:
    text: str
    x: int
    y: int
    w: int
    h: int
    line: tuple


def darkest_channel(img: Image.Image) -> Image.Image:
    """Coloured text (teal status lines, text on coloured tiles) turns dark on light: tesseract
    skips it in the colour image."""
    r, g, b = img.convert("RGB").split()
    return ImageChops.darker(ImageChops.darker(r, g), b).convert("RGB")


def ocr(img: Image.Image) -> list[Word]:
    big = img.resize((img.width * 2, img.height * 2))  # small UI text reads better enlarged
    big.save("/tmp/ocr.png")
    tsv = subprocess.run(
        ["tesseract", "/tmp/ocr.png", "-", "--psm", "11", "tsv"], capture_output=True, text=True
    ).stdout
    words = []
    for row in tsv.splitlines()[1:]:
        f = row.split("\t")
        if len(f) == 12 and f[11].strip() and float(f[10]) > 30:
            words.append(
                Word(f[11].strip(), int(f[6]) // 2, int(f[7]) // 2, int(f[8]) // 2, int(f[9]) // 2, (f[2], f[3], f[4]))
            )
    return words


def lines_by_position(words: list[Word]) -> list[Word]:
    """Group words into visual lines (similar vertical centre, small horizontal gaps) and return
    them line by line, left to right; each word's .line becomes its visual line number."""
    rows: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (w.y + w.h / 2, w.x)):
        cy = w.y + w.h / 2
        for row in rows:
            ref = row[-1]
            if abs((ref.y + ref.h / 2) - cy) <= max(ref.h, w.h) * 0.6:
                row.append(w)
                break
        else:
            rows.append([w])
    out = []
    for n, row in enumerate(rows):
        row.sort(key=lambda w: w.x)
        segment = 0
        for i, w in enumerate(row):
            if i and w.x - (row[i - 1].x + row[i - 1].w) > max(w.h, row[i - 1].h) * 2.5:
                segment += 1  # a wide gap starts a separate phrase on the same line
            w.line = (n, segment)
            out.append(w)
    return out


BUTTONS = {"next", "install", "done", "install now", "create layout"}


def find(img: Image.Image, phrase: str) -> tuple[int, int] | None:
    """Centre of *phrase* (case-insensitive, whole words in order). Button labels resolve to the
    lowest match on screen, so "Install" means the button, not the sidebar entry."""
    want = [w.lower().strip(".:?") for w in phrase.split()]
    # second pass for coloured text, third for light text on the dark NexusOS pages
    for source in (img, darkest_channel(img), ImageOps.invert(img.convert("RGB"))):
        found = _find_in(lines_by_position(ocr(source)), want, phrase)
        if found:
            return found
    return None


def _find_in(words: list[Word], want: list[str], phrase: str) -> tuple[int, int] | None:
    matches = []
    for i in range(len(words)):
        seq = words[i : i + len(want)]
        if len({s.line for s in seq}) > 1:
            continue
        if len(seq) == len(want) and all(
            s.text.lower().strip(".:?&").startswith(t) for s, t in zip(seq, want, strict=True)
        ):
            x0, y0 = min(s.x for s in seq), min(s.y for s in seq)
            x1, y1 = max(s.x + s.w for s in seq), max(s.y + s.h for s in seq)
            matches.append(((x0 + x1) // 2, (y0 + y1) // 2, x0))
    if not matches:
        return None
    best = max(matches, key=lambda m: m[1]) if phrase.lower() in BUTTONS else matches[0]
    find.left = best[2]  # left edge of the last match (radio buttons sit left of their label)
    return best[0], best[1]


class InstallFailed(Exception):
    pass


def wake_screen() -> None:
    """Nudge the pointer: an idle login screen or desktop turns the display off."""
    for x in (16100, 16000):
        qmp.cmd("input-send-event", events=[{"type": "abs", "data": {"axis": "x", "value": x}}])
        time.sleep(0.2)


def dump_journal() -> None:
    """Diagnostics: log in on a text console and copy this boot's journal to the serial log."""
    key("ctrl", "alt", "f3")
    time.sleep(15)
    type_text(USER_LOGIN + "\n")
    time.sleep(8)
    type_text(PASSWORD + "\n")
    time.sleep(20)
    type_text("sudo sh -c '(findmnt; journalctl -b --no-pager | tail -n 2000) > /dev/ttyS0'\n")
    time.sleep(8)
    type_text(PASSWORD + "\n")
    time.sleep(90)
    screenshot("journal-dump")
    print("      journal of the installed system copied to the firstboot serial log", flush=True)


def boot_report() -> None:
    """Log in on a text console and copy ``nexus system boot-report --json`` to the serial log.

    Checks that the boot did not stall waiting for a device (a stale resume device costs
    ~30 s on every boot) and prints where the boot spent its time. Durations under software
    emulation are far longer than on real hardware, so they are reported, not judged.
    """
    serial = OUT / f"{SCENARIO}-{PHASE}-serial.log"
    key("ctrl", "alt", "f3")
    time.sleep(15)
    type_text(USER_LOGIN + "\n")
    time.sleep(8)
    type_text(PASSWORD + "\n")
    time.sleep(20)
    type_text(
        "sudo sh -c '(echo NEXUS-BOOT-BEGIN; nexus system boot-report --json; echo NEXUS-BOOT-END) > /dev/ttyS0'\n"
    )
    time.sleep(8)
    type_text(PASSWORD + "\n")
    report = None
    end = time.time() + 300
    while time.time() < end and report is None:
        time.sleep(10)
        text = serial.read_text(errors="replace") if serial.exists() else ""
        if "NEXUS-BOOT-END" in text:
            body = text.rsplit("NEXUS-BOOT-BEGIN", 1)[-1].split("NEXUS-BOOT-END", 1)[0]
            try:
                report = json.loads(body.strip())
            except ValueError as exc:
                check(False, f"{SCENARIO}: boot report is not JSON ({exc})")
                return
    screenshot("boot-report")
    key("ctrl", "alt", "f1")  # back to the graphical session
    if not check(report is not None, f"{SCENARIO}: nexus system boot-report runs on the installed system"):
        return
    phases = ", ".join(
        f"{name} {report[k]:.0f} s"
        for name, k in (
            ("kernel", "kernel_seconds"),
            ("initramfs", "initrd_seconds"),
            ("userspace", "userspace_seconds"),
            ("total", "total_seconds"),
        )
        if report.get(k) is not None
    )
    print(f"      boot (software emulation): {phases or 'not finished'}", flush=True)
    for entry in report.get("blame", [])[:5]:
        print(f"        {entry['seconds']:7.1f} s  {entry['unit']}", flush=True)
    check(
        not report.get("kernel_waits"),
        f"{SCENARIO}: the boot does not stall waiting for a device "
        f"({'; '.join(report.get('kernel_waits', [])) or 'none'})",
    )
    resume = [f for f in report.get("findings", []) if f["name"] == "Resume device"]
    check(
        not resume or resume[0]["status"] == "ok",
        f"{SCENARIO}: hibernation resume setting is valid ({resume[0]['detail'] if resume else 'not set'})",
    )


def wait_for(phrase: str, timeout: float, name: str, fail: str | None = None) -> tuple[int, int]:
    end = time.time() + timeout
    # Always one more look after the deadline: under software emulation a single round of OCR
    # (three passes per alternative) can take longer than the whole timeout, and a window that
    # appeared during that round was otherwise never seen (live-apps: Konsole was on screen).
    while True:
        last_look = time.time() >= end
        if PHASE == "firstboot":
            wake_screen()
        img = screenshot()
        if "|" in phrase:  # alternatives: the first one found on the screen
            for alternative in phrase.split("|"):
                pos = find(img, alternative)
                if pos:
                    screenshot(name)
                    print(f"      saw '{alternative}'", flush=True)
                    return pos
        else:
            if fail and any(find(img, f) for f in fail.split("|")):
                screenshot(name + "-failed")
                words = lines_by_position(ocr(img))
                raise InstallFailed(" ".join(w.text for w in words))
            pos = find(img, phrase)
            if pos:
                screenshot(name)
                print(f"      saw '{phrase}'", flush=True)
                return pos
        if last_look:
            break
        time.sleep(max(0.0, min(10.0, end - time.time())))
    screenshot(name + "-timeout")
    raise TimeoutError(f"'{phrase}' did not appear within {timeout:.0f} s")


def click(phrase: str, timeout: float = 120, name: str | None = None, double: bool = False) -> None:
    pos = wait_for(phrase, timeout, name or phrase.lower().replace(" ", "-")[:24])
    move_click(*pos, screenshot(), double=double)


def choose(label: str, timeout: float = 120, name: str | None = None) -> None:
    """Select a radio choice: its round button sits left of the label's icon, on the same row."""
    _, y = wait_for(label, timeout, name or label.lower().replace(" ", "-")[:24])
    img = screenshot()
    move_click(max(5, find.left - 80), y + 8, img)


def fill_field(img: Image.Image, label: str, value: str, dx: int = 0) -> None:
    """Click the text field under *label* (dx: a field further right on that row), replace its text."""
    pos = find(img, label)
    if not pos:
        raise TimeoutError(f"field label '{label}' not found")
    move_click(find.left + 60 + dx, pos[1] + 32, img)
    key("ctrl", "a")
    type_text(value)
    time.sleep(1)


USER_PAGE_PROBLEMS = ("must start", "too short", "do not match", "not allowed", "already")


def fill_users() -> None:
    """Fill the Users page field by field (clicking each field: under load, Tab moved focus late
    and text landed in the wrong field), and retry while the page reports a problem."""
    for attempt in range(3):
        img = screenshot()
        if not find(img, "Choose a password") and find(img, "OK"):
            screenshot(f"users-notice-{attempt + 1}")  # an information box covers the page
            click("OK", timeout=30, name=f"users-notice-ok-{attempt + 1}")
            img = screenshot()
        fill_field(img, "What is your name", USER_FULL)
        fill_field(img, "What name do you want", USER_LOGIN)
        fill_field(img, "name of this computer", HOST)
        fill_field(img, "Choose a password", PASSWORD)
        fill_field(img, "Choose a password", PASSWORD, dx=206)  # "Repeat Password", same row
        time.sleep(3)
        img = screenshot(f"users-filled-{attempt + 1}")
        text = " ".join(w.text for w in ocr(img)).lower()
        if not any(problem in text for problem in USER_PAGE_PROBLEMS):
            return
        print(f"      users page still reports a problem (attempt {attempt + 1}), filling again", flush=True)
    raise TimeoutError("the users page did not accept the test account")


fails = 0


def check(ok: bool, message: str) -> bool:
    global fails
    print(("PASS  " if ok else "FAIL  ") + message, flush=True)
    fails += 0 if ok else 1
    return ok


# ---------------------------------------------------------------------------- scenarios
def live_apps() -> None:
    """With the installer open, Terminal and Files start from the launcher rail (to read logs)."""
    for title, phrase in (("Terminal", "Konsole|nexus-live@"), ("Files", "Places|Dolphin|Desktop")):
        img = screenshot()
        move_click(32, 546, img)  # the launcher rail's expand arrow
        time.sleep(8)
        click(title, timeout=60, name=f"launcher-{title.lower()}")
        try:
            wait_for(phrase, 120, f"live-{title.lower()}")
            check(True, f"live-apps: {title} opens while the installer runs")
        except TimeoutError:
            screenshot(f"live-{title.lower()}-missing")
            check(False, f"live-apps: {title} did not open while the installer runs")
        key("esc")
        time.sleep(3)


def install() -> None:
    # live desktop -> installer
    click("Install", timeout=60 * 60, name="live-desktop", double=True)  # icon label (OCR reads "Install")
    # wait for text only that page shows (the sidebar always lists every step); a double-click
    # can get lost while the freshly started desktop is busy: click again while no installer
    # window has appeared
    for attempt in range(3):
        try:
            wait_for("Welcome to", 6 * 60, "welcome")
            break
        except TimeoutError:
            img = screenshot()
            if attempt == 2 or find(img, "Installer"):
                wait_for("Welcome to", 15 * 60, "welcome")
                break
            print(f"      no installer window yet, double-clicking the icon again ({attempt + 2})", flush=True)
            click("Install", timeout=60, name=f"live-desktop-retry-{attempt + 1}", double=True)
    if SCENARIO == "live-apps":
        live_apps()
        return
    # the welcome page is dark: OCR may not read the Next button beside it; Alt+N is its shortcut
    try:
        click("Next", timeout=30, name="welcome-next")
    except TimeoutError:
        print("      Next not read on the welcome page, pressing Alt+N", flush=True)
        key("alt", "n")
    wait_for("Region", 300, "location")
    click("Next", name="location-next")
    wait_for("Keyboard mode", 300, "keyboard")  # OCR often drops the "l:" of "model:"
    click("Next", name="keyboard-next")
    # NexusOS storage step: "Installation destination" (disk cards, Automatic or Custom)
    wait_for("Installation destination", 600, "destination")
    time.sleep(5)  # the engine checks the automatic plan
    img = screenshot("destination-ready")
    texts = " ".join(w.text for w in ocr(img))
    check("/dev/vda" in texts, f"{SCENARIO}: the disk is offered (and preselected)")
    if SCENARIO == "erase":  # automatic, standard partitions
        click("LVM: /boot", timeout=60, name="layout-combo")  # the Layout list shows LVM first
        click("Standard partitions", timeout=60, name="layout-standard")
        wait_for("will be deleted", 120, "erase-planned")
        img = screenshot("erase-plan")
        texts = " ".join(w.text for w in ocr(img))
        check("swap" in texts and "/boot" in texts, "erase: standard plan with /boot, swap and /")
    elif SCENARIO == "encrypted":  # automatic LVM, encrypted
        img = screenshot()
        if not find(img, "Encrypt my data"):  # below the fold on small windows
            scroll_down(720, 500, img)
        click("Encrypt my data", timeout=60, name="encrypt")
        time.sleep(3)  # the fields appear, the page scrolls to them and focuses the first
        # The installer puts the cursor in Passphrase ("passphrase" also appears in the checkbox
        # label, so that word cannot locate the field); Confirm is clicked by its label.
        type_text(LUKS_PASSPHRASE)
        time.sleep(1)
        img = screenshot()
        pos = find(img, "Confirm")
        if not pos:
            raise TimeoutError("Confirm field not found")
        move_click(pos[0] + 140, pos[1], img)  # the field right of its label
        type_text(LUKS_PASSPHRASE)
        time.sleep(1)
        wait_for("will be deleted", 120, "encrypted-planned")
        img = screenshot("encrypted-plan")
        texts = " ".join(w.text for w in ocr(img))
        check("encrypted" in texts, "encrypted: the plan says the volume group is encrypted")
    elif SCENARIO == "auto-lvm":  # the default: automatic, LVM
        wait_for("will be deleted", 120, "auto-lvm-planned")
        img = screenshot("auto-lvm-plan")
        texts = " ".join(w.text for w in ocr(img))
        # the preview rows read "... LVM volume in nexus" (the Layout list also mentions /home)
        check(texts.count("nexus") >= 2, "auto-lvm: LVM plan with the volumes in the volume group nexus")
    else:  # custom: start from the suggested layout, add a mount point
        click("Custom: choose", timeout=60, name="custom-choice")
        click("Next", name="custom-next")
        wait_for("Custom partitioning", 300, "custom-page")
        # the teal status line is not always read by OCR; its other words or the space tiles do
        wait_for("layout is valid|Nothing is written|before you click|AVAILABLE", 300, "custom-valid")
        img = screenshot()
        anchor = find(img, "Create automatically")
        tree = find(img, "Mount point")
        if not anchor or not tree:
            raise TimeoutError("custom page controls not found")
        move_click(find.left + 8, anchor[1], img)  # "+" sits at the left end of that button row
        wait_for("Desired capacity|Add mount point|Add a new mount point", 60, "add-dialog")
        key("ctrl", "a")
        type_text("/var/lib/docker")
        key("tab")
        type_text("5 GiB")
        key("ret")
        wait_for("/var/lib/docker", 120, "custom-added")
        time.sleep(5)  # the engine checks the changed plan
        wait_for("layout is valid|Nothing is written|before you click|AVAILABLE", 300, "custom-valid-again")
        img = screenshot("custom-plan")
        texts = " ".join(w.text for w in ocr(img))
        check("/var/lib/docker" in texts and "nexus" in texts, "custom: mount point added to the volume group")
    click("Next", name="partitions-next")
    # users
    wait_for("your name", 300, "users")
    fill_users()
    click("Next", name="users-next")
    wait_for("overview", 300, "summary")  # "This is an overview of what will happen ..."
    click("Install", timeout=60, name="summary-install")  # Summary's button reads "Install"
    click("Install now", timeout=120, name="confirm")
    wait_for(
        "All done", 3 * 60 * 60, "finished", fail="Installation Failed|could not be completed"
    )  # old and new dialog
    check(True, f"{SCENARIO}: installation finished")
    click("Done", name="done")


def firstboot() -> None:
    if SCENARIO == "encrypted":  # the boot splash asks for the disk passphrase first
        try:
            wait_for("unlock|passphrase|Passphrase|Please enter", 60 * 60, "boot-passphrase")
        except TimeoutError as exc:
            check(False, f"{SCENARIO}: no passphrase prompt at start ({exc})")
            return
        time.sleep(3)
        type_text(LUKS_PASSPHRASE + "\n")
        check(True, f"{SCENARIO}: the start asks for the disk passphrase")
    # The boot splash also shows "Nexus" (NexusOS): wait for the full user name, which only the
    # login screen shows (its grey "Password" placeholder is too faint for OCR).
    try:
        x, y = wait_for(USER_FULL, 60 * 60, "login-screen")
        check(True, f"{SCENARIO}: installed system boots to the login screen with the new user")
    except TimeoutError as exc:
        check(False, f"{SCENARIO}: installed system did not reach the login screen ({exc})")
        return
    time.sleep(10)  # the name appears a moment before the password field takes input
    for attempt in range(3):
        move_click(x, y + 53, screenshot())  # the password field under the name
        time.sleep(2)
        key("ctrl", "a")
        type_text(PASSWORD)
        screenshot(f"login-typed-{attempt + 1}")
        type_text("\n")
        for after in (3, 10, 30):  # what happened right after Enter (error text, session start)
            time.sleep(after - (3 if after == 10 else 10 if after == 30 else 0))
            screenshot(f"login-after-{after}s-{attempt + 1}")
        try:
            wait_for("SMART EDITION", 15 * 60, "desktop")  # wallpaper; no splash after login
            check(True, f"{SCENARIO}: login with the new user reaches the desktop")
            break
        except TimeoutError:
            wake_screen()
            time.sleep(3)
            img = screenshot(f"login-result-{attempt + 1}")
            if attempt == 2 or not find(img, USER_FULL):
                check(False, f"{SCENARIO}: desktop after login did not appear")
                return
            print(f"      still on the login screen, typing the password again ({attempt + 2})", flush=True)
    time.sleep(60)  # let the rails' sensors and the update check report real values
    img = screenshot("installed-desktop")
    if find(img, USER_FULL):  # the login screen again: the desktop session ended
        check(False, f"{SCENARIO}: the desktop session ended shortly after login (back at the login screen)")
        dump_journal()
        return
    key("meta_l", "alt", "s")  # System Status panel
    time.sleep(8)
    img = screenshot()
    if not find(img, "System Resources"):
        move_click(1246, 521, img)  # the status rail's expand arrow
        # under software emulation the panel can take longer than one look to appear
        deadline = time.time() + 60
        while True:
            time.sleep(8)
            img = screenshot()
            if find(img, "System Resources") or time.time() >= deadline:
                break
    final = screenshot("installed-status-panel")
    opened = find(img, "System Resources") is not None or find(final, "System Resources") is not None
    if not check(opened, f"{SCENARIO}: status panel opens on the installed system"):
        dump_journal()
        return
    key("esc")
    time.sleep(3)
    img = screenshot()
    move_click(32, 546, img)  # the launcher rail's expand arrow
    time.sleep(8)
    screenshot("installed-launcher")
    key("esc")
    time.sleep(3)
    # Lock screen (Meta+L): NexusOS background with the user, and unlocking returns to the desktop
    key("meta_l", "l")
    try:
        # Plasma's lock screen first shows only the clock; a click brings up the password field
        # (a modifier key alone does not)
        wait_for("AM|PM|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday", 120, "installed-lock-clock")
        check(True, f"{SCENARIO}: Meta+L shows the lock screen")
    except TimeoutError:
        check(False, f"{SCENARIO}: Meta+L shows the lock screen")
        return
    time.sleep(3)
    img = screenshot()
    move_click(img.width // 2, img.height * 2 // 3, img)
    try:
        wait_for(USER_FULL, 60, "installed-lock-screen")
    except TimeoutError:
        print("      the lock screen shows no user name; typing the password anyway", flush=True)
    time.sleep(5)
    type_text(PASSWORD + "\n")
    try:
        wait_for("SMART EDITION", 120, "installed-unlocked")
        check(True, f"{SCENARIO}: the screen locks and unlocks with the password")
    except TimeoutError:
        check(False, f"{SCENARIO}: unlocking with the password did not return to the desktop")
    boot_report()


try:
    install() if PHASE == "install" else firstboot()
except TimeoutError as exc:
    check(False, f"{SCENARIO} {PHASE}: {exc}")
except InstallFailed as exc:
    check(False, f"{SCENARIO}: the installer reported a failure; screen text: {exc}")
sys.exit(fails)
