from __future__ import annotations

import json
import math
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from geo_to_local import wgs84_to_local_xz


SOURCE_PATH = REPO_ROOT / "tools" / "data" / "block1-geospatial-reference.geojson"
OUTPUT_PATH = REPO_ROOT / "crates" / "sim" / "src" / "campsite_route.rs"
GATE3_WAYPOINT_ROUTE_FEATURE_ID = "cafe-to-gate-3-osm-pedestrian-route"
CAFE_ORIGIN_FEATURE_ID = "cafe-seating-origin"
GATE3_WAYPOINT_FEATURE_ID = "gate-3-entrance-reference"
ROUTE_HALF_WIDTH_METERS = 2.0
ROUTE_BOUNDS_PADDING_METERS = 0.01
MAX_ENDPOINT_SNAP_METERS = 10.0


def local_centerline() -> list[tuple[float, float]]:
    document = json.loads(SOURCE_PATH.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("geospatial reference is not an object")
    features = document.get("features")
    if not isinstance(features, list):
        raise ValueError("geospatial reference has no feature list")
    route = next(
        (feature for feature in features if feature.get("id") == GATE3_WAYPOINT_ROUTE_FEATURE_ID),
        None,
    )
    cafe = next(
        (feature for feature in features if feature.get("id") == CAFE_ORIGIN_FEATURE_ID),
        None,
    )
    waypoint = next(
        (feature for feature in features if feature.get("id") == GATE3_WAYPOINT_FEATURE_ID),
        None,
    )
    if not isinstance(route, dict):
        raise ValueError("geospatial reference has no mapped waypoint route")
    if not isinstance(cafe, dict) or not isinstance(waypoint, dict):
        raise ValueError("geospatial reference has no route endpoint controls")
    properties = route.get("properties")
    geometry = route.get("geometry")
    if not isinstance(properties, dict) or properties.get("role") != "reference_pedestrian_route":
        raise ValueError("mapped waypoint route does not have a pedestrian reference role")
    if not isinstance(geometry, dict) or geometry.get("type") != "LineString":
        raise ValueError("mapped waypoint route is not a LineString")
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        raise ValueError("mapped waypoint route has fewer than two coordinates")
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
        raise ValueError("mapped waypoint route references missing OSM road centerlines")
    points = []
    for coordinate in coordinates:
        if not isinstance(coordinate, list) or len(coordinate) < 2:
            raise ValueError("mapped waypoint route has an invalid coordinate")
        lon = float(coordinate[0])
        lat = float(coordinate[1])
        if not all(math.isfinite(value) for value in (lat, lon)):
            raise ValueError("mapped waypoint route contains a non-finite coordinate")
        if not -90.0 <= lat <= 90.0 or not -180.0 <= lon <= 180.0:
            raise ValueError("mapped waypoint route contains an invalid WGS84 coordinate")
        x, z = wgs84_to_local_xz(lat, lon)
        point = (round(x, 3), round(z, 3))
        if not all(math.isfinite(value) for value in point):
            raise ValueError("mapped waypoint route exceeds finite local coordinates")
        points.append(point)
    if any(math.dist(first, second) < 0.05 for first, second in zip(points, points[1:])):
        raise ValueError("mapped waypoint route contains a degenerate segment")
    for point, control in ((points[0], cafe), (points[-1], waypoint)):
        control_geometry = control.get("geometry")
        if not isinstance(control_geometry, dict) or control_geometry.get("type") != "Point":
            raise ValueError("mapped waypoint route endpoint control is not a Point")
        control_coordinates = control_geometry.get("coordinates")
        if not isinstance(control_coordinates, list) or len(control_coordinates) < 2:
            raise ValueError("mapped waypoint route endpoint control is invalid")
        control_x, control_z = wgs84_to_local_xz(
            float(control_coordinates[1]), float(control_coordinates[0])
        )
        if math.dist(point, (control_x, control_z)) > MAX_ENDPOINT_SNAP_METERS:
            raise ValueError("mapped waypoint route does not connect to its cafe and waypoint controls")
    route_length = sum(math.dist(first, second) for first, second in zip(points, points[1:]))
    expected_length = float(properties["router_distance_m"])
    if abs(route_length - expected_length) > 0.2:
        raise ValueError("mapped waypoint route geometry does not match its recorded distance")
    return points


def rust_number(value: float) -> str:
    rounded = 0.0 if abs(value) < 0.0005 else value
    return f"{rounded:.3f}"


def render_module(points: list[tuple[float, float]]) -> str:
    lines = [f"pub(crate) const CAMPSITE_ROUTE_CENTERLINE: [[f32; 2]; {len(points)}] = ["]
    lines.extend(f"    [{rust_number(x)}, {rust_number(z)}]," for x, z in points)
    lines.extend(
        [
            "];",
            f"pub(crate) const CAMPSITE_ROUTE_HALF_WIDTH_M: f32 = "
            f"{rust_number(ROUTE_HALF_WIDTH_METERS)};",
            f"pub(crate) const CAMPSITE_ROUTE_SEGMENT_BOUNDS: [[f32; 4]; {len(points) - 1}] = [",
        ]
    )
    padding = ROUTE_HALF_WIDTH_METERS + ROUTE_BOUNDS_PADDING_METERS
    for first, second in zip(points, points[1:]):
        bounds = (
            min(first[0], second[0]) - padding,
            min(first[1], second[1]) - padding,
            max(first[0], second[0]) + padding,
            max(first[1], second[1]) + padding,
        )
        lines.append(f"    [{', '.join(rust_number(value) for value in bounds)}],")
    lines.extend(["];", ""])
    return "\n".join(lines)


def main() -> None:
    OUTPUT_PATH.write_text(render_module(local_centerline()), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
