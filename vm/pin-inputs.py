#!/usr/bin/env python3
"""Pins the inputs of the VM images in vm/pin.json: the sekimore-vm commit, Debian's genericcloud
image of a dated folder, the Go toolchain, the snapshot.debian.org time the packages come from.
The vm-pin workflow runs it and opens a pull request with the result. Standard library only.

  vm/pin-inputs.py --commit <sekimore-vm commit> [--debian <20261215-2345>] [--go <1.25.14>]
                   [--snapshot <20270101T000000Z>]

Without --debian, the newest dated folder of trixie's cloud images; without --go, go.dev's newest
stable release; without --snapshot, today at 00:00 UTC. The sha512 come from the folder's
SHA512SUMS, the sha256 from go.dev's list: what they say on the day this runs. The release
workflow then takes nothing else.
"""
import argparse
import datetime
import json
import re
import sys
import urllib.request

DEBIAN = "https://cloud.debian.org/images/cloud/trixie"
GO = "https://go.dev/dl/?mode=json"
SNAPSHOT = "https://snapshot.debian.org/archive/debian/%s/dists/trixie/InRelease"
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


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--commit", required=True)
    a.add_argument("--debian", default="")
    a.add_argument("--go", default="")
    a.add_argument("--snapshot", default="")
    a.add_argument("--pin", default="vm/pin.json")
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
    snap = o.snapshot or datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT000000Z")
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z", snap):
        sys.exit("--snapshot: a time such as 20270101T000000Z")
    # snapshot.debian.org has trixie at that time
    get(SNAPSHOT % snap)
    p = json.load(open(o.pin))
    sums = {}
    for line in get("%s/%s/SHA512SUMS" % (DEBIAN, debian)).decode().splitlines():
        parts = line.split()
        if len(parts) == 2:
            sums[parts[1]] = parts[0]
    p["sekimore_vm"]["commit"] = o.commit
    p["base"]["folder"] = debian
    for arch in ("amd64", "arm64"):
        f = p["base"][arch]["file"]
        if f not in sums:
            sys.exit("%s is not in %s/%s/SHA512SUMS" % (f, DEBIAN, debian))
        p["base"][arch]["sha512"] = sums[f]
    files = {f["filename"]: f["sha256"] for r in releases for f in r["files"]}
    p["go"]["version"] = go
    for arch in ("amd64", "arm64"):
        name = "go%s.linux-%s.tar.gz" % (go, arch)
        if name not in files:
            sys.exit("%s is not on go.dev" % name)
        p["go"][arch]["sha256"] = files[name]
    p["debian_snapshot"] = snap
    with open(o.pin, "w") as f:
        json.dump(p, f, indent=2)
        f.write("\n")
    print("sekimore-vm %s, Debian %s, Go %s, snapshot %s" % (o.commit[:12], debian, go, snap))


if __name__ == "__main__":
    main()
