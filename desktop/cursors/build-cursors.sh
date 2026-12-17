#!/bin/sh
# Build one NexusOS cursor theme into an X cursor theme directory.
#   build-cursors.sh <source dir> <install dir>
# <source dir> holds index.theme, cursors.list and svg/*.svg, written by
# scripts/build/generate_theme_packages.py. Needs rsvg-convert and xcursorgen.
# SPDX-License-Identifier: GPL-2.0-or-later
set -eu
src=$1
dst=$2
sizes="24 32 48 64"
delay=60   # ms per spinner frame
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$dst/cursors"
install -m 0644 "$src/index.theme" "$dst/index.theme"
grep -v '^#' "$src/cursors.list" | while read -r name hx hy frames aliases; do
  [ -n "$name" ] || continue
  : > "$work/$name.cfg"
  for size in $sizes; do
    x=$(awk -v h="$hx" -v s="$size" 'BEGIN { printf "%d", h * s / 32 }')
    y=$(awk -v h="$hy" -v s="$size" 'BEGIN { printf "%d", h * s / 32 }')
    i=1
    while [ "$i" -le "$frames" ]; do
      if [ "$frames" -gt 1 ]; then svg=$(printf '%s-%02d' "$name" "$i"); else svg=$name; fi
      png="$work/$svg-$size.png"
      rsvg-convert -w "$size" -h "$size" "$src/svg/$svg.svg" -o "$png"
      if [ "$frames" -gt 1 ]; then
        echo "$size $x $y $png $delay" >> "$work/$name.cfg"
      else
        echo "$size $x $y $png" >> "$work/$name.cfg"
      fi
      i=$((i + 1))
    done
  done
  xcursorgen "$work/$name.cfg" "$dst/cursors/$name"
  for alias in $aliases; do
    ln -sf "$name" "$dst/cursors/$alias"
  done
done
