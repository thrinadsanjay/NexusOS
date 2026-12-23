"""Nexus Media: library database, file expansion, track labels, packaging and a windowed smoke run."""

from __future__ import annotations

import configparser
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

from nexus_media import library as lib
from nexus_media.library import Library

HERE = Path(__file__).resolve().parents[1]
REPO = HERE.parents[1]


@pytest.fixture(autouse=True)
def media_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_MEDIA_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("NEXUS_MEDIA_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()


@pytest.fixture
def db():
    library = Library()
    yield library
    library.close()


def _touch(path: Path, size: int = 10) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\0" * size)
    return path


# helpers -------------------------------------------------------------------------------------
def test_kind_and_titles():
    assert lib.kind_of("/a/Film.MKV") == "video"
    assert lib.kind_of("/a/song.flac") == "audio"
    assert lib.kind_of("/a/notes.txt") == ""
    assert lib.is_url("https://example.org/live.m3u8") and not lib.is_url("/home/me/a.mp4")
    assert lib.nice_title("/v/The.Long.Walk_2019.mkv") == "The Long Walk 2019"
    assert lib.fmt_time(59) == "0:59" and lib.fmt_time(3725) == "1:02:05" and lib.fmt_time(None) == "--:--"


# library database ----------------------------------------------------------------------------
def test_database_is_private(db):
    mode = stat.S_IMODE(os.stat(lib.data_dir() / "library.db").st_mode)
    assert mode & 0o077 == 0


def test_settings_defaults_and_unknown_keys(db):
    assert db.setting("resume") is True and db.setting("volume") == 80
    db.set_setting("volume", 110)
    assert Library().setting("volume") == 110
    with pytest.raises(KeyError):
        db.set_setting("ffmpeg_args", "--anything")


def test_resume_rules(db):
    db.save_progress("/v/short.mp4", 30, 50)  # short clips start from the beginning
    assert db.resume_position("/v/short.mp4") == 0
    db.save_progress("/v/film.mkv", 1200, 6000)
    assert db.resume_position("/v/film.mkv") == pytest.approx(1200, abs=6)
    db.save_progress("/m/song.flac", 120, 240)  # songs start over; long audio resumes
    db.save_progress("/m/book.m4a", 1800, 7200)
    assert db.resume_position("/m/song.flac") == 0 and db.resume_position("/m/book.m4a") > 0
    db.save_progress("/v/film.mkv", 5900, 6000)  # past 95 %: watched, starts over
    assert db.resume_position("/v/film.mkv") == 0
    assert db.progress("/v/film.mkv")["watched"]


def test_continue_watching_lists_unfinished_existing_files(db, tmp_path):
    a = _touch(tmp_path / "v" / "a.mkv")
    b = _touch(tmp_path / "v" / "b.mkv")
    song = _touch(tmp_path / "m" / "song.flac")
    db.save_progress(str(song), 100, 300)
    db.save_progress(str(a), 600, 3000)
    db.save_progress(str(b), 2990, 3000)
    db.save_progress(str(tmp_path / "gone.mkv"), 600, 3000)
    paths = [x["path"] for x in db.continue_watching()]
    assert paths == [str(a)]


def test_scan_finds_media_skips_hidden_and_forgets_removed(db, tmp_path):
    root = tmp_path / "Videos"
    keep = _touch(root / "Series" / "Episode 2.mkv")
    _touch(root / "Series" / "Episode 10.mkv")
    _touch(root / ".secret" / "hidden.mp4")
    _touch(root / "notes.txt")
    gone = _touch(root / "old.mp4")
    db.add_folder(str(root))
    assert {Path(x["path"]).name for x in db.items("video")} == {"Episode 2.mkv", "Episode 10.mkv", "old.mp4"}
    gone.unlink()
    db.rescan_all()
    assert str(gone) not in {x["path"] for x in db.items("video")}
    assert db.item(str(keep))["title"] == "Episode 2"
    folder = db.folders()[0]
    assert folder["videos"] == 2 and folder["kind"] == "videos"
    db.remove_folder(str(root))
    assert db.folders() == [] and db.items("video") == []
    assert keep.exists()  # removing a folder never deletes files


def test_music_folder_albums_and_search(db, tmp_path):
    root = tmp_path / "Music"
    tracks = [_touch(root / "Album" / f"0{i} Song {i}.flac") for i in (1, 2, 3)]
    db.add_folder(str(root))
    assert db.folders()[0]["kind"] == "music"
    for i, t in enumerate(tracks, 1):
        db.set_probe(
            str(t),
            {
                "duration": 200,
                "title": f"Song {i}",
                "artist": "Artist",
                "album": "Album",
                "track": 4 - i,
                "info": "FLAC",
            },
        )
    albums = db.albums()
    assert [(a["album"], a["artist"], a["tracks"]) for a in albums] == [("Album", "Artist", 3)]
    assert [t["track"] for t in db.album_tracks(albums[0]["key"])] == [1, 2, 3]
    assert [x["title"] for x in db.items(query="song 2")] == ["Song 2"]
    assert db.unprobed() == []


def test_favourites(db):
    assert not db.is_favourite("/m/a.flac")
    db.set_favourite("/m/a.flac", True)
    assert db.is_favourite("/m/a.flac")
    db.set_favourite("/m/a.flac", False)
    assert not db.is_favourite("/m/a.flac")


def test_folder_cover_is_case_insensitive(tmp_path):
    song = _touch(tmp_path / "Album" / "01.flac")
    assert lib.folder_cover(str(song)) == ""
    _touch(tmp_path / "Album" / "Folder.JPG")
    assert lib.folder_cover(str(song)).endswith("Folder.JPG")


# player helpers (no libmpv needed) -----------------------------------------------------------
@pytest.fixture
def player_mod():
    pytest.importorskip("PySide6")
    if not _has_libmpv():
        pytest.skip("python3-mpv / libmpv not installed")
    from nexus_media import player

    return player


def _has_libmpv() -> bool:
    try:
        import mpv  # noqa: F401
    except (ImportError, OSError):
        return False
    return True


def test_expand_orders_naturally_and_dedupes(player_mod, tmp_path):
    for name in ("Ep 10.mkv", "Ep 2.mkv", "Ep 1.mkv", "cover.jpg"):
        _touch(tmp_path / "S" / name)
    _touch(tmp_path / "S" / ".hidden" / "x.mkv")
    playlist = tmp_path / "list.m3u"
    playlist.write_text("#EXTM3U\nS/Ep 2.mkv\nhttps://example.org/stream.m3u8\nmissing.mkv\n")
    got = player_mod._expand([str(tmp_path / "S"), str(playlist), "file://" + str(tmp_path / "S" / "Ep 1.mkv")])
    names = [Path(x).name if "://" not in x else x for x in got]
    assert names == ["Ep 1.mkv", "Ep 2.mkv", "Ep 10.mkv", "https://example.org/stream.m3u8"]


def test_track_labels(player_mod):
    tracks = player_mod.describe_tracks(
        [
            {"id": 1, "type": "audio", "lang": "hin", "codec": "aac", "demux-channel-count": 6, "selected": True},
            {"id": 2, "type": "audio", "lang": "eng", "title": "Commentary", "codec": "opus", "demux-channel-count": 2},
            {
                "id": 1,
                "type": "sub",
                "lang": "te",
                "codec": "subrip",
                "external": True,
                "external-filename": "/v/film.te.srt",
            },
            {"id": 1, "type": "video", "albumart": True},
        ]
    )
    assert [t["label"] for t in tracks] == ["हिन्दी (Hindi)", "Commentary (English)", "తెలుగు (Telugu)"]
    assert tracks[0]["detail"] == "embedded · AAC · 5.1" and tracks[0]["selected"]
    assert tracks[2]["detail"] == "film.te.srt · SRT"


# packaging ----------------------------------------------------------------------------------
def _desktop() -> configparser.SectionProxy:
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    cp.read(HERE / "org.nexusos.Media.desktop")
    return cp["Desktop Entry"]


def test_desktop_entry_matches_app():
    from nexus_media.app import MEDIA_MIME

    entry = _desktop()
    assert entry["Exec"] == "nexus-media %U" and entry["Icon"] == "nexus-media"
    assert set(filter(None, entry["MimeType"].split(";"))) == set(MEDIA_MIME)
    assert (REPO / "branding/icons/nexus-media.svg").is_file()


def test_package_wiring():
    assets = (REPO / "packages/nexus-media/assets.txt").read_text().split()
    for src in assets[0::2]:
        assert (REPO / src).exists(), src
    assert "nexus-media" in (REPO / "scripts/package/build-deb.sh").read_text()
    assert "- nexus-media" in (REPO / "manifests/desktop.yaml").read_text()
    control = (REPO / "packages/nexus-media/debian/control").read_text()
    for dep in ("python3-mpv", "libmpv2", "ffmpeg", "python3-pyside6.qtdbus"):
        assert dep in control


def test_qml_module_lists_its_files():
    qmldir = (HERE / "qml/NexusMedia/qmldir").read_text()
    for line in qmldir.splitlines():
        parts = line.split()
        if parts and parts[-1].endswith(".qml"):
            assert (HERE / "qml/NexusMedia" / parts[-1]).is_file(), parts[-1]


def test_make_default_without_xdg_mime(monkeypatch):
    from nexus_media import app

    monkeypatch.setattr(app.shutil, "which", lambda _name: None)
    assert app.make_default() == "xdg-mime is not installed"


# windowed smoke run --------------------------------------------------------------------------
@pytest.mark.gui
def test_plays_a_video_in_the_window(tmp_path):
    pytest.importorskip("PySide6")
    if not _has_libmpv() or not shutil.which("ffmpeg"):
        pytest.skip("needs libmpv and ffmpeg")
    runner: list[str] = []
    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        if not shutil.which("xvfb-run"):
            pytest.skip("needs a display or xvfb-run (OpenGL video surface)")
        runner = ["xvfb-run", "-a", "-s", "-screen 0 1280x800x24"]
    clip = tmp_path / "clip.mp4"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25:duration=4",
         "-f", "lavfi", "-i", "sine=duration=4", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(clip)],
        check=True, timeout=60,
    )  # fmt: skip
    env = dict(os.environ, NEXUS_MEDIA_AO="null", NEXUS_MEDIA_MULTI="1", PYTHONPATH=str(HERE))
    env.pop("QT_QPA_PLATFORM", None)  # the video surface needs OpenGL: a real or virtual X display
    started = time.monotonic()
    out = subprocess.run(
        [*runner, sys.executable, "-m", "nexus_media", "--smoke", "--smoke-seconds", "2", str(clip)],
        capture_output=True, text=True, timeout=90, env=env, cwd=HERE, check=False,
    )  # fmt: skip
    assert "{" in out.stdout, out.stderr[-3000:]
    report = json.loads(out.stdout[out.stdout.index("{") :])
    assert report["ok"] and report["video_surface"] and report["has_video"] and report["player_shown"]
    assert report["position"] > 0.5, report
    assert report["qml_warnings"] == []
    assert out.returncode == 0, out.stderr[-2000:]
    assert time.monotonic() - started < 60
