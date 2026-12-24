#!/usr/bin/env python3
"""A stand-in for ``busctl --json=short`` with a few services and sessions (tests and screenshots).

Calls that change something are appended to $FAKE_BUSCTL_LOG. Units named in $FAKE_BUSCTL_DENY
answer like polkit refusing.
"""

import json
import os
import sys

UNITS = [
    ["cups.service", "CUPS Scheduler", "loaded", "active", "running", "", "/u/cups", 0, "", "/"],
    ["ssh.service", "OpenBSD Secure Shell server", "loaded", "inactive", "dead", "", "/u/ssh", 0, "", "/"],
    ["NetworkManager.service", "Network Manager", "loaded", "active", "running", "", "/u/nm", 0, "", "/"],
    ["bluetooth.service", "Bluetooth service", "loaded", "failed", "failed", "", "/u/bt", 0, "", "/"],
    ["gone.service", "gone.service", "not-found", "inactive", "dead", "", "/u/gone", 0, "", "/"],
]
FILES = [
    ["/usr/lib/systemd/system/cups.service", "enabled"],
    ["/usr/lib/systemd/system/ssh.service", "disabled"],
    ["/usr/lib/systemd/system/NetworkManager.service", "enabled"],
    ["/usr/lib/systemd/system/bluetooth.service", "enabled"],
    ["/usr/lib/systemd/system/apport.service", "masked"],
    ["/usr/lib/systemd/system/getty@.service", "enabled"],
]
SESSIONS = [
    ["2", 1000, "test-alex", "seat0", "/org/freedesktop/login1/session/_32"],
    ["5", 1001, "test-sam", "", "/org/freedesktop/login1/session/_35"],
    ["c1", 102, "sddm", "seat0", "/org/freedesktop/login1/session/c1"],
]
PROPS = {
    "_32": ["active", "wayland", "user", False, "", 1766570000000000],
    "_35": ["online", "tty", "user", True, "192.0.2.7", 1766580000000000],
    "c1": ["online", "wayland", "greeter", False, "", 1766560000000000],
}


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = [a for a in sys.argv[1:] if a.startswith("--")]
    if (
        os.environ.get("FAKE_BUSCTL_LOG")
        and args
        and (args[0] != "call" or args[4] not in ("ListUnitsByPatterns", "ListUnitFilesByPatterns", "ListSessions"))
        and args[0] != "get-property"
    ):
        with open(os.environ["FAKE_BUSCTL_LOG"], "a") as f:
            f.write(" ".join(flags + args) + "\n")
    if args[0] == "get-property":
        key = args[2].rsplit("/", 1)[-1]
        types = ["s", "s", "s", "b", "s", "t"]
        for t, v in zip(types, PROPS[key], strict=True):
            print(json.dumps({"type": t, "data": v}))
        return 0
    method = args[4]
    if method == "ListUnitsByPatterns":
        print(json.dumps({"type": "a(ssssssouso)", "data": [UNITS]}))
    elif method == "ListUnitFilesByPatterns":
        print(json.dumps({"type": "a(ss)", "data": [FILES]}))
    elif method == "ListSessions":
        print(json.dumps({"type": "a(susso)", "data": [SESSIONS]}))
    else:
        target = args[6] if len(args) > 6 else ""
        if target and target in os.environ.get("FAKE_BUSCTL_DENY", "").split(","):
            print("Call failed: Interactive authentication required.", file=sys.stderr)
            return 1
        print(json.dumps({"type": "o", "data": ["/org/freedesktop/systemd1/job/1"]}))
    return 0


sys.exit(main())
