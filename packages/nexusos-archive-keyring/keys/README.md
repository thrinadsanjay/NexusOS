# NexusOS archive key

`nexusos-archive.asc` is the **public** key that the NexusOS APT repository's package lists
are signed with. It is created once with `scripts/release/create-archive-key.sh`, which
writes the public key here (commit it) and the private key to a file outside the repository
(add it as the GitHub Actions secret `NEXUSOS_ARCHIVE_SIGNING_KEY`, keep an offline backup,
then delete the file).

Never commit the private key. The package build refuses a key file that contains one.
