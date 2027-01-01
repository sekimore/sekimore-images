#!/usr/bin/env python3
"""Pushes the VM images of one architecture to ghcr.io as OCI artifacts, in the form `oras push`
writes (one layer per file, its path in org.opencontainers.image.title, the empty config), and
prints the part of the pin sekimore-vm takes (Issue #240 of sekimore-vm). Standard library only.

  vm/push.py <version> <arch> <images folder> <source tar> <sekimore-vm commit>

GITHUB_TOKEN and GITHUB_ACTOR authenticate. VM_REGISTRY_URL (http://127.0.0.1:<port>) is for the
test only. First the source artifact (<version>-<arch>-source),
then the images (<version>-<arch>), whose annotations name the source's digest. Refuses a tag
that exists. Blobs go in chunks of 64 MiB.
"""
import base64
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

REGISTRY = "ghcr.io"
REPO = "sekimore/vm-images"
ARTIFACT = "application/vnd.sekimore.vm-image.v1"
SOURCE_ARTIFACT = "application/vnd.sekimore.vm-image.source.v1"
MANIFEST = "application/vnd.oci.image.manifest.v1+json"
EMPTY = b"{}"
EMPTY_DESC = {
    "mediaType": "application/vnd.oci.empty.v1+json",
    "digest": "sha256:" + hashlib.sha256(EMPTY).hexdigest(),
    "size": 2,
    "data": "e30=",
}
DISK = "application/vnd.sekimore.vm-image.disk.v1+zstd"
CHUNK = int(os.environ.get("VM_PUSH_CHUNK", 64 << 20))
TARGETS = {"arm64": "aarch64-macos", "amd64": "x86_64-windows"}
SOURCE = "https://github.com/sekimore/sekimore-images"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def call(method, url, token, data=None, headers=None):
    h = {"Authorization": "Bearer " + token}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with OPENER.open(req, timeout=600) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


URL = os.environ.get("VM_REGISTRY_URL", "https://" + REGISTRY)


def token():
    creds = base64.b64encode(("%s:%s" % (os.environ["GITHUB_ACTOR"], os.environ["GITHUB_TOKEN"])).encode()).decode()
    q = urllib.parse.urlencode({"service": REGISTRY, "scope": "repository:%s:pull,push" % REPO})
    req = urllib.request.Request("%s/token?%s" % (URL, q), headers={"Authorization": "Basic " + creds})
    with urllib.request.urlopen(req, timeout=60) as r:
        v = json.load(r)
    return v.get("token") or v["access_token"]


def base():
    return "%s/v2/%s" % (URL, REPO)


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return "sha256:" + h.hexdigest()


def push_blob(t, path=None, data=None):
    digest = sha_file(path) if path else "sha256:" + hashlib.sha256(data).hexdigest()
    size = os.path.getsize(path) if path else len(data)
    s, _, _ = call("HEAD", "%s/blobs/%s" % (base(), digest), t)
    if s == 200:
        return digest, size
    s, h, b = call("POST", "%s/blobs/uploads/" % base(), t, data=b"", headers={"Content-Length": "0"})
    if s != 202:
        sys.exit("start of an upload: HTTP %d %s" % (s, b[:300]))
    loc = urllib.parse.urljoin(base() + "/", h["Location"])
    start = 0
    f = open(path, "rb") if path else None
    while start < size:
        chunk = f.read(CHUNK) if f else data[start:start + CHUNK]
        end = start + len(chunk) - 1
        s, h, b = call("PATCH", loc, t, data=chunk, headers={
            "Content-Type": "application/octet-stream",
            "Content-Range": "%d-%d" % (start, end),
            "Content-Length": str(len(chunk)),
        })
        if s != 202:
            sys.exit("upload of %s at %d: HTTP %d %s" % (digest, start, s, b[:300]))
        loc = urllib.parse.urljoin(base() + "/", h["Location"])
        start = end + 1
    sep = "&" if "?" in loc else "?"
    s, _, b = call("PUT", "%s%sdigest=%s" % (loc, sep, urllib.parse.quote(digest)), t, data=b"", headers={"Content-Length": "0"})
    if s != 201:
        sys.exit("end of the upload of %s: HTTP %d %s" % (digest, s, b[:300]))
    return digest, size


def free(t, tag):
    s, _, _ = call("GET", "%s/manifests/%s" % (base(), tag), t, headers={"Accept": MANIFEST})
    if s == 200:
        sys.exit("%s:%s exists: a version is published once" % (REPO, tag))
    if s != 404:
        sys.exit("cannot tell whether %s:%s exists: HTTP %d" % (REPO, tag, s))


def push_manifest(t, tag, layers, artifact, annotations):
    push_blob(t, data=EMPTY)
    m = {
        "schemaVersion": 2,
        "mediaType": MANIFEST,
        "artifactType": artifact,
        "config": EMPTY_DESC,
        "layers": layers,
        "annotations": annotations,
    }
    body = json.dumps(m, separators=(",", ":"), sort_keys=True).encode()
    s, _, b = call("PUT", "%s/manifests/%s" % (base(), tag), t, data=body, headers={"Content-Type": MANIFEST})
    if s != 201:
        sys.exit("manifest %s: HTTP %d %s" % (tag, s, b[:300]))
    return "sha256:" + hashlib.sha256(body).hexdigest()


def layer(t, path, title, media):
    d, n = push_blob(t, path=path)
    return {"mediaType": media, "digest": d, "size": n, "annotations": {"org.opencontainers.image.title": title}}


def main(argv):
    if len(argv) != 6:
        sys.exit(__doc__)
    version, arch, images, source_tar, commit = argv[1:]
    if arch not in TARGETS:
        sys.exit("arch: amd64 or arm64")
    tag, stag = "%s-%s" % (version, arch), "%s-%s-source" % (version, arch)
    t = token()
    free(t, tag)
    free(t, stag)
    common = {
        "org.opencontainers.image.source": SOURCE,
        "org.opencontainers.image.version": version,
        "org.opencontainers.image.revision": commit,
    }
    src = [layer(t, source_tar, "sources.tar", "application/x-tar"),
           layer(t, os.path.join(images, "licences.tsv"), "licences.tsv", "text/tab-separated-values")]
    src_digest = push_manifest(t, stag, src, SOURCE_ARTIFACT, common)
    files = json.load(open(os.path.join(images, "files.json")))
    wanted = [("gw/disk.raw", True), ("gw/boot/vmlinuz", False), ("gw/boot/initrd.img", False),
              ("gw/boot/boot.json", False), ("zone/disk.raw", True), ("licences.tsv", False)]
    layers, pins = [], []
    for path, zst in wanted:
        title = path + ".zst" if zst else path
        media = DISK if zst else ("text/tab-separated-values" if path.endswith(".tsv") else "application/octet-stream")
        lay = layer(t, os.path.join(images, title), title, media)
        layers.append(lay)
        f = files[path]
        pin = {"title": title, "media_type": media, "blob": lay["digest"], "size": lay["size"],
               "sha256": f["sha256"], "raw_size": f["size"], "data_size": f["data_size"]}
        if zst:
            pin["compression"] = "zstd"
        pins.append(pin)
    ann = dict(common)
    ann["org.sekimore.vm-image.source"] = src_digest
    digest = push_manifest(t, tag, layers, ARTIFACT, ann)
    json.dump({"target": TARGETS[arch], "tag": tag, "manifest": digest, "files": pins}, sys.stdout, indent=2)
    print()
    print("%s:%s %s (source %s %s)" % (REPO, tag, digest, stag, src_digest), file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv)
