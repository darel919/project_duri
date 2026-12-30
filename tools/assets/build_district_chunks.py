from __future__ import annotations

import argparse
import json
import math
import re
import struct
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from geo_to_local import ORIGIN_LAT, ORIGIN_LON, wgs84_to_local_xz
from gltf_builder import GlbBuilder, MeshData, PbrMaterial


SOURCE_PATH = REPO_ROOT / "tools" / "data" / "block1-geospatial-reference.geojson"
BLOCK1_MANIFEST_PATH = REPO_ROOT / "public" / "assets" / "block1" / "manifest.json"
OUTPUT_ROOT = REPO_ROOT / "public" / "assets" / "district" / "campsite"
OUTPUT_URL_PREFIX = "/assets/district/campsite/chunks"
MANIFEST_NAME = "spatial-chunks.v1.json"
COORDINATE_FRAME = "three-y-up-x-east-z-south"
CHUNK_SIZE_METERS = 256.0
ROAD_SURFACE_Y = 0.01
ROAD_UV_REPEAT_METERS = 8.0
BLOCK1_EXCLUSION_MARGIN_METERS = 0.1
RESIDENT_OVERHEAD_BYTES = 256 * 1024
RESIDENT_MULTIPLIER = 4
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_CHUNK_COUNT = 4096
MAX_CHUNK_ASSET_BYTES = 6 * 1024 * 1024
MAX_CHUNK_RESIDENT_BYTES = 96 * 1024 * 1024
MAX_RESIDENT_CHUNKS = 16
MAX_VISIBLE_TRIANGLES = 150_000
ROAD_WIDTHS_METERS = {
    "service": 4.0,
    "residential": 5.0,
    "tertiary": 6.0,
    "unclassified": 5.0,
}
ROAD_DEFAULT_WIDTH_METERS = 5.0
ROAD_MATERIAL = "route_asphalt"
ROAD_TRIANGLE_AREA_EPSILON = 1e-8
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
Rect = tuple[float, float, float, float]


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def local_point(coordinate: list[float]) -> Point2:
    return wgs84_to_local_xz(float(coordinate[1]), float(coordinate[0]))


def line_length(points: list[Point2]) -> float:
    return sum(math.hypot(second[0] - first[0], second[1] - first[1]) for first, second in zip(points, points[1:]))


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


def nearest_road_class(point: Point2, roads: list[tuple[int, str, list[Point2]]]) -> tuple[int, str, float]:
    best: tuple[float, int, str] | None = None
    for osm_id, highway, points in roads:
        distance_sq = min(
            point_segment_distance_sq(point, first, second)
            for first, second in zip(points, points[1:])
        )
        candidate = (distance_sq, osm_id, highway)
        if best is None or candidate < best:
            best = candidate
    if best is None:
        raise ValueError("route width classification has no OSM road centerlines")
    return best[1], best[2], math.sqrt(best[0])


def route_widths(route_points: list[Point2], road_features: list[dict]) -> tuple[list[float], dict[str, int], float]:
    roads: list[tuple[int, str, list[Point2]]] = []
    for feature in sorted(road_features, key=lambda entry: int(entry["properties"]["osm_id"])):
        properties = feature["properties"]
        coordinates = feature["geometry"].get("coordinates", [])
        points = [local_point(coordinate) for coordinate in coordinates]
        if len(points) < 2:
            continue
        roads.append((int(properties["osm_id"]), str(properties.get("highway", "unknown")), points))
    if not roads:
        raise ValueError("source has no usable OSM route centerlines")
    widths: list[float] = []
    classes: dict[str, int] = {}
    maximum_offset = 0.0
    for first, second in zip(route_points, route_points[1:]):
        midpoint = ((first[0] + second[0]) * 0.5, (first[1] + second[1]) * 0.5)
        _osm_id, highway, offset = nearest_road_class(midpoint, roads)
        if offset > 5.0:
            raise ValueError(f"route point is too far from OSM centerline: {offset:.3f} m")
        width = ROAD_WIDTHS_METERS.get(highway, ROAD_DEFAULT_WIDTH_METERS)
        widths.append(width)
        classes[highway] = classes.get(highway, 0) + 1
        maximum_offset = max(maximum_offset, offset)
    return widths, classes, maximum_offset


def route_triangles(points: list[Point2], widths: list[float]) -> list[tuple[Point2, Point2, Point2]]:
    if len(points) < 2 or len(widths) != len(points) - 1:
        raise ValueError("route ribbon inputs have inconsistent lengths")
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
    triangles: list[tuple[Point2, Point2, Point2]] = []
    for index in range(len(points) - 1):
        triangles.append((left[index], left[index + 1], right[index + 1]))
        triangles.append((left[index], right[index + 1], right[index]))
    return triangles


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


def cell_id(cell_x: int, cell_z: int) -> str:
    def axis_label(value: int) -> str:
        return f"{'p' if value >= 0 else 'm'}{abs(value):03d}"

    return f"campsite_x{axis_label(cell_x)}_z{axis_label(cell_z)}"


def mesh_from_triangles(triangles: list[tuple[Point2, Point2, Point2]]) -> MeshData:
    flattened = [point for triangle in triangles for point in triangle]
    positions = np.asarray([(x, ROAD_SURFACE_Y, z) for x, z in flattened], dtype=np.float32)
    normals = np.tile(np.asarray([[0.0, 1.0, 0.0]], dtype=np.float32), (len(flattened), 1))
    uvs = np.asarray([(x / ROAD_UV_REPEAT_METERS, z / ROAD_UV_REPEAT_METERS) for x, z in flattened], dtype=np.float32)
    indices = np.arange(len(flattened), dtype=np.uint32)
    return MeshData(positions, normals, uvs, indices, material=ROAD_MATERIAL)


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


def patch_glb_metadata(path: Path, source_metadata: dict) -> None:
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
    document["asset"]["copyright"] = "OpenStreetMap contributors; ODbL-1.0"
    document["asset"]["extras"] = source_metadata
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


def mesh_bounds(mesh: MeshData) -> dict[str, float]:
    return {
        "minX": float(np.min(mesh.positions[:, 0])) - 0.01,
        "minZ": float(np.min(mesh.positions[:, 2])) - 0.01,
        "maxX": float(np.max(mesh.positions[:, 0])) + 0.01,
        "maxZ": float(np.max(mesh.positions[:, 2])) + 0.01,
    }


def validate_block1_clearance(mesh: MeshData, block1: Rect) -> None:
    min_x, max_x, min_z, max_z = block1
    inside = (
        (mesh.positions[:, 0] >= min_x)
        & (mesh.positions[:, 0] <= max_x)
        & (mesh.positions[:, 2] >= min_z)
        & (mesh.positions[:, 2] <= max_z)
    )
    if bool(np.any(inside)):
        raise ValueError("generated road geometry overlaps the legacy Block 1 world bounds")


def validate_manifest(manifest: dict) -> None:
    if manifest.get("version") != 1 or manifest.get("coordinateFrame") != COORDINATE_FRAME:
        raise ValueError("generated spatial manifest has an unsupported schema")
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
        if not isinstance(url, str) or not url.startswith("/assets/") or not url.endswith(".glb") or len(url) > 256 or "\\" in url or "?" in url or "#" in url:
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
    source = read_json(SOURCE_PATH)
    validation = validate_collection(source)
    routes, gate, roads = source_features(source)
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
    triangles: list[tuple[Point2, Point2, Point2]] = []
    road_classes: dict[str, int] = {}
    maximum_width_classification_offset = 0.0
    for points in corridor_paths:
        widths, segment_classes, maximum_offset = route_widths(points, roads)
        triangles.extend(route_triangles(points, widths))
        maximum_width_classification_offset = max(maximum_width_classification_offset, maximum_offset)
        for highway, count in segment_classes.items():
            road_classes[highway] = road_classes.get(highway, 0) + count
    route_properties = routes[0]["properties"]
    approach_properties = routes[1]["properties"]
    route_lengths = [line_length(points) for points in route_points]
    source_metadata = route_source_metadata(routes, route_points, gate, route_geometry_length, retraced_distance)
    legacy_block1 = read_block1_bounds()
    block1 = (
        legacy_block1[0] - BLOCK1_EXCLUSION_MARGIN_METERS,
        legacy_block1[1] + BLOCK1_EXCLUSION_MARGIN_METERS,
        legacy_block1[2] - BLOCK1_EXCLUSION_MARGIN_METERS,
        legacy_block1[3] + BLOCK1_EXCLUSION_MARGIN_METERS,
    )
    cell_triangles = cells_for_triangles(triangles, block1)
    if not cell_triangles:
        raise ValueError("route geometry has no streamed area outside legacy Block 1")
    output_root = args.output_dir.resolve()
    chunk_dir = output_root / "chunks"
    chunk_dir.mkdir(parents=True, exist_ok=True)
    descriptors: list[dict] = []
    chunk_stats: list[dict] = []
    all_triangles = 0
    estimated_surface_area = 0.0
    for (cell_x, cell_z), clipped_triangles in sorted(cell_triangles.items()):
        identifier = cell_id(cell_x, cell_z)
        mesh = mesh_from_triangles(clipped_triangles)
        validate_block1_clearance(mesh, legacy_block1)
        builder = GlbBuilder(identifier)
        builder.add_material(PbrMaterial(name=ROAD_MATERIAL, base_color_factor=(0.18, 0.19, 0.20, 1.0), metallic_factor=0.0, roughness_factor=0.94))
        builder.add_static_mesh("osm_route_road_surface", [mesh])
        output_path = chunk_dir / f"{identifier}.glb"
        stats = builder.write(output_path)
        patch_glb_metadata(output_path, source_metadata)
        asset_bytes = output_path.stat().st_size
        resident_bytes = math.ceil(asset_bytes * RESIDENT_MULTIPLIER + RESIDENT_OVERHEAD_BYTES)
        bounds = mesh_bounds(mesh)
        descriptor = {
            "id": identifier,
            "url": f"{OUTPUT_URL_PREFIX}/{identifier}.glb",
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
            "vertices": int(len(mesh.positions)),
            "bounds": bounds,
        })
        all_triangles += int(stats["tris"])
        for triangle in clipped_triangles:
            estimated_surface_area += abs(signed_area(list(triangle)))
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
    validate_manifest(manifest)
    manifest_path = output_root / MANIFEST_NAME
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if len(manifest_bytes) > MAX_MANIFEST_BYTES:
        raise ValueError("generated spatial manifest exceeds its JSON size budget")
    manifest_path.write_bytes(manifest_bytes)
    largest_chunks = sorted(chunk_stats, key=lambda item: (-item["triangles"], item["id"]))[:MAX_RESIDENT_CHUNKS]
    max_resident_triangles = sum(item["triangles"] for item in largest_chunks)
    largest_resident_chunks = sorted(chunk_stats, key=lambda item: (-item["residentBytes"], item["id"]))[:MAX_RESIDENT_CHUNKS]
    max_resident_set_bytes = sum(item["residentBytes"] for item in largest_resident_chunks)
    if max_resident_triangles > MAX_VISIBLE_TRIANGLES:
        raise ValueError("largest resident chunk set exceeds the visible triangle budget")
    report = {
        "manifest": str(manifest_path),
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
        },
        "estimates": {
            "roadWidthsMetersByHighwayClass": {key: ROAD_WIDTHS_METERS.get(key, ROAD_DEFAULT_WIDTH_METERS) for key in sorted(road_classes)},
            "roadDefaultWidthMeters": ROAD_DEFAULT_WIDTH_METERS,
            "roadSegmentCountByHighwayClass": {key: road_classes[key] for key in sorted(road_classes)},
            "widthClassificationMaximumCenterlineOffsetMeters": round(maximum_width_classification_offset, 3),
            "elevationMeters": "not provided; road surface emitted at local y=0.01 m",
            "residentBytesFormula": f"assetBytes * {RESIDENT_MULTIPLIER} + {RESIDENT_OVERHEAD_BYTES} bytes",
        },
        "geometry": {
            "chunkSizeMeters": CHUNK_SIZE_METERS,
            "chunkCount": len(descriptors),
            "roadTriangles": all_triangles,
            "maxResidentSetTriangles": max_resident_triangles,
            "estimatedRoadSurfaceAreaSquareMeters": round(estimated_surface_area, 3),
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
            "residentChunkLimit": MAX_RESIDENT_CHUNKS,
            "manifestLimitBytes": MAX_MANIFEST_BYTES,
        },
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_ROOT)
    arguments = parser.parse_args()
    build(arguments)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
