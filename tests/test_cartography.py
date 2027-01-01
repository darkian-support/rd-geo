#!/usr/bin/env python3
"""Ticket 006 cartography tests: renderer completeness, layout geometry,
WorldCover legend/attribution, required exports, eastern-gap honesty, and
( when QGIS + derived data are available) headless project validity.

Runnable with: python3 -m unittest discover -s tests -v
"""
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import cartography as C  # noqa: E402
import landcover as lc  # noqa: E402

EXPECTED_LAYOUTS = [
    "01_regional_overview", "02_central_greater_harare", "03_corridor_map",
    "04_coverage_data_quality", "05_landcover_overview", "06_eastern_corridor",
    "07_norton_western_corridor", "08_chitungwiza_epworth",
    "09_domboshava_northern_corridor", "10_lakes_rural_terrain",
    "11_goromonzi_detail", "12_arcturus_detail",
]
LINK_CLASSES = ["trunk_link", "primary_link", "secondary_link", "tertiary_link"]


class RoadRendererTest(unittest.TestCase):
    def test_all_present_classes_including_links_are_rendered(self):
        for cls in C.PRESENT_HIGHWAY_CLASSES:
            self.assertIn(cls, C.ROAD_STYLES, cls)
            self.assertIn(cls, C.RENDERED_ROAD_CLASSES, cls)
        for cls in LINK_CLASSES + ["steps"]:
            self.assertIn(cls, C.RENDERED_ROAD_CLASSES, cls)

    def test_present_classes_match_measured_pinned_data(self):
        # Measured 2027-01-01 from canonical.gpkg (Ticket 006); Ticket 005 audit agrees.
        self.assertEqual(set(C.PRESENT_HIGHWAY_CLASSES), {
            "trunk", "primary", "secondary", "tertiary", "unclassified",
            "residential", "living_street", "service", "track", "path",
            "footway", "cycleway", "pedestrian", "steps",
            "trunk_link", "primary_link", "secondary_link", "tertiary_link"})
        self.assertNotIn("motorway", C.RENDERED_ROAD_CLASSES)  # 0 in AOI - no phantom legend

    def test_hierarchy_widths_and_casings(self):
        w = {k: v[2] for k, v in C.ROAD_STYLES.items()}
        chain = ["trunk", "primary", "secondary", "tertiary", "unclassified",
                 "residential", "service"]
        widths = [w[c] for c in chain]
        self.assertEqual(widths, sorted(widths, reverse=True), widths)
        for cls in LINK_CLASSES:
            parent = cls[:-5]
            self.assertLess(w[cls], w[parent], cls)
            self.assertGreater(w[cls], 0)
        for cls, (rgb, casing, width, cw, style) in C.ROAD_STYLES.items():
            self.assertEqual(3, len(rgb), cls)
            self.assertTrue(all(0 <= int(v) <= 255 for v in rgb), cls)
            self.assertGreater(width, 0, cls)
            if casing is not None:
                self.assertGreater(cw, width, cls)  # casing frames the centre line

    def test_generator_uses_shared_definitions(self):
        src = open(os.path.join(ROOT, "scripts/make_qgis_maps.py"), encoding="utf-8").read()
        self.assertIn("C.RENDERED_ROAD_CLASSES", src)
        self.assertIn("sym_line_cased", src)
        self.assertNotIn("315, 105", src)  # old legend-over-map position (MAP-001)


class WorldCoverLegendTest(unittest.TestCase):
    def test_present_classes_match_publisher_legend_exactly(self):
        publisher = {c["code"]: c for c in lc.LEGEND}
        self.assertEqual([10, 20, 30, 40, 50, 60, 80, 90], C.WC_CLASSES_PRESENT_IN_AOI)
        # Renderer keeps the full publisher legend (Ticket 003 contract);
        # its names/RGBs must match the publisher table exactly.
        self.assertEqual([c["code"] for c in lc.LEGEND],
                         [c["code"] for c in C.WC_RENDERER_LEGEND])
        for entry in C.WC_RENDERER_LEGEND:
            pub = publisher[entry["code"]]
            self.assertEqual(pub["name"], entry["name"])
            self.assertEqual(pub["rgb"], entry["rgb"])
        for code in C.WC_CLASSES_PRESENT_IN_AOI:
            self.assertIn(code, publisher)

    def test_attribution_and_product_label(self):
        self.assertIn("ESA WorldCover 10 m 2021 v200", C.WC_ATTRIBUTION)
        self.assertIn("CC BY 4.0", C.WC_ATTRIBUTION)
        self.assertIn("2021", C.WC_PRODUCT_LABEL)
        self.assertIn("not current", C.WC_ATTRIBUTION)


class LayoutGeometryTest(unittest.TestCase):
    def test_layout_set_and_required_exports(self):
        self.assertEqual(EXPECTED_LAYOUTS, C.LAYOUT_NAMES)
        self.assertEqual(12, len(set(C.LAYOUT_NAMES)))

    def test_legend_outside_map_frame(self):
        self.assertFalse(C.legend_overlaps_map())
        self.assertGreaterEqual(C.LEGEND_X_MM, C.MAP_X_MM + C.MAP_W_MM)
        self.assertGreater(C.LEGEND_W_MM, 80)

    def test_required_settlements_inside_their_layouts(self):
        req = {
            "01_regional_overview": list(C.SETTLEMENT_ANCHORS_METRIC),
            "02_central_greater_harare": ["Harare"],
            "06_eastern_corridor": ["Ruwa", "Goromonzi", "Arcturus"],
            "07_norton_western_corridor": ["Norton"],
            "08_chitungwiza_epworth": ["Chitungwiza", "Epworth"],
            "09_domboshava_northern_corridor": ["Domboshava"],
            "10_lakes_rural_terrain": ["Norton"],
            "11_goromonzi_detail": ["Goromonzi"],
            "12_arcturus_detail": ["Arcturus"],
        }
        for layout_name, anchors in req.items():
            spec = C.layout_by_name(layout_name)
            for a in anchors:
                x, y = C.SETTLEMENT_ANCHORS_METRIC[a]
                self.assertTrue(C.extent_contains(spec["extent"], x, y),
                                f"{a} outside {layout_name} extent {spec['extent']}")

    def test_every_layout_has_title_scale_and_attribution(self):
        for spec in C.LAYOUTS:
            self.assertTrue(spec["title"].strip(), spec["name"])
            self.assertTrue(spec["subtitle"].strip(), spec["name"])
            self.assertGreater(spec["scale_seg_m"], 0, spec["name"])
            self.assertIn("202", spec["attribution"], spec["name"])  # a data date

    def test_settlement_label_hierarchy_covers_towns(self):
        # Goromonzi/Arcturus are place=town: they must be labelled at every scale.
        self.assertIn("'town'", C.SETTLEMENT_LABEL_SHOW_EXPR)
        self.assertIn("'city'", C.SETTLEMENT_LABEL_SIZE_EXPR)
        self.assertIn("'town'", C.SETTLEMENT_LABEL_SIZE_EXPR)
        self.assertIn("'suburb'", C.SETTLEMENT_LABEL_SIZE_EXPR)


class EasternGapHonestyTest(unittest.TestCase):
    def test_eastern_layout_states_enriched_and_context_not_footprints(self):
        # Ticket 007 supersedes the Ticket 006 gap note: layout 06 now draws
        # the enriched footprint layer, while the rust WorldCover context
        # stays explicitly NOT footprints.
        spec = C.layout_by_name("06_eastern_corridor")
        self.assertIn("eastern_builtup", spec["layers"])
        self.assertIn("buildings_enriched", spec["layers"])
        self.assertNotIn("buildings", spec["layers"])
        note = spec.get("note") or ""
        self.assertIn("Google Open Buildings V3", note)
        self.assertIn("polygon-overlap/centroid", note)
        self.assertIn("NOT footprints", note)
        self.assertIn("WorldCover 2021", note)

    def test_no_layout_draws_both_osm_and_enriched_buildings(self):
        for spec in C.LAYOUTS:
            self.assertFalse("buildings" in spec["layers"] and
                             "buildings_enriched" in spec["layers"], spec["name"])
            if "buildings_enriched" in spec["layers"]:
                self.assertIn("Google Open Buildings", spec["attribution"], spec["name"])
                self.assertIn("CC BY 4.0", spec["attribution"], spec["name"])

    def test_detail_layouts_show_enriched_eastern_settlements(self):
        for name, anchor in (("11_goromonzi_detail", "Goromonzi"),
                             ("12_arcturus_detail", "Arcturus")):
            spec = C.layout_by_name(name)
            self.assertIn("buildings_enriched", spec["layers"], name)
            self.assertIn(anchor, spec["subtitle"], name)
            self.assertIn("zero footprints within 3 km", spec["subtitle"], name)

    def test_no_fabricated_buildings_in_generator_or_context_script(self):
        gen = open(os.path.join(ROOT, "scripts/make_qgis_maps.py"), encoding="utf-8").read()
        self.assertIn("NOT buildings", gen)
        ctx = open(os.path.join(ROOT, "scripts/build_eastern_builtup_context.py"),
                   encoding="utf-8").read()
        self.assertIn("NOT", ctx)
        self.assertIn("building footprints", ctx)

    @unittest.skipUnless(os.path.isfile(os.path.join(ROOT, "data/derived/eastern_builtup_context.json")),
                         "derived eastern context not built")
    def test_derived_eastern_evidence_zero_osm_within_3km(self):
        d = json.load(open(os.path.join(ROOT, "data/derived/eastern_builtup_context.json")))
        for anchor in ("Goromonzi", "Arcturus"):
            self.assertEqual(0, d["anchors"][anchor]["osm_buildings_canonical_geofabrik"]["within_3km"], anchor)
            self.assertEqual(0, d["anchors"][anchor]["osm_buildings_bgs_gpkg"]["within_3km"], anchor)
            self.assertGreater(d["anchors"][anchor]["worldcover_builtup_pixels_within_3km"], 0, anchor)


def _png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


class ExportFilesTest(unittest.TestCase):
    def test_all_canonical_exports_present_nonempty_correct_size(self):
        for name in EXPECTED_LAYOUTS:
            path = os.path.join(ROOT, "qgis/exports", name + ".png")
            self.assertTrue(os.path.isfile(path), path)
            self.assertGreater(os.path.getsize(path), 50000, path)
            self.assertEqual((3307, 2338), _png_size(path), path)


PROBE = r'''
import json, os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, "/usr/lib/python3/dist-packages")
from qgis.core import QgsApplication, QgsProject
app = QgsApplication([], False); app.initQgis()
proj = QgsProject.instance()
ok = proj.read(os.path.join(os.getcwd(), "qgis/greater_harare.qgs"))
out = {"read_ok": bool(ok), "layers": {}, "layouts": []}
qgs_dir = os.path.join(os.getcwd(), "qgis")
for lyr in proj.mapLayers().values():
    src = lyr.source().split("|")[0]
    exists = os.path.exists(src) if os.path.isabs(src) else os.path.exists(os.path.normpath(os.path.join(qgs_dir, src)))
    out["layers"][lyr.name()] = {"valid": bool(lyr.isValid()), "exists": bool(exists)}
roads = [l for l in proj.mapLayers().values() if l.name() == "transport_roads"][0]
rend = roads.renderer()
cats = []
try:
    cats = [c.label() for c in rend.categories()]
except Exception:
    try:
        cats = [c.label() for c in rend.rootRule().children()] if hasattr(rend, "rootRule") else []
    except Exception:
        pass
out["road_categories"] = cats
stl = [l for l in proj.mapLayers().values() if l.name() == "settlements_places"][0]
lab = stl.labeling()
info = {}
try:
    s = lab.settings()
    fmt = s.format() if callable(getattr(s, "format", None)) else s.format
    buf = fmt.buffer()
    info["buffer_enabled"] = bool(buf.enabled())
except Exception as e:
    info["error"] = str(e)
out["settlement_label"] = info
out["layouts"] = sorted(l.name() for l in proj.layoutManager().layouts())
print("PROBE_JSON=" + json.dumps(out))
app.exitQgis()
'''

_qgis_probe_available = True
try:
    sys.path.insert(0, "/usr/lib/python3/dist-packages")
    import qgis.core  # noqa: F401
except Exception:
    _qgis_probe_available = False


@unittest.skipUnless(_qgis_probe_available, "PyQGIS not available")
@unittest.skipUnless(os.path.isfile(os.path.join(ROOT, "data/derived/canonical.gpkg")),
                     "derived data not built")
class QgisProjectTest(unittest.TestCase):
    def test_project_loads_layers_valid_and_roads_categorised(self):
        script = PROBE
        with tempfile.TemporaryDirectory() as tmp:
            probe_path = os.path.join(tmp, "probe.py")
            with open(probe_path, "w") as f:
                f.write(script)
            proc = subprocess.run([sys.executable, probe_path], cwd=ROOT,
                                  capture_output=True, text=True, timeout=600,
                                  env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
        line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("PROBE_JSON=")), "")
        self.assertTrue(line, proc.stdout[-2000:] + proc.stderr[-2000:])
        data = json.loads(line[len("PROBE_JSON="):])
        self.assertTrue(data["read_ok"])
        self.assertGreaterEqual(len(data["layers"]), 15)
        for name, info in data["layers"].items():
            self.assertTrue(info["valid"], f"layer invalid: {name}")
            self.assertTrue(info["exists"], f"datasource unresolved: {name}")
        cats = set(data.get("road_categories") or [])
        for expected in ("Trunk link", "Primary link", "Secondary link", "Tertiary link", "Steps"):
            self.assertIn(expected, cats)
        self.assertTrue(data["settlement_label"].get("buffer_enabled"),
                        data["settlement_label"])
        for name in EXPECTED_LAYOUTS:
            self.assertIn(name, data["layouts"])


if __name__ == "__main__":
    unittest.main()
