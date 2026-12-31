from __future__ import annotations

import unittest

from build_district_chunks import ROAD_MATERIAL, mesh_from_3d_triangles, validate_wall_clearance


class DistrictChunkClearanceTests(unittest.TestCase):
    def test_wall_tangent_to_world_boundary_is_allowed(self) -> None:
        triangle = (
            (0.0, 0.0, -91.6335),
            (9.1918, 5.0, -90.0),
            (9.1918, 0.0, -90.0),
        )

        validate_wall_clearance([triangle], (-30.0, 160.0, -90.0, 30.0), "boundary-building")

    def test_wall_crossing_world_interior_is_rejected(self) -> None:
        triangle = (
            (0.0, 0.0, -91.0),
            (5.0, 5.0, -89.0),
            (5.0, 0.0, -89.0),
        )

        with self.assertRaisesRegex(ValueError, "crosses the legacy Block 1 world bounds"):
            validate_wall_clearance([triangle], (-30.0, 160.0, -90.0, 30.0), "crossing-building")

    def test_road_winding_stays_upward_after_float32_conversion(self) -> None:
        triangle = (
            (-60.2005729675293, 0.01, -971.9488525390625),
            (-60.20062255859375, 0.01, -971.9488525390625),
            (-60.27184295654297, 0.01, -971.956298828125),
        )

        mesh = mesh_from_3d_triangles([triangle], ROAD_MATERIAL)
        first, second, third = (mesh.positions[mesh.indices[index]] for index in range(3))
        winding = (second[0] - first[0]) * (third[2] - first[2]) - (second[2] - first[2]) * (third[0] - first[0])

        self.assertLessEqual(float(winding), 0.0)
        self.assertGreater(float(mesh.normals[0][1]), 0.0)


if __name__ == "__main__":
    unittest.main()
