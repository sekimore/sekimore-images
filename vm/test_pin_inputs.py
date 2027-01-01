#!/usr/bin/env python3
"""vm/pin-inputs.py without the network: the signature of SHA512SUMS by the pinned key (a key made
here stands in for Debian's), and the parsing of the lists it reads. The real lists' shapes are
from memory: the vm-pin workflow's first run checks them.

  python3 vm/test_pin_inputs.py
"""
import importlib.util
import os
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("pin_inputs", os.path.join(HERE, "pin-inputs.py"))
pin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pin)


def gpg(home, *args, **kw):
    return subprocess.run(["gpg", "--batch", "--homedir", home, *args], check=True, capture_output=True, **kw).stdout


def fingerprint(home):
    out = gpg(home, "--with-colons", "--list-keys").decode()
    return [line.split(":")[9] for line in out.splitlines() if line.startswith("fpr:")][0]


def new_key(d, name):
    home = os.path.join(d, name)
    os.mkdir(home, 0o700)
    gpg(home, "--passphrase", "", "--quick-gen-key", "%s <%s@example.com>" % (name, name), "ed25519", "sign", "never")
    return home


class Signature(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.home = os.path.join(self.d, "h")
        os.mkdir(self.home, 0o700)
        gpg(self.home, "--passphrase", "", "--quick-gen-key", "test <t@example.com>", "ed25519", "sign", "never")
        self.key = os.path.join(self.d, "key.asc")
        with open(self.key, "wb") as f:
            f.write(gpg(self.home, "--armor", "--export"))
        self.fpr = os.path.join(self.d, "key.fingerprint")
        with open(self.fpr, "w") as f:
            f.write(fingerprint(self.home) + "\n")
        self.sums = b"aa" * 64 + b"  debian-13-genericcloud-amd64.tar.xz\n"
        p = os.path.join(self.d, "SHA512SUMS")
        with open(p, "wb") as f:
            f.write(self.sums)
        gpg(self.home, "--detach-sign", "-o", p + ".sign", p)
        with open(p + ".sign", "rb") as f:
            self.sign = f.read()

    def test_a_good_signature_gives_the_sums(self):
        got = pin.verified_sums(self.sums, self.sign, self.key, self.fpr)
        self.assertEqual(got, {"debian-13-genericcloud-amd64.tar.xz": "aa" * 64})

    def test_changed_sums_are_refused(self):
        with self.assertRaises(SystemExit) as e:
            pin.verified_sums(self.sums.replace(b"aa", b"bb", 1), self.sign, self.key, self.fpr)
        self.assertIn("not good", str(e.exception))

    def test_another_key_with_its_own_fingerprint_is_refused(self):
        # the key file and fingerprint swapped together still do not make Debian's signature good
        other = new_key(self.d, "other")
        k = os.path.join(self.d, "other.asc")
        with open(k, "wb") as f:
            f.write(gpg(other, "--armor", "--export"))
        fp = os.path.join(self.d, "other.fingerprint")
        with open(fp, "w") as f:
            f.write(fingerprint(other))
        with self.assertRaises(SystemExit):
            pin.verified_sums(self.sums, self.sign, k, fp)

    def test_a_key_file_that_is_not_the_pinned_fingerprint_is_refused(self):
        with open(self.fpr, "w") as f:
            f.write("A" * 40)
        with self.assertRaises(SystemExit) as e:
            pin.verified_sums(self.sums, self.sign, self.key, self.fpr)
        self.assertIn("not the pinned", str(e.exception))

    def test_a_key_file_with_two_keys_is_refused(self):
        # a second key beside the pinned one, which could sign instead
        other = new_key(self.d, "second")
        with open(self.key, "ab") as f:
            f.write(gpg(other, "--armor", "--export"))
        with self.assertRaises(SystemExit) as e:
            pin.verified_sums(self.sums, self.sign, self.key, self.fpr)
        self.assertIn("2 keys, not one", str(e.exception))

    def test_no_pinned_key_stops(self):
        with self.assertRaises(SystemExit) as e:
            pin.verified_sums(self.sums, self.sign, os.path.join(self.d, "none.asc"), self.fpr)
        self.assertIn("not pinned yet", str(e.exception))
        with self.assertRaises(SystemExit) as e:
            pin.verified_sums(self.sums, self.sign, self.key, os.path.join(self.d, "none.fingerprint"))
        self.assertIn("not pinned yet", str(e.exception))


class Lists(unittest.TestCase):
    def test_newest_folder(self):
        self.assertEqual(pin.newest_folder('<a href="20261201-1000/">x</a><a href="20261215-2345/">y</a><a href="latest/">'), "20261215-2345")

    def test_newest_go_is_stable(self):
        self.assertEqual(pin.newest_go([{"version": "go1.26rc1", "stable": False}, {"version": "go1.25.14", "stable": True}]), "1.25.14")

    def test_newest_rust(self):
        self.assertEqual(pin.newest_rust('[pkg.cargo]\nversion = "0.93.0 (x 2027-01-01)"\n[pkg.rust]\nversion = "1.92.0 (ded5c06cf 2027-01-01)"\n'), "1.92.0")


if __name__ == "__main__":
    unittest.main()
