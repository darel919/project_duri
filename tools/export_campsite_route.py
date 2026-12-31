from __future__ import annotations

import json
import math
import struct
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "assets"))

from geo_to_local import wgs84_to_local_xz
from road_boundaries import exterior_segments
from site_candidate_roads import RoadRenderPlan, compile_road_render_plan
from site_roads import compile_site_roads


SOURCE_PATH = REPO_ROOT / "tools" / "data" / "block1-geospatial-reference.geojson"
OUTPUT_PATH = REPO_ROOT / "crates" / "sim" / "src" / "campsite_route_geometry.rs"
CAFE_TO_GATE3_ROUTE_FEATURE_ID = "cafe-to-gate-3-osm-pedestrian-route"
GATE3_TO_COURT_APPROACH_FEATURE_ID = "gate-3-to-merapi-court-osm-pedestrian-approach"
CAFE_ORIGIN_FEATURE_ID = "cafe-seating-origin"
GATE3_WAYPOINT_FEATURE_ID = "gate-3-entrance-reference"
COURT_PLUS_CODE_FEATURE_ID = "basketball-court-plus-code-centre"
COURT_PITCH_FEATURE_ID = "osm-basketball-pitch-887556859"
CAMPSITE_ROUTE_HALF_WIDTH_METERS = 2.0
CAMPSITE_ROUTE_BOUNDS_PADDING_METERS = 0.01
MAX_ENDPOINT_SNAP_METERS = 10.0
MAX_COURT_APPROACH_SNAP_METERS = 25.0
MAX_ROUTE_TO_OSM_CENTERLINE_METERS = 5.0


def get_feature(features: list[dict], feature_id: str, label: str) -> dict:
    feature = next((item for item in features if item.get("id") == feature_id), None)
    if not isinstance(feature, dict):
        raise ValueError(f"geospatial reference has no {label}")
    return feature


def local_point(feature: dict, label: str) -> tuple[float, float]:
    geometry = feature.get("geometry")
    if not isinstance(geometry, dict) or geometry.get("type") != "Point":
        raise ValueError(f"{label} is not a Point")
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        raise ValueError(f"{label} has invalid coordinates")
    lon = float(coordinates[0])
    lat = float(coordinates[1])
    if not math.isfinite(lat) or not math.isfinite(lon):
        raise ValueError(f"{label} has non-finite coordinates")
    if not -90.0 <= lat <= 90.0 or not -180.0 <= lon <= 180.0:
        raise ValueError(f"{label} has invalid WGS84 coordinates")
    return wgs84_to_local_xz(lat, lon)


def local_route_centerline(
    route: dict,
    label: str,
    start_control: tuple[float, float],
    road_way_ids: set[int],
    end_control: tuple[float, float] | None = None,
) -> list[tuple[float, float]]:
    properties = route.get("properties")
    geometry = route.get("geometry")
    if not isinstance(properties, dict) or properties.get("role") != "reference_pedestrian_route":
        raise ValueError(f"{label} has no pedestrian reference role")
    if properties.get("profile") != "foot":
        raise ValueError(f"{label} is not a pedestrian route")
    if not isinstance(geometry, dict) or geometry.get("type") != "LineString":
        raise ValueError(f"{label} is not a LineString")
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        raise ValueError(f"{label} has fewer than two coordinates")
    route_way_ids = {int(value) for value in properties.get("osm_way_ids_in_route_order", [])}
    if not route_way_ids or not route_way_ids.issubset(road_way_ids):
        raise ValueError(f"{label} references missing OSM road centerlines")
    points = []
    for coordinate in coordinates:
        if not isinstance(coordinate, list) or len(coordinate) < 2:
            raise ValueError(f"{label} has an invalid coordinate")
        lon = float(coordinate[0])
        lat = float(coordinate[1])
        if not math.isfinite(lat) or not math.isfinite(lon):
            raise ValueError(f"{label} contains a non-finite coordinate")
        if not -90.0 <= lat <= 90.0 or not -180.0 <= lon <= 180.0:
            raise ValueError(f"{label} contains an invalid WGS84 coordinate")
        x, z = wgs84_to_local_xz(lat, lon)
        point = (round(x, 3), round(z, 3))
        if not all(math.isfinite(value) for value in point):
            raise ValueError(f"{label} exceeds finite local coordinates")
        points.append(point)
    if any(math.dist(first, second) < 0.05 for first, second in zip(points, points[1:])):
        raise ValueError(f"{label} contains a degenerate segment")
    endpoint_pairs = [(points[0], start_control)]
    if end_control is not None:
        endpoint_pairs.append((points[-1], end_control))
    if any(math.dist(point, control) > MAX_ENDPOINT_SNAP_METERS for point, control in endpoint_pairs):
        raise ValueError(f"{label} does not connect to its mapped endpoint controls")
    route_length = sum(math.dist(first, second) for first, second in zip(points, points[1:]))
    expected_length = float(properties["router_distance_m"])
    if abs(route_length - expected_length) > 0.2:
        raise ValueError(f"{label} geometry does not match its recorded distance")
    centerline_offset = float(properties["max_route_to_osm_centerline_m"])
    if not math.isfinite(centerline_offset) or centerline_offset > MAX_ROUTE_TO_OSM_CENTERLINE_METERS:
        raise ValueError(f"{label} is too far from its recorded OSM route ways")
    return points


def local_campsite_routes() -> tuple[list[tuple[float, float]], list[tuple[float, float]], dict]:
    document = json.loads(SOURCE_PATH.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("geospatial reference is not an object")
    features = document.get("features")
    if not isinstance(features, list):
        raise ValueError("geospatial reference has no feature list")
    cafe = get_feature(features, CAFE_ORIGIN_FEATURE_ID, "cafe origin")
    waypoint = get_feature(features, GATE3_WAYPOINT_FEATURE_ID, "Gate 3 waypoint")
    court = get_feature(features, COURT_PLUS_CODE_FEATURE_ID, "court Plus Code point")
    pitch = get_feature(features, COURT_PITCH_FEATURE_ID, "basketball pitch")
    first_route = get_feature(
        features,
        CAFE_TO_GATE3_ROUTE_FEATURE_ID,
        "Cafe-to-Gate 3 waypoint route",
    )
    second_route = get_feature(
        features,
        GATE3_TO_COURT_APPROACH_FEATURE_ID,
        "Gate 3-to-court road approach",
    )
    site_roads = compile_site_roads()
    road_way_ids = {int(edge["source_way"]) for edge in site_roads["edges"]}
    cafe_point = local_point(cafe, "cafe origin")
    waypoint_point = local_point(waypoint, "Gate 3 waypoint")
    court_point = local_point(court, "court Plus Code point")
    first_points = local_route_centerline(
        first_route,
        "Cafe-to-Gate 3 waypoint route",
        cafe_point,
        road_way_ids,
        waypoint_point,
    )
    second_points = local_route_centerline(
        second_route,
        "Gate 3-to-court road approach",
        waypoint_point,
        road_way_ids,
    )
    second_properties = second_route["properties"]
    if second_properties.get("start_feature_id") != GATE3_WAYPOINT_FEATURE_ID:
        raise ValueError("court road approach does not start at the Gate 3 waypoint")
    if second_properties.get("target_reference_feature_id") != COURT_PLUS_CODE_FEATURE_ID:
        raise ValueError("court road approach targets an unexpected reference")
    if second_properties.get("court_osm_feature_id") != COURT_PITCH_FEATURE_ID:
        raise ValueError("court road approach targets an unexpected pitch")
    if second_properties.get("court_entry_status") != "unverified_no_mapped_entrance":
        raise ValueError("court road approach does not preserve its unverified entry status")
    if second_properties.get("court_access_entrance_ids") or second_properties.get("court_access_barrier_ids"):
        raise ValueError("court road approach has unexpected access features")
    router_end = second_properties.get("router_end_location")
    if not isinstance(router_end, list) or len(router_end) < 2:
        raise ValueError("court road approach has no mapped road endpoint")
    router_end_lon = float(router_end[0])
    router_end_lat = float(router_end[1])
    if not math.isfinite(router_end_lon) or not math.isfinite(router_end_lat):
        raise ValueError("court road approach endpoint is non-finite")
    if not -90.0 <= router_end_lat <= 90.0 or not -180.0 <= router_end_lon <= 180.0:
        raise ValueError("court road approach endpoint is invalid WGS84")
    router_end_point = wgs84_to_local_xz(router_end_lat, router_end_lon)
    if math.dist(second_points[-1], router_end_point) > 0.1:
        raise ValueError("court road approach endpoint differs from its recorded location")
    court_snap = math.dist(second_points[-1], court_point)
    recorded_court_snap = float(second_properties["router_end_snap_m"])
    if (
        not math.isfinite(recorded_court_snap)
        or court_snap > MAX_COURT_APPROACH_SNAP_METERS
        or abs(court_snap - recorded_court_snap) > 0.2
    ):
        raise ValueError("court road approach endpoint differs from its recorded court snap")
    if math.dist(first_points[-1], second_points[0]) > 0.05:
        raise ValueError("campsite route legs do not join at their mapped waypoint")
    return first_points, second_points, site_roads


def rust_number(value: float) -> str:
    rounded = 0.0 if abs(value) < 0.0005 else value
    return f"{rounded:.3f}"


def f32_value(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("candidate road geometry contains a non-finite number")
    try:
        rounded = struct.unpack("<f", struct.pack("<f", value))[0]
    except OverflowError as error:
        raise ValueError("candidate road geometry exceeds finite f32 range") from error
    if not math.isfinite(rounded):
        raise ValueError("candidate road geometry exceeds finite f32 range")
    return rounded


def rust_f32_number(value: float) -> str:
    rounded = f32_value(value)
    literal = format(0.0 if rounded == 0.0 else rounded, ".9g")
    if "." not in literal and "e" not in literal:
        literal += ".0"
    return literal


def candidate_road_boundary_segments(road_render_plan: RoadRenderPlan) -> list[tuple[float, float, float, float]]:
    edges = []
    for edge in road_render_plan.edges:
        if not edge.walkable:
            continue
        triangles = edge.block1_triangles + edge.district_triangles
        quantized_triangles = [
            tuple((f32_value(x), f32_value(z)) for x, z in triangle)
            for triangle in triangles
        ]
        edges.append(
            {
                "id": edge.identifier,
                "walkable": True,
                "triangles": quantized_triangles,
            }
        )
    return exterior_segments(edges)


def render_module(
    first_points: list[tuple[float, float]],
    second_points: list[tuple[float, float]],
    site_roads: dict,
    road_render_plan: RoadRenderPlan,
) -> str:
    if road_render_plan.site_hash != site_roads["site_hash"]:
        raise ValueError("road render plan differs from the compiled site hash")
    render_edges = {edge.identifier: edge for edge in road_render_plan.edges}
    if len(render_edges) != len(site_roads["edges"]) or set(render_edges) != {
        edge["id"] for edge in site_roads["edges"]
    }:
        raise ValueError("road render plan edge membership differs from the compiled site")
    route_definitions = (
        ("CAMPSITE_ROUTE_TO_GATE3_WAYPOINT_CENTERLINE", first_points),
        ("CAMPSITE_ROUTE_TO_COURT_APPROACH_CENTERLINE", second_points),
    )
    segment_pairs = [
        (first, second)
        for _, points in route_definitions
        for first, second in zip(points, points[1:])
    ]
    candidate_segments = []
    candidate_segment_bounds = []
    candidate_triangles = []
    candidate_triangle_bounds = []
    candidate_edge_segment_ranges = []
    candidate_edge_triangle_ranges = []
    candidate_edge_source_ways = []
    candidate_edge_source_ranges = []
    candidate_edge_classes = []
    candidate_edge_ids = []
    candidate_edge_widths = []
    candidate_edge_walkable = []
    candidate_edge_width_sample_ranges = []
    candidate_width_samples_left = []
    candidate_width_samples_right = []
    ordered_nodes = sorted(site_roads["nodes"], key=lambda node: node["id"])
    candidate_node_index_by_id = {
        node["id"]: index for index, node in enumerate(ordered_nodes)
    }
    candidate_node_positions = [
        tuple(float(value) for value in node["position_xz_m"])
        for node in ordered_nodes
    ]
    candidate_node_degrees = [int(node["degree"]) for node in ordered_nodes]
    candidate_node_kinds = [node["kind"] for node in ordered_nodes]
    candidate_edge_node_ranges = []
    candidate_edge_node_indices = []
    candidate_edge_endpoint_node_indices = []
    candidate_edge_junction_ranges = []
    candidate_edge_junction_node_indices = []
    candidate_road_boundaries = candidate_road_boundary_segments(road_render_plan)
    gameplay_regions = {region["id"]: region for region in site_roads["gameplay_regions"]}
    cafe_region = gameplay_regions["cafe-safe-zone"]
    court_region = gameplay_regions["court-playing-area"]
    class_ids = {
        "service": 1,
        "residential": 2,
        "tertiary": 3,
        "unclassified": 4,
        "footway": 5,
    }
    for edge in site_roads["edges"]:
        render_edge = render_edges[edge["id"]]
        if render_edge.walkable != edge["walkable"]:
            raise ValueError(f"road render plan has inconsistent traversal metadata for {edge['id']}")
        edge_segment_start = len(candidate_segments)
        edge_triangle_start = len(candidate_triangles)
        points = edge["centerline"]
        width_samples = edge["width_samples_m"]
        for segment_index, (first, second) in enumerate(zip(points, points[1:])):
            first_x, first_z = (float(value) for value in first)
            second_x, second_z = (float(value) for value in second)
            first_width = float(width_samples[segment_index])
            second_width = float(width_samples[segment_index + 1])
            candidate_segments.append((first_x, first_z, second_x, second_z, first_width, second_width))
            padding = max(first_width, second_width) * 0.5 + CAMPSITE_ROUTE_BOUNDS_PADDING_METERS
            candidate_segment_bounds.append(
                (
                    min(first_x, second_x) - padding,
                    min(first_z, second_z) - padding,
                    max(first_x, second_x) + padding,
                    max(first_z, second_z) + padding,
                )
            )
        runtime_triangles = (
            render_edge.block1_triangles + render_edge.district_triangles
            if render_edge.walkable
            else ()
        )
        for triangle in runtime_triangles:
            if len(triangle) != 3 or any(len(point) != 2 for point in triangle):
                raise ValueError(f"site road edge {edge['id']} has an invalid triangle")
            points_2d = [tuple(float(value) for value in point) for point in triangle]
            candidate_triangles.append(tuple(value for point in points_2d for value in point))
            candidate_triangle_bounds.append(
                (
                    min(point[0] for point in points_2d) - CAMPSITE_ROUTE_BOUNDS_PADDING_METERS,
                    min(point[1] for point in points_2d) - CAMPSITE_ROUTE_BOUNDS_PADDING_METERS,
                    max(point[0] for point in points_2d) + CAMPSITE_ROUTE_BOUNDS_PADDING_METERS,
                    max(point[1] for point in points_2d) + CAMPSITE_ROUTE_BOUNDS_PADDING_METERS,
                )
            )
        candidate_edge_segment_ranges.append((edge_segment_start, len(candidate_segments)))
        candidate_edge_triangle_ranges.append((edge_triangle_start, len(candidate_triangles)))
        candidate_edge_source_ways.append(int(edge["source_way"]))
        candidate_edge_source_ranges.append(tuple(int(value) for value in edge["source_range"]))
        candidate_edge_classes.append(class_ids.get(edge["road_class"], 0))
        candidate_edge_ids.append(str(edge["id"]))
        candidate_edge_widths.append(float(edge["width_m"]))
        candidate_edge_walkable.append(bool(edge["walkable"]))
        candidate_edge_width_sample_ranges.append(
            (
                len(candidate_width_samples_left),
                len(candidate_width_samples_left) + len(edge["width_samples_left_m"]),
            )
        )
        candidate_width_samples_left.extend(float(value) for value in edge["width_samples_left_m"])
        candidate_width_samples_right.extend(float(value) for value in edge["width_samples_right_m"])
        centerline_node_indices = [
            candidate_node_index_by_id[node_id] for node_id in edge["centerline_node_ids"]
        ]
        junction_node_indices = [
            candidate_node_index_by_id[node_id] for node_id in edge["junction_membership"]
        ]
        if (
            not centerline_node_indices
            or centerline_node_indices[0] != candidate_node_index_by_id[edge["from_node"]]
            or centerline_node_indices[-1] != candidate_node_index_by_id[edge["to_node"]]
        ):
            raise ValueError(f"site road edge {edge['id']} has inconsistent endpoint node membership")
        candidate_edge_node_ranges.append(
            (len(candidate_edge_node_indices), len(candidate_edge_node_indices) + len(centerline_node_indices))
        )
        candidate_edge_node_indices.extend(centerline_node_indices)
        candidate_edge_endpoint_node_indices.append(
            (candidate_node_index_by_id[edge["from_node"]], candidate_node_index_by_id[edge["to_node"]])
        )
        candidate_edge_junction_ranges.append(
            (len(candidate_edge_junction_node_indices), len(candidate_edge_junction_node_indices) + len(junction_node_indices))
        )
        candidate_edge_junction_node_indices.extend(junction_node_indices)
    edge_index_by_id = {edge_id: index for index, edge_id in enumerate(candidate_edge_ids)}
    candidate_width_transitions = [
        (
            edge_index_by_id[transition["edge_ids"][0]],
            edge_index_by_id[transition["edge_ids"][1]],
            float(transition["shared_width_m"]),
        )
        for transition in site_roads["width_transitions"]
    ]
    lines = []
    for name, points in route_definitions:
        lines.extend(
            [
                "#[cfg(test)]",
                f"pub(crate) const {name}: [[f32; 2]; {len(points)}] = [",
            ]
        )
        lines.extend(f"    [{rust_number(x)}, {rust_number(z)}]," for x, z in points)
        lines.append("];")
    lines.extend(
        [
            f"pub(crate) const CAMPSITE_ROUTE_HALF_WIDTH_M: f32 = "
            f"{rust_number(CAMPSITE_ROUTE_HALF_WIDTH_METERS)};",
            f"pub(crate) const CAMPSITE_ROUTE_SEGMENTS: [[f32; 4]; {len(segment_pairs)}] = [",
        ]
    )
    lines.extend(
        f"    [{rust_number(first[0])}, {rust_number(first[1])}, "
        f"{rust_number(second[0])}, {rust_number(second[1])}],"
        for first, second in segment_pairs
    )
    lines.append("];")
    lines.append(
        f"pub(crate) const CAMPSITE_ROUTE_SEGMENT_BOUNDS: [[f32; 4]; {len(segment_pairs)}] = ["
    )
    padding = CAMPSITE_ROUTE_HALF_WIDTH_METERS + CAMPSITE_ROUTE_BOUNDS_PADDING_METERS
    for first, second in segment_pairs:
        bounds = (
            min(first[0], second[0]) - padding,
            min(first[1], second[1]) - padding,
            max(first[0], second[0]) + padding,
            max(first[1], second[1]) + padding,
        )
        lines.append(f"    [{', '.join(rust_number(value) for value in bounds)}],")
    lines.extend(
        [
            "];",
            "",
            f"pub(crate) const GATE3_ROUTE_SEGMENT_COUNT: usize = {len(first_points) - 1};",
            f"pub(crate) const TOTAL_ROUTE_SEGMENT_COUNT: usize = "
            f"{len(first_points) + len(second_points) - 2};",
            "",
        ]
    )
    lines.extend(
        [
            f"pub(crate) static SITE_HASH_HEX: [u8; 64] = *b\"{site_roads['site_hash']}\";",
            f"pub(crate) const CANDIDATE_ROAD_EDGE_COUNT: usize = {len(candidate_edge_source_ways)};",
            f"pub(crate) const CANDIDATE_ROAD_SEGMENT_COUNT: usize = {len(candidate_segments)};",
            f"pub(crate) const CANDIDATE_ROAD_TRIANGLE_COUNT: usize = {len(candidate_triangles)};",
            f"pub(crate) const CANDIDATE_ROAD_EDGE_SEGMENT_RANGES: [[u32; 2]; {len(candidate_edge_segment_ranges)}] = [",
        ]
    )
    lines.extend(f"    [{first}, {second}]," for first, second in candidate_edge_segment_ranges)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_EDGE_TRIANGLE_RANGES: [[u32; 2]; {len(candidate_edge_triangle_ranges)}] = ["
    )
    lines.extend(f"    [{first}, {second}]," for first, second in candidate_edge_triangle_ranges)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_EDGE_SOURCE_WAYS: [u64; {len(candidate_edge_source_ways)}] = ["
    )
    lines.extend(f"    {source_way}," for source_way in candidate_edge_source_ways)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_EDGE_SOURCE_RANGES: [[u32; 2]; {len(candidate_edge_source_ranges)}] = ["
    )
    lines.extend(f"    [{first}, {last}]," for first, last in candidate_edge_source_ranges)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_EDGE_WALKABLE: [bool; {len(candidate_edge_walkable)}] = ["
    )
    lines.extend(f"    {str(walkable).lower()}," for walkable in candidate_edge_walkable)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_EDGE_WIDTH_SAMPLE_RANGES: [[u32; 2]; {len(candidate_edge_width_sample_ranges)}] = ["
    )
    lines.extend(f"    [{first}, {last}]," for first, last in candidate_edge_width_sample_ranges)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_WIDTH_SAMPLES_LEFT_M: [f32; {len(candidate_width_samples_left)}] = ["
    )
    lines.extend(f"    {rust_f32_number(width)}," for width in candidate_width_samples_left)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_WIDTH_SAMPLES_RIGHT_M: [f32; {len(candidate_width_samples_right)}] = ["
    )
    lines.extend(f"    {rust_f32_number(width)}," for width in candidate_width_samples_right)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_NODE_COUNT: usize = {len(ordered_nodes)};"
    )
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_NODE_POSITIONS_XZ: [[f32; 2]; {len(candidate_node_positions)}] = ["
    )
    lines.extend(
        f"    [{rust_f32_number(position[0])}, {rust_f32_number(position[1])}],"
        for position in candidate_node_positions
    )
    lines.append("];")
    lines.append("#[cfg(test)]")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_NODE_DEGREES: [u16; {len(candidate_node_degrees)}] = ["
    )
    lines.extend(f"    {degree}," for degree in candidate_node_degrees)
    lines.append("];")
    node_kind_ids = {"dead_end": 1, "continuation": 2, "junction": 3}
    if any(kind not in node_kind_ids for kind in candidate_node_kinds):
        raise ValueError("site road compiler returned an unsupported node kind")
    if any(degree > 0xFFFF for degree in candidate_node_degrees):
        raise ValueError("site road compiler returned a node degree above the Rust integer range")
    lines.append("#[cfg(test)]")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_NODE_KIND_IDS: [u8; {len(candidate_node_kinds)}] = ["
    )
    lines.extend(f"    {node_kind_ids[kind]}," for kind in candidate_node_kinds)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_EDGE_NODE_RANGES: [[u32; 2]; {len(candidate_edge_node_ranges)}] = ["
    )
    lines.extend(f"    [{first}, {last}]," for first, last in candidate_edge_node_ranges)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_EDGE_NODE_INDICES: [u32; {len(candidate_edge_node_indices)}] = ["
    )
    lines.extend(f"    {node_index}," for node_index in candidate_edge_node_indices)
    lines.append("];")
    lines.append("#[cfg(test)]")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_EDGE_ENDPOINT_NODE_INDICES: [[u32; 2]; {len(candidate_edge_endpoint_node_indices)}] = ["
    )
    lines.extend(f"    [{first}, {last}]," for first, last in candidate_edge_endpoint_node_indices)
    lines.append("];")
    lines.append("#[cfg(test)]")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_EDGE_JUNCTION_RANGES: [[u32; 2]; {len(candidate_edge_junction_ranges)}] = ["
    )
    lines.extend(f"    [{first}, {last}]," for first, last in candidate_edge_junction_ranges)
    lines.append("];")
    lines.append("#[cfg(test)]")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_EDGE_JUNCTION_NODE_INDICES: [u32; {len(candidate_edge_junction_node_indices)}] = ["
    )
    lines.extend(f"    {node_index}," for node_index in candidate_edge_junction_node_indices)
    lines.append("];")
    junction_node_indices = [
        index for index, node in enumerate(ordered_nodes) if node["kind"] == "junction"
    ]
    lines.append("#[cfg(test)]")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_JUNCTION_NODE_INDICES: [u32; {len(junction_node_indices)}] = ["
    )
    lines.extend(f"    {node_index}," for node_index in junction_node_indices)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_EDGE_CLASS_IDS: [u8; {len(candidate_edge_classes)}] = ["
    )
    lines.extend(f"    {class_id}," for class_id in candidate_edge_classes)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_EDGE_WIDTHS_M: [f32; {len(candidate_edge_widths)}] = ["
    )
    lines.extend(f"    {rust_f32_number(width)}," for width in candidate_edge_widths)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_WIDTH_TRANSITION_COUNT: usize = {len(candidate_width_transitions)};"
    )
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_WIDTH_TRANSITION_EDGE_PAIRS: [[u32; 2]; {len(candidate_width_transitions)}] = ["
    )
    lines.extend(f"    [{first}, {second}]," for first, second, _ in candidate_width_transitions)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_WIDTH_TRANSITION_WIDTHS_M: [f32; {len(candidate_width_transitions)}] = ["
    )
    lines.extend(f"    {rust_f32_number(width)}," for _, _, width in candidate_width_transitions)
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_SEGMENT_BOUNDS: [[f32; 4]; {len(candidate_segment_bounds)}] = ["
    )
    lines.extend(
        "    [" + ", ".join(rust_f32_number(value) for value in bounds) + "],"
        for bounds in candidate_segment_bounds
    )
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_BOUNDARIES: [[f32; 4]; {len(candidate_road_boundaries)}] = ["
    )
    lines.extend(
        "    [" + ", ".join(rust_f32_number(value) for value in segment) + "],"
        for segment in candidate_road_boundaries
    )
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_BOUNDARY_BOUNDS: [[f32; 4]; {len(candidate_road_boundaries)}] = ["
    )
    lines.extend(
        "    [" + ", ".join(
            rust_f32_number(value)
            for value in (
                min(segment[0], segment[2]) - CAMPSITE_ROUTE_BOUNDS_PADDING_METERS,
                min(segment[1], segment[3]) - CAMPSITE_ROUTE_BOUNDS_PADDING_METERS,
                max(segment[0], segment[2]) + CAMPSITE_ROUTE_BOUNDS_PADDING_METERS,
                max(segment[1], segment[3]) + CAMPSITE_ROUTE_BOUNDS_PADDING_METERS,
            )
        ) + "],"
        for segment in candidate_road_boundaries
    )
    lines.append("];")
    for symbol, region in (
        ("CANDIDATE_CAFE_FOOTPRINT", cafe_region),
        ("CANDIDATE_COURT_FOOTPRINT", court_region),
    ):
        center = region["center_xz"]
        half_extents = region["half_extents_m"]
        values = (*center, *half_extents, region["cos_y"], region["sin_y"])
        lines.append(
            f"pub(crate) const {symbol}: [f32; 6] = ["
            + ", ".join(rust_f32_number(float(value)) for value in values)
            + "];"
        )
        lines.append("#[cfg(test)]")
        lines.append(
            f"pub(crate) const {symbol}_STATUS: &str = \"{region['status']}\";"
        )
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_TRIANGLES: [[f32; 6]; {len(candidate_triangles)}] = ["
    )
    lines.extend(
        "    [" + ", ".join(rust_f32_number(value) for value in triangle) + "],"
        for triangle in candidate_triangles
    )
    lines.append("];")
    lines.append(
        f"pub(crate) const CANDIDATE_ROAD_TRIANGLE_BOUNDS: [[f32; 4]; {len(candidate_triangle_bounds)}] = ["
    )
    lines.extend(
        "    [" + ", ".join(rust_f32_number(value) for value in bounds) + "],"
        for bounds in candidate_triangle_bounds
    )
    lines.extend(["];", ""])
    return "\n".join(lines)


def main() -> None:
    first_points, second_points, site_roads = local_campsite_routes()
    road_render_plan = compile_road_render_plan(site_roads)
    OUTPUT_PATH.write_text(
        render_module(first_points, second_points, site_roads, road_render_plan),
        encoding="utf-8",
        newline="\n",
    )
    subprocess.run(["rustfmt", "--edition", "2021", str(OUTPUT_PATH)], check=True)


if __name__ == "__main__":
    main()
