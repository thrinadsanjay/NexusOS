"""Files: listing, copy/move jobs, trash, archives, places, apps, thumbnails, the Qt model and the window."""

from __future__ import annotations

import io
import json
import os
import stat
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from nexus_files import apps, archive, fsops, places, previews, trash  # noqa: E402
from nexus_files.fsops import FileOpError  # noqa: E402

REPO = HERE.parents[2]


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    for var in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_DATA_DIRS", "XDG_CONFIG_DIRS"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "sysdata"))
    monkeypatch.setenv("XDG_CONFIG_DIRS", str(tmp_path / "sysconf"))
    apps._cache = None
    return h


def tree(base: Path, spec: dict) -> None:
    for name, content in spec.items():
        p = base / name
        if isinstance(content, dict):
            p.mkdir(parents=True, exist_ok=True)
            tree(p, content)
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(content if isinstance(content, bytes) else content.encode())


# ------------------------------------------------------------------ listing and names
def test_listing_hides_dotfiles_and_backups_unless_asked(home):
    tree(home, {"a.txt": "1", ".secret": "2", "b.txt~": "3", "Docs": {"x": "y"}})
    names = {e.name for e in fsops.list_dir(home)}
    assert names == {"a.txt", "Docs"}
    names = {e.name for e in fsops.list_dir(home, show_hidden=True)}
    assert {".secret", "b.txt~"} <= names
    docs = next(e for e in fsops.list_dir(home) if e.name == "Docs")
    assert docs.is_dir and docs.children == 1 and docs.size == 0


def test_listing_shows_links_and_survives_dangling_ones(home):
    (home / "target.txt").write_text("hello")
    os.symlink(home / "target.txt", home / "link.txt")
    os.symlink(home / "missing", home / "broken")
    entries = {e.name: e for e in fsops.list_dir(home)}
    assert entries["link.txt"].is_link and entries["link.txt"].size == 5
    assert entries["broken"].is_link and not entries["broken"].is_dir


def test_listing_an_unreadable_folder_says_why(home):
    with pytest.raises(FileOpError, match="no longer exists"):
        fsops.list_dir(home / "gone")


@pytest.mark.parametrize(
    "existing, name, expected",
    [
        ([], "a.txt", "a.txt"),
        (["a.txt"], "a.txt", "a (2).txt"),
        (["a.txt", "a (2).txt"], "a.txt", "a (3).txt"),
        (["photos.tar.gz"], "photos.tar.gz", "photos (2).tar.gz"),
        (["Folder"], "Folder", "Folder (2)"),
        ([".bashrc"], ".bashrc", ".bashrc (2)"),
    ],
)
def test_unique_names(home, existing, name, expected):
    for e in existing:
        (home / e).write_text("")
    assert fsops.unique_name(str(home), name) == expected


@pytest.mark.parametrize("bad", ["", "  ", ".", "..", "a/b", "x\0y", "é" * 200])
def test_names_that_cannot_be_used(bad):
    with pytest.raises(FileOpError):
        fsops.validate_name(bad)


def test_new_folder_file_and_rename(home):
    f = fsops.new_folder(str(home))
    assert Path(f).name == "New folder" and Path(fsops.new_folder(str(home))).name == "New folder (2)"
    t = fsops.new_file(str(home), "notes.txt", b"hi")
    assert Path(t).read_bytes() == b"hi"
    renamed = fsops.rename(t, "ideas.txt")
    assert Path(renamed).name == "ideas.txt" and not Path(t).exists()
    with pytest.raises(FileOpError, match="already exists"):
        fsops.rename(renamed, "New folder")
    assert fsops.rename(renamed, "ideas.txt") == renamed


# ------------------------------------------------------------------ copy, move, delete
def run(kind, sources, dest="", answers=None):
    asked = []

    def ask(c):
        asked.append(c["name"])
        return answers.pop(0) if answers else (fsops.KEEP_BOTH, False)

    job = fsops.Job(kind, [str(s) for s in sources], str(dest), ask=ask)
    job.run()
    return job, asked


def test_copy_a_folder_tree_with_links_and_times(home):
    src = home / "src"
    tree(src, {"a.txt": "A" * 3000, "sub": {"b.bin": os.urandom(2_500_000)}})
    os.symlink("a.txt", src / "link")
    old = time.time() - 86400 * 30
    os.utime(src / "a.txt", (old, old))
    dest = home / "dest"
    dest.mkdir()
    job, asked = run("copy", [src], dest)
    out = dest / "src"
    assert (out / "a.txt").read_text() == "A" * 3000
    assert (out / "sub" / "b.bin").read_bytes() == (src / "sub" / "b.bin").read_bytes()
    assert os.readlink(out / "link") == "a.txt"
    assert abs((out / "a.txt").stat().st_mtime - old) < 1
    assert job.progress.done_bytes == job.progress.total_bytes == 3000 + 2_500_000 + len("a.txt")
    assert job.created == [str(out)] and asked == []
    assert not list(dest.rglob("*.nexus-part"))


def test_copy_into_the_same_folder_keeps_both_without_asking(home):
    (home / "report.pdf").write_text("x")
    _job, asked = run("copy", [home / "report.pdf"], home)
    assert asked == [] and (home / "report (2).pdf").exists()


@pytest.mark.parametrize(
    "choice, expected",
    [(fsops.REPLACE, "new"), (fsops.SKIP, "old"), (fsops.KEEP_BOTH, "old")],
)
def test_name_clash_answers(home, choice, expected):
    (home / "a").mkdir()
    (home / "b").mkdir()
    (home / "a" / "f.txt").write_text("new")
    (home / "b" / "f.txt").write_text("old")
    _job, asked = run("copy", [home / "a" / "f.txt"], home / "b", [(choice, False)])
    assert asked == ["f.txt"] and (home / "b" / "f.txt").read_text() == expected
    assert (home / "b" / "f (2).txt").exists() == (choice == fsops.KEEP_BOTH)


def test_answer_for_the_rest_is_asked_once(home):
    tree(home, {"a": {"1": "n", "2": "n", "3": "n"}, "b": {"1": "o", "2": "o", "3": "o"}})
    srcs = sorted((home / "a").iterdir())
    _job, asked = run("copy", srcs, home / "b", [(fsops.SKIP, True)])
    assert len(asked) == 1 and all((home / "b" / n).read_text() == "o" for n in "123")


def test_replacing_a_folder_merges(home):
    tree(home, {"a": {"Photos": {"new.jpg": "n", "same.jpg": "N"}}, "b": {"Photos": {"old.jpg": "o", "same.jpg": "O"}}})
    run("copy", [home / "a" / "Photos"], home / "b", [(fsops.REPLACE, True)])
    merged = home / "b" / "Photos"
    assert sorted(p.name for p in merged.iterdir()) == ["new.jpg", "old.jpg", "same.jpg"]
    assert (merged / "same.jpg").read_text() == "N"


def test_cancel_from_a_clash_stops_the_job(home):
    tree(home, {"a": {"f": "1"}, "b": {"f": "2"}})
    with pytest.raises(fsops.Cancelled):
        run("copy", [home / "a" / "f"], home / "b", [(fsops.CANCEL, False)])


def test_move_renames_on_the_same_drive(home):
    tree(home, {"a": {"big": "x" * 10}, "b": {}})
    inode = (home / "a" / "big").stat().st_ino
    run("move", [home / "a" / "big"], home / "b")
    assert not (home / "a" / "big").exists() and (home / "b" / "big").stat().st_ino == inode


def test_move_and_copy_refuse_a_folder_into_itself(home):
    tree(home, {"a": {"inner": {}}})
    with pytest.raises(FileOpError, match="inside itself"):
        run("move", [home / "a"], home / "a" / "inner")
    with pytest.raises(FileOpError, match="already here"):
        run("move", [home / "a" / "inner"], home / "a")


def test_cancel_mid_copy_leaves_no_partial_file(home):
    (home / "big.bin").write_bytes(b"\0" * (6 * fsops.CHUNK))
    (home / "out").mkdir()
    job = fsops.Job("copy", [str(home / "big.bin")], str(home / "out"))
    seen = []

    def report(p):
        seen.append(p.done_bytes)
        if p.done_bytes >= 2 * fsops.CHUNK:
            job.cancel.set()

    job.report = report
    job._last_report = -1
    orig = job._tick

    def tick(force=False):
        job._last_report = 0  # report every chunk in the test
        orig(force=True)

    job._tick = tick
    with pytest.raises(fsops.Cancelled):
        job.run()
    assert list((home / "out").iterdir()) == []


def test_delete_permanently(home):
    tree(home, {"gone": {"a": "1", "b": {"c": "2"}}, "file": "x"})
    os.symlink(home / "file", home / "lnk")
    run("delete", [home / "gone", home / "lnk"])
    assert not (home / "gone").exists() and not (home / "lnk").exists() and (home / "file").exists()


def test_friendly_errors():
    import errno

    assert str(fsops.friendly(OSError(errno.ENOSPC, "x"), "/a/b.iso")) == "Not enough space on the drive: b.iso"
    assert "permission" in str(fsops.friendly(PermissionError(errno.EACCES, "x")))


# ------------------------------------------------------------------ trash
def test_trash_and_restore_round_trip(home):
    tree(home, {"Docs": {"a b%.txt": "hello"}})
    item = trash.trash(str(home / "Docs" / "a b%.txt"))
    assert not (home / "Docs" / "a b%.txt").exists()
    info = (trash.home_trash() / "info" / "a b%.txt.trashinfo").read_text()
    assert "Path=" + str(home / "Docs") + "/a%20b%25.txt" in info and "DeletionDate=" in info
    listed = trash.items()
    assert [(i.name, i.original) for i in listed] == [("a b%.txt", str(home / "Docs" / "a b%.txt"))]
    assert trash.count() == 1
    (home / "Docs" / "a b%.txt").write_text("new one")
    back = trash.restore(item)
    assert Path(back).name == "a b% (2).txt" and Path(back).read_text() == "hello"
    assert trash.count() == 0


def test_trash_same_name_twice_and_restore_into_a_missing_folder(home):
    for _ in range(2):
        (home / "x").mkdir(exist_ok=True)
        (home / "x" / "dup.txt").write_text("d")
        trash.trash(str(home / "x" / "dup.txt"))
    names = sorted(Path(i.id).name for i in trash.items())
    assert names == ["dup (2).txt", "dup.txt"]
    os.rmdir(home / "x")
    restored = trash.restore(trash.items()[0].id)
    assert Path(restored).parent == home / "x"


def test_empty_and_delete_from_trash(home):
    for n in ("a", "b", "c"):
        (home / n).write_text(n)
        trash.trash(str(home / n))
    trash.delete(trash.items()[0].id)
    assert trash.count() == 2
    assert trash.empty() == 2 and trash.count() == 0
    assert list((trash.home_trash() / "info").iterdir()) == []


def test_trash_refuses_paths_outside_the_trash(home):
    (home / "keep.txt").write_text("k")
    with pytest.raises(FileOpError):
        trash.delete(str(home / "keep.txt"))
    with pytest.raises(FileOpError):
        trash.restore(str(home / "files" / "keep.txt"))
    assert (home / "keep.txt").exists()


def test_trashing_something_gone(home):
    with pytest.raises(FileOpError, match="no longer exists"):
        trash.trash(str(home / "nope"))


# ------------------------------------------------------------------ archives
def test_zip_and_tar_round_trips(home):
    tree(home, {"Project": {"a.txt": "A", "src": {"b.py": "print(1)"}}, "single.txt": "S"})
    for fmt in ("zip", "tar.gz", "tar.xz"):
        out = archive.compress([str(home / "Project")], str(home), fmt)
        assert out.endswith("Project." + fmt)
        dest = home / ("x-" + fmt)
        dest.mkdir()
        result = archive.extract(out, str(dest))
        assert Path(result) == dest / "Project"  # it already has one folder: no extra level
        assert (dest / "Project" / "src" / "b.py").read_text() == "print(1)"
    one = archive.compress([str(home / "single.txt")], str(home), "zip")
    assert Path(one).name == "single.zip"
    loose = home / "loose"
    loose.mkdir()
    assert Path(archive.extract(one, str(loose))) == loose / "single"  # loose files get a folder


def test_compress_several_items_and_unique_names(home):
    tree(home, {"a": "1", "b": "2"})
    first = archive.compress([str(home / "a"), str(home / "b")], str(home), "zip", "Bundle")
    second = archive.compress([str(home / "a")], str(home), "zip", "Bundle")
    assert Path(first).name == "Bundle.zip" and Path(second).name == "Bundle (2).zip"
    assert sorted(zipfile.ZipFile(first).namelist()) == ["a", "b"]


@pytest.mark.parametrize("evil", ["../escape.txt", "/etc/evil", "a/../../escape.txt"])
def test_zip_slip_is_refused(home, evil):
    bad = home / "bad.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr(evil, "pwned")
    (home / "out").mkdir()
    with pytest.raises(FileOpError, match="Unsafe"):
        archive.extract(str(bad), str(home / "out"))
    assert not (home / "escape.txt").exists() and list((home / "out").iterdir()) == []


def test_zip_symlinks_are_refused(home):
    bad = home / "link.zip"
    info = zipfile.ZipInfo("passwd")
    info.external_attr = 0o120777 << 16
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr(info, "/etc/passwd")
    (home / "out").mkdir()
    with pytest.raises(FileOpError):
        archive.extract(str(bad), str(home / "out"))


def test_tar_escapes_are_refused(home):
    bad = home / "bad.tar.gz"
    with tarfile.open(bad, "w:gz") as t:
        data = b"pwned"
        ti = tarfile.TarInfo("../escape.txt")
        ti.size = len(data)
        t.addfile(ti, io.BytesIO(data))
    (home / "out").mkdir()
    with pytest.raises(FileOpError, match="Unsafe"):
        archive.extract(str(bad), str(home / "out"))
    assert not (home / "escape.txt").exists()


def test_checksums_match_known_values(home):
    (home / "f").write_bytes(b"abc")
    sums = archive.checksums(str(home / "f"), ("md5", "sha1", "sha256", "bogus"))
    assert sums == {
        "md5": "900150983cd24fb0d6963f7d28e17f72",
        "sha1": "a9993e364706816aba3e25717850c26c9cd0d89d",
        "sha256": "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    }


def test_archive_detection():
    assert archive.is_archive("x.tar.gz") and archive.is_archive("X.ZIP") and not archive.is_archive("a.txt")
    assert "zip" in archive.available_formats() and "tar.gz" in archive.available_formats()


# ------------------------------------------------------------------ places
def test_user_dirs_and_quick_access(home):
    for d in ("Desktop", "Downloads", "Documents", "Bilder"):
        (home / d).mkdir()
    (home / ".config").mkdir()
    (home / ".config" / "user-dirs.dirs").write_text(
        'XDG_DESKTOP_DIR="$HOME/Desktop"\nXDG_PICTURES_DIR="$HOME/Bilder"\nXDG_MUSIC_DIR="$HOME/"\n'
    )
    dirs = places.user_dirs()
    assert dirs["PICTURES"] == str(home / "Bilder") and "MUSIC" not in dirs  # $HOME itself isn't a user folder
    qa = places.quick_access({})
    assert [q["name"] for q in qa] == ["Desktop", "Downloads", "Documents", "Pictures"]
    assert qa[3]["icon"] == "folder-pictures"
    s = places.pin({}, str(home / "Desktop"), False)
    s = places.pin(s, "/srv/share", True)
    assert [q["path"] for q in places.quick_access(s)][-1] == "/srv/share"
    assert places.quick_access(s)[-1]["missing"] and str(home / "Desktop") not in s["pinned"]


def test_settings_are_saved_atomically(home):
    places.save_settings({"pinned": ["/a"], "network": [{"uri": "smb://nas/x"}]})
    assert places.load_settings()["pinned"] == ["/a"]
    assert not list(places.config_dir().glob("*.new"))
    (places.config_dir() / "settings.json").write_text("{broken")
    assert places.load_settings() == {}


def test_recent_files_newest_first_and_only_existing(home):
    (home / "a.txt").write_text("a")
    (home / "b.txt").write_text("b")
    xbel = home / ".local" / "share" / "recently-used.xbel"
    xbel.parent.mkdir(parents=True)
    xbel.write_text(
        '<?xml version="1.0"?><xbel version="1.0">'
        f'<bookmark href="file://{home}/a.txt" visited="2026-01-01T10:00:00Z"/>'
        f'<bookmark href="file://{home}/b.txt" visited="2026-02-01T10:00:00.123Z"/>'
        f'<bookmark href="file://{home}/gone.txt" visited="2026-03-01T10:00:00Z"/>'
        '<bookmark href="https://example.invalid/" visited="2026-03-01T10:00:00Z"/></xbel>'
    )
    assert [Path(r["path"]).name for r in places.recent()] == ["b.txt", "a.txt"]


@pytest.mark.parametrize(
    "given, expected",
    [("smb://nas/photos", "smb://nas/photos"), ("\\\\nas\\photos", "smb://nas/photos"),
     ("sftp://me@host/home", "sftp://me@host/home"), ("davs://cloud.example/dav", "davs://cloud.example/dav")],
)  # fmt: skip
def test_network_addresses(given, expected):
    assert places.validate_uri(given) == expected


@pytest.mark.parametrize("bad", ["http://x", "file:///etc", "smb://", "nas/photos", "javascript:alert(1)"])
def test_network_addresses_refused(bad):
    with pytest.raises(FileOpError):
        places.validate_uri(bad)


LSBLK = {"blockdevices": [
    {"name": "nvme0n1", "path": "/dev/nvme0n1", "rm": False, "hotplug": False, "type": "disk", "model": "Fast SSD",
     "size": 512e9, "children": [
        {"name": "p1", "path": "/dev/nvme0n1p1", "fstype": "vfat", "mountpoints": ["/boot/efi"], "type": "part", "size": 1e9},
        {"name": "p2", "path": "/dev/nvme0n1p2", "fstype": "ext4", "mountpoints": ["/"], "type": "part",
         "fssize": 500e9, "fsused": 120e9, "size": 500e9},
        {"name": "p3", "path": "/dev/nvme0n1p3", "fstype": "swap", "mountpoints": ["[SWAP]"], "type": "part"}]},
    {"name": "sda", "path": "/dev/sda", "rm": True, "hotplug": True, "type": "disk", "model": "USB Stick", "size": 64e9,
     "children": [{"name": "sda1", "path": "/dev/sda1", "fstype": "exfat", "label": "TRAVEL", "mountpoints": [None],
                   "type": "part", "size": 64e9}]},
]}  # fmt: skip


def test_drives_from_lsblk(monkeypatch):
    monkeypatch.setattr(places, "_run", lambda argv, **k: subprocess.CompletedProcess(argv, 0, json.dumps(LSBLK), ""))
    d = places.drives()
    assert [x["name"] for x in d] == ["System drive", "TRAVEL"]
    system, usb = d
    assert system["mount"] == "/" and system["detail"] == "380.0 GB free of 500.0 GB" and not system["removable"]
    assert usb["removable"] and usb["mount"] == "" and usb["disk"] == "/dev/sda" and usb["icon"] == "usb"


def test_drive_device_names_are_checked():
    for bad in ("sda1", "/dev/../etc/passwd x", "/dev/sda1;reboot", ""):
        with pytest.raises(FileOpError):
            places.mount_drive(bad)


GIO_LIST = """Volume(0): Pixel 9
  Type: GProxyVolume (GProxyVolumeMonitorMTP)
  activation_root=mtp://Google_Pixel_9_ABC123/
Mount(0): photos on nas -> smb://nas/photos/
  Type: GProxyMount (GProxyVolumeMonitorUDisks2)
Mount(1): Pixel 9 -> mtp://Google_Pixel_9_ABC123/
Mount(2): Some disk -> file:///media/x
"""


def test_gvfs_mounts_and_phones(monkeypatch):
    def fake(argv, **k):
        if argv[:2] == ["gio", "info"]:
            name = argv[-1].split("://")[1].strip("/").replace("/", "_")
            return subprocess.CompletedProcess(argv, 0, f"local path: /run/user/1000/gvfs/{name}\n", "")
        return subprocess.CompletedProcess(argv, 0, GIO_LIST, "")

    monkeypatch.setattr(places, "_run", fake)
    mounts = places.gvfs_mounts()
    assert [(m["kind"], m["uri"]) for m in mounts] == [
        ("network", "smb://nas/photos/"),
        ("phone", "mtp://Google_Pixel_9_ABC123/"),
    ]
    assert mounts[0]["path"] == "/run/user/1000/gvfs/nas_photos"
    assert [p["name"] for p in places.phones()] == ["Pixel 9"]
    net = places.network_places({"network": [{"uri": "smb://nas/photos", "name": "Photos"}, {"uri": "sftp://h/x"}]})
    assert [(n["name"], bool(n["path"])) for n in net] == [("Photos", True), ("sftp://h/x", False)]


def fake_gio(tmp_path: Path, expect_password: str) -> Path:
    """A stand-in for `gio mount` that asks GIO's questions and checks the answers."""
    script = tmp_path / "gio"
    script.write_text(f"""#!/usr/bin/env python3
import sys, os
args = sys.argv[1:]
state = {str(tmp_path / "mounted")!r}
if args[:2] == ["info", "-a"]:
    if os.path.exists(state):
        print("local path: /run/user/1000/gvfs/smb-share:server=nas,share=photos")
    sys.exit(0)
if args[0] == "mount":
    sys.stdout.write("User [me]: "); sys.stdout.flush(); user = sys.stdin.readline().strip()
    sys.stdout.write("Domain [WORKGROUP]: "); sys.stdout.flush(); dom = sys.stdin.readline().strip()
    sys.stdout.write("Password: "); sys.stdout.flush(); pw = sys.stdin.readline().strip()
    if pw != {expect_password!r} or user != "alice" or dom != "HOME":
        print("gio: smb://nas/photos/: Failed to mount Windows share: Permission denied")
        sys.exit(2)
    open(state, "w").close()
    sys.exit(0)
""")
    script.chmod(0o755)
    return script


def test_network_mount_answers_prompts_in_a_pty(tmp_path, monkeypatch):
    fake_gio(tmp_path, "s3cr3t-pass")
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    path = places.mount_uri("smb://nas/photos", "alice", "HOME", "s3cr3t-pass")
    assert path.endswith("share=photos")


def test_wrong_network_password_is_reported_without_echoing_it(tmp_path, monkeypatch):
    fake_gio(tmp_path, "right-one")
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    with pytest.raises(FileOpError) as err:
        places.mount_uri("smb://nas/photos", "alice", "HOME", "hunter2-wrong")
    assert "user name or password is wrong" in str(err.value) and "hunter2" not in str(err.value)


# ------------------------------------------------------------------ apps
def desktop(base: Path, app_id: str, name: str, mimes: str = "", extra: str = "") -> None:
    d = base / "applications"
    d.mkdir(parents=True, exist_ok=True)
    (d / app_id).write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec=true %F\nIcon={name.lower()}\n"
                            f"MimeType={mimes}\n{extra}")  # fmt: skip


def test_apps_for_a_type_default_first(home, tmp_path):
    sysdata = tmp_path / "sysdata"
    desktop(sysdata, "org.kde.kate.desktop", "Kate", "text/plain;")
    desktop(sysdata, "org.kde.okular.desktop", "Okular", "application/pdf;")
    desktop(sysdata, "gedit.desktop", "Gedit", "text/plain;")
    desktop(sysdata, "hidden.desktop", "Hidden", "text/plain;", "NoDisplay=true\n")
    desktop(sysdata, "missing.desktop", "Missing", "text/plain;", "TryExec=/nonexistent/prog\n")
    assert [a.name for a in apps.apps_for(["text/markdown", "text/plain"])] == ["Gedit", "Kate"]
    apps.set_default("text/plain", "org.kde.kate.desktop")
    assert apps.default_for(["text/markdown", "text/plain"]).name == "Kate"
    conf = (home / ".config" / "mimeapps.list").read_text()
    assert "[Default Applications]\ntext/plain=org.kde.kate.desktop;" in conf


def test_set_default_keeps_other_lines(home):
    conf = home / ".config"
    conf.mkdir()
    (conf / "mimeapps.list").write_text("[Added Associations]\nimage/png=gimp.desktop;\n\n[Default Applications]\n"
                                        "text/plain=gedit.desktop;\nimage/png=gwenview.desktop;\n")  # fmt: skip
    apps.set_default("text/plain", "kate.desktop")
    text = (conf / "mimeapps.list").read_text()
    assert "text/plain=kate.desktop;" in text and "gedit" not in text
    assert "image/png=gwenview.desktop;" in text and "image/png=gimp.desktop;" in text


def test_user_entries_hide_system_ones(home, tmp_path):
    desktop(tmp_path / "sysdata", "a.desktop", "System A", "text/plain;")
    desktop(home / ".local" / "share", "a.desktop", "Mine", "text/plain;", "Hidden=true\n")
    apps._cache = None
    assert "a.desktop" not in apps.all_apps()


def test_running_requires_an_executable(home):
    (home / "notes.txt").write_text("x")
    with pytest.raises(FileOpError):
        apps.run_program(str(home / "notes.txt"))


# ------------------------------------------------------------------ previews
@pytest.fixture
def qapp(qt_core_app):
    return qt_core_app  # one Qt application for the whole run (see conftest.py)


def test_thumbnails_follow_the_shared_cache(home, qapp):
    import fixture_home

    pic = home / "p.png"
    fixture_home.picture(pic, 100, 800, 500)
    img = previews.thumbnail(str(pic), "image/png", 128)
    assert img is not None and max(img.width(), img.height()) == 128
    cached = previews.cache_path(str(pic), False)
    assert cached.exists() and stat.S_IMODE(cached.stat().st_mode) == 0o600
    from PySide6.QtGui import QImage

    stored = QImage(str(cached))
    assert stored.text("Thumb::URI") == "file://" + str(pic) and stored.text("Thumb::MTime") == str(
        int(pic.stat().st_mtime)
    )
    # a file that isn't a picture is remembered as failed and not tried again
    bad = home / "bad.png"
    bad.write_text("not a png")
    assert previews.thumbnail(str(bad), "image/png", 128) is None and previews.fail_path(str(bad)).exists()


def test_preview_rules(home):
    assert previews.can_thumbnail("image/png", "/home/x/a.png", 10)
    assert not previews.can_thumbnail("image/png", "/home/x/a.png", previews.MAX_IMAGE + 1)
    assert not previews.can_thumbnail("image/png", "/run/user/1000/gvfs/smb/a.png", 20_000_000)
    assert not previews.can_thumbnail("application/zip", "/a.zip", 10)
    (home / "bin").write_bytes(b"\0\1\2")
    (home / "t.md").write_text("line\n" * 500)
    assert previews.text_head(str(home / "bin")) == "" and previews.text_head(str(home / "t.md")).count("\n") == 119
    assert previews.is_text("text/markdown", 10) and not previews.is_text("image/png", 10)


def test_drawn_icons(qapp):
    for name in ("folder", "image-png", "application-pdf", "text-x-python", "unknown"):
        img = previews.drawn_icon(name, 64, "png")
        assert img.width() == 64 and not img.isNull()


# ------------------------------------------------------------------ the Qt model
def wait_for(cond, timeout=10.0):
    from PySide6.QtCore import QCoreApplication

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QCoreApplication.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_folder_model_sorts_filters_and_selects(home, qapp):
    from nexus_files import backend

    tree(home, {"file10.txt": "x" * 10, "file2.txt": "x" * 2000, "Alpha": {}, "beta": {"deep": {"needle.md": "n"}},
                ".hidden": "h", "zeta.png": "p"})  # fmt: skip
    m = backend.FolderModel()
    m.go(str(home))
    names = [m.get(i)["name"] for i in range(m.rowCount())]
    assert names == ["Alpha", "beta", "file2.txt", "file10.txt", "zeta.png"]  # folders first, natural order
    m.sortBy("size")
    assert [m.get(i)["name"] for i in range(m.rowCount())][2] == "file2.txt"  # biggest first
    m.setSort("name", False)
    m.filter = "FILE"
    assert m.count == 2
    m.filter = ""
    m.showHidden = True
    assert m.rowOf(str(home / ".hidden")) >= 0 and m.count == 7  # .hidden and .local (the trash)
    m.select(0, "single")
    m.select(2, "range")
    assert m.selectionCount == 3
    m.select(1, "toggle")
    assert m.selectionCount == 2
    m.invertSelection()
    m.selectAll()
    assert m.selectionCount == m.count
    m.clearSelection()
    assert m.selectionCount == 0 and m.rowStartingWith("ze") == m.count - 1
    m.search("needle")
    assert wait_for(lambda: not m.busy)
    assert [m.get(i)["name"] for i in range(m.rowCount())] == ["needle.md"] and m.get(0)["location"] == "beta/deep"
    m.search("")
    assert m.count == 7
    row = m.get(m.rowOf(str(home / "file2.txt")))
    assert row["sizeText"] == "2.0 KB" and row["mime"] == "text/plain"  # (type names need /usr/share/mime)


def test_folder_model_reloads_when_the_folder_changes(home, qapp):
    from nexus_files import backend

    m = backend.FolderModel()
    m.go(str(home))
    assert m.count == 0
    (home / "new.txt").write_text("n")
    assert wait_for(lambda: m.count == 1)


def test_trash_view_and_jobs(home, qapp):
    from nexus_files import backend

    files = backend.Files.instance()
    (home / "old.txt").write_text("o")
    files.moveToTrash([str(home / "old.txt")])
    m = backend.FolderModel()
    m.go(backend.TRASH)
    assert m.isTrash and m.count == 1 and m.get(0)["original"] == str(home / "old.txt")
    files.restore([m.get(0)["path"]])
    assert (home / "old.txt").exists() and wait_for(lambda: m.count == 0)

    # a copy that hits a clash asks through the conflict signal
    (home / "a").mkdir()
    (home / "b").mkdir()
    (home / "a" / "f.txt").write_text("new")
    (home / "b" / "f.txt").write_text("old")
    asked, finished = [], []
    files.conflict.connect(lambda job, d: (asked.append(d["name"]), files.answer(job, "replace", False)))
    files.jobFinished.connect(lambda kind, folder, created: finished.append(created))
    files.start("copy", [str(home / "a" / "f.txt")], str(home / "b"))
    assert wait_for(lambda: finished)
    assert asked == ["f.txt"] and (home / "b" / "f.txt").read_text() == "new"
    files.compress([str(home / "a")], "zip", "")
    assert wait_for(lambda: (home / "a.zip").exists() and len(finished) == 2)


def test_formatting():
    from nexus_files.backend import human_date, human_size

    assert [human_size(n) for n in (0, 1, 999, 1000, 1_234_567, 5 * 10**12)] == [
        "0 bytes", "1 byte", "999 bytes", "1.0 KB", "1.2 MB", "5.0 TB"]  # fmt: skip
    now = time.mktime((2026, 12, 24, 15, 0, 0, 0, 0, -1))
    assert human_date(now - 3600, now).startswith("Today ")
    assert human_date(now - 86400, now).startswith("Yesterday ")
    assert human_date(time.mktime((2025, 3, 1, 9, 0, 0, 0, 0, -1)), now) == "1 Mar 2025"


# ------------------------------------------------------------------ the app
def test_command_line_targets(home):
    from nexus_files.app import targets

    assert targets(["file:///tmp/a%20b", "~/Docs", "https://x"]) == ["/tmp/a b", str(home / "Docs")]


@pytest.mark.gui
def test_window_starts_and_every_view_renders_without_qml_warnings(home, tmp_path):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": os.pathsep.join([str(HERE.parent), str(HERE)]),
           "HOME": str(home)}  # fmt: skip
    subprocess.run([sys.executable, "-c", "import fixture_home, pathlib, os; fixture_home.build(pathlib.Path(os.environ['HOME']))"],
                   env=env, check=True, timeout=60)  # fmt: skip
    proc = subprocess.run(
        [sys.executable, "-m", "nexus_files", "--smoke", "--smoke-seconds", "0.6", "--screenshots", str(tmp_path / "shots")],
        env=env, capture_output=True, text=True, timeout=120,
    )  # fmt: skip
    assert proc.returncode == 0, proc.stderr[-2000:]
    report = json.loads(proc.stdout[proc.stdout.index("{") :])
    assert report["qml_warnings"] == [] and report["tabs"] == 1
    assert len(report["screenshots"]) == 9


def test_desktop_entry_and_threads():
    entry = (REPO / "desktop-apps/nexus-files/org.nexusos.Files.desktop").read_text()
    assert "Name=Files\n" in entry and "Exec=nexus-files %U" in entry and "inode/directory" in entry
    assert threading.active_count() >= 1
