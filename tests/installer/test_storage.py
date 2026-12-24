"""NexusOS installer storage engine (installer/storage/nexusos-storage): plans, checks, apply."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_loader = importlib.machinery.SourceFileLoader("nexus_storage", str(ROOT / "installer" / "storage" / "nexusos-storage"))
_spec = importlib.util.spec_from_loader("nexus_storage", _loader)
st = importlib.util.module_from_spec(_spec)
_loader.exec_module(st)

GIB = 1024


def disk(path="/dev/sda", size_gib=100, table="none", partitions=(), live=False):
    return {
        "path": path,
        "model": "QEMU HARDDISK",
        "transport": "sata",
        "size_mib": size_gib * GIB,
        "removable": False,
        "ro": False,
        "table": table,
        "live": live,
        "partitions": list(partitions),
    }


def part(path, start, size, fstype="", ptype="", label=""):
    return {
        "path": path,
        "start_mib": start,
        "size_mib": size,
        "fstype": fstype,
        "label": label,
        "uuid": "",
        "ptype": ptype,
        "mounted": "",
    }


def scan(*disks, firmware="efi", ram_gib=8, vgs=()):
    return {"firmware": firmware, "ram_mib": ram_gib * GIB, "disks": list(disks) or [disk()], "vgs": list(vgs)}


def items_by_mount(plan):
    return {it["mount"]: it for it in plan["items"]}


# ---------------------------------------------------------------------------- automatic: standard
def test_standard_efi_layout():
    s = scan()
    plan = st.auto_plan(s, "standard", "/dev/sda", fs="xfs")
    m = items_by_mount(plan)
    assert list(m) == ["/boot/efi", "/boot", "swap", "/"]
    assert m["/boot/efi"]["size_mib"] == 1024 and m["/boot"]["size_mib"] == 2048
    assert m["swap"]["size_mib"] == 8 * GIB  # = RAM
    assert m["/"]["size_mib"] is None and m["/"]["fs"] == "xfs"
    layout = st.resolve(plan, s)
    assert layout["errors"] == []
    new = layout["disks"]["/dev/sda"]["new"]
    assert [p["role"] for p in new] == ["esp", "linux", "swap", "linux"]
    assert new[0]["start_mib"] == 1
    root = new[-1]
    assert root["mount"] == "/" and root["start_mib"] + root["size_mib"] == 100 * GIB - 1
    assert layout["disks"]["/dev/sda"]["table"] == "gpt"


def test_standard_bios_gets_a_bios_boot_partition_on_gpt():
    s = scan(firmware="bios")
    plan = st.auto_plan(s, "standard", "/dev/sda")
    assert "/boot/efi" not in items_by_mount(plan)
    new = st.resolve(plan, s)["disks"]["/dev/sda"]["new"]
    assert new[0]["role"] == "biosboot" and new[0]["size_mib"] == 1 and new[0]["start_mib"] == 1


def test_swap_follows_ram_with_a_cap():
    assert st.swap_for_ram(8 * GIB) == 8 * GIB
    assert st.swap_for_ram(7800) == 8 * GIB  # rounded up to whole GiB
    assert st.swap_for_ram(64 * GIB) == 16 * GIB
    assert st.swap_for_ram(512) == 1 * GIB


# ---------------------------------------------------------------------------- automatic: LVM
def test_lvm_layout_follows_the_spec():
    s = scan(disk(size_gib=200))
    plan = st.auto_plan(s, "lvm", "/dev/sda", fs="xfs")
    m = items_by_mount(plan)
    assert m["/boot/efi"]["type"] == m["/boot"]["type"] == "partition"
    assert m["swap"]["type"] == m["/"]["type"] == m["/home"]["type"] == "lvm"
    layout = st.resolve(plan, s)
    assert layout["errors"] == []
    vg = layout["vg"]
    rest = vg["size_mib"] - 8 * GIB  # swap = RAM
    usable = rest * 90 // 100
    assert m["/"]["size_mib"] == usable * 60 // 100 - (usable * 60 // 100) % 4
    assert m["/home"]["size_mib"] == usable * 40 // 100 - (usable * 40 // 100) % 4
    # about 10 % of the rest stays free in the group, none as raw disk space
    assert abs(vg["free_mib"] - rest * 10 // 100) <= 8
    assert layout["free_disk_mib"]["/dev/sda"] == 0
    pv = [p for p in layout["disks"]["/dev/sda"]["new"] if p["role"] == "lvm"]
    assert len(pv) == 1 and pv[0]["start_mib"] == 1 + 1024 + 2048
    assert {lv["name"] for lv in layout["lvs"]} == {"swap", "root", "home"}


def test_lvm_small_disk_puts_everything_in_root():
    s = scan(disk(size_gib=40))
    m = items_by_mount(st.auto_plan(s, "lvm", "/dev/sda"))
    assert "/home" not in m and m["/"]["size_mib"] > 20 * GIB


def test_lvm_refuses_a_disk_that_is_too_small():
    with pytest.raises(st.StorageError, match="too small"):
        st.auto_plan(scan(disk(size_gib=16), ram_gib=8), "lvm", "/dev/sda")


def test_lvm_bios_layout():
    s = scan(disk(size_gib=60), firmware="bios")
    plan = st.auto_plan(s, "lvm", "/dev/sda")
    layout = st.resolve(plan, s)
    assert layout["errors"] == []
    assert [p["role"] for p in layout["disks"]["/dev/sda"]["new"]] == ["biosboot", "linux", "lvm"]


# ---------------------------------------------------------------------------- custom plans
def test_user_resizes_and_adds_a_mount_point():
    s = scan(disk(size_gib=200))
    plan = st.auto_plan(s, "lvm", "/dev/sda")
    m = items_by_mount(plan)
    m["/"]["size_mib"] = 50 * GIB
    m["/home"]["size_mib"] = 60 * GIB
    plan["items"].append({"mount": "/var/lib/docker", "type": "lvm", "size_mib": 40 * GIB, "fs": "xfs", "name": ""})
    layout = st.resolve(plan, s)
    assert layout["errors"] == []
    names = {lv["mount"]: lv["name"] for lv in layout["lvs"]}
    assert names["/var/lib/docker"] == "var_lib_docker"
    assert layout["vg"]["free_mib"] > 0


def test_too_large_volumes_are_reported():
    s = scan(disk(size_gib=60))
    plan = st.auto_plan(s, "lvm", "/dev/sda")
    items_by_mount(plan)["/"]["size_mib"] = 500 * GIB
    errors = st.resolve(plan, s)["errors"]
    assert any("more than volume group nexus" in e and "make a volume smaller" in e for e in errors)


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda p: p["items"].pop(-1), "root file system"),  # drop "/"
        (
            lambda p: p["items"].append({"mount": "/boot", "type": "partition", "size_mib": 512, "fs": "ext4"}),
            "used twice",
        ),
        (
            lambda p: p["items"].append({"mount": "data", "type": "partition", "size_mib": 512, "fs": "ext4"}),
            "Invalid mount point",
        ),
        (
            lambda p: p["items"].append({"mount": "/srv", "type": "partition", "size_mib": 512, "fs": "ntfs"}),
            "unknown file system",
        ),
        (lambda p: p["items"].__setitem__(0, {**p["items"][0], "fs": "ext4"}), "/boot/efi must be"),
        (lambda p: p["items"].pop(0), "EFI system partition"),
    ],
)
def test_invalid_plans(change, message):
    s = scan()
    plan = st.auto_plan(s, "standard", "/dev/sda")
    change(plan)
    assert any(message in e for e in st.resolve(plan, s)["errors"])


def test_boot_on_lvm_is_refused():
    s = scan(disk(size_gib=100))
    plan = st.auto_plan(s, "lvm", "/dev/sda")
    items_by_mount(plan)["/boot"]["type"] = "lvm"
    assert any("/boot must be a standard partition" in e for e in st.resolve(plan, s)["errors"])


def test_live_disk_and_duplicate_volume_group():
    s = scan(disk(live=True))
    plan = st.auto_plan(scan(), "standard", "/dev/sda")
    assert any("live system" in e for e in st.resolve(plan, s)["errors"])
    other = disk("/dev/sdb", 100, "gpt", [part("/dev/sdb1", 1, 50 * GIB, "LVM2_member", "lvm")])
    s2 = scan(
        disk(),
        other,
        vgs=[
            {
                "name": "nexus",
                "size_mib": 50 * GIB,
                "free_mib": 0,
                "pvs": [{"path": "/dev/sdb1", "disk": "/dev/sdb", "size_mib": 50 * GIB}],
                "lvs": [],
            }
        ],
    )
    plan = st.auto_plan(scan(disk(size_gib=100)), "lvm", "/dev/sda")
    assert any("already exists" in e for e in st.resolve(plan, s2)["errors"])


# ---------------------------------------------------------------------------- reuse and delete
def existing_disk():
    return disk(
        "/dev/sda",
        100,
        "gpt",
        [
            part("/dev/sda1", 1, 1024, "vfat", "esp"),
            part("/dev/sda2", 1025, 30 * GIB, "ext4", "linux", "oldroot"),
            part("/dev/sda3", 1025 + 30 * GIB, 40 * GIB, "ext4", "linux", "home"),
        ],
    )


def test_reuse_home_delete_old_root_and_install_in_its_place():
    s = scan(existing_disk())
    plan = {
        "version": 1,
        "firmware": "efi",
        "disks": ["/dev/sda"],
        "wipe": [],
        "delete": ["/dev/sda2"],
        "vg": {"name": "nexus", "existing": False, "free_percent": 0},
        "items": [
            {"mount": "/boot/efi", "existing": "/dev/sda1", "format": False},
            {"mount": "/home", "existing": "/dev/sda3", "format": False},
            {"mount": "/boot", "type": "partition", "size_mib": 2048, "fs": "ext4"},
            {"mount": "/", "type": "partition", "size_mib": None, "fs": "ext4"},
        ],
    }
    layout = st.resolve(plan, s)
    assert layout["errors"] == []
    info = layout["disks"]["/dev/sda"]
    assert info["new_table"] is False and info["delete"] == ["/dev/sda2"]
    starts = {p["mount"]: p["start_mib"] for p in info["new"]}
    assert starts["/boot"] == 1025  # where the old root was
    assert any("/boot/efi" in w for w in layout["warnings"])  # kept, not reformatted


def test_reusing_a_deleted_partition_is_an_error():
    s = scan(existing_disk())
    plan = {
        "disks": ["/dev/sda"],
        "wipe": [],
        "delete": ["/dev/sda3"],
        "firmware": "efi",
        "items": [
            {"mount": "/boot/efi", "existing": "/dev/sda1", "format": True, "fs": "vfat"},
            {"mount": "/", "existing": "/dev/sda3", "format": True, "fs": "ext4"},
        ],
    }
    assert any("also deleted" in e for e in st.resolve(plan, s)["errors"])


def test_physical_volume_goes_only_with_its_group():
    pvdisk = disk("/dev/sdb", 100, "gpt", [part("/dev/sdb1", 1, 99 * GIB, "LVM2_member", "lvm")])
    vg = {
        "name": "data",
        "size_mib": 99 * GIB,
        "free_mib": 0,
        "pvs": [{"path": "/dev/sdb1", "disk": "/dev/sdb", "size_mib": 99 * GIB}],
        "lvs": [
            {
                "name": "srv",
                "path": "/dev/data/srv",
                "size_mib": 99 * GIB,
                "fstype": "xfs",
                "label": "",
                "uuid": "",
                "mounted": "",
            }
        ],
    }
    s = scan(disk(), pvdisk, vgs=[vg])
    plan = st.auto_plan(scan(disk()), "standard", "/dev/sda")
    plan["delete"] = ["/dev/sdb1"]
    assert any("belongs to volume group data" in e for e in st.resolve(plan, s)["errors"])
    plan["delete"], plan["delete_vgs"] = [], ["data"]
    layout = st.resolve(plan, s)
    assert layout["errors"] == [] and "/dev/data/srv" in layout["delete"]


def test_wiping_a_disk_removes_its_volume_group_but_not_a_shared_one():
    a = disk("/dev/sda", 100, "gpt", [part("/dev/sda1", 1, 99 * GIB, "LVM2_member", "lvm")])
    b = disk("/dev/sdb", 100, "gpt", [part("/dev/sdb1", 1, 99 * GIB, "LVM2_member", "lvm")])
    shared = {
        "name": "old",
        "size_mib": 198 * GIB,
        "free_mib": 0,
        "lvs": [],
        "pvs": [
            {"path": "/dev/sda1", "disk": "/dev/sda", "size_mib": 1},
            {"path": "/dev/sdb1", "disk": "/dev/sdb", "size_mib": 1},
        ],
    }
    s = scan(a, b, vgs=[shared])
    plan = st.auto_plan(scan(disk()), "standard", "/dev/sda")
    assert any("also uses /dev/sdb" in e for e in st.resolve(plan, s)["errors"])
    plan["disks"], plan["wipe"] = ["/dev/sda", "/dev/sdb"], ["/dev/sda", "/dev/sdb"]
    layout = st.resolve(plan, s)
    assert layout["errors"] == [] and layout["delete_vgs"] == ["old"]


def _previous_install():
    """A disk with an earlier NexusOS LVM installation: /boot, and group nexus with root, home, swap."""
    d = disk(
        "/dev/sda",
        51,
        "gpt",
        [
            part("/dev/sda1", 1, 1, "", "biosboot"),
            part("/dev/sda2", 2, 2 * GIB, "ext4"),
            part("/dev/sda3", 2 * GIB + 2, 48 * GIB, "LVM2_member", "lvm"),
        ],
    )

    def lv(name, gib, fs):
        return {
            "name": name,
            "path": f"/dev/nexus/{name}",
            "size_mib": gib * GIB,
            "fstype": fs,
            "label": "",
            "uuid": "",
            "mounted": "",
        }

    vg = {
        "name": "nexus",
        "size_mib": 48 * GIB,
        "free_mib": 4 * GIB,
        "pvs": [{"path": "/dev/sda3", "disk": "/dev/sda", "size_mib": 48 * GIB}],
        "lvs": [lv("root", 22, "ext4"), lv("home", 14, "ext4"), lv("swap", 8, "swap")],
    }
    return scan(d, firmware="bios", vgs=[vg])


def _reuse_plan(*items):
    return {
        "disks": ["/dev/sda"],
        "wipe": [],
        "delete": [],
        "firmware": "bios",
        "vg": {"name": "nexus", "existing": True, "free_percent": 0},
        "items": list(items),
    }


def test_reformatted_volume_can_be_resized():
    s = _previous_install()
    boot = {"mount": "/boot", "existing": "/dev/sda2", "format": True, "fs": "ext4"}
    root = {"mount": "/", "existing": "/dev/nexus/root", "format": True, "fs": "ext4", "size_mib": 26 * GIB}
    layout = st.resolve(_reuse_plan(boot, root), s)
    assert layout["errors"] == [] and layout["resized"] == {"/dev/nexus/root": 26 * GIB}
    # 22 + 4 free = 26 GiB fits; 27 does not
    root["size_mib"] = 27 * GIB
    assert any("1 GiB more than volume group nexus" in e for e in st.resolve(_reuse_plan(boot, root), s)["errors"])
    # shrinking root makes room for a new volume in the same group
    root["size_mib"] = 12 * GIB
    new = {"mount": "/var/lib/docker", "type": "lvm", "size_mib": 14 * GIB, "fs": "ext4"}
    layout = st.resolve(_reuse_plan(boot, root, new), s)
    assert layout["errors"] == [], layout["errors"]


def test_only_reformatted_logical_volumes_change_size():
    s = _previous_install()
    keep = {"mount": "/home", "existing": "/dev/nexus/home", "format": False, "size_mib": 20 * GIB}
    assert any("reformat it to change its size" in e for e in st.resolve(_reuse_plan(keep), s)["errors"])
    partition = {"mount": "/boot", "existing": "/dev/sda2", "format": True, "fs": "ext4", "size_mib": 4 * GIB}
    assert any("keeps its size" in e for e in st.resolve(_reuse_plan(partition), s)["errors"])


def test_apply_shrinks_before_creating_and_grows_after(monkeypatch, tmp_path):
    s = _previous_install()
    boot = {"mount": "/boot", "existing": "/dev/sda2", "format": True, "fs": "ext4"}
    root = {"mount": "/", "existing": "/dev/nexus/root", "format": True, "fs": "ext4", "size_mib": 12 * GIB}
    home = {"mount": "/home", "existing": "/dev/nexus/home", "format": True, "fs": "ext4", "size_mib": 16 * GIB}
    new = {"mount": "/var/lib/docker", "type": "lvm", "size_mib": 10 * GIB, "fs": "ext4"}
    rec, _gs = _apply(monkeypatch, tmp_path, _reuse_plan(boot, root, home, new), s, None)
    flat = [" ".join(c) for c in rec.calls]
    shrink = flat.index(f"lvresize -y -f -L {12 * GIB}M /dev/nexus/root")
    create = next(i for i, c in enumerate(flat) if c.startswith("lvcreate") and "var_lib_docker" in c)
    grow = flat.index(f"lvresize -y -f -L {16 * GIB}M /dev/nexus/home")
    mkfs_root = flat.index("mkfs.ext4 -F -q /dev/nexus/root")
    assert shrink < create < grow < mkfs_root


def test_scan_activates_volume_groups(monkeypatch):
    calls = []
    monkeypatch.setattr(st.shutil, "which", lambda name: "/usr/sbin/" + name)
    monkeypatch.setattr(st.subprocess, "run", lambda cmd, **kw: calls.append(cmd))
    st._activate_volume_groups()
    assert ["vgchange", "-ay"] in calls


def test_mbr_disk_without_free_slots():
    parts = [part(f"/dev/sda{n}", 1 + (n - 1) * 10 * GIB, 10 * GIB, "ext4") for n in range(1, 5)]
    s = scan(disk("/dev/sda", 100, "dos", parts), firmware="bios")
    plan = {
        "disks": ["/dev/sda"],
        "wipe": [],
        "delete": [],
        "firmware": "bios",
        "items": [{"mount": "/", "type": "partition", "size_mib": None, "fs": "ext4"}],
    }
    assert any("room for 4 partitions" in e for e in st.resolve(plan, s)["errors"])


# ---------------------------------------------------------------------------- apply (commands only)
@pytest.fixture(autouse=True)
def _partitions_appear(monkeypatch):
    # apply() waits for the device nodes of new partitions; in the tests they "exist" at once
    monkeypatch.setattr(st, "_node_exists", lambda path: True)


def test_new_partitions_are_added_when_the_kernel_kept_the_old_table(monkeypatch):
    # sfdisk's re-read failed with "Device or resource busy" and /dev/vda3 did not exist, so the
    # encrypted installation failed in cryptsetup. partx --update adds the partitions.
    seen = {"partx": 0}
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        if cmd[0] == "partx":
            seen["partx"] += 1

    monkeypatch.setattr(st, "run", fake_run)
    monkeypatch.setattr(st.time, "sleep", lambda _s: None)
    monkeypatch.setattr(st, "_node_exists", lambda path: seen["partx"] > 0)
    st._wait_for_partitions("/dev/vda", ["/dev/vda2", "/dev/vda3"])
    assert ["partx", "--update", "/dev/vda"] in calls and seen["partx"] == 1
    monkeypatch.setattr(st, "_node_exists", lambda path: path != "/dev/vda3")
    with pytest.raises(st.StorageError, match="/dev/vda3"):
        st._wait_for_partitions("/dev/vda", ["/dev/vda2", "/dev/vda3"])


class Recorder:
    def __init__(self, scan_):
        self.calls: list[list[str]] = []
        self.inputs: dict[int, str] = {}
        self.scan = scan_
        self.created: dict[str, list[dict]] = {}

    def run(self, cmd, **kw):
        self.calls.append(cmd)
        if "input" in kw:
            self.inputs[len(self.calls) - 1] = kw["input"]
        if cmd[:2] == ["sfdisk", "--append"]:
            line = kw["input"]
            start = int(line.split("start=")[1].split("MiB")[0])
            size = int(line.split("size=")[1].split("MiB")[0])
            self.created.setdefault(cmd[-1], []).append({"start": start * 2048, "size": size * 2048})

    def run_json(self, cmd):
        if cmd[:2] == ["sfdisk", "--json"]:
            d = cmd[2]
            parts = [{"node": f"{d}{n}", **p} for n, p in enumerate(self.created.get(d, []), 1)]
            return {"partitiontable": {"sectorsize": 512, "partitions": parts}}
        return {}


def test_apply_lvm_runs_the_expected_commands(monkeypatch, tmp_path):
    s = scan(disk(size_gib=100))
    plan = st.auto_plan(s, "lvm", "/dev/sda", fs="xfs")
    rec = Recorder(s)
    monkeypatch.setattr(st, "run", rec.run)
    monkeypatch.setattr(st, "_run_json", rec.run_json)
    monkeypatch.setattr(st, "_capture", lambda cmd: "uuid-" + cmd[-1].rsplit("/", 1)[-1])
    monkeypatch.setattr(st.shutil, "which", lambda name: "/usr/sbin/" + name)
    monkeypatch.setattr(st.time, "sleep", lambda _s: None)
    monkeypatch.setattr(st, "_mapper_taken", lambda _name: False)
    swaps = tmp_path / "swaps"
    swaps.write_text("Filename Type Size Used Priority\n")
    real_open = open
    monkeypatch.setattr("builtins.open", lambda f, *a, **k: real_open(swaps if f == "/proc/swaps" else f, *a, **k))
    gs = st.apply(plan, s)
    flat = [" ".join(c) for c in rec.calls]
    assert "wipefs --all --force /dev/sda" in flat
    assert any(c.startswith("sfdisk --wipe always /dev/sda") for c in flat)
    assert "pvcreate -ff -y /dev/sda3" in flat
    assert "vgcreate -y -s 4M nexus /dev/sda3" in flat
    assert any(c.startswith("lvcreate -y -W y -L") and c.endswith("-n home nexus") for c in flat)
    assert "mkfs.vfat -F 32 -n NEXUS-EFI /dev/sda1" in flat
    assert "mkfs.xfs -f /dev/nexus/root" in flat
    by_mount = {p["mountPoint"]: p for p in gs["partitions"]}
    assert set(by_mount) == {"/boot/efi", "/boot", "", "/", "/home"}  # "" is swap
    assert by_mount[""]["fs"] == "linuxswap" and by_mount[""]["claimed"] is True
    assert by_mount["/boot/efi"]["fs"] == "fat32"
    assert by_mount["/"]["device"] == "/dev/nexus/root" and by_mount["/"]["uuid"] == "uuid-root"
    assert gs["firmwareType"] == "efi" and gs["bootLoader"] == {"installPath": "/dev/sda"}
    assert gs["partitionChoices"]["swap"] == "small"


def test_apply_refuses_an_invalid_plan(monkeypatch):
    s = scan()
    plan = st.auto_plan(s, "standard", "/dev/sda")
    plan["items"] = [it for it in plan["items"] if it["mount"] != "/"]
    monkeypatch.setattr(st, "run", lambda *a, **k: pytest.fail("must not touch disks"))
    with pytest.raises(st.StorageError, match="root file system"):
        st.apply(plan, s)


def test_cli_apply_needs_yes_and_the_live_session(tmp_path, capsys):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"disks": []}))
    assert st.main(["apply", str(plan)]) == 2
    assert "--yes" in capsys.readouterr().err


def test_lvm_over_two_disks():
    s = scan(disk("/dev/sda", 60), disk("/dev/sdb", 100))
    plan = st.auto_plan(s, "lvm", ["/dev/sda", "/dev/sdb"])
    assert plan["disks"] == plan["wipe"] == ["/dev/sda", "/dev/sdb"]
    layout = st.resolve(plan, s)
    assert layout["errors"] == []
    assert len(layout["vg"]["pvs"]) == 2 and layout["vg"]["size_mib"] > 150 * GIB
    assert [p["role"] for p in layout["disks"]["/dev/sdb"]["new"]] == ["lvm"]


def test_cli_check_with_a_saved_scan(tmp_path, capsys):
    s = scan()
    (tmp_path / "scan.json").write_text(json.dumps(s))
    (tmp_path / "plan.json").write_text(json.dumps(st.auto_plan(s, "standard", "/dev/sda")))
    assert st.main(["check", str(tmp_path / "plan.json"), "--scan", str(tmp_path / "scan.json")]) == 0
    assert json.loads(capsys.readouterr().out)["errors"] == []


# ---------------------------------------------------------------------------- encryption
def test_encrypted_lvm_plan():
    s = scan(disk(size_gib=100))
    plan = st.auto_plan(s, "lvm", "/dev/sda", encrypt=True)
    assert plan["encrypt"] is True and plan["swapfile_mib"] == 0
    layout = st.resolve(plan, s)
    assert layout["errors"] == [] and layout["encrypt"] is True
    roles = {p["role"]: p for p in layout["disks"]["/dev/sda"]["new"]}
    assert roles["lvm"]["encrypt"] is True
    assert roles["esp"]["encrypt"] is False and roles["linux"]["encrypt"] is False  # /boot/efi, /boot
    assert any(it["mount"] == "swap" and it["type"] == "lvm" for it in plan["items"])


def test_encrypted_standard_plan_uses_a_swap_file():
    s = scan(disk(size_gib=100))
    plan = st.auto_plan(s, "standard", "/dev/sda", encrypt=True)
    assert "swap" not in items_by_mount(plan) and plan["swapfile_mib"] == 8 * GIB
    layout = st.resolve(plan, s)
    assert layout["errors"] == [] and layout["swapfile_mib"] == 8 * GIB
    root = next(p for p in layout["disks"]["/dev/sda"]["new"] if p["mount"] == "/")
    assert root["encrypt"] is True


def test_encryption_refuses_a_swap_partition_and_needs_a_separate_boot():
    s = scan(disk(size_gib=100))
    plan = st.auto_plan(s, "standard", "/dev/sda")  # has a swap partition
    plan["encrypt"] = True
    assert any("swap must be a logical volume" in e for e in st.resolve(plan, s)["errors"])
    plan = st.auto_plan(s, "lvm", "/dev/sda", encrypt=True)
    plan["items"] = [it for it in plan["items"] if it["mount"] != "/boot"]
    assert any("/boot must be a separate partition" in e for e in st.resolve(plan, s)["errors"])


def _apply(monkeypatch, tmp_path, plan, s, passphrase):
    rec = Recorder(s)
    monkeypatch.setattr(st, "run", rec.run)
    monkeypatch.setattr(st, "_run_json", rec.run_json)
    monkeypatch.setattr(st, "_capture", lambda cmd: "uuid-" + cmd[-1].rsplit("/", 1)[-1])
    monkeypatch.setattr(st.shutil, "which", lambda name: "/usr/sbin/" + name)
    monkeypatch.setattr(st.time, "sleep", lambda _s: None)
    swaps = tmp_path / "swaps"
    swaps.write_text("Filename Type Size Used Priority\n")
    real_open = open
    monkeypatch.setattr("builtins.open", lambda f, *a, **k: real_open(swaps if f == "/proc/swaps" else f, *a, **k))
    return rec, st.apply(plan, s, passphrase)


def test_apply_encrypted_lvm(monkeypatch, tmp_path):
    s = scan(disk(size_gib=100))
    plan = st.auto_plan(s, "lvm", "/dev/sda", encrypt=True)
    secret = "correct horse battery"
    rec, gs = _apply(monkeypatch, tmp_path, plan, s, secret)
    flat = [" ".join(c) for c in rec.calls]
    assert "cryptsetup luksFormat --type luks2 --batch-mode --key-file=- /dev/sda3" in flat
    assert "cryptsetup open --key-file=- /dev/sda3 nexusos" in flat
    assert "pvcreate -ff -y /dev/mapper/nexusos" in flat
    assert "vgcreate -y -s 4M nexus /dev/mapper/nexusos" in flat
    # the passphrase only ever goes to standard input
    assert all(secret not in c for c in flat)
    assert [rec.inputs[i] for i, c in enumerate(rec.calls) if c[0] == "cryptsetup" and c[1] != "luksUUID"] == [
        secret
    ] * 2
    pv = next(p for p in gs["partitions"] if p["device"] == "/dev/sda3")
    assert pv["luksMapperName"] == "nexusos" and pv["luksUuid"] == "uuid-sda3"
    assert pv["mountPoint"] == "" and pv["claimed"] is False and pv["fsName"] == "luks2"
    boot = next(p for p in gs["partitions"] if p["mountPoint"] == "/boot")
    assert "luksMapperName" not in boot
    assert gs["filesystem_use"]["luks2"] is True and gs["nexusSwapFileMib"] == "0"


def test_apply_encrypted_standard(monkeypatch, tmp_path):
    s = scan(disk(size_gib=100))
    plan = st.auto_plan(s, "standard", "/dev/sda", encrypt=True)
    rec, gs = _apply(monkeypatch, tmp_path, plan, s, "secret-passphrase")
    root = next(p for p in gs["partitions"] if p["mountPoint"] == "/")
    assert root["device"] == "/dev/sda3" and root["luksMapperName"] == "nexusos" and root["claimed"] is True
    assert "mkfs.ext4 -F -q -L nexus-root /dev/mapper/nexusos" in [" ".join(c) for c in rec.calls]
    assert gs["nexusSwapFileMib"] == str(8 * GIB) and gs["partitionChoices"]["swap"] == "none"


def test_encrypted_volumes_have_readable_names(monkeypatch):
    # the boot prompt shows the name: "Please unlock disk nexusos"
    monkeypatch.setattr(st, "_mapper_taken", lambda _name: False)
    assert [st.luks_name(i) for i in range(3)] == ["nexusos", "nexusos-2", "nexusos-3"]
    # a name still open in the live system (an earlier attempt) is skipped
    monkeypatch.setattr(st, "_mapper_taken", lambda name: name == "nexusos")
    assert st.luks_name(0) == "nexusos-2"


def test_apply_encrypted_needs_a_passphrase(monkeypatch):
    s = scan(disk(size_gib=100))
    plan = st.auto_plan(s, "lvm", "/dev/sda", encrypt=True)
    monkeypatch.setattr(st, "run", lambda *a, **k: pytest.fail("must not touch disks"))
    with pytest.raises(st.StorageError, match="passphrase"):
        st.apply(plan, s, None)


def test_tool_output_never_reaches_the_json_result(capfd):
    # pvcreate/mkfs print to stdout; the installer reads the result from stdout as JSON
    st.run(["sh", "-c", "echo tool-chatter"])
    captured = capfd.readouterr()
    assert "tool-chatter" not in captured.out and "tool-chatter" in captured.err
