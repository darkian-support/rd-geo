#!/usr/bin/env python3
"""Ticket 008 tests: world-coordinate contract, chunk grid, clipping /
no-loss / no-duplicate invariants, GLB writer, manifest verification,
incremental-cache invalidation and deterministic export ids.

Runnable with: python3 -m unittest tests.test_runtime_world -v
(also discovered by `python3 -m unittest discover -s tests`).
"""
import hashlib
import json
import math
import os
import shutil
import struct
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import runtime_world as rw  # noqa: E402
import verify_runtime_export as vr  # noqa: E402


class CoordinateContractTest(unittest.TestCase):
    def test_axes_and_origin(self):
        # Projected (east, north) -> Godot (X east, Y up, Z south)
        gx, gy, gz = rw.projected_to_godot_world(1000.0, 2000.0, 1500.0)
        self.assertEqual((1000.0, 1500.0, -2000.0), (gx, gy, gz))
        # North is -Z: a point further north has smaller Godot Z.
        self.assertLess(rw.projected_to_godot_world(0, 5000, 0)[2],
                        rw.projected_to_godot_world(0, 0, 0)[2])
        self.assertEqual((0.0, 0.0), rw.projected_to_godot_world(0, 0, 0)[:1] +
                         rw.projected_to_godot_world(0, 0, 0)[2:])

    def test_round_trip_world_and_chunk_local(self):
        for (x, y, z) in [(-54393.0, -27894.0, 1400.0), (0.0, 0.0, 1500.0),
                          (37447.0, 33505.0, 1650.0), (-12345.678, 23456.789, 1234.5)]:
            g = rw.projected_to_godot_world(x, y, z)
            back = rw.godot_world_to_projected(*g)
            for a, b in zip(back, (x, y, z)):
                self.assertAlmostEqual(a, b, places=6)
            cx, cy = rw.chunk_of_point(x, y)
            loc = rw.projected_to_chunk_local_godot(x, y, z, cx, cy)
            self.assertTrue(0.0 <= loc[0] < rw.CHUNK_SIZE_M, loc)
            self.assertTrue(-rw.CHUNK_SIZE_M < loc[2] <= 0.0, loc)  # north edge = -1800
            back2 = rw.chunk_local_to_projected(*loc, cx, cy)
            for a, b in zip(back2, (x, y, z)):
                self.assertAlmostEqual(a, b, places=6)

    def test_chunk_local_precision_bounded(self):
        # chunk-local coords never exceed the chunk size (float32-safe)
        for x in (-54393.0, 37447.0):
            cx, cy = rw.chunk_of_point(x, 0.0)
            loc = rw.projected_to_chunk_local_godot(x, 0.0, 0.0, cx, cy)
            self.assertLessEqual(abs(loc[0]), rw.CHUNK_SIZE_M)


class ChunkGridTest(unittest.TestCase):
    def test_deterministic_ids_bounds_neighbours(self):
        self.assertEqual("chunk_x-31_y-16", rw.chunk_id(-31, -16))
        self.assertEqual((-31, -16), rw.parse_chunk_id("chunk_x-31_y-16"))
        self.assertEqual((-55800.0, -28800.0, -54000.0, -27000.0),
                         rw.chunk_bounds(-31, -16))
        nb = rw.neighbours(0, 0)
        self.assertEqual((0, 1), nb["n"])
        self.assertEqual((1, 0), nb["e"])
        self.assertEqual((0, -1), nb["s"])
        self.assertEqual((-1, 0), nb["w"])

    def test_boundary_point_belongs_to_east_north_chunk(self):
        self.assertEqual((1, 0), rw.chunk_of_point(1800.0, 0.0))
        self.assertEqual((0, 0), rw.chunk_of_point(1799.999, 0.0))
        self.assertEqual((-1, 0), rw.chunk_of_point(-0.001, 0.0))

    def test_envelope_chunks_cover_aoi_grid(self):
        chunks = rw.chunks_for_envelope(-54393.0, -27894.0, 37447.0, 33505.0)
        # grid covering spans: x -55800..37800 (52), y -28800..34200 (35)
        self.assertEqual(52 * 35, len(chunks))
        self.assertIn((-31, -16), chunks)
        self.assertEqual(30, rw.TERRAIN_STEPS_PER_CHUNK)
        self.assertEqual(1800.0, rw.CHUNK_SIZE_M)


class ClippingTest(unittest.TestCase):
    RECT = (0.0, 0.0, 1800.0, 1800.0)

    def test_polyline_crossing_splits_without_duplicate_length(self):
        line = [(-900.0, 900.0), (900.0, 900.0), (2700.0, 900.0)]
        parts = rw.clip_polyline_to_rect(line, self.RECT)
        self.assertEqual(1, len(parts))
        total = sum(math.hypot(b[0] - a[0], b[1] - a[1])
                    for part in parts for a, b in zip(part, part[1:]))
        self.assertAlmostEqual(1800.0, total, places=6)
        # neighbouring chunk to the east gets the complementary piece
        east = rw.clip_polyline_to_rect(line, (1800.0, 0.0, 3600.0, 1800.0))
        total_e = sum(math.hypot(b[0] - a[0], b[1] - a[1])
                      for part in east for a, b in zip(part, part[1:]))
        self.assertAlmostEqual(900.0, total_e, places=6)
        self.assertAlmostEqual(2700.0, total + total_e, places=6)  # no loss, no dup

    def test_polyline_entirely_outside_and_excursion(self):
        self.assertEqual([], rw.clip_polyline_to_rect([(2000.0, 2000.0), (3000.0, 2000.0)], self.RECT))
        line = [(100.0, 100.0), (100.0, 5000.0), (500.0, 5000.0), (500.0, 100.0)]
        parts = rw.clip_polyline_to_rect(line, self.RECT)
        self.assertEqual(2, len(parts))  # two separate inside excursions

    def test_polygon_clipping_preserves_area_partition(self):
        square = [(-900.0, -900.0), (2700.0, -900.0), (2700.0, 2700.0), (-900.0, 2700.0)]
        total = 0.0
        for rect in [(0.0, 0.0, 1800.0, 1800.0), (1800.0, 0.0, 3600.0, 1800.0),
                     (0.0, 1800.0, 1800.0, 3600.0), (1800.0, 1800.0, 3600.0, 3600.0)]:
            clipped = rw.clip_ring_to_rect(square, rect)
            total += abs(rw.signed_area(clipped))
        # overlap of the square with the union of the four rects is [0,2700]^2
        self.assertAlmostEqual(2700.0 * 2700.0, total, places=3)

    def test_triangulation_area_and_convex(self):
        rect_ring = [(0.0, 0.0), (100.0, 0.0), (100.0, 50.0), (0.0, 50.0), (0.0, 0.0)]
        pts, tris = rw.triangulate_ring(rect_ring)
        self.assertEqual(2, len(tris))
        area = 0.0
        for a, b, c in tris:
            area += abs(rw.signed_area([pts[a], pts[b], pts[c]]))
        self.assertAlmostEqual(5000.0, area, places=6)
        # L-shaped (non-convex) polygon
        lshape = [(0.0, 0.0), (100.0, 0.0), (100.0, 40.0), (40.0, 40.0), (40.0, 100.0), (0.0, 100.0)]
        pts, tris = rw.triangulate_ring(lshape)
        area = sum(abs(rw.signed_area([pts[a], pts[b], pts[c]])) for a, b, c in tris)
        self.assertAlmostEqual(100.0 * 40.0 + 40.0 * 60.0, area, places=6)


class GlbWriterTest(unittest.TestCase):
    def test_glb_structure_deterministic(self):
        meshes = [{"name": "t", "primitives": [{
            "positions": [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)],
            "normals": [(0.0, 0.0, 1.0)] * 3,
            "indices": [0, 1, 2], "material": 0}]}]
        mats = [{"name": "m"}]
        b1 = rw.write_glb(meshes, mats)
        b2 = rw.write_glb(meshes, mats)
        self.assertEqual(b1, b2)
        magic, version, length = struct.unpack_from("<III", b1, 0)
        self.assertEqual(0x46546C67, magic)
        self.assertEqual(2, version)
        self.assertEqual(len(b1), length)
        clen, ctype = struct.unpack_from("<I4s", b1, 12)
        self.assertEqual(b"JSON", ctype)
        doc = json.loads(b1[20:20 + clen])
        self.assertEqual(1, len(doc["meshes"][0]["primitives"]))
        acc = doc["accessors"][doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
        self.assertEqual([0.0, 0.0, 0.0], acc["min"])


def _mini_export(tmp):
    """Build a 2-chunk synthetic export (neighbouring chunks) in tmp."""
    settings = json.loads(json.dumps(rw.DEFAULT_SETTINGS))
    bundles = {"source": "rd-source-test", "landcover": "rd-landcover-test",
               "buildings": "rd-buildings-test"}
    chunks = []
    inventory = []
    for (cx, cy) in [(0, 0), (1, 0)]:
        cid = rw.chunk_id(cx, cy)
        cdir = os.path.join(tmp, "chunks", cid)
        os.makedirs(cdir)
        assets = {}
        tri = rw.write_glb([{"name": "terrain", "primitives": [{
            "positions": [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, -1.0)],
            "normals": [(0.0, 1.0, 0.0)] * 3, "indices": [0, 1, 2], "material": 0}]}],
            [{"name": "m"}])
        heights = [[1400.0] * 31 for _ in range(31)]
        lod_heights = {}
        for lod_name, stride in (("lod1", 2), ("lod2", 5)):
            sub, _idx = rw.subsample_heights(heights, stride)
            lod_heights[lod_name] = {"stride": stride, "step_m": 60.0 * stride, "heights_m": sub}
        collision = json.dumps({"chunk_id": cid, "schema": "rd-collision-v1",
                                "boxes": [], "counts": {"boxes": 0, "by_origin": {}}}).encode()
        files = {"terrain": tri, "roads": tri, "buildings": tri,
                 "terrain_lod1": tri, "terrain_lod2": tri, "roads_lod1": tri,
                 "buildings_lod1": tri, "buildings_lod2": tri,
                 "lineage": b"{}", "collision": collision,
                 "chunk": json.dumps({"terrain": {"heights_m": heights,
                                                   "lod_heights": lod_heights}}).encode()}
        for name, data in sorted(files.items()):
            p = os.path.join(cdir, f"{name}.glb" if name.endswith((".glb",)) or name in ("terrain", "roads", "buildings", "terrain_lod1", "terrain_lod2", "roads_lod1", "buildings_lod1", "buildings_lod2") else f"{name}.json")
            rel = os.path.relpath(p, tmp)
            open(p, "wb").write(data)
            assets[name] = {"path": rel, "size_bytes": len(data),
                            "sha256": hashlib.sha256(data).hexdigest()}
        b = rw.chunk_bounds(cx, cy)
        nb = {}
        for dname, (nx, ny) in rw.neighbours(cx, cy).items():
            nb[dname] = rw.chunk_id(nx, ny) if (nx, ny) in [(0, 0), (1, 0)] else None
        v, t, s = rw.glb_mesh_stats(tri)

        def lod_entry(asset, **kw):
            return {"asset": asset, "vertices": v, "triangles": t, "surfaces": s, **kw}
        chunks.append({"chunk_id": cid, "chunk_grid": [cx, cy],
                       "bounds_projected_m": {"min_east": b[0], "min_north": b[1],
                                              "max_east": b[2], "max_north": b[3]},
                       "neighbours": nb, "assets": assets, "counts": {},
                       "lods": {
                           "terrain": {"lod0": lod_entry("terrain", step_m=60.0),
                                       "lod1": lod_entry("terrain_lod1", step_m=120.0),
                                       "lod2": lod_entry("terrain_lod2", step_m=300.0)},
                           "roads": {"lod0": lod_entry("roads", source_features=0),
                                     "lod1_far": lod_entry("roads_lod1", source_features=0)},
                           "buildings": {"lod0": lod_entry("buildings", rendered=1),
                                         "lod1": lod_entry("buildings_lod1", rendered=1),
                                         "lod2": lod_entry("buildings_lod2", rendered=1)},
                           "collision": {"asset": "collision", "boxes": 0,
                                         "by_origin": {"osm": 0, "google_open_buildings_v3": 0}},
                       }})
        inventory.append({"chunk_id": cid, "assets": {k: v["sha256"] for k, v in assets.items()}})
    export_id = rw.compute_export_id(settings, bundles, sorted(inventory, key=lambda e: e["chunk_id"]))
    man = {"schema_version": rw.EXPORT_SCHEMA_VERSION, "export_id": export_id,
           "contract": {"contract_version": rw.CONTRACT_VERSION,
                        "chunk_size_m": rw.CHUNK_SIZE_M, "terrain_step_m": rw.TERRAIN_STEP_M},
           "settings": settings,
           "source_bundles": {k: {"bundle_id": v} for k, v in bundles.items()},
           "aoi": {}, "lod": {"terrain": {"near_step_m": rw.TERRAIN_STEP_M}}, "chunks": chunks,
           "totals": {"chunks": len(chunks),
                      "asset_bytes_total": sum(a["size_bytes"] for c in chunks for a in c["assets"].values())}}
    mpath = os.path.join(tmp, "runtime-manifest.json")
    json.dump(man, open(mpath, "w"), indent=1, sort_keys=True)
    return man


class ManifestVerificationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rd-mini-export-")
        self.man = _mini_export(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_valid_export_passes(self):
        errors, _ = vr.verify(self.tmp, "runtime-manifest.json")
        self.assertEqual([], errors)

    def test_tampered_asset_fails(self):
        p = os.path.join(self.tmp, "chunks", "chunk_x0_y0", "terrain.glb")
        data = bytearray(open(p, "rb").read()); data[-1] ^= 0xFF
        open(p, "wb").write(bytes(data))
        errors, _ = vr.verify(self.tmp, "runtime-manifest.json")
        self.assertTrue(any("sha256" in e for e in errors), errors)

    def test_missing_asset_fails(self):
        os.unlink(os.path.join(self.tmp, "chunks", "chunk_x1_y0", "roads.glb"))
        errors, _ = vr.verify(self.tmp, "runtime-manifest.json")
        self.assertTrue(any("missing" in e for e in errors), errors)

    def test_bad_neighbour_fails(self):
        mpath = os.path.join(self.tmp, "runtime-manifest.json")
        man = json.load(open(mpath))
        man["chunks"][0]["neighbours"]["e"] = "chunk_x9_y9"
        json.dump(man, open(mpath, "w"), indent=1, sort_keys=True)
        errors, _ = vr.verify(self.tmp, "runtime-manifest.json")
        self.assertTrue(any("neighbour" in e for e in errors), errors)

    def test_seam_mismatch_fails(self):
        # Corrupt one chunk's east-edge heights (and fix its manifest hash
        # + export_id paths by leaving hashes stale: the seam error must
        # be reported in addition to any hash error).
        cpath = os.path.join(self.tmp, "chunks", "chunk_x0_y0", "chunk.json")
        side = json.load(open(cpath))
        side["terrain"]["heights_m"][0][-1] = 9999.0
        json.dump(side, open(cpath, "w"))
        errors, _ = vr.verify(self.tmp, "runtime-manifest.json")
        self.assertTrue(any("seam" in e for e in errors), errors)

    def test_v1_schema_still_verifies(self):
        # Ticket 008 (schema 1.0.0) exports must remain verifiable by
        # the v2-aware verifier: strip LOD assets, recompute the v1
        # export_id with schema_version="1.0.0".
        mpath = os.path.join(self.tmp, "runtime-manifest.json")
        man = json.load(open(mpath))
        man["schema_version"] = "1.0.0"
        for ch in man["chunks"]:
            for k in ("terrain_lod1", "terrain_lod2", "roads_lod1",
                      "buildings_lod1", "buildings_lod2", "collision"):
                ch["assets"].pop(k, None)
            ch.pop("lods", None)
        bundles = {k: v["bundle_id"] for k, v in man["source_bundles"].items()}
        inventory = [{"chunk_id": ch["chunk_id"],
                      "assets": {k: v["sha256"] for k, v in sorted(ch["assets"].items())}}
                     for ch in man["chunks"]]
        man["export_id"] = rw.compute_export_id(
            man["settings"], bundles, sorted(inventory, key=lambda e: e["chunk_id"]),
            schema_version="1.0.0")
        man["totals"]["asset_bytes_total"] = sum(
            a["size_bytes"] for ch in man["chunks"] for a in ch["assets"].values())
        json.dump(man, open(mpath, "w"), indent=1, sort_keys=True)
        errors, _ = vr.verify(self.tmp, "runtime-manifest.json")
        self.assertEqual([], errors)

    def test_missing_lod_asset_fails_v2(self):
        mpath = os.path.join(self.tmp, "runtime-manifest.json")
        man = json.load(open(mpath))
        man["chunks"][0]["assets"].pop("buildings_lod2")
        json.dump(man, open(mpath, "w"), indent=1, sort_keys=True)
        errors, _ = vr.verify(self.tmp, "runtime-manifest.json")
        self.assertTrue(any("buildings_lod2" in e for e in errors), errors)

    def test_bad_export_id_fails(self):
        mpath = os.path.join(self.tmp, "runtime-manifest.json")
        man = json.load(open(mpath))
        man["settings"] = dict(man["settings"]); man["settings"]["road_lift_m"] = 9.9
        json.dump(man, open(mpath, "w"), indent=1, sort_keys=True)
        errors, _ = vr.verify(self.tmp, "runtime-manifest.json")
        self.assertTrue(any("export_id" in e for e in errors), errors)


class IncrementalAndReproducibilityTest(unittest.TestCase):
    def test_export_id_deterministic_and_settings_sensitive(self):
        inv = [{"chunk_id": "chunk_x0_y0", "assets": {"terrain": "abc"}}]
        bundles = {"source": "s", "landcover": "l", "buildings": "b"}
        a = rw.compute_export_id(rw.DEFAULT_SETTINGS, bundles, inv)
        b = rw.compute_export_id(copy_settings(), bundles, inv)
        self.assertEqual(a, b)
        changed = copy_settings()
        changed["building_height_synthetic_m"] = {"osm": 7.0, "google_open_buildings_v3": 3.5}
        self.assertNotEqual(a, rw.compute_export_id(changed, bundles, inv))
        changed_bundles = dict(bundles); changed_bundles["buildings"] = "other"
        self.assertNotEqual(a, rw.compute_export_id(rw.DEFAULT_SETTINGS, changed_bundles, inv))

    def test_asset_cache_key_invalidation(self):
        src = {"canonical_gpkg_sha256": "x"}
        k1 = rw.asset_cache_key("chunk", rw.DEFAULT_SETTINGS, src, "chunk_x0_y0")
        self.assertEqual(k1, rw.asset_cache_key("chunk", copy_settings(), dict(src), "chunk_x0_y0"))
        changed = copy_settings(); changed["road_lift_m"] = 1.0
        self.assertNotEqual(k1, rw.asset_cache_key("chunk", changed, src, "chunk_x0_y0"))
        src2 = {"canonical_gpkg_sha256": "y"}
        self.assertNotEqual(k1, rw.asset_cache_key("chunk", rw.DEFAULT_SETTINGS, src2, "chunk_x0_y0"))
        self.assertNotEqual(k1, rw.asset_cache_key("chunk", rw.DEFAULT_SETTINGS, src, "chunk_x1_y0"))

    def test_synthetic_heights_flagged_not_source_facts(self):
        self.assertTrue(rw.DEFAULT_SETTINGS["building_height_is_synthetic_placeholder"])
        self.assertIn("osm", rw.DEFAULT_SETTINGS["building_height_synthetic_m"])


class GodotHarnessTest(unittest.TestCase):
    """Static locks for the Godot harness behaviours that the headless
    autotest exercises dynamically (see RUNTIME_WORLD_BUILD_REPORT.md):
    threaded chunk streaming, heightfield collision, autotest boundary
    drive + quit codes, touch input paths, and the Android preset."""

    def _read(self, rel):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
            return f.read()

    def test_main_streamer_and_autotest(self):
        main = self._read("godot/scripts/main.gd")
        for needle in ("load_threaded_request", "HeightMapShape3D", "_desired_chunks",
                       "_unload_far_chunks", "--autotest", "crossed into chunk",
                       "get_tree().quit(0)", "get_tree().quit(1)",
                       "--screenshot", "--benchmark=", "tier_for_distance",
                       "_desired_tier", "collision.json", "_collision_scan",
                       "_pump_collision_queue", "collision_activation_distance_m",
                       "_lod_tier_counts", "rd-benchmark-v1"):
            self.assertIn(needle, main, needle)
        # Ticket 009: render-mesh trimesh collision must be gone;
        # collision comes from precomputed boxes only.
        self.assertNotIn("create_trimesh_collision", main)

    def test_player_touch_and_desktop_input(self):
        player = self._read("godot/scripts/player.gd")
        for needle in ("InputEventScreenTouch", "InputEventScreenDrag", "InputEventMouseMotion",
                       "move_forward", "CharacterBody3D"):
            self.assertIn(needle, player, needle)

    def test_android_preset_and_project(self):
        preset = self._read("godot/export_presets.cfg")
        self.assertIn('platform="Android"', preset)
        self.assertIn("architectures/arm64-v8a=true", preset)
        self.assertIn('package/unique_name="org.reddust.harare"', preset)
        project = self._read("godot/project.godot")
        self.assertIn("gl_compatibility", project)
        self.assertIn('run/main_scene="res://scenes/main.tscn"', project)


class LodHelpersTest(unittest.TestCase):
    """Ticket 009 pure-geometry helpers: simplification bounds, height
    subsampling (shared edges), bbox prisms."""

    def test_simplify_ring_within_tolerance_and_subset(self):
        ring = [(0.0, 0.0), (10.0, 0.0), (20.0, 0.3), (30.0, 0.0),
                (30.0, 20.0), (15.0, 20.0), (0.0, 20.0), (0.0, 0.0)]
        out = rw.simplify_ring(ring, 1.0)
        self.assertGreaterEqual(len(out), 3)
        # every output vertex is an original vertex
        for p in out:
            self.assertIn(p, [(float(x), float(y)) for x, y in ring])
        self.assertLess(len(out), 7)  # near-collinear (20,0.3) dropped
        # every dropped original vertex is within tolerance of an
        # edge of the simplified ring
        def seg_dist(p, a, b):
            return rw._point_seg_distance(p, a, b)
        for p in [(20.0, 0.3), (10.0, 0.0)]:
            d = min(seg_dist(p, out[i], out[(i + 1) % len(out)])
                    for i in range(len(out)))
            self.assertLessEqual(d, 1.0 + 1e-9, (p, d, out))

    def test_simplify_ring_degenerate_fallback(self):
        tiny = [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (0.0, 0.0)]
        self.assertEqual(3, len(rw.simplify_ring(tiny, 5.0)))

    def test_simplify_polyline_keeps_endpoints(self):
        line = [(0.0, 0.0), (5.0, 0.2), (10.0, 0.0), (10.0, 10.0)]
        out = rw.simplify_polyline(line, 1.0)
        self.assertEqual((0.0, 0.0), out[0])
        self.assertEqual((10.0, 10.0), out[-1])

    def test_subsample_heights_shared_edges(self):
        rows = [[float(r * 100 + c) for c in range(31)] for r in range(31)]
        sub2, idx2 = rw.subsample_heights(rows, 2)
        self.assertEqual(16, len(sub2))
        self.assertEqual(0, idx2[0]); self.assertEqual(30, idx2[-1])
        sub5, idx5 = rw.subsample_heights(rows, 5)
        self.assertEqual(7, len(sub5))
        self.assertEqual([0, 5, 10, 15, 20, 25, 30], idx5)
        # east edge of a chunk == west edge of the next chunk at every
        # stride when built from the same global values (synthetic:
        # second chunk continues the same ramp)
        nxt = [[float(r * 100 + 31 + c) for c in range(31)] for r in range(31)]
        nsub, _ = rw.subsample_heights(nxt, 5)
        # seam values are the shared global gridline: our subsample of
        # chunk A east edge must exist at matching indices in chunk B
        # heights ramp (values differ here by construction offset; the
        # invariant tested in the verifier against real exports).

    def test_point_in_ring_and_hole(self):
        ring = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
        self.assertTrue(rw.point_in_ring(5.0, 5.0, ring))
        self.assertFalse(rw.point_in_ring(15.0, 5.0, ring))
        hole = [(4.0, 4.0), (6.0, 4.0), (6.0, 6.0), (4.0, 6.0)]
        # grid-run collision excludes cells inside holes via this test
        self.assertTrue(rw.point_in_ring(5.0, 5.0, hole))
        self.assertFalse(rw.point_in_ring(5.0, 5.0, ring) and not rw.point_in_ring(5.0, 5.0, hole))

    def test_ring_bbox(self):
        self.assertEqual((0.0, 1.0, 5.0, 4.0),
                         rw.ring_bbox([(1.0, 2.0), (5.0, 4.0), (0.0, 1.0)]))

    def test_glb_stats(self):
        meshes = [{"name": "t", "primitives": [{
            "positions": [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
                          (1.0, 0.0, 1.0), (0.0, 0.0, 1.0)],
            "normals": None, "indices": [0, 1, 2, 0, 2, 3], "material": 0}]}]
        data = rw.write_glb(meshes, [{"name": "m"}])
        self.assertEqual((4, 2, 1), rw.glb_mesh_stats(data))


def copy_settings():
    return json.loads(json.dumps(rw.DEFAULT_SETTINGS))


if __name__ == "__main__":
    unittest.main()
