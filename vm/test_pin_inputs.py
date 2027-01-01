#!/usr/bin/env python3
"""vm/pin-inputs.py without the network: the parsing of the lists it reads. The shapes of
cloud.debian.org's folder index and SHA512SUMS were read on 2027-01-01 (folders such as
20261231-2709); go.dev's and static.rust-lang.org's are from memory: vm-pin's first run checks them.

  python3 vm/test_pin_inputs.py
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("pin_inputs", os.path.join(HERE, "pin-inputs.py"))
pin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pin)


class Sums(unittest.TestCase):
    def test_the_lines_of_sha512sums(self):
        text = ("aa" * 64 + "  debian-13-genericcloud-amd64.tar.xz\n" + "bb" * 64 + "  debian-13-genericcloud-arm64.tar.xz\nnot a line\n").encode()
        self.assertEqual(pin.sums_of(text), {"debian-13-genericcloud-amd64.tar.xz": "aa" * 64, "debian-13-genericcloud-arm64.tar.xz": "bb" * 64})


class Lists(unittest.TestCase):
    def test_newest_folder(self):
        self.assertEqual(pin.newest_folder('<a href="20261217-2695/">x</a><a href="20261231-2709/">y</a><a href="daily/"><a href="latest/">'), "20261231-2709")

    def test_newest_go_is_stable(self):
        self.assertEqual(pin.newest_go([{"version": "go1.26rc1", "stable": False}, {"version": "go1.25.14", "stable": True}]), "1.25.14")

    def test_newest_rust(self):
        self.assertEqual(pin.newest_rust('[pkg.cargo]\nversion = "0.93.0 (x 2027-01-01)"\n[pkg.rust]\nversion = "1.92.0 (ded5c06cf 2027-01-01)"\n'), "1.92.0")


if __name__ == "__main__":
    unittest.main()
