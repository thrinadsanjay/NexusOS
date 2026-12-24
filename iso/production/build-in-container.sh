#!/bin/bash
# shellcheck disable=SC2016  # mmdebstrap hooks and dpkg-query formats are expanded by those tools
# Build the NexusOS test ISO. Runs INSIDE a disposable ubuntu:26.04 container started by
# iso/production/build.sh: /repo (read-only checkout), /debs (NexusOS .debs), /out (results).
# Everything is written below $WORK in the container; no host disk or device is touched.
set -euo pipefail

WORK=${WORK:-/work}
ROOTFS=$WORK/rootfs
ISO=$WORK/iso
REPO=/repo
SUITE=resolute
ARCHIVE=${NEXUSOS_ARCHIVE:-http://archive.ubuntu.com/ubuntu}
SECURITY=${NEXUSOS_SECURITY_ARCHIVE:-http://security.ubuntu.com/ubuntu}
STAMP=$(date -u +%Y%m%d)
# ISO name from the build version (scripts/release/set-version.py): a release is
# nexusos-1.0.0-amd64.iso, anything else carries its build date: nexusos-1.0.0-rc1-<date>-amd64.iso
BUILD_ID=$(sed -n 's/^NEXUSOS_BUILD="\(.*\)"/\1/p' /repo/configs/os-release/nexusos-release)
case "${BUILD_ID:-dev}" in
    *-*|dev) DEFAULT_NAME="nexusos-${BUILD_ID:-dev}-$STAMP-amd64"; VOLID="NexusOS ${BUILD_ID:-dev} amd64" ;;
    *) DEFAULT_NAME="nexusos-$BUILD_ID-amd64"; VOLID="NexusOS $BUILD_ID amd64" ;;
esac
NAME=${NEXUSOS_ISO_NAME:-$DEFAULT_NAME}
VOLID=${VOLID:0:32}   # ISO 9660 volume label limit

log() { printf '\n== %s\n' "$*"; }
in_root() { chroot "$ROOTFS" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LANG=C.UTF-8 DEBIAN_FRONTEND=noninteractive "$@"; }

mounted=()
mount_chroot() {
    for m in dev dev/pts proc sys run; do mkdir -p "$ROOTFS/$m"; done
    mount --bind /dev "$ROOTFS/dev" && mounted+=("$ROOTFS/dev")
    mount -t devpts devpts "$ROOTFS/dev/pts" && mounted+=("$ROOTFS/dev/pts")
    mount -t proc proc "$ROOTFS/proc" && mounted+=("$ROOTFS/proc")
    mount -t sysfs sysfs "$ROOTFS/sys" && mounted+=("$ROOTFS/sys")
    mount -t tmpfs tmpfs "$ROOTFS/run" && mounted+=("$ROOTFS/run")
}
umount_chroot() {
    local i
    for ((i = ${#mounted[@]} - 1; i >= 0; i--)); do umount -l "${mounted[$i]}" 2>/dev/null || true; done
    mounted=()
}
trap umount_chroot EXIT

# ---------------------------------------------------------------------------- tools
log "build tools"
export DEBIAN_FRONTEND=noninteractive
if command -v update-ca-certificates >/dev/null; then update-ca-certificates >/dev/null 2>&1 || true; fi
apt-get update -qq
apt-get install -y -qq --no-install-recommends mmdebstrap squashfs-tools xorriso grub-pc-bin grub-efi-amd64-bin \
    grub-efi-amd64-signed shim-signed grub2-common grub-common mtools dosfstools dpkg-dev apt-utils python3-yaml \
    ca-certificates zstd gpg >/dev/null

# ---------------------------------------------------------------------------- local repository of NexusOS packages
log "local NexusOS package repository"
mkdir -p "$WORK/localrepo"
cp /debs/*.deb "$WORK/localrepo/"
(cd "$WORK/localrepo" && apt-ftparchive packages . > Packages && apt-ftparchive release . > Release)
find "$WORK/localrepo" -name '*.deb' -printf '   %f\n' | sort

# ---------------------------------------------------------------------------- root filesystem
PKGS=$(python3 "$REPO/iso/production/package-set.py" "$REPO/manifests" base desktop)
log "root filesystem: $(tr ',' '\n' <<<"$PKGS" | wc -l) requested packages (+ dependencies and recommends)"
# Quick rebuilds (build.sh --quick): the installed base system is saved once, keyed by the
# package set and archive, and later builds restore it and reinstall only the NexusOS packages.
BASE_KEY=$(printf '%s|%s|%s|%s|base-v1' "$PKGS" "$SUITE" "$ARCHIVE" "$SECURITY" | sha256sum | cut -c1-16)
BASE_FILE=/base/rootfs-$BASE_KEY.tar.zst
BASE_MAX_DAYS=${NEXUSOS_BASE_MAX_DAYS:-14}
# The NexusOS update repository (nexusos-archive-keyring: source, key, APT pin) is part of every
# image that can have it, next to the Ubuntu archive. Its package exists once the maintainer has
# created the archive key (scripts/release/create-archive-key.sh). A release image without it
# could never be updated from NexusOS, so a release build refuses to continue. Added after
# BASE_KEY: quick builds reinstall every package from /debs on the saved base anyway.
UPDATES_REPO=""
if compgen -G "/debs/nexusos-archive-keyring_*.deb" >/dev/null; then
    UPDATES_REPO=1
    PKGS="$PKGS,nexusos-archive-keyring"
else
    case "${BUILD_ID:-dev}" in
        *-*|dev)
            echo "WARNING: no nexusos-archive-keyring package: this test image has no NexusOS update repository" >&2
            echo "         (create the archive key: scripts/release/create-archive-key.sh)" >&2 ;;
        *)
            if [ -z "${NEXUSOS_ALLOW_NO_UPDATE_REPO:-}" ]; then
                echo "ERROR: release $BUILD_ID needs the NexusOS update repository (nexusos-archive-keyring)." >&2
                echo "       Create the archive key (scripts/release/create-archive-key.sh) and rebuild the packages." >&2
                exit 1
            fi ;;
    esac
fi

full_rootfs() {
    rm -rf "$ROOTFS"
    # Downloaded packages are kept in /cache (build/apt-cache on the host) while they arrive, so a
    # rerun after a failure or on a slow connection only fetches what is missing. apt verifies
    # every cached file against the archive's checksums before using it.
    save_cache() {
        if [ -d /cache ] && [ -d "$ROOTFS/var/cache/apt/archives" ]; then
            cp -n "$ROOTFS"/var/cache/apt/archives/*.deb /cache/ 2>/dev/null || true
        fi
    }
    if [ -d /cache ]; then
        echo "   package cache: $(find /cache -maxdepth 1 -name '*.deb' | wc -l) files"
        ( while sleep 30; do save_cache; done ) &
        saver=$!
    fi
    status=0
    mmdebstrap --mode=root --variant=apt --format=directory \
        --components=main,restricted,universe,multiverse \
        --aptopt='APT::Install-Recommends "true"' \
        --aptopt='Acquire::Retries "5"' \
        --aptopt='Acquire::http::Timeout "60"' \
        --aptopt='Acquire::https::Timeout "60"' \
        --aptopt='Acquire::http::Pipeline-Depth "0"' \
        --dpkgopt='force-unsafe-io' \
        --setup-hook='mkdir -p "$1/etc/apt/preferences.d"' \
        --setup-hook='[ -d /cache ] && mkdir -p "$1/var/cache/apt/archives" && find /cache -maxdepth 1 -name "*.deb" -exec cp -t "$1/var/cache/apt/archives/" {} + || true' \
        --skip=download/empty \
        --setup-hook='printf "Package: plasma-discover* flatpak snapd ubiquity* kubuntu-*\nPin: version *\nPin-Priority: -1\n" > "$1/etc/apt/preferences.d/nexusos-image.pref"' \
        --include="$PKGS" \
        "$SUITE" "$ROOTFS" \
        "deb $ARCHIVE $SUITE main restricted universe multiverse" \
        "deb $ARCHIVE $SUITE-updates main restricted universe multiverse" \
        "deb $SECURITY $SUITE-security main restricted universe multiverse" \
        "deb [trusted=yes] copy://$WORK/localrepo ./" || status=$?
    if [ -n "${saver:-}" ]; then   # may have exited already: never fail the build here
        kill "$saver" 2>/dev/null || true
        wait "$saver" 2>/dev/null || true
    fi
    save_cache
    [ "$status" -eq 0 ] || { echo "root filesystem failed (exit $status); downloaded packages are kept for the next run" >&2; exit "$status"; }
}

quick_rootfs() {   # restore the saved base system, then reinstall the NexusOS packages
    rm -rf "$ROOTFS"
    mkdir -p "$ROOTFS"
    # SELinux labels of a build host (RHEL, Fedora) are not part of an Ubuntu system and cannot be
    # set in the build container: older saved bases may carry them, leave them out
    tar --zstd -xpf "$BASE_FILE" -C "$ROOTFS" --numeric-owner --xattrs --xattrs-include='*' \
        --xattrs-exclude='security.selinux' --acls
    mkdir -p "$ROOTFS/tmp/nexus-localrepo"
    cp "$WORK"/localrepo/* "$ROOTFS/tmp/nexus-localrepo/"
    {
        echo "deb $ARCHIVE $SUITE main restricted universe multiverse"
        echo "deb $ARCHIVE $SUITE-updates main restricted universe multiverse"
        echo "deb $SECURITY $SUITE-security main restricted universe multiverse"
    } > "$ROOTFS/etc/apt/sources.list"
    echo "deb [trusted=yes] file:/tmp/nexus-localrepo ./" > "$ROOTFS/etc/apt/sources.list.d/nexus-local.list"
    # The image's packages come from the local repository above; the online NexusOS update
    # repository (nexusos-archive-keyring) stays out of this build's apt calls.
    local online="$ROOTFS/etc/apt/sources.list.d/nexusos.sources"
    [ -e "$online" ] && mv "$online" "$online.nexusos-build"
    [ -d /cache ] && find /cache -maxdepth 1 -name '*.deb' -exec cp -n -t "$ROOTFS/var/cache/apt/archives/" {} + 2>/dev/null
    local names
    names=$(for d in /debs/*.deb; do dpkg-deb -f "$d" Package; done | sort -u | tr '\n' ' ')
    mount_chroot
    # network for apt inside the restored system: the container's DNS settings (restored after)
    # and the proxy settings in_root would otherwise drop
    local resolv_backup=""
    if [ -e "$ROOTFS/etc/resolv.conf" ] || [ -L "$ROOTFS/etc/resolv.conf" ]; then
        resolv_backup="$ROOTFS/etc/resolv.conf.nexusos-build"
        mv "$ROOTFS/etc/resolv.conf" "$resolv_backup"
    fi
    cp /etc/resolv.conf "$ROOTFS/etc/resolv.conf"
    local net_env=()
    for var in http_proxy https_proxy HTTP_PROXY HTTPS_PROXY no_proxy NO_PROXY; do
        [ -n "${!var:-}" ] && net_env+=("$var=${!var}")
    done
    in_root "${net_env[@]}" apt-get update -qq
    # --reinstall: a rebuilt package often keeps its version number
    # shellcheck disable=SC2086  # one argument per package name
    in_root "${net_env[@]}" apt-get install -y -qq --reinstall -o Dpkg::Options::=--force-unsafe-io \
        -o Dpkg::Options::=--force-confnew $names >/dev/null
    in_root apt-get clean
    rm -f "$ROOTFS/etc/resolv.conf"
    [ -n "$resolv_backup" ] && mv "$resolv_backup" "$ROOTFS/etc/resolv.conf"
    umount_chroot
    rm -rf "$ROOTFS/tmp/nexus-localrepo" "$ROOTFS/etc/apt/sources.list.d/nexus-local.list"
    if [ -e "$online.nexusos-build" ]; then
        if [ -e "$online" ]; then rm -f "$online.nexusos-build"; else mv "$online.nexusos-build" "$online"; fi
    fi
    echo "   reinstalled $(wc -w <<<"$names") NexusOS packages on the saved base system"
}

base_age_days() { echo $(( ( $(date +%s) - $(stat -c %Y "$BASE_FILE") ) / 86400 )); }
if [ -n "${QUICK:-}" ] && [ -z "${REFRESH_BASE:-}" ] && [ -f "$BASE_FILE" ] && [ "$(base_age_days)" -lt "$BASE_MAX_DAYS" ]; then
    log "root filesystem: saved base system $BASE_KEY ($(base_age_days) days old) + NexusOS packages"
    quick_rootfs
else
    full_rootfs
    if [ -n "${QUICK:-}" ] && [ -d /base ]; then
        log "saving the base system for quick rebuilds ($BASE_KEY)"
        tar --zstd -cpf "$BASE_FILE.tmp" -C "$ROOTFS" --numeric-owner --xattrs --xattrs-include='*' \
            --xattrs-exclude='security.selinux' --acls --one-file-system .
        mv "$BASE_FILE.tmp" "$BASE_FILE"
        find /base -maxdepth 1 -name 'rootfs-*.tar.zst' ! -name "$(basename "$BASE_FILE")" -delete
        echo "   $(du -h "$BASE_FILE" | cut -f1) in build/rootfs-cache/"
    fi
fi

# ---------------------------------------------------------------------------- configure the image
log "configure the image"
rm -f "$ROOTFS/etc/apt/sources.list" "$ROOTFS/etc/apt/sources.list.d/"*.list "$ROOTFS/etc/apt/preferences.d/nexusos-image.pref"
# mmdebstrap leaves its build-time options in the image: force-unsafe-io must never reach an
# installed system (package installs would not survive a power loss), nor the download timeouts.
rm -f "$ROOTFS/etc/dpkg/dpkg.cfg.d/99mmdebstrap" "$ROOTFS/etc/apt/apt.conf.d/99mmdebstrap"
cat > "$ROOTFS/etc/apt/sources.list.d/ubuntu.sources" <<EOF
Types: deb
URIs: http://archive.ubuntu.com/ubuntu
Suites: $SUITE $SUITE-updates $SUITE-backports
Components: main restricted universe multiverse
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg

Types: deb
URIs: http://security.ubuntu.com/ubuntu
Suites: $SUITE-security
Components: main restricted universe multiverse
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
EOF
# The installer's EFI step installs shim-signed and the signed GRUB from the medium.
# Test image: the on-disc repository is not signed yet (a NexusOS archive key is planned).
cat > "$ROOTFS/etc/apt/sources.list.d/cdrom.sources" <<EOF
Types: deb
URIs: file:/cdrom
Suites: $SUITE
Components: main
Trusted: yes
EOF
if [ -n "$UPDATES_REPO" ]; then
    online="$ROOTFS/etc/apt/sources.list.d/nexusos.sources"
    if [ ! -f "$online" ] || [ ! -f "$ROOTFS/etc/apt/preferences.d/nexusos.pref" ]; then
        echo "ERROR: nexusos-archive-keyring is installed but its APT source or pin is missing" >&2
        exit 1
    fi
    updates_uri=$(sed -n 's/^URIs: //p' "$online")
    updates_suite=$(sed -n 's/^Suites: //p' "$online")
    echo "   NexusOS updates: $updates_uri $updates_suite (with the Ubuntu archive)"
    # Installed systems run apt update against it: warn while the channel is not published yet
    # (apt would report a missing Release file). The build itself never uses it.
    if ! python3 - "$updates_uri/dists/$updates_suite/InRelease" <<'PY'
import sys, urllib.request
try:
    urllib.request.urlopen(urllib.request.Request(sys.argv[1], method="HEAD"), timeout=20)
except Exception as exc:  # noqa: BLE001 - any failure means "not reachable from here"
    print(f"   {exc}", file=sys.stderr)
    sys.exit(1)
PY
    then
        echo "WARNING: $updates_uri/dists/$updates_suite/InRelease is not reachable: publish the" >&2
        echo "         $updates_suite channel (.github/workflows/apt-repository.yml) before shipping this image" >&2
    fi
fi
install -m 0644 "$REPO/iso/production/casper.conf" "$ROOTFS/etc/casper.conf"
echo nexusos > "$ROOTFS/etc/hostname"
printf '127.0.0.1\tlocalhost\n127.0.1.1\tnexusos\n::1\tlocalhost ip6-localhost ip6-loopback\n' > "$ROOTFS/etc/hosts"

mount_chroot
in_root locale-gen en_US.UTF-8 >/dev/null
in_root update-locale LANG=en_US.UTF-8
in_root update-alternatives --query default.plymouth | sed -n 's/^Value: /   plymouth theme: /p'
log "initramfs (casper + NexusOS splash)"
in_root update-initramfs -u -k all 2>&1 | tail -2
in_root apt-get clean
umount_chroot

: > "$ROOTFS/etc/machine-id"
rm -f "$ROOTFS/var/lib/dbus/machine-id"
rm -rf "$ROOTFS/var/lib/apt/lists/"* "$ROOTFS/tmp/"* "$ROOTFS/var/tmp/"* "$ROOTFS/root/.cache"
find "$ROOTFS/var/log" -type f -exec truncate -s 0 {} +

# ---------------------------------------------------------------------------- ISO tree
log "ISO tree"
rm -rf "$ISO"
mkdir -p "$ISO/casper" "$ISO/.disk" "$ISO/boot/grub/i386-pc" "$ISO/boot/grub/fonts" "$ISO/EFI/boot"
kernel=$(find "$ROOTFS/boot" -maxdepth 1 -name 'vmlinuz-*' | sort -V | tail -1)
kver=${kernel##*/vmlinuz-}
cp "$kernel" "$ISO/casper/vmlinuz"
cp "$ROOTFS/boot/initrd.img-$kver" "$ISO/casper/initrd"
echo "   kernel $kver"
chroot "$ROOTFS" dpkg-query -W --showformat='${Package} ${Version}\n' > "$ISO/casper/filesystem.manifest"
du -sx --block-size=1 "$ROOTFS" | cut -f1 > "$ISO/casper/filesystem.size"

case "${BUILD_ID:-dev}" in *-*|dev) KIND=development ;; *) KIND=release ;; esac
printf 'NexusOS Smart Edition 2.0 (%s) "Resolute" - amd64 (%s)\n' "$KIND" "$STAMP" > "$ISO/.disk/info"
touch "$ISO/.disk/base_installable"
echo "full_cd/single" > "$ISO/.disk/cd_type"

# On-disc package pool for the installer's EFI step (signed shim and GRUB).
mkdir -p "$ISO/pool/main" "$ISO/dists/$SUITE/main/binary-amd64"
(cd "$ISO/pool/main" && apt-get download -qq grub-efi-amd64-signed shim-signed grub-efi-amd64-bin 2>/dev/null)
(cd "$ISO" && apt-ftparchive packages pool > "dists/$SUITE/main/binary-amd64/Packages" \
    && gzip -k9 "dists/$SUITE/main/binary-amd64/Packages" \
    && apt-ftparchive -o APT::FTPArchive::Release::Suite="$SUITE" -o APT::FTPArchive::Release::Codename="$SUITE" \
       -o APT::FTPArchive::Release::Components=main -o APT::FTPArchive::Release::Architectures=amd64 \
       release "dists/$SUITE" > "dists/$SUITE/Release.tmp" && mv "dists/$SUITE/Release.tmp" "dists/$SUITE/Release")

log "squashfs (zstd)"
# Keep /proc, /sys, /dev and /run as EMPTY directories: casper mounts onto them at boot
# (excluding the directories themselves makes init fail: "mounting /dev on /root/dev failed").
mksquashfs "$ROOTFS" "$ISO/casper/filesystem.squashfs" -comp zstd -Xcompression-level "${SQUASHFS_LEVEL:-15}" -b 1M -noappend -quiet \
    -xattrs-exclude '^(security\.selinux|system\.posix_acl_.*)$' -wildcards -e 'proc/*' 'sys/*' 'dev/*' 'run/*' 'boot/efi/*'
echo "   $(du -h "$ISO/casper/filesystem.squashfs" | cut -f1) filesystem.squashfs"

# ---------------------------------------------------------------------------- boot loaders
log "boot loaders (BIOS: GRUB El Torito; UEFI: Canonical-signed shim + GRUB)"
install -m 0644 "$REPO/iso/production/grub.cfg" "$ISO/boot/grub/grub.cfg"
cp /usr/share/grub/unicode.pf2 "$ISO/boot/grub/fonts/"
cp /usr/lib/grub/i386-pc/*.mod /usr/lib/grub/i386-pc/*.lst "$ISO/boot/grub/i386-pc/"
grub-mkimage -O i386-pc-eltorito -p /boot/grub -o "$ISO/boot/grub/i386-pc/eltorito.img" \
    biosdisk iso9660 part_msdos part_gpt normal configfile search search_label search_fs_file \
    linux echo test all_video gfxterm font loadenv

shim=$(ls /usr/lib/shim/shimx64.efi.signed.latest 2>/dev/null || ls /usr/lib/shim/shimx64.efi.signed)
cp "$shim" "$ISO/EFI/boot/bootx64.efi"
cp /usr/lib/shim/mmx64.efi "$ISO/EFI/boot/mmx64.efi"
cp /usr/lib/grub/x86_64-efi-signed/gcdx64.efi.signed "$ISO/EFI/boot/grubx64.efi"

efi_img=$WORK/efi.img
rm -f "$efi_img"
mkfs.vfat -C -n NEXUSOS_EFI "$efi_img" 10240 >/dev/null
mmd -i "$efi_img" ::/EFI ::/EFI/boot
mcopy -i "$efi_img" "$ISO/EFI/boot/bootx64.efi" "$ISO/EFI/boot/mmx64.efi" "$ISO/EFI/boot/grubx64.efi" ::/EFI/boot/

# ---------------------------------------------------------------------------- hybrid ISO
log "hybrid ISO (BIOS + UEFI, CD and USB)"
(cd "$ISO" && find . -type f ! -name md5sum.txt ! -path './boot/grub/i386-pc/*' -print0 | sort -z | xargs -0 md5sum > "$WORK/md5sum.txt")
mv "$WORK/md5sum.txt" "$ISO/md5sum.txt"
mkdir -p /out
xorriso -as mkisofs -r -V "$VOLID" -o "/out/$NAME.iso" -J -joliet-long -l \
    --grub2-mbr /usr/lib/grub/i386-pc/boot_hybrid.img \
    -partition_offset 16 --mbr-force-bootable \
    -append_partition 2 28732ac11ff8d211ba4b00a0c93ec93b "$efi_img" -appended_part_as_gpt \
    -iso_mbr_part_type a2a0d0ebe5b9334487c068b6b72699c7 \
    -c /boot.catalog \
    -b /boot/grub/i386-pc/eltorito.img -no-emul-boot -boot-load-size 4 -boot-info-table --grub2-boot-info \
    -eltorito-alt-boot -e '--interval:appended_partition_2:::' -no-emul-boot \
    "$ISO" 2>&1 | grep -vE "^xorriso : (UPDATE|NOTE)" | tail -3

cp "$ISO/casper/filesystem.manifest" "/out/$NAME.manifest"
(cd /out && sha256sum "$NAME.iso" > "$NAME.iso.sha256" && sha512sum "$NAME.iso" > "$NAME.iso.sha512")
log "done: /out/$NAME.iso ($(du -h "/out/$NAME.iso" | cut -f1), $(wc -l < "/out/$NAME.manifest") packages)"
