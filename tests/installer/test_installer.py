"""Installer (Calamares) and boot (Plymouth, GRUB) configuration invariants."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CAL = ROOT / "installer" / "calamares"


def _yaml(path: Path):
    return yaml.safe_load(path.read_text())


def test_calamares_yaml_parses_and_instances_have_configs():
    settings = _yaml(CAL / "settings.conf")
    shared = {  # shipped by calamares-settings-ubuntu-common-data
        "shellprocess_before_bootloader_kerncopy.conf",
        "before_bootloader_context.conf",
        "shellprocess_logs.conf",
        "shellprocess_bug-LP#1829805.conf",
        "shellprocess_fixconkeys_part1.conf",
        "shellprocess_fixconkeys_part2.conf",
        "shellprocess_rmcdrom.conf",
    }
    for inst in settings["instances"]:
        assert inst["config"] in shared or (CAL / "modules" / inst["config"]).exists(), inst
    for conf in (CAL / "modules").glob("*.conf"):
        _yaml(conf)
    assert settings["branding"] == "nexusos" and (CAL / "branding" / "nexusos" / "branding.desc").exists()


# Modules installed on the image: the `calamares` package (3.3) plus
# calamares-settings-ubuntu-common-data. Anything else (e.g. Ubuntu's automirror, which needs
# calamares-settings-ubuntu-common) stops the installer at start-up with
# "Calamares Initialization Failed".
CALAMARES_MODULES = {
    "bootloader",
    "contextualprocess",
    "displaymanager",
    "finished",
    "fstab",
    "grubcfg",
    "hwclock",
    "initramfs",
    "initramfscfg",
    "keyboard",
    "locale",
    "localecfg",
    "luksbootkeyfile",
    "machineid",
    "mount",
    "networkcfg",
    "packages",
    "partition",
    "nexusstorage",  # built into the NexusOS Calamares package (installer/calamares/modules-src)
    "plymouthcfg",
    "shellprocess",
    "summary",
    "umount",
    "unpackfs",
    "users",
    "welcomeq",  # QML welcome page: installer/calamares/branding/nexusos/welcomeq.qml
}


def test_every_sequence_module_is_installed_on_the_image():
    settings = _yaml(CAL / "settings.conf")
    ids = {f"{i['module']}@{i['id']}" for i in settings["instances"]}
    for step in settings["sequence"]:
        for name in next(iter(step.values())):
            module = name.split("@")[0]
            assert module in CALAMARES_MODULES, f"{name}: module not on the image"
            if "@" in name:
                assert name in ids, f"{name}: no matching instance"


def test_partition_layout_is_complete_and_works_on_mbr_disks():
    # Calamares discards a layout whose entries lack name or size (erase installs then got no
    # root partition and failed in rsync). MBR tables cannot store names: our Calamares patch
    # leaves them out there instead.
    layout = _yaml(CAL / "modules" / "partition.conf")["partitionLayout"]
    assert layout and all(part.get("name") and part.get("size") for part in layout)
    assert layout[-1]["mountPoint"] == "/" and layout[-1]["size"] == "100%"
    patch = (CAL / "patches" / "nexusos-default-layout.patch").read_text()
    assert "PartitionLayout.cpp" in patch and "tableHasNames ? entry.partLabel : QString()" in patch


def test_guided_erase_never_targets_a_volume_group():
    # A "nexus" volume group from an earlier installation sorted before the disk and "Erase disk"
    # tried to create a partition table on it.
    patch = (CAL / "patches" / "nexusos-default-layout.patch").read_text()
    assert "ChoicePage.cpp" in patch and "nexusDisksOnly( m_drivesCombo" in patch
    assert "Device::Type::LVM_Device" in patch


def test_install_sequence_shows_partitioning_before_anything_is_written():
    seq = _yaml(CAL / "settings.conf")["sequence"]
    assert list(seq[0]) == ["show"] and "summary" in seq[0]["show"]
    assert seq[0]["show"].index("nexusstorage") < seq[0]["show"].index("summary")
    execs = seq[1]["exec"]
    assert execs[0] == "nexusstorage" and execs.index("unpackfs") > execs.index("mount")
    assert "bootloader" in execs and execs[-1] == "umount"


def test_first_account_is_the_sudo_administrator():
    users = _yaml(CAL / "modules" / "users.conf")
    assert users["sudoersGroup"] == "sudo" and "sudo" in users["defaultGroups"] and "adm" in users["defaultGroups"]
    assert users["setRootPassword"] is False and users["allowWeakPasswords"] is False
    assert users["passwordRequirements"]["minLength"] >= 8


def test_encryption_is_offered_and_efi_identity_stays_ubuntu():
    part = _yaml(CAL / "modules" / "partition.conf")
    assert part["enableLuksAutomatedPartitioning"] is True and part["luksGeneration"] == "luks2"
    brand = _yaml(CAL / "branding" / "nexusos" / "branding.desc")
    assert brand["strings"]["bootloaderEntryName"] == "Ubuntu"  # Canonical-signed GRUB looks in /EFI/ubuntu
    cfg = ROOT / "configs" / "grub" / "50-nexusos.cfg"
    read = 'set -e; . "$1"; printf "%s" "$GRUB_DISTRIBUTOR"'
    # grub-install reads it in a plain shell: the EFI directory stays /EFI/ubuntu
    assert (
        subprocess.run(["sh", "-c", read, "sh", str(cfg)], capture_output=True, text=True, check=True).stdout
        == "Ubuntu"
    )
    # grub-mkconfig (update-grub) sets $self: the boot menu says NexusOS
    mkconfig = subprocess.run(
        ["sh", "-c", "self=grub-mkconfig; " + read, "sh", str(cfg)], capture_output=True, text=True, check=True
    ).stdout
    assert mkconfig == "NexusOS"


def test_boot_menu_colours_and_text_splash_are_nexusos():
    theme = ROOT / "configs" / "grub" / "06_nexusos_theme"
    assert os.access(theme, os.X_OK)
    out = subprocess.run(["sh", str(theme)], capture_output=True, text=True, check=True).stdout
    assert "menu_color_normal=white/black" in out and "menu_color_highlight=black/cyan" in out
    text = (ROOT / "boot" / "plymouth" / "nexusos-text" / "nexusos-text.plymouth").read_text()
    assert "ModuleName=ubuntu-text" in text and "title=NexusOS" in text and "0x2c001e" not in text
    postinst = (ROOT / "packages" / "plymouth-theme-nexusos" / "debian" / "postinst").read_text()
    assert "text.plymouth" in postinst and "nexusos-text.plymouth 150" in postinst


def test_installed_system_drops_installer_and_live_tools():
    ops = _yaml(CAL / "modules" / "packages.conf")["operations"]
    removed = next(o["remove"] for o in ops if "remove" in o)
    for pkg in ("calamares", "calamares-settings-nexusos", "casper"):
        assert pkg in removed
    finalize = _yaml(CAL / "modules" / "shellprocess_nexusos_finalize.conf")["script"]
    assert any("userdel" in s["command"] and "nexus-live" in s["command"] for s in finalize)


def test_live_launcher_refuses_outside_the_live_session():
    script = (ROOT / "installer" / "live" / "nexusos-install").read_text()
    assert "boot=casper" in script and "calamares" in script
    helper = (ROOT / "installer" / "live" / "nexusos-live-setup").read_text()
    commands = [line for line in helper.splitlines() if line.strip() and not line.startswith("#")]
    assert commands[0] == 'grep -qw "boot=casper" /proc/cmdline 2>/dev/null || exit 0'  # first thing it does
    assert "Autolock false" in helper and "TurnOffDisplayWhenIdle false" in helper


def test_plymouth_frames_are_generated(tmp_path):
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "boot/plymouth/generate-frames.py"),
            str(ROOT / "branding/design-tokens.json"),
            str(tmp_path),
            "12",
        ],
        check=True,
    )
    assert len(list(tmp_path.glob("animation-*.svg"))) == 12 == len(list(tmp_path.glob("throbber-*.svg")))
    assert "#31C6BD" in (tmp_path / "animation-0001.svg").read_text()
    theme = (ROOT / "boot/plymouth/nexusos/nexusos.plymouth").read_text()
    assert "ModuleName=two-step" in theme and "ImageDir=/usr/share/plymouth/themes/nexusos" in theme


def _lvm_tool():
    import importlib.machinery
    import importlib.util

    loader = importlib.machinery.SourceFileLoader("nexusos_lvm_layout", str(ROOT / "installer/live/nexusos-lvm-layout"))
    spec = importlib.util.spec_from_loader("nexusos_lvm_layout", loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules["nexusos_lvm_layout"] = module  # dataclasses look the module up
    loader.exec_module(module)
    return module


def test_lvm_layout_plan_uefi_and_bios():
    tool = _lvm_tool()
    plan = tool.plan_layout("/dev/sda", 100 * 1024, efi=True, fs="xfs", ram_mib=4096)
    assert plan.table == "gpt"
    assert [(p.name, p.mount) for p in plan.partitions] == [("efi", "/boot/efi"), ("boot", "/boot"), ("lvm", "")]
    lvs = {lv.name: lv for lv in plan.logical_volumes}
    assert lvs["swap"].size_mib == 4096 and lvs["root"].fs == "xfs" and lvs["root"].mount == "/"
    assert lvs["root"].size_mib >= 30 * 1024 and plan.vg_free_mib > 0  # room left for /home, /var, ...
    used = sum(p.size_mib for p in plan.partitions) + plan.pv_size_mib
    assert used <= 100 * 1024
    assert plan.pv_size_mib - 4 == sum(lv.size_mib for lv in plan.logical_volumes) + plan.vg_free_mib

    bios = tool.plan_layout("/dev/vda", 25 * 1024, efi=False, fs="ext4", ram_mib=16384, swap_gib=0)
    assert bios.table == "msdos" and [p.name for p in bios.partitions] == ["boot", "lvm"]
    assert [lv.name for lv in bios.logical_volumes] == ["root"]  # swap 0 = none
    assert bios.logical_volumes[0].size_mib + bios.vg_free_mib == bios.pv_size_mib - 4


def test_lvm_layout_sfdisk_scripts():
    tool = _lvm_tool()
    bios = tool.sfdisk_script(tool.plan_layout("/dev/vda", 40 * 1024, efi=False, fs="xfs", ram_mib=4096))
    assert bios.splitlines()[0] == "label: dos"  # sfdisk rejects "msdos" ("unsupported command")
    assert bios.splitlines()[3:] == ["size=2048MiB, type=83, bootable", "type=8e"]
    efi = tool.sfdisk_script(tool.plan_layout("/dev/nvme0n1", 100 * 1024, efi=True, fs="ext4", ram_mib=4096))
    assert efi.splitlines()[0] == "label: gpt"
    assert efi.splitlines()[3:] == [
        "size=1024MiB, type=U, name=NEXUS-EFI",
        "size=2048MiB, type=L, name=nexus-boot",
        "type=E6D6D379-F507-44C2-A23C-238F2A3DF928, name=nexus-pv",
    ]


def test_lvm_layout_refuses_bad_input():
    import pytest

    tool = _lvm_tool()
    with pytest.raises(tool.LayoutError):
        tool.plan_layout("/dev/sda", 10 * 1024, efi=True, fs="ext4", ram_mib=4096)  # too small
    with pytest.raises(tool.LayoutError):
        tool.plan_layout("/dev/sda", 100 * 1024, efi=True, fs="ntfs", ram_mib=4096)
    with pytest.raises(tool.LayoutError):
        tool.plan_layout("/dev/sda", 100 * 1024, efi=True, fs="ext4", ram_mib=4096, vg="bad name")
    with pytest.raises(tool.LayoutError):
        tool.plan_layout("/dev/sda", 50 * 1024, efi=True, fs="ext4", ram_mib=4096, root_gib=200)
    assert (
        tool.partition_path("/dev/nvme0n1", 2) == "/dev/nvme0n1p2" and tool.partition_path("/dev/sda", 3) == "/dev/sda3"
    )
    # without --yes and a matching --confirm-disk nothing is erased (checked before any disk access)
    assert tool.main(["--disk", "/dev/sda", "--confirm-disk", "/dev/sdb", "--yes"]) == 2


def test_lvm_layout_releases_an_earlier_layout_but_not_shared_volume_groups(monkeypatch):
    import io
    import subprocess as sp

    import pytest

    tool = _lvm_tool()
    info = {
        "path": "/dev/sda",
        "type": "disk",
        "children": [
            {"path": "/dev/sda1", "type": "part"},
            {
                "path": "/dev/sda2",
                "type": "part",
                "children": [
                    {"path": "/dev/mapper/nexus-swap", "type": "lvm", "mountpoints": ["[SWAP]"]},
                    {"path": "/dev/mapper/nexus-root", "type": "lvm"},
                ],
            },
        ],
    }
    swaps = "Filename Type Size Used Priority\n/dev/mapper/nexus-swap partition 1 0 -2\n"
    monkeypatch.setattr(tool, "open", lambda *_a, **_k: io.StringIO(swaps), raising=False)
    monkeypatch.setattr(tool.shutil, "which", lambda _name: "/usr/sbin/pvs")
    pvs = {"out": "  /dev/sda2|nexus\n  /dev/sdb1|data\n"}
    monkeypatch.setattr(tool.subprocess, "run", lambda *_a, **_k: sp.CompletedProcess([], 0, pvs["out"], ""))
    # an earlier NexusOS layout (active swap, volume group on this disk only) is released
    assert tool.disk_users("/dev/sda", info) == {"swaps": ["/dev/mapper/nexus-swap"], "volume_groups": ["nexus"]}
    # a volume group that also lives on another disk is refused
    pvs["out"] = "  /dev/sda2|shared\n  /dev/sdb1|shared\n"
    with pytest.raises(tool.LayoutError, match="also uses /dev/sdb1"):
        tool.disk_users("/dev/sda", info)


def test_installed_system_is_flushed_before_the_final_unmount():
    # The final unmount has a time limit; on a slow VM it ran out with a whole system still
    # unwritten and the installation failed at its last step.
    seq = [m for step in _yaml(CAL / "settings.conf")["sequence"] for m in step.get("exec", [])]
    assert seq[-2:] == ["shellprocess@nexusos_flush", "umount"]
    flush = _yaml(CAL / "modules" / "shellprocess_nexusos_flush.conf")
    assert flush["dontChroot"] is True and flush["script"] == [{"command": "sync"}]
    patch = (CAL / "patches" / "nexusos-umount-timeout.patch").read_text()
    assert "std::chrono::seconds( 300 )" in patch


def test_installer_launcher_releases_disks_without_changing_them():
    # A volume group or swap switched on by the live system made Calamares hide "Erase disk".
    script = (ROOT / "installer" / "live" / "nexusos-install").read_text()
    code = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("#"))
    assert "swapoff" in code and 'vgchange -an "$vg"' in code
    assert code.index("vgchange -an") < code.index("calamares -D6")
    for destructive in ("vgremove", "lvremove", "pvremove", "wipefs", "mkfs", "sfdisk", "dd "):
        assert destructive not in code


def test_lvm_layout_adds_the_new_volume_group():
    # The new "nexus" group is a new device: re-reading known devices never showed it, and a full
    # rescan crashed Calamares. It is added like "New Volume Group" adds one, in the GUI thread.
    patch = (CAL / "patches" / "nexusos-default-layout.patch").read_text()
    assert '+                m_core->nexusAddVolumeGroup( QStringLiteral( "nexus" ) );' in patch
    assert "+                m_core->nexusRevertDisks();" in patch
    assert "nexusRescanAllDevices" not in patch


def test_gpt_on_bios_notice_only_for_gpt_disks():
    patch = (CAL / "patches" / "nexusos-default-layout.patch").read_text()
    assert "PartitionViewStep.cpp" in patch
    assert "+        if ( table && table->type() != PartitionTable::TableType::gpt )" in patch


def test_erase_is_offered_over_an_inactive_lvm_installation():
    # KPMcore counts every PV in a volume group as mounted; "Erase disk" vanished over an earlier
    # LVM installation even after nexusos-install deactivated the group.
    patch = (CAL / "patches" / "nexusos-default-layout.patch").read_text()
    assert "+nexusIsUnusedLvmPv( const Partition* partition )" in patch
    assert "/sys/class/block/%1/holders" in patch


def test_new_partition_table_wipes_old_signatures_first():
    # Reinstalling over LVM: the new root partition reused the old PV's offset, LVM activated the
    # old group again and mkfs failed.
    patch = (CAL / "patches" / "nexusos-default-layout.patch").read_text()
    assert "CreatePartitionTableJob.cpp" in patch
    assert '{ "wipefs", "--all", "--force", node }' in patch


def test_new_volume_group_is_registered_before_the_lists_show_it():
    # Upstream createVolumeGroup() added the device to the model first: a group sorting before
    # the disks (e.g. "data", "nexus" < "sda") crashed Calamares.
    patch = (CAL / "patches" / "nexusos-default-layout.patch").read_text()
    hunk = patch[patch.index("register the device before the model shows it. A group") :]
    assert hunk.index("+    m_deviceInfos << deviceInfo;") < hunk.index("+    m_deviceModel->addDevice( device );")


def test_guided_erase_is_named_automatic_installation():
    patch = (CAL / "patches" / "nexusos-default-layout.patch").read_text()
    assert "<strong>Automatic installation (erase disk)</strong>" in patch


def test_new_volume_group_explains_an_empty_physical_volume_list():
    patch = (CAL / "patches" / "nexusos-default-layout.patch").read_text()
    assert "+    if ( availablePVs.isEmpty() )" in patch
    assert "belongs to the volume group <b>%2</b>." in patch


def test_automatic_installation_offers_lvm():
    patch = (CAL / "patches" / "nexusos-default-layout.patch").read_text()
    assert 'tr( "LVM (logical volumes)" )' in patch
    assert "PartitionViewStep::nexusAutomaticLvm()" in patch
    # the disk is only touched after an explicit confirmation
    assert "QMessageBox::Yes | QMessageBox::Cancel" in patch
    assert "m_manualPartitionPage->nexusApplyLvmLayout( device, fs, 0, nexusSwapGiB" in patch


def test_storage_module_is_built_into_calamares():
    mod = CAL / "modules-src" / "nexusstorage"
    cmake = (mod / "CMakeLists.txt").read_text()
    assert "calamares_add_plugin(nexusstorage" in cmake and "TYPE viewmodule" in cmake
    for source in (
        "CustomPage.cpp",
        "DestinationPage.cpp",
        "NexusStorageJob.cpp",
        "NexusStorageViewStep.cpp",
        "StorageModel.cpp",
    ):
        assert source in cmake and (mod / source).exists()
    build = (ROOT / "scripts" / "package" / "build-calamares.sh").read_text()
    assert "cp -r /modules/. src/modules/" in build and "MODULES_DIR" in build.split("stamp=")[1].splitlines()[0]
    # the job runs the engine; nothing is written before the installation
    job = (mod / "NexusStorageJob.cpp").read_text()
    assert '"apply"' in job and '"--yes"' in job
    model = (mod / "StorageModel.cpp").read_text()
    assert '"apply"' not in model  # the screens only scan, plan and check


def test_bootloader_follows_the_storage_step():
    # bootloader's module.desc required "partition" before it: Calamares would not start
    patch = (CAL / "patches" / "nexusos-bootloader-after-storage.patch").read_text()
    assert '+requiredModules: [ "nexusstorage" ]' in patch
    execs = _yaml(CAL / "settings.conf")["sequence"][1]["exec"]
    assert execs.index("nexusstorage") < execs.index("bootloader")


def test_encryption_passphrase_reaches_the_engine_on_stdin_only():
    mod = CAL / "modules-src" / "nexusstorage"
    job = (mod / "NexusStorageJob.cpp").read_text()
    assert '"--passphrase-stdin"' in job and "process.write( m_passphrase.toUtf8()" in job
    view = (mod / "NexusStorageViewStep.cpp").read_text()
    assert "nexusStoragePlan" in view  # the plan in globalstorage has no passphrase
    page = (mod / "DestinationPage.cpp").read_text()
    assert "QLineEdit::Password" in page and "size() >= 8" in page
    swap = _yaml(CAL / "modules" / "shellprocess_nexusos_swapfile.conf")
    assert swap["dontChroot"] is True
    assert swap["script"][0]["command"] == "/usr/libexec/nexusos/nexusos-swapfile ${ROOT} ${gs[nexusSwapFileMib]}"


def test_welcome_page_is_the_nexusos_qml_page():
    # The NexusOS welcome page (requirements as a checklist with plain-language hints) replaces
    # the stock widget page; welcomeq loads it from the branding directory only.
    assert "welcomeq" in _yaml(CAL / "settings.conf")["sequence"][0]["show"]
    conf = _yaml(CAL / "modules" / "welcomeq.conf")
    assert conf["qmlSearch"] == "branding" and "internet" in conf["requirements"]["check"]
    qml = (CAL / "branding" / "nexusos" / "welcomeq.qml").read_text()
    assert "config.requirementsModel" in qml and "config.languagesModel" in qml
    assert "Welcome to %1" in qml  # the install test waits for "Welcome to"
    assert "io.calamares.core" not in qml  # not needed; keeps the page loadable on its own
    rules = (ROOT / "packages" / "calamares-settings-nexusos" / "debian" / "rules").read_text()
    assert "calamares/branding/nexusos/welcomeq.qml" in rules


def test_failure_dialog_always_shows_the_message_and_the_log():
    patch = (CAL / "patches" / "nexusos-error-dialog.patch").read_text()
    assert "ui->gridLayout->addWidget( ui->informativeTextLabel" in patch
    assert "nexusos-installer.log" in patch and "Copy details" in patch
    launcher = (ROOT / "installer" / "live" / "nexusos-install").read_text()
    assert '"$home/nexusos-installer.log"' in launcher


def test_shellprocess_commands_use_only_calamares_variables():
    # Calamares replaces every ${...} in a shellprocess command and fails the installation on a
    # name it does not know ("Missing variables"): shell variables must be written as $name.
    import re

    # Calamares expands both ${name} and a bare $name: no shell variables at all ($( ) is fine).
    allowed = re.compile(r"^(ROOT|USER|LANG|gs\[[A-Za-z0-9_.]+\])$")
    for conf in sorted((CAL / "modules").glob("shellprocess*.conf")):
        for step in _yaml(conf)["script"]:
            command = step["command"] if isinstance(step, dict) else step
            for name in re.findall(r"\$\{([^}]*)\}", command):
                assert allowed.match(name), f"{conf.name}: ${{{name}}} is not a Calamares variable"
            for name in re.findall(r"\$([A-Za-z_][A-Za-z0-9_]*)", command):
                assert allowed.match(name), f"{conf.name}: ${name} would be expanded by Calamares"
    # gs values are substituted only when they are text or integers, not JSON floating point
    engine = (ROOT / "installer" / "storage" / "nexusos-storage").read_text()
    assert '"nexusSwapFileMib": str(int(' in engine


def test_installer_pages_use_the_nexusos_colours():
    # root has no KDE colour settings: the installer copies the Nexus scheme for itself (live only)
    wrapper = (ROOT / "installer/live/nexusos-install").read_text()
    copy = wrapper.index("cp /usr/share/color-schemes/Nexus.colors /root/.config/kdeglobals")
    assert copy < wrapper.index('calamares -D6 "$@"')
    assert "[ ! -e /root/.config/kdeglobals ]" in wrapper  # never overwrites existing settings


def _fake_pci(root: Path, slot: str, cls: str, vendor: str, regions: list[tuple[int, int, int]]) -> None:
    dev = root / "bus" / "pci" / "devices" / slot
    dev.mkdir(parents=True)
    (dev / "class").write_text(cls + "\n")
    (dev / "vendor").write_text(vendor + "\n")
    lines = [f"0x{s:016x} 0x{e:016x} 0x{f:016x}" for s, e, f in regions] + ["0x0 0x0 0x0"] * 4
    (dev / "resource").write_text("\n".join(lines) + "\n")


def _video_check(sysfs: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(ROOT / "installer" / "live" / "nexusos-video-check")],
        env={**os.environ, "NEXUSOS_SYSFS": str(sysfs)},
        capture_output=True,
        text=True,
    )


def test_video_check_warns_about_little_video_memory_in_virtualbox(tmp_path):
    mb = 1024 * 1024
    io, mem = 0x40101, 0x14220C  # I/O port region; prefetchable memory region
    # VirtualBox VMSVGA: I/O ports, 16 MB framebuffer, 2 MB FIFO
    small = tmp_path / "small"
    _fake_pci(
        small,
        "0000:00:02.0",
        "0x030000",
        "0x15ad",
        [(0xD000, 0xD00F, io), (0xE0000000, 0xE0000000 + 16 * mb - 1, mem), (0xF0000000, 0xF0000000 + 2 * mb - 1, mem)],
    )
    r = _video_check(small)
    assert r.returncode == 1 and "only 16 MB of video memory" in r.stdout and "128 MB" in r.stdout
    # 128 MB is enough; other adapters (QEMU std VGA with 16 MB) are never judged
    ok = tmp_path / "ok"
    _fake_pci(ok, "0000:00:02.0", "0x030000", "0x15ad", [(0xE0000000, 0xE0000000 + 128 * mb - 1, mem)])
    _fake_pci(ok, "0000:00:03.0", "0x030000", "0x1234", [(0xC0000000, 0xC0000000 + 16 * mb - 1, mem)])
    _fake_pci(ok, "0000:00:04.0", "0x020000", "0x80ee", [(0xB0000000, 0xB0000000 + mb - 1, mem)])  # not display
    r = _video_check(ok)
    assert r.returncode == 0 and r.stdout == ""
    # the installer shows the warning before Calamares starts, and Cancel stops without changes
    launcher = (ROOT / "installer" / "live" / "nexusos-install").read_text()
    assert launcher.index("nexusos-video-check") < launcher.index("calamares -D6")
    assert "--warningcontinuecancel" in launcher
    welcome = _yaml(CAL / "modules" / "welcomeq.conf")["requirements"]
    assert welcome["requiredRam"] >= 4 and welcome["requiredStorage"] >= 25
    assert {"ram", "storage"} <= set(welcome["check"])
