#!/bin/bash
# SBOM for a NexusOS ISO: SPDX 2.3 JSON + licence summary next to the ISO (or in OUTDIR).
#
#   scripts/release/iso-sbom.sh build/iso/nexusos-1.0.0-amd64.iso [OUTDIR]
#
# Reads only the image's package database and copyright files (xorriso + unsquashfs into a
# temporary directory); nothing from the image is executed or mounted.
set -euo pipefail

iso=${1:?usage: iso-sbom.sh ISO [OUTDIR]}
out=${2:-$(dirname "$iso")}
for tool in xorriso unsquashfs python3; do
    command -v "$tool" >/dev/null || { echo "iso-sbom: $tool is required" >&2; exit 2; }
done
name=$(basename "$iso" .iso)
version=$(sed -n 's/^NEXUSOS_BUILD="\(.*\)"/\1/p' "$(dirname "$0")/../../configs/os-release/nexusos-release")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

xorriso -osirrox on -indev "$iso" -extract /casper/filesystem.squashfs "$tmp/fs.squashfs" >/dev/null 2>&1
unsquashfs -q -d "$tmp/root" "$tmp/fs.squashfs" var/lib/dpkg/status usr/share/doc >/dev/null
rm -f "$tmp/fs.squashfs"
python3 "$(dirname "$0")/sbom.py" "$tmp/root" --name "$name" --version "$version" --out "$out"
