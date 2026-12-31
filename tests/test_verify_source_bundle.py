#!/usr/bin/env python3
"""Regression tests for scripts/verify_source_bundle.py (Ticket 002, Part D).

Runnable with: python3 -m unittest discover -s tests -v
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from verify_source_bundle import verify_bundle  # noqa: E402

BGS_BYTES = b"pinned-bgs-archive-bytes" * 100
PBF_BYTES = b"pinned-osm-pbf-bytes" * 50


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _md5(b):
    return hashlib.md5(b).hexdigest()


class VerifySourceBundleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "data", "raw"))
        self.bgs = os.path.join(self.root, "data", "raw", "zimbabwe_open_gis_data.zip")
        self.pbf = os.path.join(self.root, "data", "raw", "zimbabwe-261230.osm.pbf")
        with open(self.bgs, "wb") as f:
            f.write(BGS_BYTES)
        with open(self.pbf, "wb") as f:
            f.write(PBF_BYTES)
        self.manifest = {
            "schema_version": "1.0.0",
            "bundle_id": "rd-source-testbundle",
            "required_source_ids": ["src-bgs", "src-pbf"],
            "sources": [
                {"source_id": "src-bgs", "licence": "CC BY 4.0"},
                {"source_id": "src-pbf", "licence": "ODbL 1.0"},
            ],
            "files": [
                {"source_id": "src-bgs", "path": "data/raw/zimbabwe_open_gis_data.zip",
                 "size_bytes": len(BGS_BYTES), "sha256": _sha(BGS_BYTES),
                 "publisher_checksum": {"algorithm": "md5", "value": _md5(BGS_BYTES)},
                 "required": True},
                {"source_id": "src-pbf", "path": "data/raw/zimbabwe-261230.osm.pbf",
                 "size_bytes": len(PBF_BYTES), "sha256": _sha(PBF_BYTES),
                 "publisher_checksum": {"algorithm": "md5", "value": _md5(PBF_BYTES)},
                 "required": True},
            ],
        }
        self.mpath = os.path.join(self.root, "data", "source-bundle-manifest.json")
        self._write_manifest()

    def tearDown(self):
        self.tmp.cleanup()

    def _write_manifest(self):
        with open(self.mpath, "w") as f:
            json.dump(self.manifest, f)

    def _verify(self):
        errors, _ = verify_bundle(self.root, self.mpath)
        return errors

    def test_valid_bundle_passes(self):
        self.assertEqual([], self._verify())

    def test_missing_file_fails(self):
        os.remove(self.pbf)
        errors = self._verify()
        self.assertTrue(any("missing" in e for e in errors), errors)

    def test_wrong_checksum_fails(self):
        with open(self.pbf, "ab") as f:  # same prefix, extra byte -> sha+size+md5 drift
            f.write(b"x")
        errors = self._verify()
        self.assertTrue(any("sha256 mismatch" in e for e in errors), errors)

    def test_wrong_size_fails(self):
        self.manifest["files"][1]["size_bytes"] += 1  # hash stays correct
        self._write_manifest()
        errors = self._verify()
        self.assertTrue(any("size mismatch" in e for e in errors), errors)

    def test_unsupported_schema_fails(self):
        self.manifest["schema_version"] = "99.0.0"
        self._write_manifest()
        errors = self._verify()
        self.assertTrue(any("unsupported manifest schema_version" in e for e in errors), errors)

    def test_missing_required_source_id_fails(self):
        self.manifest["sources"] = [s for s in self.manifest["sources"]
                                    if s["source_id"] != "src-pbf"]
        self._write_manifest()
        errors = self._verify()
        self.assertTrue(any("required source_id" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
