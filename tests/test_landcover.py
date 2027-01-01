#!/usr/bin/env python3
"""Regression tests for the Ticket 003 land-cover pipeline (synthetic
fixtures only; no full-source download required).

Covered: land-cover bundle manifest verification (valid / missing file /
checksum mismatch / size mismatch / licence, legend, nodata and tile
mismatches), unknown class codes, missing CRS, wrong data type/pixel size,
invalid nodata handling, and incomplete AOI coverage thresholds.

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
import landcover as lc  # noqa: E402

TILE_BYTES = b"esa-worldcover-tile-bytes" * 200
DOC_BYTES = b"pum-pdf-bytes" * 50


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _manifest():
    files = [
        {"source_id": lc.SOURCE_ID, "path": "data/raw/landcover/ESA_WorldCover_10m_2021_v200_S18E030_Map.tif",
         "kind": "source", "tile": "S18E030", "size_bytes": len(TILE_BYTES), "sha256": _sha(TILE_BYTES),
         "required": True},
        {"source_id": lc.SOURCE_ID, "path": "data/raw/landcover/WorldCover_PUM_V2.0.pdf",
         "kind": "metadata", "size_bytes": len(DOC_BYTES), "sha256": _sha(DOC_BYTES), "required": True},
    ]
    return {
        "schema_version": "1.0.0", "bundle_id": "rd-landcover-test",
        "required_source_ids": [lc.SOURCE_ID],
        "sources": [{"source_id": lc.SOURCE_ID, "licence": "CC BY 4.0"}],
        "product": {"name": lc.PRODUCT_NAME, "licence": "CC BY 4.0",
                    "attribution": lc.ATTRIBUTION, "reference_year": 2021,
                    "version": "v200", "nodata": 0, "legend": lc.LEGEND,
                    "tiles": [{"tile": "S18E030",
                               "path": files[0]["path"]}]},
        "files": files,
    }


class VerifyLandcoverBundleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "data", "raw", "landcover"))
        self.tile = os.path.join(self.root, "data/raw/landcover/ESA_WorldCover_10m_2021_v200_S18E030_Map.tif")
        with open(self.tile, "wb") as f:
            f.write(TILE_BYTES)
        with open(os.path.join(self.root, "data/raw/landcover/WorldCover_PUM_V2.0.pdf"), "wb") as f:
            f.write(DOC_BYTES)
        self.manifest = _manifest()
        self.mpath = os.path.join(self.root, "data", "landcover-source-manifest.json")
        self._write()

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self):
        with open(self.mpath, "w") as f:
            json.dump(self.manifest, f)

    def _verify(self):
        errors, _ = verify_landcover(self.root, self.mpath)
        return errors

    def test_valid_bundle_passes(self):
        self.assertEqual([], self._verify())

    def test_missing_file_fails(self):
        os.remove(self.tile)
        self.assertTrue(any("missing" in e for e in self._verify()))

    def test_checksum_mismatch_fails(self):
        with open(self.tile, "ab") as f:
            f.write(b"x")
        self.assertTrue(any("sha256 mismatch" in e for e in self._verify()))

    def test_wrong_size_fails(self):
        self.manifest["files"][0]["size_bytes"] += 1
        self._write()
        self.assertTrue(any("size mismatch" in e for e in self._verify()))

    def test_unapproved_licence_fails(self):
        self.manifest["product"]["licence"] = "all rights reserved"
        self.manifest["sources"][0]["licence"] = "all rights reserved"
        self._write()
        self.assertTrue(any("licence" in e for e in self._verify()))

    def test_wrong_legend_fails(self):
        self.manifest["product"]["legend"] = [{"code": 1, "name": "bogus"}]
        self._write()
        self.assertTrue(any("legend" in e for e in self._verify()))

    def test_invalid_nodata_fails(self):
        self.manifest["product"]["nodata"] = 255
        self._write()
        self.assertTrue(any("nodata" in e for e in self._verify()))

    def test_product_tile_without_file_fails(self):
        self.manifest["product"]["tiles"].append({"tile": "S99E999", "path": "data/raw/landcover/nope.tif"})
        self._write()
        self.assertTrue(any("S99E999" in e for e in self._verify()))


class PureLogicTest(unittest.TestCase):
    def test_unknown_classes(self):
        self.assertEqual([], lc.unknown_classes([0, 10, 40, 100]))
        self.assertEqual([77], lc.unknown_classes([10, 77]))

    def test_complete_coverage_ok(self):
        status, _ = lc.coverage_status(1.0, 1.0)
        self.assertEqual("ok", status)

    def test_partial_footprint_is_error(self):
        status, msgs = lc.coverage_status(0.6, 0.6)
        self.assertEqual("error", status)
        self.assertTrue(any("footprint" in m for m in msgs))

    def test_low_valid_fraction_is_error(self):
        status, _ = lc.coverage_status(1.0, 0.90)
        self.assertEqual("error", status)

    def test_slightly_incomplete_valid_is_warning(self):
        status, _ = lc.coverage_status(1.0, 0.995)
        self.assertEqual("warning", status)


try:
    from osgeo import gdal, ogr, osr  # noqa: F401
    HAVE_GDAL = True
except Exception:
    HAVE_GDAL = False


@unittest.skipUnless(HAVE_GDAL, "osgeo/GDAL not available")
class RasterInspectTest(unittest.TestCase):
    GT = (0.0, 10.0, 0.0, 100.0, 0.0, -10.0)  # 10x10 px @10 m, x 0..100, y 0..100

    def setUp(self):
        from metric_crs import METRIC_WKT1
        gdal.UseExceptions()
        self.tmp = tempfile.TemporaryDirectory()
        self.wkt = METRIC_WKT1

    def tearDown(self):
        self.tmp.cleanup()

    def _write_raster(self, name, fill=10, gdt=gdal.GDT_Byte, nodata=0,
                      wkt="metric", gt=None, patch=None):
        path = os.path.join(self.tmp.name, name)
        ds = gdal.GetDriverByName("GTiff").Create(path, 10, 10, 1, gdt)
        ds.SetGeoTransform(gt or self.GT)
        if wkt == "metric":
            srs = osr.SpatialReference(); srs.ImportFromWkt(self.wkt)
            ds.SetProjection(srs.ExportToWkt())
        elif wkt == "epsg4326":
            srs = osr.SpatialReference(); srs.ImportFromEPSG(4326)
            ds.SetProjection(srs.ExportToWkt())
        band = ds.GetRasterBand(1)
        if nodata is not None:
            band.SetNoDataValue(nodata)
        import numpy as np
        arr = np.full((10, 10), fill, dtype=np.uint8 if gdt == gdal.GDT_Byte else np.int16)
        if patch:
            for (y, x), v in patch.items():
                arr[y, x] = v
        band.WriteArray(arr)
        ds = None
        return path

    def _write_aoi(self, name, xmax, ymax=100.0):
        path = os.path.join(self.tmp.name, name)
        srs = osr.SpatialReference(); srs.ImportFromWkt(self.wkt)
        ds = ogr.GetDriverByName("GPKG").CreateDataSource(path)
        lyr = ds.CreateLayer("aoi_project_v1", srs, ogr.wkbPolygon)
        ring = ogr.Geometry(ogr.wkbLinearRing)
        for x, y in [(0, 0), (xmax, 0), (xmax, ymax), (0, ymax), (0, 0)]:
            ring.AddPoint(x, y)
        poly = ogr.Geometry(ogr.wkbPolygon); poly.AddGeometry(ring)
        f = ogr.Feature(lyr.GetLayerDefn()); f.SetGeometry(poly); lyr.CreateFeature(f)
        ds = None
        return path

    def test_valid_raster_passes(self):
        p = self._write_raster("ok.tif", patch={(0, 0): 40, (1, 1): 0})
        r = lc.inspect_raster(p)
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual([0, 10, 40], r["observed_classes"])

    def test_missing_crs_fails(self):
        p = self._write_raster("nocrs.tif", wkt=None)
        r = lc.inspect_raster(p)
        self.assertFalse(r["ok"])
        self.assertTrue(any("missing CRS" in x for x in r["problems"]))

    def test_wrong_crs_fails(self):
        p = self._write_raster("epsg.tif", wkt="epsg4326")
        r = lc.inspect_raster(p)
        self.assertFalse(r["ok"])

    def test_unknown_class_fails(self):
        p = self._write_raster("bad.tif", patch={(3, 3): 77})
        r = lc.inspect_raster(p)
        self.assertFalse(r["ok"])
        self.assertTrue(any("unknown class" in x for x in r["problems"]))

    def test_missing_nodata_fails(self):
        p = self._write_raster("nond.tif", nodata=None, patch={(0, 0): 0})
        r = lc.inspect_raster(p)
        self.assertFalse(r["ok"])
        self.assertTrue(any("NoData" in x for x in r["problems"]))

    def test_invalid_nodata_value_fails(self):
        p = self._write_raster("badnd.tif", nodata=255)
        r = lc.inspect_raster(p)
        self.assertFalse(r["ok"])
        self.assertTrue(any("invalid nodata" in x for x in r["problems"]))

    def test_wrong_dtype_and_pixel_size_fail(self):
        p = self._write_raster("dt.tif", gdt=gdal.GDT_Int16)
        r = lc.inspect_raster(p)
        self.assertFalse(r["ok"])
        self.assertTrue(any("uint8" in x for x in r["problems"]))
        p2 = self._write_raster("px.tif", gt=(0.0, 30.0, 0.0, 300.0, 0.0, -30.0))
        r2 = lc.inspect_raster(p2)
        self.assertFalse(r2["ok"])
        self.assertTrue(any("pixel size" in x for x in r2["problems"]))

    def test_incomplete_aoi_coverage_fails(self):
        # AOI wider than the raster -> footprint <100% must be an error.
        p = self._write_raster("cov.tif")
        aoi = self._write_aoi("aoi.gpkg", xmax=150.0)
        r = lc.inspect_raster(p, aoi_path=aoi, aoi_layer="aoi_project_v1")
        self.assertFalse(r["ok"], r)
        self.assertTrue(any("footprint" in x for x in r["problems"]))

    def test_nodata_inside_aoi_reduces_valid_fraction(self):
        import numpy as np
        p = self._write_raster("cov2.tif")
        ds = gdal.Open(p, gdal.GA_Update)
        arr = np.zeros((10, 10), dtype=np.uint8); arr[:, :5] = 10
        ds.GetRasterBand(1).WriteArray(arr); ds = None
        aoi = self._write_aoi("aoi2.gpkg", xmax=100.0)
        r = lc.inspect_raster(p, aoi_path=aoi, aoi_layer="aoi_project_v1")
        self.assertFalse(r["ok"])
        self.assertAlmostEqual(0.5, r["valid_fraction"], places=2)
        # AOI restricted to the valid left half passes coverage.
        aoi_ok = self._write_aoi("aoi3.gpkg", xmax=50.0)
        r2 = lc.inspect_raster(p, aoi_path=aoi_ok, aoi_layer="aoi_project_v1")
        self.assertTrue(r2["ok"], r2["problems"])
        self.assertAlmostEqual(1.0, r2["valid_fraction"], places=2)


try:
    sys.path.insert(0, "/usr/lib/python3/dist-packages")
    from qgis.core import QgsApplication, QgsProject  # noqa: F401
    HAVE_QGIS = True
except Exception:
    HAVE_QGIS = False


@unittest.skipUnless(HAVE_QGIS, "PyQGIS not available")
@unittest.skipUnless(os.path.exists(os.path.join(ROOT, "data/derived", lc.OUTPUT_NAME)),
                     "derived land-cover raster not built")
class ZQgisProjectTest(unittest.TestCase):
    # Z-prefix: unittest runs classes alphabetically, and app.exitQgis()
    # deregisters GDAL drivers, which would break the GDAL fixture tests
    # if this ran before them in the same process.
    def test_project_loads_landcover_layer_without_errors(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QgsApplication([], False)
        app.initQgis()
        try:
            proj = QgsProject()
            ok = proj.read(os.path.join(ROOT, "qgis/greater_harare.qgs"))
            self.assertTrue(ok)
            layers = proj.mapLayers()
            self.assertTrue(layers, "project has no layers")
            invalid = [l.name() for l in layers.values() if not l.isValid()]
            self.assertEqual([], invalid, f"invalid/missing layers: {invalid}")
            lc_layers = [l for l in layers.values() if "Land cover" in l.name()]
            self.assertEqual(1, len(lc_layers), [l.name() for l in layers.values()])
            rend = lc_layers[0].renderer()
            self.assertEqual("paletted", rend.type())
            self.assertEqual(11, len(rend.classes()))
            self.assertEqual((0, 0, 0, 0), rend.nodataColor().getRgb())
            names = {l.name() for l in layers.values()}
            for expected in ("transport_roads", "aoi_project_v1"):
                self.assertIn(expected, names)
            # Ticket 007 retitles the OSM buildings layer for provenance
            # ("Buildings - OSM pinned snapshot 2026-12-30 (ODbL)"); the
            # datasource layername is unchanged.
            self.assertTrue(any("OSM pinned snapshot" in n for n in names), names)
        finally:
            proj.clear()
            del proj
            import gc; gc.collect()
            app.exitQgis()


if __name__ == "__main__":
    unittest.main()
