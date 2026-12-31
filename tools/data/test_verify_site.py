import json
import struct
import tempfile
import unittest
from pathlib import Path

from site_glb import read_glb, scene_road_triangles
from site_surface_parity import compare_surfaces
from verify_site import SITE_ASSET_PATH, verify_candidate

from road_boundaries import exterior_segments


SITE_HASH = "3d" * 32


def road_glb() -> bytes:
    vertex_bytes = struct.pack("<9f", 0, 0, 0, 0, 0, 3, 4, 0, 0)
    document = {
        "asset": {"version": "2.0"},
        "extras": {"site_hash": SITE_HASH},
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


class VerifySiteTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
