"""Logs: NexusOS activity, the system journal, Nexus Applications, system services, Gateway."""

from __future__ import annotations

import time
from collections.abc import Callable

from nexus_center.base import ModuleController
from nexus_core import activity, logs
from PySide6.QtCore import Slot


class Controller(ModuleController):
    def __init__(self, tasks, app=None) -> None:
        super().__init__(tasks, app)
        self.set(items=[], apps=[], services=[], show_all=False, texts={}, loading="")

    @Slot()
    def refresh(self) -> None:
        """Activity and the log sources (installed applications and services are found anew)."""
        query = self._data.get("query", "")
        show_all = bool(self._data.get("show_all"))
        self.run(
            lambda: {
                "items": activity.recent(500, query),
                "apps": logs.app_sources(),
                "services": logs.service_sources(show_all),
            },
            lambda d: self.set(**d),
        )

    @Slot(str)
    def filter(self, query: str) -> None:
        self.set(query=query)
        self.run(lambda: activity.recent(500, query), lambda items: self.set(items=items))

    @Slot(bool)
    def setShowAll(self, show_all: bool) -> None:
        self.set(show_all=show_all)
        self.run(lambda: logs.service_sources(show_all), lambda s: self.set(services=s))

    def _load(self, key: str, fn: Callable[[], str]) -> None:
        """Read one log in the background without marking the page busy (live refresh)."""
        self.set(loading=key)

        def done(text: str) -> None:
            texts = dict(self._data.get("texts") or {})
            texts[key] = {"text": text, "at": time.time()}
            self.set(texts=texts, loading="")

        def failed(message: str, hint: str) -> None:
            texts = dict(self._data.get("texts") or {})
            texts[key] = {"text": message + (f"\n{hint}" if hint else ""), "at": time.time(), "error": True}
            self.set(texts=texts, loading="")

        self.tasks.submit(fn, done, failed)

    @Slot(str, int, bool)
    def loadSystem(self, level: str, lines: int, this_boot: bool) -> None:
        self._load("system", lambda: logs.journal(level if level in logs.PRIORITY else "all", lines, "", this_boot))

    @Slot(str, str, int)
    def loadApp(self, app_id: str, service: str, lines: int) -> None:
        self._load("app:" + app_id, lambda: logs.app_logs(app_id, lines, service))

    @Slot(str, int)
    def loadService(self, unit: str, lines: int) -> None:
        self._load("unit:" + unit, lambda: logs.journal("all", lines, unit, this_boot=False))

    @Slot(str, int)
    def loadGateway(self, kind: str, lines: int) -> None:
        self._load("gateway:" + kind, lambda: logs.gateway_logs(kind, lines))
