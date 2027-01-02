from __future__ import annotations

import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from gltf_builder import MeshData

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from site_roads import compile_site_roads

BLOCK1_OWNERSHIP_BOUNDS = (-30.0, 160.0, -90.0, 30.0)
ROAD_SURFACE_Y = 0.01
ROAD_UV_REPEAT_METERS = 8.0
ROAD_TRIANGLE_AREA_EPSILON = 1e-8
ROAD_POINT_EPSILON = 1e-9
TRIANGLE_INDEX_CELL_METERS = 32.0
SITE_HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")
BLOCK1_LEGACY_WIDTHS = {
    "tertiary": 7.0,
    "unclassified": 5.0,
    "residential": 4.5,
    "service": 3.2,
    "footway": 1.6,
}
DISTRICT_LEGACY_WIDTHS = {
    "service": 4.0,
    "residential": 5.0,
    "tertiary": 6.0,
    "unclassified": 5.0,
}
DISTRICT_DEFAULT_WIDTH_METERS = 5.0

Point2 = tuple[float, float]
Triangle2 = tuple[Point2, Point2, Point2]


@dataclass(frozen=True, slots=True)
class RoadRenderNode:
    identifier: str
    position_xz_m: Point2
    degree: int
    kind: str
    incident_edge_ids: tuple[str, ...]
    incident_way_ids: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class RoadRenderEdge:
    identifier: str
    source_way: int | None
    source_range: tuple[int, int] | None
    width_m: float
    width_source: str
    road_class: str
    surface: str
    centerline: tuple[Point2, ...]
    from_node: str
    to_node: str
    centerline_node_ids: tuple[str, ...]
    junction_membership: tuple[str, ...]
    width_samples_left_m: tuple[float, ...]
    width_samples_right_m: tuple[float, ...]
    walkable: bool
    pedestrian_status: str
    source_triangles: tuple[Triangle2, ...]
    union_triangles: tuple[Triangle2, ...]
    block1_triangles: tuple[Triangle2, ...]
    district_triangles: tuple[Triangle2, ...]
    source_area_m2: float
    union_area_m2: float
    overlap_clipped_area_m2: float
    overlap_clipped_triangle_count: int


@dataclass(frozen=True, slots=True)
class RoadRenderPlan:
    site_hash: str
    coordinate_frame: str
    nodes: tuple[RoadRenderNode, ...]
    edges: tuple[RoadRenderEdge, ...]
    source_files: tuple[tuple[str, str], ...]
    site_context_files: tuple[tuple[str, str], ...]

    @property
    def block1_triangles(self) -> tuple[Triangle2, ...]:
        return tuple(triangle for edge in self.edges for triangle in edge.block1_triangles)

    @property
    def district_triangles(self) -> tuple[Triangle2, ...]:
        return tuple(triangle for edge in self.edges for triangle in edge.district_triangles)


class TriangleIndex:
    def __init__(self, cell_size_meters: float = TRIANGLE_INDEX_CELL_METERS) -> None:
        self.cell_size_meters = cell_size_meters
        self.triangles: list[Triangle2] = []
        self.cells: dict[tuple[int, int], list[int]] = {}

    def candidates(self, triangle: Triangle2) -> list[int]:
        minimum_x = min(point[0] for point in triangle)
        maximum_x = max(point[0] for point in triangle)
        minimum_z = min(point[1] for point in triangle)
        maximum_z = max(point[1] for point in triangle)
        first_x = math.floor(minimum_x / self.cell_size_meters)
        last_x = math.floor(maximum_x / self.cell_size_meters)
        first_z = math.floor(minimum_z / self.cell_size_meters)
        last_z = math.floor(maximum_z / self.cell_size_meters)
        found: set[int] = set()
        for cell_x in range(first_x, last_x + 1):
            for cell_z in range(first_z, last_z + 1):
                found.update(self.cells.get((cell_x, cell_z), ()))
        return sorted(found)

    def add(self, triangle: Triangle2) -> None:
        index = len(self.triangles)
        self.triangles.append(triangle)
        minimum_x = min(point[0] for point in triangle)
        maximum_x = max(point[0] for point in triangle)
        minimum_z = min(point[1] for point in triangle)
        maximum_z = max(point[1] for point in triangle)
        first_x = math.floor(minimum_x / self.cell_size_meters)
        last_x = math.floor(maximum_x / self.cell_size_meters)
        first_z = math.floor(minimum_z / self.cell_size_meters)
        last_z = math.floor(maximum_z / self.cell_size_meters)
        for cell_x in range(first_x, last_x + 1):
            for cell_z in range(first_z, last_z + 1):
                self.cells.setdefault((cell_x, cell_z), []).append(index)


def signed_area(points: tuple[Point2, ...] | list[Point2]) -> float:
    return sum(
        points[index][0] * points[(index + 1) % len(points)][1]
        - points[(index + 1) % len(points)][0] * points[index][1]
        for index in range(len(points))
    ) * 0.5


def triangle_area(triangle: Triangle2) -> float:
    return abs(signed_area(triangle))


def clean_polygon(points: list[Point2]) -> list[Point2]:
    result: list[Point2] = []
    for point in points:
        if not result or math.dist(result[-1], point) > ROAD_POINT_EPSILON:
            result.append(point)
    if len(result) > 1 and math.dist(result[0], result[-1]) <= ROAD_POINT_EPSILON:
        result.pop()
    return result


def triangle_fan(points: list[Point2]) -> list[Triangle2]:
    polygon = clean_polygon(points)
    if len(polygon) < 3:
        return []
    if signed_area(polygon) < 0.0:
        polygon.reverse()
    triangles = []
    for index in range(1, len(polygon) - 1):
        triangle = (polygon[0], polygon[index], polygon[index + 1])
        if triangle_area(triangle) > ROAD_TRIANGLE_AREA_EPSILON:
            triangles.append(triangle)
    return triangles


def cross2(first: Point2, second: Point2, point: Point2) -> float:
    return (second[0] - first[0]) * (point[1] - first[1]) - (second[1] - first[1]) * (point[0] - first[0])


def split_polygon(polygon: list[Point2], first: Point2, second: Point2, orientation: float) -> tuple[list[Point2], list[Point2]]:
    inside: list[Point2] = []
    outside: list[Point2] = []
    previous = polygon[-1]
    previous_value = cross2(first, second, previous) * orientation
    previous_inside = previous_value >= -ROAD_POINT_EPSILON
    for current in polygon:
        current_value = cross2(first, second, current) * orientation
        current_inside = current_value >= -ROAD_POINT_EPSILON
        if current_inside != previous_inside:
            denominator = previous_value - current_value
            if abs(denominator) > ROAD_POINT_EPSILON:
                amount = max(0.0, min(1.0, previous_value / denominator))
                intersection = (
                    previous[0] + (current[0] - previous[0]) * amount,
                    previous[1] + (current[1] - previous[1]) * amount,
                )
                inside.append(intersection)
                outside.append(intersection)
        if current_inside:
            inside.append(current)
        else:
            outside.append(current)
        previous = current
        previous_value = current_value
        previous_inside = current_inside
    return clean_polygon(inside), clean_polygon(outside)


def subtract_convex_polygon(subject: list[Point2], clip: list[Point2]) -> list[list[Point2]]:
    if len(subject) < 3 or len(clip) < 3 or abs(signed_area(clip)) <= ROAD_TRIANGLE_AREA_EPSILON:
        return [subject] if len(subject) >= 3 else []
    orientation = 1.0 if signed_area(clip) > 0.0 else -1.0
    remaining = subject
    outside_parts: list[list[Point2]] = []
    for index, first in enumerate(clip):
        second = clip[(index + 1) % len(clip)]
        inside, outside = split_polygon(remaining, first, second, orientation)
        if len(outside) >= 3 and abs(signed_area(outside)) > ROAD_TRIANGLE_AREA_EPSILON:
            outside_parts.append(outside)
        remaining = inside
        if len(remaining) < 3 or abs(signed_area(remaining)) <= ROAD_TRIANGLE_AREA_EPSILON:
            break
    return outside_parts


def clip_polygon_to_rect(points: list[Point2], bounds: tuple[float, float, float, float]) -> list[Point2]:
    minimum_x, maximum_x, minimum_z, maximum_z = bounds
    rectangle = [
        (minimum_x, minimum_z),
        (maximum_x, minimum_z),
        (maximum_x, maximum_z),
        (minimum_x, maximum_z),
    ]
    output = points
    orientation = 1.0 if signed_area(rectangle) > 0.0 else -1.0
    for index, first in enumerate(rectangle):
        second = rectangle[(index + 1) % len(rectangle)]
        output, _ = split_polygon(output, first, second, orientation) if output else ([], [])
        if not output:
            break
    return clean_polygon(output)


def partition_triangle(triangle: Triangle2) -> tuple[list[Triangle2], list[Triangle2]]:
    subject = list(triangle)
    inside = triangle_fan(clip_polygon_to_rect(subject, BLOCK1_OWNERSHIP_BOUNDS))
    rectangle = [
        (BLOCK1_OWNERSHIP_BOUNDS[0], BLOCK1_OWNERSHIP_BOUNDS[2]),
        (BLOCK1_OWNERSHIP_BOUNDS[1], BLOCK1_OWNERSHIP_BOUNDS[2]),
        (BLOCK1_OWNERSHIP_BOUNDS[1], BLOCK1_OWNERSHIP_BOUNDS[3]),
        (BLOCK1_OWNERSHIP_BOUNDS[0], BLOCK1_OWNERSHIP_BOUNDS[3]),
    ]
    outside = [piece for polygon in subtract_convex_polygon(subject, rectangle) for piece in triangle_fan(polygon)]
    return inside, outside


def parse_point(value: object, edge_id: str, label: str) -> Point2:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"road edge {edge_id} has an invalid {label} point")
    point = (float(value[0]), float(value[1]))
    if not all(math.isfinite(component) for component in point):
        raise ValueError(f"road edge {edge_id} has a non-finite {label} point")
    return point


def normalize_edge(raw: object) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("compiled road edge is not an object")
    identifier = raw.get("id")
    source_way = raw.get("source_way")
    source_range = raw.get("source_range")
    width_m = raw.get("width_m")
    width_source = raw.get("width_source")
    raw_centerline = raw.get("centerline")
    raw_triangles = raw.get("triangles")
    from_node = raw.get("from_node")
    to_node = raw.get("to_node")
    raw_centerline_node_ids = raw.get("centerline_node_ids")
    raw_junction_membership = raw.get("junction_membership")
    raw_width_samples_left = raw.get("width_samples_left_m")
    raw_width_samples_right = raw.get("width_samples_right_m")
    walkable = raw.get("walkable")
    permitted_traversal = raw.get("permitted_traversal")
    if not isinstance(identifier, str) or not identifier:
        raise ValueError("compiled road edge has no stable id")
    if source_way is not None and (isinstance(source_way, bool) or not isinstance(source_way, int)):
        raise ValueError(f"compiled road edge {identifier} has an invalid source way")
    normalized_range = None
    if source_range is not None:
        if (
            not isinstance(source_range, (list, tuple))
            or len(source_range) != 2
            or any(isinstance(value, bool) or not isinstance(value, int) for value in source_range)
            or source_range[0] < 0
            or source_range[1] < source_range[0]
        ):
            raise ValueError(f"compiled road edge {identifier} has an invalid source range")
        normalized_range = (source_range[0], source_range[1])
    if not isinstance(width_m, (int, float)) or isinstance(width_m, bool) or not math.isfinite(float(width_m)) or float(width_m) <= 0.0:
        raise ValueError(f"compiled road edge {identifier} has an invalid width")
    if not isinstance(width_source, str) or not width_source:
        raise ValueError(f"compiled road edge {identifier} has no width source")
    if not isinstance(raw_centerline, (list, tuple)) or len(raw_centerline) < 2:
        raise ValueError(f"compiled road edge {identifier} has no centerline")
    centerline = tuple(parse_point(point, identifier, "centerline") for point in raw_centerline)
    if not isinstance(from_node, str) or not from_node or not isinstance(to_node, str) or not to_node:
        raise ValueError(f"compiled road edge {identifier} has invalid endpoint nodes")
    if (
        not isinstance(raw_centerline_node_ids, (list, tuple))
        or len(raw_centerline_node_ids) != len(centerline)
        or any(not isinstance(node_id, str) or not node_id for node_id in raw_centerline_node_ids)
        or raw_centerline_node_ids[0] != from_node
        or raw_centerline_node_ids[-1] != to_node
    ):
        raise ValueError(f"compiled road edge {identifier} has invalid centerline node membership")
    if not isinstance(raw_junction_membership, (list, tuple)) or any(
        not isinstance(node_id, str) or not node_id for node_id in raw_junction_membership
    ):
        raise ValueError(f"compiled road edge {identifier} has invalid junction membership")
    width_samples_left = tuple(float(value) for value in raw_width_samples_left) if isinstance(raw_width_samples_left, (list, tuple)) else ()
    width_samples_right = tuple(float(value) for value in raw_width_samples_right) if isinstance(raw_width_samples_right, (list, tuple)) else ()
    if (
        len(width_samples_left) != len(centerline)
        or len(width_samples_right) != len(centerline)
        or any(not math.isfinite(value) or value <= 0.0 for value in (*width_samples_left, *width_samples_right))
    ):
        raise ValueError(f"compiled road edge {identifier} has invalid left/right width samples")
    pedestrian_status = (
        permitted_traversal.get("pedestrian") if isinstance(permitted_traversal, dict) else None
    )
    if (
        not isinstance(walkable, bool)
        or pedestrian_status not in {"permitted", "prohibited", "unspecified"}
        or (pedestrian_status == "prohibited" and walkable)
    ):
        raise ValueError(f"compiled road edge {identifier} has invalid pedestrian traversal metadata")
    if not isinstance(raw_triangles, (list, tuple)):
        raise ValueError(f"compiled road edge {identifier} has no triangle list")
    triangles: list[Triangle2] = []
    for raw_triangle in raw_triangles:
        if not isinstance(raw_triangle, (list, tuple)) or len(raw_triangle) != 3:
            raise ValueError(f"compiled road edge {identifier} has a malformed triangle")
        triangle = tuple(parse_point(point, identifier, "triangle") for point in raw_triangle)
        normalized_triangle: Triangle2 = (triangle[0], triangle[1], triangle[2])
        if triangle_area(normalized_triangle) > ROAD_TRIANGLE_AREA_EPSILON:
            triangles.append(normalized_triangle)
    road_class = raw.get("road_class", raw.get("highway", "unknown"))
    surface = raw.get("surface", "unknown")
    if not isinstance(surface, str) or not surface:
        surface = "unknown"
    return {
        "id": identifier,
        "source_way": source_way,
        "source_range": normalized_range,
        "width_m": float(width_m),
        "width_source": width_source,
        "road_class": str(road_class),
        "surface": surface,
        "centerline": centerline,
        "from_node": from_node,
        "to_node": to_node,
        "centerline_node_ids": tuple(raw_centerline_node_ids),
        "junction_membership": tuple(raw_junction_membership),
        "width_samples_left_m": width_samples_left,
        "width_samples_right_m": width_samples_right,
        "walkable": walkable,
        "pedestrian_status": pedestrian_status,
        "triangles": tuple(triangles),
    }


def normalize_node(raw: object) -> RoadRenderNode:
    if not isinstance(raw, dict):
        raise ValueError("compiled road node is not an object")
    identifier = raw.get("id")
    position = parse_point(raw.get("position_xz_m"), str(identifier), "node position")
    degree = raw.get("degree")
    kind = raw.get("kind")
    raw_edges = raw.get("incident_edge_ids")
    raw_ways = raw.get("incident_way_ids")
    if not isinstance(identifier, str) or not identifier:
        raise ValueError("compiled road node has no stable id")
    if isinstance(degree, bool) or not isinstance(degree, int) or degree < 1:
        raise ValueError(f"compiled road node {identifier} has an invalid degree")
    if kind not in {"dead_end", "continuation", "junction"}:
        raise ValueError(f"compiled road node {identifier} has an invalid kind")
    if not isinstance(raw_edges, (list, tuple)) or any(not isinstance(value, str) or not value for value in raw_edges):
        raise ValueError(f"compiled road node {identifier} has invalid incident edges")
    if not isinstance(raw_ways, (list, tuple)) or any(
        isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in raw_ways
    ):
        raise ValueError(f"compiled road node {identifier} has invalid incident ways")
    return RoadRenderNode(
        identifier=identifier,
        position_xz_m=position,
        degree=degree,
        kind=kind,
        incident_edge_ids=tuple(raw_edges),
        incident_way_ids=tuple(raw_ways),
    )


def source_road_records(compiled: dict | None = None) -> tuple[
    str,
    str,
    list[RoadRenderNode],
    list[dict],
    tuple[tuple[str, str], ...],
    tuple[tuple[str, str], ...],
]:
    if compiled is None:
        compiled = compile_site_roads()
    if not isinstance(compiled, dict):
        raise ValueError("compile_site_roads() did not return a mapping")
    site_hash = compiled.get("site_hash")
    if not isinstance(site_hash, str) or not SITE_HASH_PATTERN.fullmatch(site_hash):
        raise ValueError("compile_site_roads() returned an invalid lowercase site_hash")
    raw_edges = compiled.get("edges")
    if not isinstance(raw_edges, (list, tuple)) or not raw_edges:
        raise ValueError("compile_site_roads() returned no road edges")
    raw_nodes = compiled.get("nodes")
    if not isinstance(raw_nodes, (list, tuple)) or not raw_nodes:
        raise ValueError("compile_site_roads() returned no road topology nodes")
    nodes = [normalize_node(node) for node in raw_nodes]
    node_ids = {node.identifier for node in nodes}
    if len(node_ids) != len(nodes):
        raise ValueError("compile_site_roads() returned duplicate road node ids")
    edges = [normalize_edge(edge) for edge in raw_edges]
    edges.sort(key=lambda edge: edge["id"])
    if len({edge["id"] for edge in edges}) != len(edges):
        raise ValueError("compile_site_roads() returned duplicate road edge ids")
    edge_ids = {edge["id"] for edge in edges}
    nodes_by_id = {node.identifier: node for node in nodes}
    expected_incident_edges = {node.identifier: set() for node in nodes}
    expected_degrees = {node.identifier: 0 for node in nodes}
    for edge in edges:
        if edge["from_node"] not in node_ids or edge["to_node"] not in node_ids:
            raise ValueError(f"road edge {edge['id']} references a missing endpoint node")
        referenced_nodes = set(edge["centerline_node_ids"])
        if not referenced_nodes.issubset(node_ids) or not set(edge["junction_membership"]).issubset(node_ids):
            raise ValueError(f"road edge {edge['id']} references a missing road node")
        expected_junctions = {
            node_id for node_id in edge["centerline_node_ids"] if nodes_by_id[node_id].kind == "junction"
        }
        if set(edge["junction_membership"]) != expected_junctions:
            raise ValueError(f"road edge {edge['id']} has inconsistent junction membership")
        for point_index, (node_id, point) in enumerate(
            zip(edge["centerline_node_ids"], edge["centerline"])
        ):
            node = nodes_by_id[node_id]
            if math.dist(point, node.position_xz_m) > 1e-6:
                raise ValueError(f"road edge {edge['id']} is not aligned to its shared road node")
            expected_incident_edges[node_id].add(edge["id"])
            expected_degrees[node_id] += (
                1
                if point_index in (0, len(edge["centerline"]) - 1)
                else 2
            )
    for node in nodes:
        if set(node.incident_edge_ids) != expected_incident_edges[node.identifier]:
            raise ValueError(f"road node {node.identifier} has inconsistent incident edge membership")
        if not set(node.incident_edge_ids).issubset(edge_ids):
            raise ValueError(f"road node {node.identifier} references a missing road edge")
        expected_degree = expected_degrees[node.identifier]
        expected_kind = "junction" if expected_degree >= 3 else "dead_end" if expected_degree == 1 else "continuation"
        if node.degree != expected_degree or node.kind != expected_kind:
            raise ValueError(f"road node {node.identifier} has inconsistent degree or kind")
    frame = compiled.get("coordinate_frame", "three-y-up-x-east-z-south")
    if not isinstance(frame, str) or not frame:
        raise ValueError("compile_site_roads() returned an invalid coordinate frame")
    source_files = normalize_source_files(compiled.get("source_files"), "source files")
    site_context_files = normalize_source_files(compiled.get("site_context_files"), "site context files")
    return site_hash, frame, nodes, edges, source_files, site_context_files


def normalize_source_files(raw: object, label: str) -> tuple[tuple[str, str], ...]:
    if not isinstance(raw, (list, tuple)) or not raw:
        raise ValueError(f"compile_site_roads() returned no {label}")
    normalized = []
    for source in raw:
        if not isinstance(source, dict):
            raise ValueError(f"compile_site_roads() returned an invalid {label} record")
        path = source.get("path")
        digest = source.get("sha256")
        if not isinstance(path, str) or not path or not isinstance(digest, str) or not SITE_HASH_PATTERN.fullmatch(digest):
            raise ValueError(f"compile_site_roads() returned an invalid {label} record")
        normalized.append((path, digest))
    return tuple(normalized)


def bbox_overlaps(first: Triangle2, second: Triangle2) -> bool:
    first_x = (min(point[0] for point in first), max(point[0] for point in first))
    first_z = (min(point[1] for point in first), max(point[1] for point in first))
    second_x = (min(point[0] for point in second), max(point[0] for point in second))
    second_z = (min(point[1] for point in second), max(point[1] for point in second))
    return not (
        first_x[1] <= second_x[0] + ROAD_POINT_EPSILON
        or second_x[1] <= first_x[0] + ROAD_POINT_EPSILON
        or first_z[1] <= second_z[0] + ROAD_POINT_EPSILON
        or second_z[1] <= first_z[0] + ROAD_POINT_EPSILON
    )


def union_edge_triangles(edges: list[dict]) -> list[tuple[dict, list[Triangle2], float, int]]:
    index = TriangleIndex()
    result: list[tuple[dict, list[Triangle2], float, int]] = []
    for edge in edges:
        union_triangles: list[Triangle2] = []
        overlap_clipped_area = 0.0
        overlap_clipped_count = 0
        source_area = sum(triangle_area(triangle) for triangle in edge["triangles"])
        for source_triangle in edge["triangles"]:
            pieces = [list(source_triangle)]
            for accepted_index in index.candidates(source_triangle):
                accepted = index.triangles[accepted_index]
                if not bbox_overlaps(source_triangle, accepted):
                    continue
                next_pieces: list[list[Point2]] = []
                for piece in pieces:
                    piece_triangles = triangle_fan(piece)
                    if not any(bbox_overlaps(piece_triangle, accepted) for piece_triangle in piece_triangles):
                        next_pieces.append(piece)
                        continue
                    next_pieces.extend(subtract_convex_polygon(piece, list(accepted)))
                pieces = next_pieces
                if not pieces:
                    break
            source_triangle_area = triangle_area(source_triangle)
            remaining_area = sum(abs(signed_area(piece)) for piece in pieces)
            clipped_area = max(0.0, source_triangle_area - remaining_area)
            if clipped_area > ROAD_TRIANGLE_AREA_EPSILON:
                overlap_clipped_count += 1
                overlap_clipped_area += clipped_area
            for piece in pieces:
                for triangle in triangle_fan(piece):
                    union_triangles.append(triangle)
                    index.add(triangle)
        union_area = sum(triangle_area(triangle) for triangle in union_triangles)
        result.append((edge, union_triangles, max(0.0, source_area - union_area), overlap_clipped_count))
    return result


def compile_road_render_plan(compiled: dict | None = None) -> RoadRenderPlan:
    site_hash, coordinate_frame, nodes, edges, source_files, site_context_files = source_road_records(compiled)
    compiled: list[RoadRenderEdge] = []
    for raw_edge, union_triangles, overlap_clipped_area, overlap_clipped_count in union_edge_triangles(edges):
        block1_triangles: list[Triangle2] = []
        district_triangles: list[Triangle2] = []
        for triangle in union_triangles:
            block1_part, district_part = partition_triangle(triangle)
            block1_triangles.extend(block1_part)
            district_triangles.extend(district_part)
        compiled.append(RoadRenderEdge(
            identifier=raw_edge["id"],
            source_way=raw_edge["source_way"],
            source_range=raw_edge["source_range"],
            width_m=raw_edge["width_m"],
            width_source=raw_edge["width_source"],
            road_class=raw_edge["road_class"],
            surface=raw_edge["surface"],
            centerline=raw_edge["centerline"],
            from_node=raw_edge["from_node"],
            to_node=raw_edge["to_node"],
            centerline_node_ids=raw_edge["centerline_node_ids"],
            junction_membership=raw_edge["junction_membership"],
            width_samples_left_m=raw_edge["width_samples_left_m"],
            width_samples_right_m=raw_edge["width_samples_right_m"],
            walkable=raw_edge["walkable"],
            pedestrian_status=raw_edge["pedestrian_status"],
            source_triangles=raw_edge["triangles"],
            union_triangles=tuple(union_triangles),
            block1_triangles=tuple(block1_triangles),
            district_triangles=tuple(district_triangles),
            source_area_m2=sum(triangle_area(triangle) for triangle in raw_edge["triangles"]),
            union_area_m2=sum(triangle_area(triangle) for triangle in union_triangles),
            overlap_clipped_area_m2=overlap_clipped_area,
            overlap_clipped_triangle_count=overlap_clipped_count,
        ))
    return RoadRenderPlan(site_hash, coordinate_frame, tuple(nodes), tuple(compiled), source_files, site_context_files)


def road_mesh(triangles: tuple[Triangle2, ...] | list[Triangle2], material: str) -> MeshData | None:
    if not triangles:
        return None
    import numpy as np

    from gltf_builder import MeshData

    upward_triangles = [
        (triangle[0], triangle[2], triangle[1])
        for triangle in triangles
        if len({(np.float32(point[0]), np.float32(point[1])) for point in triangle}) == 3
    ]
    if not upward_triangles:
        return None
    positions = np.asarray(
        [(point[0], ROAD_SURFACE_Y, point[1]) for triangle in upward_triangles for point in triangle],
        dtype=np.float32,
    )
    normals = np.tile(np.asarray([[0.0, 1.0, 0.0]], dtype=np.float32), (len(positions), 1))
    uvs = np.asarray(
        [(point[0] / ROAD_UV_REPEAT_METERS, point[1] / ROAD_UV_REPEAT_METERS) for triangle in upward_triangles for point in triangle],
        dtype=np.float32,
    )
    indices = np.arange(len(positions), dtype=np.uint32)
    return MeshData(positions, normals, uvs, indices, material=material)


def legacy_widths(road_class: str) -> tuple[float, float]:
    return (
        BLOCK1_LEGACY_WIDTHS.get(road_class, BLOCK1_LEGACY_WIDTHS["service"]),
        DISTRICT_LEGACY_WIDTHS.get(road_class, DISTRICT_DEFAULT_WIDTH_METERS),
    )


def road_ledger_records(plan: RoadRenderPlan) -> tuple[list[dict], list[dict], list[dict]]:
    features: list[dict] = []
    width_mismatches: list[dict] = []
    omissions: list[dict] = []
    bounds_record = {
        "minX": BLOCK1_OWNERSHIP_BOUNDS[0],
        "maxX": BLOCK1_OWNERSHIP_BOUNDS[1],
        "minZ": BLOCK1_OWNERSHIP_BOUNDS[2],
        "maxZ": BLOCK1_OWNERSHIP_BOUNDS[3],
    }
    for edge in plan.edges:
        block1_area = sum(triangle_area(triangle) for triangle in edge.block1_triangles)
        district_area = sum(triangle_area(triangle) for triangle in edge.district_triangles)
        owners = []
        if block1_area > ROAD_TRIANGLE_AREA_EPSILON:
            owners.append("block1")
        if district_area > ROAD_TRIANGLE_AREA_EPSILON:
            owners.append("district_chunks")
        is_excluded = edge.union_area_m2 <= ROAD_TRIANGLE_AREA_EPSILON
        is_clipped = edge.overlap_clipped_area_m2 > ROAD_TRIANGLE_AREA_EPSILON or (
            len(owners) == 2
            or abs(edge.union_area_m2 - block1_area - district_area) > ROAD_TRIANGLE_AREA_EPSILON
        )
        status = "excluded" if is_excluded else "clipped" if is_clipped else "visible"
        reason = (
            "road surface is fully covered by earlier stable road edges"
            if is_excluded
            else "overlapping road buffers were unioned and the road surface was partitioned at the Block 1 seam"
            if is_clipped
            else "road surface is rendered by the shared compiled road union"
        )
        row = {
            "id": edge.identifier,
            "feature_type": "road_edge",
            "source": "OpenStreetMap",
            "source_way": edge.source_way,
            "source_range": list(edge.source_range) if edge.source_range is not None else None,
            "road_class": edge.road_class,
            "surface": edge.surface,
            "owner": owners,
            "status": status,
            "reason": reason,
            "width_m": edge.width_m,
            "width_source": edge.width_source,
            "clip_bounds": {"block1_owner_xz_m": bounds_record, "district_owner": "outside_block1_owner_xz_m"},
            "unknowns": ["elevation"],
            "elevation_status": "unknown",
            "triangles": {
                "source": len(edge.source_triangles),
                "union": len(edge.union_triangles),
                "block1": len(edge.block1_triangles),
                "district": len(edge.district_triangles),
                "overlap_clipped": edge.overlap_clipped_triangle_count,
            },
            "area_m2": {
                "source": round(edge.source_area_m2, 6),
                "union": round(edge.union_area_m2, 6),
                "block1": round(block1_area, 6),
                "district": round(district_area, 6),
                "overlap_clipped": round(edge.overlap_clipped_area_m2, 6),
            },
        }
        features.append(row)
        if is_excluded:
            omissions.append({"id": edge.identifier, "source_way": edge.source_way, "reason": reason})
        previous_block1_width, previous_district_width = legacy_widths(edge.road_class)
        delta_block1 = round(edge.width_m - previous_block1_width, 6)
        delta_district = round(edge.width_m - previous_district_width, 6)
        if delta_block1 != 0.0 or delta_district != 0.0:
            width_mismatches.append({
                "id": edge.identifier,
                "source_way": edge.source_way,
                "road_class": edge.road_class,
                "candidate_width_m": edge.width_m,
                "previous_block1_width_m": previous_block1_width,
                "previous_district_width_m": previous_district_width,
                "delta_vs_block1_m": delta_block1,
                "delta_vs_district_m": delta_district,
                "width_source": edge.width_source,
            })
    return features, width_mismatches, omissions
