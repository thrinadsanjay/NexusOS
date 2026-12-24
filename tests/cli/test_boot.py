"""``nexus system boot-report``: parsing systemd-analyze output and boot findings."""

from __future__ import annotations

import json

from nexus_core import boot, runner

TIME = (
    "Startup finished in 2min 47.600s (kernel) + 1min 7.471s (userspace) = 3min 55.071s \n"
    "graphical.target reached after 1min 7.400s in userspace.\n"
)
TIME_UEFI = (
    "Startup finished in 3.1s (firmware) + 2.0s (loader) + 1.5s (kernel) + 4.2s (initrd) + 9.8s (userspace) = 20.6s\n"
)
BLAME = """47.926s dev-mapper-nexus-root.device
 7.103s apport.service
 5.512s networkd-dispatcher.service
1min 2.100s slow.service
  312ms systemd-journald.service
"""
CHAIN = """The time when unit became active or started is printed after the "@" character.
The time the unit took to start is printed after the "+" character.

graphical.target @1min 7.400s
└─power-profiles-daemon.service @1min 6.100s +1.2s
  └─multi-user.target @1min 6.000s
"""
KLOG = """Linux version 6.17
Gave up waiting for suspend/resume device
Gave up waiting for suspend/resume device
EXT4-fs (dm-0): mounted filesystem
"""


def test_parse_duration():
    assert boot.parse_duration("1min 7.471s") == 67.471
    assert boot.parse_duration("312ms") == 0.312
    assert boot.parse_duration("1h 2min") == 3720.0
    assert boot.parse_duration("n/a") is None


def test_parse_time_bios_and_uefi():
    phases = boot.parse_time(TIME)
    assert phases["kernel"] == 167.6
    assert phases["userspace"] == 67.471
    assert round(phases["total"], 3) == 235.071
    uefi = boot.parse_time(TIME_UEFI)
    assert uefi["firmware"] == 3.1 and uefi["initrd"] == 4.2 and uefi["total"] == 20.6
    assert boot.parse_time("Bootup is not yet finished.\n") == {}
    assert boot.parse_time("Startup finished in 1.244s (userspace) \n") == {"userspace": 1.244, "total": 1.244}


def test_parse_blame_sorted_and_limited():
    entries = boot.parse_blame(BLAME, limit=3)
    assert [e.unit for e in entries] == ["slow.service", "dev-mapper-nexus-root.device", "apport.service"]
    assert entries[0].seconds == 62.1


def test_parse_critical_chain_drops_header():
    chain = boot.parse_critical_chain(CHAIN)
    assert chain[0] == "graphical.target @1min 7.400s"
    assert len(chain) == 3


def test_kernel_waits_deduplicated():
    assert boot.kernel_waits(KLOG) == ["Gave up waiting for suspend/resume device"]


def test_resume_finding(tmp_path):
    conf = tmp_path / "resume"
    by_uuid = tmp_path / "by-uuid"
    by_uuid.mkdir()
    assert boot.resume_finding(conf, by_uuid) is None
    conf.write_text("RESUME=none\n")
    assert boot.resume_finding(conf, by_uuid).status == "ok"
    conf.write_text("RESUME=UUID=1234-abcd\n")
    missing = boot.resume_finding(conf, by_uuid)
    assert missing.status == "warn" and "RESUME=none" in missing.hint
    (by_uuid / "1234-abcd").touch()
    assert boot.resume_finding(conf, by_uuid).status == "ok"


def _fake_run(outputs):
    def run(args, timeout=None, env=None):
        key = " ".join(args[:2])
        out = outputs.get(key)
        if out is None:
            return runner.CommandResult(tuple(args), 1, "", "")
        return runner.CommandResult(tuple(args), 0, out, "")

    return run


def test_collect_findings(monkeypatch, tmp_path):
    monkeypatch.setattr(
        runner,
        "run",
        _fake_run(
            {
                "systemd-analyze time": TIME,
                "systemd-analyze blame": BLAME,
                "systemd-analyze critical-chain": CHAIN,
                "journalctl -b": KLOG,
            }
        ),
    )
    monkeypatch.setattr(boot, "detect_virtualization", lambda: "oracle")
    monkeypatch.setattr(boot, "RESUME_CONF", tmp_path / "missing")
    crypttab = tmp_path / "crypttab"
    crypttab.write_text("# comment\nnexus UUID=abc none luks,discard\n")
    monkeypatch.setattr(boot, "CRYPTTAB", crypttab)
    report = boot.collect()
    assert report.finished and report.total_seconds is not None
    names = {f.name: f for f in report.findings}
    assert names["Boot time"].status == "warn"
    assert "turtle" in names["Kernel and initramfs"].hint
    assert "passphrase prompt" in names["Slow unit dev-mapper-nexus-root.device"].hint
    assert "Slow unit dev-mapper-nexus-root.device" in names
    assert "Slow unit apport.service" not in names  # under the threshold
    assert names["Boot wait"].detail.startswith("Gave up waiting")


def test_boot_report_cli(cli, monkeypatch):
    monkeypatch.setattr(runner, "run", _fake_run({"systemd-analyze time": TIME_UEFI}))
    monkeypatch.setattr(boot, "detect_virtualization", lambda: None)
    result = cli("system", "boot-report", "--json")
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["total_seconds"] == 20.6
    assert data["findings"][0] == {
        "name": "Boot time",
        "status": "ok",
        "detail": "20.6 s to the desktop target",
        "hint": None,
    }
    text = cli("system", "boot-report")
    assert text.exit_code == 0 and "Total" in text.output
