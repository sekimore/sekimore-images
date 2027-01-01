#!/usr/bin/env python3
"""vm/push.py against a mock registry on 127.0.0.1: the upload as the OCI distribution spec has
it (POST, PATCH in chunks with Content-Range, PUT ?digest=, HEAD for a blob it has, PUT of the
manifest by tag, 404 for a free tag). The spec and memory, not a capture of ghcr.

  python3 vm/test_push.py
"""
import hashlib
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class Registry(http.server.BaseHTTPRequestHandler):
    blobs, uploads, manifests, log, started = {}, {}, {}, [], [0]

    def log_message(self, *a):
        pass

    def reply(self, code, headers=None, body=b""):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n)

    def authorized(self):
        if self.headers.get("Authorization") != "Bearer t0k":
            self.reply(401, {"WWW-Authenticate": 'Bearer realm="x"'})
            return False
        return True

    def do_GET(self):
        self.log.append("GET " + self.path)
        if self.path.startswith("/token?"):
            ok = self.headers.get("Authorization", "").startswith("Basic ")
            return self.reply(200 if ok else 401, {}, b'{"token":"t0k"}')
        if not self.authorized():
            return
        tag = self.path.rsplit("/", 1)[1]
        if tag in self.manifests:
            return self.reply(200, {}, self.manifests[tag])
        self.reply(404, {}, b'{"errors":[{"code":"MANIFEST_UNKNOWN"}]}')

    def do_HEAD(self):
        self.log.append("HEAD " + self.path)
        if not self.authorized():
            return
        d = self.path.rsplit("/", 1)[1]
        self.send_response(200 if d in self.blobs else 404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        self.log.append("POST " + self.path)
        if not self.authorized():
            return
        self.body()
        u = "u%d" % self.started[0]
        self.started[0] += 1
        self.uploads[u] = b""
        self.reply(202, {"Location": "/v2/sekimore/vm-images/blobs/uploads/%s?state=0" % u})

    def do_PATCH(self):
        u = self.path.split("/uploads/")[1].split("?")[0]
        b = self.body()
        start, end = map(int, self.headers["Content-Range"].split("-"))
        self.log.append("PATCH %s %d-%d" % (u, start, end))
        if start != len(self.uploads[u]) or end - start + 1 != len(b):
            return self.reply(416)
        self.uploads[u] += b
        self.reply(202, {"Location": "/v2/sekimore/vm-images/blobs/uploads/%s?state=%d" % (u, end + 1)})

    def do_PUT(self):
        b = self.body()
        if "/uploads/" in self.path:
            u = self.path.split("/uploads/")[1].split("?")[0]
            d = self.path.split("digest=")[1].replace("%3A", ":")
            self.log.append("PUT upload %s" % u)
            if "sha256:" + hashlib.sha256(self.uploads[u]).hexdigest() != d:
                return self.reply(400, {}, b'{"errors":[{"code":"DIGEST_INVALID"}]}')
            self.blobs[d] = self.uploads.pop(u)
            return self.reply(201, {"Docker-Content-Digest": d})
        tag = self.path.rsplit("/", 1)[1]
        self.log.append("PUT manifest %s" % tag)
        m = json.loads(b)
        for desc in [m["config"]] + m["layers"]:
            if desc["digest"] not in self.blobs:
                return self.reply(400, {}, b'{"errors":[{"code":"MANIFEST_BLOB_UNKNOWN"}]}')
        self.manifests[tag] = b
        self.reply(201, {"Docker-Content-Digest": "sha256:" + hashlib.sha256(b).hexdigest()})


class PushTest(unittest.TestCase):
    def setUp(self):
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Registry)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "gw/boot"))
        os.makedirs(os.path.join(self.dir, "zone"))
        files = {}
        for p, b in [("gw/disk.raw.zst", os.urandom(150 << 10)), ("gw/boot/vmlinuz", b"k"), ("gw/boot/initrd.img", b"i"),
                     ("gw/boot/boot.json", b"{}"), ("zone/disk.raw.zst", b"z" * 10), ("licences.tsv", b"place\n")]:
            with open(os.path.join(self.dir, p), "wb") as f:
                f.write(b)
            files[p.removesuffix(".zst")] = {"sha256": "ab" * 32, "size": 1 << 30, "data_size": 5}
        with open(os.path.join(self.dir, "files.json"), "w") as f:
            json.dump(files, f)
        self.src = os.path.join(self.dir, "sources.tar")
        with open(self.src, "wb") as f:
            f.write(b"s" * 1000)

    def tearDown(self):
        self.srv.shutdown()

    def push(self):
        env = dict(os.environ, VM_REGISTRY_URL=self.url, GITHUB_ACTOR="ci", GITHUB_TOKEN="gh",
                   VM_PUSH_CHUNK=str(64 << 10))
        return subprocess.run([sys.executable, "-I", os.path.join(HERE, "push.py"), "0.1.0", "arm64", self.dir, self.src, "c" * 40],
                              env=env, capture_output=True, text=True, timeout=60)

    def test_pushes_source_then_images_and_prints_the_pin(self):
        r = self.push()
        self.assertEqual(r.returncode, 0, r.stderr)
        pin = json.loads(r.stdout)
        self.assertEqual(pin["target"], "aarch64-macos")
        self.assertEqual(pin["tag"], "0.1.0-arm64")
        m = Registry.manifests["0.1.0-arm64"]
        self.assertEqual(pin["manifest"], "sha256:" + hashlib.sha256(m).hexdigest())
        mj = json.loads(m)
        self.assertEqual(mj["artifactType"], "application/vnd.sekimore.vm-image.v1")
        self.assertEqual(mj["config"]["mediaType"], "application/vnd.oci.empty.v1+json")
        src = Registry.manifests["0.1.0-arm64-source"]
        self.assertEqual(mj["annotations"]["org.sekimore.vm-image.source"], "sha256:" + hashlib.sha256(src).hexdigest())
        titles = [l["annotations"]["org.opencontainers.image.title"] for l in mj["layers"]]
        self.assertEqual(titles, ["gw/disk.raw.zst", "gw/boot/vmlinuz", "gw/boot/initrd.img", "gw/boot/boot.json", "zone/disk.raw.zst", "licences.tsv"])
        disk = pin["files"][0]
        self.assertEqual((disk["compression"], disk["raw_size"], disk["data_size"]), ("zstd", 1 << 30, 5))
        with open(os.path.join(self.dir, "gw/disk.raw.zst"), "rb") as f:
            self.assertEqual(Registry.blobs[disk["blob"]], f.read())
        self.assertNotIn("compression", pin["files"][1])
        # the 150 KiB disk went in three chunks of 64 KiB
        per = {}
        for l in Registry.log:
            if l.startswith("PATCH "):
                per[l.split()[1]] = per.get(l.split()[1], 0) + 1
        self.assertEqual(max(per.values()), 3, Registry.log)
        # a second push of the same version is refused, and pushes nothing
        n = len(Registry.log)
        r = self.push()
        self.assertEqual(r.returncode, 1)
        self.assertIn("exists: a version is published once", r.stderr)
        self.assertFalse([l for l in Registry.log[n:] if not l.startswith("GET")], Registry.log[n:])


if __name__ == "__main__":
    unittest.main()
