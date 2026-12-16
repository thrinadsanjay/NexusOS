# shellcheck shell=sh
# Installed as /etc/xdg/plasma-workspace/env/nexusos-xdg.sh by nexusos-desktop.
# startplasma sources this before launching the session: prepend the NexusOS
# defaults directory so KDE reads NexusOS kdeglobals/konsolerc/etc. as the lowest
# priority system defaults. User configuration in ~/.config always takes precedence.
case ":${XDG_CONFIG_DIRS:-/etc/xdg}:" in
    *:/usr/share/nexusos/xdg:*) ;;
    *) XDG_CONFIG_DIRS="/usr/share/nexusos/xdg:${XDG_CONFIG_DIRS:-/etc/xdg}"; export XDG_CONFIG_DIRS ;;
esac
# NexusOS application names (Nexus Shell, Nexus Vault, ...): renamed .desktop copies generated
# by nexusos-desktop come before the originals. Unset XDG_DATA_DIRS means the spec default.
case ":${XDG_DATA_DIRS:-/usr/local/share:/usr/share}:" in
    *:/var/lib/nexusos/xdg-data:*) ;;
    *) XDG_DATA_DIRS="/var/lib/nexusos/xdg-data:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"; export XDG_DATA_DIRS ;;
esac
