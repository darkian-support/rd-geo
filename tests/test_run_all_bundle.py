#!/usr/bin/env python3
"""Ticket 006 / MAP-013 regression tests for scripts/run_all.sh modes.

Proves (statically and functionally) that in bundle mode both restored
bundles are verified BEFORE any mutating/fetching command runs, and that a
failed verification leaves tracked source pins/manifests byte-identical.
Functional tests run the real script in a tiny synthetic sandbox whose
verification fails; no GIS processing or downloads are involved.
Runnable with: python3 -m unittest discover -s tests -v
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import landcover as lc  # noqa: E402

RUN_ALL = os.path.join(ROOT, "scripts", "run_all.sh")


def _exec_lines(text):
    """(index, stripped) for lines that execute a command (not comments)."""
    out = []
    for i, line in enumerate(text.splitlines()):
        s = line.strip()
        if s.startswith(("python3 ", "unzip ", "QT_QPA_PLATFORM=")):
            out.append((i, s))
    return out


def _first_exec(text, needle):
    for i, s in _exec_lines(text):
        if needle in s:
            return i
    return -1


class StaticOrderingTest(unittest.TestCase):
    def setUp(self):
        self.text = open(RUN_ALL, encoding="utf-8").read()

    def test_bundle_verification_before_any_mutating_command(self):
        v_src = _first_exec(self.text, "scripts/verify_source_bundle.py")
        v_lc = _first_exec(self.text, "scripts/verify_landcover_bundle.py")
        v_bldg = _first_exec(self.text, "scripts/verify_building_bundle.py")
        self.assertGreaterEqual(v_src, 0)
        self.assertGreater(v_lc, v_src)
        self.assertGreater(v_bldg, v_lc)
        for mutating in ("scripts/env_check.py", "scripts/fetch_sources.py",
                         "scripts/fetch_landcover.py", "scripts/build_aoi.py",
                         "scripts/build_landcover.py", "unzip -o",
                         "scripts/build_buildings_enriched.py"):
            idx = _first_exec(self.text, mutating)
            self.assertGreaterEqual(idx, 0, mutating)
            self.assertLess(v_bldg, idx, f"{mutating} executes before bundle verification")

    def test_bundle_branch_never_executes_fetch_or_env_check(self):
        start = self.text.index('if [ "$MODE" = bundle ]')
        end = self.text.index("\nelse\n", start)
        branch = self.text[start:end]
        execs = "\n".join(s for _, s in _exec_lines(branch))
        self.assertIn("verify_source_bundle.py", execs)
        self.assertIn("verify_landcover_bundle.py", execs)
        self.assertIn("verify_building_bundle.py", execs)
        self.assertNotIn("env_check.py", execs)
        self.assertNotIn("fetch_sources.py", execs)
        self.assertNotIn("fetch_landcover.py", execs)
        self.assertNotIn("fetch_buildings.py", execs)
        self.assertNotIn("curl", execs)

    def test_explicit_modes_and_no_silent_default_fetch(self):
        self.assertIn("--bundle", self.text)
        self.assertIn("--acquire", self.text)
        self.assertIn("Refusing to fetch silently", self.text)
        # Acquisition is confined to explicit --acquire/--full-bgs execution.
        self.assertIn("scripts/fetch_sources.py --full-bgs", self.text)

    def test_env_check_stdout_only_does_not_write(self):
        src = open(os.path.join(ROOT, "scripts/env_check.py"), encoding="utf-8").read()
        self.assertIn("--stdout-only", src)
        self.assertIn("tool-versions.json", src)


SANDBOX_SCRIPTS = ["run_all.sh", "verify_source_bundle.py", "verify_landcover_bundle.py",
                   "verify_building_bundle.py", "landcover.py", "buildings.py",
                   "gpkg_crs.py", "metric_crs.py"]


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _make_sandbox(root, source_ok, landcover_present, building_present=False):
    os.makedirs(os.path.join(root, "scripts"))
    os.makedirs(os.path.join(root, "data", "raw", "landcover"))
    for name in SANDBOX_SCRIPTS:
        shutil.copy(os.path.join(ROOT, "scripts", name), os.path.join(root, "scripts", name))
    zip_bytes = b"PK\x03\x04-not-a-real-zip"
    with open(os.path.join(root, "data/raw/zimbabwe_open_gis_data.zip"), "wb") as f:
        f.write(zip_bytes)
    src_manifest = {
        "schema_version": "1.0.0", "bundle_id": "rd-source-test",
        "required_source_ids": ["src"],
        "sources": [{"source_id": "src"}],
        "files": [{"source_id": "src", "path": "data/raw/zimbabwe_open_gis_data.zip",
                   "kind": "source", "size_bytes": len(zip_bytes),
                   "sha256": _sha(zip_bytes) if source_ok else "0" * 64, "required": True}],
    }
    with open(os.path.join(root, "data/source-bundle-manifest.json"), "w") as f:
        json.dump(src_manifest, f)
    # Tracked pins that a buggy bundle mode would overwrite (MAP-013).
    with open(os.path.join(root, "tool-versions.json"), "w") as f:
        f.write('{"pinned": true}\n')
    with open(os.path.join(root, "data/manifest.json"), "w") as f:
        f.write('{"pinned": "manifest"}\n')
    if landcover_present:
        lc_manifest = {
            "schema_version": "1.0.0", "bundle_id": "rd-landcover-test",
            "required_source_ids": [lc.SOURCE_ID],
            "sources": [{"source_id": lc.SOURCE_ID, "licence": "CC BY 4.0"}],
            "product": {"name": lc.PRODUCT_NAME, "licence": "CC BY 4.0",
                        "attribution": lc.ATTRIBUTION, "reference_year": 2021,
                        "version": "v200", "nodata": lc.NODATA, "legend": lc.LEGEND,
                        "tiles": [{"tile": "S18E030",
                                   "path": "data/raw/landcover/missing.tif"}]},
            "files": [{"source_id": lc.SOURCE_ID, "path": "data/raw/landcover/missing.tif",
                       "kind": "source", "tile": "S18E030", "size_bytes": 10,
                       "sha256": "0" * 64, "required": True}],
        }
        with open(os.path.join(root, "data/landcover-source-manifest.json"), "w") as f:
            json.dump(lc_manifest, f)
    if building_present:
        import buildings as bmod
        identities = [{"name": "193_buildings.csv.gz", "size_bytes": 10,
                       "sha256": "0" * 64}]
        bldg_manifest = {
            "schema_version": "1.0.0",
            "bundle_id": bmod.compute_bundle_id(identities),
            "required_source_ids": [bmod.SOURCE_ID],
            "sources": [{"source_id": bmod.SOURCE_ID, "licence": "CC BY 4.0 (elected)"}],
            "product": {"name": bmod.PRODUCT_NAME, "version": "v3", "tile": "193",
                        "licence": "CC BY 4.0", "licence_elected": "CC BY 4.0",
                        "licence_dual": "CC BY 4.0 or ODbL v1.0",
                        "attribution": bmod.ATTRIBUTION,
                        "confidence_thresholds_cell_193": {
                            "s2_token": "193",
                            "confidence_threshold_90pct_precision": 0.755},
                        "tiles": [{"tile": "193",
                                   "path": "data/raw/buildings/193_buildings.csv.gz"}]},
            "files": [{"source_id": bmod.SOURCE_ID,
                       "path": "data/raw/buildings/193_buildings.csv.gz",
                       "kind": "source", "tile": "193", "size_bytes": 10,
                       "sha256": "0" * 64, "required": True},
                      {"source_id": bmod.SOURCE_ID,
                       "path": "data/raw/buildings/score_thresholds_s2_level_4.csv",
                       "kind": "metadata", "size_bytes": 10,
                       "sha256": "0" * 64, "required": True},
                      {"source_id": bmod.SOURCE_ID,
                       "path": "data/raw/buildings/tiles.geojson",
                       "kind": "metadata", "size_bytes": 10,
                       "sha256": "0" * 64, "required": True},
                      {"source_id": bmod.SOURCE_ID,
                       "path": "data/raw/buildings/google_open_buildings_documentation.html",
                       "kind": "documentation", "size_bytes": 10,
                       "sha256": "0" * 64, "required": True}],
        }
        # bundle_id must match the full file list for the identity recompute.
        bldg_manifest["bundle_id"] = bmod.compute_bundle_id(
            [{"name": os.path.basename(f["path"]), "size_bytes": f["size_bytes"],
              "sha256": f["sha256"]} for f in bldg_manifest["files"]])
        with open(os.path.join(root, "data/building-source-manifest.json"), "w") as f:
            json.dump(bldg_manifest, f)


def _hash(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


class FunctionalFailClosedTest(unittest.TestCase):
    def _run_sandbox(self, source_ok, landcover_present, building_present=False):
        tmp = tempfile.TemporaryDirectory()
        root = tmp.name
        _make_sandbox(root, source_ok, landcover_present, building_present)
        pins = ["tool-versions.json", "data/manifest.json",
                "data/source-bundle-manifest.json"]
        if landcover_present:
            pins.append("data/landcover-source-manifest.json")
        if building_present:
            pins.append("data/building-source-manifest.json")
        before = {p: _hash(os.path.join(root, p)) for p in pins}
        proc = subprocess.run(["bash", "scripts/run_all.sh", "--bundle"],
                              cwd=root, capture_output=True, text=True, timeout=120)
        after = {p: _hash(os.path.join(root, p)) for p in pins}
        extracted = os.path.exists(os.path.join(root, "data/raw/bgs_extracted"))
        derived = os.path.exists(os.path.join(root, "data/derived"))
        tmp.cleanup()
        return proc, before, after, extracted, derived

    def test_corrupt_source_bundle_fails_before_mutation(self):
        proc, before, after, extracted, derived = self._run_sandbox(
            source_ok=False, landcover_present=False)
        self.assertNotEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("verification FAILED", proc.stdout + proc.stderr)
        self.assertEqual(before, after)  # pins/manifests byte-identical
        self.assertFalse(extracted)
        self.assertFalse(derived)

    def test_corrupt_landcover_bundle_fails_before_mutation(self):
        proc, before, after, extracted, derived = self._run_sandbox(
            source_ok=True, landcover_present=True)
        self.assertNotEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("verification FAILED", proc.stdout + proc.stderr)
        self.assertEqual(before, after)
        self.assertFalse(extracted)  # no unzip/extraction happened
        self.assertFalse(derived)

    def test_corrupt_building_bundle_fails_before_mutation(self):
        proc, before, after, extracted, derived = self._run_sandbox(
            source_ok=True, landcover_present=False, building_present=True)
        self.assertNotEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("verification FAILED", proc.stdout + proc.stderr)
        self.assertEqual(before, after)
        self.assertFalse(extracted)
        self.assertFalse(derived)


if __name__ == "__main__":
    unittest.main()
