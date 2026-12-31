# NexusOS sign-in methods (nexus-auth)

Face unlock, Nexus Phone Key, Bluetooth proximity and remote tap-to-unlock for the sign-in
screen (SDDM) and the Plasma lock screen. Every user sets up their own methods under
**Command Center → (your picture, bottom left) → Edit profile**. Administrators find the
services, recovery, password rules and the phone camera under **Users & Sign-in**, and another
person's methods under Users & Sign-in → (user) → **Sign-in methods…**.

The rules everything follows:

- Linux accounts are the identity; **PAM decides**. Nothing edits sessions or calls
  `loginctl unlock-session`.
- **The password always works.** No setting turns it off, and every failure of a NexusOS
  method (daemon stopped, camera missing, phone unreachable) falls through to it.
- **Bluetooth proximity never authenticates.** It can wake the screen; that is all.
- A phone belongs to exactly **one account**. It can't approve another account's sign-in,
  and the same phone can't be paired with two accounts.
- Nothing is logged that could be used to sign in: no private keys, face data, passwords,
  pairing secrets or signatures.

## Parts

| Part | Runs as | What it does |
| --- | --- | --- |
| `nexus-authd.service` | root | Policies, paired phones, challenges, PAM requests, audit log. Unix socket `/run/nexus-auth/authd.sock`. |
| `pam_nexus.so` | inside SDDM / kscreenlocker | Asks authd and shows its messages. Fails safe to the password. |
| `nexus-phone-key.service` | `nexus-auth` | HTTPS (port 47820, local network only) for the Android app. Relays to authd; decides nothing. |
| `nexus-face-auth.service` | `nexus-auth` (+`video`) | Camera, face detection (YuNet) and recognition (SFace). |
| `nexus-proximity.service` | `nexus-auth` (+`bluetooth`) | BLE scanning for paired phones; reports to authd. |
| `nexus-phone-camera.service` | `nexus-auth` (+`video`) | A paired phone as the webcam of the whole computer: TLS port 47821 (local network only), writes to the v4l2loopback device "Nexus Phone Camera". Off until an administrator turns it on. |
| `nexus-auth-agent.service` | the user (systemd `--user`) | Wakes the lock screen for proximity and remote unlock. |
| `nexus-auth-pam` | root (via the admin helper) | Adds/removes the PAM lines with backup, validation and restore. |

Only `nexus-authd` starts at install. The Command Center starts the Phone Key, face,
proximity and phone camera services when someone sets them up. On systems installed before
2.0 without `nexus-auth`, Users & Sign-in offers **Install**.

## Defaults (per user)

| Method | Default |
| --- | --- |
| Password | always on |
| Face unlock | off until enrolled, then the user turns it on |
| Phone Key approval | on, counts once a phone is paired |
| Bluetooth proximity | off; needs a paired phone and opt-in |
| Remote unlock | off; needs a paired phone and opt-in |

Changing your own methods asks for your own password (polkit
`org.nexusos.auth.manage-self`). Managing another account (for example revoking someone's
phone) needs an administrator (`org.nexusos.auth.manage-others`).

## How each method works

### Phone Key

Pairing (Add phone, 7 steps):

1. The Command Center starts `nexus-phone-key` and allows port 47820 from the local network
   in the firewall.
2. A QR code shows this computer's addresses, the SHA-256 fingerprint of its Phone Key
   certificate, the account name and a one-time 32-byte secret. It expires after 5 minutes
   and is only shown on the owner's screen.
3. The app makes two P-256 keys in the Android Keystore: a *device key* that signs requests
   and an *approval key* that needs the fingerprint or PIN for every signature. Private keys
   never leave the phone.
4. The app connects with TLS, checks that the certificate matches the fingerprint from the QR
   code, and sends both public keys. The message carries an HMAC made with the one-time
   secret, and each key signs it to prove the phone holds it.
5. Both screens show the same 6-digit code. Only when the owner confirms is the phone
   registered, to that account only.

Signing in:

1. The lock screen (or SDDM with an empty password field) calls `pam_nexus.so`. authd makes
   a challenge for each of the account's phones. The challenge holds the computer
   fingerprint, uid, user name, session type, device id, a random nonce and an expiry of
   60 seconds.
2. The app sees it (`GET /v1/status`, signed with the device key; replayed or stale
   requests are refused) and asks for the fingerprint or PIN.
3. The approval key signs the exact challenge bytes. authd then checks:
   - the signature;
   - that the challenge was issued to this device;
   - the account and the computer;
   - the expiry;
   - that the challenge is unused.

   Only then does it answer PAM with success.

### Remote unlock

With remote unlock on, the app shows a locked computer with an **Unlock** button:

1. The phone asks for a fresh `remote` challenge and signs it after the biometric prompt.
2. authd keeps a 30-second, single-use grant and asks the user's session agent to wake the
   lock screen.
3. The lock screen's own PAM stack (`kde-fingerprint`) runs `pam_nexus.so`, which consumes
   the grant.

A grant only works on the lock screen of that account, never at the sign-in screen.

### Face unlock

Pick a camera, take samples, then use Test. NexusOS stores only 128-number SFace embeddings,
encrypted with a key that only the face service can read. Pictures and video are never saved.

The models (YuNet 230 KB, SFace 39 MB) are downloaded once from the OpenCV model zoo at
commit `48b10fa` and checked against pinned SHA-256 digests; a file that doesn't match is
deleted. An ordinary RGB webcam can be fooled by a photo: the page warns about it, and
face unlock is never used for administrator prompts (`sudo`, polkit).

### Bluetooth proximity

The app advertises 12 bytes of BLE service data (in the scan response; the advertisement carries the service UUID) (UUID `6e657875-736f-5320-7068-6f6e656b6579`):
an HMAC of the current 30-second window, keyed with a secret shared during pairing and kept
encrypted by authd. The MAC address is ignored. A matching phone is shown as *near* with
its signal strength and can wake the screen. Proximity alone never unlocks or signs in.

### Phone camera

For every application on the computer (video calls, OBS, the browser), not a sign-in method.
An administrator turns it on under Users & Sign-in → **Phone camera**; that starts
`nexus-phone-camera` (which loads `v4l2loopback` with the label "Nexus Phone Camera") and
opens port 47821 to the local network only. In the app, **Use as camera** on a paired
computer:

1. the phone sends a signed `POST /v1/camera/start` to Phone Key; authd checks the pairing and
   that the camera service runs, and returns a one-time token (30 s, kept hashed);
2. the phone opens TLS to port 47821 (the certificate pinned at pairing), sends
   `{"token", "rotation", "mirror"}` and then JPEG pictures, each with a 4-byte length (0 ends);
3. the service claims the token from authd (once), rotates and letterboxes each picture to
   1280x720 and writes it to the device; with no phone streaming it shows a waiting picture.

The kernel module comes from `linux-modules-v4l2loopback-generic` (Ubuntu's generic kernel;
recommended by `nexus-auth`). Before the service starts, `nexus-phone-camera --load-module`
(as root) creates the device and logs why it couldn't: the module is missing, or another
program (OBS) already loaded `v4l2loopback` with its own devices. The Command Center shows
that reason when the switch can't start the service.

One phone at a time. Every 5 s the service asks authd whether the phone is still paired: a
revoked phone's stream ends. Pictures are not stored. The phone shows a notification with
**Stop** for as long as it streams; the Command Center shows who is streaming. Face unlock
never reads from software cameras (`/sys/devices/virtual/video4linux`), so a picture sent
from a phone can't be used to sign in.

## PAM integration

`nexus-auth-pam enable` (run by the Command Center through the admin helper) adds one line:

```
# sddm (sign-in screen): only when the password field is left empty
auth [success=done authinfo_unavail=ignore ignore=ignore default=ignore] pam_nexus.so mode=login
# kde-fingerprint (lock screen, runs next to the password field)
auth [success=done authinfo_unavail=ignore ignore=ignore default=die] pam_nexus.so mode=lock
```

- `common-auth` (sudo, ssh, TTY logins) is never touched.
- kscreenlocker ships its files in `/usr/lib/pam.d`. NexusOS writes a managed copy to
  `/etc/pam.d/kde-fingerprint` instead of editing the package's file.
- Every change is backed up to `/var/lib/nexus-auth/pam-backup/<time>/` first (the last 10
  are kept).
- Each new file is validated before it replaces the old one: rule syntax, installed modules,
  include targets, the password check still present, and no line outside the managed block
  changed. A file that fails validation is never installed, and the replace is atomic.
- With a fingerprint reader, the NexusOS line runs before `pam_fprintd` on the lock screen.

## Rollback and recovery

| Situation | Do this |
| --- | --- |
| Turn everything off | `sudo nexus-auth-pam disable` (removes exactly the managed lines; the lock-screen file goes back to the package version) |
| Go back to an earlier state | `sudo nexus-auth-pam backups`, then `sudo nexus-auth-pam restore <id>` |
| Stop a service | `sudo systemctl disable --now nexus-phone-key` (or `nexus-face-auth`, `nexus-proximity`, `nexus-authd`) |
| Lost a phone | Another signed-in session or an administrator: **Revoke** in the Command Center. Revocation is immediate (open challenges and grants are cancelled). |
| Can't sign in graphically | The password still works on the sign-in screen and on a TTY (Ctrl+Alt+F3). From recovery mode: `nexus-auth-pam disable`. |
| Remove the package | `apt remove nexus-auth` runs `nexus-auth-pam disable` first; `apt purge` also deletes paired phones, face data, the certificate and the audit log. |

## Audit log

`/var/log/nexus-auth/audit.jsonl` (readable by root only): time, user, method, device, result,
reason, PAM service. Users see their own history on the Security & Authentication page.
Values are length-limited and anything that looks like a key, token or password is replaced
with `[redacted]`.

## Limits and rate limiting

| What | Limit |
| --- | --- |
| Failed PAM requests per account | 8 in 5 minutes, then 5 minutes of password-only |
| Phone approvals | 10 a minute per phone |
| Pairing attempts | 5 in 5 minutes per account and per address |
| HTTPS requests | 120 a minute per address; private addresses only |
| Challenges | 60 s, single use |
| Signed requests | ±90 s clock window; nonces never reused |

## The Android app

The source is in `phone-key/android`; see [phone-key/README.md](../phone-key/README.md). CI builds a debug APK
(workflow *Nexus Phone Key (Android)*) and checks the app's protocol code against vectors generated from
authd itself.

## Tests

`authentication/tests` (run by the Python and Security workflows) cover:

- policy rules;
- pairing, including wrong secrets, foreign keys, the same phone on two accounts, and the
  confirmation code;
- every challenge binding, expiry and replay;
- two users with two phones, each limited to its own account;
- immediate revocation, remote-unlock grants, proximity tokens, and audit redaction;
- PAM file backup, validation, disable and restore in a temporary root;
- the HTTPS service with a certificate-pinning client.

`test_pam_module.py` builds `pam_nexus.so` and runs it with the real libpam under
`pam_wrapper` and `pamtester` (no system PAM file is touched). It covers unlock after
approval, stepping aside when nothing is set up, the daemon being down, refusing a socket
not owned by root, typed versus empty passwords at the sign-in screen, and cross-account
attempts.

## Still to verify on real hardware

These can't run in CI containers:

- the camera pipeline with the downloaded models;
- BLE scanning with a radio;
- that the Plasma 6.6 lock screen starts its non-interactive PAM stack when
  `SimulateUserActivity` wakes it (remote unlock depends on this; otherwise the grant expires
  unused after 30 s and nothing unlocks);
- the Android app on a phone;
- the phone camera into a real `v4l2loopback` device and video-call apps (CI covers the
  protocol, the token checks, JPEG conversion and the device format, not the kernel module).
