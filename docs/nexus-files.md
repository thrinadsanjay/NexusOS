# Files

Files (`nexus-files`, package `nexus-files`) is the NexusOS file manager. It opens folders from
the desktop, the launcher and other apps. "Show in folder" in other apps goes to Files too, while
it runs (`org.freedesktop.FileManager1`). Dolphin stays installed under its own name.

## Window

| Part | What it does |
|------|--------------|
| Tabs | Ctrl+T, Ctrl+W, Ctrl+Tab; middle-click a folder or a place to open it in a new tab |
| Address bar | Breadcrumbs (drop files on one to move them there); click or Ctrl+L to type a path, or `smb://…`, `sftp://…`, `\\server\share` to connect |
| Search | Typing filters this folder; Enter searches it and every folder below (up to 5,000 results) |
| Command bar | New (folder, text file), Cut, Copy, Paste, Rename, Delete, Sort, View, more (select, compress, copy path, terminal, network location, new window, properties), Details |
| Navigation pane | Home, the home folder, pinned folders (Quick access), This PC and its drives, phones, Network and connected places, Trash (with a count). Drop files on any of them |
| Views | Details (name, date, type, size; click a heading to sort) and Large icons with thumbnails (Ctrl+scroll resizes). Ctrl+1 / Ctrl+2 |
| Details pane | Alt+P. A large preview (picture, video frame, first PDF page, or the start of a text file), size, item count, dates, free space |
| Home | Quick access tiles and recent files (`recently-used.xbel`, shared with other apps) |
| This PC | Drives with free space; removable drives open with a click and eject (UDisks; the drive is powered off afterwards) |
| Network | Saved and connected places: Windows shares (SMB), SFTP, WebDAV, FTP, NFS |

## Right-click menu

Open, Open in new tab or window, **Open with** (the apps for this type, the default first, and
**Choose another app…** which can make the choice permanent), Open terminal here, Cut, Copy,
Copy path, Rename, Move to trash, **Compress…** (zip, tar.gz, tar.xz, and 7z when 7-Zip is
installed), Extract here, **Send to** (Nexus Media, Nexus Browser, Nexus Code, Nexus Lens, Nexus
Docs, Nexus Pack, whichever take these files), Pin to Quick access, **Checksums** (MD5, SHA-1,
SHA-256, SHA-512, with a box to paste one and compare) and **Properties** (general, permissions
for your own files, checksums). In the trash: Restore and Delete permanently.

## Keyboard

Enter open · Backspace or Alt+Left back · Alt+Right forward · Alt+Up up · Alt+Home Home ·
F2 rename · Del trash · Shift+Del delete permanently · Ctrl+C / Ctrl+X / Ctrl+V · Ctrl+A select
all · Ctrl+Shift+N new folder · Ctrl+H hidden files · Alt+Enter properties · F5 refresh ·
Ctrl+F search · Ctrl+N new window · Shift+F4 terminal · typing a name jumps to it. The mouse's back
and forward buttons work.

## How it works

| What | How |
|------|-----|
| Copy, move, delete | Background jobs with progress, speed and time left; cancel any time. A file is written as `name.nexus-part` and renamed when complete, so a cancelled copy leaves nothing half-written. A move on the same drive is a rename. Links are copied as links. A folder can't be put inside itself |
| Name already exists | Replace (a folder merges), Skip, Keep both (`name (2).ext`), or Cancel, optionally for the rest of the job |
| Trash | The freedesktop.org Trash specification, shared with Dolphin and GNOME: `~/.local/share/Trash` for your home, `.Trash-UID` on other drives (never copied across drives) |
| Clipboard | `text/uri-list` plus KDE's and GNOME's cut markers, so cut/copy/paste works with Dolphin and other file managers |
| Thumbnails | The freedesktop.org thumbnail cache (`~/.cache/thumbnails`, shared with Dolphin; files 0600). Pictures through Qt, videos with `ffmpegthumbnailer`, PDFs with `pdftoppm`. On network places only small pictures |
| Archives | Python's zipfile and tarfile; 7z, rar and others through 7-Zip or unar. Extraction refuses absolute paths, `..`, links pointing out and device files (tar's `data` filter), and makes a folder named after the archive unless it already has one top folder |
| Opening files | The default app from `mimeapps.list` (yours first, then NexusOS's in `/usr/share/nexusos/xdg`), started with `gio launch` and the app's own desktop entry. Programs and scripts never run on a double-click: Files asks first |
| Network places | GIO/GVfs (`gio mount`). The password is typed into GIO's own prompt through a pseudo-terminal: it is never on a command line, never logged, and Files doesn't store it. Remembered places keep only the address |
| Phones | MTP through GVfs: plug in, unlock the phone and choose **File transfer** |
| Settings | `~/.config/nexus-files/settings.json` (view, icon size, panes, pinned folders, network addresses) |

Files opens folders by default through `/usr/share/nexusos/xdg/mimeapps.list` (nexusos-desktop):
`inode/directory=org.nexusos.Files.desktop;org.kde.dolphin.desktop;`. A choice in System Settings
writes `~/.config/mimeapps.list`, which comes first.

## Packages

`nexus-files` needs PySide6, the NexusOS controls from `nexus-software`, and `gio`
(`libglib2.0-bin`). Recommended: `gvfs-backends` and `gvfs-fuse` (network places and phones as
folders), `udisks2` (drives), `ffmpegthumbnailer` and `poppler-utils` (video and PDF thumbnails),
`7zip`, `xdg-user-dirs`, `konsole` (Open terminal here). The icon ships in `nexusos-desktop`.

## Tests

`desktop-apps/nexus-files/tests/test_files.py`: listing, names, copy/move/delete with every
clash answer, cancel, trash round trips, zip and tar round trips, zip-slip, links and tar escapes
refused, checksums, places (lsblk, GVfs output, a fake `gio mount` answered through a pty with a
right and a wrong password), apps and `mimeapps.list`, the thumbnail cache, the Qt model
(sorting, filter, selection, recursive search, reload on change, trash, a clashing copy job) and
the window in every view with no QML warnings. The Plasma session test checks that folders open
in Files and that Dolphin keeps its name.
