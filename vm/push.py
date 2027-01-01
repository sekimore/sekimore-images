#!/usr/bin/env python3
"""Pushes the VM images to ghcr.io as OCI artifacts, in the form `oras push` writes (one layer per
file, its path in org.opencontainers.image.title, the empty config), and prints the pin
sekimore-vm takes (Issue #240 of sekimore-vm). Standard library only.

  vm/push.py <version> <sekimore-vm commit> <arch>=<images folder>,<source tar> ...

GITHUB_TOKEN and GITHUB_ACTOR authenticate. VM_REGISTRY_URL (http://127.0.0.1:<port>) is for the
test only. Per architecture a source artifact (<version>-<arch>-source) and the images
(<version>-<arch>), whose annotations name the source's digest.

Every blob of every architecture goes up first (in chunks of 64 MiB), then the tags are looked
at, all of them, then the manifests are put: a failure before the end leaves no tag. A tag that
holds the very manifest this run makes counts as done, so a run that failed while putting them
can run again; a tag that holds another is refused: a version is published once.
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


URL = os.environ.get("VM_REGISTRY_URL", "https://" + REGISTRY)
# the registry's token; a new one when it has run out (an upload of gigabytes outlasts it)
TOKEN = [None]


def call(method, url, data=None, headers=None):
    for again in (True, False):
        h = {"Authorization": "Bearer " + TOKEN[0]}
        h.update(headers or {})
        req = urllib.request.Request(url, data=data, method=method, headers=h)
        try:
            with OPENER.open(req, timeout=600) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            if e.code == 401 and again:
                e.read()
                TOKEN[0] = token()
                continue
            return e.code, dict(e.headers), e.read()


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


def push_blob(path=None, data=None):
    digest = sha_file(path) if path else "sha256:" + hashlib.sha256(data).hexdigest()
    size = os.path.getsize(path) if path else len(data)
    s, _, _ = call("HEAD", "%s/blobs/%s" % (base(), digest))
    if s == 200:
        return digest, size
    s, h, b = call("POST", "%s/blobs/uploads/" % base(), data=b"", headers={"Content-Length": "0"})
    if s != 202:
        sys.exit("start of an upload: HTTP %d %s" % (s, b[:300]))
    loc = urllib.parse.urljoin(base() + "/", h["Location"])
    start = 0
    f = open(path, "rb") if path else None
    while start < size:
        chunk = f.read(CHUNK) if f else data[start:start + CHUNK]
        end = start + len(chunk) - 1
        s, h, b = call("PATCH", loc, data=chunk, headers={
            "Content-Type": "application/octet-stream",
            "Content-Range": "%d-%d" % (start, end),
            "Content-Length": str(len(chunk)),
        })
        if s != 202:
            sys.exit("upload of %s at %d: HTTP %d %s" % (digest, start, s, b[:300]))
        loc = urllib.parse.urljoin(base() + "/", h["Location"])
        start = end + 1
    sep = "&" if "?" in loc else "?"
    s, _, b = call("PUT", "%s%sdigest=%s" % (loc, sep, urllib.parse.quote(digest)), data=b"", headers={"Content-Length": "0"})
    if s != 201:
        sys.exit("end of the upload of %s: HTTP %d %s" % (digest, s, b[:300]))
    return digest, size


def manifest_body(layers, artifact, annotations):
    m = {
        "schemaVersion": 2,
        "mediaType": MANIFEST,
        "artifactType": artifact,
        "config": EMPTY_DESC,
        "layers": layers,
        "annotations": annotations,
    }
    body = json.dumps(m, separators=(",", ":"), sort_keys=True).encode()
    return body, "sha256:" + hashlib.sha256(body).hexdigest()


def tag_state(tag, body):
    """'free', 'same' (it holds body), or exits: another manifest, or no answer."""
    s, _, b = call("GET", "%s/manifests/%s" % (base(), tag), headers={"Accept": MANIFEST})
    if s == 404:
        return "free"
    if s == 200 and hashlib.sha256(b).digest() == hashlib.sha256(body).digest():
        return "same"
    if s == 200:
        sys.exit("%s:%s holds another manifest: a version is published once" % (REPO, tag))
    sys.exit("cannot tell whether %s:%s exists: HTTP %d" % (REPO, tag, s))


def put_manifest(tag, body):
    s, _, b = call("PUT", "%s/manifests/%s" % (base(), tag), data=body, headers={"Content-Type": MANIFEST})
    if s != 201:
        sys.exit("manifest %s: HTTP %d %s" % (tag, s, b[:300]))


def layer(path, title, media):
    d, n = push_blob(path=path)
    return {"mediaType": media, "digest": d, "size": n, "annotations": {"org.opencontainers.image.title": title}}


WANTED = [("gw/disk.raw", True), ("gw/boot/vmlinuz", False), ("gw/boot/initrd.img", False),
          ("gw/boot/boot.json", False), ("zone/disk.raw", True), ("licences.tsv", False)]


def one_arch(version, commit, arch, images, source_tar):
    """Pushes the blobs of one architecture; returns its manifests [(tag, body)] and its pin."""
    tag, stag = "%s-%s" % (version, arch), "%s-%s-source" % (version, arch)
    common = {
        "org.opencontainers.image.source": SOURCE,
        "org.opencontainers.image.version": version,
        "org.opencontainers.image.revision": commit,
    }
    src = [layer(source_tar, "sources.tar", "application/x-tar"),
           layer(os.path.join(images, "licences.tsv"), "licences.tsv", "text/tab-separated-values")]
    src_body, src_digest = manifest_body(src, SOURCE_ARTIFACT, common)
    files = json.load(open(os.path.join(images, "files.json")))
    layers, pins = [], []
    for path, zst in WANTED:
        title = path + ".zst" if zst else path
        media = DISK if zst else ("text/tab-separated-values" if path.endswith(".tsv") else "application/octet-stream")
        lay = layer(os.path.join(images, title), title, media)
        layers.append(lay)
        f = files[path]
        pin = {"title": title, "media_type": media, "blob": lay["digest"], "size": lay["size"],
               "sha256": f["sha256"], "raw_size": f["size"], "data_size": f["data_size"]}
        if zst:
            pin["compression"] = "zstd"
        pins.append(pin)
    ann = dict(common)
    ann["org.sekimore.vm-image.source"] = src_digest
    body, digest = manifest_body(layers, ARTIFACT, ann)
    print("%s:%s %s (source %s %s)" % (REPO, tag, digest, stag, src_digest), file=sys.stderr)
    return [(stag, src_body), (tag, body)], {"target": TARGETS[arch], "tag": tag, "manifest": digest, "files": pins}


def main(argv):
    if len(argv) < 4:
        sys.exit(__doc__)
    version, commit = argv[1:3]
    arches = []
    for a in argv[3:]:
        arch, _, rest = a.partition("=")
        images, _, source_tar = rest.partition(",")
        if arch not in TARGETS or not images or not source_tar:
            sys.exit("%r: <amd64|arm64>=<images folder>,<source tar>" % a)
        arches.append((arch, images, source_tar))
    TOKEN[0] = token()
    push_blob(data=EMPTY)
    manifests, targets = [], []
    for arch, images, source_tar in arches:
        m, pin = one_arch(version, commit, arch, images, source_tar)
        manifests += m
        targets.append(pin)
    # the tags, all of them, before any is put
    todo = [(tag, body) for tag, body in manifests if tag_state(tag, body) == "free"]
    for tag, body in todo:
        put_manifest(tag, body)
    json.dump({"registry": REGISTRY, "repository": REPO, "version": version, "made_from": commit,
               "targets": targets}, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main(sys.argv)
