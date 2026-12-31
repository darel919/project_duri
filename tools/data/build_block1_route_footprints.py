import argparse
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


REPO_ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO_ROOT / "tools"))

from geo_to_local import M_PER_DEG_LAT, M_PER_DEG_LON, ORIGIN_LAT, ORIGIN_LON, wgs84_to_local_xz


ROUTE_SOURCE_PATH = Path(__file__).resolve().parent / "block1-geospatial-reference.geojson"
EVIDENCE_DIR = REPO_ROOT / "docs" / "evidence" / "block1-route"
SNAPSHOT_PATH = EVIDENCE_DIR / "overpass-snapshot.json"
OUTPUT_PATH = EVIDENCE_DIR / "footprints.geojson"
OVERPASS_URL = "https:" + "/" * 2 + "overpass-api.de/api/interpreter"
ROUTE_IDS = (
    "cafe-to-gate-3-osm-pedestrian-route",
    "gate-3-to-merapi-court-osm-pedestrian-approach",
)
QUERY_PADDING_M = 120.0
CORRIDOR_HALF_WIDTH_M = 100.0
TOLERANCE_M = 1e-7
TAGS = (
    "area",
    "building",
    "building:part",
    "landcover",
    "landuse",
    "leisure",
    "natural",
    "sport",
    "surface",
    "amenity",
    "access",
    "material",
)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def json_bytes(document: dict) -> bytes:
    return (json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def write_json(path: Path, document: dict) -> str:
    content = json_bytes(document)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return hashlib.sha256(content).hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def get_routes(document: dict) -> list[dict]:
    indexed = {feature.get("id"): feature for feature in document.get("features", [])}
    routes = []
    for route_id in ROUTE_IDS:
        feature = indexed.get(route_id)
        if not isinstance(feature, dict):
            raise ValueError(f"missing committed route: {route_id}")
        geometry = feature.get("geometry", {})
        if geometry.get("type") == "LineString":
            lines = [geometry.get("coordinates", [])]
        elif geometry.get("type") == "MultiLineString":
            lines = geometry.get("coordinates", [])
        else:
            raise ValueError(f"unsupported route geometry for {route_id}")
        if not lines or any(len(line) < 2 for line in lines):
            raise ValueError(f"route has no usable line coordinates: {route_id}")
        routes.append({"id": route_id, "properties": feature.get("properties", {}), "lines": lines})
    return routes


def route_bounds(routes: list[dict], padding_m: float) -> tuple[float, float, float, float]:
    positions = [point for route in routes for line in route["lines"] for point in line]
    lat_padding = padding_m / M_PER_DEG_LAT
    lon_padding = padding_m / M_PER_DEG_LON
    return (
        min(point[1] for point in positions) - lat_padding,
        min(point[0] for point in positions) - lon_padding,
        max(point[1] for point in positions) + lat_padding,
        max(point[0] for point in positions) + lon_padding,
    )


def format_bounds(bounds: tuple[float, float, float, float]) -> str:
    return ",".join(f"{value:.9f}" for value in bounds)


def build_query(bounds: tuple[float, float, float, float]) -> str:
    bbox = format_bounds(bounds)
    selectors = [f'{object_type}["{tag}"]({bbox});' for object_type in ("way", "relation") for tag in TAGS if tag != "area"]
    return "[out:json][timeout:180];(" + "".join(selectors) + ");out meta geom;"


def fetch_snapshot(routes: list[dict]) -> dict:
    bounds = route_bounds(routes, QUERY_PADDING_M)
    query = build_query(bounds)
    request = Request(
        OVERPASS_URL,
        data=urlencode({"data": query}).encode("utf-8"),
        headers={"User-Agent": "project-duri-route-footprints/1.0"},
    )
    with urlopen(request, timeout=240) as response:
        raw_content = response.read()
    payload = json.loads(raw_content.decode("utf-8"))
    elements = []
    for source in payload.get("elements", []):
        tags = {key: value for key, value in source.get("tags", {}).items() if key in TAGS}
        if not any(key in tags for key in TAGS if key != "area"):
            continue
        entry = {
            "type": source.get("type"),
            "id": source.get("id"),
            "version": source.get("version"),
            "timestamp": source.get("timestamp"),
            "tags": tags,
        }
        if source.get("type") == "way":
            entry["geometry"] = [
                [point["lon"], point["lat"]]
                for point in source.get("geometry", [])
                if "lon" in point and "lat" in point
            ]
        elif source.get("type") == "relation":
            entry["members"] = [
                {
                    "type": member.get("type"),
                    "ref": member.get("ref"),
                    "role": member.get("role"),
                    "geometry": [
                        [point["lon"], point["lat"]]
                        for point in member.get("geometry", [])
                        if "lon" in point and "lat" in point
                    ],
                }
                for member in source.get("members", [])
            ]
        elements.append(entry)
    elements.sort(key=lambda item: (item["type"], item["id"]))
    return {
        "schema_version": 1,
        "source": "OpenStreetMap Overpass API",
        "license": "ODbL-1.0",
        "attribution": "© OpenStreetMap contributors",
        "endpoint": OVERPASS_URL,
        "retrieved_at_utc": utc_now(),
        "osm_base_timestamp_utc": payload.get("osm3s", {}).get("timestamp_osm_base"),
        "query_bbox_south_west_north_east": list(bounds),
        "query": query,
        "included_tag_keys": list(TAGS),
        "raw_response_sha256": hashlib.sha256(raw_content).hexdigest(),
        "raw_response_element_count": len(payload.get("elements", [])),
        "sanitized_element_count": len(elements),
        "elements": elements,
    }


def assert_snapshot_covers_routes(snapshot: dict, routes: list[dict]) -> None:
    saved = snapshot.get("query_bbox_south_west_north_east")
    if not isinstance(saved, list) or len(saved) != 4:
        raise ValueError("snapshot is missing its query bounds")
    required = route_bounds(routes, CORRIDOR_HALF_WIDTH_M)
    actual = tuple(float(value) for value in saved)
    if required[0] < actual[0] or required[1] < actual[1] or required[2] > actual[2] or required[3] > actual[3]:
        raise ValueError("snapshot does not cover the committed route corridor; rerun with --refresh")


def same_point(first: list[float], second: list[float]) -> bool:
    return abs(first[0] - second[0]) <= 1e-10 and abs(first[1] - second[1]) <= 1e-10


def signed_area(ring: list[list[float]]) -> float:
    return sum(
        first[0] * second[1] - second[0] * first[1]
        for first, second in zip(ring, ring[1:])
    ) / 2.0


def point_in_ring(point: list[float], ring: list[list[float]]) -> bool:
    inside = False
    x, y = point
    for first, second in zip(ring, ring[1:]):
        x1, y1 = first
        x2, y2 = second
        if (y1 > y) != (y2 > y):
            crossing_x = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < crossing_x:
                inside = not inside
    return inside


def rings_from_members(members: list[dict], role: str) -> tuple[list[list[list[float]]], int]:
    segments = [member.get("geometry", []) for member in members if member.get("type") == "way" and member.get("role") == role and len(member.get("geometry", [])) >= 2]
    rings = []
    rejected = 0
    while segments:
        ring = segments.pop(0)
        changed = True
        while changed and not same_point(ring[0], ring[-1]):
            changed = False
            for index, segment in enumerate(segments):
                if same_point(ring[-1], segment[0]):
                    ring.extend(segment[1:])
                elif same_point(ring[-1], segment[-1]):
                    ring.extend(reversed(segment[:-1]))
                elif same_point(ring[0], segment[-1]):
                    ring = segment[:-1] + ring
                elif same_point(ring[0], segment[0]):
                    ring = list(reversed(segment[1:])) + ring
                else:
                    continue
                segments.pop(index)
                changed = True
                break
        if len(ring) >= 4 and same_point(ring[0], ring[-1]):
            rings.append(ring)
        else:
            rejected += 1
    return rings, rejected


def polygon_parts(element: dict) -> tuple[list[list[list[list[float]]]], int]:
    tags = element.get("tags", {})
    if tags.get("area") == "no":
        return [], 1
    if element.get("type") == "way":
        ring = element.get("geometry", [])
        if len(ring) < 4 or not same_point(ring[0], ring[-1]):
            return [], 1
        return [[ring]], 0
    outer, rejected_outer = rings_from_members(element.get("members", []), "outer")
    inner, rejected_inner = rings_from_members(element.get("members", []), "inner")
    polygons = [[ring] for ring in outer]
    for hole in inner:
        candidate = next((polygon for polygon in polygons if point_in_ring(hole[0], polygon[0])), None)
        if candidate is None:
            rejected_inner += 1
        else:
            candidate.append(hole)
    return polygons, rejected_outer + rejected_inner


def to_local_ring(ring: list[list[float]]) -> list[list[float]]:
    return [list(wgs84_to_local_xz(lat, lon)) for lon, lat in ring]


def point_segment_distance(point: list[float], first: list[float], second: list[float]) -> float:
    dx = second[0] - first[0]
    dz = second[1] - first[1]
    length_squared = dx * dx + dz * dz
    if length_squared == 0.0:
        return math.hypot(point[0] - first[0], point[1] - first[1])
    fraction = max(0.0, min(1.0, ((point[0] - first[0]) * dx + (point[1] - first[1]) * dz) / length_squared))
    nearest = [first[0] + fraction * dx, first[1] + fraction * dz]
    return math.hypot(point[0] - nearest[0], point[1] - nearest[1])


def segments_intersect(a: list[float], b: list[float], c: list[float], d: list[float]) -> bool:
    def orientation(first: list[float], second: list[float], third: list[float]) -> float:
        return (second[0] - first[0]) * (third[1] - first[1]) - (second[1] - first[1]) * (third[0] - first[0])

    first = orientation(a, b, c)
    second = orientation(a, b, d)
    third = orientation(c, d, a)
    fourth = orientation(c, d, b)

    def on_segment(start: list[float], point: list[float], end: list[float]) -> bool:
        return (
            min(start[0], end[0]) - TOLERANCE_M <= point[0] <= max(start[0], end[0]) + TOLERANCE_M
            and min(start[1], end[1]) - TOLERANCE_M <= point[1] <= max(start[1], end[1]) + TOLERANCE_M
        )

    if abs(first) <= TOLERANCE_M and on_segment(a, c, b):
        return True
    if abs(second) <= TOLERANCE_M and on_segment(a, d, b):
        return True
    if abs(third) <= TOLERANCE_M and on_segment(c, a, d):
        return True
    if abs(fourth) <= TOLERANCE_M and on_segment(c, b, d):
        return True
    return first * second < 0.0 and third * fourth < 0.0


def segment_distance(first: list[float], second: list[float], third: list[float], fourth: list[float]) -> float:
    if segments_intersect(first, second, third, fourth):
        return 0.0
    return min(
        point_segment_distance(first, third, fourth),
        point_segment_distance(second, third, fourth),
        point_segment_distance(third, first, second),
        point_segment_distance(fourth, first, second),
    )


def point_in_polygon(point: list[float], polygon: list[list[list[float]]]) -> bool:
    return point_in_ring(point, polygon[0]) and not any(point_in_ring(point, ring) for ring in polygon[1:])


def route_to_polygon_distance(route_lines: list[list[list[float]]], polygons: list[list[list[list[float]]]]) -> float:
    minimum = math.inf
    for line in route_lines:
        local_line = [list(wgs84_to_local_xz(lat, lon)) for lon, lat in line]
        for polygon in polygons:
            local_polygon = [to_local_ring(ring) for ring in polygon]
            if any(point_in_polygon(point, local_polygon) for point in local_line):
                return 0.0
            edges = [(first, second) for ring in local_polygon for first, second in zip(ring, ring[1:])]
            for route_first, route_second in zip(local_line, local_line[1:]):
                for polygon_first, polygon_second in edges:
                    distance = segment_distance(route_first, route_second, polygon_first, polygon_second)
                    if distance < minimum:
                        minimum = distance
                        if minimum <= TOLERANCE_M:
                            return 0.0
    return minimum


def ring_area(ring: list[list[float]]) -> float:
    return abs(signed_area(to_local_ring(ring)))


def geojson_signed_area(ring: list[list[float]]) -> float:
    return sum(
        first[0] * second[1] - second[0] * first[1]
        for first, second in zip(ring, ring[1:])
    ) / 2.0


def normalized_polygons(polygons: list[list[list[list[float]]]]) -> list[list[list[list[float]]]]:
    normalized = []
    for polygon in polygons:
        outer = polygon[0] if geojson_signed_area(polygon[0]) > 0.0 else list(reversed(polygon[0]))
        holes = [ring if geojson_signed_area(ring) < 0.0 else list(reversed(ring)) for ring in polygon[1:]]
        normalized.append([outer, *holes])
    return normalized


def polygon_area(polygons: list[list[list[list[float]]]]) -> float:
    return sum(max(0.0, ring_area(polygon[0]) - sum(ring_area(hole) for hole in polygon[1:])) for polygon in polygons)


def mapping_classes(tags: dict) -> list[str]:
    classes = []
    if "building" in tags or "building:part" in tags:
        classes.append("building")
    if "landuse" in tags:
        classes.append("landuse_area")
    if "landcover" in tags:
        classes.append("landcover_area")
    if "natural" in tags:
        classes.append("natural_area")
    if "leisure" in tags:
        classes.append("leisure_area")
    return classes


def feature_for_element(element: dict, routes: list[dict]) -> tuple[dict | None, int]:
    polygons, rejected_rings = polygon_parts(element)
    if not polygons:
        return None, rejected_rings
    tags = element.get("tags", {})
    classes = mapping_classes(tags)
    if not classes:
        return None, rejected_rings
    distances = {route["id"]: route_to_polygon_distance(route["lines"], polygons) for route in routes}
    nearby = {key: round(value, 1) for key, value in distances.items() if value <= CORRIDOR_HALF_WIDTH_M}
    if not nearby:
        return None, rejected_rings
    rings_by_polygon = [[to_local_ring(ring) for ring in polygon] for polygon in polygons]
    all_points = [point for polygon in rings_by_polygon for ring in polygon for point in ring]
    polygon_coordinates = normalized_polygons(polygons)
    if len(polygon_coordinates) == 1:
        geometry = {"type": "Polygon", "coordinates": polygon_coordinates[0]}
    else:
        geometry = {"type": "MultiPolygon", "coordinates": polygon_coordinates}
    properties = {
        "osm_type": element["type"],
        "osm_id": element["id"],
        "version": element.get("version"),
        "timestamp": element.get("timestamp"),
        "mapping_classes": classes,
        "tags": tags,
        "route_distance_m": nearby,
        "minimum_route_distance_m": round(min(distances.values()), 1),
        "area_m2_planar_approx": round(polygon_area(polygons), 2),
        "local_bounds_xz_m": [
            round(min(point[0] for point in all_points), 2),
            round(min(point[1] for point in all_points), 2),
            round(max(point[0] for point in all_points), 2),
            round(max(point[1] for point in all_points), 2),
        ],
        "license": "ODbL-1.0",
    }
    return {"type": "Feature", "id": f"osm-{element['type']}-{element['id']}", "properties": properties, "geometry": geometry}, rejected_rings


def count_by_class(features: list[dict]) -> dict[str, int]:
    counts = {"building": 0, "landuse_area": 0, "landcover_area": 0, "natural_area": 0, "leisure_area": 0}
    for feature in features:
        for value in feature["properties"]["mapping_classes"]:
            counts[value] += 1
    return counts


def route_metrics(routes: list[dict]) -> list[dict]:
    metrics = []
    for route in routes:
        length = sum(
            math.dist(wgs84_to_local_xz(first[1], first[0]), wgs84_to_local_xz(second[1], second[0]))
            for line in route["lines"]
            for first, second in zip(line, line[1:])
        )
        positions = [point for line in route["lines"] for point in line]
        metrics.append({
            "id": route["id"],
            "router_distance_m": route["properties"].get("router_distance_m"),
            "geometry_length_m_local_projection": round(length, 2),
            "coordinate_count": len(positions),
            "bbox_wgs84_west_south_east_north": [
                min(point[0] for point in positions),
                min(point[1] for point in positions),
                max(point[0] for point in positions),
                max(point[1] for point in positions),
            ],
        })
    return metrics


def build_evidence(snapshot: dict, routes: list[dict], snapshot_hash: str) -> tuple[dict, dict]:
    assert_snapshot_covers_routes(snapshot, routes)
    features = []
    rejected_rings = 0
    for element in snapshot.get("elements", []):
        if not isinstance(element, dict) or element.get("type") not in {"way", "relation"}:
            raise ValueError("snapshot contains an unsupported OSM object")
        polygon, rejected = feature_for_element(element, routes)
        rejected_rings += rejected
        if polygon is not None:
            features.append(polygon)
    features.sort(key=lambda feature: feature["id"])
    saved_bounds = tuple(float(value) for value in snapshot["query_bbox_south_west_north_east"])
    bbox_width_m = (saved_bounds[3] - saved_bounds[1]) * M_PER_DEG_LON
    bbox_height_m = (saved_bounds[2] - saved_bounds[0]) * M_PER_DEG_LAT
    source = {
        "name": "OpenStreetMap contributors",
        "endpoint": snapshot["endpoint"],
        "license": snapshot["license"],
        "attribution": snapshot["attribution"],
        "osm_base_timestamp_utc": snapshot.get("osm_base_timestamp_utc"),
        "retrieved_at_utc": snapshot.get("retrieved_at_utc"),
        "snapshot_path": str(SNAPSHOT_PATH.relative_to(REPO_ROOT)).replace("\\", "/"),
        "snapshot_sha256": snapshot_hash,
        "raw_response_sha256": snapshot.get("raw_response_sha256"),
        "query": snapshot.get("query"),
        "query_bbox_south_west_north_east": list(saved_bounds),
    }
    coverage = {
        "routes": route_metrics(routes),
        "corridor_half_width_m": CORRIDOR_HALF_WIDTH_M,
        "corridor_full_width_m": CORRIDOR_HALF_WIDTH_M * 2,
        "query_padding_m_beyond_corridor": QUERY_PADDING_M - CORRIDOR_HALF_WIDTH_M,
        "query_bbox_approx_width_m": round(bbox_width_m, 2),
        "query_bbox_approx_height_m": round(bbox_height_m, 2),
        "query_bbox_approx_area_km2": round(bbox_width_m * bbox_height_m / 1_000_000, 3),
        "returned_sanitized_osm_elements": snapshot.get("sanitized_element_count"),
        "included_polygon_features": len(features),
        "mapped_class_counts": count_by_class(features),
        "features_by_route": {
            route["id"]: sum(route["id"] in feature["properties"]["route_distance_m"] for feature in features)
            for route in routes
        },
        "unclosed_or_invalid_polygon_objects": rejected_rings,
    }
    document = {
        "type": "FeatureCollection",
        "name": "OpenStreetMap building and mapped landcover areas within 100 m of the committed Block 1 pedestrian routes",
        "metadata": {
            "schema_version": 1,
            "coordinate_reference_system": "OGC:CRS84",
            "local_projection": {
                "origin_latitude": ORIGIN_LAT,
                "origin_longitude": ORIGIN_LON,
                "meters_per_degree_latitude": M_PER_DEG_LAT,
                "meters_per_degree_longitude": M_PER_DEG_LON,
                "units": "metres",
                "axes": "x east; z south",
                "area_method": "planar shoelace area after the repository local equirectangular conversion",
            },
            "source": source,
            "coverage": coverage,
            "uncertainty": [
                "OSM contributors provide no per-feature horizontal accuracy or completeness guarantee.",
                "The route centerlines are existing OSM pedestrian-route outputs and are not surveyed paths.",
                "Only closed way areas and closed multipolygon relation rings are exported; incomplete or open area objects are omitted.",
                "A missing OSM feature is not evidence that the real-world feature is absent.",
                "Planar footprint areas may overlap where OSM objects overlap and are not unioned.",
                "This evidence is not a site survey and does not establish 1:1 field accuracy.",
            ],
        },
        "features": features,
    }
    summary = {
        "snapshot_sha256": snapshot_hash,
        "features_sha256": hashlib.sha256(json_bytes(document)).hexdigest(),
        "source_timestamp_utc": snapshot.get("osm_base_timestamp_utc"),
        "retrieved_at_utc": snapshot.get("retrieved_at_utc"),
        "coverage": coverage,
    }
    return document, summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    route_document = read_json(ROUTE_SOURCE_PATH)
    routes = get_routes(route_document)
    if args.refresh:
        snapshot = fetch_snapshot(routes)
        snapshot_hash = write_json(SNAPSHOT_PATH, snapshot)
    else:
        if not SNAPSHOT_PATH.exists():
            raise ValueError(f"missing source snapshot: {SNAPSHOT_PATH}")
        snapshot = read_json(SNAPSHOT_PATH)
        snapshot_hash = hashlib.sha256(SNAPSHOT_PATH.read_bytes()).hexdigest()
    document, summary = build_evidence(snapshot, routes, snapshot_hash)
    summary["features_sha256"] = write_json(OUTPUT_PATH, document)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
