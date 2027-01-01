#!/usr/bin/env python3
"""Pins the inputs of the VM images in vm/pin.json: the sekimore-vm commit, Debian's genericcloud
image of a dated folder, the Go toolchain. Run it by hand, read the diff, open a pull request.
Standard library only.

  vm/pin-inputs.py --commit <sekimore-vm commit> --debian <folder, e.g. 20261215-2345> --go <1.25.14>

The sha512 come from the folder's SHA512SUMS, the sha256 from go.dev's list: what they say on the
day this runs. The workflow then takes nothing else.
"""
import argparse
import json
import re
import sys
import urllib.request

DEBIAN = "https://cloud.debian.org/images/cloud/trixie"
UA = {"User-Agent": "sekimore-images-pin"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read(8 << 20)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--commit", required=True)
    a.add_argument("--debian", required=True)
    a.add_argument("--go", required=True)
    a.add_argument("--pin", default="vm/pin.json")
    o = a.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", o.commit):
        sys.exit("--commit: the full 40 hex digits")
    if not re.fullmatch(r"[0-9]{8}-[0-9]{4}", o.debian):
        sys.exit("--debian: a dated folder such as 20261215-2345, not latest")
    if not re.fullmatch(r"1\.[0-9]+\.[0-9]+", o.go):
        sys.exit("--go: a release such as 1.25.14")
    p = json.load(open(o.pin))
    sums = {}
    for line in get("%s/%s/SHA512SUMS" % (DEBIAN, o.debian)).decode().splitlines():
        parts = line.split()
        if len(parts) == 2:
            sums[parts[1]] = parts[0]
    p["sekimore_vm"]["commit"] = o.commit
    p["base"]["folder"] = o.debian
    for arch in ("amd64", "arm64"):
        f = p["base"][arch]["file"]
        if f not in sums:
            sys.exit("%s is not in %s/%s/SHA512SUMS" % (f, DEBIAN, o.debian))
        p["base"][arch]["sha512"] = sums[f]
    files = {f["filename"]: f["sha256"] for r in json.loads(get("https://go.dev/dl/?mode=json&include=all")) for f in r["files"]}
    p["go"]["version"] = o.go
    for arch in ("amd64", "arm64"):
        name = "go%s.linux-%s.tar.gz" % (o.go, arch)
        if name not in files:
            sys.exit("%s is not on go.dev" % name)
        p["go"][arch]["sha256"] = files[name]
    with open(o.pin, "w") as f:
        json.dump(p, f, indent=2)
        f.write("\n")
    print("pinned; read git diff %s" % o.pin)


if __name__ == "__main__":
    main()
