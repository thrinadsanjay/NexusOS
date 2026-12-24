#!/usr/bin/env bash
# Create the NexusOS archive signing key (once, by a maintainer, on a trusted machine).
#
#   scripts/release/create-archive-key.sh [--private-out FILE]
#
# Writes:
#   packages/nexusos-archive-keyring/keys/nexusos-archive.asc   the PUBLIC key: commit it
#   FILE (default ~/nexusos-archive-signing-key.asc, mode 0600)  the PRIVATE key: add it as the
#                                                                GitHub Actions secret, back it up
#                                                                offline, then delete the file
#
# The key lives in a temporary GnuPG home that is removed afterwards: nothing is added to your
# own keyring. It is an Ed25519 signing key valid for 5 years, without a passphrase because the
# CI workflow signs unattended; it is protected as a GitHub secret instead.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../.." && pwd)"
PUBKEY="$REPO_ROOT/packages/nexusos-archive-keyring/keys/nexusos-archive.asc"
private_out="$HOME/nexusos-archive-signing-key.asc"

while [ $# -gt 0 ]; do
    case "$1" in
        --private-out) private_out="$(realpath -m "$2")"; shift 2 ;;
        -h|--help) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "unknown option $1" >&2; exit 2 ;;
    esac
done
command -v gpg >/dev/null || { echo "gpg not found (dnf install gnupg2 / apt install gpg)" >&2; exit 1; }
if [ -s "$PUBKEY" ]; then
    echo "an archive key already exists: $PUBKEY" >&2
    echo "replacing it means every installed system needs the new keyring; remove the file first if that is intended" >&2
    exit 1
fi
case "$private_out" in "$REPO_ROOT"/*) echo "the private key must not be written inside the repository" >&2; exit 1 ;; esac
[ -e "$private_out" ] && { echo "$private_out already exists" >&2; exit 1; }

work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
export GNUPGHOME="$work"
chmod 0700 "$work"

gpg --batch --quiet --passphrase '' --quick-generate-key \
    "NexusOS Archive Signing Key <maintainers@nexusos.invalid>" ed25519 sign 5y
fpr="$(gpg --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr"{print $10; exit}')"

mkdir -p "$(dirname "$PUBKEY")"
gpg --batch --armor --export "$fpr" > "$PUBKEY"
(umask 077 && gpg --batch --armor --export-secret-keys "$fpr" > "$private_out")

cat <<EOF

NexusOS archive key created
  fingerprint: $fpr
  public key:  $PUBKEY            (commit and push it)
  private key: $private_out       (secret: do not commit, do not share)

Next:
  1. GitHub → the repository → Settings → Secrets and variables → Actions → New repository
     secret: name NEXUSOS_ARCHIVE_SIGNING_KEY, value: the whole content of
     $private_out (including the BEGIN/END lines).
  2. Copy $private_out to an offline backup (e.g. an encrypted USB stick), then delete it:
       shred -u "$private_out"
  3. git add "$PUBKEY" && git commit -m "Add the NexusOS archive public key" && git push
EOF
