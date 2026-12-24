"""Managed PAM integration: backup, validated edits, disable and restore, in a temporary root."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from nexus_auth import pam_config

SDDM = Path(__file__).parent / "data" / "sddm"
KDE_FP = Path(__file__).parent / "data" / "kde-fingerprint"


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_AUTH_ROOT", str(tmp_path))
    etc = tmp_path / "etc/pam.d"
    vendor = tmp_path / "usr/lib/pam.d"
    mods = tmp_path / "usr/lib/x86_64-linux-gnu/security"
    for d in (etc, vendor, mods):
        d.mkdir(parents=True)
    for name in ("common-auth", "common-account", "common-session", "common-password"):
        (etc / name).write_text("auth required pam_unix.so\n" if name == "common-auth" else "# stub\n")
    shutil.copy(SDDM, etc / "sddm")  # SDDM ships its file in /etc
    shutil.copy(KDE_FP, vendor / "kde-fingerprint")  # kscreenlocker ships in /usr/lib/pam.d
    for m in (
        "pam_nologin.so",
        "pam_succeed_if.so",
        "pam_kwallet5.so",
        "pam_selinux.so",
        "pam_loginuid.so",
        "pam_keyinit.so",
        "pam_limits.so",
        "pam_env.so",
        "pam_nexus.so",
    ):
        (mods / m).write_text("")
    return tmp_path


def test_enable_inserts_one_line_and_changes_nothing_else(root):
    original = (root / "etc/pam.d/sddm").read_text()
    st = pam_config.enable()
    assert st["services"]["sddm"]["enabled"] and st["services"]["kde-fingerprint"]["enabled"]
    text = (root / "etc/pam.d/sddm").read_text()
    assert pam_config.strip_block(text).splitlines() == original.splitlines()
    lines = text.splitlines()
    i = lines.index(pam_config.BEGIN)
    assert "pam_nexus.so mode=login" in lines[i + 1] and "default=ignore" in lines[i + 1]
    assert lines[i + 3] == "@include common-auth"  # right before the password check
    assert "pam_succeed_if.so user != root" in "\n".join(lines[:i])  # guards stay first
    fp = (root / "etc/pam.d/kde-fingerprint").read_text()  # override written to /etc, vendor untouched
    assert "mode=lock" in fp and "default=die" in fp
    assert pam_config.BEGIN not in (root / "usr/lib/pam.d/kde-fingerprint").read_text()
    assert oct((root / "etc/pam.d/sddm").stat().st_mode & 0o777) == "0o644"


def test_enable_is_idempotent_and_backs_up(root):
    pam_config.enable()
    first = (root / "etc/pam.d/sddm").read_text()
    pam_config.enable()
    assert (root / "etc/pam.d/sddm").read_text() == first
    assert first.count(pam_config.BEGIN) == 1
    backups = pam_config.backups()
    assert len(backups) == 1 and backups[0]["files"] == {"sddm": "present", "kde-fingerprint": "absent"}


def test_common_auth_is_never_touched(root):
    before = (root / "etc/pam.d/common-auth").read_text()
    pam_config.enable()
    pam_config.disable()
    assert (root / "etc/pam.d/common-auth").read_text() == before


def test_disable_restores_the_exact_files(root):
    original = (root / "etc/pam.d/sddm").read_text()
    pam_config.enable()
    pam_config.disable()
    assert (root / "etc/pam.d/sddm").read_text().splitlines() == original.splitlines()
    assert not (root / "etc/pam.d/kde-fingerprint").exists()  # back to the vendor file


def test_refuses_when_module_missing(root):
    (root / "usr/lib/x86_64-linux-gnu/security/pam_nexus.so").unlink()
    with pytest.raises(pam_config.PamConfigError, match="not installed"):
        pam_config.enable()
    assert pam_config.BEGIN not in (root / "etc/pam.d/sddm").read_text()


def test_refuses_a_stack_without_the_password_check(root):
    (root / "etc/pam.d/sddm").write_text("auth required pam_nologin.so\nauth required pam_kwallet5.so\n")
    problems = pam_config.validate(pam_config.insert_block((root / "etc/pam.d/sddm").read_text(), "sddm"), "sddm")
    assert any("password check" in p for p in problems)
    with pytest.raises(pam_config.PamConfigError):
        pam_config.enable()


def test_validate_catches_broken_rules(root):
    assert pam_config.validate("auth [success=bogus] pam_unix.so\n", "kde-fingerprint")
    assert pam_config.validate("auth wanted pam_unix.so\n", "kde-fingerprint")
    assert pam_config.validate("@include nowhere\n", "kde-fingerprint")
    assert pam_config.validate("-auth optional pam_absent.so\n", "kde-fingerprint") == []


def test_restore_rolls_back_to_a_backup(root):
    original = (root / "etc/pam.d/sddm").read_text()
    pam_config.enable()
    first = pam_config.backups()[-1]["id"]
    (root / "etc/pam.d/sddm").write_text(original + "# local edit\n")
    pam_config.restore(first)
    assert (root / "etc/pam.d/sddm").read_text() == original
    assert not (root / "etc/pam.d/kde-fingerprint").exists()
    with pytest.raises(pam_config.PamConfigError):
        pam_config.restore("../../etc")


def test_pam_files_are_valid_for_real_pam(root):
    """The generated line parses with the real libpam (pam_wrapper) when available."""
    import os
    import subprocess

    wrapper = Path("/usr/lib/x86_64-linux-gnu/libpam_wrapper.so")
    if not wrapper.exists() or not shutil.which("pamtester") or os.geteuid() != 0:
        pytest.skip("needs pam_wrapper and pamtester")
    pam_config.enable()
    line = next(x for x in (root / "etc/pam.d/sddm").read_text().splitlines() if "pam_nexus.so" in x)
    svc = root / "wrapped"
    svc.mkdir()
    (svc / "check").write_text(line.replace("pam_nexus.so", "pam_permit.so") + "\nauth required pam_deny.so\n")
    env = dict(os.environ, LD_PRELOAD=str(wrapper), PAM_WRAPPER="1", PAM_WRAPPER_SERVICE_DIR=str(svc))
    r = subprocess.run(
        ["pamtester", "check", "alice", "authenticate"], env=env, capture_output=True, text=True, timeout=20, input=""
    )
    assert r.returncode == 0, r.stdout + r.stderr  # success=done skips the deny: control syntax is accepted
