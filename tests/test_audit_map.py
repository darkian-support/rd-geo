"""Unit tests for the pure helpers in scripts/audit_map.py (Ticket 005).

Synthetic fixtures only: no canonical data, no downloads.
"""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = importlib.util.spec_from_file_location(
    "audit_map", os.path.join(ROOT, "scripts", "audit_map.py"))
audit_map = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit_map)


def feat(fid, cls, parts, length_m=1000.0):
    return {"fid": fid, "cls": cls, "length_m": length_m, "name": None, "parts": parts}


class TestSnap(unittest.TestCase):
    def test_snap_1m_grid(self):
        self.assertEqual(audit_map.snap(10.4, -3.6), (10.0, -4.0))
        self.assertEqual(audit_map.snap(10.6, -3.4), (11.0, -3.0))

    def test_snap_coarser_grid(self):
        self.assertEqual(audit_map.snap(13, 7, grid=5.0), (15.0, 5.0))


class TestGraphStats(unittest.TestCase):
    def test_connected_chain_is_one_component(self):
        feats = [feat(1, "trunk", [[(0, 0), (100, 0)]]),
                 feat(2, "trunk", [[(100, 0), (200, 0)]])]
        st = audit_map.graph_stats(feats)
        self.assertEqual(st["n_components"], 1)
        self.assertEqual(st["largest_share_pct"], 100.0)

    def test_disjoint_features_are_two_components(self):
        feats = [feat(1, "trunk", [[(0, 0), (100, 0)]]),
                 feat(2, "trunk", [[(500, 500), (600, 500)]])]
        st = audit_map.graph_stats(feats)
        self.assertEqual(st["n_components"], 2)
        self.assertEqual(st["largest_share_pct"], 50.0)

    def test_t_junction_via_shared_vertex(self):
        feats = [feat(1, "primary", [[(0, 0), (100, 0), (200, 0)]]),
                 feat(2, "primary", [[(100, 0), (100, 100)]])]
        st = audit_map.graph_stats(feats)
        self.assertEqual(st["n_components"], 1)

    def test_multipart_feature_counts_once_per_component(self):
        feats = [feat(1, "trunk", [[(0, 0), (100, 0)], [(100, 0), (200, 0)]])]
        st = audit_map.graph_stats(feats)
        self.assertEqual(st["n_components"], 1)
        self.assertEqual(st["total_length_km"], 1.0)

    def test_snap_tolerance_joins_near_endpoints(self):
        feats = [feat(1, "trunk", [[(0, 0), (100.2, 0)]]),
                 feat(2, "trunk", [[(100.4, 0), (300, 0)]])]
        st = audit_map.graph_stats(feats)  # both snap to x=100 on 1 m grid
        self.assertEqual(st["n_components"], 1)


try:
    from osgeo import ogr  # noqa: F401
    HAS_OGR = True
except Exception:
    HAS_OGR = False


@unittest.skipUnless(HAS_OGR, "osgeo/ogr not available")
class TestPartsOf(unittest.TestCase):
    def test_multilinestring_parts(self):
        g = ogr.CreateGeometryFromWkt("MULTILINESTRING ((0 0, 1 1), (2 2, 3 3, 4 4))")
        parts = list(audit_map.parts_of(g))
        self.assertEqual(len(parts), 2)
        self.assertEqual(parts[1], [(2.0, 2.0), (3.0, 3.0), (4.0, 4.0)])

    def test_empty_geometry_yields_nothing(self):
        g = ogr.CreateGeometryFromWkt("MULTILINESTRING EMPTY")
        self.assertEqual(list(audit_map.parts_of(g)), [])


if __name__ == "__main__":
    unittest.main()
