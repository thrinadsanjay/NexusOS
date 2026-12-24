#!/usr/bin/env bash
# Run the NexusOS unit tests inside an Ubuntu 26.04 container (the target release's Python and
# libraries), so the host needs only Docker: no pytest, typer, pydantic or PySide6 on the host,
# and any host Python version works (e.g. RHEL's 3.9).
#
#   scripts/development/test-in-container.sh [PYTEST ARGS...]      (default: -q tests)
#
# The test image (nexusos-test-env:<hash>) is built once and reused until the package list
# below changes. The repository is mounted read-only and copied into the container without
# build/ (build/debs is mounted read-only for the built-package check).
# Requires Docker (or Podman with `docker` alias). Nothing is installed on the host.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../.." && pwd)"
BASE="docker.io/library/ubuntu:26.04"
PACKAGES="ca-certificates python3 python3-pytest python3-pydantic python3-httpx python3-yaml \
python3-typer python3-rich python3-paramiko python3-secretstorage python3-fastapi \
python3-pyside6.qtcore python3-pyside6.qtgui python3-pyside6.qtwidgets python3-pyside6.qtqml \
python3-pyside6.qtquick python3-pyside6.qtnetwork python3-pyside6.qtsvg \
libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3 \
xorriso shellcheck openssl openssh-client debianutils dpkg-dev git"

command -v docker >/dev/null || { echo "docker not found" >&2; exit 1; }

proxy_args=()
for var in http_proxy https_proxy HTTP_PROXY HTTPS_PROXY no_proxy NO_PROXY; do
    [ -n "${!var:-}" ] && proxy_args+=(-e "$var")
done
ca_args=()
if [ -n "${NEXUSOS_EXTRA_CA:-}" ] && [ -f "$NEXUSOS_EXTRA_CA" ]; then
    ca_args=(-v "$NEXUSOS_EXTRA_CA:/usr/local/share/ca-certificates/nexusos-extra.crt:ro")
fi

tag="nexusos-test-env:$(printf '%s %s' "$BASE" "$PACKAGES" | sha256sum | cut -c1-12)"
if ! docker image inspect "$tag" >/dev/null 2>&1; then
    echo "building the test image $tag (once)"
    name="nexusos-test-env-build-$$"
    docker run --name "$name" --security-opt label=disable "${proxy_args[@]}" "${ca_args[@]}" \
        "$BASE" bash -euo pipefail -c "
            export DEBIAN_FRONTEND=noninteractive
            command -v update-ca-certificates >/dev/null && update-ca-certificates >/dev/null 2>&1 || true
            apt-get update -qq
            apt-get install -y -qq --no-install-recommends $PACKAGES >/dev/null
            apt-get clean
            rm -rf /var/lib/apt/lists/*
        "
    docker commit "$name" "$tag" >/dev/null
    docker rm "$name" >/dev/null
fi

[ $# -gt 0 ] || set -- -q tests
debs=()
[ -d "$REPO_ROOT/build/debs" ] && debs=(-v "$REPO_ROOT/build/debs:/debs:ro")

docker run --rm --security-opt label=disable "${debs[@]}" \
    -v "$REPO_ROOT:/src:ro" -e QT_QPA_PLATFORM=offscreen -e PYTHONDONTWRITEBYTECODE=1 \
    "$tag" bash -euo pipefail -c '
        mkdir -p /work
        tar -C /src --exclude=./build --exclude="*/__pycache__" -cf - . | tar -C /work -xf -
        python3 /work/scripts/package/normalize-modes.py /work >/dev/null
        if [ -d /debs ]; then mkdir -p /work/build && ln -s /debs /work/build/debs; fi
        cd /work
        exec python3 -m pytest -p no:cacheprovider "$@"
    ' bash "$@"
