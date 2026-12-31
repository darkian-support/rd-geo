#!/usr/bin/env python3
"""Regression tests for GeoPackage CRS metadata (Ticket 002, Part B).

A missing-CRS GeoPackage and a mismatched-layer-CRS GeoPackage must FAIL;
a valid custom-Transverse-Mercator GeoPackage must PASS. Fixtures are
built with stdlib sqlite3 (metadata tables inspected by
scripts/gpkg_crs.py), plus a GDAL-built fixture when osgeo is available.

Runnable with: python3 -m unittest discover -s tests -v
"""
import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from gpkg_crs import inspect_gpkg  # noqa: E402
from metric_crs import METRIC_NAME, METRIC_WKT1  # noqa: E402

UNNAMED_WKT = METRIC_WKT1.replace('PROJCS["%s"' % METRIC_NAME, 'PROJCS["unknown"', 1)
EPSG4326_WKT = ('GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,'
                '298.257223563]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]]')


def _build_gpkg(path, layers):
    """layers: list of dicts {name, contents_srs_id, geom_srs_id}.
    SRS rows are supplied via the module-level SRS_ROWS mapping by srs_id.
    A srs_id absent from SRS_ROWS gets no gpkg_spatial_ref_sys row."""
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE gpkg_spatial_ref_sys (srs_name TEXT, srs_id INTEGER PRIMARY KEY,
            organization TEXT, organization_coordsys_id INTEGER, definition TEXT, description TEXT);
        CREATE TABLE gpkg_contents (table_name TEXT PRIMARY KEY, data_type TEXT,
            identifier TEXT, description TEXT, last_change DATETIME,
            min_x DOUBLE, min_y DOUBLE, max_x DOUBLE, max_y DOUBLE, srs_id INTEGER);
        CREATE TABLE gpkg_geometry_columns (table_name TEXT, column_name TEXT,
            geometry_type_name TEXT, srs_id INTEGER, z TINYINT, m TINYINT);
        INSERT INTO gpkg_spatial_ref_sys VALUES ('Undefined Cartesian SRS',-1,'NONE',-1,'undefined','');
        INSERT INTO gpkg_spatial_ref_sys VALUES ('Undefined geographic SRS',0,'NONE',0,'undefined','');
    """)
    for srs_id, (name, org, org_id, definition) in SRS_ROWS.items():
        con.execute("INSERT INTO gpkg_spatial_ref_sys VALUES (?,?,?,?,?,'')",
                    (name, srs_id, org, org_id, definition))
    for layer in layers:
        con.execute("CREATE TABLE %s (fid INTEGER PRIMARY KEY, geom BLOB)" % layer["name"])
        con.execute("INSERT INTO gpkg_contents (table_name,data_type,srs_id) VALUES (?,'features',?)",
                    (layer["name"], layer["contents_srs_id"]))
        con.execute("INSERT INTO gpkg_geometry_columns VALUES (?,?,?, ?,0,0)",
                    (layer["name"], "geom", "POINT", layer["geom_srs_id"]))
    con.commit(); con.close()


SRS_ROWS = {
    100000: (METRIC_NAME, "NONE", 100000, METRIC_WKT1),
    100001: ("unknown", "NONE", 100001, UNNAMED_WKT),
    4326: ("WGS 84", "EPSG", 4326, EPSG4326_WKT),
}


class GpkgCrsSqliteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "fixture.gpkg")

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid_custom_crs_passes(self):
        _build_gpkg(self.path, [
            {"name": "roads", "contents_srs_id": 100000, "geom_srs_id": 100000},
            {"name": "buildings", "contents_srs_id": 100000, "geom_srs_id": 100000},
        ])
        r = inspect_gpkg(self.path)
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual(METRIC_NAME, r["layers"]["roads"]["crs_label"])

    def test_unnamed_but_valid_definition_passes_with_warning(self):
        # The Ticket-001 defect pattern: definition correct, srs_name "unknown".
        _build_gpkg(self.path, [
            {"name": "roads", "contents_srs_id": 100001, "geom_srs_id": 100001},
        ])
        r = inspect_gpkg(self.path)
        self.assertTrue(r["ok"], r["problems"])
        self.assertTrue(r["warnings"], "expected an 'unknown' name warning")
        self.assertIn("lat_0=-17.85", r["layers"]["roads"]["crs_label"])
        self.assertNotEqual("unknown", r["layers"]["roads"]["crs_label"])

    def test_missing_crs_fails(self):
        _build_gpkg(self.path, [
            {"name": "roads", "contents_srs_id": 0, "geom_srs_id": 0},
        ])
        r = inspect_gpkg(self.path)
        self.assertFalse(r["ok"])
        self.assertTrue(r["layers"]["roads"]["problems"])

    def test_missing_srs_row_fails(self):
        _build_gpkg(self.path, [
            {"name": "roads", "contents_srs_id": 424242, "geom_srs_id": 424242},
        ])
        r = inspect_gpkg(self.path)
        self.assertFalse(r["ok"])

    def test_mismatched_layer_crs_fails(self):
        # One layer legitimately custom TM, the other EPSG:4326: must fail.
        _build_gpkg(self.path, [
            {"name": "roads", "contents_srs_id": 100000, "geom_srs_id": 100000},
            {"name": "places", "contents_srs_id": 4326, "geom_srs_id": 4326},
        ])
        r = inspect_gpkg(self.path)
        self.assertTrue(r["layers"]["roads"]["ok"], r["problems"])
        self.assertFalse(r["layers"]["places"]["ok"])
        self.assertFalse(r["ok"])

    def test_contents_geometry_srs_mismatch_fails(self):
        _build_gpkg(self.path, [
            {"name": "roads", "contents_srs_id": 4326, "geom_srs_id": 100000},
        ])
        r = inspect_gpkg(self.path)
        self.assertFalse(r["ok"])


try:
    from osgeo import ogr, osr  # noqa: F401
    HAVE_OGR = True
except Exception:
    HAVE_OGR = False


@unittest.skipUnless(HAVE_OGR, "osgeo/GDAL not available")
class GpkgCrsGdalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "gdal_fixture.gpkg")

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, layers):
        ogr.UseExceptions()
        drv = ogr.GetDriverByName("GPKG")
        if os.path.exists(self.path):
            os.remove(self.path)
        ds = drv.CreateDataSource(self.path)
        for name, wkt in layers:
            srs = osr.SpatialReference(); srs.ImportFromWkt(wkt)
            lyr = ds.CreateLayer(name, srs, ogr.wkbPoint)
            f = ogr.Feature(lyr.GetLayerDefn())
            g = ogr.Geometry(ogr.wkbPoint); g.AddPoint(-5757.5, 2016.5)
            f.SetGeometry(g); lyr.CreateFeature(f)
        ds = None

    def test_gdal_valid_custom_crs_passes_and_has_name(self):
        self._write([("roads", METRIC_WKT1), ("places", METRIC_WKT1)])
        r = inspect_gpkg(self.path)
        self.assertTrue(r["ok"], r["problems"])
        ds = ogr.Open(self.path)
        self.assertEqual(METRIC_NAME, ds.GetLayerByIndex(0).GetSpatialRef().GetName())
        ds = None

    def test_gdal_mismatched_layer_crs_fails(self):
        self._write([("roads", METRIC_WKT1), ("places", EPSG4326_WKT)])
        r = inspect_gpkg(self.path)
        self.assertFalse(r["ok"])


if __name__ == "__main__":
    unittest.main()
