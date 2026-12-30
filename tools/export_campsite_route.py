from __future__ import annotations

import json
import math
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from geo_to_local import wgs84_to_local_xz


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
    features: list[dict],
    label: str,
    start_control: tuple[float, float],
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
    road_way_ids = {
        int(feature["properties"]["osm_id"])
        for feature in features
        if isinstance(feature, dict)
        and isinstance(feature.get("properties"), dict)
        and feature["properties"].get("role") == "osm_route_road_centerline"
        and "osm_id" in feature["properties"]
    }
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


def local_campsite_routes() -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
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
    cafe_point = local_point(cafe, "cafe origin")
    waypoint_point = local_point(waypoint, "Gate 3 waypoint")
    court_point = local_point(court, "court Plus Code point")
    first_points = local_route_centerline(
        first_route,
        features,
        "Cafe-to-Gate 3 waypoint route",
        cafe_point,
        waypoint_point,
    )
    second_points = local_route_centerline(
        second_route,
        features,
        "Gate 3-to-court road approach",
        waypoint_point,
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
    return first_points, second_points


def rust_number(value: float) -> str:
    rounded = 0.0 if abs(value) < 0.0005 else value
    return f"{rounded:.3f}"


def render_module(
    first_points: list[tuple[float, float]],
    second_points: list[tuple[float, float]],
) -> str:
    route_definitions = (
        ("CAMPSITE_ROUTE_TO_GATE3_WAYPOINT_CENTERLINE", first_points),
        ("CAMPSITE_ROUTE_TO_COURT_APPROACH_CENTERLINE", second_points),
    )
    segment_pairs = [
        (first, second)
        for _, points in route_definitions
        for first, second in zip(points, points[1:])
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
    return "\n".join(lines)


def main() -> None:
    routes = local_campsite_routes()
    OUTPUT_PATH.write_text(render_module(*routes), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
