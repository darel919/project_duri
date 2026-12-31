import argparse
import json
import math
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


REPO_ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO_ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from geo_to_local import M_PER_DEG_LAT, M_PER_DEG_LON, ORIGIN_LAT, ORIGIN_LON, wgs84_to_local_xz
from owner_itinerary import merge_owner_itinerary, validate_owner_itinerary


DATA_PATH = Path(__file__).resolve().parent / "block1-geospatial-reference.geojson"
SITE_GEOJSON_PATH = REPO_ROOT / "docs" / "evidence" / "block1-site" / "site-footprints.geojson"
OSM_SNAPSHOT_PATH = REPO_ROOT / "docs" / "evidence" / "block1-site" / "openstreetmap-overpass-snapshot.json"
WORLD_PATH = REPO_ROOT / "crates" / "sim" / "src" / "world.rs"
OLC_ALPHABET = "23456789CFGHJMPQRVWX"
OLC_PAIR_RESOLUTIONS = (20.0, 1.0, 0.05, 0.0025, 0.000125)
ROUTER_HOST = "routing.openstreetmap.de"
ROUTER_PATH = "/routed-foot/route/v1/foot/"
OVERPASS_HOST = "overpass-api.de"
OVERPASS_PATH = "/api/interpreter"
URL_SCHEME = "https:" + "/" * 2
ROUTE_BOUNDS = (1.249, 101.190, 1.264, 101.207)
CAFE_PLUS_CODE = "7623+J77"
COURT_PLUS_CODE = "7623+PQC"
GATE_PLUS_CODE = "756V+XF3"
REFERENCE_PLUS_CODE = "6PH37623+G79"
OSM_CAFE_WAY_ID = 173664276
OSM_COURT_WAY_ID = 887556859
GOOGLE_ROUTE_DISTANCE_M = 2600.0
GOOGLE_ROUTE_DURATION_MIN = 35.0
COURT_LISTING_URL = URL_SCHEME + "id.trip.com/travel-guide/attraction/mandau/lapangan-bola-basket-pertamina-hulu-rokan-duri-137400709"
MERAPI_CONTEXT_URL = URL_SCHEME + "dzaka8ihsan25.blogspot.com/2025/02/"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def fetch_json(url: str) -> dict:
    request = Request(url, headers={"User-Agent": "project-duri-geodata/1.0"})
    with urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def recover_short_code(short_code: str, reference_code: str) -> str:
    normalized = short_code.upper()
    separator = normalized.find("+")
    if separator < 2 or separator > 6 or normalized.count("+") != 1:
        raise ValueError(f"invalid short Plus Code: {short_code}")
    reference_prefix = reference_code.upper().split("+", 1)[0]
    missing = 8 - separator
    if len(reference_prefix) < missing:
        raise ValueError("reference Plus Code cannot recover the short code")
    return reference_prefix[:missing] + normalized


def decode_plus_code(full_code: str) -> tuple[float, float, float, float]:
    normalized = full_code.upper()
    if normalized.count("+") != 1 or normalized.index("+") != 8:
        raise ValueError(f"invalid full Plus Code: {full_code}")
    digits = normalized.replace("+", "")
    if len(digits) < 10 or any(char not in OLC_ALPHABET for char in digits):
        raise ValueError(f"unsupported full Plus Code: {full_code}")
    latitude = -90.0
    longitude = -180.0
    pair_count = int(min(len(digits), 10) / 2)
    for pair_index in range(pair_count):
        resolution = OLC_PAIR_RESOLUTIONS[pair_index]
        latitude += OLC_ALPHABET.index(digits[pair_index * 2]) * resolution
        longitude += OLC_ALPHABET.index(digits[pair_index * 2 + 1]) * resolution
    latitude_resolution = OLC_PAIR_RESOLUTIONS[min(pair_count, 4)]
    longitude_resolution = latitude_resolution
    for char in digits[pair_count * 2 :]:
        row, column = divmod(OLC_ALPHABET.index(char), 4)
        latitude_resolution /= 5.0
        longitude_resolution /= 4.0
        latitude += row * latitude_resolution
        longitude += column * longitude_resolution
    return (
        latitude + latitude_resolution / 2.0,
        longitude + longitude_resolution / 2.0,
        latitude_resolution,
        longitude_resolution,
    )


def distance_xz(first: tuple[float, float], second: tuple[float, float]) -> float:
    return math.hypot(first[0] - second[0], first[1] - second[1])


def coordinate_distance(first: list[float], second: list[float]) -> float:
    first_xz = wgs84_to_local_xz(first[1], first[0])
    second_xz = wgs84_to_local_xz(second[1], second[0])
    return distance_xz(first_xz, second_xz)


def geometry_coordinates(feature: dict) -> list:
    geometry = feature.get("geometry")
    if not isinstance(geometry, dict):
        raise ValueError(f"feature {feature.get('id')} has no geometry")
    return geometry.get("coordinates", [])


def feature_index(document: dict) -> dict[str, dict]:
    return {feature["id"]: feature for feature in document.get("features", [])}


def source_osm_features() -> tuple[dict[int, dict], str]:
    document = read_json(SITE_GEOJSON_PATH)
    source_snapshot = read_json(OSM_SNAPSHOT_PATH)
    features = {
        feature.get("properties", {}).get("osm_id"): feature
        for feature in document.get("features", [])
    }
    timestamp = source_snapshot.get("osm3s", {}).get("timestamp_osm_base", "not recorded")
    required_ids = (OSM_CAFE_WAY_ID, OSM_COURT_WAY_ID)
    missing = [way_id for way_id in required_ids if way_id not in features]
    if missing:
        raise ValueError(f"existing OSM evidence is missing way ids: {missing}")
    return {way_id: features[way_id] for way_id in required_ids}, timestamp


def read_runtime_court_anchor() -> tuple[float, float, float]:
    source = WORLD_PATH.read_text(encoding="utf-8")
    match = re.search(
        r"pub const COURT_CENTER:\s*\[f32;\s*3\]\s*=\s*\[([^\]]+)\];",
        source,
    )
    if match is None:
        raise ValueError("could not read COURT_CENTER from crates/sim/src/world.rs")
    values = tuple(float(value.strip()) for value in match.group(1).split(","))
    if len(values) != 3:
        raise ValueError("COURT_CENTER must have three values")
    return values


def local_point_geometry(x_east: float, z_south: float) -> list[float]:
    return [ORIGIN_LON + x_east / M_PER_DEG_LON, ORIGIN_LAT - z_south / M_PER_DEG_LAT]


def project_ring(ring: list[list[float]]) -> list[tuple[float, float]]:
    return [wgs84_to_local_xz(point[1], point[0]) for point in ring]


def polygon_centroid_local(feature: dict) -> tuple[float, float]:
    coordinates = geometry_coordinates(feature)
    if feature["geometry"]["type"] != "Polygon" or not coordinates:
        raise ValueError(f"feature {feature.get('id')} must be a Polygon")
    ring = project_ring(coordinates[0])
    cross_sum = 0.0
    x_sum = 0.0
    z_sum = 0.0
    for first, second in zip(ring, ring[1:]):
        cross = first[0] * second[1] - second[0] * first[1]
        cross_sum += cross
        x_sum += (first[0] + second[0]) * cross
        z_sum += (first[1] + second[1]) * cross
    if abs(cross_sum) < 1e-9:
        raise ValueError(f"feature {feature.get('id')} has a degenerate polygon ring")
    return x_sum / (3.0 * cross_sum), z_sum / (3.0 * cross_sum)


def point_segment_distance(point: tuple[float, float], first: tuple[float, float], second: tuple[float, float]) -> float:
    dx = second[0] - first[0]
    dz = second[1] - first[1]
    length_squared = dx * dx + dz * dz
    if length_squared == 0.0:
        return distance_xz(point, first)
    projection = ((point[0] - first[0]) * dx + (point[1] - first[1]) * dz) / length_squared
    projection = max(0.0, min(1.0, projection))
    nearest = (first[0] + projection * dx, first[1] + projection * dz)
    return distance_xz(point, nearest)


def polygon_edge_distance(point: tuple[float, float], feature: dict) -> float:
    ring = project_ring(geometry_coordinates(feature)[0])
    return min(point_segment_distance(point, first, second) for first, second in zip(ring, ring[1:]))


def point_in_polygon(point: tuple[float, float], feature: dict) -> bool:
    ring = project_ring(geometry_coordinates(feature)[0])
    inside = False
    for first, second in zip(ring, ring[1:]):
        if (first[1] > point[1]) != (second[1] > point[1]):
            crossing_x = (second[0] - first[0]) * (point[1] - first[1]) / (second[1] - first[1]) + first[0]
            if point[0] < crossing_x:
                inside = not inside
    return inside


def line_length_local(coordinates: list[list[float]]) -> float:
    points = [wgs84_to_local_xz(point[1], point[0]) for point in coordinates]
    return sum(distance_xz(first, second) for first, second in zip(points, points[1:]))


def local_route_samples(route_coordinates: list[list[float]], maximum_step_m: float = 1.0) -> list[tuple[float, float]]:
    route_points = [wgs84_to_local_xz(point[1], point[0]) for point in route_coordinates]
    samples = []
    for first, second in zip(route_points, route_points[1:]):
        segment_length = distance_xz(first, second)
        sample_count = max(1, math.ceil(segment_length / maximum_step_m))
        samples.extend(
            (
                first[0] + (second[0] - first[0]) * sample_index / sample_count,
                first[1] + (second[1] - first[1]) * sample_index / sample_count,
            )
            for sample_index in range(sample_count)
        )
    if route_points:
        samples.append(route_points[-1])
    return samples


def maximum_route_centerline_offset(route_coordinates: list[list[float]], road_features: list[dict]) -> float:
    segments = []
    for feature in road_features:
        coordinates = geometry_coordinates(feature)
        projected = [wgs84_to_local_xz(point[1], point[0]) for point in coordinates]
        segments.extend((first, second) for first, second in zip(projected, projected[1:]))
    if not segments:
        raise ValueError("stored route has no OSM centerline source features")
    maximum_offset = 0.0
    for point in local_route_samples(route_coordinates):
        nearest = min(point_segment_distance(point, first, second) for first, second in segments)
        maximum_offset = max(maximum_offset, nearest)
    return maximum_offset


def initial_retrace_distance(
    route_coordinates: list[list[float]],
    reference_coordinates: list[list[float]],
    tolerance_m: float,
) -> float:
    reference_points = [wgs84_to_local_xz(point[1], point[0]) for point in reference_coordinates]
    reference_segments = list(zip(reference_points, reference_points[1:]))
    route_points = [wgs84_to_local_xz(point[1], point[0]) for point in route_coordinates]
    retraced = 0.0
    for first, second in zip(route_points, route_points[1:]):
        segment_length = distance_xz(first, second)
        midpoint = ((first[0] + second[0]) / 2.0, (first[1] + second[1]) / 2.0)
        nearest = min(point_segment_distance(midpoint, start, end) for start, end in reference_segments)
        if nearest > tolerance_m:
            break
        retraced += segment_length
    return retraced


def route_source_features(route_coordinate_sets: list[list[list[float]]]) -> tuple[list[list[int]], list[float], list[dict], str]:
    if not route_coordinate_sets or any(len(coordinates) < 2 for coordinates in route_coordinate_sets):
        raise ValueError("each routed pedestrian leg must have at least two coordinates")
    south, west, north, east = ROUTE_BOUNDS
    query = (
        "[out:json][timeout:45];"
        f'way["highway"]({south},{west},{north},{east});'
        "out meta geom;"
    )
    endpoint = URL_SCHEME + OVERPASS_HOST + OVERPASS_PATH
    request_url = endpoint + "?" + urlencode({"data": query})
    source = fetch_json(request_url)
    ways = [
        way
        for way in source.get("elements", [])
        if way.get("type") == "way" and len(way.get("geometry", [])) >= 2
    ]
    segments = []
    for way in ways:
        projected = [wgs84_to_local_xz(point["lat"], point["lon"]) for point in way["geometry"]]
        segments.extend((way, first, second) for first, second in zip(projected, projected[1:]))
    if not segments:
        raise ValueError("Overpass returned no road centerlines in the route bounds")
    route_way_ids = []
    route_maximum_offsets = []
    for route_coordinates in route_coordinate_sets:
        way_ids = []
        for coordinate in route_coordinates:
            point = wgs84_to_local_xz(coordinate[1], coordinate[0])
            nearest_way = None
            nearest_distance = math.inf
            for way, first, second in segments:
                offset = point_segment_distance(point, first, second)
                if offset < nearest_distance:
                    nearest_way = way
                    nearest_distance = offset
            way_id = int(nearest_way["id"])
            if not way_ids or way_ids[-1] != way_id:
                way_ids.append(way_id)
        route_way_ids.append(way_ids)
    by_id = {int(way["id"]): way for way in ways}
    road_features = []
    all_way_ids = dict.fromkeys(way_id for way_ids in route_way_ids for way_id in way_ids)
    for way_id in all_way_ids:
        way = by_id[way_id]
        tags = way.get("tags", {})
        road_features.append(
            {
                "type": "Feature",
                "id": f"osm-route-way-{way_id}",
                "properties": {
                    "role": "osm_route_road_centerline",
                    "osm_id": way_id,
                    "highway": tags.get("highway"),
                    "name": tags.get("name"),
                    "ref": tags.get("ref"),
                    "surface": tags.get("surface"),
                    "foot": tags.get("foot"),
                    "access": tags.get("access"),
                    "version": way.get("version"),
                    "timestamp": way.get("timestamp"),
                    "source": "OpenStreetMap",
                    "license": "ODbL-1.0",
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[point["lon"], point["lat"]] for point in way["geometry"]],
                },
            }
        )
    timestamp = source.get("osm3s", {}).get("timestamp_osm_base", "not recorded")
    road_by_id = {int(feature["properties"]["osm_id"]): feature for feature in road_features}
    route_maximum_offsets = [
        maximum_route_centerline_offset(
            route_coordinates,
            [road_by_id[way_id] for way_id in set(way_ids)],
        )
        for route_coordinates, way_ids in zip(route_coordinate_sets, route_way_ids)
    ]
    return route_way_ids, route_maximum_offsets, road_features, timestamp


def fetch_route(start_coordinate: tuple[float, float], finish_coordinate: tuple[float, float]) -> dict:
    start = f"{start_coordinate[0]:.9f},{start_coordinate[1]:.7f}"
    finish = f"{finish_coordinate[0]:.9f},{finish_coordinate[1]:.7f}"
    route_url = (
        URL_SCHEME
        + ROUTER_HOST
        + ROUTER_PATH
        + start
        + ";"
        + finish
        + "?overview=full&geometries=geojson&steps=true"
    )
    route = fetch_json(route_url)
    if route.get("code") != "Ok" or not route.get("routes"):
        raise ValueError(f"pedestrian router returned no route: {route.get('code')}")
    result = route["routes"][0]
    geometry = result.get("geometry", {})
    coordinates = geometry.get("coordinates", [])
    waypoints = route.get("waypoints", [])
    if geometry.get("type") != "LineString" or len(coordinates) < 2:
        raise ValueError("pedestrian router returned invalid route geometry")
    if len(waypoints) != 2:
        raise ValueError("pedestrian router returned invalid route waypoints")
    if not all(math.isfinite(float(result.get(key, math.nan))) for key in ("distance", "duration")):
        raise ValueError("pedestrian router returned invalid route distance or duration")
    return route


def fetch_court_entry_evidence(court_lat: float, court_lon: float) -> dict:
    query = (
        "[out:json][timeout:30];"
        f'(nwr["entrance"](around:120,{court_lat},{court_lon});'
        f'nwr["barrier"](around:120,{court_lat},{court_lon});way({OSM_COURT_WAY_ID}););'
        "out meta geom;"
    )
    endpoint = URL_SCHEME + OVERPASS_HOST + OVERPASS_PATH
    source = fetch_json(endpoint + "?" + urlencode({"data": query}))
    entrance_ids = []
    barrier_ids = []
    court_way = None
    for element in source.get("elements", []):
        tags = element.get("tags", {})
        element_id = f'{element.get("type")}/{element.get("id")}'
        if element.get("type") == "way" and int(element.get("id", -1)) == OSM_COURT_WAY_ID:
            court_way = element
        if "entrance" in tags:
            entrance_ids.append(element_id)
        if "barrier" in tags:
            barrier_ids.append(element_id)
    if court_way is None or len(court_way.get("geometry", [])) < 4:
        raise ValueError("Overpass did not return the current OSM basketball pitch geometry")
    return {
        "osm_snapshot_timestamp": source.get("osm3s", {}).get("timestamp_osm_base", "not recorded"),
        "search_radius_m": 120.0,
        "entrance_ids": entrance_ids,
        "barrier_ids": barrier_ids,
        "court_feature": {
            "type": "Feature",
            "id": f"way/{OSM_COURT_WAY_ID}",
            "properties": {
                "osm_id": OSM_COURT_WAY_ID,
                "version": court_way.get("version"),
                "timestamp": court_way.get("timestamp"),
                "tags": court_way.get("tags", {}),
            },
            "geometry": {
                "type": "Polygon",
                "coordinates": [
                    [[point["lon"], point["lat"]] for point in court_way["geometry"]]
                ],
            },
        },
    }


def copy_osm_feature(feature: dict, feature_id: str, role: str) -> dict:
    result = json.loads(json.dumps(feature))
    result["id"] = feature_id
    result["properties"]["role"] = role
    result["properties"]["source"] = "OpenStreetMap"
    result["properties"]["license"] = "ODbL-1.0"
    return result


def route_feature(
    feature_id: str,
    route: dict,
    way_ids: list[int],
    maximum_offset: float,
    road_snapshot: str,
    properties: dict | None = None,
) -> dict:
    route_result = route["routes"][0]
    route_waypoints = route.get("waypoints", [])
    route_properties = {
        "role": "reference_pedestrian_route",
        "source": "FOSSGIS routed-foot service using OpenStreetMap data",
        "license": "ODbL-1.0",
        "profile": "foot",
        "router_distance_m": route_result["distance"],
        "router_duration_s": route_result["duration"],
        "osm_way_ids_in_route_order": way_ids,
        "osm_road_snapshot_timestamp": road_snapshot,
        "max_route_to_osm_centerline_m": maximum_offset,
        "router_start_location": route_waypoints[0]["location"],
        "router_end_location": route_waypoints[-1]["location"],
        "router_start_snap_m": route_waypoints[0]["distance"],
        "router_end_snap_m": route_waypoints[-1]["distance"],
        "router_end_osm_way_id": way_ids[-1],
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if properties:
        route_properties.update(properties)
    return {
        "type": "Feature",
        "id": feature_id,
        "properties": route_properties,
        "geometry": {"type": "LineString", "coordinates": route_result["geometry"]["coordinates"]},
    }


def make_collection(
    cafe_route: dict,
    court_route: dict,
    roads: list[dict],
    route_way_ids: list[list[int]],
    route_maximum_offsets: list[float],
    road_snapshot: str,
    court_entry_evidence: dict,
) -> dict:
    osm_features, site_snapshot = source_osm_features()
    osm_features[OSM_COURT_WAY_ID] = court_entry_evidence["court_feature"]
    runtime_court = read_runtime_court_anchor()
    cafe_pin_code = recover_short_code(CAFE_PLUS_CODE, REFERENCE_PLUS_CODE)
    court_code = recover_short_code(COURT_PLUS_CODE, REFERENCE_PLUS_CODE)
    gate_code = recover_short_code(GATE_PLUS_CODE, REFERENCE_PLUS_CODE)
    cafe_pin_lat, cafe_pin_lon, cafe_lat_resolution, cafe_lon_resolution = decode_plus_code(cafe_pin_code)
    court_lat, court_lon, court_lat_resolution, court_lon_resolution = decode_plus_code(court_code)
    gate_lat, gate_lon, gate_lat_resolution, gate_lon_resolution = decode_plus_code(gate_code)
    court_feature = copy_osm_feature(
        osm_features[OSM_COURT_WAY_ID],
        "osm-basketball-pitch-887556859",
        "osm_basketball_pitch_footprint",
    )
    court_feature["properties"]["public_place_reference"] = COURT_LISTING_URL
    court_feature["properties"]["merapi_context_reference"] = MERAPI_CONTEXT_URL
    features = [
        {
            "type": "Feature",
            "id": "cafe-seating-origin",
            "properties": {
                "role": "locked_world_origin",
                "name": "Rock'an Cafe customer seating reference",
                "source": "PRD section 6.1 and docs/evidence/block1-site/control-points.csv",
                "status": "design_reference_not_surveyed",
                "full_plus_code": REFERENCE_PLUS_CODE,
                "local_x_m": 0.0,
                "local_z_m": 0.0,
            },
            "geometry": {"type": "Point", "coordinates": [ORIGIN_LON, ORIGIN_LAT]},
        },
        {
            "type": "Feature",
            "id": "cafe-google-place-pin",
            "properties": {
                "role": "google_place_pin_design_reference",
                "name": "Rock'an Cafe Google Maps listing pin",
                "source": "PRD section 6.2",
                "status": "design_reference_not_surveyed",
                "short_plus_code": CAFE_PLUS_CODE,
                "full_plus_code": cafe_pin_code,
                "reference_full_plus_code": REFERENCE_PLUS_CODE,
                "cell_height_m": cafe_lat_resolution * M_PER_DEG_LAT,
                "cell_width_m": cafe_lon_resolution * M_PER_DEG_LON,
                "local_x_m": wgs84_to_local_xz(cafe_pin_lat, cafe_pin_lon)[0],
                "local_z_m": wgs84_to_local_xz(cafe_pin_lat, cafe_pin_lon)[1],
            },
            "geometry": {"type": "Point", "coordinates": [cafe_pin_lon, cafe_pin_lat]},
        },
        copy_osm_feature(osm_features[OSM_CAFE_WAY_ID], "osm-cafe-building-173664276", "osm_cafe_building_footprint"),
        {
            "type": "Feature",
            "id": "basketball-court-prd-anchor",
            "properties": {
                "role": "runtime_basketball_court_anchor",
                "name": "PRD basketball arena anchor",
                "source": "PRD section 6.2 and crates/sim/src/world.rs COURT_CENTER",
                "status": "design_reference_not_surveyed",
                "full_plus_code_reference": court_code,
                "local_x_m": runtime_court[0],
                "local_y_m": runtime_court[1],
                "local_z_m": runtime_court[2],
            },
            "geometry": {"type": "Point", "coordinates": local_point_geometry(runtime_court[0], runtime_court[2])},
        },
        {
            "type": "Feature",
            "id": "basketball-court-plus-code-centre",
            "properties": {
                "role": "prd_plus_code_reference_point",
                "name": "Basketball court Plus Code cell centre",
                "source": "PRD section 6.2",
                "status": "design_reference_not_surveyed",
                "short_plus_code": COURT_PLUS_CODE,
                "full_plus_code": court_code,
                "reference_full_plus_code": REFERENCE_PLUS_CODE,
                "cell_height_m": court_lat_resolution * M_PER_DEG_LAT,
                "cell_width_m": court_lon_resolution * M_PER_DEG_LON,
                "local_x_m": wgs84_to_local_xz(court_lat, court_lon)[0],
                "local_z_m": wgs84_to_local_xz(court_lat, court_lon)[1],
            },
            "geometry": {"type": "Point", "coordinates": [court_lon, court_lat]},
        },
        court_feature,
        {
            "type": "Feature",
            "id": "gate-3-entrance-reference",
            "properties": {
                "role": "separate_gate_entrance",
                "name": "Gate 3 PT CPI, Jl. Rangau - Duri",
                "source": "User-provided Google Maps walking-directions screenshot",
                "status": "plus_code_reference_not_surveyed",
                "short_plus_code": GATE_PLUS_CODE,
                "full_plus_code": gate_code,
                "reference_full_plus_code": REFERENCE_PLUS_CODE,
                "cell_height_m": gate_lat_resolution * M_PER_DEG_LAT,
                "cell_width_m": gate_lon_resolution * M_PER_DEG_LON,
                "local_x_m": wgs84_to_local_xz(gate_lat, gate_lon)[0],
                "local_z_m": wgs84_to_local_xz(gate_lat, gate_lon)[1],
            },
            "geometry": {"type": "Point", "coordinates": [gate_lon, gate_lat]},
        },
        *roads,
        route_feature(
            "cafe-to-gate-3-osm-pedestrian-route",
            cafe_route,
            route_way_ids[0],
            route_maximum_offsets[0],
            road_snapshot,
            {
                "screenshot_distance_m": GOOGLE_ROUTE_DISTANCE_M,
                "screenshot_duration_min": GOOGLE_ROUTE_DURATION_MIN,
                "screenshot_route_label": "via Jl. Rangau - Duri",
                "screenshot_reference": "User-provided Google Maps walking-directions screenshot; route geometry not imported",
            },
        ),
        route_feature(
            "gate-3-to-merapi-court-osm-pedestrian-approach",
            court_route,
            route_way_ids[1],
            route_maximum_offsets[1],
            road_snapshot,
            {
                "start_feature_id": "gate-3-entrance-reference",
                "target_reference_feature_id": "basketball-court-plus-code-centre",
                "court_osm_feature_id": "osm-basketball-pitch-887556859",
                "destination_semantics": "nearest_routable_road_approach_to_court_plus_code",
                "court_entry_status": "unverified_no_mapped_entrance",
                "court_access_search_radius_m": court_entry_evidence["search_radius_m"],
                "court_access_osm_snapshot_timestamp": court_entry_evidence["osm_snapshot_timestamp"],
                "court_access_entrance_ids": court_entry_evidence["entrance_ids"],
                "court_access_barrier_ids": court_entry_evidence["barrier_ids"],
            },
        ),
    ]
    return {
        "type": "FeatureCollection",
        "name": "Komplek PHR cafe, basketball court, Gate 3 waypoint, and walking route references",
        "metadata": {
            "schema_version": 1,
            "coordinate_reference_system": "OGC:CRS84",
            "local_frame": {
                "units": "metres",
                "meters_per_unit": 1.0,
                "origin_lat": ORIGIN_LAT,
                "origin_lon": ORIGIN_LON,
                "x_axis": "east",
                "y_axis": "up",
                "z_axis": "south",
                "m_per_degree_lat": M_PER_DEG_LAT,
                "m_per_degree_lon": M_PER_DEG_LON,
            },
            "osm_attribution": "© OpenStreetMap contributors",
            "osm_license": "ODbL-1.0",
            "existing_site_snapshot_timestamp": site_snapshot,
            "existing_site_evidence": "docs/evidence/block1-site/site-footprints.geojson",
            "route_bounds_south_west_north_east": list(ROUTE_BOUNDS),
            "gate_plus_code_recovery_context": REFERENCE_PLUS_CODE,
        },
        "features": features,
    }


def validate_collection(document: dict) -> dict[str, float | int | str]:
    if document.get("type") != "FeatureCollection":
        raise ValueError("geospatial source must be a GeoJSON FeatureCollection")
    metadata = document.get("metadata", {})
    if metadata.get("schema_version") != 1:
        raise ValueError("unsupported geospatial source schema version")
    if metadata.get("osm_license") != "ODbL-1.0":
        raise ValueError("OpenStreetMap license metadata is missing")
    indexed = feature_index(document)
    validate_owner_itinerary(document)
    required = (
        "cafe-seating-origin",
        "cafe-google-place-pin",
        "osm-cafe-building-173664276",
        "basketball-court-prd-anchor",
        "basketball-court-plus-code-centre",
        "osm-basketball-pitch-887556859",
        "gate-3-entrance-reference",
        "cafe-to-gate-3-osm-pedestrian-route",
        "gate-3-to-merapi-court-osm-pedestrian-approach",
    )
    missing = [feature_id for feature_id in required if feature_id not in indexed]
    if missing:
        raise ValueError(f"geospatial source is missing features: {missing}")
    origin = indexed["cafe-seating-origin"]
    cafe_pin = indexed["cafe-google-place-pin"]
    cafe_building = indexed["osm-cafe-building-173664276"]
    court_anchor = indexed["basketball-court-prd-anchor"]
    court_code_point = indexed["basketball-court-plus-code-centre"]
    court_pitch = indexed["osm-basketball-pitch-887556859"]
    gate = indexed["gate-3-entrance-reference"]
    route = indexed["cafe-to-gate-3-osm-pedestrian-route"]
    court_route = indexed["gate-3-to-merapi-court-osm-pedestrian-approach"]
    origin_coordinate = geometry_coordinates(origin)
    if abs(origin_coordinate[0] - ORIGIN_LON) > 1e-10 or abs(origin_coordinate[1] - ORIGIN_LAT) > 1e-10:
        raise ValueError("cafe origin does not match tools/geo_to_local.py")
    runtime_court = read_runtime_court_anchor()
    anchor_properties = court_anchor["properties"]
    anchor = (float(anchor_properties["local_x_m"]), float(anchor_properties["local_z_m"]))
    if any(abs(anchor[index] - runtime_court[index * 2]) > 1e-5 for index in range(2)):
        raise ValueError("basketball court source anchor does not match crates/sim/src/world.rs")
    gate_properties = gate["properties"]
    recovered_gate_code = recover_short_code(gate_properties["short_plus_code"], REFERENCE_PLUS_CODE)
    if recovered_gate_code != gate_properties["full_plus_code"]:
        raise ValueError("Gate 3 short Plus Code recovery does not match the stored full code")
    origin_code_lat, origin_code_lon, origin_lat_resolution, origin_lon_resolution = decode_plus_code(
        origin["properties"]["full_plus_code"]
    )
    origin_code_center_offset = coordinate_distance(
        [origin_code_lon, origin_code_lat], geometry_coordinates(origin)
    )
    origin_code_half_diagonal = math.hypot(
        origin_lat_resolution * M_PER_DEG_LAT,
        origin_lon_resolution * M_PER_DEG_LON,
    ) / 2.0
    if origin_code_center_offset > origin_code_half_diagonal + 0.001:
        raise ValueError("locked cafe origin is outside its stated Plus Code cell")
    for feature, code_property in ((cafe_pin, "full_plus_code"), (court_code_point, "full_plus_code"), (gate, "full_plus_code")):
        lat, lon, _, _ = decode_plus_code(feature["properties"][code_property])
        coordinates = geometry_coordinates(feature)
        if coordinate_distance([lon, lat], coordinates) > 0.002:
            raise ValueError(f"Plus Code coordinate mismatch for {feature['id']}")
    origin_local = wgs84_to_local_xz(origin_coordinate[1], origin_coordinate[0])
    cafe_pin_local = wgs84_to_local_xz(geometry_coordinates(cafe_pin)[1], geometry_coordinates(cafe_pin)[0])
    court_code_local = wgs84_to_local_xz(geometry_coordinates(court_code_point)[1], geometry_coordinates(court_code_point)[0])
    gate_coordinate = geometry_coordinates(gate)
    gate_local = wgs84_to_local_xz(gate_coordinate[1], gate_coordinate[0])
    court_osm_local = polygon_centroid_local(court_pitch)
    court_tags = court_pitch["properties"].get("tags", {})
    if court_tags.get("leisure") != "pitch" or court_tags.get("sport") != "basketball":
        raise ValueError("OSM court way is not tagged as a basketball pitch")
    if not court_pitch["properties"].get("public_place_reference") or not court_pitch["properties"].get(
        "merapi_context_reference"
    ):
        raise ValueError("basketball court identity references are missing")
    cafe_edge_distance = polygon_edge_distance(origin_local, cafe_building)
    cafe_pin_boundary_distance = polygon_edge_distance(cafe_pin_local, cafe_building)
    cafe_pin_footprint_distance = 0.0 if point_in_polygon(cafe_pin_local, cafe_building) else cafe_pin_boundary_distance
    court_anchor_delta = (court_osm_local[0] - anchor[0], court_osm_local[1] - anchor[1])
    court_anchor_distance = distance_xz(court_osm_local, anchor)
    origin_to_court = distance_xz(origin_local, anchor)
    origin_to_gate = distance_xz(origin_local, gate_local)
    gate_to_court = distance_xz(gate_local, court_osm_local)
    route_coordinates = geometry_coordinates(route)
    if route["geometry"]["type"] != "LineString" or len(route_coordinates) < 2:
        raise ValueError("pedestrian route must be a non-empty LineString")
    route_properties = route["properties"]
    route_local_distance = line_length_local(route_coordinates)
    route_router_distance = float(route_properties["router_distance_m"])
    route_duration_min = float(route_properties["router_duration_s"]) / 60.0
    route_origin_snap = coordinate_distance(route_coordinates[0], origin_coordinate)
    route_gate_snap = coordinate_distance(route_coordinates[-1], gate_coordinate)
    stored_route_roads = [
        feature
        for feature in document.get("features", [])
        if feature.get("properties", {}).get("role") == "osm_route_road_centerline"
    ]
    osm_route_ids = route_properties["osm_way_ids_in_route_order"]
    road_by_id = {int(feature["properties"]["osm_id"]): feature for feature in stored_route_roads}
    stored_route_ids = set(road_by_id)
    if not set(osm_route_ids).issubset(stored_route_ids):
        raise ValueError("route references an OSM way not present in the source data")
    route_roads = [road_by_id[way_id] for way_id in set(osm_route_ids)]
    route_to_osm_centerline = maximum_route_centerline_offset(route_coordinates, route_roads)
    recorded_centerline_offset = float(route_properties["max_route_to_osm_centerline_m"])
    if abs(route_to_osm_centerline - recorded_centerline_offset) > 0.02:
        raise ValueError("recorded route-to-OSM centerline deviation does not match the stored road geometry")
    if route_origin_snap > 10.0 or route_gate_snap > 10.0:
        raise ValueError("route endpoints are more than 10 m from their mapped controls")
    if abs(route_local_distance - route_router_distance) > 5.0:
        raise ValueError("local route geometry length differs from the router distance by more than 5 m")
    if route_to_osm_centerline > 5.0:
        raise ValueError("route geometry is more than 5 m from its recorded OSM centerlines")
    displayed_distance_km = round(route_router_distance / 100.0) / 10.0
    if displayed_distance_km != GOOGLE_ROUTE_DISTANCE_M / 1000.0:
        raise ValueError("OSM route distance does not round to the screenshot's 2.6 km")
    if abs(route_duration_min - GOOGLE_ROUTE_DURATION_MIN) > 2.0:
        raise ValueError("OSM route duration differs from the screenshot's 35 min by more than 2 min")
    court_route_coordinates = geometry_coordinates(court_route)
    court_route_properties = court_route["properties"]
    if court_route["geometry"]["type"] != "LineString" or len(court_route_coordinates) < 2:
        raise ValueError("Gate 3 to court approach must be a non-empty LineString")
    if court_route_properties.get("destination_semantics") != "nearest_routable_road_approach_to_court_plus_code":
        raise ValueError("Gate 3 to court route endpoint semantics are not recorded")
    if court_route_properties.get("court_entry_status") != "unverified_no_mapped_entrance":
        raise ValueError("court entry status must preserve the unresolved mapped access")
    gate_to_court_start = coordinate_distance(court_route_coordinates[0], gate_coordinate)
    court_route_end = wgs84_to_local_xz(court_route_coordinates[-1][1], court_route_coordinates[-1][0])
    court_route_end_to_code = coordinate_distance(court_route_coordinates[-1], geometry_coordinates(court_code_point))
    router_end_location = court_route_properties["router_end_location"]
    router_start_location = court_route_properties["router_start_location"]
    court_route_geometry_start_snap = coordinate_distance(court_route_coordinates[0], router_start_location)
    court_route_geometry_end_snap = coordinate_distance(court_route_coordinates[-1], router_end_location)
    court_route_end_to_edge = polygon_edge_distance(court_route_end, court_pitch)
    court_code_to_edge = polygon_edge_distance(court_code_local, court_pitch)
    court_route_local_distance = line_length_local(court_route_coordinates)
    court_route_router_distance = float(court_route_properties["router_distance_m"])
    court_route_duration_min = float(court_route_properties["router_duration_s"]) / 60.0
    court_route_centerline_offset = maximum_route_centerline_offset(court_route_coordinates, stored_route_roads)
    recorded_court_centerline_offset = float(court_route_properties["max_route_to_osm_centerline_m"])
    court_route_start_snap = float(court_route_properties["router_start_snap_m"])
    court_route_end_snap = float(court_route_properties["router_end_snap_m"])
    court_route_ids = court_route_properties["osm_way_ids_in_route_order"]
    if not set(court_route_ids).issubset(stored_route_ids):
        raise ValueError("court approach references an OSM way not present in the source data")
    court_route_roads = [road_by_id[way_id] for way_id in set(court_route_ids)]
    court_route_centerline_offset = maximum_route_centerline_offset(court_route_coordinates, court_route_roads)
    if court_route_properties.get("router_end_osm_way_id") != court_route_ids[-1]:
        raise ValueError("court approach endpoint OSM way does not match its route-order coverage")
    if abs(court_route_centerline_offset - recorded_court_centerline_offset) > 0.02:
        raise ValueError("recorded Gate 3 to court centerline deviation does not match stored OSM roads")
    if court_route_geometry_start_snap > 0.2 or court_route_geometry_end_snap > 0.2:
        raise ValueError("Gate 3 to court route geometry does not match its router waypoint locations")
    if court_route_start_snap > 5.0 or gate_to_court_start > 5.0:
        raise ValueError("Gate 3 to court route does not start at the mapped Gate 3 waypoint")
    if abs(court_route_end_to_code - court_route_end_snap) > 0.2:
        raise ValueError("court approach endpoint does not match the recorded router snap distance")
    if abs(court_route_local_distance - court_route_router_distance) > 5.0:
        raise ValueError("Gate 3 to court route geometry length differs from its router distance by more than 5 m")
    if court_route_centerline_offset > 5.0:
        raise ValueError("Gate 3 to court route geometry is more than 5 m from its recorded OSM centerlines")
    if court_route_end_to_edge < 5.0:
        raise ValueError("court approach endpoint unexpectedly reaches the pitch without a recorded entrance")
    if court_route_properties.get("court_access_entrance_ids") or court_route_properties.get("court_access_barrier_ids"):
        raise ValueError("court access evidence changed; review the route endpoint before accepting it")
    south, west, north, east = ROUTE_BOUNDS
    if any(not (west <= coordinate[0] <= east and south <= coordinate[1] <= north) for coordinate in court_route_coordinates):
        raise ValueError("Gate 3 to court route extends outside the recorded Overpass coverage bounds")
    return_distance = initial_retrace_distance(court_route_coordinates, route_coordinates, 5.0)
    if return_distance < court_route_local_distance * 0.8:
        raise ValueError("Gate 3 to court route no longer follows the recorded campsite return path")
    if not point_in_polygon(court_code_local, court_pitch):
        raise ValueError("court Plus Code point is outside the OSM basketball pitch")
    if any(
        not (west <= point[0] <= east and south <= point[1] <= north)
        for ring in geometry_coordinates(court_pitch)
        for point in ring
    ):
        raise ValueError("OSM court pitch extends outside the recorded route coverage bounds")
    return {
        "origin_plus_code_cell_center_offset_m": origin_code_center_offset,
        "cafe_origin_to_osm_building_edge_m": cafe_edge_distance,
        "cafe_google_pin_to_osm_building_footprint_m": cafe_pin_footprint_distance,
        "cafe_google_pin_to_osm_building_boundary_m": cafe_pin_boundary_distance,
        "basketball_prd_anchor_x_m": anchor[0],
        "basketball_prd_anchor_z_m": anchor[1],
        "basketball_osm_centroid_x_m": court_osm_local[0],
        "basketball_osm_centroid_z_m": court_osm_local[1],
        "basketball_osm_minus_prd_dx_m": court_anchor_delta[0],
        "basketball_osm_minus_prd_dz_m": court_anchor_delta[1],
        "basketball_osm_to_prd_anchor_m": court_anchor_distance,
        "origin_to_basketball_prd_anchor_m": origin_to_court,
        "origin_to_gate3_straight_m": origin_to_gate,
        "gate3_to_osm_basketball_centroid_m": gate_to_court,
        "origin_to_gate3_route_m": route_router_distance,
        "route_local_geometry_length_m": route_local_distance,
        "route_duration_min": route_duration_min,
        "route_point_count": len(route_coordinates),
        "route_start_snap_m": route_origin_snap,
        "route_gate_snap_m": route_gate_snap,
        "route_to_osm_centerline_max_m": route_to_osm_centerline,
        "route_osm_way_count": len(osm_route_ids),
        "route_vs_prd_165m_estimate_delta_m": route_router_distance - 165.0,
        "route_vs_prd_165m_estimate_ratio": route_router_distance / 165.0,
        "court_plus_code_to_runtime_anchor_m": distance_xz(court_code_local, anchor),
        "court_plus_code_to_osm_pitch_edge_m": court_code_to_edge,
        "gate3_to_court_approach_route_m": court_route_router_distance,
        "gate3_to_court_approach_duration_min": court_route_duration_min,
        "gate3_to_court_approach_point_count": len(court_route_coordinates),
        "gate3_to_court_approach_start_snap_m": gate_to_court_start,
        "gate3_to_court_approach_router_start_snap_m": court_route_start_snap,
        "gate3_to_court_approach_end_snap_m": court_route_end_to_code,
        "gate3_to_court_approach_edge_gap_m": court_route_end_to_edge,
        "gate3_to_court_approach_osm_centerline_max_m": court_route_centerline_offset,
        "gate3_to_court_approach_osm_way_count": len(court_route_properties["osm_way_ids_in_route_order"]),
        "gate3_to_court_approach_osm_unique_way_count": len(set(court_route_properties["osm_way_ids_in_route_order"])),
        "gate3_to_court_shared_cafe_gate_route_m": return_distance,
        "gate3_to_court_shared_cafe_gate_route_fraction": return_distance / court_route_local_distance,
        "gate3_to_court_entry_status": str(court_route_properties["court_entry_status"]),
    }


def refresh_data() -> None:
    previous_document = read_json(DATA_PATH)
    gate_lat, gate_lon, _, _ = decode_plus_code(recover_short_code(GATE_PLUS_CODE, REFERENCE_PLUS_CODE))
    court_lat, court_lon, _, _ = decode_plus_code(recover_short_code(COURT_PLUS_CODE, REFERENCE_PLUS_CODE))
    cafe_route = fetch_route((ORIGIN_LON, ORIGIN_LAT), (gate_lon, gate_lat))
    time.sleep(1.1)
    court_route = fetch_route((gate_lon, gate_lat), (court_lon, court_lat))
    route_coordinate_sets = [
        cafe_route["routes"][0]["geometry"]["coordinates"],
        court_route["routes"][0]["geometry"]["coordinates"],
    ]
    route_way_ids, route_maximum_offsets, roads, road_snapshot = route_source_features(route_coordinate_sets)
    court_entry = fetch_court_entry_evidence(court_lat, court_lon)
    document = make_collection(
        cafe_route,
        court_route,
        roads,
        route_way_ids,
        route_maximum_offsets,
        road_snapshot,
        court_entry,
    )
    document = merge_owner_itinerary(document, previous_document)
    DATA_PATH.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh-route", action="store_true")
    arguments = parser.parse_args()
    try:
        if arguments.refresh_route:
            refresh_data()
        document = read_json(DATA_PATH)
        metrics = validate_collection(document)
        indexed = feature_index(document)
        owner_cafe_route = indexed["cafe-to-gate-3-owner-foot"]["properties"]
        runtime_cafe_route = indexed["cafe-to-gate-3-osm-pedestrian-route"]["properties"]
        print("PASS: Block 1 geospatial references and route checks")
        print(
            "Owner Cafe-to-Gate 3 foot route: "
            f"{owner_cafe_route['router_distance_m']:.1f} m versus "
            f"{owner_cafe_route['screenshot_distance_m']:.0f} m screenshot; "
            f"{len(owner_cafe_route['osm_way_ids_in_route_order'])} ordered ways; "
            f"same sequence as runtime={runtime_cafe_route['owner_route_way_sequence_matches']}"
        )
        print(
            "Owner route comparison: "
            f"Gate 3 to Gate 4 {indexed['gate-3-to-gate-4-owner-foot']['properties']['alignment_status']}; "
            f"Gate 4 to Wisma Antara {indexed['gate-4-to-wisma-antar-inferred-foot']['properties']['alignment_status']}; "
            f"Wisma Antara to Cafe {indexed['wisma-antar-to-cafe-owner-foot']['properties']['alignment_status']}"
        )
        print(f"PRD cafe origin to OSM cafe building edge: {metrics['cafe_origin_to_osm_building_edge_m']:.2f} m")
        print(
            "PRD cafe map pin to OSM cafe building footprint: "
            f"{metrics['cafe_google_pin_to_osm_building_footprint_m']:.2f} m, "
            f"nearest boundary {metrics['cafe_google_pin_to_osm_building_boundary_m']:.2f} m"
        )
        print(
            "OSM basketball centroid vs PRD anchor: "
            f"dx={metrics['basketball_osm_minus_prd_dx_m']:.2f} m, "
            f"dz={metrics['basketball_osm_minus_prd_dz_m']:.2f} m, "
            f"distance={metrics['basketball_osm_to_prd_anchor_m']:.2f} m"
        )
        print(f"Cafe to PRD basketball anchor: {metrics['origin_to_basketball_prd_anchor_m']:.2f} m straight line")
        print(f"Cafe to Gate 3: {metrics['origin_to_gate3_straight_m']:.2f} m straight line")
        print(f"Gate 3 to OSM basketball centroid: {metrics['gate3_to_osm_basketball_centroid_m']:.2f} m")
        print(f"Court Plus Code centre is inside the OSM pitch: edge {metrics['court_plus_code_to_osm_pitch_edge_m']:.2f} m")
        print(
            "Cafe to Gate 3 OSM walking route: "
            f"{metrics['origin_to_gate3_route_m']:.1f} m, "
            f"{metrics['route_duration_min']:.1f} min, "
            f"{metrics['route_point_count']} points, "
            f"{metrics['route_osm_way_count']} OSM ways"
        )
        print(
            "Route checks: "
            f"local length {metrics['route_local_geometry_length_m']:.1f} m, "
            f"start snap {metrics['route_start_snap_m']:.2f} m, "
            f"Gate 3 snap {metrics['route_gate_snap_m']:.2f} m, "
            f"maximum OSM centerline offset {metrics['route_to_osm_centerline_max_m']:.3f} m"
        )
        print(
            "Compared with the PRD's 165 m estimated cafe-to-court street route: "
            f"+{metrics['route_vs_prd_165m_estimate_delta_m']:.1f} m, "
            f"{metrics['route_vs_prd_165m_estimate_ratio']:.2f}x"
        )
        print(
            "Gate 3 to Merapi court mapped road approach: "
            f"{metrics['gate3_to_court_approach_route_m']:.1f} m, "
            f"{metrics['gate3_to_court_approach_duration_min']:.1f} min, "
            f"{metrics['gate3_to_court_approach_point_count']} points, "
            f"{metrics['gate3_to_court_approach_osm_unique_way_count']} unique OSM ways"
        )
        print(
            "Approach coverage: "
            f"Gate 3 snap {metrics['gate3_to_court_approach_start_snap_m']:.2f} m, "
            f"court Plus Code snap {metrics['gate3_to_court_approach_end_snap_m']:.2f} m, "
            f"pitch edge gap {metrics['gate3_to_court_approach_edge_gap_m']:.2f} m, "
            f"OSM centerline offset {metrics['gate3_to_court_approach_osm_centerline_max_m']:.3f} m"
        )
        print(
            "Mapped return path: "
            f"{metrics['gate3_to_court_shared_cafe_gate_route_m']:.1f} m overlaps the reverse Cafe to Gate 3 route "
            f"({metrics['gate3_to_court_shared_cafe_gate_route_fraction']:.1%}); "
            f"court entry status {metrics['gate3_to_court_entry_status']}"
        )
        return 0
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
