# SDDM (login screen)

* `nexusos-theme` ships four login screens, all drawn by one greeter
  (`desktop/sddm/nexus/Main.qml`) and chosen with `layout=` in each theme's `theme.conf`:

  | Theme id | Name | Layout |
  |---|---|---|
  | `nexus` (default) | Aurora Glass | frosted card over the Aurora landscape |
  | `nexus-minimal` | Centered Minimal | big clock, avatar and a pill password field |
  | `nexus-console` | Engineering Console | split screen with a system card |
  | `nexus-spotlight` | User Spotlight | account carousel with the selected user centred |

  The variants (`desktop/sddm/variants/`) hold only `metadata.desktop` and `theme.conf`; the
  package copies the shared greeter and icons into each. Every screen has the user's picture
  (or initial), "Other user…", Caps Lock / wrong-password messages, session and keyboard-layout
  choosers and Sleep / Restart / Shut down. Only SDDM's documented QML API is used (`sddm`,
  `userModel`, `sessionModel`, `keyboard`, `config`), Qt 6 (`QtVersion=6`).
* Pick one in **Command Center → System Settings → Login screen** (administrator password). The
  privileged agent's `login.theme` operation writes `/etc/sddm.conf.d/60-nexusos-login-theme.conf`
  and corrects a later `Current=` (for example KDE's `kde_settings.conf`); the new screen shows at
  the next sign-in. The lock screen does not change.
* `nexusos-desktop` ships `/etc/sddm.conf.d/50-nexusos.conf`: `Current=nexus`, a Wayland
  greeter, and no on-screen keyboard (SDDM's default `InputMethod=qtvirtualkeyboard` pops a
  keyboard over the card whenever the password field has focus).
* The lock screen (`configs/kde/xdg/kscreenlockerrc`) shows the same Aurora landscape.

Preview without a VM: `sddm-greeter-qt6 --test-mode --theme desktop/sddm/nexus` (power
buttons are hidden in test mode). Without SDDM, render any layout offscreen with mocked users:

    python3 scripts/validation/sddm/render-greeter.py --layout console --state failed --out /tmp/console.png

The preview pictures in `desktop/sddm/previews/` come from this script (640x360); render them
again after changing the greeter.
