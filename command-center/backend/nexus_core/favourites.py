"""Favourites for the Command Center navigation.

A favourite is a page (module id) or a Nexus Application (registry id), pinned whether or not the
tool is installed or enabled. Stored as an ordered list of "kind:id" strings under the setting
``ui.favourites``.
"""

from __future__ import annotations

import re
from typing import Any

KEY = "ui.favourites"
KINDS = ("page", "app")
LIMIT = 40
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")


def _entry(kind: str, ident: str) -> str:
    if kind not in KINDS:
        raise ValueError(f"unknown favourite kind {kind!r}")
    if not _ID.match(ident or ""):
        raise ValueError(f"invalid id {ident!r}")
    return f"{kind}:{ident}"


def load(store: Any) -> list[tuple[str, str]]:
    """Pinned entries in order; malformed or repeated values are dropped."""
    raw = store.get_setting(KEY, [])
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for value in raw if isinstance(raw, list) else []:
        if not isinstance(value, str) or ":" not in value:
            continue
        kind, ident = value.split(":", 1)
        try:
            entry = _entry(kind, ident)
        except ValueError:
            continue
        if entry not in seen:
            seen.add(entry)
            out.append((kind, ident))
    return out[:LIMIT]


def _save(store: Any, entries: list[tuple[str, str]]) -> None:
    store.set_setting(KEY, [f"{k}:{i}" for k, i in entries[:LIMIT]])


def is_pinned(store: Any, kind: str, ident: str) -> bool:
    return (kind, ident) in load(store)


def set_pinned(store: Any, kind: str, ident: str, pinned: bool) -> bool:
    """Pin or unpin; returns the new state. Pinning appends at the end."""
    _entry(kind, ident)
    entries = [e for e in load(store) if e != (kind, ident)]
    if pinned:
        if len(entries) >= LIMIT:
            raise ValueError(f"at most {LIMIT} favourites")
        entries.append((kind, ident))
    _save(store, entries)
    return pinned


def move(store: Any, kind: str, ident: str, index: int) -> None:
    """Move a pinned entry to *index* (clamped)."""
    entries = load(store)
    if (kind, ident) not in entries:
        return
    entries.remove((kind, ident))
    entries.insert(max(0, min(int(index), len(entries))), (kind, ident))
    _save(store, entries)
