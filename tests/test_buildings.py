#!/usr/bin/env python3
"""Ticket 007 tests: building source bundle verification, confidence/dedup
policy logic, subregion assignment, workflow upload paths, and (when the
derived GeoPackage is built) enriched-layer preservation/provenance.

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
import buildings as B  # noqa: E402
from verify_building_bundle import verify_buildings  # noqa: E402
from fetch_buildings import existing_file_verified  # noqa: E402

TILE_BYTES = b"google-tile-bytes" * 200
META_BYTES = b"metadata-bytes" * 50


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _manifest(files):
    identities = [{"name": os.path.basename(f["path"]),
                   "size_bytes": f["size_bytes"], "sha256": f["sha256"]}
                  for f in files]
    return {
        "schema_version": "1.0.0",
        "bundle_id": B.compute_bundle_id(identities),
        "required_source_ids": [B.SOURCE_ID],
        "sources": [{"source_id": B.SOURCE_ID, "licence": "CC BY 4.0 (elected)"}],
        "product": {
            "name": B.PRODUCT_NAME, "version": "v3", "tile": "193",
            "licence": "CC BY 4.0", "licence_elected": "CC BY 4.0",
            "licence_dual": "CC BY 4.0 or ODbL v1.0",
            "attribution": B.ATTRIBUTION,
            "confidence_thresholds_cell_193": {
                "s2_token": "193",
                "confidence_threshold_90pct_precision":
                    B.CELL193_THRESHOLDS["confidence_threshold_90pct_precision"],
            },
            "tiles": [{"tile": "193", "path": files[0]["path"]}],
        },
        "files": files,
    }


def _files():
    return [
        {"source_id": B.SOURCE_ID, "path": f"data/raw/buildings/{B.TILE_FILENAME}",
         "kind": "source", "tile": "193", "size_bytes": len(TILE_BYTES),
         "sha256": _sha(TILE_BYTES), "required": True},
        {"source_id": B.SOURCE_ID, "path": f"data/raw/buildings/{B.THRESHOLDS_FILENAME}",
         "kind": "metadata", "size_bytes": len(META_BYTES),
         "sha256": _sha(META_BYTES), "required": True},
        {"source_id": B.SOURCE_ID, "path": f"data/raw/buildings/{B.TILES_GEOJSON_FILENAME}",
         "kind": "metadata", "size_bytes": len(META_BYTES),
         "sha256": _sha(META_BYTES), "required": True},
        {"source_id": B.SOURCE_ID, "path": f"data/raw/buildings/{B.DOC_FILENAME}",
         "kind": "documentation", "size_bytes": len(META_BYTES),
         "sha256": _sha(META_BYTES), "required": True},
    ]


class VerifyBuildingBundleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "data", "raw", "buildings"))
        self.tile = os.path.join(self.root, "data/raw/buildings", B.TILE_FILENAME)
        with open(self.tile, "wb") as f:
            f.write(TILE_BYTES)
        for name in (B.THRESHOLDS_FILENAME, B.TILES_GEOJSON_FILENAME, B.DOC_FILENAME):
            with open(os.path.join(self.root, "data/raw/buildings", name), "wb") as f:
                f.write(META_BYTES)
        self.manifest = _manifest(_files())
        self.mpath = os.path.join(self.root, "data", "building-source-manifest.json")
        self._write()

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self):
        with open(self.mpath, "w") as f:
            json.dump(self.manifest, f)

    def _verify(self):
        errors, _ = verify_buildings(self.root, self.mpath)
        return errors

    def test_valid_bundle_passes_and_bundle_id_recomputes(self):
        self.assertEqual([], self._verify())
        self.assertEqual(B.compute_bundle_id(B.bundle_file_identities(self.manifest)),
                         self.manifest["bundle_id"])

    def test_missing_file_fails(self):
        os.remove(self.tile)
        self.assertTrue(any("missing" in e for e in self._verify()))

    def test_modified_file_fails(self):
        with open(self.tile, "ab") as f:
            f.write(b"x")
        self.assertTrue(any("mismatch" in e for e in self._verify()))

    def test_unexpected_file_fails(self):
        with open(os.path.join(self.root, "data/raw/buildings/stray.txt"), "wb") as f:
            f.write(b"stray")
        self.assertTrue(any("unexpected" in e for e in self._verify()))

    def test_tampered_bundle_id_fails(self):
        self.manifest["bundle_id"] = "rd-buildings-00000000000000000000000000000000"
        self._write()
        self.assertTrue(any("bundle_id mismatch" in e for e in self._verify()))

    def test_unapproved_licence_fails(self):
        self.manifest["product"]["licence_elected"] = "proprietary"
        self.manifest["product"]["licence"] = "proprietary"
        self.manifest["sources"][0]["licence"] = "proprietary"
        self._write()
        self.assertTrue(any("licence" in e.lower() for e in self._verify()))

    def test_wrong_threshold_fails(self):
        self.manifest["product"]["confidence_thresholds_cell_193"][
            "confidence_threshold_90pct_precision"] = 0.5
        self._write()
        self.assertTrue(any("threshold" in e for e in self._verify()))


class PolicyLogicTest(unittest.TestCase):
    def test_stable_ids(self):
        self.assertEqual("google-ob-v3-193-0", B.stable_google_id(0))
        self.assertEqual("google-ob-v3-193-10699256", B.stable_google_id(10699256))
        self.assertEqual("osm:12345", B.stable_osm_id(12345))

    def test_confidence_policy_boundary(self):
        self.assertTrue(B.meets_confidence(0.755, 0.755))
        self.assertTrue(B.meets_confidence(0.99, 0.755))
        self.assertFalse(B.meets_confidence(0.754, 0.755))
        self.assertFalse(B.meets_confidence(None, 0.755))

    def test_choose_match_prefers_highest_overlap_then_closest_then_ref(self):
        cands = [(0.6, 1.0, 100.0, 0.3, "osm:9"), (0.9, 2.0, 100.0, 0.4, "osm:3"),
                 (0.9, 1.0, 100.0, 0.4, "osm:7"), (0.9, 1.0, 100.0, 0.4, "osm:1")]
        best = B.choose_match(cands)
        self.assertEqual("osm:1", best[4])

    def test_nearby_distinct_buildings_not_merged(self):
        # Neighbouring distinct structures: tiny overlap -> no match even
        # if centroids are a few metres apart.
        self.assertIsNone(B.choose_match([(0.05, 1.0, 100.0, 0.02, "osm:1")]))
        # Moderate overlap but centroid far away -> not the same building.
        self.assertIsNone(B.choose_match([(0.6, 9.0, 100.0, 0.3, "osm:1")]))
        self.assertIsNone(B.choose_match([]))
        self.assertIsNone(B.choose_match([(None, 1.0, 100.0, 0.0, "osm:1")]))

    def test_duplicate_match_rule_calibrated_on_measured_pairs(self):
        # Measured AOI pairs: centroid 1-3 m, overlap_small 0.59-0.96,
        # IoU 0.42-0.70 (one pair below a 0.5 IoU-only threshold).
        self.assertTrue(B.is_duplicate_match(0.83, 1.8, 135.0))
        self.assertTrue(B.is_duplicate_match(0.59, 2.9, 93.0))
        self.assertTrue(B.is_duplicate_match(0.96, 4.4, 100.0))   # strong containment
        self.assertFalse(B.is_duplicate_match(0.63, 5.3, 100.0))  # moderate + far

    def test_subregion_assignment(self):
        anchors = {name: (i * 20000.0, 0.0) for i, name in enumerate(B.ANCHORS)}
        # On the Harare anchor (index 0).
        self.assertEqual("central_harare", B.assign_subregion(0.0, 0.0, anchors))
        # Within 5 km of Norton anchor (index 3 -> 60000).
        self.assertEqual("norton_western_corridor",
                         B.assign_subregion(60000.0 + 4000.0, 0.0, anchors))
        # >10km from every anchor -> rural remainder.
        self.assertEqual("rural_remainder", B.assign_subregion(10000.0, 15000.0, anchors))
        # Nearest anchor wins inside overlapping radius.
        anchors2 = {"Harare": (0.0, 0.0), "Chitungwiza": (6000.0, 0.0)}
        self.assertEqual("chitungwiza", B.assign_subregion(5500.0, 0.0, anchors2))
        self.assertEqual("central_harare", B.assign_subregion(500.0, 0.0, anchors2))

    def test_fetch_same_size_wrong_bytes_not_verified(self):
        good = b"B" * 1000
        pinned = hashlib.sha256(good).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "193_buildings.csv.gz")
            with open(dest, "wb") as f:
                f.write(b"A" * 1000)
            self.assertFalse(existing_file_verified(dest, 1000, pinned))
            with open(dest, "wb") as f:
                f.write(good)
            self.assertTrue(existing_file_verified(dest, 1000, pinned))
            self.assertFalse(existing_file_verified(dest, 999, pinned))


class WorkflowPathsTest(unittest.TestCase):
    def test_predeclared_upload_step_paths_match_bundle(self):
        text = open(os.path.join(ROOT, ".github/workflows/opencode.yml"),
                    encoding="utf-8").read()
        self.assertIn("name: red-dust-building-source-bundle", text)
        self.assertIn("scripts/verify_building_bundle.py --root . "
                      "--manifest data/building-source-manifest.json", text)
        self.assertIn("compression-level: 0", text)
        idx = text.index("Upload building footprint source bundle")
        block = text[idx:idx + 1200]
        for path in ("data/raw/buildings/**", "data/building-source-manifest.json",
                     "data/building_acquisition.json",
                     "docs/BUILDING_SOURCE_BUNDLE.md", "docs/SOURCES.md",
                     "scripts/verify_building_bundle.py"):
            self.assertIn(path, block, path)
        self.assertIn("retention-days: 90", block)
        self.assertIn("if-no-files-found: error", block)

    def test_bundle_outputs_exist_and_manifest_is_under_raw_buildings(self):
        for rel in ("docs/BUILDING_SOURCE_BUNDLE.md", "docs/SOURCES.md",
                    "scripts/verify_building_bundle.py",
                    "data/building-source-manifest.json",
                    "data/building_acquisition.json"):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, rel)), rel)
        man = json.load(open(os.path.join(ROOT, "data/building-source-manifest.json")))
        names = {os.path.basename(f["path"]) for f in man["files"]}
        self.assertEqual(set(B.BUNDLE_FILES), names)
        for f in man["files"]:
            self.assertTrue(f["path"].startswith("data/raw/buildings/"), f)
        recomputed = B.compute_bundle_id(B.bundle_file_identities(man))
        self.assertEqual(recomputed, man["bundle_id"])


try:
    from osgeo import ogr  # noqa: F401
    HAVE_GDAL = True
except Exception:
    HAVE_GDAL = False


@unittest.skipUnless(HAVE_GDAL, "osgeo/GDAL not available")
class GeometryLogicTest(unittest.TestCase):
    def _square(self, x0, y0, size):
        ring = ogr.Geometry(ogr.wkbLinearRing)
        for x, y in [(x0, y0), (x0 + size, y0), (x0 + size, y0 + size),
                     (x0, y0 + size), (x0, y0)]:
            ring.AddPoint(x, y)
        poly = ogr.Geometry(ogr.wkbPolygon); poly.AddGeometry(ring)
        return poly

    def test_iou_values(self):
        from build_buildings_enriched import iou
        a = self._square(0, 0, 10)
        same = self._square(0, 0, 10)
        overlap_half = self._square(5, 0, 10)   # IoU = 50/150 = 1/3
        adjacent = self._square(10, 0, 10)      # touches at edge: IoU 0
        self.assertAlmostEqual(1.0, iou(a, same))
        self.assertAlmostEqual(1 / 3, iou(a, overlap_half), places=6)
        self.assertAlmostEqual(0.0, iou(a, adjacent))
        # Shifted-by-half square: overlap_small=0.5, centroid 5 m > 3 m
        # threshold for 100 m2 -> distinct, not a duplicate match.
        inter = a.Intersection(overlap_half).GetArea()
        self.assertIsNone(B.choose_match(
            [(inter / 100.0, 5.0, 100.0, iou(a, overlap_half), "osm:1")]))
        # Shifted-by-1 m square: overlap_small=0.9 -> same building.
        near = self._square(1, 0, 10)
        inter2 = a.Intersection(near).GetArea()
        self.assertIsNotNone(B.choose_match(
            [(inter2 / 100.0, 1.0, 100.0, iou(a, near), "osm:1")]))

    def test_threshold_cell_lookup(self):
        from build_buildings_enriched import load_threshold_cells, threshold_for
        path = os.path.join(ROOT, "data/raw/buildings", B.THRESHOLDS_FILENAME)
        if not os.path.isfile(path):
            self.skipTest("raw thresholds not restored")
        cells = load_threshold_cells(path, (28.0, 34.0, -20.0, -13.0))
        cell = threshold_for(31.05, -17.83, cells)
        self.assertIsNotNone(cell)
        self.assertEqual("193", str(cell["token"]))
        self.assertAlmostEqual(0.755, cell["thr90"])


@unittest.skipUnless(HAVE_GDAL, "osgeo/GDAL not available")
@unittest.skipUnless(os.path.isfile(os.path.join(ROOT, "data/derived/canonical.gpkg")),
                     "derived canonical.gpkg not built")
@unittest.skipUnless(os.path.isfile(os.path.join(ROOT, "data/derived/building_integration_info.json")),
                     "building integration info not built")
class EnrichedLayersTest(unittest.TestCase):
    GPKG = os.path.join(ROOT, "data/derived/canonical.gpkg")

    @classmethod
    def setUpClass(cls):
        cls.info = json.load(open(os.path.join(
            ROOT, "data/derived/building_integration_info.json")))
        cls.ds = ogr.Open(cls.GPKG)

    @classmethod
    def tearDownClass(cls):
        cls.ds = None

    def _layer(self, name):
        lyr = self.ds.GetLayerByName(name)
        self.assertIsNotNone(lyr, name)
        return lyr

    def test_layers_present_with_info_counts(self):
        for layer in (B.EXTERNAL_LAYER, B.ENRICHED_LAYER, B.EXCLUSIONS_LAYER):
            lyr = self._layer(layer)
            self.assertEqual(self.info["layers"][layer], lyr.GetFeatureCount(), layer)
            self.assertIsNotNone(lyr.GetSpatialRef(), layer)

    def test_osm_layer_preserved_in_enriched(self):
        buildings = self._layer("buildings")
        enriched = self._layer(B.ENRICHED_LAYER)
        brefs = set()
        buildings.ResetReading()
        for f in buildings:
            brefs.add(str(f.GetField("osm_id")))
        orefs = set(); origins = set(); licences = set()
        enriched.ResetReading()
        for f in enriched:
            origins.add(f.GetField("origin"))
            licences.add(f.GetField("source_licence"))
            if f.GetField("origin") == B.ORIGIN_OSM:
                orefs.add(str(f.GetField("source_feature_id")))
        self.assertEqual(brefs, orefs)
        self.assertEqual({B.ORIGIN_OSM, B.ORIGIN_GOOGLE}, origins)
        self.assertIn("ODbL-1.0", licences)
        self.assertIn("CC BY 4.0", licences)

    def test_enriched_feature_ids_unique_and_provenance_present(self):
        enriched = self._layer(B.ENRICHED_LAYER)
        fields = {enriched.GetLayerDefn().GetFieldDefn(i).GetName()
                  for i in range(enriched.GetLayerDefn().GetFieldCount())}
        for required in ("feature_id", "origin", "source_dataset", "source_release",
                         "source_feature_id", "source_refs", "confidence",
                         "source_licence", "source_date", "dedup_status"):
            self.assertIn(required, fields)
        enriched.ResetReading()
        seen = set(); dups = 0
        for f in enriched:
            fid = f.GetField("feature_id")
            if fid in seen:
                dups += 1
            seen.add(fid)
        self.assertEqual(0, dups)

    def test_goromonzi_arcturus_material_improvement(self):
        a3 = self.info["anchor_3km_centroid_counts"]
        for anchor in ("Goromonzi", "Arcturus"):
            self.assertEqual(0, a3["osm"][anchor], anchor)
            self.assertGreater(a3["google_raw"][anchor], 0, anchor)
            self.assertGreater(a3["enriched"][anchor], 0, anchor)

    def test_subregion_partition_sums_to_enriched_total(self):
        total = sum(v["enriched"]["count"] for v in self.info["subregions"].values())
        self.assertEqual(self.info["counts"]["enriched_total"], total)
        osm_total = sum(v["osm"]["count"] for v in self.info["subregions"].values())
        self.assertEqual(self.info["counts"]["osm_buildings_canonical"], osm_total)


try:
    sys.path.insert(0, "/usr/lib/python3/dist-packages")
    from qgis.core import QgsApplication  # noqa: F401
    HAVE_QGIS = True
except Exception:
    HAVE_QGIS = False


_BUILDINGS_QGIS_PROBE = r'''
import json, os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, "/usr/lib/python3/dist-packages")
from qgis.core import QgsApplication, QgsProject
app = QgsApplication([], False); app.initQgis()
proj = QgsProject.instance()
ok = proj.read(os.path.join(os.getcwd(), "qgis/greater_harare.qgs"))
layers = {l.name(): l for l in proj.mapLayers().values()}
out = {"read_ok": bool(ok),
       "invalid": [n for n, l in layers.items() if not l.isValid()],
       "layouts": sorted(l.name() for l in proj.layoutManager().layouts())}
# Project layer names are display titles; find enriched by datasource.
_enriched = next((l for l in proj.mapLayers().values()
                  if "layername=buildings_enriched" in l.source()), None)
if _enriched is not None:
    rend = _enriched.renderer()
    try:
        out["enriched_categories"] = {c.value(): c.label() for c in rend.categories()}
    except Exception as e:
        out["enriched_categories_error"] = str(e)
print("PROBE_JSON=" + json.dumps(out))
app.exitQgis()
'''


@unittest.skipUnless(HAVE_QGIS, "PyQGIS not available")
@unittest.skipUnless(os.path.isfile(os.path.join(ROOT, "data/derived/canonical.gpkg")),
                     "derived canonical.gpkg not built")
class ZQgisBuildingsProjectTest(unittest.TestCase):
    # Subprocess probe (like tests/test_cartography.QgisProjectTest): an
    # in-process QgsApplication/exitQgis deregisters GDAL drivers and breaks
    # later GDAL tests in this process (observed std::bad_alloc on re-init).
    def test_project_enriched_layer_renderer_and_datasources(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            probe_path = os.path.join(tmp, "probe.py")
            with open(probe_path, "w") as f:
                f.write(_BUILDINGS_QGIS_PROBE)
            proc = subprocess.run([sys.executable, probe_path], cwd=ROOT,
                                  capture_output=True, text=True, timeout=600,
                                  env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
        line = next((ln for ln in proc.stdout.splitlines()
                     if ln.startswith("PROBE_JSON=")), "")
        self.assertTrue(line, proc.stdout[-2000:] + proc.stderr[-2000:])
        data = json.loads(line[len("PROBE_JSON="):])
        self.assertTrue(data["read_ok"])
        self.assertEqual([], data["invalid"])
        cats = data.get("enriched_categories") or {}
        self.assertEqual({"osm", "google_open_buildings_v3"}, set(cats))
        self.assertIn("11_goromonzi_detail", data["layouts"])
        self.assertIn("12_arcturus_detail", data["layouts"])


if __name__ == "__main__":
    unittest.main()
