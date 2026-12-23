"""Which downloads need a warning before they are kept."""

from __future__ import annotations

from pathlib import PurePosixPath

PROGRAMS = {
    ".exe": "Windows program", ".msi": "Windows installer", ".bat": "Windows script", ".cmd": "Windows script",
    ".scr": "Windows screen saver (a program)", ".com": "Windows program", ".ps1": "PowerShell script",
    ".vbs": "Windows script", ".js": "script", ".jse": "script", ".wsf": "Windows script", ".hta": "HTML application",
    ".jar": "Java program", ".sh": "shell script", ".run": "Linux installer", ".bin": "program",
    ".appimage": "Linux program", ".deb": "software package", ".rpm": "software package", ".apk": "Android app",
    ".dmg": "macOS disk image", ".pkg": "macOS installer", ".desktop": "launcher", ".py": "Python script",
    ".lnk": "Windows shortcut", ".reg": "Windows registry file", ".dll": "Windows library", ".so": "library",
}  # fmt: skip
ARCHIVE_DOUBLE = {".pdf", ".doc", ".docx", ".jpg", ".png", ".txt", ".mp4", ".mp3", ".xls", ".xlsx"}


def assess(filename: str, url: str = "", page_url: str = "") -> str:
    """ "" when the file is ordinary, otherwise a short reason shown in the downloads panel."""
    name = PurePosixPath(filename).name
    suffixes = [s.lower() for s in PurePosixPath(name).suffixes]
    ext = suffixes[-1] if suffixes else ""
    if ext in PROGRAMS:
        if len(suffixes) >= 2 and suffixes[-2] in ARCHIVE_DOUBLE:
            return f"Looks like a {suffixes[-2][1:].upper()} but is a {PROGRAMS[ext]}"
        source = "an insecure (http) link" if url.startswith("http://") else "the web"
        return f"{PROGRAMS[ext].capitalize()} from {source}: open it only if you trust the site"
    if url.startswith("http://") and not url.startswith(
        ("http://localhost", "http://127.", "http://192.168.", "http://10.")
    ):
        return "Downloaded over an insecure connection (http): it could have been changed on the way"
    return ""
