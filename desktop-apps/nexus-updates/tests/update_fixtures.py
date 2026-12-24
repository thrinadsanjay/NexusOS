"""Sample update data for tests, screenshots and the --harness driver."""

from __future__ import annotations

from nexus_core.models import UpgradablePackage


def pkg(name, old, new, origin="Ubuntu:26.04/resolute-updates [amd64]", security=False):
    return UpgradablePackage(name=name, current_version=old, candidate_version=new, origin=origin, security=security)


SEC = "Ubuntu:26.04/resolute-security [amd64]"
UPGRADABLE = [
    pkg("openssl", "3.5.1-1ubuntu1.1", "3.5.1-1ubuntu1.2", SEC, True),
    pkg("libssl3t64", "3.5.1-1ubuntu1.1", "3.5.1-1ubuntu1.2", SEC, True),
    pkg("linux-image-generic", "6.18.9.12", "6.18.12.14", SEC, True),
    pkg("linux-modules-6.18.12-14-generic", "", "6.18.12-14.14", SEC, True),
    pkg("nexus-browser", "1.0.2", "1.0.3", "NexusOS:stable/stable [amd64]"),
    pkg("libc6", "2.42-0ubuntu3", "2.42-0ubuntu3.1"),
    pkg("mesa-vulkan-drivers", "25.2.1-1", "25.2.3-1"),
    pkg("pipewire", "1.4.7-1", "1.4.9-1"),
]
META = {
    "openssl": {"size": 1_400_000, "source": "openssl"},
    "libssl3t64": {"size": 1_700_000, "source": "openssl"},
    "linux-image-generic": {"size": 12_000, "source": "linux-meta"},
    "linux-modules-6.18.12-14-generic": {"size": 118_000_000, "source": "linux"},
    "nexus-browser": {"size": 24_000_000, "source": "nexus-browser"},
    "libc6": {"size": 3_200_000, "source": "glibc"},
    "mesa-vulkan-drivers": {"size": 14_000_000, "source": "mesa"},
    "pipewire": {"size": 900_000, "source": "pipewire"},
}
FLATPAK = [["org.gimp.GIMP", "GIMP", "3.0.6", "41.2 MB", "app/org.gimp.GIMP/x86_64/stable"]]
FLATPAK_INSTALLED = {"org.gimp.GIMP": "3.0.4"}
FWUPD = {
    "Devices": [
        {
            "Name": "System Firmware",
            "DeviceId": "a" * 40,
            "Version": "1.14",
            "Flags": ["updatable", "needs-reboot"],
            "Releases": [
                {"Version": "1.16", "Size": 27_000_000, "Description": "<p>Fixes:</p><ul><li>Sleep on AC</li></ul>"}
            ],
        },
        {"Name": "No id", "DeviceId": "../../x", "Releases": [{"Version": "2"}]},
    ]
}


class App:
    def __init__(self, name, version):
        self.name, self.version = name, version


def items():
    """Every source's rows, as the controller holds them."""
    from nexus_updates import sources

    rows = sources.apt_rows(UPGRADABLE, META)
    rows += sources.flatpak_rows(FLATPAK, FLATPAK_INSTALLED)
    rows += sources.fwupd_rows(FWUPD)
    rows += sources.nexus_rows({"nextcloud": App("Nextcloud", "29.0.6")}, {"nextcloud": "29.0.4"})
    return rows
