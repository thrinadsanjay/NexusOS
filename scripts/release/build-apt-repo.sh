#!/usr/bin/env bash
# Build the signed NexusOS APT repository (the GitHub Pages site) for one channel.
#
#   scripts/release/build-apt-repo.sh --suite testing|stable --debs DIR --site DIR
#                                     [--previous URL] [--no-previous]
#
#   --suite      the channel this build publishes
#   --debs       the freshly built NexusOS .debs (calamares builds are left out: installer only)
#   --site       output directory: the whole Pages site (the repository is in DIR/apt)
#   --previous   the published repository (default: the URIs line of nexusos.sources). The
#                OTHER channel is copied from there so that publishing testing keeps stable and
#                the reverse. Its signature and every file's SHA256 are verified first; when it
#                cannot be verified the build stops instead of dropping that channel.
#   --no-previous  start the other channel empty (first publication)
#
# Signing: the armored private key in $NEXUSOS_ARCHIVE_SIGNING_KEY (a CI secret; never on disk
# in the repository). It must be the key whose public half is
# packages/nexusos-archive-keyring/keys/nexusos-archive.asc. Needs: apt-ftparchive (apt-utils), gpg-agent,
# gpg, gpgv, curl, sha256sum, xz, gzip.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../.." && pwd)"
PUBKEY="$REPO_ROOT/packages/nexusos-archive-keyring/keys/nexusos-archive.asc"
SOURCES="$REPO_ROOT/packages/nexusos-archive-keyring/nexusos.sources"
suite="" debs="" site="" previous="" use_previous=1

die() { printf 'build-apt-repo: %s\n' "$*" >&2; exit 1; }
log() { printf '\033[38;2;49;198;189m==>\033[0m %s\n' "$*"; }

while [ $# -gt 0 ]; do
    case "$1" in
        --suite) suite="$2"; shift 2 ;;
        --debs) debs="$(realpath "$2")"; shift 2 ;;
        --site) site="$(realpath -m "$2")"; shift 2 ;;
        --previous) previous="$2"; shift 2 ;;
        --no-previous) use_previous=0; shift ;;
        -h|--help) sed -n '2,21p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "unknown option $1" ;;
    esac
done
case "$suite" in testing) other=stable ;; stable) other=testing ;; *) die "--suite must be testing or stable" ;; esac
[ -d "$debs" ] || die "--debs DIR is required"
[ -n "$site" ] || die "--site DIR is required"
case "$site" in /|"$HOME"|"$REPO_ROOT") die "--site must be a dedicated output directory, not $site" ;; esac
[ -s "$PUBKEY" ] || die "no public archive key at $PUBKEY (scripts/release/create-archive-key.sh)"
[ -n "${NEXUSOS_ARCHIVE_SIGNING_KEY:-}" ] || die "NEXUSOS_ARCHIVE_SIGNING_KEY (armored private key) is not set"
for tool in apt-ftparchive dpkg-deb gpg gpg-agent gpgv curl sha256sum xz gzip; do
    command -v "$tool" >/dev/null || die "$tool not found"
done
[ -n "$previous" ] || previous="$(sed -n 's/^URIs: *//p' "$SOURCES" | head -1)"
previous="${previous%/}"

work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
export GNUPGHOME="$work/gnupg"
mkdir -m 0700 "$GNUPGHOME"

# ---- the signing key: the private half of the committed public key, nothing else
# Shape checks first, so a wrongly pasted secret gets a clear message (never its content)
case "$NEXUSOS_ARCHIVE_SIGNING_KEY" in
    *"BEGIN PGP PRIVATE KEY BLOCK"*"END PGP PRIVATE KEY BLOCK"*) ;;
    *"BEGIN PGP PUBLIC KEY BLOCK"*)
        die "NEXUSOS_ARCHIVE_SIGNING_KEY holds the PUBLIC key; it must be the private key file (~/nexusos-archive-signing-key.asc)" ;;
    *"BEGIN PGP PRIVATE KEY BLOCK"*)
        die "NEXUSOS_ARCHIVE_SIGNING_KEY is cut off: the END PGP PRIVATE KEY BLOCK line is missing (paste the whole file)" ;;
    *)
        die "NEXUSOS_ARCHIVE_SIGNING_KEY is not an armored private key ($(wc -l <<<"$NEXUSOS_ARCHIVE_SIGNING_KEY") lines, no BEGIN PGP PRIVATE KEY BLOCK line): paste the whole content of ~/nexusos-archive-signing-key.asc, not its path" ;;
esac
gpg --batch --quiet --import <<<"$NEXUSOS_ARCHIVE_SIGNING_KEY" 2>"$work/import.log" \
    || die "the signing key could not be imported (is gpg-agent installed?): $(tail -1 "$work/import.log")"
want="$(gpg --batch --with-colons --show-keys "$PUBKEY" | awk -F: '$1=="fpr"{print $10; exit}')"
have="$(gpg --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr"{print $10; exit}')"
if [ -z "$want" ] || [ "$want" != "$have" ]; then
    die "the signing key does not match the committed public key ($want)"
fi
gpg --batch --dearmor < "$PUBKEY" > "$work/trusted.gpg"

apt="$site/apt"
rm -rf -- "$site"
mkdir -p "$apt"

# ---- keep the other channel: download it from the published site and verify everything
keep_other() {
    local base="$previous/dists/$other" status
    status="$(curl -sS -o "$work/InRelease" -w '%{http_code}' "$base/InRelease")" || die "cannot reach $base/InRelease"
    if [ "$status" = 404 ]; then
        log "no published $other channel yet: nothing to keep"
        return 0
    fi
    [ "$status" = 200 ] || die "$base/InRelease: HTTP $status (use --no-previous only for the first publication)"
    gpgv --keyring "$work/trusted.gpg" --output "$work/Release" "$work/InRelease" 2>/dev/null \
        || die "the published $other channel's signature does not verify with the archive key"
    local entry sum
    entry="$(awk '/^SHA256:/{f=1; next} /^[^ ]/{f=0} f && $3=="main/binary-amd64/Packages"{print $1; exit}' "$work/Release")"
    [ -n "$entry" ] || die "$other: Release has no SHA256 for main/binary-amd64/Packages"
    curl -fsS -o "$work/Packages" "$base/main/binary-amd64/Packages" || die "cannot download the $other package list"
    sum="$(sha256sum "$work/Packages" | cut -d' ' -f1)"
    [ "$sum" = "$entry" ] || die "$other: the package list does not match its signed checksum"
    local file sha n=0
    while read -r file sha; do
        mkdir -p "$apt/$(dirname "$file")"
        curl -fsS -o "$apt/$file" "$previous/$file" || die "cannot download $file"
        [ "$(sha256sum "$apt/$file" | cut -d' ' -f1)" = "$sha" ] || die "$file does not match its signed checksum"
        n=$((n + 1))
    done < <(awk '/^Filename:/{f=$2} /^SHA256:/{s=$2} /^$/{if (f) print f, s; f=s=""} END{if (f) print f, s}' "$work/Packages")
    log "kept the published $other channel ($n packages, signature and checksums verified)"
}
[ "$use_previous" = 1 ] && keep_other

# ---- this channel: the new packages (installer packages are not updates of an installed system)
n=0
for deb in "$debs"/*.deb; do
    [ -e "$deb" ] || continue
    name="$(dpkg-deb -f "$deb" Package 2>/dev/null || basename "$deb" | cut -d_ -f1)"
    case "$name" in
        calamares|calamares-data|libcalamares*) continue ;;  # installer only, and Ubuntu's names
        # NexusOS's own packages only (the same names as nexusos.pref): Ubuntu packages,
        # security updates included, come from Ubuntu
        nexusos-*|nexus-cli|python3-nexus-core|plymouth-theme-nexusos|calamares-settings-nexusos) ;;
        nexus-auth|nexus-browser|nexus-files|nexus-media|nexus-software|nexus-tasks|nexus-updates) ;;
        *) die "$name is not a NexusOS package: the NexusOS repository carries only NexusOS's own packages" ;;
    esac
    mkdir -p "$apt/pool/$suite/main/$name"
    cp "$deb" "$apt/pool/$suite/main/$name/"
    n=$((n + 1))
done
[ "$n" -gt 0 ] || die "no NexusOS packages in $debs"
log "$suite: $n packages"

# ---- indexes and signed Release files for both channels
for s in "$suite" "$other"; do
    dist="$apt/dists/$s"
    [ -d "$apt/pool/$s" ] || continue
    mkdir -p "$dist/main/binary-amd64"
    (cd "$apt" && apt-ftparchive packages "pool/$s") > "$dist/main/binary-amd64/Packages"
    gzip -9nk "$dist/main/binary-amd64/Packages"
    xz -9k "$dist/main/binary-amd64/Packages"
    (cd "$dist" && apt-ftparchive \
        -o APT::FTPArchive::Release::Origin=NexusOS \
        -o APT::FTPArchive::Release::Label=NexusOS \
        -o APT::FTPArchive::Release::Suite="$s" \
        -o APT::FTPArchive::Release::Codename="$s" \
        -o APT::FTPArchive::Release::Architectures=amd64 \
        -o APT::FTPArchive::Release::Components=main \
        -o APT::FTPArchive::Release::Description="NexusOS $s updates" \
        release .) > "$work/Release.$s"
    mv "$work/Release.$s" "$dist/Release"
    gpg --batch --yes --quiet --local-user "$want" --clearsign -o "$dist/InRelease" "$dist/Release"
    gpg --batch --yes --quiet --local-user "$want" --armor --detach-sign -o "$dist/Release.gpg" "$dist/Release"
    gpgv --keyring "$work/trusted.gpg" "$dist/InRelease" 2>/dev/null || die "$s: the new signature does not verify"
done

# ---- the public key, the keyring package for a first-time setup, and a short page
cp "$PUBKEY" "$apt/nexusos-archive.asc"
keyring="$(find "$apt/pool" -name 'nexusos-archive-keyring_*.deb' | sort -V | tail -1)"
[ -n "$keyring" ] && cp "$keyring" "$apt/nexusos-archive-keyring.deb"
fingerprint="$(gpg --batch --with-colons --show-keys "$PUBKEY" | awk -F: '$1=="fpr"{print $10; exit}')"
cat > "$site/index.html" <<EOF
<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>NexusOS updates</title>
<style>body{font:16px/1.5 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem;background:#0b171b;color:#e8f1f2}
code,pre{background:#13262c;border-radius:6px;padding:.1rem .3rem}pre{padding:.8rem;overflow-x:auto}a{color:#31c6bd}</style></head>
<body><h1>NexusOS updates</h1>
<p>APT repository for the NexusOS packages. NexusOS installs it by default; Ubuntu packages keep
coming from the Ubuntu archive. Channels: <code>stable</code> (releases) and <code>testing</code>
(every development build).</p>
<p>On a NexusOS system installed before the repository existed:</p>
<pre>curl -fLO https://thrinadsanjay.github.io/NexusOS/apt/nexusos-archive-keyring.deb
sudo apt install ./nexusos-archive-keyring.deb
sudo apt update &amp;&amp; sudo apt upgrade</pre>
<p>Signing key: <a href="apt/nexusos-archive.asc">nexusos-archive.asc</a>, fingerprint <code>$fingerprint</code>.</p>
<p>NexusOS is an independent distribution based on Ubuntu; it is not an official Ubuntu product.</p>
</body></html>
EOF
touch "$site/.nojekyll"
log "site written to $site (channel $suite updated, $other kept)"
