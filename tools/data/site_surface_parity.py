import math
import struct
from collections import defaultdict
from typing import Iterator


CELL_M = 16.0
STEP_M = 0.5
BOUNDARY_TOLERANCE_M = 0.02
PLAYER_RADIUS_M = 0.38


def round_f32(value: float) -> float:
    return struct.unpack("<f", struct.pack("<f", value))[0]


def round_point_f32(point: tuple) -> tuple:
    return tuple(round_f32(value) for value in point)


def round_triangle_f32(triangle: tuple) -> tuple:
    return tuple(round_point_f32(point) for point in triangle)


def cross(a: tuple, b: tuple, point: tuple) -> float:
    return (b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0])


def edges(triangle: tuple) -> Iterator[tuple]:
    return zip(triangle, (*triangle[1:], triangle[0]))


class TriangleIndex:
    def __init__(self, triangles: list[tuple]) -> None:
        self.cells = defaultdict(list)
        for triangle in triangles:
            if abs(cross(*triangle)) < 1e-8:
                continue
            xs, zs = zip(*triangle)
            for cell_x in range(math.floor(min(xs) / CELL_M), math.floor(max(xs) / CELL_M) + 1):
                for cell_z in range(math.floor(min(zs) / CELL_M), math.floor(max(zs) / CELL_M) + 1):
                    self.cells[cell_x, cell_z].append(triangle)

    def nearby(self, point: tuple) -> list:
        cell = tuple(math.floor(value / CELL_M) for value in point)
        return self.cells.get(cell, [])

    def contains(self, point: tuple) -> bool:
        for triangle in self.nearby(point):
            signs = [cross(a, b, point) for a, b in edges(triangle)]
            if min(signs) >= -1e-7 or max(signs) <= 1e-7:
                return True
        return False

    def overlaps_at(self, point: tuple) -> bool:
        interiors = 0
        for triangle in self.nearby(point):
            offsets = [cross(a, b, point) / math.dist(a, b) for a, b in edges(triangle)]
            if min(offsets) > .001 or max(offsets) < -.001:
                interiors += 1
                if interiors == 2:
                    return True
        return False


def triangle_probes(triangle: tuple, offset: float = BOUNDARY_TOLERANCE_M) -> Iterator[tuple]:
    for a, b in edges(triangle):
        dx, dz = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dz)
        if length < 1e-6:
            continue
        nx = -dz / length * offset
        nz = dx / length * offset
        steps = max(1, math.ceil(length / STEP_M))
        for index in range(steps + 1):
            x = a[0] + dx * index / steps
            z = a[1] + dz * index / steps
            yield x + nx, z + nz
            yield x - nx, z - nz


def compare_surfaces(
    compiled_edges: list[dict],
    rendered: list[tuple],
    wasm_probes: list | None = None,
    expected_vertices_f32: bool = False,
) -> dict:
    originals = [
        round_triangle_f32(tuple(triangle)) if expected_vertices_f32 else tuple(map(tuple, triangle))
        for edge in compiled_edges
        for triangle in edge["triangles"]
    ]
    if not originals or not rendered:
        raise ValueError("Candidate road comparison requires compiled and exported triangles")
    exported_triangles = [tuple(map(tuple, triangle)) for triangle in rendered]
    compiled = TriangleIndex(originals)
    exported = TriangleIndex(exported_triangles)
    sample_count = 0
    mismatch_count = 0
    overlap_count = 0
    first_overlap = None
    first_mismatches = []
    tagged = (
        (
            edge["id"],
            round_triangle_f32(tuple(triangle)) if expected_vertices_f32 else tuple(map(tuple, triangle)),
        )
        for edge in compiled_edges
        for triangle in edge["triangles"]
    )
    exported_samples = (("exported", triangle) for triangle in exported_triangles)
    for group in (tagged, exported_samples):
        for feature, triangle in group:
            for point in triangle_probes(triangle):
                probe = round_point_f32(point)
                expected = compiled.contains(probe)
                actual = exported.contains(probe)
                sample_count += 1
                if actual and exported.overlaps_at(probe):
                    overlap_count += 1
                    if first_overlap is None:
                        first_overlap = probe
                if wasm_probes is not None:
                    wasm_probes.append([*probe, 0.0, actual])
                if expected != actual:
                    mismatch_count += 1
                    if len(first_mismatches) < 10:
                        first_mismatches.append({
                            "feature": feature, "xz": probe, "compiled": expected, "exported": actual,
                        })
    if wasm_probes is not None:
        append_clearance_probes(exported, rendered, wasm_probes)
    return {
        "step_m": STEP_M,
        "boundary_probe_offset_m": BOUNDARY_TOLERANCE_M,
        "expected_triangles": len(originals),
        "exported_triangles": len(rendered),
        "samples": sample_count,
        "mismatches": mismatch_count,
        "first_mismatches": first_mismatches,
        "overlap_probes": overlap_count,
        "first_overlap_xz": first_overlap,
    }


def append_clearance_probes(surface: TriangleIndex, triangles: list[tuple], probes: list) -> None:
    outside_radius = round_f32(PLAYER_RADIUS_M - BOUNDARY_TOLERANCE_M)
    inside_radius = round_f32(PLAYER_RADIUS_M + BOUNDARY_TOLERANCE_M)
    radius = round_f32(PLAYER_RADIUS_M)
    angles = (index * math.tau / 8 for index in range(8))
    ring = [(outside_radius * math.cos(angle), outside_radius * math.sin(angle)) for angle in angles]
    for triangle in triangles:
        distances = [(a, b, math.dist(a, b)) for a, b in edges(triangle)]
        if any(length <= 1e-6 for _, _, length in distances):
            continue
        center = round_point_f32(tuple(sum(axis) / 3 for axis in zip(*triangle)))
        if min(abs(cross(a, b, center)) / length for a, b, length in distances) >= inside_radius:
            probes.append([*center, radius, True])
        for x, z in triangle_probes(triangle, outside_radius):
            point = round_point_f32((x, z))
            if any(not surface.contains((point[0] + dx, point[1] + dz)) for dx, dz in ring):
                probes.append([*point, radius, False])


def report_centerline_coverage(roads: list[tuple], routes: dict[str, list[tuple]]) -> dict:
    surface = TriangleIndex(roads)
    report = {}
    for route_id, points in routes.items():
        count = 1
        misses = [] if surface.contains(tuple(points[0])) else [tuple(points[0])]
        for a, b in zip(points, points[1:]):
            distance = math.dist(a, b)
            steps = max(1, math.ceil(distance / STEP_M))
            count += steps
            for index in range(1, steps + 1):
                fraction = index / steps
                sample = tuple(start + (end - start) * fraction for start, end in zip(a, b))
                if not surface.contains(sample):
                    misses.append(sample)
        report[route_id] = {"samples": count, "outside_road": len(misses), "first_outside_xz": misses[:10]}
    return report
