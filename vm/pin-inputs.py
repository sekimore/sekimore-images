#!/usr/bin/env python3
"""Pins the inputs of the VM images in vm/pin.json: the sekimore-vm commit, Debian's genericcloud
image of a dated folder, the Go toolchain, the Rust toolchain, the snapshot.debian.org time the
packages come from. The vm-pin workflow runs it and opens a pull request with the result.
Standard library, and gpg for the signature of Debian's checksums.

  vm/pin-inputs.py --commit <sekimore-vm commit> [--debian <20261215-2345>] [--go <1.25.14>]
                   [--rust <1.92.0>] [--snapshot <20270101T000000Z>] [--summary <file>]

Without --debian, the newest dated folder of trixie's cloud images; without --go, go.dev's newest
stable release; without --rust, the newest stable Rust; without --snapshot, today at 00:00 UTC.

The sha512 of the Debian images come from the folder's SHA512SUMS, whose signature
(SHA512SUMS.sign) must be good by the key in vm/keys/debian-cloud-images.asc, and nothing else.
The Go sha256 come from go.dev's list: the summary (--summary, for the pull request) shows them for
a person to compare. The release workflow then takes nothing else.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

DEBIAN = "https://cloud.debian.org/images/cloud/trixie"
GO = "https://go.dev/dl/?mode=json"
RUST = "https://static.rust-lang.org/dist/channel-rust-stable.toml"
SNAPSHOT = "https://snapshot.debian.org/archive/debian/%s/dists/trixie/InRelease"
KEY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "keys", "debian-cloud-images.asc")
UA = {"User-Agent": "sekimore-images-pin"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read(8 << 20)


def newest_folder(index):
    """The newest dated folder of a directory index: 20261215-2345/."""
    folders = sorted(set(re.findall(r'href="([0-9]{8}-[0-9]{4})/"', index)))
    if not folders:
        sys.exit("no dated folder in %s/" % DEBIAN)
    return folders[-1]


def newest_go(releases):
    """go.dev's newest stable release: 1.25.14."""
    for r in releases:
        v = r["version"].removeprefix("go")
        if r.get("stable") and re.fullmatch(r"1\.[0-9]+\.[0-9]+", v):
            return v
    sys.exit("no stable Go release on go.dev")


def newest_rust(channel):
    """The version of [pkg.rust] in channel-rust-stable.toml: 1.92.0."""
    m = re.search(r'^\[pkg\.rust\]\s*\nversion = "([0-9]+\.[0-9]+\.[0-9]+) ', channel, re.M)
    if not m:
        sys.exit("no Rust version in %s" % RUST)
    return m.group(1)


def verified_sums(sums, sign, key=KEY):
    """SHA512SUMS as {file: sha512}, when its detached signature is good by the pinned key."""
    if not os.path.exists(key):
        sys.exit("no %s: the key that signs Debian's cloud images is not pinned yet" % key)
    with tempfile.TemporaryDirectory() as d:
        ring = os.path.join(d, "ring.gpg")
        with open(key, "rb") as k, open(ring, "wb") as r:
            subprocess.run(["gpg", "--batch", "--dearmor"], stdin=k, stdout=r, check=True, env=dict(os.environ, GNUPGHOME=d))
        for name, b in (("SHA512SUMS", sums), ("SHA512SUMS.sign", sign)):
            with open(os.path.join(d, name), "wb") as f:
                f.write(b)
        # its own GNUPGHOME: no keyring of the runner counts
        env = dict(os.environ, GNUPGHOME=d)
        v = subprocess.run(["gpgv", "--keyring", ring, os.path.join(d, "SHA512SUMS.sign"), os.path.join(d, "SHA512SUMS")],
                           capture_output=True, text=True, env=env)
        if v.returncode != 0:
            sys.exit("SHA512SUMS: the signature is not good by %s:\n%s" % (key, v.stderr))
    out = {}
    for line in sums.decode().splitlines():
        parts = line.split()
        if len(parts) == 2:
            out[parts[1]] = parts[0]
    return out


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--commit", required=True)
    a.add_argument("--debian", default="")
    a.add_argument("--go", default="")
    a.add_argument("--rust", default="")
    a.add_argument("--snapshot", default="")
    a.add_argument("--pin", default="vm/pin.json")
    a.add_argument("--summary", default="")
    o = a.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", o.commit):
        sys.exit("--commit: the full 40 hex digits")
    debian = o.debian or newest_folder(get(DEBIAN + "/").decode("utf-8", "replace"))
    if not re.fullmatch(r"[0-9]{8}-[0-9]{4}", debian):
        sys.exit("--debian: a dated folder such as 20261215-2345, not latest")
    releases = json.loads(get(GO + "&include=all"))
    go = o.go or newest_go(json.loads(get(GO)))
    if not re.fullmatch(r"1\.[0-9]+\.[0-9]+", go):
        sys.exit("--go: a release such as 1.25.14")
    rust = o.rust or newest_rust(get(RUST).decode("utf-8", "replace"))
    if not re.fullmatch(r"1\.[0-9]+\.[0-9]+", rust):
        sys.exit("--rust: a release such as 1.92.0")
    snap = o.snapshot or datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT000000Z")
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z", snap):
        sys.exit("--snapshot: a time such as 20270101T000000Z")
    # snapshot.debian.org has trixie at that time
    get(SNAPSHOT % snap)
    p = json.load(open(o.pin))
    folder = "%s/%s" % (DEBIAN, debian)
    sums = verified_sums(get(folder + "/SHA512SUMS"), get(folder + "/SHA512SUMS.sign"))
    p["sekimore_vm"]["commit"] = o.commit
    p["base"]["folder"] = debian
    for arch in ("amd64", "arm64"):
        f = p["base"][arch]["file"]
        if f not in sums:
            sys.exit("%s is not in %s/SHA512SUMS" % (f, folder))
        p["base"][arch]["sha512"] = sums[f]
    files = {f["filename"]: f["sha256"] for r in releases for f in r["files"]}
    p["go"]["version"] = go
    for arch in ("amd64", "arm64"):
        name = "go%s.linux-%s.tar.gz" % (go, arch)
        if name not in files:
            sys.exit("%s is not on go.dev" % name)
        p["go"][arch]["sha256"] = files[name]
    p["rust"] = {"version": rust}
    p["debian_snapshot"] = snap
    with open(o.pin, "w") as f:
        json.dump(p, f, indent=2)
        f.write("\n")
    line = "sekimore-vm %s, Debian %s, Go %s, Rust %s, snapshot %s" % (o.commit[:12], debian, go, rust, snap)
    print(line)
    if o.summary:
        with open(o.summary, "w") as f:
            f.write(line + "\n\n")
            f.write("- Debian: `SHA512SUMS` of %s/, its signature good by `vm/keys/debian-cloud-images.asc`.\n" % folder)
            f.write("- Go %s, from go.dev's list: compare with https://go.dev/dl/ before merging.\n" % go)
            for arch in ("amd64", "arm64"):
                f.write("  - `go%s.linux-%s.tar.gz` sha256 `%s`\n" % (go, arch, p["go"][arch]["sha256"]))
            f.write("- Rust %s (installed by dtolnay/rust-toolchain, from static.rust-lang.org).\n" % rust)


if __name__ == "__main__":
    main()
