"""nexus-proximity: Bluetooth LE scanning for paired phones (BlueZ over D-Bus).

A paired phone advertises 12 bytes of service data under ``SERVICE_UUID``: an HMAC of the
current 30-second window keyed with a secret shared at pairing. The MAC address is ignored
(phones randomize it and anyone can copy it). This service only reports what it hears to
nexus-authd, which holds the secrets, matches the identifier and marks the phone "near".

Proximity never authenticates: "near" can wake the display or pick the user on the sign-in
screen, nothing else. Scanning runs only while some account has proximity turned on.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from nexus_auth.phonekey import Authd

log = logging.getLogger("nexus.proximity")
SERVICE_UUID = "6e657875-736f-5320-7068-6f6e656b6579"  # "nexusOS phonekey"
MIN_RSSI = -90
REPORT_EVERY = 5.0  # seconds between reports for the same identifier


def token_from_service_data(service_data: dict[str, Any]) -> str | None:
    """Pull our 12-byte identifier out of BlueZ's ServiceData dict (uuid -> bytes)."""
    for uuid, value in (service_data or {}).items():
        if str(uuid).lower() != SERVICE_UUID:
            continue
        data = bytes(value)
        if len(data) == 12:
            return data.hex()
    return None


class Reporter:
    """De-duplicates sightings and forwards them to authd."""

    def __init__(self, authd: Authd, clock=time.monotonic) -> None:
        self.authd = authd
        self.clock = clock
        self.last: dict[str, float] = {}

    def seen(self, service_data: dict[str, Any], rssi: int | None) -> bool:
        token = token_from_service_data(service_data)
        if token is None or rssi is None or int(rssi) < MIN_RSSI:
            return False
        now = self.clock()
        if now - self.last.get(token, -1e9) < REPORT_EVERY:
            return False
        self.last = {t: ts for t, ts in self.last.items() if now - ts < 120}
        self.last[token] = now
        try:
            self.authd.call("proximity_seen", {"token": token, "rssi": int(rssi)}, timeout=3)
        except (OSError, ValueError):
            return False
        return True

    def wanted(self) -> bool:
        try:
            reply = self.authd.call("proximity_wanted", {}, timeout=3)
        except (OSError, ValueError):
            return False
        return bool(reply.get("ok") and reply.get("result", {}).get("wanted"))


def run_bluez(reporter: Reporter) -> None:  # pragma: no cover - needs BlueZ and a radio
    import dbus
    import dbus.mainloop.glib
    from gi.repository import GLib

    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    loop = GLib.MainLoop()
    state = {"adapter": None, "scanning": False}

    def adapter():
        om = dbus.Interface(bus.get_object("org.bluez", "/"), "org.freedesktop.DBus.ObjectManager")
        for path, ifaces in om.GetManagedObjects().items():
            if "org.bluez.Adapter1" in ifaces:
                return dbus.Interface(bus.get_object("org.bluez", path), "org.bluez.Adapter1")
        return None

    def on_props(iface, changed, _invalidated, path=None):
        if iface == "org.bluez.Device1" and ("ServiceData" in changed or "RSSI" in changed):
            props = dbus.Interface(bus.get_object("org.bluez", path), "org.freedesktop.DBus.Properties")
            try:
                data = props.Get("org.bluez.Device1", "ServiceData")
                rssi = props.Get("org.bluez.Device1", "RSSI")
            except dbus.DBusException:
                return
            reporter.seen({str(k): bytes(v) for k, v in data.items()}, int(rssi))

    def on_added(path, ifaces):
        dev = ifaces.get("org.bluez.Device1")
        if dev and "ServiceData" in dev and "RSSI" in dev:
            reporter.seen({str(k): bytes(v) for k, v in dev["ServiceData"].items()}, int(dev["RSSI"]))

    bus.add_signal_receiver(on_props, dbus_interface="org.freedesktop.DBus.Properties", signal_name="PropertiesChanged",
                            arg0="org.bluez.Device1", path_keyword="path")  # fmt: skip
    bus.add_signal_receiver(
        on_added, dbus_interface="org.freedesktop.DBus.ObjectManager", signal_name="InterfacesAdded"
    )

    def tick():
        want = reporter.wanted()
        try:
            if state["adapter"] is None:
                state["adapter"] = adapter()
            a = state["adapter"]
            if a is None:
                return True
            if want and not state["scanning"]:
                a.SetDiscoveryFilter({"Transport": "le", "DuplicateData": dbus.Boolean(True),
                                      "UUIDs": dbus.Array([SERVICE_UUID], signature="s")})  # fmt: skip
                a.StartDiscovery()
                state["scanning"] = True
                log.info("scanning for paired phones")
            elif not want and state["scanning"]:
                a.StopDiscovery()
                state["scanning"] = False
                log.info("no account uses proximity; scanning stopped")
        except dbus.DBusException as exc:
            log.info("Bluetooth not ready: %s", exc.get_dbus_name())
            state["adapter"], state["scanning"] = None, False
        return True

    tick()
    GLib.timeout_add_seconds(15, tick)
    loop.run()


def main() -> int:  # pragma: no cover
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    reporter = Reporter(Authd())
    while True:
        try:
            run_bluez(reporter)
        except Exception as exc:  # a missing adapter or BlueZ restart must not kill the unit
            log.warning("Bluetooth unavailable (%s); retrying in 30 s", exc.__class__.__name__)
        threading.Event().wait(30)


if __name__ == "__main__":
    raise SystemExit(main())
