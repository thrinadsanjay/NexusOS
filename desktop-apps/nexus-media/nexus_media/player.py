"""The playback engine: one libmpv instance, a play queue and the state QML binds to.

libmpv reports changes on its own event thread; every observer only forwards the value
through a queued Qt signal, so all state changes and QML notifications happen on the GUI
thread. Video is drawn by ``video.MpvVideo`` through mpv's render API (``vo=libmpv``).
"""

from __future__ import annotations

import os
import random
import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from nexus_media import library as lib
from nexus_media.library import Library, fmt_time, is_url, kind_of, nice_title

SPEEDS = [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 3.0]
OBSERVED = (
    "time-pos", "duration", "pause", "volume", "mute", "speed", "track-list", "chapter-list", "chapter",
    "media-title", "path", "ab-loop-a", "ab-loop-b", "loop-file", "hwdec-current", "sub-delay", "video-params",
    "idle-active", "paused-for-cache", "demuxer-cache-time", "metadata", "audio-params",
)  # fmt: skip


def _plain(value: Any) -> Any:
    """mpv node values (bytes keys from older bindings, nested lists) as plain Python for QML."""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, dict):
        return {_plain(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def describe_tracks(raw: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    out = []
    for t in raw or []:
        kind = t.get("type")
        if kind not in {"audio", "sub", "video"}:
            continue
        if kind == "video" and t.get("albumart"):
            continue
        lang = t.get("lang") or ""
        title = t.get("title") or ""
        label = title or _language(lang) or f"Track {t.get('id')}"
        if title and lang and _language(lang).lower() not in title.lower():
            label = f"{title} ({_language(lang)})"
        detail = []
        if t.get("external"):
            detail.append(Path(str(t.get("external-filename") or "")).name or "external")
        else:
            detail.append("embedded")
        codec = (t.get("codec") or "").upper()
        if codec:
            detail.append({"SUBRIP": "SRT"}.get(codec, codec))
        if kind == "audio" and t.get("demux-channel-count"):
            detail.append(
                {1: "mono", 2: "stereo", 6: "5.1", 8: "7.1"}.get(
                    t["demux-channel-count"], f"{t['demux-channel-count']} ch"
                )
            )
        out.append(
            {
                "id": int(t.get("id", 0)),
                "type": kind,
                "label": label,
                "detail": " · ".join(detail),
                "lang": lang,
                "selected": bool(t.get("selected")),
                "default": bool(t.get("default")),
                "forced": bool(t.get("forced")),
            }
        )
    return out


_LANGS = {
    "en": "English", "eng": "English", "hi": "हिन्दी (Hindi)", "hin": "हिन्दी (Hindi)",
    "te": "తెలుగు (Telugu)", "tel": "తెలుగు (Telugu)", "ta": "தமிழ் (Tamil)", "tam": "தமிழ் (Tamil)",
    "kn": "ಕನ್ನಡ (Kannada)", "kan": "ಕನ್ನಡ (Kannada)", "ml": "മലയാളം (Malayalam)",
    "mal": "മലയാളം (Malayalam)", "bn": "বাংলা (Bengali)", "ben": "বাংলা (Bengali)", "mr": "मराठी (Marathi)",
    "mar": "मराठी (Marathi)", "fr": "Français", "fre": "Français", "fra": "Français", "de": "Deutsch",
    "ger": "Deutsch", "deu": "Deutsch", "es": "Español", "spa": "Español", "it": "Italiano",
    "ita": "Italiano", "ja": "日本語", "jpn": "日本語", "ko": "한국어", "kor": "한국어", "zh": "中文", "chi": "中文",
    "zho": "中文", "ru": "Русский", "rus": "Русский", "pt": "Português", "por": "Português", "ar": "العربية",
    "ara": "العربية",
}  # fmt: skip


def _language(code: str) -> str:
    return _LANGS.get(code.lower(), code) if code else ""


class Player(QObject):
    changed = Signal()  # coarse notify for rarely changing state (tracks, chapters, queue, settings)
    positionChanged = Signal()
    playStateChanged = Signal()
    volumeChanged = Signal()
    mediaChanged = Signal()
    previewChanged = Signal()
    message = Signal(str)  # short on-screen notice ("Screenshot saved", "Speed 1.5×")
    error = Signal(str)
    videoReadyChanged = Signal()
    _mpvChanged = Signal(str, object)
    _endFile = Signal(int, int)
    _probed = Signal(str, object)

    def __init__(self, library: Library | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.lib = library or Library()
        self._settings = self.lib.settings()
        self._state: dict[str, Any] = {name: None for name in OBSERVED}
        self._state.update(
            {"pause": True, "volume": float(self._settings["volume"]), "speed": 1.0, "idle-active": True}
        )
        self._queue: list[str] = []
        self._order: list[int] = []  # play order (indices into _queue); shuffled when shuffle is on
        self._pos_in_order = -1
        self._shuffle = False
        self._repeat = "off"  # off | all | one
        self._pending: tuple[str, float] | None = None
        self._video_ready = False
        self._preview = ("", 0)
        self._cover = ""
        self._last_error = ""
        self._sub_lift = False
        self._mpv = None
        self._mpvChanged.connect(self._apply, Qt.QueuedConnection)
        self._endFile.connect(self._on_end_file, Qt.QueuedConnection)
        self._probed.connect(self._on_probed, Qt.QueuedConnection)
        self._save_timer = QTimer(self, interval=10_000, timeout=self._save_progress)
        self._save_timer.start()
        self._create()

    # mpv setup ------------------------------------------------------------------------------
    def _create(self) -> None:
        import locale

        import mpv

        locale.setlocale(locale.LC_NUMERIC, "C")  # libmpv refuses to start under a locale with ',' decimals
        s = self._settings
        shots = s.get("screenshot_dir") or _pictures_dir()
        opts: dict[str, Any] = {
            "vo": "libmpv",
            "hwdec": "auto-safe" if s["hwdec"] else "no",
            "idle": "yes",
            "keep_open": "no",
            "config": "no",
            "terminal": "no",
            "input_default_bindings": "no",
            "input_vo_keyboard": "no",
            "osc": "no",
            "ytdl": "no",
            "volume": str(int(s["volume"])),
            "volume_max": "150",
            "sub_auto": "fuzzy" if s["sub_auto"] else "no",
            "audio_file_auto": "fuzzy",
            "screenshot_directory": shots,
            "screenshot_template": "Nexus Media %F %P",
            "screenshot_format": "png",
            "replaygain": s["replaygain"],
            "cover_art_auto": "no",
            "audio_display": "no",  # the music page shows cover art itself
            "force_window": "no",
        }
        if os.environ.get("NEXUS_MEDIA_AO"):
            opts["ao"] = os.environ["NEXUS_MEDIA_AO"]
        if s["audio_lang"]:
            opts["alang"] = s["audio_lang"]
        if s["sub_lang"]:
            opts["slang"] = s["sub_lang"]
        self._mpv = mpv.MPV(log_handler=self._log, loglevel="warn", **opts)
        for name in OBSERVED:
            self._mpv.observe_property(name, self._observer)
        self._mpv.register_event_callback(self._event)
        self._apply_sub_style()
        self._apply_eq()

    @property
    def mpv(self):
        return self._mpv

    def _log(self, level: str, component: str, text: str) -> None:
        # Remember the last real error; it is shown only if the file then fails to play
        # (hardware-decoder probes log errors on machines without that hardware).
        if level in {"error", "fatal"} and not component.startswith(("vd", "vo", "ao", "ffmpeg", "hwdec")):
            self._last_error = text.strip()

    def _observer(self, name: str, value: Any) -> None:  # mpv event thread
        self._mpvChanged.emit(name, _plain(value))

    def _event(self, event: Any) -> None:  # mpv event thread
        import mpv

        if event.event_id.value == mpv.MpvEventID.END_FILE:
            data = event.data
            self._endFile.emit(int(data.reason), int(data.error))

    @Slot(str, object)
    def _apply(self, name: str, value: Any) -> None:
        self._state[name] = value
        if name == "time-pos":
            self.positionChanged.emit()
        elif name in {"pause", "idle-active", "paused-for-cache"}:
            self.playStateChanged.emit()
        elif name in {"volume", "mute"}:
            self.volumeChanged.emit()
        elif name in {"media-title", "path", "duration", "video-params", "metadata", "audio-params"}:
            self.mediaChanged.emit()
            if name == "duration" and value:
                self._start_preview()
        else:
            self.changed.emit()

    # video item handshake --------------------------------------------------------------------
    def setVideoReady(self, ready: bool) -> None:
        """Called by the video item once mpv's render context exists (vo=libmpv needs it first)."""
        self._video_ready = ready
        self.videoReadyChanged.emit()
        if ready and self._pending:
            path, start = self._pending
            self._pending = None
            self._load(path, start)

    def _get_video_ready(self) -> bool:
        return self._video_ready

    videoReady = Property(bool, _get_video_ready, notify=videoReadyChanged)

    # loading ----------------------------------------------------------------------------------
    def _load(self, path: str, start: float = 0.0) -> None:
        self._last_error = ""
        self._preview = ("", 0)
        self._cover = ""
        self.previewChanged.emit()
        if not self._video_ready and kind_of(path) != "audio":
            self._pending = (path, start)  # loads as soon as the video surface exists
            return
        opts = {"start": f"{start:.2f}"} if start > 0 else {}
        self._mpv.loadfile(path, "replace", **opts)
        self._mpv.pause = False
        if start > 0:
            self.message.emit(f"Resumed at {fmt_time(start)}")
        self.lib.touch(path)
        if kind_of(path) == "audio" and not is_url(path):
            threading.Thread(target=self._find_cover, args=(path,), daemon=True).start()
        self.changed.emit()

    def _find_cover(self, path: str) -> None:
        # folder cover first, then embedded cover art (attached picture) through ffmpeg
        self._probed.emit("__cover__:" + path, lib.folder_cover(path) or lib.thumbnail(path, 0, 600))

    def _current(self) -> str:
        if 0 <= self._pos_in_order < len(self._order):
            return self._queue[self._order[self._pos_in_order]]
        return str(self._state.get("path") or "")

    def _start_preview(self) -> None:
        path = self._state.get("path") or ""
        dur = self._state.get("duration") or 0
        if not path or is_url(path) or kind_of(path) != "video" or dur < 10:
            return

        def work() -> None:
            self._probed.emit("__preview__:" + path, lib.preview_strip(path, dur))

        threading.Thread(target=work, daemon=True).start()

    @Slot(str, object)
    def _on_probed(self, key: str, value: Any) -> None:
        kind, _, path = key.partition(":")
        if path != self._current():
            return  # a file that is no longer playing
        if kind == "__preview__":
            self._preview = tuple(value)
        elif kind == "__cover__":
            self._cover = value
        self.previewChanged.emit()

    @Slot(str)
    def open(self, target: str) -> None:
        self.openMany([target])

    @Slot(list)
    def openMany(self, targets: list[str]) -> None:
        paths = _expand(targets)
        if not paths:
            self.message.emit("Nothing playable there")
            return
        self._save_progress()
        self._queue = paths
        self._rebuild_order(start=0)
        self._play_current()

    @Slot(list)
    def enqueue(self, targets: list[str]) -> None:
        paths = [p for p in _expand(targets) if p not in self._queue]
        if not paths:
            return
        was_empty = not self._queue
        self._queue += paths
        new = list(range(len(self._queue) - len(paths), len(self._queue)))
        if self._shuffle:
            random.shuffle(new)
        self._order += new
        self.changed.emit()
        self.message.emit(f"Added {len(paths)} to the queue" if len(paths) > 1 else "Added to the queue")
        if was_empty:
            self._pos_in_order = 0
            self._play_current()

    @Slot(int)
    def playIndex(self, index: int) -> None:
        if 0 <= index < len(self._queue):
            self._save_progress()
            self._pos_in_order = self._order.index(index)
            self._play_current()

    def _play_current(self) -> None:
        if not (0 <= self._pos_in_order < len(self._order)):
            return
        path = self._queue[self._order[self._pos_in_order]]
        start = self.lib.resume_position(path) if self._settings["resume"] else 0.0
        self._load(path, start)

    def _rebuild_order(self, start: int) -> None:
        self._order = list(range(len(self._queue)))
        if self._shuffle:
            rest = [i for i in self._order if i != start]
            random.shuffle(rest)
            self._order = [start, *rest]
        self._pos_in_order = self._order.index(start) if self._queue else -1
        self.changed.emit()

    @Slot()
    def next(self) -> None:
        self._advance(+1, user=True)

    @Slot()
    def previous(self) -> None:
        if (self._state.get("time-pos") or 0) > 5:
            self.seek(0)
            return
        self._advance(-1, user=True)

    def _advance(self, step: int, user: bool) -> None:
        if not self._order:
            return
        self._save_progress()
        if self._repeat == "one" and not user:
            self._play_current()
            return
        pos = self._pos_in_order + step
        if pos >= len(self._order) or pos < 0:
            if self._repeat == "all" or user:
                pos %= len(self._order)
            else:
                self.stop()
                return
        self._pos_in_order = pos
        self._play_current()

    @Slot(int, int)
    def _on_end_file(self, reason: int, err: int) -> None:
        import mpv

        if reason == mpv.MpvEventEndFile.EOF:
            path = self._state.get("path") or ""
            if path:
                dur = self._state.get("duration") or 0
                self.lib.save_progress(path, dur, dur)  # finished: watched
            self._advance(+1, user=False)
        elif reason == mpv.MpvEventEndFile.ERROR:
            msg = "Could not play this: " + (self._last_error or "unsupported or damaged file")
            self.error.emit(msg)

    @Slot()
    def stop(self) -> None:
        self._save_progress()
        self._mpv.command("stop")

    # transport --------------------------------------------------------------------------------
    @Slot()
    def togglePause(self) -> None:
        if self._state.get("idle-active") and self._queue:
            self._play_current()
            return
        self._mpv.pause = not self._mpv.pause

    @Slot(float)
    def seek(self, seconds: float) -> None:
        if self._state.get("duration"):
            self._mpv.command(
                "seek",
                str(max(0.0, seconds)),
                "absolute+keyframes" if abs(seconds - self.position) > 30 else "absolute",
            )

    @Slot(float)
    def seekRelative(self, delta: float) -> None:
        if self._state.get("duration"):
            self._mpv.command("seek", str(delta), "relative")

    @Slot(int)
    def seekChapter(self, step: int) -> None:
        chapters = self._state.get("chapter-list") or []
        if chapters:
            self._mpv.command("add", "chapter", str(step))

    @Slot()
    def frameStep(self) -> None:
        self._mpv.command("frame-step")

    @Slot()
    def frameBackStep(self) -> None:
        self._mpv.command("frame-back-step")

    @Slot(float)
    def setVolume(self, value: float) -> None:
        value = max(0.0, min(150.0, value))
        self._mpv.volume = value
        self._mpv.mute = False
        self.lib.set_setting("volume", round(value))

    @Slot(float)
    def changeVolume(self, delta: float) -> None:
        self.setVolume((self._state.get("volume") or 0) + delta)
        self.message.emit(f"Volume {round(self._state.get('volume') or 0)} %")

    @Slot()
    def toggleMute(self) -> None:
        self._mpv.mute = not self._mpv.mute

    @Slot(float)
    def setSpeed(self, speed: float) -> None:
        self._mpv.speed = max(0.1, min(4.0, speed))
        self.message.emit(f"Speed {speed:g}×")

    @Slot(int)
    def stepSpeed(self, step: int) -> None:
        cur = self._state.get("speed") or 1.0
        idx = min(range(len(SPEEDS)), key=lambda i: abs(SPEEDS[i] - cur))
        self.setSpeed(SPEEDS[max(0, min(len(SPEEDS) - 1, idx + step))])

    @Slot()
    def abLoop(self) -> None:
        """First press marks A, second marks B (loop starts), third clears."""
        a, b = self._state.get("ab-loop-a"), self._state.get("ab-loop-b")
        pos = self.position
        if not isinstance(a, (int, float)):
            self._mpv["ab-loop-a"] = pos
            self.message.emit(f"Loop start {fmt_time(pos)}")
        elif not isinstance(b, (int, float)):
            if pos <= a:
                self._mpv["ab-loop-a"] = pos
                return
            self._mpv["ab-loop-b"] = pos
            self.message.emit(f"Looping {fmt_time(a)} – {fmt_time(pos)}")
        else:
            self._mpv["ab-loop-a"] = "no"
            self._mpv["ab-loop-b"] = "no"
            self.message.emit("Loop off")

    @Slot()
    def screenshot(self) -> None:
        if not self.hasVideo:
            return
        try:
            self._mpv.command("screenshot", "subtitles")
        except Exception as exc:  # e.g. the folder is not writable
            self.error.emit(f"Screenshot failed: {exc}")
            return
        self.message.emit("Screenshot saved to " + lib._home_short(self._mpv["screenshot-directory"] or ""))

    # tracks -------------------------------------------------------------------------------------
    @Slot(str, int)
    def setTrack(self, kind: str, track_id: int) -> None:
        prop = {"audio": "aid", "sub": "sid", "video": "vid"}[kind]
        self._mpv[prop] = track_id if track_id > 0 else "no"

    @Slot(str)
    def loadSubtitle(self, path: str) -> None:
        path = _local(path)
        try:
            self._mpv.sub_add(path, "select")
        except Exception:
            self.error.emit("That subtitle file could not be read")
            return
        self.message.emit("Subtitles: " + Path(path).name)

    @Slot(float)
    def changeSubDelay(self, delta: float) -> None:
        value = round((self._state.get("sub-delay") or 0.0) + delta, 2)
        self._mpv["sub-delay"] = value

    @Slot(float)
    def setSubScale(self, scale: float) -> None:
        self._settings["sub_scale"] = scale
        self.lib.set_setting("sub_scale", scale)
        self._apply_sub_style()
        self.changed.emit()

    @Slot(str)
    def setSubStyle(self, style: str) -> None:
        self._settings["sub_style"] = style
        self.lib.set_setting("sub_style", style)
        self._apply_sub_style()
        self.changed.emit()

    def _apply_sub_style(self) -> None:
        m = self._mpv
        m["sub-scale"] = float(self._settings["sub_scale"])
        style = self._settings["sub_style"]
        m["sub-font"] = "Inter"
        m["sub-bold"] = "yes"
        m["sub-font-size"] = 40
        m["sub-margin-y"] = 120 if self._sub_lift else 34
        if style == "box":
            m["sub-border-size"] = 0
            m["sub-shadow-offset"] = 0
            m["sub-back-color"] = "#99000000"
            _try_set(m, "sub-border-style", "background-box")
        elif style == "outline":
            m["sub-border-size"] = 3
            m["sub-border-color"] = "#E6000000"
            m["sub-back-color"] = "#00000000"
            _try_set(m, "sub-border-style", "outline-and-shadow")
        else:
            m["sub-border-size"] = 0
            m["sub-shadow-offset"] = 1
            m["sub-back-color"] = "#00000000"
            _try_set(m, "sub-border-style", "outline-and-shadow")

    # queue ----------------------------------------------------------------------------------------
    @Slot(bool)
    def setSubtitleLift(self, lifted: bool) -> None:
        """Move subtitles above the on-screen controls while they are shown."""
        if lifted != self._sub_lift and self._mpv is not None:
            self._sub_lift = lifted
            self._mpv["sub-margin-y"] = 120 if lifted else 34

    @Slot(bool)
    def setShuffle(self, on: bool) -> None:
        current = self._order[self._pos_in_order] if self._order else 0
        self._shuffle = on
        self._rebuild_order(current)

    @Slot()
    def cycleRepeat(self) -> None:
        self._repeat = {"off": "all", "all": "one", "one": "off"}[self._repeat]
        self.message.emit({"off": "Repeat off", "all": "Repeat queue", "one": "Repeat this"}[self._repeat])
        self.changed.emit()

    @Slot(int)
    def removeFromQueue(self, index: int) -> None:
        if not (0 <= index < len(self._queue)):
            return
        playing = self._order[self._pos_in_order] if self._order else -1
        del self._queue[index]
        self._order = [i - (i > index) for i in self._order if i != index]
        if index == playing:
            self._pos_in_order = min(self._pos_in_order, len(self._order) - 1)
            if self._order:
                self._play_current()
            else:
                self.stop()
        else:
            new_playing = playing - (playing > index)
            self._pos_in_order = self._order.index(new_playing) if new_playing in self._order else -1
        self.changed.emit()

    @Slot(int, int)
    def moveInQueue(self, src: int, dst: int) -> None:
        if not (0 <= src < len(self._queue) and 0 <= dst < len(self._queue)) or src == dst:
            return
        playing = self._queue[self._order[self._pos_in_order]] if self._order else None
        item = self._queue.pop(src)
        self._queue.insert(dst, item)
        self._order = list(range(len(self._queue)))
        self._pos_in_order = self._queue.index(playing) if playing in self._queue else -1
        self._shuffle = False
        self.changed.emit()

    @Slot()
    def clearQueue(self) -> None:
        self.stop()
        self._queue, self._order, self._pos_in_order = [], [], -1
        self.changed.emit()

    # settings -------------------------------------------------------------------------------------
    @Slot(str, "QVariant")
    def setSetting(self, key: str, value: Any) -> None:
        self.lib.set_setting(key, value)
        self._settings[key] = value
        m = self._mpv
        if key == "hwdec":
            m["hwdec"] = "auto-safe" if value else "no"
        elif key == "replaygain":
            m["replaygain"] = value
        elif key in {"eq_on", "eq_bass", "eq_treble"}:
            self._apply_eq()
        elif key == "sub_auto":
            m["sub-auto"] = "fuzzy" if value else "no"
        elif key == "audio_lang":
            m["alang"] = value
        elif key == "sub_lang":
            m["slang"] = value
        elif key == "screenshot_dir":
            m["screenshot-directory"] = value or _pictures_dir()
        self.changed.emit()

    def _apply_eq(self) -> None:
        s = self._settings
        if s["eq_on"] and (s["eq_bass"] or s["eq_treble"]):
            chain = []
            if s["eq_bass"]:
                chain.append(f"bass=g={int(s['eq_bass'])}")
            if s["eq_treble"]:
                chain.append(f"treble=g={int(s['eq_treble'])}")
            self._mpv["af"] = "lavfi=[" + ",".join(chain) + "]"
        else:
            self._mpv["af"] = ""

    @Slot()
    def toggleFavourite(self) -> None:
        path = self._state.get("path") or ""
        if path:
            self.lib.set_favourite(path, not self.lib.is_favourite(path))
            self.changed.emit()

    def shutdown(self) -> None:
        self._save_progress()
        self._save_timer.stop()
        if self._mpv is not None:
            self._mpv.terminate()
            self._mpv = None

    def _save_progress(self) -> None:
        path = self._state.get("path") or ""
        if path and not self._state.get("idle-active"):
            self.lib.save_progress(path, self._state.get("time-pos"), self._state.get("duration"))

    # QML properties ------------------------------------------------------------------------------
    def _f(self, name: str, default: float = 0.0) -> float:
        v = self._state.get(name)
        return float(v) if isinstance(v, (int, float)) else default

    position = Property(float, lambda s: s._f("time-pos"), notify=positionChanged)
    duration = Property(float, lambda s: s._f("duration"), notify=mediaChanged)
    positionText = Property(str, lambda s: fmt_time(s._state.get("time-pos") or 0), notify=positionChanged)
    durationText = Property(str, lambda s: fmt_time(s._state.get("duration")), notify=mediaChanged)
    paused = Property(bool, lambda s: bool(s._state.get("pause")), notify=playStateChanged)
    idle = Property(bool, lambda s: bool(s._state.get("idle-active")) and s._pending is None, notify=playStateChanged)
    buffering = Property(bool, lambda s: bool(s._state.get("paused-for-cache")), notify=playStateChanged)
    volume = Property(float, lambda s: s._f("volume", 100.0), notify=volumeChanged)
    muted = Property(bool, lambda s: bool(s._state.get("mute")), notify=volumeChanged)
    speed = Property(float, lambda s: s._f("speed", 1.0), notify=changed)
    loopA = Property(float, lambda s: s._f("ab-loop-a", -1.0), notify=changed)
    loopB = Property(float, lambda s: s._f("ab-loop-b", -1.0), notify=changed)
    subDelay = Property(float, lambda s: s._f("sub-delay"), notify=changed)
    subScale = Property(float, lambda s: float(s._settings["sub_scale"]), notify=changed)
    subStyle = Property(str, lambda s: str(s._settings["sub_style"]), notify=changed)
    shuffle = Property(bool, lambda s: s._shuffle, notify=changed)
    repeat = Property(str, lambda s: s._repeat, notify=changed)
    hwdecActive = Property(str, lambda s: str(s._state.get("hwdec-current") or ""), notify=changed)
    previewImage = Property(str, lambda s: s._preview[0], notify=previewChanged)
    previewCount = Property(int, lambda s: int(s._preview[1]), notify=previewChanged)
    cover = Property(str, lambda s: s._cover, notify=previewChanged)
    settings = Property("QVariantMap", lambda s: dict(s._settings), notify=changed)
    favourite = Property(bool, lambda s: s.lib.is_favourite(s._state.get("path") or ""), notify=changed)

    def _path(self) -> str:
        return str(self._state.get("path") or (self._pending[0] if self._pending else ""))

    path = Property(str, _path, notify=mediaChanged)

    def _kind(self) -> str:
        p = self._path()
        return kind_of(p) or ("video" if self.hasVideo else "audio" if p else "")

    def _has_video(self) -> bool:
        params = self._state.get("video-params")
        return bool(params and params.get("w"))

    hasVideo = Property(bool, _has_video, notify=mediaChanged)
    kind = Property(str, _kind, notify=mediaChanged)

    def _title(self) -> str:
        meta = {str(k).lower(): v for k, v in (self._state.get("metadata") or {}).items()}
        if meta.get("title"):
            return str(meta["title"])
        p = self._path()
        return nice_title(p) if p else ""

    title = Property(str, _title, notify=mediaChanged)

    def _artist(self) -> str:
        meta = {str(k).lower(): v for k, v in (self._state.get("metadata") or {}).items()}
        return str(meta.get("artist") or meta.get("album_artist") or "")

    def _album(self) -> str:
        meta = {str(k).lower(): v for k, v in (self._state.get("metadata") or {}).items()}
        return str(meta.get("album") or "")

    artist = Property(str, _artist, notify=mediaChanged)
    album = Property(str, _album, notify=mediaChanged)

    def _info(self) -> str:
        """Short format line: '2160p HEVC · HDR10 · hardware decoding' or 'FLAC · 24-bit · 96 kHz'."""
        parts = []
        vp = self._state.get("video-params") or {}
        tracks = self._state.get("track-list") or []
        vt = next((t for t in tracks if t.get("type") == "video" and t.get("selected") and not t.get("albumart")), None)
        at = next((t for t in tracks if t.get("type") == "audio" and t.get("selected")), None)
        if vp.get("h"):
            parts.append(f"{vp['h']}p")
            if vt and vt.get("codec"):
                parts.append(str(vt["codec"]).upper())
            if vp.get("gamma") in {"pq", "hlg"}:
                parts.append("HDR10" if vp.get("gamma") == "pq" else "HLG")
            hw = self._state.get("hwdec-current")
            if hw and hw != "no":
                parts.append("hardware decoding")
        elif at:
            ap = self._state.get("audio-params") or {}
            if at.get("codec"):
                parts.append(str(at["codec"]).upper())
            if ap.get("samplerate"):
                parts.append(f"{ap['samplerate'] / 1000:g} kHz")
        return " · ".join(parts)

    info = Property(str, _info, notify=mediaChanged)
    fileName = Property(
        str, lambda s: Path(s._path()).name if s._path() and not is_url(s._path()) else s._path(), notify=mediaChanged
    )

    def _tracks(self) -> list[dict[str, Any]]:
        return describe_tracks(self._state.get("track-list"))

    tracks = Property("QVariantList", _tracks, notify=changed)

    def _chapters(self) -> list[dict[str, Any]]:
        return [
            {"title": str(c.get("title") or f"Chapter {i + 1}"), "time": float(c.get("time") or 0)}
            for i, c in enumerate(self._state.get("chapter-list") or [])
        ]

    chapters = Property("QVariantList", _chapters, notify=changed)
    chapter = Property(
        int, lambda s: int(s._state.get("chapter") or 0) if s._state.get("chapter") is not None else -1, notify=changed
    )

    def _queue_items(self) -> list[dict[str, Any]]:
        playing = self._order[self._pos_in_order] if 0 <= self._pos_in_order < len(self._order) else -1
        out = []
        for i, p in enumerate(self._queue):
            item = self.lib.item(p) or {"title": nice_title(p), "length": "", "fraction": 0.0, "kind": kind_of(p)}
            out.append(
                {
                    "index": i,
                    "path": p,
                    "title": item.get("title") or nice_title(p),
                    "length": item.get("length", ""),
                    "fraction": item.get("fraction", 0.0),
                    "artist": item.get("artist", ""),
                    "kind": item.get("kind", ""),
                    "thumb": ("file://" + t) if (t := lib.cached_thumbnail(p)) else "",
                    "playing": i == playing,
                }
            )
        return out

    queue = Property("QVariantList", _queue_items, notify=changed)
    queueIndex = Property(
        int, lambda s: s._order[s._pos_in_order] if 0 <= s._pos_in_order < len(s._order) else -1, notify=changed
    )

    def _queue_length(self) -> str:
        total = 0.0
        for p in self._queue:
            it = self.lib.item(p)
            total += it["duration"] if it else 0
        h, m = int(total // 3600), int(total % 3600 // 60)
        return f"{h} h {m} min" if h else (f"{m} min" if m else "")

    queueLength = Property(str, _queue_length, notify=changed)


def _try_set(m: Any, name: str, value: Any) -> None:
    try:
        m[name] = value
    except Exception:  # older libmpv without this option
        return


def _local(target: str) -> str:
    if target.startswith("file://"):
        from urllib.parse import unquote, urlparse

        return unquote(urlparse(target).path)
    return target


def _expand(targets: list[str]) -> list[str]:
    """Files, folders (media inside, sorted) and stream URLs, in order, without duplicates."""
    out: list[str] = []
    for raw in targets:
        t = _local(str(raw).strip())
        if not t:
            continue
        if is_url(t):
            out.append(t)
            continue
        p = Path(t).expanduser()
        if p.is_dir():
            files = sorted(
                (
                    f
                    for f in p.rglob("*")
                    if f.is_file() and kind_of(f) and not any(x.startswith(".") for x in f.relative_to(p).parts)
                ),
                key=lambda f: [int(x) if x.isdigit() else x.lower() for x in _split_digits(str(f.relative_to(p)))],
            )
            out += [str(f) for f in files[: lib.MAX_SCAN]]
        elif p.is_file() and (kind_of(p) or p.suffix.lower() in {".m3u", ".m3u8", ".pls"}):
            if p.suffix.lower() in {".m3u", ".m3u8"}:
                out += _read_m3u(p)
            else:
                out.append(str(p.resolve()))
        elif p.is_file():
            out.append(str(p.resolve()))  # unknown extension: let mpv try
    seen: set[str] = set()
    return [x for x in out if not (x in seen or seen.add(x))]


def _split_digits(text: str) -> list[str]:
    import re

    return re.split(r"(\d+)", text)


def _read_m3u(path: Path) -> list[str]:
    out = []
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if is_url(line):
            out.append(line)
            continue
        p = (path.parent / line).resolve()
        if p.is_file():
            out.append(str(p))
    return out


def _pictures_dir() -> str:
    """~/Pictures/Screenshots, following the user's XDG pictures folder when set."""
    import subprocess

    pictures = os.path.expanduser("~/Pictures")
    try:
        got = subprocess.run(
            ["xdg-user-dir", "PICTURES"], capture_output=True, text=True, timeout=3, check=False
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        got = ""  # xdg-user-dirs missing
    if got and got != os.path.expanduser("~"):
        pictures = got
    return os.path.join(pictures, "Screenshots")
