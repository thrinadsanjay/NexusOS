"""Saved passwords in KDE Wallet, through the freedesktop Secret Service API.

Passwords are never written to the browser's database or to disk by the browser: each login
is one Secret Service item (attributes: application, origin, username; secret: password) in
the user's default collection, which KDE Wallet (or GNOME Keyring) encrypts. When no Secret
Service is running, saving is unavailable and the browser says so instead of falling back.
"""

from __future__ import annotations

import csv
import io
from contextlib import closing
from typing import Any
from urllib.parse import urlsplit

APP = "nexus-browser"


def origin_of(url: str) -> str:
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return ""
    port = f":{p.port}" if p.port and p.port not in (80, 443) else ""
    return f"{p.scheme}://{p.hostname.lower()}{port}"


class Vault:
    """Thin wrapper so the rest of the browser never touches secretstorage directly."""

    def __init__(self, backend: Any = None) -> None:
        self._backend = backend  # tests pass an in-memory backend

    def _collection(self):
        import secretstorage

        bus = secretstorage.dbus_init()
        col = secretstorage.get_default_collection(bus)
        if col.is_locked():
            col.unlock()
        return bus, col

    def available(self) -> bool:
        if self._backend is not None:
            return True
        try:
            bus, _col = self._collection()
            bus.close()
            return True
        except Exception:  # secretstorage missing, no Secret Service, wallet refused
            return False

    def _items(self, attrs: dict[str, str]) -> list[tuple[dict[str, str], str]]:
        if self._backend is not None:
            return [(a, s) for a, s in self._backend if all(a.get(k) == v for k, v in attrs.items())]
        bus, col = self._collection()
        with closing(bus):
            return [(dict(i.get_attributes()), i.get_secret().decode()) for i in col.search_items(attrs)]

    def logins(self, url: str) -> list[dict[str, str]]:
        origin = origin_of(url)
        if not origin:
            return []
        return [
            {"username": a.get("username", ""), "password": s}
            for a, s in self._items({"application": APP, "origin": origin})
        ]

    def all_logins(self) -> list[dict[str, str]]:
        """Origins and usernames only: the list in Settings never shows passwords."""
        return sorted(
            (
                {"origin": a.get("origin", ""), "username": a.get("username", "")}
                for a, _s in self._items({"application": APP})
            ),
            key=lambda x: (x["origin"], x["username"]),
        )

    def count(self) -> int:
        try:
            return len(self._items({"application": APP}))
        except Exception:
            return 0

    def save(self, url: str, username: str, password: str) -> bool:
        origin = origin_of(url)
        if not origin or not password:
            return False
        attrs = {"application": APP, "origin": origin, "username": username}
        label = f"Nexus Browser: {username} at {origin.split('://', 1)[1]}"
        if self._backend is not None:
            self._backend[:] = [(a, s) for a, s in self._backend if a != attrs]
            self._backend.append((attrs, password))
            return True
        bus, col = self._collection()
        with closing(bus):
            col.create_item(label, attrs, password.encode(), replace=True)
        return True

    def remove(self, origin: str, username: str) -> None:
        attrs = {"application": APP, "origin": origin, "username": username}
        if self._backend is not None:
            self._backend[:] = [(a, s) for a, s in self._backend if a != attrs]
            return
        bus, col = self._collection()
        with closing(bus):
            for item in col.search_items(attrs):
                item.delete()

    def import_csv(self, text: str) -> int:
        """Rows with url/origin, username and password columns (Firefox and Chrome exports)."""
        reader = csv.DictReader(io.StringIO(text))
        n = 0
        for row in reader:
            row = {(k or "").strip().lower(): (v or "") for k, v in row.items()}
            url = row.get("url") or row.get("origin") or row.get("hostname") or ""
            if self.save(url, row.get("username", ""), row.get("password", "")):
                n += 1
        return n
