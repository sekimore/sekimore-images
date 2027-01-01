#!/usr/bin/env python3
"""vm/push.py against a mock registry on 127.0.0.1: the upload as the OCI distribution spec has
it (POST, PATCH in chunks with Content-Range, PUT ?digest=, HEAD for a blob it has, PUT of the
manifest by tag, 404 for a free tag, 401 for a token run out). The spec and memory, not a capture
of ghcr.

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
    # the token it takes; the test changes it to make the client's run out
    current, tokens, fail_put = ["t0k"], [0], [None]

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
        if self.headers.get("Authorization") != "Bearer " + self.current[0]:
            self.reply(401, {"WWW-Authenticate": 'Bearer realm="x"'})
            return False
        return True

    def do_GET(self):
        self.log.append("GET " + self.path)
        if self.path.startswith("/token?"):
            ok = self.headers.get("Authorization", "").startswith("Basic ")
            self.tokens[0] += 1
            return self.reply(200 if ok else 401, {}, json.dumps({"token": self.current[0]}).encode())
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
        if not self.authorized():
            self.body()
            return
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
        if not self.authorized():
            return
        tag = self.path.rsplit("/", 1)[1]
        self.log.append("PUT manifest %s" % tag)
        if tag == self.fail_put[0]:
            self.fail_put[0] = None
            return self.reply(500)
        m = json.loads(b)
        for desc in [m["config"]] + m["layers"]:
            if desc["digest"] not in self.blobs:
                return self.reply(400, {}, b'{"errors":[{"code":"MANIFEST_BLOB_UNKNOWN"}]}')
        self.manifests[tag] = b
        self.reply(201, {"Docker-Content-Digest": "sha256:" + hashlib.sha256(b).hexdigest()})


class PushTest(unittest.TestCase):
    def setUp(self):
        Registry.blobs.clear(); Registry.uploads.clear(); Registry.manifests.clear(); Registry.log.clear()
        Registry.current[0], Registry.tokens[0], Registry.fail_put[0] = "t0k", 0, None
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Registry)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        self.dir = tempfile.mkdtemp()
        self.args = []
        for arch in ("arm64", "amd64"):
            d = os.path.join(self.dir, arch)
            os.makedirs(os.path.join(d, "gw/boot"))
            os.makedirs(os.path.join(d, "zone"))
            files = {}
            for p, b in [("gw/disk.raw.zst", os.urandom(150 << 10)), ("gw/boot/vmlinuz", b"k" + arch.encode()), ("gw/boot/initrd.img", b"i"),
                         ("gw/boot/boot.json", b"{}"), ("zone/disk.raw.zst", b"z" * 10), ("licences.tsv", b"place\n" + arch.encode())]:
                with open(os.path.join(d, p), "wb") as f:
                    f.write(b)
                files[p.removesuffix(".zst")] = {"sha256": "ab" * 32, "size": 1 << 30, "data_size": 5}
            with open(os.path.join(d, "files.json"), "w") as f:
                json.dump(files, f)
            src = os.path.join(d, "sources.tar")
            with open(src, "wb") as f:
                f.write(arch.encode() * 500)
            self.args.append("%s=%s,%s" % (arch, d, src))
        self.dir = os.path.join(self.dir, "arm64")

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def push(self):
        env = dict(os.environ, VM_REGISTRY_URL=self.url, GITHUB_ACTOR="ci", GITHUB_TOKEN="gh",
                   VM_PUSH_CHUNK=str(64 << 10))
        return subprocess.run([sys.executable, "-I", os.path.join(HERE, "push.py"), "0.1.0", "c" * 40] + self.args,
                              env=env, capture_output=True, text=True, timeout=60)

    def test_pushes_source_then_images_and_prints_the_pin(self):
        r = self.push()
        self.assertEqual(r.returncode, 0, r.stderr)
        whole = json.loads(r.stdout)
        self.assertEqual((whole["version"], whole["made_from"]), ("0.1.0", "c" * 40))
        self.assertEqual([t["target"] for t in whole["targets"]], ["aarch64-macos", "x86_64-windows"])
        pin = whole["targets"][0]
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
        # every blob before the first manifest
        first = next(i for i, l in enumerate(Registry.log) if l.startswith("PUT manifest"))
        self.assertFalse([l for l in Registry.log[first:] if l.startswith(("POST", "PATCH", "PUT upload"))], Registry.log[first:])
        # the same run again: every tag holds its manifest, nothing is written, the same pin
        n = len(Registry.log)
        r2 = self.push()
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertEqual(json.loads(r2.stdout), whole)
        self.assertFalse([l for l in Registry.log[n:] if l.startswith(("POST", "PATCH", "PUT"))], Registry.log[n:])

    def test_a_tag_with_another_manifest_is_refused_before_any_is_put(self):
        Registry.manifests["0.1.0-amd64"] = b'{"other":1}'
        r = self.push()
        self.assertEqual(r.returncode, 1)
        self.assertIn("0.1.0-amd64 holds another manifest", r.stderr)
        self.assertFalse([l for l in Registry.log if l.startswith("PUT manifest")], Registry.log)

    def test_a_run_that_failed_while_tagging_can_run_again(self):
        Registry.fail_put[0] = "0.1.0-amd64-source"
        r = self.push()
        self.assertEqual(r.returncode, 1)
        self.assertIn("0.1.0-arm64", Registry.manifests)
        self.assertNotIn("0.1.0-amd64", Registry.manifests)
        r = self.push()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(Registry.manifests), ["0.1.0-amd64", "0.1.0-amd64-source", "0.1.0-arm64", "0.1.0-arm64-source"])

    def test_a_token_that_ran_out_is_replaced(self):
        orig = Registry.do_PATCH
        def patch(h):
            if Registry.current[0] == "t0k" and Registry.tokens[0] == 1:
                Registry.current[0] = "t1k"
            return orig(h)
        Registry.do_PATCH = patch
        try:
            r = self.push()
        finally:
            Registry.do_PATCH = orig
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(Registry.tokens[0], 2)


if __name__ == "__main__":
    unittest.main()
