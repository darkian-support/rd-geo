#!/usr/bin/env python3
"""Tests for the dedicated land-cover source-acquisition workflow (Ticket 004).

No publisher download is performed here: the workflow YAML is parsed and
inspected structurally, the upload layout is checked against the consumer
restore step in .github/workflows/opencode.yml, synthetic bundle fixtures
prove missing-file/checksum failures (with verification ordered before
upload in the workflow), and the fetch integrity helper proves that a
same-size file with wrong bytes is not accepted as already downloaded.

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
from verify_landcover_bundle import verify_landcover  # noqa: E402
from fetch_landcover import existing_file_verified, load_pinned_hashes  # noqa: E402
import landcover as lc  # noqa: E402

WORKFLOW = os.path.join(ROOT, ".github", "workflows", "landcover-source-acquisition.yml")
CONSUMER = os.path.join(ROOT, ".github", "workflows", "opencode.yml")
ARTIFACT_NAME = "red-dust-landcover-source-bundle"

REQUIRED_UPLOAD_PATHS = {
    "data/raw/landcover/ESA_WorldCover_10m_2021_v200_S18E030_Map.tif",
    "data/raw/landcover/ESA_WorldCover_10m_2021_v200_S21E030_Map.tif",
    "data/raw/landcover/WorldCover_PUM_V2.0.pdf",
    "data/raw/landcover/esa_worldcover_grid.geojson",
    "data/landcover_acquisition.json",
    "data/landcover-source-manifest.json",
    "docs/LANDCOVER_SOURCE_BUNDLE.md",
}

try:
    import yaml
    HAVE_YAML = True
except Exception:
    HAVE_YAML = False


def _load_workflow():
    with open(WORKFLOW, encoding="utf-8") as f:
        text = f.read()
    wf = yaml.safe_load(text) if HAVE_YAML else None
    return text, wf


def _steps(wf):
    steps = []
    for job in (wf.get("jobs") or {}).values():
        if isinstance(job, dict):
            steps.extend(job.get("steps") or [])
    return steps


def _step_index(steps, predicate):
    for i, step in enumerate(steps):
        if predicate(step):
            return i
    return -1


def _run(step):
    return str(step.get("run") or "")


class WorkflowTextTest(unittest.TestCase):
    """Text-level checks that run even without PyYAML."""

    def setUp(self):
        self.text, _ = _load_workflow()

    def test_required_commands_present_verbatim(self):
        for cmd in (
            "python3 scripts/fetch_landcover.py",
            "python3 scripts/build_landcover_bundle_manifest.py",
            "python3 scripts/verify_landcover_bundle.py --root . "
            "--manifest data/landcover-source-manifest.json",
        ):
            self.assertIn(cmd, self.text)
        self.assertIn("actions/upload-artifact@v4", self.text)
        self.assertIn(f"name: {ARTIFACT_NAME}", self.text)
        self.assertIn("retention-days: 90", self.text)
        self.assertIn("compression-level: 0", self.text)
        self.assertIn("if-no-files-found: error", self.text)
        self.assertIn("workflow_dispatch", self.text)
        self.assertIn("GITHUB_STEP_SUMMARY", self.text)
        self.assertIn("${{ github.run_id }}", self.text)


@unittest.skipUnless(HAVE_YAML, "PyYAML not available")
class WorkflowYamlTest(unittest.TestCase):
    def setUp(self):
        self.text, self.wf = _load_workflow()
        self.assertIsInstance(self.wf, dict)
        self.steps = _steps(self.wf)
        self.assertTrue(self.steps)

    def test_yaml_parses_and_is_dispatchable(self):
        # YAML 1.1 parses the bare key `on:` as boolean True.
        on = self.wf.get("on", self.wf.get(True))
        self.assertIsNotNone(on, "workflow has no 'on' trigger")
        triggers = on.keys() if isinstance(on, dict) else on
        self.assertIn("workflow_dispatch", list(triggers))

    def test_checkout_and_capacity_before_acquisition(self):
        checkout = _step_index(self.steps, lambda s: str(s.get("uses", "")).startswith("actions/checkout@"))
        capacity = _step_index(self.steps, lambda s: "df -h" in _run(s) and "free -h" in _run(s))
        fetch = _step_index(self.steps, lambda s: "fetch_landcover.py" in _run(s))
        self.assertGreaterEqual(checkout, 0)
        self.assertGreaterEqual(capacity, 0)
        self.assertLess(checkout, fetch)
        self.assertLess(capacity, fetch)

    def test_dependency_install_records_versions(self):
        idx = _step_index(self.steps, lambda s: "apt-get install" in _run(s))
        self.assertGreaterEqual(idx, 0)
        run = _run(self.steps[idx])
        for tool in ("curl", "python3-gdal", "gdal-bin"):
            self.assertIn(tool, run)
        self.assertIn("gdalinfo --version", run)
        self.assertIn("from osgeo import gdal", run)

    def test_acquisition_sequence_verified_before_upload(self):
        fetch = _step_index(self.steps, lambda s: _run(s).strip() == "python3 scripts/fetch_landcover.py")
        build = _step_index(
            self.steps,
            lambda s: _run(s).strip() == "python3 scripts/build_landcover_bundle_manifest.py")
        verify = _step_index(
            self.steps,
            lambda s: _run(s).strip() ==
            "python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json")
        independent = _step_index(self.steps, lambda s: "Independently confirm" in str(s.get("name", "")))
        upload = _step_index(self.steps, lambda s: str(s.get("uses", "")) == "actions/upload-artifact@v4")
        for idx in (fetch, build, verify, independent, upload):
            self.assertGreaterEqual(idx, 0)
        self.assertLess(fetch, build)
        self.assertLess(build, verify)
        self.assertLess(verify, independent)
        self.assertLess(independent, upload)
        irun = _run(self.steps[independent])
        self.assertIn("hashlib.sha256", irun)
        self.assertIn("bundle_id", irun)

    def test_upload_step_configuration_and_paths(self):
        idx = _step_index(self.steps, lambda s: str(s.get("uses", "")) == "actions/upload-artifact@v4")
        with_block = self.steps[idx].get("with") or {}
        self.assertEqual(ARTIFACT_NAME, with_block.get("name"))
        self.assertEqual("error", with_block.get("if-no-files-found"))
        self.assertEqual(90, int(with_block.get("retention-days")))
        self.assertEqual(0, int(with_block.get("compression-level")))
        paths = {ln.strip() for ln in str(with_block.get("path", "")).splitlines() if ln.strip()}
        self.assertTrue(REQUIRED_UPLOAD_PATHS.issubset(paths),
                        f"missing upload paths: {REQUIRED_UPLOAD_PATHS - paths}")
        for p in paths:
            self.assertFalse(p.startswith("data/derived"), p)
            self.assertNotIn(".gpkg", p)
            self.assertFalse(p.startswith("qgis/"), p)
            self.assertNotIn("zimbabwe_open_gis_data", p)
            self.assertNotIn("zimbabwe-261230", p)

    def test_summary_records_run_bundle_expiry_and_licence(self):
        idx = _step_index(self.steps, lambda s: "GITHUB_STEP_SUMMARY" in _run(s))
        self.assertGreaterEqual(idx, 0)
        step = self.steps[idx]
        run = _run(step)
        env = step.get("env") or {}
        self.assertIn("github.run_id", str(env.get("RUN_ID", "")))
        self.assertIn("bundle_id", run)
        self.assertIn("timedelta(days=90)", run)
        self.assertIn("total", run.lower())
        self.assertIn("licence", run.lower())
        self.assertIn("attribution", run.lower())
        self.assertIn("sha256", run)

    def test_no_base_bundle_opencode_or_secret_dependencies(self):
        text_without_landcover_name = self.text.replace(ARTIFACT_NAME, "")
        for forbidden in (
            "red-dust-source-bundle",
            "download-artifact",
            "run_all.sh",
            "secrets.",
            "zimbabwe_open_gis_data",
            "zimbabwe-261230",
        ):
            self.assertNotIn(forbidden, text_without_landcover_name)
        lowered = self.text.lower()
        self.assertNotIn("opencode", lowered)
        self.assertNotIn("earth-engine", lowered)
        self.assertNotIn("google_cloud", lowered)

    def test_upload_layout_matches_consumer_restore(self):
        with open(CONSUMER, encoding="utf-8") as f:
            consumer = f.read()
        idx = _step_index(self.steps, lambda s: str(s.get("uses", "")) == "actions/upload-artifact@v4")
        paths = {ln.strip() for ln in
                 str((self.steps[idx].get("with") or {}).get("path", "")).splitlines() if ln.strip()}
        # Consumer downloads to data/landcover-bundle-download/ and copies
        # data/raw/landcover/., the manifest and the acquisition record.
        self.assertIn("data/landcover-bundle-download/data/raw/landcover/", consumer)
        self.assertIn("data/landcover-bundle-download/data/landcover-source-manifest.json", consumer)
        self.assertIn("data/landcover-bundle-download/data/landcover_acquisition.json", consumer)
        for required in REQUIRED_UPLOAD_PATHS:
            if required.startswith("data/raw/landcover/"):
                self.assertIn(required, paths)
            elif required.startswith("data/"):
                self.assertIn(required, paths)


class FetchIntegrityTest(unittest.TestCase):
    def test_same_size_wrong_bytes_not_verified(self):
        good = b"B" * 1000
        pinned = hashlib.sha256(good).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "tile.tif")
            with open(dest, "wb") as f:
                f.write(b"A" * 1000)  # same size, wrong bytes
            self.assertFalse(existing_file_verified(dest, 1000, pinned))
            with open(dest, "wb") as f:
                f.write(good)
            self.assertTrue(existing_file_verified(dest, 1000, pinned))

    def test_missing_and_wrong_size_not_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "tile.tif")
            self.assertFalse(existing_file_verified(dest, 1000, "0" * 64))
            with open(dest, "wb") as f:
                f.write(b"A" * 999)
            self.assertFalse(existing_file_verified(dest, 1000, None))

    def test_size_only_fallback_without_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "tile.tif")
            with open(dest, "wb") as f:
                f.write(b"A" * 1000)
            self.assertTrue(existing_file_verified(dest, 1000, None))

    def test_tracked_manifest_pins_all_four_files(self):
        pinned = load_pinned_hashes()
        for name in (
            "ESA_WorldCover_10m_2021_v200_S18E030_Map.tif",
            "ESA_WorldCover_10m_2021_v200_S21E030_Map.tif",
            "WorldCover_PUM_V2.0.pdf",
            "esa_worldcover_grid.geojson",
        ):
            self.assertIn(name, pinned)
            self.assertRegex(pinned[name], r"^[0-9a-f]{64}$")


TILE_BYTES = b"esa-worldcover-tile-bytes" * 200
DOC_BYTES = b"pum-pdf-bytes" * 50


def _sha(b):
    return hashlib.sha256(b).hexdigest()


class FailBeforeUploadFixtureTest(unittest.TestCase):
    """Missing/corrupt source files must fail verification (which the
    workflow runs, plus an independent confirmation, before upload)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "data", "raw", "landcover"))
        self.tile = os.path.join(
            self.root, "data/raw/landcover/ESA_WorldCover_10m_2021_v200_S18E030_Map.tif")
        with open(self.tile, "wb") as f:
            f.write(TILE_BYTES)
        with open(os.path.join(self.root, "data/raw/landcover/WorldCover_PUM_V2.0.pdf"), "wb") as f:
            f.write(DOC_BYTES)
        files = [
            {"source_id": lc.SOURCE_ID, "path": "data/raw/landcover/ESA_WorldCover_10m_2021_v200_S18E030_Map.tif",
             "kind": "source", "tile": "S18E030", "size_bytes": len(TILE_BYTES),
             "sha256": _sha(TILE_BYTES), "required": True},
            {"source_id": lc.SOURCE_ID, "path": "data/raw/landcover/WorldCover_PUM_V2.0.pdf",
             "kind": "metadata", "size_bytes": len(DOC_BYTES), "sha256": _sha(DOC_BYTES), "required": True},
        ]
        self.manifest = {
            "schema_version": "1.0.0", "bundle_id": "rd-landcover-test",
            "required_source_ids": [lc.SOURCE_ID],
            "sources": [{"source_id": lc.SOURCE_ID, "licence": "CC BY 4.0"}],
            "product": {"name": lc.PRODUCT_NAME, "licence": "CC BY 4.0",
                        "attribution": lc.ATTRIBUTION, "reference_year": 2021,
                        "version": "v200", "nodata": 0, "legend": lc.LEGEND,
                        "tiles": [{"tile": "S18E030", "path": files[0]["path"]}]},
            "files": files,
        }
        self.mpath = os.path.join(self.root, "data", "landcover-source-manifest.json")
        with open(self.mpath, "w") as f:
            json.dump(self.manifest, f)

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid_fixture_passes(self):
        errors, _ = verify_landcover(self.root, self.mpath)
        self.assertEqual([], errors)

    def test_missing_file_fails(self):
        os.remove(self.tile)
        errors, _ = verify_landcover(self.root, self.mpath)
        self.assertTrue(any("missing" in e for e in errors), errors)

    def test_checksum_mismatch_fails(self):
        with open(self.tile, "ab") as f:
            f.write(b"x")
        errors, _ = verify_landcover(self.root, self.mpath)
        self.assertTrue(any("sha256 mismatch" in e or "size mismatch" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
