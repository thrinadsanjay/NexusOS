"""Filesystem locations. ``NEXUS_AUTH_ROOT`` relocates everything (tests, development)."""

from __future__ import annotations

import os
from pathlib import Path


def _root() -> Path:
    return Path(os.environ.get("NEXUS_AUTH_ROOT", "/"))


def state_dir() -> Path:
    """Root-only (0700) store: policies, devices, sealed face templates, master key."""
    return _root() / "var/lib/nexus-auth"


def run_dir() -> Path:
    return _root() / "run/nexus-auth"


def socket_path() -> Path:
    return Path(os.environ.get("NEXUS_AUTHD_SOCKET", str(run_dir() / "authd.sock")))


def audit_path() -> Path:
    return _root() / "var/log/nexus-auth/audit.jsonl"


def pam_dir() -> Path:
    return _root() / "etc/pam.d"


def phone_key_dir() -> Path:
    """State of the Phone Key TLS service (its certificate and key), owned by the nexus-auth user."""
    return _root() / "var/lib/nexus-phone-key"
