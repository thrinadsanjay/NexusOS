#!/usr/bin/env bash
# End-to-end installation test: boot the ISO in a VM, install NexusOS through the installer's
# own screens (mouse, keyboard, OCR) onto an empty virtual disk, reboot from that disk and log in.
#
#   scripts/validation/iso-install-test.sh build/iso/nexusos-*.iso [--scenario erase|auto-lvm|custom|encrypted|reinstall|live-apps] [--uefi] [--out DIR]
#       [--keep-disk] [--firstboot-only DISK.qcow2]
#
# --keep-disk saves the installed virtual disk as OUT/installed.qcow2; --firstboot-only boots a
# copy of such a disk (no installation) and runs the first-boot checks.
#
# reinstall: an automatic LVM installation first, then an automatic standard one over it (a disk
# that still holds the "nexus" volume group), then the first boot.
#
# Everything runs in a disposable container: the virtual disk is a file inside it, no host disk
# or device is touched. Screenshots of every step land in --out (default build/iso/install-test).
# Software emulation without /dev/kvm: allow 1-3 hours per scenario.
set -euo pipefail

ISO=""
OUT=""
SCENARIO=erase
UEFI=""
KEEP_DISK=""
FIRSTBOOT_DISK=""
while [ $# -gt 0 ]; do
    case "$1" in
        --scenario) SCENARIO="$2"; shift 2 ;;
        --uefi) UEFI=1; shift ;;
        --keep-disk) KEEP_DISK=1; shift ;;
        --firstboot-only) FIRSTBOOT_DISK="$(realpath "$2")"; shift 2 ;;
        --out) OUT="$(realpath -m "$2")"; shift 2 ;;
        -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
        *) ISO="$(realpath "$1")"; shift ;;
    esac
done
[ -f "$ISO" ] || { echo "usage: $0 path/to.iso [--scenario erase|auto-lvm|custom|encrypted|reinstall|live-apps] [--uefi]" >&2; exit 2; }
case "$SCENARIO" in erase|auto-lvm|custom|encrypted|reinstall|live-apps) ;; *) echo "unknown scenario $SCENARIO" >&2; exit 2 ;; esac
OUT=${OUT:-$(dirname "$ISO")/install-test}
mkdir -p "$OUT"
kvm_args=()
[ -e /dev/kvm ] && kvm_args=(--device /dev/kvm)
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

disk_args=()
[ -n "$FIRSTBOOT_DISK" ] && disk_args=(-v "$FIRSTBOOT_DISK:/firstboot.qcow2:ro")
docker run --rm --security-opt label=disable "${kvm_args[@]}" -e SCENARIO="$SCENARIO" -e UEFI="$UEFI" -e KEEP_DISK="$KEEP_DISK" \
    -e FIRSTBOOT_ONLY="${FIRSTBOOT_DISK:+1}" "${disk_args[@]}" \
    -v "$ISO:/test.iso:ro" -v "$OUT:/out" -v "$HERE/iso-install-driver.py:/checks/driver.py:ro" \
    docker.io/library/ubuntu:26.04 bash -euo pipefail -c '
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq --no-install-recommends qemu-system-x86 qemu-utils ovmf \
    python3 python3-pil tesseract-ocr tesseract-ocr-eng >/dev/null
accel="-accel tcg,thread=multi"; [ -e /dev/kvm ] && accel="-accel kvm"
if [ -n "$FIRSTBOOT_ONLY" ]; then  # thin overlay: the saved disk stays unchanged, nothing is copied
    qemu-img create -q -f qcow2 -b /firstboot.qcow2 -F qcow2 /out/firstboot-overlay.qcow2
    ln -s /out/firstboot-overlay.qcow2 /tmp/disk.qcow2  # kept in OUT: read the installed system logs afterwards
else
    qemu-img create -q -f qcow2 /tmp/disk.qcow2 40G
fi
fw=(-machine q35)
if [ -n "$UEFI" ]; then
    cp /usr/share/OVMF/OVMF_VARS_4M.fd /tmp/vars.fd
    fw=(-machine q35 -drive if=pflash,format=raw,unit=0,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd
        -drive if=pflash,format=raw,unit=1,file=/tmp/vars.fd)
fi
vm() {  # vm DRIVER-SCENARIO PHASE QEMU-ARGS...
    scenario=$1 phase=$2; shift 2
    qemu-system-x86_64 $accel -m 6144 -smp 4 "${fw[@]}" -vga std -display none -usb -device usb-tablet \
        -drive file=/tmp/disk.qcow2,if=virtio,format=qcow2 -qmp unix:/tmp/qmp.sock,server,nowait \
        -serial "file:/out/$scenario-$phase-serial.log" -fw_cfg name=opt/org.nexusos/debug,string=1 "$@" &
    pid=$!
    rc=0
    python3 /checks/driver.py /tmp/qmp.sock /out "$scenario" "$phase" || rc=$?
    kill $pid 2>/dev/null; wait $pid 2>/dev/null || true
    return $rc
}
fails=0
echo "== $SCENARIO install ($([ -n "$UEFI" ] && echo UEFI || echo BIOS))"
if [ -n "$FIRSTBOOT_ONLY" ]; then
    [ "$SCENARIO" = reinstall ] && SCENARIO=erase
elif [ "$SCENARIO" = reinstall ]; then
    vm auto-lvm install -cdrom /test.iso -boot d || fails=$((fails + $?))
    [ "$fails" -eq 0 ] && echo "== erase install over the LVM installation"
    [ "$fails" -eq 0 ] && { vm erase install -cdrom /test.iso -boot d || fails=$((fails + $?)); }
    SCENARIO=erase
else
    vm "$SCENARIO" install -cdrom /test.iso -boot d || fails=$((fails + $?))
fi
if [ "$fails" -eq 0 ] && [ -n "$KEEP_DISK" ]; then  # optional: a full disk must not fail the test
    cp /tmp/disk.qcow2 /out/installed.qcow2 || { echo "could not keep the installed disk (no space?)"; rm -f /out/installed.qcow2; }
fi
if [ "$fails" -eq 0 ] && [ "$SCENARIO" != live-apps ]; then  # live-apps installs nothing
    echo "== first boot from the installed disk"
    vm "$SCENARIO" firstboot -boot c || fails=$((fails + $?))
fi
echo "screenshots: /out"
exit $fails
'
