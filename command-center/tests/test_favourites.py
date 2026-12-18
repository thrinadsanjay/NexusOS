"""Favourites: pinned pages and Nexus Applications in the navigation."""

from __future__ import annotations

import pytest
from nexus_core import favourites


class FakeStore:
    def __init__(self, value=None):
        self.values = {} if value is None else {favourites.KEY: value}

    def get_setting(self, key, default=None):
        return self.values.get(key, default)

    def set_setting(self, key, value):
        self.values[key] = value


def test_pin_unpin_keeps_order():
    store = FakeStore()
    favourites.set_pinned(store, "page", "containers", True)
    favourites.set_pinned(store, "app", "ansible-ui", True)
    favourites.set_pinned(store, "page", "ai", True)
    assert favourites.load(store) == [("page", "containers"), ("app", "ansible-ui"), ("page", "ai")]
    assert favourites.is_pinned(store, "app", "ansible-ui")
    favourites.set_pinned(store, "page", "containers", True)  # pinning twice does not duplicate
    assert favourites.load(store)[-1] == ("page", "containers") and len(favourites.load(store)) == 3
    favourites.set_pinned(store, "app", "ansible-ui", False)
    assert store.values[favourites.KEY] == ["page:ai", "page:containers"]


def test_move_clamps_index():
    store = FakeStore(["page:a", "page:b", "page:c"])
    favourites.move(store, "page", "c", 0)
    assert [i for _, i in favourites.load(store)] == ["c", "a", "b"]
    favourites.move(store, "page", "c", 99)
    assert [i for _, i in favourites.load(store)] == ["a", "b", "c"]
    favourites.move(store, "page", "missing", 0)  # no-op
    assert len(favourites.load(store)) == 3


def test_malformed_values_are_dropped():
    store = FakeStore(["page:ok", "page:ok", "bad", 3, "app:../etc", "tool:x", "app:Upper", "app:fine-1"])
    assert favourites.load(store) == [("page", "ok"), ("app", "fine-1")]
    assert favourites.load(FakeStore("not a list")) == []


def test_invalid_input_rejected_and_limit():
    store = FakeStore()
    with pytest.raises(ValueError):
        favourites.set_pinned(store, "page", "../x", True)
    with pytest.raises(ValueError):
        favourites.set_pinned(store, "shell", "x", True)
    for n in range(favourites.LIMIT):
        favourites.set_pinned(store, "page", f"p{n}", True)
    with pytest.raises(ValueError):
        favourites.set_pinned(store, "page", "one-more", True)
    favourites.set_pinned(store, "page", "p0", False)  # unpinning always works
    assert len(favourites.load(store)) == favourites.LIMIT - 1
