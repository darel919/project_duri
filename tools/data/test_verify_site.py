import json
import math
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import verify_site
from build_block1_route_footprints import geojson_signed_area, normalized_polygons, point_in_polygon, to_local_ring
from geo_to_local import M_PER_DEG_LAT, M_PER_DEG_LON, ORIGIN_LAT, ORIGIN_LON, convert_points, wgs84_to_local_xz
from site_baseline import long_edge_yaw
from site_glb import check_locked_court, read_glb, scene_road_triangles
from site_residuals import residual_report
from site_surface_parity import compare_surfaces, round_f32, round_triangle_f32, triangle_probes
from verify_site import SITE_ASSET_PATH, check_glb, verify_candidate, verify_chunks, verify_ledger

from road_boundaries import exterior_segments


SITE_HASH = "3d" * 32


def road_glb(site_hash: str = SITE_HASH) -> bytes:
    vertex_bytes = struct.pack("<9f", 0, 0, 0, 0, 0, 3, 4, 0, 0)
    document = {
        "asset": {"version": "2.0"},
        "extras": {"site_hash": site_hash},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [
            {"translation": [10, 0, -5], "children": [1]},
            {"name": "site_candidate_roads", "mesh": 0},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "buffers": [{"byteLength": len(vertex_bytes)}],
        "bufferViews": [{"buffer": 0, "byteLength": len(vertex_bytes)}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}],
    }
    encoded = json.dumps(document).encode()
    encoded += b" " * (-len(encoded) % 4)
    return (struct.pack("<4sIII4s", b"glTF", 2, 28 + len(encoded) + len(vertex_bytes), len(encoded), b"JSON")
            + encoded + struct.pack("<I4s", len(vertex_bytes), b"BIN\0") + vertex_bytes)


def court_glb(court_offset_x: float = 0.0, marking_yaw_degrees: float = 0.0) -> bytes:
    bounds = {
        "basketball_court": (110.2, 144.2, -68.8, -46.8),
        "court_markings": (113.15, 141.25, -65.5, -50.1),
    }
    binary_parts = []
    views = []
    accessors = []
    nodes = []
    meshes = []
    for index, (name, (min_x, max_x, min_z, max_z)) in enumerate(bounds.items()):
        vertices = ((min_x, 0, min_z), (max_x, 0, min_z), (min_x, 0, max_z), (max_x, 0, max_z))
        encoded_vertices = struct.pack("<12f", *(value for vertex in vertices for value in vertex))
        byte_offset = sum(len(part) for part in binary_parts)
        binary_parts.append(encoded_vertices)
        views.append({"buffer": 0, "byteOffset": byte_offset, "byteLength": len(encoded_vertices)})
        accessors.append({"bufferView": index, "componentType": 5126, "count": 4, "type": "VEC3"})
        nodes.append({"name": name, "mesh": index})
        meshes.append({"primitives": [{"attributes": {"POSITION": index}}]})
    nodes[0]["translation"] = [court_offset_x, 0, 0]
    half_yaw = math.radians(marking_yaw_degrees) / 2
    nodes[1]["rotation"] = [0, math.sin(half_yaw), 0, math.cos(half_yaw)]
    binary = b"".join(binary_parts)
    document = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0, 1]}],
        "nodes": nodes,
        "meshes": meshes,
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": views,
        "accessors": accessors,
    }
    encoded = json.dumps(document).encode()
    encoded += b" " * (-len(encoded) % 4)
    total_length = 12 + 8 + len(encoded) + 8 + len(binary)
    return (
        struct.pack("<4sII", b"glTF", 2, total_length)
        + struct.pack("<I4s", len(encoded), b"JSON")
        + encoded
        + struct.pack("<I4s", len(binary), b"BIN\0")
        + binary
    )


def unsigned_leb128(value: int) -> bytes:
    output = bytearray()
    while value >= 0x80:
        output.append((value & 0x7F) | 0x80)
        value >>= 7
    output.append(value)
    return bytes(output)


def wasm_section(identifier: int, payload: bytes) -> bytes:
    return bytes((identifier,)) + unsigned_leb128(len(payload)) + payload


def wasm_name(value: str) -> bytes:
    encoded = value.encode("utf-8")
    return unsigned_leb128(len(encoded)) + encoded


def candidate_wasm(site_hash: str) -> bytes:
    type_payload = b"\x03\x60\x00\x01\x7f\x60\x01\x7f\x00\x60\x03\x7d\x7d\x7d\x01\x7f"
    function_payload = b"\x03\x00\x01\x02"
    memory_payload = b"\x01\x00\x01"
    exports = (
        b"\x04"
        + wasm_name("memory") + b"\x02\x00"
        + wasm_name("site_hash_ptr") + b"\x00\x00"
        + wasm_name("set_candidate_site") + b"\x00\x01"
        + wasm_name("candidate_site_contains") + b"\x00\x02"
    )
    bodies = (b"\x00\x41\x00\x0b", b"\x00\x0b", b"\x00\x41\x01\x0b")
    code_payload = b"\x03" + b"".join(unsigned_leb128(len(body)) + body for body in bodies)
    encoded_hash = site_hash.encode("ascii")
    data_payload = b"\x01\x00\x41\x00\x0b" + unsigned_leb128(len(encoded_hash)) + encoded_hash
    return (
        b"\x00asm\x01\x00\x00\x00"
        + wasm_section(1, type_payload)
        + wasm_section(3, function_payload)
        + wasm_section(5, memory_payload)
        + wasm_section(7, exports)
        + wasm_section(10, code_payload)
        + wasm_section(11, data_payload)
    )


class VerifySiteTest(unittest.TestCase):
    def test_origin_cardinals_and_local_round_trip(self):
        self.assertEqual(wgs84_to_local_xz(ORIGIN_LAT, ORIGIN_LON), (0.0, -0.0))
        self.assertAlmostEqual(wgs84_to_local_xz(ORIGIN_LAT, ORIGIN_LON + 100 / M_PER_DEG_LON)[0], 100.0)
        self.assertAlmostEqual(wgs84_to_local_xz(ORIGIN_LAT + 100 / M_PER_DEG_LAT, ORIGIN_LON)[1], -100.0)
        x, z = wgs84_to_local_xz(1.252, 101.205)
        latitude = ORIGIN_LAT - z / M_PER_DEG_LAT
        longitude = ORIGIN_LON + x / M_PER_DEG_LON
        self.assertAlmostEqual(latitude, 1.252)
        self.assertAlmostEqual(longitude, 101.205)

    def test_swapped_longitude_and_latitude_fixture_is_rejected(self):
        latitude, longitude = 1.252, 101.205
        with self.assertRaisesRegex(ValueError, "latitude must be between"):
            convert_points([("swapped", [latitude, longitude])], 0.0)

    def test_undirected_court_yaw_handles_ninety_degrees_and_reversed_winding(self):
        ring = [(0.0, 0.0), (0.0, 2.0), (4.0, 2.0), (4.0, 0.0)]
        self.assertAlmostEqual(long_edge_yaw(ring), 0.0)
        self.assertAlmostEqual(long_edge_yaw(list(reversed(ring))), 0.0)
        vertical = [(0.0, 0.0), (2.0, 0.0), (2.0, 4.0), (0.0, 4.0)]
        self.assertAlmostEqual(long_edge_yaw(vertical), 90.0)

    def test_polygon_normalization_preserves_winding_and_holes(self):
        outer = [[101.0, 1.0], [101.0, 2.0], [102.0, 2.0], [102.0, 1.0], [101.0, 1.0]]
        hole = [[101.25, 1.25], [101.75, 1.25], [101.75, 1.75], [101.25, 1.75], [101.25, 1.25]]
        normalized = normalized_polygons([[outer, hole]])[0]
        local = [to_local_ring(ring) for ring in normalized]

        self.assertGreater(geojson_signed_area(normalized[0]), 0.0)
        self.assertLess(geojson_signed_area(normalized[1]), 0.0)
        self.assertTrue(point_in_polygon(list(wgs84_to_local_xz(1.1, 101.1)), local))
        self.assertFalse(point_in_polygon(list(wgs84_to_local_xz(1.5, 101.5)), local))
        self.assertFalse(point_in_polygon(list(wgs84_to_local_xz(1.5, 102.1)), local))

    def test_one_meter_court_anchor_mutation_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "block1.glb"
            path.write_bytes(court_glb(court_offset_x=1.0))

            with self.assertRaisesRegex(ValueError, "basketball_court differs"):
                check_locked_court(*read_glb(path))

    def test_rotated_court_markings_fail_locked_frame_check(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "block1.glb"
            path.write_bytes(court_glb(marking_yaw_degrees=90.0))

            with self.assertRaisesRegex(ValueError, "court_markings differs"):
                check_locked_court(*read_glb(path))

    def test_transformed_road_surface_matches_shared_geometry(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "road.glb"
            path.write_bytes(road_glb())
            doc, binary = read_glb(path)
            exported = list(scene_road_triangles(doc, binary, {"site_candidate_roads"}))
            compiled = [{"id": "fixture", "triangles": [((10, -5), (14, -5), (10, -2))]}]
            result = compare_surfaces(compiled, exported)

        self.assertGreater(result["samples"], 0)
        self.assertEqual(result["mismatches"], 0)

        compiled[0]["triangles"].append(((14, -5), (14, -2), (10, -2)))
        self.assertEqual(exterior_segments(compiled), [
            (10, -5, 10, -2),
            (10, -5, 14, -5),
            (10, -2, 14, -2),
            (14, -5, 14, -2),
        ])

    def test_shared_triangle_edge_is_not_a_surface_gap_or_outer_boundary(self):
        triangles = [((10, -5), (14, -5), (10, -2)), ((14, -5), (14, -2), (10, -2))]
        compiled = [{"id": "fixture", "triangles": triangles}]

        result = compare_surfaces(compiled, triangles)
        boundaries = exterior_segments(compiled)

        self.assertEqual(result["mismatches"], 0)
        self.assertEqual(len(boundaries), 4)
        self.assertNotIn((10, -5, 14, -2), boundaries)
        self.assertNotIn((14, -2, 10, -5), boundaries)

    def test_surface_wasm_probes_use_f32_abi_coordinates(self):
        triangle = ((10.0, -5.0), (14.0, -5.0), (10.0, -2.0))
        compiled = [{"id": "fixture", "triangles": [triangle]}]
        raw_probe = next(triangle_probes(triangle))
        probes = []

        compare_surfaces(compiled, [triangle], probes)

        self.assertNotEqual(raw_probe[1], round_f32(raw_probe[1]))
        self.assertEqual(probes[0][:2], [round_f32(raw_probe[0]), round_f32(raw_probe[1])])
        self.assertTrue(all(value == round_f32(value) for probe in probes for value in probe[:2]))

    def test_surface_comparison_quantizes_plan_vertices_to_f32(self):
        triangle = ((148.41246, -73.0044632), (150.88008, -72.6034164), (148.4174652, -73.0341263))
        rendered = round_triangle_f32(triangle)
        compiled = [{"id": "render-plan", "triangles": [triangle]}]

        result = compare_surfaces(compiled, [rendered], expected_vertices_f32=True)

        self.assertNotEqual(triangle, rendered)
        self.assertEqual(result["mismatches"], 0)

    def test_removed_road_segment_fails_surface_parity(self):
        compiled = [{"id": "fixture", "triangles": [
            ((10, -5), (14, -5), (10, -2)),
            ((14, -5), (14, -2), (10, -2)),
        ]}]
        rendered = [compiled[0]["triangles"][0]]

        result = compare_surfaces(compiled, rendered)

        self.assertGreater(result["mismatches"], 0)

    def test_feature_ledger_requires_source_status_and_reason(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            ledger = {
                "site_hash": SITE_HASH,
                "features": [{"id": "feature", "source": "OSM", "status": "visible", "reason": "rendered"}],
                "width_mismatches": [],
                "omissions": [],
            }
            path.write_text(json.dumps(ledger), encoding="utf-8")
            result = verify_ledger(path, SITE_HASH)
            self.assertEqual(result["dispositions"]["visible"], 1)

            ledger["features"][0]["reason"] = ""
            path.write_text(json.dumps(ledger), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "no disposition reason"):
                verify_ledger(path, SITE_HASH)

    def test_candidate_wasm_site_hash_mismatch_fails(self):
        bun = shutil.which("bun")
        if bun is None:
            self.skipTest("Bun is required to run the bundle verifier")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate.wasm"
            path.write_bytes(candidate_wasm(SITE_HASH))
            script = Path(verify_site.__file__).with_name("verify_site_bundle.ts")
            valid = subprocess.run(
                [bun, str(script), str(path), SITE_HASH],
                input="[]",
                capture_output=True,
                text=True,
                check=False,
            )
            checked = subprocess.run(
                [bun, str(script), str(path), "a" * 64],
                input="[]",
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertEqual(json.loads(valid.stdout)["mismatchCount"], 0)
        self.assertNotEqual(checked.returncode, 0)
        self.assertIn("WASM site hash mismatch", checked.stderr)

    def test_candidate_wasm_reports_mismatch_counts_by_radius(self):
        bun = shutil.which("bun")
        if bun is None:
            self.skipTest("Bun is required to run the bundle verifier")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate.wasm"
            path.write_bytes(candidate_wasm(SITE_HASH))
            radius = round_f32(0.38)
            probes = [[0, 0, 0, False], [1, 0, radius, False], [2, 0, radius, False], [3, 0, radius, True]]
            script = Path(verify_site.__file__).with_name("verify_site_bundle.ts")
            checked = subprocess.run(
                [bun, str(script), str(path), SITE_HASH],
                input=json.dumps(probes),
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(checked.returncode, 0, checked.stderr)
        result = json.loads(checked.stdout)
        self.assertEqual(result["mismatchCount"], 3)
        self.assertEqual(result["mismatchCountByRadius"], {"0": 1, str(radius): 2})

    def test_compressed_bundle_assets_match_raw_and_corruption_fails(self):
        bun = shutil.which("bun")
        if bun is None:
            self.skipTest("Bun is required to run the bundle verifier")
        with tempfile.TemporaryDirectory() as directory:
            wasm_path = Path(directory) / "candidate.wasm"
            chunk_path = Path(directory) / "district.glb"
            wasm_path.write_bytes(candidate_wasm(SITE_HASH))
            chunk_path.write_bytes(b"district fixture bytes")
            encoder = (
                "import { readFileSync, writeFileSync } from 'node:fs'; "
                "import { brotliCompressSync, gzipSync } from 'node:zlib'; "
                f"const paths = {json.dumps([str(wasm_path), str(chunk_path)])}; "
                "for (const path of paths) { const raw = readFileSync(path); "
                "writeFileSync(`${path}.br`, brotliCompressSync(raw)); "
                "writeFileSync(`${path}.gz`, gzipSync(raw)); }"
            )
            encoded = subprocess.run([bun, "-e", encoder], capture_output=True, text=True, check=False)
            self.assertEqual(encoded.returncode, 0, encoded.stderr)
            script = Path(verify_site.__file__).with_name("verify_site_bundle.ts")
            arguments = [bun, str(script), str(wasm_path), SITE_HASH, str(wasm_path), str(chunk_path)]
            verified = subprocess.run(arguments, input="[]", capture_output=True, text=True, check=False)
            self.assertEqual(verified.returncode, 0, verified.stderr)

            corruptor = (
                "import { writeFileSync } from 'node:fs'; "
                "import { gzipSync } from 'node:zlib'; "
                f"writeFileSync({json.dumps(str(chunk_path) + '.gz')}, gzipSync(Buffer.from('corrupt')));"
            )
            corrupted = subprocess.run([bun, "-e", corruptor], capture_output=True, text=True, check=False)
            self.assertEqual(corrupted.returncode, 0, corrupted.stderr)
            rejected = subprocess.run(arguments, input="[]", capture_output=True, text=True, check=False)

        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("Decoded bytes differ", rejected.stderr)

    def test_corrupt_candidate_glb_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "block1.glb"
            path.write_bytes(b"not a GLB")

            with self.assertRaises(ValueError):
                check_glb(path, SITE_HASH, {"assetBytes": path.stat().st_size}, "site_candidate_roads", [])

    def test_stale_candidate_glb_site_hash_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "block1.glb"
            path.write_bytes(road_glb("a" * 64))

            with self.assertRaisesRegex(ValueError, "GLB site hash mismatch"):
                check_glb(path, SITE_HASH, {"assetBytes": path.stat().st_size}, "site_candidate_roads", [])

    def test_missing_candidate_manifest_chunk_is_reported_as_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            public = Path(directory)
            legacy_manifest_path = public / "public" / "assets" / "district" / "campsite" / "spatial-chunks.v1.json"
            legacy_manifest_path.parent.mkdir(parents=True)
            legacy_manifest_path.write_text(json.dumps({"chunks": [{"id": "legacy-only"}]}), encoding="utf-8")
            candidate_manifest = {
                "chunks": [{"id": "candidate-only", "url": f"/{SITE_ASSET_PATH}/chunks/candidate-only.glb"}],
            }
            report = {"errors": []}

            with patch.object(verify_site, "ROOT", public), patch.object(verify_site, "check_glb", return_value={}):
                verify_chunks(public, candidate_manifest, SITE_HASH, report, [])

        self.assertEqual(report["missing_candidate_chunks"], ["legacy-only"])
        self.assertIn(
            "Candidate manifest is missing legacy chunk legacy-only without a feature-level disposition",
            report["errors"],
        )

    def test_missing_base_world_and_missing_chunk_each_fail_verification(self):
        with tempfile.TemporaryDirectory() as directory:
            public = Path(directory)
            root = public / SITE_ASSET_PATH
            root.mkdir(parents=True)
            world = root / "block1.glb"
            chunk = root / "chunks" / "fixture.glb"
            base = road_glb()
            manifest = {
                "site_hash": SITE_HASH,
                "world": [{"url": f"/{SITE_ASSET_PATH}/block1.glb", "assetBytes": len(base)}],
                "chunks": [{"id": "fixture", "url": f"/{SITE_ASSET_PATH}/chunks/fixture.glb"}],
            }
            (root / "spatial-chunks.v1.json").write_text(json.dumps(manifest), encoding="utf-8")

            with self.assertRaises(FileNotFoundError) as missing_world:
                verify_candidate(public, {"errors": []}, False)
            self.assertEqual(Path(missing_world.exception.filename), world)

            world.write_bytes(base)
            with self.assertRaises(FileNotFoundError) as missing_chunk:
                verify_candidate(public, {"errors": []}, False)
            self.assertEqual(Path(missing_chunk.exception.filename), chunk)

    def test_residual_report_includes_sample_statistics_and_conservative_status(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "residuals.csv"
            path.write_text(
                "gate,feature_id,sample_id,residual_m,combined_uncertainty_m\n"
                "hero_geometry,cafe,a,0.1,0.1\n"
                "hero_geometry,court,b,0.3,0.25\n",
                encoding="utf-8",
            )

            result = residual_report(path)["hero_geometry"]

        self.assertEqual(result["count"], 2)
        self.assertEqual(result["features"], 2)
        self.assertAlmostEqual(result["median_m"], 0.2)
        self.assertAlmostEqual(result["rmse_m"], math.sqrt((0.1 ** 2 + 0.3 ** 2) / 2))
        self.assertEqual(result["p95_m"], 0.3)
        self.assertEqual(result["max_m"], 0.3)
        self.assertEqual(result["worst_conservative_feature"], "court")
        self.assertEqual(result["status"], "insufficient_precision")


if __name__ == "__main__":
    unittest.main()
