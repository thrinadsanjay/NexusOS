"""This computer's private IPv4 addresses, offered to a phone during pairing."""

from __future__ import annotations

import ipaddress
import json
import subprocess


def private_addresses() -> list[str]:
    try:
        out = subprocess.run(
            ["/usr/sbin/ip", "-j", "-4", "addr", "show", "scope", "global"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        ).stdout
        data = json.loads(out or "[]")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []
    found = []
    for link in data:
        if link.get("ifname", "").startswith(("docker", "br-", "veth", "virbr")):
            continue
        for info in link.get("addr_info", []):
            try:
                addr = ipaddress.ip_address(info.get("local", ""))
            except ValueError:
                continue
            if addr.is_private and not addr.is_loopback and not addr.is_link_local:
                found.append(str(addr))
    return found
