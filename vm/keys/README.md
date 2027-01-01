# Pinned keys

- `debian-cloud-images.asc`: the OpenPGP key that signs `SHA512SUMS` of Debian's cloud images (`SHA512SUMS.sign`). `vm/pin-inputs.py` accepts the checksums only with a good signature by it. **Not here yet**: a person adds it, armored, after comparing its fingerprint with the one Debian publishes, in a pull request of its own.
