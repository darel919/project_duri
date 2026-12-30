import argparse
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


REPO_ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO_ROOT / "tools"))

from geo_to_local import M_PER_DEG_LAT, M_PER_DEG_LON, ORIGIN_LAT, ORIGIN_LON, wgs84_to_local_xz


DATA_PATH = Path(__file__).resolve().parent / "block1-geospatial-reference.geojson"
SITE_GEOJSON_PATH = REPO_ROOT / "docs" / "evidence" / "block1-site" / "site-footprints.geojson"
OSM_SNAPSHOT_PATH = REPO_ROOT / "docs" / "evidence" / "block1-site" / "openstreetmap-overpass-snapshot.json"
WORLD_PATH = REPO_ROOT / "crates" / "sim" / "src" / "world.rs"
OLC_ALPHABET = "23456789CFGHJMPQRVWX"
OLC_PAIR_RESOLUTIONS = (20.0, 1.0, 0.05, 0.0025, 0.000125)
ROUTER_HOST = "routing.openstreetmap.de"
ROUTER_PATH = "/routed-foot/route/v1/foot/"
OVERPASS_HOST = "overpass.private.coffee"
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


def maximum_route_centerline_offset(route_coordinates: list[list[float]], road_features: list[dict]) -> float:
    segments = []
    for feature in road_features:
        coordinates = geometry_coordinates(feature)
        projected = [wgs84_to_local_xz(point[1], point[0]) for point in coordinates]
        segments.extend((first, second) for first, second in zip(projected, projected[1:]))
    if not segments:
        raise ValueError("stored route has no OSM centerline source features")
    maximum_offset = 0.0
    for coordinate in route_coordinates:
        point = wgs84_to_local_xz(coordinate[1], coordinate[0])
        nearest = min(point_segment_distance(point, first, second) for first, second in segments)
        maximum_offset = max(maximum_offset, nearest)
    return maximum_offset


def route_source_features(route_coordinates: list[list[float]]) -> tuple[list[int], float, list[dict], str]:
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
    way_ids = []
    maximum_offset = 0.0
    for coordinate in route_coordinates:
        point = wgs84_to_local_xz(coordinate[1], coordinate[0])
        nearest_way = None
        nearest_distance = math.inf
        for way, first, second in segments:
            offset = point_segment_distance(point, first, second)
            if offset < nearest_distance:
                nearest_way = way
                nearest_distance = offset
        maximum_offset = max(maximum_offset, nearest_distance)
        way_id = int(nearest_way["id"])
        if not way_ids or way_ids[-1] != way_id:
            way_ids.append(way_id)
    by_id = {int(way["id"]): way for way in ways}
    road_features = []
    for way_id in dict.fromkeys(way_ids):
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
    return way_ids, maximum_offset, road_features, timestamp


def fetch_route() -> tuple[dict, list[dict], list[int], float, str]:
    gate_lat, gate_lon, _, _ = decode_plus_code(recover_short_code(GATE_PLUS_CODE, REFERENCE_PLUS_CODE))
    start = f"{ORIGIN_LON:.6f},{ORIGIN_LAT:.6f}"
    finish = f"{gate_lon:.9f},{gate_lat:.7f}"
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
    route_coordinates = route["routes"][0]["geometry"]["coordinates"]
    way_ids, maximum_offset, roads, osm_timestamp = route_source_features(route_coordinates)
    return route, roads, way_ids, maximum_offset, osm_timestamp


def copy_osm_feature(feature: dict, feature_id: str, role: str) -> dict:
    result = json.loads(json.dumps(feature))
    result["id"] = feature_id
    result["properties"]["role"] = role
    result["properties"]["source"] = "OpenStreetMap"
    result["properties"]["license"] = "ODbL-1.0"
    return result


def make_collection(route: dict, roads: list[dict], way_ids: list[int], maximum_offset: float, road_snapshot: str) -> dict:
    osm_features, site_snapshot = source_osm_features()
    runtime_court = read_runtime_court_anchor()
    cafe_pin_code = recover_short_code(CAFE_PLUS_CODE, REFERENCE_PLUS_CODE)
    court_code = recover_short_code(COURT_PLUS_CODE, REFERENCE_PLUS_CODE)
    gate_code = recover_short_code(GATE_PLUS_CODE, REFERENCE_PLUS_CODE)
    cafe_pin_lat, cafe_pin_lon, cafe_lat_resolution, cafe_lon_resolution = decode_plus_code(cafe_pin_code)
    court_lat, court_lon, court_lat_resolution, court_lon_resolution = decode_plus_code(court_code)
    gate_lat, gate_lon, gate_lat_resolution, gate_lon_resolution = decode_plus_code(gate_code)
    route_result = route["routes"][0]
    route_coordinates = route_result["geometry"]["coordinates"]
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
        copy_osm_feature(osm_features[OSM_COURT_WAY_ID], "osm-basketball-pitch-887556859", "osm_basketball_pitch_footprint"),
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
        {
            "type": "Feature",
            "id": "cafe-to-gate-3-osm-pedestrian-route",
            "properties": {
                "role": "reference_pedestrian_route",
                "source": "FOSSGIS routed-foot service using OpenStreetMap data",
                "license": "ODbL-1.0",
                "profile": "foot",
                "router_distance_m": route_result["distance"],
                "router_duration_s": route_result["duration"],
                "osm_way_ids_in_route_order": way_ids,
                "osm_road_snapshot_timestamp": road_snapshot,
                "max_route_to_osm_centerline_m": maximum_offset,
                "screenshot_distance_m": GOOGLE_ROUTE_DISTANCE_M,
                "screenshot_duration_min": GOOGLE_ROUTE_DURATION_MIN,
                "screenshot_route_label": "via Jl. Rangau - Duri",
                "screenshot_reference": "User-provided Google Maps walking-directions screenshot; route geometry not imported",
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            },
            "geometry": {"type": "LineString", "coordinates": route_coordinates},
        },
    ]
    return {
        "type": "FeatureCollection",
        "name": "Komplek PHR cafe, basketball court, Gate 3, and walking route references",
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
    required = (
        "cafe-seating-origin",
        "cafe-google-place-pin",
        "osm-cafe-building-173664276",
        "basketball-court-prd-anchor",
        "basketball-court-plus-code-centre",
        "osm-basketball-pitch-887556859",
        "gate-3-entrance-reference",
        "cafe-to-gate-3-osm-pedestrian-route",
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
    route_to_osm_centerline = maximum_route_centerline_offset(route_coordinates, stored_route_roads)
    recorded_centerline_offset = float(route_properties["max_route_to_osm_centerline_m"])
    if abs(route_to_osm_centerline - recorded_centerline_offset) > 0.02:
        raise ValueError("recorded route-to-OSM centerline deviation does not match the stored road geometry")
    osm_route_ids = route_properties["osm_way_ids_in_route_order"]
    stored_route_ids = {
        int(feature["properties"]["osm_id"])
        for feature in document.get("features", [])
        if feature.get("properties", {}).get("role") == "osm_route_road_centerline"
    }
    if not set(osm_route_ids).issubset(stored_route_ids):
        raise ValueError("route references an OSM way not present in the source data")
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
    }


def refresh_data() -> None:
    route, roads, way_ids, maximum_offset, road_snapshot = fetch_route()
    document = make_collection(route, roads, way_ids, maximum_offset, road_snapshot)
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
        print("PASS: Block 1 geospatial references and route checks")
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
        return 0
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
