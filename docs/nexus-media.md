# Nexus Media

The NexusOS video and music player (`nexus-media` package, `org.nexusos.Media`).
It is a Qt 6 / QML application drawn in the NexusOS design language, with
[libmpv](https://mpv.io/) (FFmpeg) doing the decoding. It links against the
distribution's libmpv and python3-mpv; no mpv or FFmpeg code is copied into the repository.

```bash
nexus-media                         # library
nexus-media film.mkv ~/Music/Album  # play files, folders, .m3u playlists or stream URLs
nexus-media --fullscreen film.mkv
```

A second `nexus-media FILE` passes the file to the window that is already open
(D-Bus `org.nexusos.Media.OpenFiles`) instead of starting another player.
Use `--new-window` to start a separate player.

## What it does

| Area | Features |
|------|----------|
| Formats | Everything libmpv/FFmpeg plays: MKV, MP4, WebM, AVI, MOV, TS, HEVC, AV1, VP9, HDR10; MP3, FLAC, Opus, AAC, WAV, APE, WavPack; HTTP(S), HLS, RTSP, RTMP streams. Hardware decoding (`auto-safe`) when the GPU supports the format. |
| Library | Watches folders (Videos and Music by default after the first-run prompt). Home shows Continue watching, Recently added and Folders. Videos grid, Music by album or song, search. Files are never moved or deleted. |
| Playback | Resume where you left off (videos over a minute; watched at 95 %), seek-bar preview thumbnails, chapter ticks and names, speed 0.25–4×, A-B loop, frame step, screenshots (`~/Pictures/Screenshots`), queue with shuffle and repeat, picture-in-picture (always-on-top mini window), full screen. |
| Subtitles and audio | Embedded and external tracks (automatic `movie.en.srt` matching), languages shown by name (including Indian languages in their own script), load from file or drag and drop, delay, size, background style, preferred languages. |
| Music | Now Playing view with cover art (`cover.jpg`/`folder.jpg` or embedded), album track list, bass/treble equalizer, ReplayGain, favourites. |
| Desktop | MPRIS (media keys, Plasma media controls and lock screen), `.desktop` file for all common audio/video types, optional "Make default" (per user, `xdg-mime`). Follows the NexusOS light/dark setting or its own choice. |

## Keyboard

| Key | Action | Key | Action |
|-----|--------|-----|--------|
| Space / K | Play / pause | F / F11 / double-click | Full screen |
| ← / → | −5 s / +5 s | J / L | −10 s / +10 s |
| ↑ / ↓ / wheel | Volume | M | Mute |
| N / Shift+N | Next / previous | PgUp / PgDn | Chapters |
| [ / ] / Backspace | Slower / faster / normal | , / . | Frame back / forward |
| C / Shift+A | Next subtitle / audio track | Z / X | Subtitle delay −/+ |
| A | A-B loop | S | Screenshot |
| P | Picture-in-picture | Q | Queue |
| Ctrl+O / Ctrl+Shift+O | Open files / folder | Ctrl+U | Network stream |
| Ctrl+L / Esc | Library / leave full screen | Ctrl+Q | Quit |

## Data and privacy

- Library, resume positions and settings: `~/.local/share/nexus-media/library.db`
  (SQLite, mode 0600). Thumbnails and preview strips: `~/.cache/nexus-media` (safe to delete).
- Nothing is sent anywhere. Streams are fetched only when you open them; `ytdl` is off.
- mpv's own configuration (`~/.config/mpv`) is ignored (`config=no`) so a stray script or
  option cannot change how Nexus Media behaves.
- File associations change only when you press **Make default** in Settings.

## Development

```bash
cd desktop-apps/nexus-media
python -m nexus_media ~/Videos/clip.mp4          # needs libmpv2, python3-mpv, ffmpeg, PySide6
python -m pytest -q tests                        # library, packaging, and a windowed run (xvfb-run)
```

Video is rendered through mpv's OpenGL render API into a `QQuickFramebufferObject`
(`nexus_media/video.py`); the app forces the OpenGL scene graph and the `basic` render loop,
which keeps libmpv's render calls on the GUI thread. The player (`player.py`) exposes mpv
state as Qt properties; `library.py` has no Qt dependency and is tested on its own.
