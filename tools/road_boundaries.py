import math
from collections import defaultdict
from typing import Iterable


Point = tuple[float, float]
Triangle = tuple[Point, Point, Point]
Segment = tuple[float, float, float, float]

CELL_M = 16.0
SIDE_EPSILON = 1e-8
MIN_BOUNDARY_M = 1e-6


def cross(a: Point, b: Point, point: Point) -> float:
    return (b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0])


def cell_keys(points: Iterable[Point]) -> Iterable[tuple[int, int]]:
    xs, zs = zip(*points)
    for cell_x in range(math.floor(min(xs) / CELL_M), math.floor(max(xs) / CELL_M) + 1):
        for cell_z in range(math.floor(min(zs) / CELL_M), math.floor(max(zs) / CELL_M) + 1):
            yield cell_x, cell_z


def triangle_edges(triangle: Triangle) -> Iterable[tuple[Point, Point]]:
    a, b, c = triangle
    return ((a, b), (b, c), (c, a))


def covered_span(a: Point, b: Point, triangle: Triangle) -> tuple[float, float] | None:
    if min(cross(a, b, point) for point in triangle) >= -SIDE_EPSILON:
        return None
    start, end = 0.0, 1.0
    for first, second in triangle_edges(triangle):
        side_a, side_b = cross(first, second, a), cross(first, second, b)
        if side_a < -SIDE_EPSILON and side_b < -SIDE_EPSILON:
            return None
        if side_a < -SIDE_EPSILON:
            start = max(start, -side_a / (side_b - side_a))
        if side_b < -SIDE_EPSILON:
            end = min(end, -side_a / (side_b - side_a))
        if start >= end:
            return None
    return start, end


def uncovered_spans(covered: list[tuple[float, float]]) -> Iterable[tuple[float, float]]:
    position = 0.0
    for start, end in sorted(covered):
        if start > position:
            yield position, start
        position = max(position, end)
    if position < 1.0:
        yield position, 1.0


def normalized_triangles(edges: list[dict]) -> list[Triangle]:
    triangles = []
    for edge in edges:
        for triangle in edge["triangles"]:
            a, b, c = map(tuple, triangle)
            orientation = cross(a, b, c)
            if abs(orientation) > SIDE_EPSILON:
                triangles.append((a, b, c) if orientation > 0 else (a, c, b))
    return triangles


def interpolate(a: Point, b: Point, fraction: float) -> Point:
    return tuple(round(start + (end - start) * fraction, 9) for start, end in zip(a, b))


def exterior_segments(edges: list[dict]) -> list[Segment]:
    triangles = normalized_triangles(edges)
    cells = defaultdict(list)
    for index, triangle in enumerate(triangles):
        for key in cell_keys(triangle):
            cells[key].append(index)

    boundaries = set()
    for triangle in triangles:
        for a, b in triangle_edges(triangle):
            neighbors = {index for key in cell_keys((a, b)) for index in cells.get(key, ())}
            covered = [
                span for index in neighbors
                if (span := covered_span(a, b, triangles[index])) is not None
            ]
            length = math.dist(a, b)
            for start, end in uncovered_spans(covered):
                if (end - start) * length > MIN_BOUNDARY_M:
                    first, second = sorted((interpolate(a, b, start), interpolate(a, b, end)))
                    boundaries.add((*first, *second))
    return sorted(boundaries)
