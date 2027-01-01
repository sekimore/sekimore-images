# Pinned keys

- `debian-cloud-images.asc` and `debian-cloud-images.fingerprint`: the OpenPGP key (one primary key, armored) and its fingerprint (upper-case hex, one line) that signs `SHA512SUMS` of Debian's cloud images (`SHA512SUMS.sign`). `vm/pin-inputs.py` accepts the checksums only when the file holds that one key and gpgv's `VALIDSIG` names it. **Not here yet**: a person adds both, armored, after comparing its fingerprint with the one Debian publishes, in a pull request of its own.
