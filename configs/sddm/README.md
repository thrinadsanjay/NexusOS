# SDDM (login screen)

* `nexusos-theme` ships the `nexus` greeter theme in `/usr/share/sddm/themes/nexus/`
  (source: `desktop/sddm/nexus/`). Original NexusOS design: the Aurora landscape, the
  horizontal logo, a clock, and a login card with the user's picture (or initial), the
  password field, other users / "Other user…" and Caps Lock / wrong-password messages;
  session and keyboard-layout choosers and Sleep / Restart / Shut down at the bottom. It uses
  only SDDM's documented QML API (`sddm`, `userModel`, `sessionModel`, `keyboard`, `config`)
  and Qt 6 (`QtVersion=6`).
* `nexusos-desktop` ships `/etc/sddm.conf.d/50-nexusos.conf`: `Current=nexus`, a Wayland
  greeter, and no on-screen keyboard (SDDM's default `InputMethod=qtvirtualkeyboard` pops a
  keyboard over the card whenever the password field has focus).
* The lock screen (`configs/kde/xdg/kscreenlockerrc`) shows the same Aurora landscape.

Preview without a VM: `sddm-greeter-qt6 --test-mode --theme desktop/sddm/nexus` (power
buttons are hidden in test mode).
