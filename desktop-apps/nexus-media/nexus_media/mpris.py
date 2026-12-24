"""MPRIS 2 on the session bus, so Plasma's media controls, the lock screen and keyboard media
keys drive Nexus Media (org.mpris.MediaPlayer2.nexusmedia). Uses Qt D-Bus: no extra
dependency; silently does nothing without a session bus."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import ClassInfo, Property, QObject, Signal, Slot
from PySide6.QtDBus import QDBusAbstractAdaptor, QDBusConnection, QDBusMessage, QDBusObjectPath

SERVICE = "org.mpris.MediaPlayer2.nexusmedia"
PATH = "/org/mpris/MediaPlayer2"
ROOT_IFACE = "org.mpris.MediaPlayer2"
PLAYER_IFACE = "org.mpris.MediaPlayer2.Player"
NO_TRACK = "/org/mpris/MediaPlayer2/TrackList/NoTrack"


@ClassInfo({"D-Bus Interface": ROOT_IFACE})
class RootAdaptor(QDBusAbstractAdaptor):
    def __init__(self, parent: QObject, window_raise) -> None:
        super().__init__(parent)
        self._raise = window_raise

    @Slot()
    def Raise(self) -> None:
        self._raise()

    @Slot()
    def Quit(self) -> None:
        from PySide6.QtGui import QGuiApplication

        QGuiApplication.quit()

    CanQuit = Property(bool, lambda s: True)
    CanRaise = Property(bool, lambda s: True)
    HasTrackList = Property(bool, lambda s: False)
    Identity = Property(str, lambda s: "Nexus Media")
    DesktopEntry = Property(str, lambda s: "org.nexusos.Media")
    SupportedUriSchemes = Property("QStringList", lambda s: ["file", "http", "https", "rtsp", "rtmp"])
    SupportedMimeTypes = Property(
        "QStringList", lambda s: ["video/mp4", "video/x-matroska", "audio/mpeg", "audio/flac"]
    )


@ClassInfo({"D-Bus Interface": PLAYER_IFACE})
class PlayerAdaptor(QDBusAbstractAdaptor):
    Seeked = Signal("qlonglong")

    def __init__(self, parent: QObject, player) -> None:
        super().__init__(parent)
        self.p = player

    @Slot()
    def Next(self) -> None:
        self.p.next()

    @Slot()
    def Previous(self) -> None:
        self.p.previous()

    @Slot()
    def Pause(self) -> None:
        if not self.p.paused:
            self.p.togglePause()

    @Slot()
    def Play(self) -> None:
        if self.p.paused or self.p.idle:
            self.p.togglePause()

    @Slot()
    def PlayPause(self) -> None:
        self.p.togglePause()

    @Slot()
    def Stop(self) -> None:
        self.p.stop()

    @Slot("qlonglong")
    def Seek(self, offset_us: int) -> None:
        self.p.seekRelative(offset_us / 1e6)

    @Slot(QDBusObjectPath, "qlonglong")
    def SetPosition(self, _track: QDBusObjectPath, position_us: int) -> None:
        self.p.seek(position_us / 1e6)

    @Slot(str)
    def OpenUri(self, uri: str) -> None:
        self.p.open(uri)

    def _status(self) -> str:
        return "Stopped" if self.p.idle else ("Paused" if self.p.paused else "Playing")

    PlaybackStatus = Property(str, _status)
    LoopStatus = Property(str, lambda s: {"off": "None", "all": "Playlist", "one": "Track"}[s.p.repeat])
    Rate = Property(float, lambda s: s.p.speed)
    Shuffle = Property(bool, lambda s: s.p.shuffle)
    Metadata = Property("QVariantMap", lambda s: metadata(s.p))
    Volume = Property(float, lambda s: s.p.volume / 100.0)
    Position = Property("qlonglong", lambda s: int(s.p.position * 1e6))
    MinimumRate = Property(float, lambda s: 0.25)
    MaximumRate = Property(float, lambda s: 4.0)
    CanGoNext = Property(bool, lambda s: len(s.p.queue) > 1)
    CanGoPrevious = Property(bool, lambda s: bool(s.p.queue))
    CanPlay = Property(bool, lambda s: bool(s.p.queue))
    CanPause = Property(bool, lambda s: True)
    CanSeek = Property(bool, lambda s: s.p.duration > 0)
    CanControl = Property(bool, lambda s: True)


def metadata(player: Any) -> dict[str, Any]:
    if not player.path:
        return {"mpris:trackid": QDBusObjectPath(NO_TRACK)}
    md: dict[str, Any] = {
        "mpris:trackid": QDBusObjectPath(f"/org/nexusos/media/track/{max(player.queueIndex, 0)}"),
        "xesam:title": player.title,
        "xesam:url": player.path if "://" in player.path else "file://" + player.path,
    }
    if player.duration:
        md["mpris:length"] = int(player.duration * 1e6)
    if player.artist:
        md["xesam:artist"] = [player.artist]
    if player.album:
        md["xesam:album"] = player.album
    if player.cover:
        md["mpris:artUrl"] = "file://" + player.cover
    return md


class Mpris(QObject):
    """Owns the exported object; re-announces changed properties to listeners."""

    def __init__(self, player, window_raise) -> None:
        super().__init__()
        self.p = player
        self.bus = QDBusConnection.sessionBus()
        self.ok = False
        if not self.bus.isConnected():
            return
        self.root = RootAdaptor(self, window_raise)
        self.adaptor = PlayerAdaptor(self, player)
        if not self.bus.registerObject(PATH, self, QDBusConnection.ExportAdaptors):
            return
        self.ok = self.bus.registerService(SERVICE)
        player.playStateChanged.connect(lambda: self._changed("PlaybackStatus"))
        player.mediaChanged.connect(lambda: self._changed("Metadata", "CanSeek"))
        player.previewChanged.connect(lambda: self._changed("Metadata"))
        player.volumeChanged.connect(lambda: self._changed("Volume"))
        player.changed.connect(lambda: self._changed("LoopStatus", "Shuffle", "Rate", "CanGoNext", "CanGoPrevious"))

    def _changed(self, *names: str) -> None:
        values = {n: getattr(self.adaptor, n) for n in names}
        msg = QDBusMessage.createSignal(PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged")
        msg.setArguments([PLAYER_IFACE, values, []])
        self.bus.send(msg)

    def seeked(self, position: float) -> None:
        if self.ok:
            self.adaptor.Seeked.emit(int(position * 1e6))

    def close(self) -> None:
        if self.ok:
            self.bus.unregisterService(SERVICE)
            self.bus.unregisterObject(PATH)
