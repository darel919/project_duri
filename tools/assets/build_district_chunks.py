from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from geo_to_local import ORIGIN_LAT, ORIGIN_LON, wgs84_to_local_xz
from gltf_builder import GlbBuilder, MeshData, PbrMaterial
from site_geometry import clip_segment
from site_roads import ROAD_DEFAULT_WIDTH_METERS as CANDIDATE_ROAD_DEFAULT_WIDTH_METERS
from site_roads import ROAD_WIDTHS_METERS as CANDIDATE_ROAD_WIDTHS_METERS
from site_candidate_roads import (
    BLOCK1_OWNERSHIP_BOUNDS,
    ROAD_SURFACE_Y as CANDIDATE_ROAD_SURFACE_Y,
    RoadRenderPlan,
    compile_road_render_plan,
    partition_triangle,
    road_ledger_records,
    triangle_area,
)
from osm_barriers import (
    FENCE_HEIGHT_ESTIMATE_METERS,
    GATE_POST_HEIGHT_ESTIMATE_METERS,
    STREET_FEATURES_PATH,
    MappedBarriers,
    fence_segments,
    gates_inside,
    lift_gate_post_segments,
    read_mapped_barriers,
)


SOURCE_PATH = REPO_ROOT / "tools" / "data" / "block1-geospatial-reference.geojson"
FOOTPRINTS_PATH = REPO_ROOT / "docs" / "evidence" / "block1-route" / "footprints.geojson"
WORLDCOVER_PATH = REPO_ROOT / "docs" / "evidence" / "block1-route" / "worldcover-cells.geojson"
BLOCK1_MANIFEST_PATH = REPO_ROOT / "public" / "assets" / "block1" / "manifest.json"
OUTPUT_ROOT = REPO_ROOT / "public" / "assets" / "district" / "campsite"
CANDIDATE_OUTPUT_ROOT = REPO_ROOT / "public" / "assets" / "site-candidate"
OUTPUT_URL_PREFIX = "/assets/district/campsite/chunks"
CANDIDATE_OUTPUT_URL_PREFIX = "/assets/site-candidate/chunks"
MANIFEST_NAME = "spatial-chunks.v1.json"
COORDINATE_FRAME = "three-y-up-x-east-z-south"
CHUNK_SIZE_METERS = 256.0
ROAD_SURFACE_Y = 0.01
GROUND_COVER_Y = 0.0
BUILDING_BASE_Y = 0.0
DEFAULT_BUILDING_HEIGHT_METERS = 4.0
ROAD_UV_REPEAT_METERS = 8.0
BLOCK1_EXCLUSION_MARGIN_METERS = 0.1
RESIDENT_OVERHEAD_BYTES = 256 * 1024
RESIDENT_MULTIPLIER = 4
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_LEDGER_BYTES = 2 * 1024 * 1024
MAX_CHUNK_COUNT = 4096
MAX_CHUNK_ASSET_BYTES = 6 * 1024 * 1024
MAX_CHUNK_RESIDENT_BYTES = 96 * 1024 * 1024
MAX_RESIDENT_CHUNKS = 16
MAX_VISIBLE_TRIANGLES = 150_000
MAX_VISIBLE_DRAW_CALLS = 100
MAX_RESIDENT_SET_BYTES = 8 * 1024 * 1024
ROAD_WIDTHS_METERS = {
    "service": 4.0,
    "residential": 5.0,
    "tertiary": 6.0,
    "unclassified": 5.0,
}
ROAD_DEFAULT_WIDTH_METERS = 5.0
ROAD_MATERIAL = "route_asphalt"
CONCRETE_ROAD_MATERIAL = "route_concrete"
ROAD_MATERIALS = (ROAD_MATERIAL, CONCRETE_ROAD_MATERIAL)
GRASSLAND_MATERIAL = "worldcover_grassland"
TREE_COVER_MATERIAL = "worldcover_tree_cover"
BUILDING_WALL_MATERIAL = "osm_building_walls_estimate"
BUILDING_ROOF_MATERIAL = "osm_building_roof_estimate"
FENCE_MATERIAL = "osm_barrier_fence_estimate"
GATE_POST_MATERIAL = "osm_lift_gate_post_estimate"
ROAD_TRIANGLE_AREA_EPSILON = 1e-8
BLOCK1_CLEARANCE_EPSILON_METERS = 1e-4
SEGMENT_LENGTH_EPSILON = 1e-7
ROUTE_FEATURE_IDS = (
    "cafe-to-gate-3-osm-pedestrian-route",
    "gate-3-to-merapi-court-osm-pedestrian-approach",
)
GATE_FEATURE_ID = "gate-3-entrance-reference"
ROUTE_RETRACE_TOLERANCE_METERS = 0.05

TOOLS_DATA_PATH = REPO_ROOT / "tools" / "data"
sys.path.insert(0, str(TOOLS_DATA_PATH))
from validate_block1_route import validate_collection


Point2 = tuple[float, float]
Point3 = tuple[float, float, float]
Rect = tuple[float, float, float, float]
Triangle2 = tuple[Point2, Point2, Point2]
Triangle3 = tuple[Point3, Point3, Point3]
Segment2 = tuple[Point2, Point2]


@dataclass(frozen=True)
class GroundCoverCell:
    identifier: str
    class_name: str
    ring: tuple[Point2, ...]


@dataclass(frozen=True)
class MappedBuilding:
    identifier: str
    osm_id: int
    tags: tuple[tuple[str, str], ...]
    ring: tuple[Point2, ...]
    height_meters: float
    height_is_estimate: bool
    wall_material: str
    wall_material_is_estimate: bool
    roof_material: str
    roof_material_is_estimate: bool


@dataclass(frozen=True)
class MappedGolfCourse:
    identifier: str
    osm_id: int
    ring: tuple[Point2, ...]


@dataclass
class ChunkGeometry:
    triangles_by_material: dict[str, list[Triangle3]] = field(default_factory=dict)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def local_point(coordinate: list[float]) -> Point2:
    return wgs84_to_local_xz(float(coordinate[1]), float(coordinate[0]))


def line_length(points: list[Point2]) -> float:
    return sum(math.hypot(second[0] - first[0], second[1] - first[1]) for first, second in zip(points, points[1:]))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while True:
            block = source.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def local_outer_ring(feature: dict) -> tuple[Point2, ...]:
    geometry = feature.get("geometry", {})
    coordinates = geometry.get("coordinates")
    if geometry.get("type") != "Polygon" or not isinstance(coordinates, list) or len(coordinates) != 1:
        raise ValueError(f"feature must have one polygon outer ring: {feature.get('id')}")
    ring = coordinates[0]
    points = [local_point(coordinate) for coordinate in ring]
    if len(points) > 1 and math.dist(points[0], points[-1]) <= 1e-9:
        points.pop()
    if len(points) < 3 or abs(signed_area(points)) <= ROAD_TRIANGLE_AREA_EPSILON:
        raise ValueError(f"feature has an invalid polygon outer ring: {feature.get('id')}")
    return tuple(points)


def parse_building_height(tags: dict[str, str], identifier: str) -> tuple[float, bool]:
    height_value = tags.get("height")
    if height_value is not None:
        match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(?:m|meters?)?\s*", height_value, re.IGNORECASE)
        if match is None or float(match.group(1)) <= 0.0:
            raise ValueError(f"building has an invalid OSM height tag: {identifier}")
        return float(match.group(1)), False
    levels_value = tags.get("building:levels")
    if levels_value is not None:
        match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*", levels_value)
        if match is None or float(match.group(1)) <= 0.0:
            raise ValueError(f"building has an invalid OSM level count: {identifier}")
        return float(match.group(1)) * 3.0, True
    return DEFAULT_BUILDING_HEIGHT_METERS, True


def read_mapped_buildings(document: dict) -> list[MappedBuilding]:
    buildings = []
    for feature in sorted(document.get("features", []), key=lambda entry: str(entry.get("id", ""))):
        properties = feature.get("properties", {})
        raw_tags = properties.get("tags", {})
        if not isinstance(raw_tags, dict) or "building" not in raw_tags:
            continue
        identifier = feature.get("id")
        osm_id = properties.get("osm_id")
        if not isinstance(identifier, str) or not isinstance(osm_id, int):
            raise ValueError("mapped building is missing its stable OSM identifier")
        tags = {str(key): str(value) for key, value in raw_tags.items()}
        height_meters, height_is_estimate = parse_building_height(tags, identifier)
        buildings.append(MappedBuilding(
            identifier=identifier,
            osm_id=osm_id,
            tags=tuple(sorted(tags.items())),
            ring=local_outer_ring(feature),
            height_meters=height_meters,
            height_is_estimate=height_is_estimate,
            wall_material=tags.get("building:material", "generic rendered masonry/plaster"),
            wall_material_is_estimate="building:material" not in tags,
            roof_material=tags.get("roof:material", "muted neutral roof finish"),
            roof_material_is_estimate="roof:material" not in tags,
        ))
    return buildings


def read_mapped_golf_courses(document: dict) -> list[MappedGolfCourse]:
    courses = []
    for feature in sorted(document.get("features", []), key=lambda entry: str(entry.get("id", ""))):
        properties = feature.get("properties", {})
        tags = properties.get("tags", {})
        if not isinstance(tags, dict) or tags.get("leisure") != "golf_course":
            continue
        identifier = feature.get("id")
        osm_id = properties.get("osm_id")
        if not isinstance(identifier, str) or not isinstance(osm_id, int):
            raise ValueError("mapped golf course is missing its stable OSM identifier")
        courses.append(MappedGolfCourse(identifier, osm_id, local_outer_ring(feature)))
    return courses


def read_ground_cover_cells(document: dict) -> list[GroundCoverCell]:
    cells = []
    for feature in sorted(document.get("features", []), key=lambda entry: str(entry.get("id", ""))):
        properties = feature.get("properties", {})
        class_name = properties.get("class_name")
        if class_name not in ("grassland", "tree_cover"):
            continue
        identifier = feature.get("id")
        if not isinstance(identifier, str):
            raise ValueError("WorldCover cell is missing its stable raster identifier")
        cells.append(GroundCoverCell(
            identifier=identifier,
            class_name=class_name,
            ring=local_outer_ring(feature),
        ))
    return cells


def cross2(a: Point2, b: Point2, c: Point2) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def point_in_triangle(point: Point2, a: Point2, b: Point2, c: Point2, orientation: float) -> bool:
    return (
        cross2(a, b, point) * orientation >= -ROAD_TRIANGLE_AREA_EPSILON
        and cross2(b, c, point) * orientation >= -ROAD_TRIANGLE_AREA_EPSILON
        and cross2(c, a, point) * orientation >= -ROAD_TRIANGLE_AREA_EPSILON
    )


def triangulate_polygon(ring: tuple[Point2, ...]) -> list[Triangle2]:
    points = list(ring)
    area = signed_area(points)
    if abs(area) <= ROAD_TRIANGLE_AREA_EPSILON:
        raise ValueError("cannot triangulate a degenerate source polygon")
    orientation = 1.0 if area > 0.0 else -1.0
    remaining = list(range(len(points)))
    triangles: list[Triangle2] = []
    while len(remaining) > 3:
        ear_found = False
        for position, current in enumerate(remaining):
            previous = remaining[position - 1]
            following = remaining[(position + 1) % len(remaining)]
            a, b, c = points[previous], points[current], points[following]
            if cross2(a, b, c) * orientation <= ROAD_TRIANGLE_AREA_EPSILON:
                continue
            if any(
                point_in_triangle(points[candidate], a, b, c, orientation)
                for candidate in remaining
                if candidate not in (previous, current, following)
            ):
                continue
            triangles.append((a, b, c))
            del remaining[position]
            ear_found = True
            break
        if not ear_found:
            raise ValueError("source polygon could not be triangulated deterministically")
    triangles.append((points[remaining[0]], points[remaining[1]], points[remaining[2]]))
    return triangles


def point_segment_distance_sq(point: Point2, first: Point2, second: Point2) -> float:
    dx = second[0] - first[0]
    dz = second[1] - first[1]
    length_sq = dx * dx + dz * dz
    if length_sq <= 1e-12:
        return (point[0] - first[0]) ** 2 + (point[1] - first[1]) ** 2
    t = ((point[0] - first[0]) * dx + (point[1] - first[1]) * dz) / length_sq
    t = max(0.0, min(1.0, t))
    nearest_x = first[0] + t * dx
    nearest_z = first[1] + t * dz
    return (point[0] - nearest_x) ** 2 + (point[1] - nearest_z) ** 2


def nearest_road_class(point: Point2, roads: list[tuple[int, str, str, list[Point2]]]) -> tuple[int, str, str, float]:
    best: tuple[float, int, str, str] | None = None
    for osm_id, highway, surface, points in roads:
        distance_sq = min(
            point_segment_distance_sq(point, first, second)
            for first, second in zip(points, points[1:])
        )
        candidate = (distance_sq, osm_id, highway, surface)
        if best is None or candidate < best:
            best = candidate
    if best is None:
        raise ValueError("route width classification has no OSM road centerlines")
    return best[1], best[2], best[3], math.sqrt(best[0])


def route_material(surface: str) -> str:
    return CONCRETE_ROAD_MATERIAL if surface == "concrete" else ROAD_MATERIAL


def route_widths(route_points: list[Point2], road_features: list[dict]) -> tuple[list[float], list[str], dict[str, int], float]:
    roads: list[tuple[int, str, str, list[Point2]]] = []
    for feature in sorted(road_features, key=lambda entry: int(entry["properties"]["osm_id"])):
        properties = feature["properties"]
        coordinates = feature["geometry"].get("coordinates", [])
        points = [local_point(coordinate) for coordinate in coordinates]
        if len(points) < 2:
            continue
        roads.append((int(properties["osm_id"]), str(properties.get("highway", "unknown")), str(properties.get("surface", "")), points))
    if not roads:
        raise ValueError("source has no usable OSM route centerlines")
    widths: list[float] = []
    materials: list[str] = []
    classes: dict[str, int] = {}
    maximum_offset = 0.0
    for first, second in zip(route_points, route_points[1:]):
        midpoint = ((first[0] + second[0]) * 0.5, (first[1] + second[1]) * 0.5)
        _osm_id, highway, surface, offset = nearest_road_class(midpoint, roads)
        if offset > 5.0:
            raise ValueError(f"route point is too far from OSM centerline: {offset:.3f} m")
        widths.append(ROAD_WIDTHS_METERS.get(highway, ROAD_DEFAULT_WIDTH_METERS))
        materials.append(route_material(surface))
        classes[highway] = classes.get(highway, 0) + 1
        maximum_offset = max(maximum_offset, offset)
    return widths, materials, classes, maximum_offset


def route_triangles(points: list[Point2], widths: list[float], materials: list[str]) -> dict[str, list[Triangle2]]:
    if len(points) < 2 or len(widths) != len(points) - 1 or len(materials) != len(widths):
        raise ValueError("route ribbon inputs have inconsistent lengths")
    left, right = route_ribbon_edges(points, widths)
    triangles_by_material: dict[str, list[Triangle2]] = {}
    for index in range(len(points) - 1):
        output = triangles_by_material.setdefault(materials[index], [])
        output.append((left[index], left[index + 1], right[index + 1]))
        output.append((left[index], right[index + 1], right[index]))
    return triangles_by_material


def route_ribbon_edges(points: list[Point2], widths: list[float]) -> tuple[list[Point2], list[Point2]]:
    normals: list[Point2] = []
    for first, second in zip(points, points[1:]):
        dx = second[0] - first[0]
        dz = second[1] - first[1]
        length = math.hypot(dx, dz)
        if length < 0.05:
            raise ValueError("route contains a degenerate segment")
        direction = (dx / length, dz / length)
        normals.append((-direction[1], direction[0]))
    half_widths = [widths[0] * 0.5]
    half_widths.extend((widths[index - 1] + widths[index]) * 0.25 for index in range(1, len(points) - 1))
    half_widths.append(widths[-1] * 0.5)
    left: list[Point2] = []
    right: list[Point2] = []
    for index, point in enumerate(points):
        previous = normals[max(0, index - 1)]
        following = normals[min(index, len(normals) - 1)]
        mx = previous[0] + following[0]
        mz = previous[1] + following[1]
        magnitude = math.hypot(mx, mz)
        if magnitude < 1e-8:
            mx, mz = following
            magnitude = 1.0
        mx /= magnitude
        mz /= magnitude
        denominator = mx * following[0] + mz * following[1]
        if denominator < 0.25:
            mx, mz = following
            denominator = 1.0
        distance = min(half_widths[index] / denominator, half_widths[index] * 2.0)
        left.append((point[0] + mx * distance, point[1] + mz * distance))
        right.append((point[0] - mx * distance, point[1] - mz * distance))
    return left, right


def clip_polygon_to_rect(points: list[Point2], rect: Rect) -> list[Point2]:
    min_x, max_x, min_z, max_z = rect
    polygon = points
    boundaries = (
        (0, min_x, True),
        (0, max_x, False),
        (1, min_z, True),
        (1, max_z, False),
    )
    for axis, boundary, keep_greater in boundaries:
        if not polygon:
            return []
        clipped: list[Point2] = []
        previous = polygon[-1]
        previous_inside = previous[axis] >= boundary if keep_greater else previous[axis] <= boundary
        for current in polygon:
            current_inside = current[axis] >= boundary if keep_greater else current[axis] <= boundary
            if current_inside != previous_inside:
                denominator = current[axis] - previous[axis]
                if abs(denominator) > 1e-12:
                    ratio = (boundary - previous[axis]) / denominator
                    intersection = (
                        previous[0] + ratio * (current[0] - previous[0]),
                        previous[1] + ratio * (current[1] - previous[1]),
                    )
                    clipped.append(intersection)
            if current_inside:
                clipped.append(current)
            previous = current
            previous_inside = current_inside
        polygon = clipped
    cleaned: list[Point2] = []
    for point in polygon:
        if not cleaned or math.hypot(point[0] - cleaned[-1][0], point[1] - cleaned[-1][1]) > 1e-9:
            cleaned.append(point)
    if len(cleaned) > 1 and math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) <= 1e-9:
        cleaned.pop()
    return cleaned


def signed_area(points: list[Point2]) -> float:
    return sum(
        first[0] * second[1] - second[0] * first[1]
        for first, second in zip(points, points[1:] + points[:1])
    ) * 0.5


def tile_rect(cell_x: int, cell_z: int) -> Rect:
    min_x = cell_x * CHUNK_SIZE_METERS
    min_z = cell_z * CHUNK_SIZE_METERS
    return (min_x, min_x + CHUNK_SIZE_METERS, min_z, min_z + CHUNK_SIZE_METERS)


def tile_without_block1(tile: Rect, block1: Rect) -> list[Rect]:
    tile_min_x, tile_max_x, tile_min_z, tile_max_z = tile
    block_min_x, block_max_x, block_min_z, block_max_z = block1
    intersection_min_x = max(tile_min_x, block_min_x)
    intersection_max_x = min(tile_max_x, block_max_x)
    intersection_min_z = max(tile_min_z, block_min_z)
    intersection_max_z = min(tile_max_z, block_max_z)
    if intersection_min_x >= intersection_max_x or intersection_min_z >= intersection_max_z:
        return [tile]
    outside: list[Rect] = []
    if tile_min_x < intersection_min_x:
        outside.append((tile_min_x, intersection_min_x, tile_min_z, tile_max_z))
    if intersection_max_x < tile_max_x:
        outside.append((intersection_max_x, tile_max_x, tile_min_z, tile_max_z))
    if tile_min_z < intersection_min_z:
        outside.append((intersection_min_x, intersection_max_x, tile_min_z, intersection_min_z))
    if intersection_max_z < tile_max_z:
        outside.append((intersection_min_x, intersection_max_x, intersection_max_z, tile_max_z))
    return outside


def cells_for_triangles(triangles: list[tuple[Point2, Point2, Point2]], block1: Rect) -> dict[tuple[int, int], list[tuple[Point2, Point2, Point2]]]:
    cells: dict[tuple[int, int], list[tuple[Point2, Point2, Point2]]] = {}
    for triangle in triangles:
        minimum_x = min(point[0] for point in triangle)
        maximum_x = max(point[0] for point in triangle)
        minimum_z = min(point[1] for point in triangle)
        maximum_z = max(point[1] for point in triangle)
        first_cell_x = math.floor(minimum_x / CHUNK_SIZE_METERS)
        last_cell_x = math.floor(maximum_x / CHUNK_SIZE_METERS)
        first_cell_z = math.floor(minimum_z / CHUNK_SIZE_METERS)
        last_cell_z = math.floor(maximum_z / CHUNK_SIZE_METERS)
        for cell_x in range(first_cell_x, last_cell_x + 1):
            for cell_z in range(first_cell_z, last_cell_z + 1):
                tile = tile_rect(cell_x, cell_z)
                tile_polygon = clip_polygon_to_rect(list(triangle), tile)
                if len(tile_polygon) < 3 or abs(signed_area(tile_polygon)) <= ROAD_TRIANGLE_AREA_EPSILON:
                    continue
                for allowed_rect in tile_without_block1(tile, block1):
                    clipped = clip_polygon_to_rect(tile_polygon, allowed_rect)
                    area = signed_area(clipped) if len(clipped) >= 3 else 0.0
                    if abs(area) <= ROAD_TRIANGLE_AREA_EPSILON:
                        continue
                    if area > 0.0:
                        clipped.reverse()
                    for index in range(1, len(clipped) - 1):
                        output = (clipped[0], clipped[index], clipped[index + 1])
                        if abs(signed_area(list(output))) > ROAD_TRIANGLE_AREA_EPSILON:
                            cells.setdefault((cell_x, cell_z), []).append(output)
    return cells


def add_surface_triangles(
    chunks: dict[tuple[int, int], ChunkGeometry],
    cells: dict[tuple[int, int], list[Triangle2]],
    material: str,
    y: float,
) -> None:
    for cell_key, triangles in sorted(cells.items()):
        chunk = chunks.setdefault(cell_key, ChunkGeometry())
        output = chunk.triangles_by_material.setdefault(material, [])
        for triangle in triangles:
            output.append(tuple((point[0], y, point[1]) for point in triangle))


def building_wall_cells(building: MappedBuilding, block1: Rect) -> dict[tuple[int, int], list[Triangle3]]:
    orientation = 1.0 if signed_area(list(building.ring)) > 0.0 else -1.0
    return wall_cells_for_segments(
        list(zip(building.ring, building.ring[1:] + building.ring[:1])),
        BUILDING_BASE_Y,
        BUILDING_BASE_Y + building.height_meters,
        orientation,
        block1,
    )


def wall_cells_for_segments(
    segments: list[Segment2],
    base_y: float,
    top_y: float,
    orientation: float,
    block1: Rect,
) -> dict[tuple[int, int], list[Triangle3]]:
    cells: dict[tuple[int, int], list[Triangle3]] = {}
    for first, second in segments:
        if math.dist(first, second) < SEGMENT_LENGTH_EPSILON:
            continue
        first_cell_x = math.floor(min(first[0], second[0]) / CHUNK_SIZE_METERS)
        last_cell_x = math.floor(max(first[0], second[0]) / CHUNK_SIZE_METERS)
        first_cell_z = math.floor(min(first[1], second[1]) / CHUNK_SIZE_METERS)
        last_cell_z = math.floor(max(first[1], second[1]) / CHUNK_SIZE_METERS)
        if abs(first[0] - second[0]) < SEGMENT_LENGTH_EPSILON:
            last_cell_x = first_cell_x
        if abs(first[1] - second[1]) < SEGMENT_LENGTH_EPSILON:
            last_cell_z = first_cell_z
        for cell_x in range(first_cell_x, last_cell_x + 1):
            for cell_z in range(first_cell_z, last_cell_z + 1):
                tile = tile_rect(cell_x, cell_z)
                for allowed_rect in tile_without_block1(tile, block1):
                    clipped = clip_segment(first, second, allowed_rect)
                    if clipped is None or math.dist(clipped[0], clipped[1]) < SEGMENT_LENGTH_EPSILON:
                        continue
                    start = (clipped[0][0], base_y, clipped[0][1])
                    end = (clipped[1][0], base_y, clipped[1][1])
                    top_start = (clipped[0][0], top_y, clipped[0][1])
                    top_end = (clipped[1][0], top_y, clipped[1][1])
                    if orientation > 0.0:
                        faces = ((start, top_end, end), (start, top_start, top_end))
                    else:
                        faces = ((start, end, top_end), (start, top_end, top_start))
                    cells.setdefault((cell_x, cell_z), []).extend(faces)
    return cells


def add_barrier_walls(
    chunk_geometry: dict[tuple[int, int], ChunkGeometry],
    barriers: MappedBarriers,
    block1: Rect,
    legacy_block1: Rect,
) -> dict[str, int]:
    if gates_inside(barriers, legacy_block1):
        raise ValueError("mapped lift gate lies inside the Block 1 world, which does not render gates")
    triangle_counts: dict[str, int] = {}
    for material, segments, height in (
        (FENCE_MATERIAL, fence_segments(barriers), FENCE_HEIGHT_ESTIMATE_METERS),
        (GATE_POST_MATERIAL, lift_gate_post_segments(barriers), GATE_POST_HEIGHT_ESTIMATE_METERS),
    ):
        cells = wall_cells_for_segments(segments, 0.0, height, 1.0, block1)
        for cell_key, wall_triangles in sorted(cells.items()):
            validate_wall_clearance(wall_triangles, legacy_block1, material)
            chunk = chunk_geometry.setdefault(cell_key, ChunkGeometry())
            chunk.triangles_by_material.setdefault(material, []).extend(wall_triangles)
        triangle_counts[material] = sum(len(group) for group in cells.values())
    return triangle_counts


def cell_id(cell_x: int, cell_z: int) -> str:
    def axis_label(value: int) -> str:
        return f"{'p' if value >= 0 else 'm'}{abs(value):03d}"

    return f"campsite_x{axis_label(cell_x)}_z{axis_label(cell_z)}"


def mesh_from_3d_triangles(triangles: list[Triangle3], material: str) -> MeshData:
    vertex_indices: dict[tuple[float, ...], int] = {}
    positions: list[Point3] = []
    normals: list[tuple[float, float, float]] = []
    uvs: list[tuple[float, float]] = []
    indices: list[int] = []
    for first, second, third in triangles:
        if material in ROAD_MATERIALS:
            first = tuple(float(np.float32(value)) for value in first)
            second = tuple(float(np.float32(value)) for value in second)
            third = tuple(float(np.float32(value)) for value in third)
            if signed_area([(first[0], first[2]), (second[0], second[2]), (third[0], third[2])]) > 0.0:
                second, third = third, second
        a = np.asarray(second, dtype=np.float64) - np.asarray(first, dtype=np.float64)
        b = np.asarray(third, dtype=np.float64) - np.asarray(first, dtype=np.float64)
        normal = np.cross(a, b)
        length = float(np.linalg.norm(normal))
        if length < 1e-12:
            if material in ROAD_MATERIALS:
                continue
            raise ValueError("generated source geometry contains a degenerate triangle")
        normalized = normal / length
        for point in (first, second, third):
            key = tuple(round(value, 6) for value in (*point, *normalized))
            index = vertex_indices.get(key)
            if index is None:
                index = len(positions)
                vertex_indices[key] = index
                positions.append(point)
                normals.append((float(normalized[0]), float(normalized[1]), float(normalized[2])))
                uvs.append((point[0] / ROAD_UV_REPEAT_METERS, point[2] / ROAD_UV_REPEAT_METERS))
            indices.append(index)
    return MeshData(
        np.asarray(positions, dtype=np.float32),
        np.asarray(normals, dtype=np.float32),
        np.asarray(uvs, dtype=np.float32),
        np.asarray(indices, dtype=np.uint32),
        material=material,
    )


def read_block1_bounds() -> Rect:
    document = read_json(BLOCK1_MANIFEST_PATH)
    world_entries = document.get("world")
    if not isinstance(world_entries, list) or not world_entries:
        raise ValueError("legacy Block 1 manifest has no world entry")
    entry = world_entries[0]
    minimum = entry.get("bbox_min")
    maximum = entry.get("bbox_max")
    if not isinstance(minimum, list) or not isinstance(maximum, list) or len(minimum) != 3 or len(maximum) != 3:
        raise ValueError("legacy Block 1 world bounds are invalid")
    values = [float(value) for value in (minimum[0], maximum[0], minimum[2], maximum[2])]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("legacy Block 1 world bounds contain non-finite coordinates")
    block1 = (values[0], values[1], values[2], values[3])
    if block1[0] >= block1[1] or block1[2] >= block1[3]:
        raise ValueError("legacy Block 1 world bounds are degenerate")
    return block1


def patch_glb_metadata(path: Path, source_metadata: dict, site_hash: str | None = None) -> None:
    contents = path.read_bytes()
    if len(contents) < 28:
        raise ValueError(f"GLB is too small: {path.name}")
    magic, version, total_length = struct.unpack_from("<III", contents, 0)
    json_length, json_type = struct.unpack_from("<II", contents, 12)
    if magic != 0x46546C67 or version != 2 or total_length != len(contents) or json_type != 0x4E4F534A:
        raise ValueError(f"invalid GLB header: {path.name}")
    json_start = 20
    json_end = json_start + json_length
    if json_end + 8 > len(contents):
        raise ValueError(f"invalid GLB JSON chunk length: {path.name}")
    bin_length, bin_type = struct.unpack_from("<II", contents, json_end)
    bin_start = json_end + 8
    bin_end = bin_start + bin_length
    if bin_type != 0x004E4942 or bin_end != len(contents):
        raise ValueError(f"invalid GLB binary chunk: {path.name}")
    document = json.loads(contents[json_start:json_end].decode("utf-8"))
    document["asset"]["copyright"] = "© OpenStreetMap contributors (ODbL-1.0); © ESA WorldCover project 2021 (CC BY 4.0)"
    document["asset"]["extras"] = source_metadata
    if site_hash is not None:
        document["extras"] = {"site_hash": site_hash}
    json_chunk = json.dumps(document, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    json_chunk += b" " * ((-len(json_chunk)) % 4)
    binary_chunk = contents[bin_start:bin_end]
    output = bytearray()
    output.extend(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(json_chunk) + 8 + len(binary_chunk)))
    output.extend(struct.pack("<II", len(json_chunk), 0x4E4F534A))
    output.extend(json_chunk)
    output.extend(struct.pack("<II", len(binary_chunk), 0x004E4942))
    output.extend(binary_chunk)
    path.write_bytes(output)


def read_glb_document(path: Path) -> dict:
    contents = path.read_bytes()
    if len(contents) < 28:
        raise ValueError(f"GLB is too small: {path.name}")
    magic, version, total_length = struct.unpack_from("<III", contents, 0)
    json_length, json_type = struct.unpack_from("<II", contents, 12)
    if magic != 0x46546C67 or version != 2 or total_length != len(contents) or json_type != 0x4E4F534A:
        raise ValueError(f"invalid GLB header: {path.name}")
    json_end = 20 + json_length
    if json_end + 8 > len(contents):
        raise ValueError(f"invalid GLB JSON chunk length: {path.name}")
    document = json.loads(contents[20:json_end].decode("utf-8"))
    if not isinstance(document, dict):
        raise ValueError(f"GLB JSON root is invalid: {path.name}")
    return document


def candidate_block1_ledger_features() -> list[dict]:
    bounds = {
        "minX": BLOCK1_OWNERSHIP_BOUNDS[0],
        "maxX": BLOCK1_OWNERSHIP_BOUNDS[1],
        "minZ": BLOCK1_OWNERSHIP_BOUNDS[2],
        "maxZ": BLOCK1_OWNERSHIP_BOUNDS[3],
    }
    definitions = (
        ("cafe-spawn-respawn", "gameplay_anchor", "Locked gameplay spawn and respawn coordinate retained at local origin", 0),
        ("cafe-shell", "hero_landmark", "Existing PRD cafe shell geometry and placement retained", 0),
        ("cafe-veranda", "hero_landmark", "Existing PRD veranda geometry and placement retained", 0),
        ("basketball-court-apron", "hero_landmark", "Existing PRD court apron geometry and placement retained", 0),
        ("basketball-court-playing-marks", "hero_landmark", "Existing 28 m by 15 m playing marks retained at the locked court anchor", 378),
        ("basketball-court-hoops", "hero_landmark", "Existing gameplay hoop positions retained", 0),
        ("basketball-court-fence-and-gate", "hero_landmark", "Existing court fence and dynamic gate opening retained", 0),
    )
    return [
        {
            "id": identifier,
            "feature_type": feature_type,
            "source": "PRD and existing Block 1 gameplay geometry",
            "source_way": None,
            "source_range": None,
            "owner": ["block1"],
            "status": "visible",
            "reason": reason,
            "width_m": None,
            "width_source": None,
            "clip_bounds": {"block1_owner_xz_m": bounds},
            "unknowns": ["elevation", "site_geometry_accuracy"],
            "elevation_status": "unknown",
            "triangles": {"rendered": triangle_count},
        }
        for identifier, feature_type, reason, triangle_count in definitions
    ]


def candidate_world_entry(output_root: Path, site_hash: str) -> dict:
    path = output_root / "block1.glb"
    if not path.is_file():
        raise ValueError("candidate Block 1 GLB is missing; build_world.py --candidate must run first")
    document = read_glb_document(path)
    extras = document.get("extras")
    if not isinstance(extras, dict) or extras.get("site_hash") != site_hash:
        raise ValueError("candidate Block 1 GLB has a mismatched root extras.site_hash")
    bounds = {
        "minX": BLOCK1_OWNERSHIP_BOUNDS[0],
        "maxX": BLOCK1_OWNERSHIP_BOUNDS[1],
        "minZ": BLOCK1_OWNERSHIP_BOUNDS[2],
        "maxZ": BLOCK1_OWNERSHIP_BOUNDS[3],
    }
    return {
        "id": "block1",
        "file": "public/assets/site-candidate/block1.glb",
        "url": "/assets/site-candidate/block1.glb",
        "assetBytes": path.stat().st_size,
        "bounds": bounds,
        "site_hash": site_hash,
    }


def polygon_ownership_ledger_feature(
    identifier: str,
    feature_type: str,
    source: str,
    source_way: int | None,
    source_triangles: list[Triangle2],
    unknowns: list[str],
) -> dict:
    block1_triangles: list[Triangle2] = []
    district_triangles: list[Triangle2] = []
    for triangle in source_triangles:
        block1_part, district_part = partition_triangle(triangle)
        block1_triangles.extend(block1_part)
        district_triangles.extend(district_part)
    source_area = sum(triangle_area(triangle) for triangle in source_triangles)
    block1_area = sum(triangle_area(triangle) for triangle in block1_triangles)
    district_area = sum(triangle_area(triangle) for triangle in district_triangles)
    if district_area <= ROAD_TRIANGLE_AREA_EPSILON:
        status = "excluded"
        owners = []
        reason = "source polygon is fully inside the Block 1 owner bounds"
    elif block1_area > ROAD_TRIANGLE_AREA_EPSILON:
        status = "clipped"
        owners = ["district_chunks"]
        reason = "source polygon is clipped at the exact Block 1 ownership seam"
    else:
        status = "visible"
        owners = ["district_chunks"]
        reason = "source polygon is rendered by district chunks outside Block 1"
    return {
        "id": identifier,
        "feature_type": feature_type,
        "source": source,
        "source_way": source_way,
        "source_range": None,
        "owner": owners,
        "status": status,
        "reason": reason,
        "width_m": None,
        "width_source": None,
        "clip_bounds": {
            "block1_owner_xz_m": {
                "minX": BLOCK1_OWNERSHIP_BOUNDS[0],
                "maxX": BLOCK1_OWNERSHIP_BOUNDS[1],
                "minZ": BLOCK1_OWNERSHIP_BOUNDS[2],
                "maxZ": BLOCK1_OWNERSHIP_BOUNDS[3],
            },
            "district_owner": "outside_block1_owner_xz_m",
        },
        "unknowns": unknowns,
        "elevation_status": "unknown",
        "triangles": {
            "source": len(source_triangles),
            "block1": len(block1_triangles),
            "district": len(district_triangles),
        },
        "area_m2": {
            "source": round(source_area, 6),
            "block1": round(block1_area, 6),
            "district": round(district_area, 6),
        },
    }


def candidate_ledger(
    road_plan: RoadRenderPlan,
    buildings: list[MappedBuilding],
    ground_cover_cells: list[GroundCoverCell],
    golf_courses: list[MappedGolfCourse],
    source_metadata: dict,
) -> dict:
    road_features, width_mismatches, road_omissions = road_ledger_records(road_plan)
    features = candidate_block1_ledger_features() + road_features
    for building in buildings:
        features.append(polygon_ownership_ledger_feature(
            f"osm-building-{building.osm_id}",
            "building_footprint",
            "OpenStreetMap",
            building.osm_id,
            triangulate_polygon(building.ring),
            ["elevation", "building_height", "building_materials"],
        ))
    for cell in ground_cover_cells:
        feature = polygon_ownership_ledger_feature(
            cell.identifier,
            "ground_cover_cell",
            "ESA WorldCover",
            None,
            triangulate_polygon(cell.ring),
            ["elevation", "individual_vegetation_placement"],
        )
        for field_name in ("source_way", "source_range", "width_m", "width_source", "clip_bounds"):
            feature.pop(field_name)
        features.append(feature)
    for course in golf_courses:
        features.append(polygon_ownership_ledger_feature(
            f"osm-golf-course-{course.osm_id}",
            "golf_course_area",
            "OpenStreetMap",
            course.osm_id,
            triangulate_polygon(course.ring),
            ["elevation", "course_layout", "course_boundary_accuracy"],
        ))
    features.sort(key=lambda feature: (str(feature["feature_type"]), str(feature["id"])))
    omissions = [
        {
            "id": "legacy-synthetic-diagonal-road",
            "source": "legacy Block 1 generator",
            "reason": "the shared compiled road union owns the candidate road surface",
        },
        *road_omissions,
    ]
    sources = [
        {"name": "shared road source", "path": path, "sha256": digest}
        for path, digest in road_plan.source_files
    ]
    sources.extend(
        {"name": "site context source", "path": path, "sha256": digest}
        for path, digest in road_plan.site_context_files
    )
    sources.extend((
        source_metadata["evidenceSources"]["openStreetMapFootprints"],
        source_metadata["evidenceSources"]["esaWorldCover"],
    ))
    return {
        "schema_version": 1,
        "site_hash": road_plan.site_hash,
        "coordinate_frame": road_plan.coordinate_frame,
        "ownership": {
            "block1": {
                "bounds_xz_m": {
                    "minX": BLOCK1_OWNERSHIP_BOUNDS[0],
                    "maxX": BLOCK1_OWNERSHIP_BOUNDS[1],
                    "minZ": BLOCK1_OWNERSHIP_BOUNDS[2],
                    "maxZ": BLOCK1_OWNERSHIP_BOUNDS[3],
                },
                "surface_y_m": CANDIDATE_ROAD_SURFACE_Y,
            },
            "district_chunks": "outside_block1_owner_xz_m",
            "seam_contact": "shared boundary is allowed; positive-area overlap is rejected",
        },
        "sources": sources,
        "width_mismatches": width_mismatches,
        "elevation": {
            "status": "unknown",
            "road_surface_y_modeling_baseline_m": CANDIDATE_ROAD_SURFACE_Y,
            "ground_surface_y_modeling_baseline_m": GROUND_COVER_Y,
            "building_base_y_modeling_baseline_m": BUILDING_BASE_Y,
        },
        "features": features,
        "omissions": omissions,
    }


def mesh_bounds(mesh: MeshData) -> dict[str, float]:
    return {
        "minX": float(np.min(mesh.positions[:, 0])) - 0.01,
        "minZ": float(np.min(mesh.positions[:, 2])) - 0.01,
        "maxX": float(np.max(mesh.positions[:, 0])) + 0.01,
        "maxZ": float(np.max(mesh.positions[:, 2])) + 0.01,
    }


def validate_block1_clearance(
    mesh: MeshData,
    block1: Rect,
    geometry_name: str,
    allow_seam_contact: bool = False,
) -> None:
    min_x, max_x, min_z, max_z = block1
    epsilon = BLOCK1_CLEARANCE_EPSILON_METERS if allow_seam_contact else 0.0
    inside = (
        (mesh.positions[:, 0] > min_x + epsilon)
        & (mesh.positions[:, 0] < max_x - epsilon)
        & (mesh.positions[:, 2] > min_z + epsilon)
        & (mesh.positions[:, 2] < max_z - epsilon)
    )
    if bool(np.any(inside)):
        raise ValueError(f"generated {geometry_name} geometry overlaps the legacy Block 1 world bounds")


def validate_triangles_clearance(triangles: list[Triangle2], block1: Rect, geometry_name: str) -> None:
    for triangle in triangles:
        clipped = clip_polygon_to_rect(list(triangle), block1)
        if len(clipped) >= 3 and abs(signed_area(clipped)) > ROAD_TRIANGLE_AREA_EPSILON:
            raise ValueError(f"generated {geometry_name} triangles cross the legacy Block 1 world bounds")


def validate_wall_clearance(
    triangles: list[Triangle3],
    block1: Rect,
    wall_id: str,
    allow_seam_contact: bool = False,
) -> None:
    min_x, max_x, min_z, max_z = block1
    for triangle in triangles:
        xz_points = [(point[0], point[2]) for point in triangle]
        for first, second in zip(xz_points, xz_points[1:] + xz_points[:1]):
            if math.dist(first, second) < BLOCK1_CLEARANCE_EPSILON_METERS:
                continue
            clipped = clip_segment(first, second, block1)
            if clipped is None or math.dist(clipped[0], clipped[1]) < BLOCK1_CLEARANCE_EPSILON_METERS:
                continue
            midpoint_x = (clipped[0][0] + clipped[1][0]) * 0.5
            midpoint_z = (clipped[0][1] + clipped[1][1]) * 0.5
            epsilon = BLOCK1_CLEARANCE_EPSILON_METERS if allow_seam_contact else 0.0
            if (
                min_x + epsilon < midpoint_x < max_x - epsilon
                and min_z + epsilon < midpoint_z < max_z - epsilon
            ):
                raise ValueError(f"generated wall crosses the legacy Block 1 world bounds: {wall_id}")


def validate_manifest(manifest: dict, candidate: bool = False) -> None:
    if manifest.get("version") != 1 or manifest.get("coordinateFrame") != COORDINATE_FRAME:
        raise ValueError("generated spatial manifest has an unsupported schema")
    if candidate:
        site_hash = manifest.get("site_hash")
        if not isinstance(site_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", site_hash):
            raise ValueError("candidate manifest has an invalid site_hash")
        world = manifest.get("world")
        if not isinstance(world, list) or len(world) != 1:
            raise ValueError("candidate manifest must contain one Block 1 world entry")
        world_entry = world[0]
        if (
            not isinstance(world_entry, dict)
            or world_entry.get("id") != "block1"
            or world_entry.get("url") != "/assets/site-candidate/block1.glb"
            or not isinstance(world_entry.get("assetBytes"), int)
            or world_entry.get("site_hash") != site_hash
        ):
            raise ValueError("candidate manifest has an invalid Block 1 world entry")
        if manifest.get("ledger_url") != "/assets/site-candidate/ledger.json":
            raise ValueError("candidate manifest has an invalid ledger URL")
    origin = manifest.get("originWgs84", {})
    if origin != {"lat": ORIGIN_LAT, "lon": ORIGIN_LON}:
        raise ValueError("generated spatial manifest origin is inconsistent")
    chunks = manifest.get("chunks")
    if not isinstance(chunks, list) or not chunks or len(chunks) > MAX_CHUNK_COUNT:
        raise ValueError("generated spatial manifest has an invalid chunk count")
    identifiers: set[str] = set()
    for chunk in chunks:
        identifier = chunk.get("id")
        url = chunk.get("url")
        bounds = chunk.get("bounds", {})
        if not isinstance(identifier, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}", identifier) or identifier in identifiers:
            raise ValueError(f"generated chunk has an invalid or duplicate id: {identifier}")
        required_prefix = CANDIDATE_OUTPUT_URL_PREFIX if candidate else "/assets/"
        if not isinstance(url, str) or not url.startswith(required_prefix) or not url.endswith(".glb") or len(url) > 256 or "\\" in url or "?" in url or "#" in url:
            raise ValueError(f"generated chunk has an invalid URL: {identifier}")
        if any(segment in (".", "..") for segment in url.split("/")):
            raise ValueError(f"generated chunk URL traverses a directory: {identifier}")
        if not all(isinstance(bounds.get(key), (int, float)) and math.isfinite(bounds[key]) for key in ("minX", "minZ", "maxX", "maxZ")):
            raise ValueError(f"generated chunk has non-finite bounds: {identifier}")
        if bounds["minX"] < -100_000 or bounds["maxX"] > 100_000 or bounds["minZ"] < -100_000 or bounds["maxZ"] > 100_000 or bounds["minX"] >= bounds["maxX"] or bounds["minZ"] >= bounds["maxZ"]:
            raise ValueError(f"generated chunk has invalid bounds: {identifier}")
        if not isinstance(chunk.get("assetBytes"), int) or not 0 < chunk["assetBytes"] <= MAX_CHUNK_ASSET_BYTES:
            raise ValueError(f"generated chunk exceeds the asset byte limit: {identifier}")
        if not isinstance(chunk.get("residentBytes"), int) or not 0 < chunk["residentBytes"] <= MAX_CHUNK_RESIDENT_BYTES:
            raise ValueError(f"generated chunk exceeds the resident byte limit: {identifier}")
        identifiers.add(identifier)
    encoded_length = len(json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8"))
    if encoded_length > MAX_MANIFEST_BYTES:
        raise ValueError("generated spatial manifest exceeds its JSON size budget")


def source_features(document: dict) -> tuple[list[dict], dict, list[dict]]:
    indexed = {feature.get("id"): feature for feature in document.get("features", [])}
    routes = [indexed.get(feature_id) for feature_id in ROUTE_FEATURE_IDS]
    if any(not isinstance(route, dict) or route.get("geometry", {}).get("type") != "LineString" for route in routes):
        raise ValueError("source has no complete Cafe-Gate 3 and Gate 3-court route pair")
    gate = indexed.get(GATE_FEATURE_ID)
    if not isinstance(gate, dict):
        raise ValueError("source has no Gate 3 map reference")
    route_properties = [route.get("properties", {}) for route in routes]
    approach_properties = route_properties[1]
    if approach_properties.get("start_feature_id") != GATE_FEATURE_ID:
        raise ValueError("court approach does not start at the Gate 3 reference")
    court_reference_id = approach_properties.get("target_reference_feature_id")
    if not isinstance(court_reference_id, str) or court_reference_id not in indexed:
        raise ValueError("court approach references a missing court coordinate")
    court_osm_feature_id = approach_properties.get("court_osm_feature_id")
    court_feature = indexed.get(court_osm_feature_id)
    if not isinstance(court_feature, dict) or court_feature.get("properties", {}).get("role") != "osm_basketball_pitch_footprint":
        raise ValueError("court approach references a missing OpenStreetMap basketball pitch")
    route_way_ids = {
        int(value)
        for properties in route_properties
        for value in properties.get("osm_way_ids_in_route_order", [])
    }
    roads = [
        feature
        for feature in document.get("features", [])
        if feature.get("properties", {}).get("role") == "osm_route_road_centerline"
        and int(feature["properties"].get("osm_id", -1)) in route_way_ids
    ]
    road_ids = {int(feature["properties"]["osm_id"]) for feature in roads}
    if not route_way_ids or not route_way_ids.issubset(road_ids):
        raise ValueError("source route references missing OSM road centerlines")
    route_points = [
        [local_point(coordinate) for coordinate in route["geometry"].get("coordinates", [])]
        for route in routes
    ]
    if any(len(points) < 2 for points in route_points):
        raise ValueError("source route contains fewer than two coordinates")
    gate_point = local_point(gate["geometry"]["coordinates"])
    if math.dist(route_points[0][-1], route_points[1][0]) > ROUTE_RETRACE_TOLERANCE_METERS:
        raise ValueError("source route legs do not meet at Gate 3")
    if math.dist(route_points[0][-1], gate_point) > 10.0 or math.dist(route_points[1][0], gate_point) > 10.0:
        raise ValueError("source route legs do not meet the Gate 3 reference")
    return routes, gate, roads


def retraced_prefix_point_count(reference_route: list[Point2], route: list[Point2]) -> int:
    reverse_reference = list(reversed(reference_route))
    count = 0
    for point, reference_point in zip(route, reverse_reference):
        if math.dist(point, reference_point) > ROUTE_RETRACE_TOLERANCE_METERS:
            break
        count += 1
    return count


def route_source_metadata(
    routes: list[dict],
    route_points: list[list[Point2]],
    gate: dict,
    route_geometry_length_meters: float,
    retraced_distance_meters: float,
) -> dict:
    route_evidence = []
    for route, points in zip(routes, route_points):
        properties = route["properties"]
        route_evidence.append({
            "featureId": route["id"],
            "source": properties.get("source"),
            "license": properties.get("license"),
            "profile": properties.get("profile"),
            "distanceMeters": float(properties["router_distance_m"]),
            "durationSeconds": float(properties["router_duration_s"]),
            "geometryLengthMeters": round(line_length(points), 3),
            "maximumCenterlineOffsetMeters": float(properties["max_route_to_osm_centerline_m"]),
            "osmWayIds": [int(value) for value in properties["osm_way_ids_in_route_order"]],
            "roadSnapshotTimestamp": properties.get("osm_road_snapshot_timestamp"),
            "retrievedAtUtc": properties.get("retrieved_at_utc"),
            "startLocationWgs84": properties.get("router_start_location"),
            "endLocationWgs84": properties.get("router_end_location"),
            "startFeatureId": properties.get("start_feature_id"),
            "targetReferenceFeatureId": properties.get("target_reference_feature_id"),
            "screenshotDistanceMeters": properties.get("screenshot_distance_m"),
            "screenshotDurationMinutes": properties.get("screenshot_duration_min"),
            "screenshotRouteLabel": properties.get("screenshot_route_label"),
            "screenshotReference": properties.get("screenshot_reference"),
        })
    gate_properties = gate.get("properties", {})
    gate_coordinates = gate.get("geometry", {}).get("coordinates", [])
    approach_properties = routes[1]["properties"]
    approach_coordinates = routes[1]["geometry"]["coordinates"]
    return {
        "coordinateFrame": COORDINATE_FRAME,
        "originWgs84": {"lat": ORIGIN_LAT, "lon": ORIGIN_LON},
        "routeGeometry": "FOSSGIS routed-foot service using OpenStreetMap data; not Google Maps route geometry",
        "routeEvidence": route_evidence,
        "walkingReferenceDistanceMeters": round(sum(item["distanceMeters"] for item in route_evidence), 3),
        "uniqueRoadCorridorGeometryLengthMeters": round(route_geometry_length_meters, 3),
        "reverseRouteOverlapMeters": round(retraced_distance_meters, 3),
        "roadWidthsEstimatedFromHighwayClass": True,
        "gateReference": {
            "featureId": gate["id"],
            "name": gate_properties.get("name"),
            "source": gate_properties.get("source"),
            "status": gate_properties.get("status"),
            "shortPlusCode": gate_properties.get("short_plus_code"),
            "fullPlusCode": gate_properties.get("full_plus_code"),
            "referenceFullPlusCode": gate_properties.get("reference_full_plus_code"),
            "coordinatesWgs84": gate_coordinates,
        },
        "courtApproach": {
            "featureId": routes[1]["id"],
            "destinationSemantics": approach_properties.get("destination_semantics"),
            "entryStatus": approach_properties.get("court_entry_status"),
            "targetReferenceFeatureId": approach_properties.get("target_reference_feature_id"),
            "courtOsmFeatureId": approach_properties.get("court_osm_feature_id"),
            "endpointOsmWayId": approach_properties.get("router_end_osm_way_id"),
            "endpointSnapDistanceMeters": approach_properties.get("router_end_snap_m"),
            "endpointWgs84": approach_coordinates[-1],
            "accessSearchRadiusMeters": approach_properties.get("court_access_search_radius_m"),
            "accessSnapshotTimestamp": approach_properties.get("court_access_osm_snapshot_timestamp"),
            "entranceOsmIds": approach_properties.get("court_access_entrance_ids", []),
            "barrierOsmIds": approach_properties.get("court_access_barrier_ids", []),
        },
    }


def build(args: argparse.Namespace) -> dict:
    candidate = bool(getattr(args, "candidate", False))
    road_plan = compile_road_render_plan() if candidate else None
    source = read_json(SOURCE_PATH)
    footprints_document = read_json(FOOTPRINTS_PATH)
    worldcover_document = read_json(WORLDCOVER_PATH)
    validation = validate_collection(source)
    routes, gate, roads = source_features(source)
    buildings = read_mapped_buildings(footprints_document)
    golf_courses = read_mapped_golf_courses(footprints_document) if candidate else []
    ground_cover_cells = read_ground_cover_cells(worldcover_document)
    if not buildings:
        raise ValueError("source has no mapped building footprints")
    if candidate and not golf_courses:
        raise ValueError("candidate source has no mapped golf course polygon")
    if not ground_cover_cells:
        raise ValueError("source has no supported grassland or tree-cover cells")
    route_points = [
        [local_point(coordinate) for coordinate in route["geometry"]["coordinates"]]
        for route in routes
    ]
    retraced_point_count = retraced_prefix_point_count(route_points[0], route_points[1])
    retraced_distance = line_length(route_points[1][:retraced_point_count])
    approach_start_index = max(retraced_point_count - 1, 0)
    unique_approach_points = route_points[1][approach_start_index:]
    if len(unique_approach_points) < 2:
        raise ValueError("court approach has no unique road geometry beyond the Cafe-Gate 3 route")
    corridor_paths = [route_points[0], unique_approach_points]
    route_geometry_length = sum(line_length(points) for points in corridor_paths)
    road_classes: dict[str, int] = {}
    road_surface_segment_counts: dict[str, int] = {}
    route_triangles_by_material: dict[str, list[Triangle2]] = {}
    maximum_width_classification_offset = 0.0
    if candidate:
        for edge in road_plan.edges:
            road_classes[edge.road_class] = road_classes.get(edge.road_class, 0) + len(edge.centerline) - 1
    else:
        for points in corridor_paths:
            widths, segment_materials, segment_classes, maximum_offset = route_widths(points, roads)
            for material, material_triangles in route_triangles(points, widths, segment_materials).items():
                route_triangles_by_material.setdefault(material, []).extend(material_triangles)
            maximum_width_classification_offset = max(maximum_width_classification_offset, maximum_offset)
            for highway, count in segment_classes.items():
                road_classes[highway] = road_classes.get(highway, 0) + count
            for material in segment_materials:
                road_surface_segment_counts[material] = road_surface_segment_counts.get(material, 0) + 1
    route_properties = routes[0]["properties"]
    approach_properties = routes[1]["properties"]
    route_lengths = [line_length(points) for points in route_points]
    source_metadata = route_source_metadata(routes, route_points, gate, route_geometry_length, retraced_distance)
    footprint_source = footprints_document.get("metadata", {}).get("source", {})
    worldcover_source = worldcover_document.get("metadata", {}).get("source", {})
    osm_attribution = "© OpenStreetMap contributors"
    worldcover_attribution = "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium"
    cover_class_counts: dict[str, int] = {}
    for feature in worldcover_document.get("features", []):
        class_name = feature.get("properties", {}).get("class_name")
        if isinstance(class_name, str):
            cover_class_counts[class_name] = cover_class_counts.get(class_name, 0) + 1
    height_source_counts = {
        "osm_height_tag": sum(not building.height_is_estimate for building in buildings),
        "levels_based_estimate": sum(
            building.height_is_estimate and "building:levels" in dict(building.tags)
            for building in buildings
        ),
        "default_estimate": sum(
            building.height_is_estimate and "building:levels" not in dict(building.tags)
            for building in buildings
        ),
    }
    source_metadata["evidenceSources"] = {
        "openStreetMapFootprints": {
            "file": FOOTPRINTS_PATH.relative_to(REPO_ROOT).as_posix(),
            "fileSha256": sha256_file(FOOTPRINTS_PATH),
            "attribution": osm_attribution,
            "license": footprint_source.get("license", "ODbL-1.0"),
            "retrievedAtUtc": footprint_source.get("retrieved_at_utc"),
            "snapshotSha256": footprint_source.get("snapshot_sha256"),
        },
        "esaWorldCover": {
            "file": WORLDCOVER_PATH.relative_to(REPO_ROOT).as_posix(),
            "fileSha256": sha256_file(WORLDCOVER_PATH),
            "attribution": worldcover_attribution,
            "license": worldcover_source.get("license", "CC BY 4.0"),
            "doi": worldcover_source.get("doi"),
            "tile": worldcover_source.get("tile"),
            "tileSha256": worldcover_source.get("tile_sha256"),
            "nominalResolutionMeters": worldcover_source.get("nominal_resolution_m"),
        },
    }
    if not candidate:
        street_metadata = read_json(STREET_FEATURES_PATH).get("metadata", {})
        source_metadata["evidenceSources"]["osmStreetDetails"] = {
            "file": STREET_FEATURES_PATH.relative_to(REPO_ROOT).as_posix(),
            "fileSha256": sha256_file(STREET_FEATURES_PATH),
            "attribution": osm_attribution,
            "license": "ODbL-1.0",
            "osmBaseTimestamps": street_metadata.get("osm_base_timestamps"),
        }
    source_metadata["groundCoverModel"] = {
        "sourceResolutionMeters": worldcover_source.get("nominal_resolution_m"),
        "renderedClasses": ["grassland", "tree_cover"],
        "sourceCellCounts": {key: cover_class_counts[key] for key in sorted(cover_class_counts)},
        "selectedSourceCellCount": len(ground_cover_cells),
        "groundYLocalModelingBaselineMeters": GROUND_COVER_Y,
        "individualVegetationPlacement": False,
        "elevationStatus": "unverified; local Y=0 is a modeling baseline, not measured ground elevation",
    }
    source_metadata["buildingMassingModel"] = {
        "sourceFeatureCount": len(buildings),
        "mappedOsmIds": sorted(building.osm_id for building in buildings),
        "heightSourceCounts": height_source_counts,
        "defaultHeightMeters": DEFAULT_BUILDING_HEIGHT_METERS,
        "defaultHeightIsEstimate": True,
        "defaultWallMaterial": "generic rendered masonry/plaster; visual estimate only",
        "defaultRoofMaterial": "muted neutral roof finish; visual estimate only",
        "wallMaterialEstimateCount": sum(building.wall_material_is_estimate for building in buildings),
        "roofMaterialEstimateCount": sum(building.roof_material_is_estimate for building in buildings),
        "baseYLocalModelingBaselineMeters": BUILDING_BASE_Y,
        "elevationStatus": "unverified; base Y=0 is a modeling baseline, not measured ground elevation",
    }
    if candidate:
        source_metadata["mappedGolfCourseAreas"] = {
            "sourceFeatureIds": [course.identifier for course in golf_courses],
            "osmWayIds": [course.osm_id for course in golf_courses],
            "renderedAs": "low green surface beneath WorldCover cells and mapped roads",
            "boundaryStatus": "mapped reference, not independently surveyed",
        }
    if candidate:
        source_metadata["siteHash"] = road_plan.site_hash
        source_metadata["roadRenderNode"] = "district_site_roads"
        source_metadata["roadOwnershipBoundsXZMeters"] = list(BLOCK1_OWNERSHIP_BOUNDS)
        source_metadata["roadSurfaceYModelingBaselineMeters"] = CANDIDATE_ROAD_SURFACE_Y
        source_metadata["roadElevationStatus"] = "unknown; surface Y is a render baseline, not measured ground elevation"
    legacy_block1 = BLOCK1_OWNERSHIP_BOUNDS if candidate else read_block1_bounds()
    block1 = legacy_block1 if candidate else (
        legacy_block1[0] - BLOCK1_EXCLUSION_MARGIN_METERS,
        legacy_block1[1] + BLOCK1_EXCLUSION_MARGIN_METERS,
        legacy_block1[2] - BLOCK1_EXCLUSION_MARGIN_METERS,
        legacy_block1[3] + BLOCK1_EXCLUSION_MARGIN_METERS,
    )
    road_cells_by_material = {}
    if candidate:
        for edge in road_plan.edges:
            material = CONCRETE_ROAD_MATERIAL if edge.surface == "concrete" else ROAD_MATERIAL
            edge_cells = cells_for_triangles(list(edge.district_triangles), block1)
            for cell_key, edge_triangles in edge_cells.items():
                road_cells_by_material.setdefault(material, {}).setdefault(cell_key, []).extend(edge_triangles)
    else:
        for material, material_triangles in route_triangles_by_material.items():
            road_cells_by_material[material] = cells_for_triangles(material_triangles, block1)
    road_cells = {
        cell_key: [triangle for cells in road_cells_by_material.values() for triangle in cells.get(cell_key, [])]
        for cell_key in {key for cells in road_cells_by_material.values() for key in cells}
    }
    if not road_cells:
        raise ValueError("route geometry has no streamed area outside legacy Block 1")
    validate_triangles_clearance(
        [triangle for group in road_cells.values() for triangle in group],
        legacy_block1,
        "road",
    )
    chunk_geometry: dict[tuple[int, int], ChunkGeometry] = {}
    road_surface_y = CANDIDATE_ROAD_SURFACE_Y if candidate else ROAD_SURFACE_Y
    for material, material_cells in road_cells_by_material.items():
        add_surface_triangles(chunk_geometry, material_cells, material, road_surface_y)
    ground_triangles_by_class: dict[str, list[Triangle2]] = {"grassland": [], "tree_cover": []}
    for cell in ground_cover_cells:
        ground_triangles_by_class[cell.class_name].extend(triangulate_polygon(cell.ring))
    golf_course_cells: dict[tuple[int, int], list[Triangle2]] = {}
    for course in golf_courses:
        golf_course_cells_for_feature = cells_for_triangles(triangulate_polygon(course.ring), block1)
        for cell_key, cell_triangles in golf_course_cells_for_feature.items():
            golf_course_cells.setdefault(cell_key, []).extend(cell_triangles)
    validate_triangles_clearance(
        [triangle for group in golf_course_cells.values() for triangle in group],
        legacy_block1,
        "mapped golf course",
    )
    add_surface_triangles(chunk_geometry, golf_course_cells, "osm_golf_course_area", -0.02)
    clipped_ground_by_class: dict[str, dict[tuple[int, int], list[Triangle2]]] = {}
    for class_name in sorted(ground_triangles_by_class):
        clipped = cells_for_triangles(ground_triangles_by_class[class_name], block1)
        validate_triangles_clearance(
            [triangle for group in clipped.values() for triangle in group],
            legacy_block1,
            class_name,
        )
        clipped_ground_by_class[class_name] = clipped
        material = GRASSLAND_MATERIAL if class_name == "grassland" else TREE_COVER_MATERIAL
        add_surface_triangles(chunk_geometry, clipped, material, GROUND_COVER_Y)
    building_roof_triangle_count = 0
    building_wall_triangle_count = 0
    for building in buildings:
        source_triangles = triangulate_polygon(building.ring)
        roof_cells = cells_for_triangles(source_triangles, block1)
        clipped_roof_triangles = [triangle for group in roof_cells.values() for triangle in group]
        validate_triangles_clearance(clipped_roof_triangles, legacy_block1, f"building roof {building.identifier}")
        add_surface_triangles(
            chunk_geometry,
            roof_cells,
            BUILDING_ROOF_MATERIAL,
            BUILDING_BASE_Y + building.height_meters,
        )
        building_roof_triangle_count += len(clipped_roof_triangles)
        wall_cells = building_wall_cells(building, block1)
        for cell_key, wall_triangles in sorted(wall_cells.items()):
            validate_wall_clearance(
                wall_triangles,
                legacy_block1,
                building.identifier,
                allow_seam_contact=candidate,
            )
            chunk = chunk_geometry.setdefault(cell_key, ChunkGeometry())
            chunk.triangles_by_material.setdefault(BUILDING_WALL_MATERIAL, []).extend(wall_triangles)
            building_wall_triangle_count += len(wall_triangles)
    barrier_triangle_counts = {} if candidate else add_barrier_walls(chunk_geometry, read_mapped_barriers(), block1, legacy_block1)
    if not chunk_geometry:
        raise ValueError("source geometry has no streamed area outside legacy Block 1")
    requested_output_root = getattr(args, "output_dir", None)
    if candidate and requested_output_root is not None and requested_output_root.resolve() != CANDIDATE_OUTPUT_ROOT.resolve():
        raise ValueError("candidate output is fixed under public/assets/site-candidate")
    output_root = (CANDIDATE_OUTPUT_ROOT if candidate else requested_output_root or OUTPUT_ROOT).resolve()
    output_url_prefix = CANDIDATE_OUTPUT_URL_PREFIX if candidate else OUTPUT_URL_PREFIX
    chunk_dir = output_root / "chunks"
    chunk_dir.mkdir(parents=True, exist_ok=True)
    descriptors: list[dict] = []
    chunk_stats: list[dict] = []
    total_triangles = 0
    estimated_surface_area = 0.0
    ground_cover_area = 0.0
    for class_triangles in clipped_ground_by_class.values():
        for clipped_triangles in class_triangles.values():
            ground_cover_area += sum(abs(signed_area(list(triangle))) for triangle in clipped_triangles)
    material_specs = {
        ROAD_MATERIAL: PbrMaterial(name=ROAD_MATERIAL, base_color_factor=(0.18, 0.19, 0.20, 1.0), metallic_factor=0.0, roughness_factor=0.94),
        GRASSLAND_MATERIAL: PbrMaterial(name=GRASSLAND_MATERIAL, base_color_factor=(0.29, 0.43, 0.19, 1.0), metallic_factor=0.0, roughness_factor=0.98),
        TREE_COVER_MATERIAL: PbrMaterial(name=TREE_COVER_MATERIAL, base_color_factor=(0.14, 0.29, 0.15, 1.0), metallic_factor=0.0, roughness_factor=0.98),
        "osm_golf_course_area": PbrMaterial(name="osm_golf_course_area", base_color_factor=(0.25, 0.39, 0.17, 1.0), metallic_factor=0.0, roughness_factor=0.98),
        BUILDING_WALL_MATERIAL: PbrMaterial(name=BUILDING_WALL_MATERIAL, base_color_factor=(0.57, 0.53, 0.45, 1.0), metallic_factor=0.0, roughness_factor=0.9),
        BUILDING_ROOF_MATERIAL: PbrMaterial(name=BUILDING_ROOF_MATERIAL, base_color_factor=(0.24, 0.26, 0.27, 1.0), metallic_factor=0.0, roughness_factor=0.88),
        CONCRETE_ROAD_MATERIAL: PbrMaterial(
            name=CONCRETE_ROAD_MATERIAL,
            base_color_factor=(0.48, 0.47, 0.43, 1.0),
            metallic_factor=0.0,
            roughness_factor=0.9,
        ),
        FENCE_MATERIAL: PbrMaterial(
            name=FENCE_MATERIAL,
            base_color_factor=(0.42, 0.44, 0.43, 0.35),
            metallic_factor=0.3,
            roughness_factor=0.5,
            alpha_mode="BLEND",
            double_sided=True,
        ),
        GATE_POST_MATERIAL: PbrMaterial(
            name=GATE_POST_MATERIAL,
            base_color_factor=(0.20, 0.21, 0.21, 1.0),
            metallic_factor=0.3,
            roughness_factor=0.6,
            double_sided=True,
        ),
    }
    for (cell_x, cell_z), geometry in sorted(chunk_geometry.items()):
        identifier = cell_id(cell_x, cell_z)
        meshes = []
        builder = GlbBuilder(identifier)
        for material in sorted(geometry.triangles_by_material):
            mesh = mesh_from_3d_triangles(geometry.triangles_by_material[material], material)
            if len(mesh.indices) == 0:
                continue
            validate_block1_clearance(mesh, legacy_block1, material, allow_seam_contact=candidate)
            builder.add_material(material_specs[material])
            node_name = "district_site_roads" if candidate and material in ROAD_MATERIALS else f"campsite_{material}"
            builder.add_static_mesh(node_name, [mesh])
            meshes.append(mesh)
        if not meshes:
            continue
        output_path = chunk_dir / f"{identifier}.glb"
        stats = builder.write(output_path)
        patch_glb_metadata(output_path, source_metadata, road_plan.site_hash if candidate else None)
        asset_bytes = output_path.stat().st_size
        resident_bytes = math.ceil(asset_bytes * RESIDENT_MULTIPLIER + RESIDENT_OVERHEAD_BYTES)
        mesh_bounds_list = [mesh_bounds(mesh) for mesh in meshes]
        bounds = {
            "minX": min(item["minX"] for item in mesh_bounds_list),
            "minZ": min(item["minZ"] for item in mesh_bounds_list),
            "maxX": max(item["maxX"] for item in mesh_bounds_list),
            "maxZ": max(item["maxZ"] for item in mesh_bounds_list),
        }
        draw_calls = len(meshes)
        descriptor = {
            "id": identifier,
            "url": f"{output_url_prefix}/{identifier}.glb",
            "bounds": bounds,
            "assetBytes": asset_bytes,
            "residentBytes": resident_bytes,
        }
        descriptors.append(descriptor)
        chunk_stats.append({
            "id": identifier,
            "assetBytes": asset_bytes,
            "residentBytes": resident_bytes,
            "triangles": int(stats["tris"]),
            "drawCalls": draw_calls,
            "vertices": sum(len(mesh.positions) for mesh in meshes),
            "materials": sorted(geometry.triangles_by_material),
            "bounds": bounds,
        })
        total_triangles += int(stats["tris"])
        estimated_surface_area += sum(
            abs(signed_area([(point[0], point[2]) for point in triangle]))
            for material in ROAD_MATERIALS
            for triangle in geometry.triangles_by_material.get(material, [])
        )
        if asset_bytes > MAX_CHUNK_ASSET_BYTES:
            raise ValueError(f"generated chunk exceeds the asset byte limit: {identifier}")
        if resident_bytes > MAX_CHUNK_RESIDENT_BYTES:
            raise ValueError(f"generated chunk exceeds the resident byte limit: {identifier}")
    manifest = {
        "version": 1,
        "coordinateFrame": COORDINATE_FRAME,
        "originWgs84": {"lat": ORIGIN_LAT, "lon": ORIGIN_LON},
        "chunks": descriptors,
    }
    ledger = None
    if candidate:
        manifest.update({
            "site_hash": road_plan.site_hash,
            "world": [candidate_world_entry(output_root, road_plan.site_hash)],
            "ledger_url": "/assets/site-candidate/ledger.json",
        })
        ledger = candidate_ledger(road_plan, buildings, ground_cover_cells, golf_courses, source_metadata)
    validate_manifest(manifest, candidate=candidate)
    manifest_path = output_root / MANIFEST_NAME
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if len(manifest_bytes) > MAX_MANIFEST_BYTES:
        raise ValueError("generated spatial manifest exceeds its JSON size budget")
    ledger_path = output_root / "ledger.json" if candidate else None
    ledger_bytes = None
    if ledger is not None:
        ledger_bytes = (json.dumps(ledger, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
        if len(ledger_bytes) > MAX_LEDGER_BYTES:
            raise ValueError("generated candidate feature ledger exceeds its JSON size budget")
    largest_chunks = sorted(chunk_stats, key=lambda item: (-item["triangles"], item["id"]))[:MAX_RESIDENT_CHUNKS]
    max_resident_triangles = sum(item["triangles"] for item in largest_chunks)
    largest_draw_call_chunks = sorted(chunk_stats, key=lambda item: (-item["drawCalls"], item["id"]))[:MAX_RESIDENT_CHUNKS]
    max_resident_draw_calls = sum(item["drawCalls"] for item in largest_draw_call_chunks)
    largest_resident_chunks = sorted(chunk_stats, key=lambda item: (-item["residentBytes"], item["id"]))[:MAX_RESIDENT_CHUNKS]
    max_resident_set_bytes = sum(item["residentBytes"] for item in largest_resident_chunks)
    if max_resident_triangles > MAX_VISIBLE_TRIANGLES:
        raise ValueError("largest resident chunk set exceeds the visible triangle budget")
    if max_resident_draw_calls >= MAX_VISIBLE_DRAW_CALLS:
        raise ValueError("largest resident chunk set must stay below the visible draw-call limit")
    if max_resident_set_bytes > MAX_RESIDENT_SET_BYTES:
        raise ValueError("largest resident chunk set exceeds the runtime resident-byte budget")
    manifest_path.write_bytes(manifest_bytes)
    if ledger_path is not None and ledger_bytes is not None:
        ledger_path.write_bytes(ledger_bytes)
    expected_chunk_names = {f"{item['id']}.glb" for item in descriptors}
    generated_chunk_pattern = re.compile(r"^campsite_x[pm]\d{3}_z[pm]\d{3}\.glb$")
    if not candidate:
        for stale_path in sorted(chunk_dir.iterdir()):
            if stale_path.is_file() and generated_chunk_pattern.fullmatch(stale_path.name) and stale_path.name not in expected_chunk_names:
                stale_path.unlink()
    report = {
        "manifest": str(manifest_path),
        **({"site_hash": road_plan.site_hash, "ledger": str(ledger_path), "ledgerBytes": len(ledger_bytes or b"")} if candidate else {}),
        "source": {
            "file": str(SOURCE_PATH),
            "routeSource": route_properties.get("source"),
            "routeDistanceMeters": float(route_properties["router_distance_m"]),
            "routeGeometryLengthMeters": round(route_lengths[0], 3),
            "routeDurationMinutes": round(float(route_properties["router_duration_s"]) / 60.0, 3),
            "routePointCount": len(route_points[0]),
            "routeWayCount": len(route_properties["osm_way_ids_in_route_order"]),
            "routeMaximumCenterlineOffsetMeters": float(route_properties["max_route_to_osm_centerline_m"]),
            "approachSource": approach_properties.get("source"),
            "approachDistanceMeters": float(approach_properties["router_distance_m"]),
            "approachGeometryLengthMeters": round(route_lengths[1], 3),
            "approachDurationMinutes": round(float(approach_properties["router_duration_s"]) / 60.0, 3),
            "approachPointCount": len(route_points[1]),
            "approachWayCount": len(approach_properties["osm_way_ids_in_route_order"]),
            "approachMaximumCenterlineOffsetMeters": float(approach_properties["max_route_to_osm_centerline_m"]),
            "combinedWalkingReferenceDistanceMeters": source_metadata["walkingReferenceDistanceMeters"],
            "reverseRouteOverlapMeters": source_metadata["reverseRouteOverlapMeters"],
            "uniqueRoadCorridorGeometryLengthMeters": source_metadata["uniqueRoadCorridorGeometryLengthMeters"],
            "routeIsGoogleMapsGeometry": False,
            "gateReferenceStatus": gate.get("properties", {}).get("status"),
            "gateReferenceCoordinatesWgs84": gate.get("geometry", {}).get("coordinates"),
            "courtEntryStatus": approach_properties.get("court_entry_status"),
            "courtApproachEndpointWgs84": routes[1]["geometry"]["coordinates"][-1],
            "horizontalAccuracy": "not stated by OSM or Plus Code source",
            "validator": validation,
            "footprintsFile": FOOTPRINTS_PATH.relative_to(REPO_ROOT).as_posix(),
            "footprintsFileSha256": source_metadata["evidenceSources"]["openStreetMapFootprints"]["fileSha256"],
            "worldCoverFile": WORLDCOVER_PATH.relative_to(REPO_ROOT).as_posix(),
            "worldCoverFileSha256": source_metadata["evidenceSources"]["esaWorldCover"]["fileSha256"],
            "mappedBuildingCount": len(buildings),
            "groundCoverCellCounts": {key: cover_class_counts[key] for key in sorted(cover_class_counts)},
            "selectedGroundCoverCellCount": len(ground_cover_cells),
            "mappedGolfCourseCount": len(golf_courses),
        },
        "estimates": {
            "roadWidthsMetersByHighwayClass": {
                key: (
                    CANDIDATE_ROAD_WIDTHS_METERS.get(key, CANDIDATE_ROAD_DEFAULT_WIDTH_METERS)
                    if candidate
                    else ROAD_WIDTHS_METERS.get(key, ROAD_DEFAULT_WIDTH_METERS)
                )
                for key in sorted(road_classes)
            },
            "roadDefaultWidthMeters": (
                CANDIDATE_ROAD_DEFAULT_WIDTH_METERS if candidate else ROAD_DEFAULT_WIDTH_METERS
            ),
            "roadSegmentCountByHighwayClass": {key: road_classes[key] for key in sorted(road_classes)},
            "roadSegmentCountBySurfaceMaterial": {key: road_surface_segment_counts[key] for key in sorted(road_surface_segment_counts)},
            "barrierHeightsAreEstimates": True,
            "fenceHeightMeters": FENCE_HEIGHT_ESTIMATE_METERS,
            "liftGatePostHeightMeters": GATE_POST_HEIGHT_ESTIMATE_METERS,
            "widthClassificationMaximumCenterlineOffsetMeters": round(maximum_width_classification_offset, 3),
            "groundCoverYLocalModelingBaselineMeters": GROUND_COVER_Y,
            "buildingBaseYLocalModelingBaselineMeters": BUILDING_BASE_Y,
            "elevationMeters": "unverified; local Y values are modeling baselines, not measured ground elevations",
            "buildingHeightDefaultMeters": DEFAULT_BUILDING_HEIGHT_METERS,
            "buildingHeightDefaultIsEstimate": True,
            "buildingHeightSourceCounts": height_source_counts,
            "buildingWallMaterialDefault": "generic rendered masonry/plaster; visual estimate only",
            "buildingRoofMaterialDefault": "muted neutral roof finish; visual estimate only",
            "buildingMaterialsAreEstimates": True,
            "residentBytesFormula": f"assetBytes * {RESIDENT_MULTIPLIER} + {RESIDENT_OVERHEAD_BYTES} bytes",
        },
        "geometry": {
            "chunkSizeMeters": CHUNK_SIZE_METERS,
            "chunkCount": len(descriptors),
            "roadTriangles": sum(len(group) for group in road_cells.values()),
            "totalTriangles": total_triangles,
            "groundCoverTriangles": sum(
                len(group)
                for class_triangles in clipped_ground_by_class.values()
                for group in class_triangles.values()
            ),
            "mappedGolfCourseTriangles": sum(len(group) for group in golf_course_cells.values()),
            "buildingRoofTriangles": building_roof_triangle_count,
            "buildingWallTriangles": building_wall_triangle_count,
            "mappedBarrierFenceTriangles": barrier_triangle_counts.get(FENCE_MATERIAL, 0),
            "mappedLiftGatePostTriangles": barrier_triangle_counts.get(GATE_POST_MATERIAL, 0),
            "maxResidentSetTriangles": max_resident_triangles,
            "maxResidentSetDrawCalls": max_resident_draw_calls,
            "estimatedRoadSurfaceAreaSquareMeters": round(estimated_surface_area, 3),
            "estimatedGroundCoverSurfaceAreaSquareMeters": round(ground_cover_area, 3),
            "legacyBlock1Bounds": {"minX": legacy_block1[0], "maxX": legacy_block1[1], "minZ": legacy_block1[2], "maxZ": legacy_block1[3]},
            "block1ExclusionMarginMeters": BLOCK1_EXCLUSION_MARGIN_METERS,
            "expandedBlock1ExclusionBounds": {"minX": round(block1[0], 3), "maxX": round(block1[1], 3), "minZ": round(block1[2], 3), "maxZ": round(block1[3], 3)},
            "perChunk": chunk_stats,
        },
        "transfer": {
            "manifestBytes": len(manifest_bytes),
            "totalChunkAssetBytes": sum(item["assetBytes"] for item in chunk_stats),
            "maxChunkAssetBytes": max(item["assetBytes"] for item in chunk_stats),
            "maxChunkAssetLimitBytes": MAX_CHUNK_ASSET_BYTES,
            "maxChunkResidentBytesEstimate": max(item["residentBytes"] for item in chunk_stats),
            "worstCaseResidentSetBytesEstimate": max_resident_set_bytes,
            "runtimeResidentSetLimitBytes": MAX_RESIDENT_SET_BYTES,
            "maxVisibleDrawCallsExclusiveLimit": MAX_VISIBLE_DRAW_CALLS,
            "maxVisibleTrianglesLimit": MAX_VISIBLE_TRIANGLES,
            "residentChunkLimit": MAX_RESIDENT_CHUNKS,
            "manifestLimitBytes": MAX_MANIFEST_BYTES,
        },
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", action="store_true")
    parser.add_argument("--output-dir", type=Path)
    arguments = parser.parse_args()
    if arguments.output_dir is None:
        arguments.output_dir = CANDIDATE_OUTPUT_ROOT if arguments.candidate else OUTPUT_ROOT
    build(arguments)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
