from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

if __package__:
    from .geo_to_local import wgs84_to_local_xz
else:
    from geo_to_local import wgs84_to_local_xz


REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = REPO_ROOT / "tools" / "data" / "block1-geospatial-reference.geojson"
SITE_SNAPSHOT_PATH = REPO_ROOT / "docs" / "evidence" / "block1-site" / "site-footprints.geojson"
SCHEMA_VERSION = 2
GENERATOR_REVISION = "site-road-compiler-v2"
COORDINATE_FRAME = "three-y-up-x-east-z-south"
ROAD_ROLE = "osm_route_road_centerline"
ROAD_WIDTHS_METERS = {
    "service": 4.0,
    "residential": 5.0,
    "tertiary": 6.0,
    "unclassified": 5.0,
    "footway": 1.6,
}
ROAD_DEFAULT_WIDTH_METERS = 5.0
MIN_SEGMENT_LENGTH_METERS = 0.05
NODE_SNAP_TOLERANCE_METERS = 0.05
TRIANGLE_AREA_EPSILON = 1e-8
CAFE_SAFE_ZONE_HALF_EXTENTS_M = (3.25, 8.0)
CAFE_SAFE_ZONE_COS_Y = 0.41368353
CAFE_SAFE_ZONE_SIN_Y = -0.9104208
COURT_HALF_EXTENTS_M = (17.0, 11.0)


def _finite_number(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label} must be finite")
    return number


def _local_centerline(feature: dict[str, Any]) -> list[tuple[float, float]]:
    geometry = feature.get("geometry")
    if not isinstance(geometry, dict) or geometry.get("type") != "LineString":
        raise ValueError(f"road feature {feature.get('id')} is not a LineString")
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        raise ValueError(f"road feature {feature.get('id')} has fewer than two points")
    points = []
    for index, coordinate in enumerate(coordinates):
        if not isinstance(coordinate, list) or len(coordinate) < 2:
            raise ValueError(f"road feature {feature.get('id')} point {index} is invalid")
        lon = _finite_number(coordinate[0], f"road feature {feature.get('id')} longitude")
        lat = _finite_number(coordinate[1], f"road feature {feature.get('id')} latitude")
        if not -180.0 <= lon <= 180.0 or not -90.0 <= lat <= 90.0:
            raise ValueError(f"road feature {feature.get('id')} point {index} is outside WGS84")
        point = wgs84_to_local_xz(lat, lon)
        if not all(math.isfinite(value) for value in point):
            raise ValueError(f"road feature {feature.get('id')} point {index} is non-finite")
        points.append(point)
    for index, (first, second) in enumerate(zip(points, points[1:])):
        if math.dist(first, second) < MIN_SEGMENT_LENGTH_METERS:
            raise ValueError(f"road feature {feature.get('id')} segment {index} is degenerate")
    return points


def _cross(first: tuple[float, float], second: tuple[float, float]) -> float:
    return first[0] * second[1] - first[1] * second[0]


def _triangle_area(triangle: tuple[tuple[float, float], ...]) -> float:
    first, second, third = triangle
    return abs(_cross((second[0] - first[0], second[1] - first[1]), (third[0] - first[0], third[1] - first[1]))) * 0.5


def _triangle(
    first: tuple[float, float],
    second: tuple[float, float],
    third: tuple[float, float],
) -> list[list[float]] | None:
    points = (first, second, third)
    if _triangle_area(points) <= TRIANGLE_AREA_EPSILON:
        return None
    if _cross((second[0] - first[0], second[1] - first[1]), (third[0] - first[0], third[1] - first[1])) < 0.0:
        points = (first, third, second)
    return [[point[0], point[1]] for point in points]


def _segment_triangles(
    first: tuple[float, float],
    second: tuple[float, float],
    first_half_width: float,
    second_half_width: float,
) -> list[list[list[float]]]:
    dx = second[0] - first[0]
    dz = second[1] - first[1]
    length = math.hypot(dx, dz)
    unit_normal = (-dz / length, dx / length)
    first_offset = (unit_normal[0] * first_half_width, unit_normal[1] * first_half_width)
    second_offset = (unit_normal[0] * second_half_width, unit_normal[1] * second_half_width)
    first_left = (first[0] + first_offset[0], first[1] + first_offset[1])
    second_left = (second[0] + second_offset[0], second[1] + second_offset[1])
    second_right = (second[0] - second_offset[0], second[1] - second_offset[1])
    first_right = (first[0] - first_offset[0], first[1] - first_offset[1])
    raw = (
        (first_left, second_left, second_right),
        (first_left, second_right, first_right),
    )
    return [triangle for points in raw if (triangle := _triangle(*points)) is not None]


def _join_triangles(
    vertex: tuple[float, float],
    previous: tuple[float, float],
    following: tuple[float, float],
    half_width: float,
) -> list[list[list[float]]]:
    previous_length = math.hypot(previous[0] - vertex[0], previous[1] - vertex[1])
    following_length = math.hypot(following[0] - vertex[0], following[1] - vertex[1])
    previous_normal = (
        -(vertex[1] - previous[1]) / previous_length,
        (vertex[0] - previous[0]) / previous_length,
    )
    following_normal = (
        -(following[1] - vertex[1]) / following_length,
        (following[0] - vertex[0]) / following_length,
    )
    triangles = []
    for sign in (-1.0, 1.0):
        first_offset = (
            vertex[0] + previous_normal[0] * half_width * sign,
            vertex[1] + previous_normal[1] * half_width * sign,
        )
        second_offset = (
            vertex[0] + following_normal[0] * half_width * sign,
            vertex[1] + following_normal[1] * half_width * sign,
        )
        triangle = _triangle(vertex, first_offset, second_offset)
        if triangle is not None:
            triangles.append(triangle)
    return triangles


def _road_triangles(points: list[tuple[float, float]], width_samples_m: list[float]) -> list[list[list[float]]]:
    triangles = []
    for index, (first, second) in enumerate(zip(points, points[1:])):
        triangles.extend(
            _segment_triangles(
                first,
                second,
                width_samples_m[index] * 0.5,
                width_samples_m[index + 1] * 0.5,
            )
        )
        if index + 2 < len(points):
            triangles.extend(
                _join_triangles(
                    second,
                    first,
                    points[index + 2],
                    width_samples_m[index + 1] * 0.5,
                )
            )
    if not triangles:
        raise ValueError("road centerline generated no surface triangles")
    return triangles


def _road_width(properties: dict[str, Any], feature_id: str) -> tuple[str, float, str]:
    road_class = properties.get("highway")
    if not isinstance(road_class, str) or not road_class:
        raise ValueError(f"road feature {feature_id} has no highway class")
    if road_class in ROAD_WIDTHS_METERS:
        return road_class, ROAD_WIDTHS_METERS[road_class], f"highway_class_estimate:{road_class}"
    return road_class, ROAD_DEFAULT_WIDTH_METERS, f"default_highway_width_estimate:{road_class}"


def _tag_value(properties: dict[str, Any], tag: str) -> str | None:
    value = properties.get(tag)
    if value is None and isinstance(properties.get("tags"), dict):
        value = properties["tags"].get(tag)
    return value if isinstance(value, str) and value else None


def _pedestrian_traversal_status(access: str | None, foot: str | None) -> str:
    value = foot if foot is not None else access
    if value in {"no", "private"}:
        return "prohibited"
    if value in {"yes", "permissive", "designated", "public"}:
        return "permitted"
    return "unspecified"


def _road_edge(feature: dict[str, Any]) -> dict[str, Any]:
    feature_id = feature.get("id")
    properties = feature.get("properties")
    if not isinstance(feature_id, str) or not feature_id:
        raise ValueError("road feature has no stable feature id")
    if not isinstance(properties, dict):
        raise ValueError(f"road feature {feature_id} has no properties")
    if properties.get("source") != "OpenStreetMap" or properties.get("license") != "ODbL-1.0":
        raise ValueError(f"road feature {feature_id} has no approved OpenStreetMap source license")
    source_way = properties.get("osm_id")
    if isinstance(source_way, bool) or not isinstance(source_way, int) or source_way <= 0:
        raise ValueError(f"road feature {feature_id} has an invalid OSM way id")
    points = _local_centerline(feature)
    road_class, width_m, width_source = _road_width(properties, feature_id)
    access = _tag_value(properties, "access")
    foot = _tag_value(properties, "foot")
    pedestrian_status = _pedestrian_traversal_status(access, foot)
    surface = _tag_value(properties, "surface")
    cumulative = 0.0
    source_ranges = []
    for first, second in zip(points, points[1:]):
        next_cumulative = cumulative + math.dist(first, second)
        source_ranges.append([cumulative, next_cumulative])
        cumulative = next_cumulative
    return {
        "id": f"osm-way-{source_way}",
        "source_way": source_way,
        "source_range": [0, len(points) - 2],
        "source_segment_ranges_m": source_ranges,
        "source_feature_id": feature_id,
        "road_class": road_class,
        "width_m": width_m,
        "width_source": width_source,
        "width_samples_m": [width_m] * len(points),
        "width_samples_left_m": [width_m * 0.5] * len(points),
        "width_samples_right_m": [width_m * 0.5] * len(points),
        "width_transitions": [],
        "centerline": [[point[0], point[1]] for point in points],
        "from_node": None,
        "to_node": None,
        "centerline_node_ids": [],
        "junction_membership": [],
        "triangles": [],
        "walkable": pedestrian_status != "prohibited",
        "permitted_traversal": {
            "pedestrian": pedestrian_status,
            "access_tag": access,
            "foot_tag": foot,
        },
        "confidence": "provisional_highway_width_estimate",
        "allowed_shoulders_m": 0.0,
        "gameplay_exclusion": None,
        "surface": surface or "unknown",
        "sidewalk": _tag_value(properties, "sidewalk"),
        "curb": _tag_value(properties, "kerb") or _tag_value(properties, "curb"),
        "elevation_profile_m": None,
        "elevation_status": "unknown",
    }


def _endpoint_direction(edge: dict[str, Any], at_start: bool) -> tuple[float, float]:
    points = edge["centerline"]
    origin, next_point = (points[0], points[1]) if at_start else (points[-1], points[-2])
    dx = next_point[0] - origin[0]
    dz = next_point[1] - origin[1]
    length = math.hypot(dx, dz)
    return dx / length, dz / length


def _endpoint_groups(edges: list[dict[str, Any]]) -> list[list[tuple[int, bool]]]:
    endpoints = [
        (edge_index, at_start, edge["centerline"][0 if at_start else -1])
        for edge_index, edge in enumerate(edges)
        for at_start in (True, False)
    ]
    parent = list(range(len(endpoints)))

    def root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for first_index, (_, _, first) in enumerate(endpoints):
        for second_index in range(first_index + 1, len(endpoints)):
            _, _, second = endpoints[second_index]
            if math.dist(first, second) <= 0.05:
                first_root = root(first_index)
                second_root = root(second_index)
                if first_root != second_root:
                    parent[second_root] = first_root
    groups: dict[int, list[tuple[int, bool]]] = {}
    for index, (edge_index, at_start, _) in enumerate(endpoints):
        groups.setdefault(root(index), []).append((edge_index, at_start))
    return list(groups.values())


def _attach_road_topology(edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    occurrences = [
        (edge_index, point_index, tuple(point))
        for edge_index, edge in enumerate(edges)
        for point_index, point in enumerate(edge["centerline"])
    ]
    parents = list(range(len(occurrences)))

    def root(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def merge(first_index: int, second_index: int) -> None:
        first_root = root(first_index)
        second_root = root(second_index)
        if first_root != second_root:
            parents[second_root] = first_root

    cells: dict[tuple[int, int], list[int]] = {}
    cell_size = NODE_SNAP_TOLERANCE_METERS
    for occurrence_index, (edge_index, point_index, point) in enumerate(occurrences):
        cell = (math.floor(point[0] / cell_size), math.floor(point[1] / cell_size))
        for cell_x in range(cell[0] - 1, cell[0] + 2):
            for cell_z in range(cell[1] - 1, cell[1] + 2):
                for nearby_index in cells.get((cell_x, cell_z), ()):
                    nearby_edge, nearby_point, nearby_position = occurrences[nearby_index]
                    if nearby_edge == edge_index and abs(nearby_point - point_index) == 1:
                        continue
                    if math.dist(point, nearby_position) <= NODE_SNAP_TOLERANCE_METERS:
                        merge(occurrence_index, nearby_index)
        cells.setdefault(cell, []).append(occurrence_index)

    groups: dict[int, list[int]] = {}
    for occurrence_index in range(len(occurrences)):
        groups.setdefault(root(occurrence_index), []).append(occurrence_index)

    point_node_ids: dict[tuple[int, int], str] = {}
    point_positions: dict[tuple[int, int], tuple[float, float]] = {}
    nodes = []
    node_ids = set()
    for group in groups.values():
        members = [occurrences[index] for index in group]
        representative = min(
            members,
            key=lambda member: (
                edges[member[0]]["source_way"],
                edges[member[0]]["id"],
                member[1],
            ),
        )
        position = representative[2]
        coordinate_key = json.dumps(
            [round(position[0], 3), round(position[1], 3)],
            separators=(",", ":"),
        ).encode("utf-8")
        identifier = f"road-node-{hashlib.sha256(coordinate_key).hexdigest()[:16]}"
        if identifier in node_ids:
            raise ValueError(f"road node coordinate hash collision at {position}")
        node_ids.add(identifier)
        incident_edges = sorted({edges[edge_index]["id"] for edge_index, _, _ in members})
        incident_ways = sorted({edges[edge_index]["source_way"] for edge_index, _, _ in members})
        degree = sum(
            1
            if point_index in (0, len(edges[edge_index]["centerline"]) - 1)
            else 2
            for edge_index, point_index, _ in members
        )
        kind = "junction" if degree >= 3 else "dead_end" if degree == 1 else "continuation"
        nodes.append(
            {
                "id": identifier,
                "position_xz_m": [position[0], position[1]],
                "degree": degree,
                "kind": kind,
                "incident_edge_ids": incident_edges,
                "incident_way_ids": incident_ways,
                "snap_tolerance_m": NODE_SNAP_TOLERANCE_METERS,
                "status": "inferred_from_coincident_osm_vertices",
            }
        )
        for edge_index, point_index, _ in members:
            point_node_ids[(edge_index, point_index)] = identifier
            point_positions[(edge_index, point_index)] = position

    nodes.sort(key=lambda node: node["id"])
    junction_ids = {node["id"] for node in nodes if node["kind"] == "junction"}
    for edge_index, edge in enumerate(edges):
        edge["centerline"] = [
            list(point_positions[(edge_index, point_index)])
            for point_index in range(len(edge["centerline"]))
        ]
        centerline_node_ids = [
            point_node_ids[(edge_index, point_index)]
            for point_index in range(len(edge["centerline"]))
        ]
        edge["from_node"] = centerline_node_ids[0]
        edge["to_node"] = centerline_node_ids[-1]
        edge["centerline_node_ids"] = centerline_node_ids
        edge["junction_membership"] = [
            identifier for identifier in centerline_node_ids if identifier in junction_ids
        ]
        edge["width_samples_left_m"] = [width * 0.5 for width in edge["width_samples_m"]]
        edge["width_samples_right_m"] = [width * 0.5 for width in edge["width_samples_m"]]
        edge["triangles"] = _road_triangles(
            [tuple(point) for point in edge["centerline"]],
            edge["width_samples_m"],
        )
    return nodes


def _blend_compatible_widths(edges: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    transitions = []
    junction_exceptions = []
    angular_limit = -math.cos(math.radians(20.0))
    for group in _endpoint_groups(edges):
        if len(group) < 2:
            continue
        candidates = []
        for first_index, first_endpoint in enumerate(group):
            for second_endpoint in group[first_index + 1:]:
                first_edge_index, first_at_start = first_endpoint
                second_edge_index, second_at_start = second_endpoint
                if first_edge_index == second_edge_index:
                    continue
                first_direction = _endpoint_direction(edges[first_edge_index], first_at_start)
                second_direction = _endpoint_direction(edges[second_edge_index], second_at_start)
                alignment = first_direction[0] * second_direction[0] + first_direction[1] * second_direction[1]
                if alignment <= angular_limit:
                    candidates.append((alignment, first_endpoint, second_endpoint))
        endpoint_candidate_counts = {endpoint: 0 for endpoint in group}
        for _, first_endpoint, second_endpoint in candidates:
            endpoint_candidate_counts[first_endpoint] += 1
            endpoint_candidate_counts[second_endpoint] += 1
        paired = set()
        for alignment, first_endpoint, second_endpoint in sorted(candidates):
            if first_endpoint in paired or second_endpoint in paired:
                continue
            if endpoint_candidate_counts[first_endpoint] != 1 or endpoint_candidate_counts[second_endpoint] != 1:
                continue
            first_edge_index, first_at_start = first_endpoint
            second_edge_index, second_at_start = second_endpoint
            first_edge = edges[first_edge_index]
            second_edge = edges[second_edge_index]
            first_sample = 0 if first_at_start else -1
            second_sample = 0 if second_at_start else -1
            first_width = first_edge["width_samples_m"][first_sample]
            second_width = second_edge["width_samples_m"][second_sample]
            shared_width = (first_width + second_width) * 0.5
            if abs(first_width - second_width) <= 1e-9:
                paired.update((first_endpoint, second_endpoint))
                continue
            first_edge["width_samples_m"][first_sample] = shared_width
            second_edge["width_samples_m"][second_sample] = shared_width
            first_transition = {
                "vertex_index": 0 if first_at_start else len(first_edge["centerline"]) - 1,
                "nominal_width_m": first_width,
                "shared_width_m": shared_width,
                "connected_edge_id": second_edge["id"],
            }
            second_transition = {
                "vertex_index": 0 if second_at_start else len(second_edge["centerline"]) - 1,
                "nominal_width_m": second_width,
                "shared_width_m": shared_width,
                "connected_edge_id": first_edge["id"],
            }
            first_edge["width_transitions"].append(first_transition)
            second_edge["width_transitions"].append(second_transition)
            transitions.append(
                {
                    "edge_ids": sorted((first_edge["id"], second_edge["id"])),
                    "source_way_ids": sorted((first_edge["source_way"], second_edge["source_way"])),
                    "shared_width_m": shared_width,
                    "alignment_dot": alignment,
                    "classification": "compatible_collinear_continuation",
                }
            )
            paired.update((first_endpoint, second_endpoint))
        widths = {edges[edge_index]["width_m"] for edge_index, _ in group}
        if len(group) > 2 and len(widths) > 1:
            junction_exceptions.append(
                {
                    "edge_ids": sorted(edges[edge_index]["id"] for edge_index, _ in group),
                    "source_way_ids": sorted({edges[edge_index]["source_way"] for edge_index, _ in group}),
                    "widths_m": sorted(widths),
                    "reason": "branching_or_noncollinear_junction_union",
                }
            )
    for edge in edges:
        edge["width_transitions"].sort(key=lambda transition: transition["vertex_index"])
    transitions.sort(key=lambda transition: (transition["source_way_ids"], transition["edge_ids"]))
    junction_exceptions.sort(key=lambda junction: junction["source_way_ids"])
    return transitions, junction_exceptions


def _road_features(path: Path) -> tuple[list[dict[str, Any]], dict[str, str]]:
    raw = path.read_bytes()
    document = json.loads(raw)
    if not isinstance(document, dict) or document.get("type") != "FeatureCollection":
        raise ValueError("site road source is not a GeoJSON FeatureCollection")
    metadata = document.get("metadata")
    features = document.get("features")
    if not isinstance(features, list):
        raise ValueError("site road source has no feature list")
    if isinstance(metadata, dict) and metadata.get("coordinate_reference_system") not in (None, "OGC:CRS84"):
        raise ValueError("site road source must use OGC:CRS84")
    if isinstance(metadata, dict) and metadata.get("osm_license") not in (None, "ODbL-1.0"):
        raise ValueError("site road source does not declare ODbL-1.0")
    identifiers = [feature.get("id") for feature in features if isinstance(feature, dict)]
    if len(identifiers) != len(features) or len(set(identifiers)) != len(identifiers):
        raise ValueError("site road source has a missing or duplicate feature id")
    road_features = [
        feature
        for feature in features
        if isinstance(feature.get("properties"), dict)
        and (
            feature["properties"].get("role") == ROAD_ROLE
            or isinstance(feature["properties"].get("tags"), dict)
            and feature["properties"]["tags"].get("highway") is not None
        )
    ]
    edges = []
    for feature in road_features:
        properties = feature["properties"]
        if "highway" not in properties and isinstance(properties.get("tags"), dict):
            properties["highway"] = properties["tags"].get("highway")
        if properties.get("source") != "OpenStreetMap" or properties.get("license") != "ODbL-1.0":
            raise ValueError(f"road feature {feature.get('id')} has no approved OpenStreetMap source license")
        edges.append(_road_edge(feature))
    file_name = path.relative_to(REPO_ROOT).as_posix() if path.is_relative_to(REPO_ROOT) else path.name
    return edges, {"path": file_name, "sha256": hashlib.sha256(raw).hexdigest()}


def _local_point(feature: dict[str, Any], label: str) -> tuple[float, float]:
    geometry = feature.get("geometry")
    coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
    if not isinstance(geometry, dict) or geometry.get("type") != "Point":
        raise ValueError(f"gameplay footprint {label} is not a Point")
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        raise ValueError(f"gameplay footprint {label} has invalid coordinates")
    lon = _finite_number(coordinates[0], f"gameplay footprint {label} longitude")
    lat = _finite_number(coordinates[1], f"gameplay footprint {label} latitude")
    if not -180.0 <= lon <= 180.0 or not -90.0 <= lat <= 90.0:
        raise ValueError(f"gameplay footprint {label} is outside WGS84")
    return wgs84_to_local_xz(lat, lon)


def _retained_gameplay_regions(path: Path) -> list[dict[str, Any]]:
    document = json.loads(path.read_text(encoding="utf-8"))
    features = document.get("features") if isinstance(document, dict) else None
    if not isinstance(features, list):
        raise ValueError("site road reference has no gameplay anchor features")
    by_id = {feature.get("id"): feature for feature in features if isinstance(feature, dict)}
    definitions = (
        ("cafe-safe-zone", "cafe-seating-origin", CAFE_SAFE_ZONE_HALF_EXTENTS_M, CAFE_SAFE_ZONE_COS_Y, CAFE_SAFE_ZONE_SIN_Y),
        ("court-playing-area", "basketball-court-prd-anchor", COURT_HALF_EXTENTS_M, 1.0, 0.0),
    )
    regions = []
    for region_id, feature_id, half_extents, cos_y, sin_y in definitions:
        feature = by_id.get(feature_id)
        properties = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(properties, dict):
            raise ValueError(f"site road reference has no {region_id} anchor")
        status = properties.get("status")
        if not isinstance(status, str) or not status:
            raise ValueError(f"site road reference has no status for {region_id}")
        center = _local_point(feature, region_id)
        regions.append(
            {
                "id": region_id,
                "source_feature_id": feature_id,
                "source": properties.get("source"),
                "status": status,
                "shape": "oriented_rectangle_xz",
                "center_xz": [center[0], center[1]],
                "half_extents_m": list(half_extents),
                "cos_y": cos_y,
                "sin_y": sin_y,
                "candidate_walkable": True,
                "route_objective": False,
            }
        )
    return regions


def _merge_road_edges(
    road_sources: list[tuple[list[dict[str, Any]], dict[str, str]]],
) -> list[dict[str, Any]]:
    merged: dict[int, dict[str, Any]] = {}
    for source_edges, source_file in road_sources:
        for edge in source_edges:
            source_way = edge["source_way"]
            existing = merged.get(source_way)
            if existing is None:
                merged[source_way] = {
                    **edge,
                    "source_feature_ids": [edge["source_feature_id"]],
                    "source_files": [source_file["path"]],
                }
                continue
            if existing["road_class"] != edge["road_class"]:
                raise ValueError(f"OSM way {source_way} has conflicting highway classes across snapshots")
            existing_surface = existing["surface"]
            edge_surface = edge["surface"]
            if existing_surface == "unknown":
                existing["surface"] = edge_surface
            elif edge_surface != "unknown" and existing_surface != edge_surface:
                raise ValueError(f"OSM way {source_way} has conflicting surfaces across snapshots")
            first = existing["centerline"]
            second = edge["centerline"]
            if len(first) != len(second) or any(
                math.dist(first_point, second_point) > 0.02
                for first_point, second_point in zip(first, second)
            ):
                raise ValueError(f"OSM way {source_way} has conflicting geometry across snapshots")
            existing["source_feature_ids"].append(edge["source_feature_id"])
            existing["source_files"].append(source_file["path"])
    edges = list(merged.values())
    for edge in edges:
        edge["source_feature_ids"] = sorted(set(edge["source_feature_ids"]))
        edge["source_files"] = sorted(set(edge["source_files"]))
    edges.sort(key=lambda edge: edge["source_way"])
    return edges


FOOTPRINTS_PATH = REPO_ROOT / "docs" / "evidence" / "block1-route" / "footprints.geojson"
WORLDCOVER_PATH = REPO_ROOT / "docs" / "evidence" / "block1-route" / "worldcover-cells.geojson"


def _context_fingerprint(path: Path) -> dict[str, str]:
    raw = path.read_bytes()
    file_name = path.relative_to(REPO_ROOT).as_posix() if path.is_relative_to(REPO_ROOT) else path.name
    return {"path": file_name, "sha256": hashlib.sha256(raw).hexdigest()}


def compile_site_roads(
    source_paths: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    context_paths: list[str | Path] | tuple[str | Path, ...] | None = None,
) -> dict[str, Any]:
    if source_paths is None:
        paths = [SOURCE_PATH, SITE_SNAPSHOT_PATH]
    elif isinstance(source_paths, (str, Path)):
        paths = [Path(source_paths)]
    else:
        paths = [Path(path) for path in source_paths]
    if not paths:
        raise ValueError("site road compiler requires at least one source snapshot")
    road_sources = [_road_features(path) for path in paths]
    edges = _merge_road_edges(road_sources)
    width_transitions, width_junction_exceptions = _blend_compatible_widths(edges)
    nodes = _attach_road_topology(edges)
    source_files = [source_file for _, source_file in road_sources]
    gameplay_regions = _retained_gameplay_regions(SOURCE_PATH if source_paths is None else paths[0])
    context_file_paths = (
        [Path(path) for path in context_paths]
        if context_paths is not None
        else [FOOTPRINTS_PATH, WORLDCOVER_PATH]
    )
    context_files = [_context_fingerprint(path) for path in context_file_paths]
    normalized = {
        "schema_version": SCHEMA_VERSION,
        "generator_revision": GENERATOR_REVISION,
        "coordinate_frame": COORDINATE_FRAME,
        "source_files": source_files,
        "site_context_files": context_files,
        "gameplay_regions": gameplay_regions,
        "node_snap_tolerance_m": NODE_SNAP_TOLERANCE_METERS,
        "nodes": nodes,
        "omissions": [],
        "width_transitions": width_transitions,
        "width_junction_exceptions": width_junction_exceptions,
        "edges": edges,
    }
    encoded = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        **normalized,
        "site_hash": hashlib.sha256(encoded).hexdigest(),
    }
