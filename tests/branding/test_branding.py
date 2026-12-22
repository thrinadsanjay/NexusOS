"""Branding: OS release metadata, version metadata, design tokens and required assets."""

from __future__ import annotations

import configparser
import json
import sys
import xml.etree.ElementTree as ET

import pytest

from tests.conftest import REPO_ROOT, load_script

validate_branding = load_script("scripts/validation/validate_branding.py")


def test_branding_validator_passes(capsys):
    assert validate_branding.main() == 0, capsys.readouterr().out


@pytest.mark.parametrize(("key", "value"), sorted(validate_branding.REQUIRED_OS_RELEASE.items()))
def test_os_release_identity(key, value):
    data = validate_branding.parse_os_release(REPO_ROOT / "configs/os-release/os-release")
    assert data[key] == value


def test_os_release_keeps_ubuntu_compatibility():
    data = validate_branding.parse_os_release(REPO_ROOT / "configs/os-release/os-release")
    assert data["ID_LIKE"] == "ubuntu debian"
    assert data["UBUNTU_CODENAME"] == data["VERSION_CODENAME"] == "resolute"
    assert data["DEFAULT_HOSTNAME"] == "nexusos"


def test_version_metadata_consistent():
    os_release = validate_branding.parse_os_release(REPO_ROOT / "configs/os-release/os-release")
    release = validate_branding.parse_os_release(REPO_ROOT / "configs/os-release/nexusos-release")
    assert release["NEXUSOS_RELEASE"] == os_release["VERSION_ID"] == "1.0"
    assert release["NEXUSOS_BUILD"] == os_release["BUILD_ID"]
    assert release["NEXUSOS_BASE_CODENAME"] == "resolute"
    # every place carries the changelog version (scripts/release/set-version.py)
    import subprocess

    version = (REPO_ROOT / "packages/nexusos-branding/debian/changelog").read_text().split("(")[1].split(")")[0]
    check = REPO_ROOT / "scripts/release/set-version.py"
    result = subprocess.run([sys.executable, str(check), version, "--check"], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_os_release_does_not_claim_to_be_ubuntu():
    text = (REPO_ROOT / "configs/os-release/os-release").read_text()
    assert "\nID=ubuntu\n" not in text
    comments = " ".join(line.lstrip("# ") for line in text.splitlines() if line.startswith("#"))
    assert "not an official Ubuntu product" in comments


def test_attribution_notice():
    notice = (REPO_ROOT / "packages/nexusos-branding/NOTICE").read_text()
    assert "NOT an official Ubuntu product" in notice
    assert "Canonical" in notice


def test_design_tokens_exact_values():
    tokens = json.loads((REPO_ROOT / "branding/design-tokens.json").read_text())
    assert tokens["color"] == validate_branding.SPEC_COLORS
    assert tokens["brand"] == {
        "name": "NexusOS",
        "edition": "Engineering Edition",
        "tagline": "BUILD. AUTOMATE. DEPLOY.",
    }


@pytest.mark.parametrize("rel", sorted(validate_branding.REQUIRED_SVGS))
def test_required_svg_assets(rel):
    path = REPO_ROOT / "branding" / rel
    assert path.is_file()
    root = ET.parse(path).getroot()
    assert root.tag.endswith("svg")
    assert root.get("viewBox")


def test_wallpapers_are_16_by_9():
    for path in (REPO_ROOT / "branding/wallpapers").glob("*.svg"):
        root = ET.parse(path).getroot()
        assert (root.get("width"), root.get("height")) == ("3840", "2160"), path.name


def test_terminal_assets():
    logo = (REPO_ROOT / "configs/shell/ascii-logo.txt").read_text()
    assert 5 <= len(logo.splitlines()) <= 12
    assert max(len(line) for line in logo.splitlines()) <= 40
    banner = (REPO_ROOT / "configs/shell/nexusos-banner.sh").read_text()
    assert "NEXUSOS_NO_BANNER" in banner and ".hushlogin" in banner
    fastfetch = (REPO_ROOT / "configs/shell/fastfetch/config.jsonc").read_text()
    assert "/usr/share/nexusos/ascii-logo.txt" in fastfetch


def test_kde_color_scheme_uses_tokens():
    colors = (REPO_ROOT / "desktop/color-schemes/Nexus.colors").read_text()
    assert "DecorationFocus=49,198,189" in colors  # accent-primary #31C6BD
    assert "[Colors:View]\nBackgroundAlternate=20,35,40\nBackgroundNormal=11,23,27" in colors
    assert "ColorScheme=Nexus" in colors


def test_panel_layout_is_two_rails_without_tray_or_taskbar():
    layout = (REPO_ROOT / "desktop/panels/org.kde.plasma.desktop-layout.js").read_text()
    import re

    used = set(re.findall(r'addWidget\("([^"]+)"\)', layout))
    upstream = {"org.kde.plasma.kickoff", "org.kde.plasma.notifications"}
    ours = {"org.nexusos.launcher", "org.nexusos.status"}
    assert used == upstream | ours, used
    assert 'railPanel("left")' in layout and 'railPanel("right")' in layout
    assert '"top"' not in layout and '"bottom"' not in layout
    for widget in ours:
        meta = json.loads((REPO_ROOT / "desktop/plasmoids" / widget / "metadata.json").read_text())
        assert meta["KPlugin"]["Id"] == widget and meta["KPackageStructure"] == "Plasma/Applet"
        assert (REPO_ROOT / "desktop/plasmoids" / widget / "contents/ui/main.qml").is_file()


def test_launcher_tools_have_desktop_entries_gated_by_tryexec():
    apps = REPO_ROOT / "packages/nexusos-desktop/applications"
    for name, tryexec in (
        ("org.nexusos.containers.desktop", "docker"),
        # Ollama may run as a Nexus Application (container) with no ollama program on the host;
        # the AI page explains how to install it when it is missing.
        ("org.nexusos.ai-assistant.desktop", "nexus-center"),
        ("org.nexusos.cloud.desktop", "nexus-center"),
    ):
        entry = (apps / name).read_text()
        assert f"TryExec={tryexec}\n" in entry and "Exec=nexus-center --page " in entry
    # the old terminal-only "Nexus AI" entry opens the same page and stays out of the menu
    old_ai = (apps / "org.nexusos.ai.desktop").read_text()
    assert "Exec=nexus-center --page ai\n" in old_ai and "NoDisplay=true\n" in old_ai
    launcher = (REPO_ROOT / "desktop/plasmoids/org.nexusos.launcher/contents/ui/main.qml").read_text()
    for desktop_id in ("org.nexusos.containers", "org.nexusos.ai-assistant", "org.nexusos.cloud", "virt-manager"):
        assert f'"{desktop_id}"' in launcher


def test_creator_credit_is_consistent():
    """One credit, everywhere it is shown: "Crafted by Sanjay"."""
    release = (REPO_ROOT / "configs/os-release/nexusos-release").read_text()
    assert 'NEXUSOS_CREATOR="Sanjay"' in release
    banner = (REPO_ROOT / "configs/shell/nexusos-banner.sh").read_text()
    assert "NEXUSOS_CREATOR" in banner and "Crafted by" in banner
    assert "Crafted by" in (REPO_ROOT / "configs/shell/fastfetch/config.jsonc").read_text()
    assert "crafted by Sanjay" in (REPO_ROOT / "configs/kde/xdg/kcm-about-distrorc").read_text()
    assert "Sanjay" in (REPO_ROOT / "installer/calamares/branding/nexusos/show.qml").read_text()
    for page in ("packages/nexus-cli/debian/nexus.1", "command-center/frontend/nexus-center.1"):
        assert "crafted by Sanjay" in (REPO_ROOT / page).read_text()
    from nexus_core import release

    assert release.DEFAULT_CREATOR == "Sanjay"


def test_launcher_starts_applications_without_kstart():
    # "kstart --application X.desktop" hangs in Plasma 6.6 ('No such service ""') and started
    # nothing: Terminal and Files never opened from the launcher or the rail.
    launcher = (REPO_ROOT / "desktop/plasmoids/org.nexusos.launcher/contents/ui/main.qml").read_text()
    code = "\n".join(line for line in launcher.splitlines() if not line.strip().startswith("//"))
    assert "kstart" not in code
    assert 'setsid -f kioclient exec "$f"' in code and 'setsid -f gtk-launch "$d"' in code


def test_login_screen_is_the_nexus_sddm_theme():
    theme = REPO_ROOT / "desktop/sddm/nexus"
    meta = (theme / "metadata.desktop").read_text()
    assert "Theme-Id=nexus" in meta and "QtVersion=6" in meta and "MainScript=Main.qml" in meta
    qml = (theme / "Main.qml").read_text()
    # only Qt Quick and SDDM's documented context objects: no Plasma/KDE private modules
    imports = [line.split()[1] for line in qml.splitlines() if line.startswith("import ")]
    assert all(i.startswith("QtQuick") for i in imports), imports
    for api in ("sddm.login(", "userModel", "sessionModel", "keyboard.", "onLoginFailed"):
        assert api in qml, api
    for icon in ("icons/power.svg", "icons/restart.svg", "icons/sleep.svg", "icons/arrow-dark.svg"):
        assert icon in qml and (theme / icon).is_file()
    conf = (REPO_ROOT / "configs/sddm/50-nexusos.conf").read_text()
    assert "Current=nexus" in conf and "\nInputMethod=\n" in conf  # no on-screen keyboard over the card
    # a Wayland greeter needs a compositor that is installed; SDDM's default (weston) is not
    ini = configparser.ConfigParser(interpolation=None)
    ini.read_string(conf)
    assert ini["General"]["DisplayServer"] == "wayland"
    assert ini["Wayland"]["CompositorCommand"].startswith("kwin_wayland --drm ")
    # the background and logo come from nexusos-branding, rendered from these masters
    settings = (theme / "theme.conf").read_text()
    assert "/usr/share/wallpapers/NexusOS-Aurora/contents/images/1920x1080.png" in settings
    rules = (REPO_ROOT / "packages/nexusos-branding/debian/rules").read_text()
    assert "aurora:NexusOS-Aurora" in rules and "1920x1080" in rules
    assert (
        "nexusos-logo-horizontal.svg" in settings
        and (REPO_ROOT / "branding/logo/nexusos-logo-horizontal.svg").is_file()
    )
    theme_rules = (REPO_ROOT / "packages/nexusos-theme/debian/rules").read_text()
    assert "usr/share/sddm/themes/$$t" in theme_rules


def test_four_login_screens_share_one_greeter():
    sddm = REPO_ROOT / "desktop/sddm"
    qml = (sddm / "nexus/Main.qml").read_text()
    rules = (REPO_ROOT / "packages/nexusos-theme/debian/rules").read_text()
    layouts = {}
    for tid in ("nexus", "nexus-minimal", "nexus-console", "nexus-spotlight"):
        d = sddm / ("nexus" if tid == "nexus" else f"variants/{tid}")
        meta = (d / "metadata.desktop").read_text()
        assert f"Theme-Id={tid}\n" in meta and "QtVersion=6" in meta and "Screenshot=preview.jpg" in meta
        conf = (d / "theme.conf").read_text()
        layout = next(line.split("=", 1)[1] for line in conf.splitlines() if line.startswith("layout="))
        layouts[tid] = layout
        assert f'"{layout}"' in qml  # the greeter knows the layout
        assert (sddm / "previews" / f"{tid}.jpg").is_file()
        assert tid in rules
    assert sorted(layouts.values()) == ["console", "glass", "minimal", "spotlight"]
    for icon in ("lock", "eye", "plus", "shield", "arrow-dark"):
        assert f"icons/{icon}.svg" in qml and (sddm / f"nexus/icons/{icon}.svg").is_file()


def test_lock_screen_matches_the_login_screen():
    rc = (REPO_ROOT / "configs/kde/xdg/kscreenlockerrc").read_text()
    assert "WallpaperPlugin=org.kde.image" in rc and "Image=/usr/share/wallpapers/NexusOS-Aurora/" in rc


def test_single_build_command_runs_every_step(tmp_path):
    import subprocess

    script = REPO_ROOT / "scripts/nexusos-build"
    link = tmp_path / "nexusos-build"
    link.symlink_to(script)  # as installed in /usr/local/bin: finds the checkout through the link
    out = subprocess.run(
        [str(link), "--dry-run", "--test", "encrypted"], cwd=tmp_path, capture_output=True, text=True, check=True
    ).stdout
    order = [
        "scripts/development/test-in-container.sh -q tests --deselect",  # host Python not used
        "scripts/package/build-calamares.sh",
        "scripts/package/build-in-container.sh",
        "test-in-container.sh -q tests/packages/test_debian.py::test_built_debs",  # the new packages
        "iso/production/build.sh --out",
        "scripts/validation/iso-install-test.sh",
    ]
    positions = [out.index(cmd) for cmd in order]
    assert positions == sorted(positions), out
    assert "--quick" in out and "--scenario encrypted" in out
    bad = subprocess.run([str(link), "--only", "nonsense"], capture_output=True, text=True)
    assert bad.returncode == 2 and "unknown step" in bad.stderr


def test_rails_dodge_windows_for_new_and_existing_users():
    layout = (REPO_ROOT / "desktop/panels/org.kde.plasma.desktop-layout.js").read_text()
    assert 'panel.hiding = "dodgewindows"' in layout and 'hiding = "none"' not in layout
    update = (REPO_ROOT / "desktop/panels/updates/nexusos-rails-dodge-windows.js").read_text()
    # only the NexusOS rails change: other panels a user added keep their own setting
    assert 'widgets("org.nexusos.launcher")' in update and 'widgets("org.nexusos.status")' in update
    assert 'panel.hiding = "dodgewindows"' in update
    rules = (REPO_ROOT / "packages/nexusos-theme/debian/rules").read_text()
    assert "shells/org.kde.plasma.desktop/contents/updates/nexusos-rails-dodge-windows.js" in rules


def test_launcher_lists_open_applications_with_window_previews():
    base = REPO_ROOT / "desktop/plasmoids/org.nexusos.launcher/contents"
    config = (base / "config/main.xml").read_text()
    # off by default: only the lower launcher of the left rail lists open applications
    assert '<entry name="showRunning" type="Bool"><default>false</default>' in config
    assert '<entry name="runningSkip" type="StringList"><default>logo,home</default>' in config
    layout = (REPO_ROOT / "desktop/panels/org.kde.plasma.desktop-layout.js").read_text()
    assert 'tools.writeConfig("showRunning", true)' in layout
    assert 'head.writeConfig("showRunning"' not in layout
    # existing desktops: a one-time update turns it on for the launcher ending in "more"
    update = (REPO_ROOT / "desktop/panels/updates/nexusos-launcher-running-apps.js").read_text()
    assert 'widgets("org.nexusos.launcher")' in update and 'writeConfig("showRunning", true)' in update
    rules = (REPO_ROOT / "packages/nexusos-theme/debian/rules").read_text()
    assert "contents/updates/nexusos-launcher-running-apps.js" in rules

    main = (base / "ui/main.qml").read_text()
    rail = (base / "ui/Rail.qml").read_text()
    previews = (base / "ui/WindowPreviews.qml").read_text()
    thumb = (base / "ui/Thumbnail.qml").read_text()
    # Wayland reports desktop ids, X11 window classes: both match a shortcut
    assert "function appKeys(" in main and "LauncherUrlWithoutIcon" in main
    # the widget-wide tooltip would hide every icon's own tooltip
    assert 'toolTipMainText: ""' in main
    # one shared previews item, used as the tooltip of every running icon; parentless, so it is
    # never drawn inside the panel itself (only inside the tooltip window)
    assert "readonly property WindowPreviews previews: WindowPreviews {}" in rail and "mainItem: previews" in rail
    assert "WindowPreviews { id: previews }" not in rail and "visible: parent !== null" in previews
    assert "Plasmoid.configuration.showRunning" in rail
    # live pictures through KWin screencasting, loaded by file so a missing PipeWire module
    # only costs the picture, and only while the tooltip is on screen
    assert "ScreencastingRequest" in thumb and "PipeWireSourceItem" in thumb
    assert 'source: "Thumbnail.qml"' in previews and "previews.shown" in previews
    assert "org.kde.pipewire" not in previews and "org.kde.pipewire" not in rail
    # "Keep on panel" looks the .desktop file up instead of trusting an X11 window class
    assert 'run("pin"' in main and "StartupWMClass" in main


# --------------------------------------------------------------------------- Colors & Themes looks
THEME_LOOKS = [
    # id, name, colour scheme, style/sound id, icon theme, dark
    ("nexus", "Nexus", "Nexus", "nexus", "Nexus", True),
    ("midnight", "Nexus Midnight", "NexusMidnight", "nexus-midnight", "Nexus-Midnight", True),
    ("light", "Nexus Light", "NexusLight", "nexus-light", "Nexus-Light", False),
]


def _ini(path):
    sections, current = {}, None
    for line in path.read_text().splitlines():
        if line.startswith("["):
            current = sections.setdefault(line, {})
        elif "=" in line and current is not None:
            key, value = line.split("=", 1)
            current[key] = value
    return sections


@pytest.mark.parametrize(("vid", "name", "scheme", "style", "icons", "dark"), THEME_LOOKS)
def test_each_look_fills_every_colors_and_themes_page(vid, name, scheme, style, icons, dark):
    desktop = REPO_ROOT / "desktop"
    lnf = desktop / f"global-theme/org.nexusos.{vid}.desktop"
    meta = json.loads((lnf / "metadata.json").read_text())
    assert meta["KPackageStructure"] == "Plasma/LookAndFeel"
    assert meta["KPlugin"]["Id"] == f"org.nexusos.{vid}.desktop" and meta["KPlugin"]["Name"] == name
    defaults = _ini(lnf / "contents/defaults")
    # the Global Theme applies the matching entry of every other page
    assert defaults["[kdeglobals][General]"]["ColorScheme"] == scheme
    assert defaults["[kdeglobals][KDE]"]["widgetStyle"] == "Breeze"  # Qt styles are compiled
    assert defaults["[kdeglobals][Icons]"]["Theme"] == icons
    assert defaults["[kdeglobals][Sounds]"]["Theme"] == style
    assert defaults["[plasmarc][Theme]"]["name"] == style
    assert defaults["[kcminputrc][Mouse]"]["cursorTheme"] == f"{icons}-cursors"
    assert defaults["[kwinrc][org.kde.kdecoration2]"] == {
        "library": "org.kde.kwin.aurorae",
        "theme": f"__aurorae__svg__{style}",
    }
    assert defaults["[KSplash]"]["Theme"] == f"org.nexusos.{vid}.desktop"
    assert "property int stage" in (lnf / "contents/splash/Splash.qml").read_text()
    for preview in ("preview.svg", "splash.svg"):
        ET.parse(lnf / "previews" / preview)
    # Colors
    colors = _ini(desktop / f"color-schemes/{scheme}.colors")
    assert colors["[General]"]["Name"] == name
    # Plasma Style: Breeze shapes in the look's colours
    plasma = desktop / f"plasma-styles/{style}"
    assert json.loads((plasma / "metadata.json").read_text())["KPlugin"]["Id"] == style
    assert (plasma / "colors").read_text() == (desktop / f"color-schemes/{scheme}.colors").read_text()
    assert "FallbackTheme=default" in (plasma / "plasmarc").read_text()
    # Window Decorations: Aurorae needs metadata.desktop besides metadata.json
    deco = desktop / f"window-decorations/{style}"
    assert "X-KDE-PluginInfo-Name=" + style in (deco / "metadata.desktop").read_text()
    assert (deco / f"{style}rc").is_file()
    for svg in ("decoration", "close", "maximize", "restore", "minimize"):
        ET.parse(deco / f"{svg}.svg")
    # Icons: the Nexus category icons over Breeze (Dark)
    index = _ini(desktop / f"icons/{icons}/index.theme")["[Icon Theme]"]
    assert index["Inherits"] in ("breeze-dark,hicolor", "breeze,hicolor")
    assert index["Inherits"].startswith("breeze-dark") == dark
    assert len(list((desktop / f"icons/{icons}/categories").glob("*.svg"))) == 16
    # Cursors: original SVG sources, every name in cursors.list has its artwork
    cursors = desktop / f"cursors/{icons}-cursors"
    assert "Inherits=breeze_cursors" in (cursors / "index.theme").read_text()
    entries = [ln.split() for ln in (cursors / "cursors.list").read_text().splitlines() if not ln.startswith("#")]
    names = {e[0] for e in entries}
    assert {"default", "pointer", "text", "wait", "not-allowed", "ns-resize", "ew-resize"} <= names
    aliases = {a for e in entries for a in e[4:]}
    assert {"left_ptr", "hand2", "xterm", "watch", "fleur"} <= aliases and not aliases & names
    for name_, _x, _y, frames, *_ in entries:
        if int(frames) == 1:
            assert (cursors / f"svg/{name_}.svg").is_file()
        else:
            assert len(list((cursors / "svg").glob(f"{name_}-*.svg"))) == int(frames)
    # System Sounds: falls back to Ocean for events without a Nexus sound
    sounds = desktop / f"sounds/{style}"
    assert "Inherits=ocean,freedesktop" in (sounds / "index.theme").read_text()
    notes = json.loads((sounds / "notes.json").read_text())
    assert {"desktop-login", "bell", "dialog-warning", "message-new-instant"} <= set(notes["sounds"])


def test_theme_looks_are_packaged():
    rules = (REPO_ROOT / "packages/nexusos-theme/debian/rules").read_text()
    control = (REPO_ROOT / "packages/nexusos-theme/debian/control").read_text()
    assert "VARIANTS := nexus midnight light" in rules
    assert "STYLES := nexus nexus-midnight nexus-light" in rules
    assert "usr/share/plasma/desktoptheme/$$s" in rules and "usr/share/aurorae/themes/$$s" in rules
    assert "cursors/build-cursors.sh" in rules and "sounds/synth-sounds.py" in rules and "oggenc" in rules
    # cursors and sounds are built from source at package time; no rendered binaries in Git
    for dep in ("x11-apps", "vorbis-tools", "python3:any", "librsvg2-bin"):
        assert dep in control.split("Package:")[0]
    for dep in ("kwin-style-aurorae", "breeze-cursor-theme", "ocean-sound-theme"):
        assert dep in control.split("Package:")[1]


def test_sound_synth_writes_wav_files(tmp_path):
    synth = load_script("desktop/sounds/synth-sounds.py")
    spec = json.loads((REPO_ROOT / "desktop/sounds/nexus/notes.json").read_text())
    spec["sounds"] = {"bell": spec["sounds"]["bell"]}
    src = tmp_path / "notes.json"
    src.write_text(json.dumps(spec))
    assert synth.main(["synth", str(src), str(tmp_path / "out")]) == 0
    import wave

    with wave.open(str(tmp_path / "out/bell.wav")) as w:
        assert w.getnchannels() == 2 and w.getframerate() == 44100 and w.getnframes() > 20000


def test_raster_check_works_without_git(monkeypatch, capsys):
    """Package builds and the publish job can run outside a Git checkout."""
    real_run = validate_branding.subprocess.run

    def no_git(cmd, *args, **kwargs):
        if cmd[:2] == ["git", "ls-files"]:
            return validate_branding.subprocess.CompletedProcess(cmd, 128, "", "not a git repository")
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(validate_branding.subprocess, "run", no_git)
    report = validate_branding.Report()
    validate_branding.check_no_rasters(report)
    assert report.failures == 0, capsys.readouterr().out
