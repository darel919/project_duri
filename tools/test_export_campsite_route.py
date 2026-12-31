import math
import struct
import unittest

from export_campsite_route import candidate_road_boundary_segments, rust_f32_number
from site_candidate_roads import compile_road_render_plan
from site_roads import compile_site_roads


class ExportCampsiteRouteTests(unittest.TestCase):
    def test_candidate_f32_literal_preserves_ieee_rounding(self):
        value = 120.34669854315662
        expected = struct.unpack("<f", struct.pack("<f", value))[0]
        emitted = struct.unpack("<f", struct.pack("<f", float(rust_f32_number(value))))[0]

        self.assertEqual(emitted, expected)

    def test_candidate_boundaries_follow_f32_rendered_surface(self):
        plan = compile_road_render_plan(compile_site_roads())
        boundaries = candidate_road_boundary_segments(plan)
        point = (-237.989013671875, -16.686487197875977)
        distances = []
        for ax, az, bx, bz in boundaries:
            dx = bx - ax
            dz = bz - az
            length_squared = dx * dx + dz * dz
            fraction = 0.0
            if length_squared > 0.0:
                fraction = max(
                    0.0,
                    min(1.0, ((point[0] - ax) * dx + (point[1] - az) * dz) / length_squared),
                )
            closest = (ax + dx * fraction, az + dz * fraction)
            distances.append(math.dist(point, closest))

        self.assertLess(min(distances), 0.36001)


if __name__ == "__main__":
    unittest.main()
