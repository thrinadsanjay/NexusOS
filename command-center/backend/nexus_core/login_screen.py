"""Login screen (SDDM greeter) choice: the four NexusOS themes and which one SDDM uses.

Reading needs no privileges (SDDM's configuration is world-readable). Changing it is the
admin operation ``login.theme`` (nexus_agent.ops), which writes
``/etc/sddm.conf.d/60-nexusos-login-theme.conf`` and corrects ``Current=`` in any file SDDM
reads after it (KDE's ``kde_settings.conf``, ``/etc/sddm.conf``), so the choice takes effect.
SDDM is not restarted: the new screen shows at the next sign-in or after a restart.
"""

from __future__ import annotations

import configparser
from pathlib import Path

from pydantic import BaseModel

from nexus_core.errors import ValidationError


class LoginTheme(BaseModel):
    id: str
    name: str
    description: str
    preview: str = ""  # file path of the preview picture, "" when not installed
    installed: bool = False


THEMES: dict[str, tuple[str, str]] = {
    "nexus": ("Aurora Glass", "Aurora landscape, a large clock and a frosted sign-in card on the left."),
    "nexus-minimal": ("Centered Minimal", "Blurred landscape; clock, picture and password in the centre."),
    "nexus-console": ("Engineering Console", "Account list and sign-in panel; wallpaper with a system card."),
    "nexus-spotlight": ("User Spotlight", "Status bar; accounts side by side, the selected one enlarged."),
}
DEFAULT = "nexus"

THEMES_DIR = Path("/usr/share/sddm/themes")
SYSTEM_DROPINS = Path("/usr/lib/sddm/sddm.conf.d")
DROPINS = Path("/etc/sddm.conf.d")
MAIN_CONF = Path("/etc/sddm.conf")
NEXUS_DROPIN = "60-nexusos-login-theme.conf"
REPO_PREVIEWS = Path(__file__).resolve().parents[3] / "desktop" / "sddm" / "previews"


def validate_id(theme: str) -> str:
    if theme not in THEMES:
        raise ValidationError(f"unknown login screen {theme!r}", hint="choose one of: " + ", ".join(THEMES))
    return theme


def config_files() -> list[Path]:
    """SDDM's configuration in the order it reads it; a later file wins."""
    files: list[Path] = []
    for d in (SYSTEM_DROPINS, DROPINS):
        if d.is_dir():
            files += sorted(p for p in d.iterdir() if p.suffix == ".conf" and p.is_file())
    if MAIN_CONF.is_file():
        files.append(MAIN_CONF)
    return files


def theme_setting(path: Path) -> str | None:
    """``[Theme] Current=`` of one file (None when it does not set it)."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, configparser.Error):
        return None
    value = parser.get("Theme", "Current", fallback=None)
    return value.strip() if value is not None else None


def effective() -> tuple[str, Path | None]:
    """(theme SDDM uses, the file that sets it); SDDM's built-in default when none does."""
    current, source = "", None
    for path in config_files():
        value = theme_setting(path)
        if value is not None:
            current, source = value, path
    return current, source


def set_theme_key(text: str, theme: str) -> str:
    """*text* (an SDDM ini file) with ``[Theme] Current=`` set to *theme*; other lines unchanged."""
    out, section, done = [], "", False
    lines = text.splitlines(keepends=True)
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("["):
            if section == "[Theme]" and not done:
                out.append(f"Current={theme}\n")
                done = True
            section = stripped
        elif section == "[Theme]" and stripped.split("=", 1)[0].strip() == "Current" and not done:
            out.append(f"Current={theme}\n")
            done = True
            continue
        out.append(line)
    if not done:
        if section == "[Theme]":
            if out and not out[-1].endswith("\n"):
                out[-1] += "\n"
            out.append(f"Current={theme}\n")
        else:
            if out and not out[-1].endswith("\n"):
                out[-1] += "\n"
            out.append(f"\n[Theme]\nCurrent={theme}\n")
    return "".join(out)


def preview_path(theme: str) -> str:
    for candidate in (THEMES_DIR / theme / "preview.jpg", REPO_PREVIEWS / f"{theme}.jpg"):
        if candidate.is_file():
            return str(candidate)
    return ""


def catalog() -> list[LoginTheme]:
    return [
        LoginTheme(
            id=tid,
            name=name,
            description=desc,
            preview=preview_path(tid),
            installed=(THEMES_DIR / tid / "Main.qml").is_file(),
        )
        for tid, (name, desc) in THEMES.items()
    ]


def status() -> dict:
    current, source = effective()
    return {
        "current": current,
        "source": str(source) if source else "",
        "themes": [t.model_dump() for t in catalog()],
    }


def set_theme(theme: str) -> dict:
    """Ask the privileged agent to switch (password box / polkit)."""
    from nexus_core import agent_client

    theme = validate_id(theme)
    return agent_client.call("login.theme", {"theme": theme}, label=f"Login screen: {THEMES[theme][0]}")
