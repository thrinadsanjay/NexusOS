#!/usr/bin/env bash
# Users & Sign-in account operations, for real, as root in a throwaway Ubuntu container:
# useradd/chpasswd/usermod/chage/userdel, faillock, pam-auth-update and pamtester sign-ins.
# Never run on a developer's machine directly; it changes /etc/passwd and /etc/pam.d.
set -euo pipefail
IMAGE="${1:-ubuntu:26.04}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

docker run --rm -v "$ROOT:/src:ro" "$IMAGE" bash -euo pipefail -c '
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null
apt-get install -y -qq python3 python3-pydantic python3-yaml libpam-pwquality libpam-u2f pamtester passwd login >/dev/null 2>&1
install -m 0644 /src/authentication/pam-configs/* /usr/share/pam-configs/
export PYTHONPATH=/src/command-center/backend:/src/command-center/privileged-agent
pass() { echo "PASS  $*"; }
signin() { echo "$2" | pamtester login "$1" authenticate >/dev/null 2>&1 && echo ok || echo denied; }

useradd -m -s /bin/bash -G sudo admin1   # the administrator doing the work (uid 1000)
echo "admin1:test-Admin-Pass-1" | chpasswd

python3 -I - <<"PY"
import sys, threading
sys.path[:0] = ["/src/command-center/backend", "/src/command-center/privileged-agent"]
from nexus_agent import ops, users_ops as u
from nexus_core import accounts
from nexus_core.errors import NexusError
import pwd, grp, subprocess

ctx = ops.Context(lambda e: None, threading.Event(), pwd.getpwnam("admin1").pw_uid)
def signin(name, pw):
    return subprocess.run(["pamtester", "login", name, "authenticate"], input=pw + "\n", text=True,
                          capture_output=True).returncode == 0
def groups(name):
    return {g.gr_name for g in grp.getgrall() if name in g.gr_mem}

u._create(u.CreateParams(name="carol", full_name="Carol C", password="test-Carol-Pass-1", administrator=False), ctx)
assert pwd.getpwnam("carol").pw_gecos == "Carol C" and signin("carol", "test-Carol-Pass-1")
assert not signin("carol", "wrong") and "sudo" not in groups("carol")
print("PASS  create: account, home, password works, not an administrator")

u._update(u.UpdateParams(name="carol", administrator=True, groups=["plugdev"]), ctx)
assert {"sudo", "plugdev"} <= groups("carol") and "users" not in groups("carol")
print("PASS  update: administrator + groups")

try:
    u._update(u.UpdateParams(name="carol", groups=["docker"]), ctx); raise SystemExit("docker accepted")
except Exception as e:
    assert "docker" in str(e) or "groups" in str(e)
print("PASS  docker group refused")

u._update(u.UpdateParams(name="carol", locked=True), ctx)
assert not signin("carol", "test-Carol-Pass-1")
assert u._info(u.FailuresParams(name="carol"), ctx)["locked"]
u._update(u.UpdateParams(name="carol", locked=False, expires="2099-12-31"), ctx)
assert signin("carol", "test-Carol-Pass-1")
assert u._info(u.FailuresParams(name="carol"), ctx)["expires"] == "Dec 31, 2099"
print("PASS  lock blocks sign-in, unlock restores it, expiry set and read back")

u._password(u.PasswordParams(name="carol", password="test-Carol-Pass-2", must_change=True), ctx)
assert signin("carol", "test-Carol-Pass-2") and not signin("carol", "test-Carol-Pass-1")
shadow = open("/etc/shadow").read()
assert "test-Carol-Pass-2" not in shadow and ":0:" in [l for l in shadow.splitlines() if l.startswith("carol:")][0]
print("PASS  password set (hashed, never stored as text), must change at next sign-in")

for bad in (lambda: u._delete(u.DeleteParams(name="admin1"), ctx),
            lambda: u._update(u.UpdateParams(name="admin1", administrator=False), ctx),
            lambda: u._password(u.PasswordParams(name="root", password="x" * 12), ctx)):
    try:
        bad(); raise SystemExit("guard rail missing")
    except NexusError:
        pass
print("PASS  guard rails: no self-delete, no self-demote, no system accounts")

u._policy(accounts.Policy(min_length=10, min_classes=3, lockout_attempts=3, lockout_minutes=5), ctx)
assert "pam_faillock.so" in open("/etc/pam.d/common-auth").read()
for _ in range(3):
    assert not signin("carol", "wrong")
assert not signin("carol", "test-Carol-Pass-2")  # locked out now
assert u._info(u.FailuresParams(name="carol"), ctx)["failures"] == 3
u._reset_failures(u.FailuresParams(name="carol"), ctx)
assert signin("carol", "test-Carol-Pass-2")
print("PASS  lockout after 3 failures, cleared by an administrator")
pq = open("/etc/security/pwquality.conf.d/50-nexusos.conf").read()
assert "minlen = 10" in pq and "minclass = 3" in pq
print("PASS  password rules written")

u._methods(u.MethodsParams(method="security_key", enabled=True), ctx)
auth = open("/etc/pam.d/common-auth").read()
assert "pam_u2f.so" in auth and signin("carol", "test-Carol-Pass-2")
u._methods(u.MethodsParams(method="security_key", enabled=False), ctx)
u._policy(accounts.Policy(lockout_attempts=0), ctx)
auth = open("/etc/pam.d/common-auth").read()
assert "pam_u2f.so" not in auth and "pam_faillock.so" not in auth and signin("carol", "test-Carol-Pass-2")
print("PASS  security key on (password still works without a key), then off; lockout off")

from nexus_core import login_screen as ls
u._autologin(u.AutologinParams(name="carol"), ctx)
assert accounts.autologin_user() == "carol"
u._autologin(u.AutologinParams(name=""), ctx)
assert accounts.autologin_user() == ""
print("PASS  automatic sign-in on and off")

# your own password, as carol, through the real passwd (needs the current one; rules apply)
u._password(u.PasswordParams(name="carol", password="test-Carol-Pass-2"), ctx)  # clear "must change"
u._policy(accounts.Policy(min_length=10, min_classes=3), ctx)
def own(cur, new):
    code = """
import sys
from nexus_core import accounts
try:
    accounts.change_own_password(sys.argv[1], sys.argv[2]); print("changed")
except Exception as e:
    print("refused:", e.hint)
"""
    r = subprocess.run(["runuser", "-u", "carol", "--", "env", "PYTHONPATH=/src/command-center/backend",
                        "python3", "-c", code, cur, new], capture_output=True, text=True)
    return r.stdout.strip() or "stderr: " + r.stderr.strip()[-400:]
r = own("wrong-current", "test-Brand-New-3"); assert r.startswith("refused") and "wrong" in r, r
r = own("test-Carol-Pass-2", "short"); assert r.startswith("refused"), r
r = own("test-Carol-Pass-2", "test-Brand-New-3"); assert r == "changed", r
assert signin("carol", "test-Brand-New-3")
print("PASS  own password via passwd: wrong current refused, too short refused, change works")

u._delete(u.DeleteParams(name="carol", remove_home=True), ctx)
try:
    pwd.getpwnam("carol"); raise SystemExit("still there")
except KeyError:
    pass
import os
assert not os.path.exists("/home/carol")
print("PASS  delete with home folder")
PY
'
