import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROUTE_ENVELOPE = "overpass-route-box.json"
FEATURE_FILES = (
    ROUTE_ENVELOPE,
    "overpass-park-and-court-geometry.json",
    "overpass-tanks-parks-fences.json",
    "overpass-alt-name-search.json",
    "overpass-duri-name-search.json",
)
COUNT_FILE = "overpass-wide-feature-counts.json"
COUNT_LABELS = (
    "highway_street_lamp_nodes",
    "man_made_tank_like",
    "building_water_tower_or_tank",
    "leisure_park",
    "natural_tree",
    "barrier_fence",
    "barrier_wall",
    "building_all",
    "highway_all",
    "name_match_sibayak_tangki_kolaborasi_merapi",
)
KEPT_TAGS = frozenset({
    "name", "name:en", "alt_name", "highway", "surface", "width", "lanes", "maxspeed",
    "access", "foot", "sidewalk", "lit", "oneway", "building", "building:part",
    "building:levels", "building:material", "roof:shape", "roof:levels", "roof:height",
    "height", "min_height", "barrier", "fence_type", "entrance", "gate", "man_made",
    "leisure", "landuse", "natural", "amenity", "sport", "hoops", "tourism", "place",
    "power", "industrial", "emergency", "waterway", "water",
})
ROOF_KEYS = ("roof:shape", "roof:levels", "roof:height")
AREA_CATEGORIES = frozenset({"building", "landuse", "leisure", "natural", "amenity", "sport", "man_made"})
CLASS_KEYS = ("highway", "barrier", "entrance", "man_made", "leisure", "landuse", "natural", "amenity", "sport", "tourism", "place")
CHECKPOINT_RADIUS_M = 150.0
COURT_RADIUS_M = 45.0
PITCH_ID = 887556859
NAME_PATTERNS = {
    "Gate 3": "Gate 3",
    "Sibayak Complex": "Sibayak",
    "Tangki Putih": "Tangki",
    "Taman Kolaborasi": "Kolaborasi",
    "Gate 3 Main Road turn": "Rangau|Gate 3",
    "Kerinci Complex entrance": "Kerinci",
    "Merapi Complex court (route end)": "Merapi",
}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, document: dict) -> None:
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sanitize(document: dict) -> dict:
    for element in document.get("elements", []):
        element.pop("user", None)
        element.pop("uid", None)
    return document


def classify(tags: dict) -> tuple[str, str]:
    if tags.get("highway") == "street_lamp":
        return "street_lamp", "street_lamp"
    for key in CLASS_KEYS:
        if key in tags:
            return key, tags[key]
    if "building" in tags or "building:part" in tags:
        return "building", tags.get("building", tags.get("building:part"))
    return "other", "named" if "name" in tags else "untagged"


def project(lat: float, lon: float, wgs84_to_local_xz) -> list[float]:
    x_east, z_south = wgs84_to_local_xz(lat, lon)
    return [round(x_east, 3), round(z_south, 3)]


def element_geometry(element: dict, category: str, wgs84_to_local_xz) -> dict | None:
    if element["type"] == "node":
        return {"type": "Point", "coordinates": project(element["lat"], element["lon"], wgs84_to_local_xz)}
    raw = element.get("geometry") or []
    if len(raw) >= 2:
        coords = [project(point["lat"], point["lon"], wgs84_to_local_xz) for point in raw]
        closed = len(raw) >= 4 and raw[0] == raw[-1]
        if closed and category in AREA_CATEGORIES:
            return {"type": "Polygon", "coordinates": [coords]}
        return {"type": "LineString", "coordinates": coords}
    if "center" in element:
        center = element["center"]
        return {"type": "Point", "coordinates": project(center["lat"], center["lon"], wgs84_to_local_xz)}
    return None


def kept_tags(tags: dict) -> dict:
    return {key: value for key, value in tags.items() if key in KEPT_TAGS}


def build_features(documents: dict, wgs84_to_local_xz) -> list[dict]:
    features: dict[tuple[str, int], dict] = {}
    for file_name, document in documents.items():
        for element in document.get("elements", []):
            key = (element["type"], element["id"])
            if key in features:
                sources = features[key]["properties"]["sources"]
                if file_name not in sources:
                    sources.append(file_name)
                continue
            tags = element.get("tags", {})
            category, subtype = classify(tags)
            geometry = element_geometry(element, category, wgs84_to_local_xz)
            if geometry is None:
                continue
            features[key] = {
                "type": "Feature",
                "properties": {
                    "category": category,
                    "subtype": subtype,
                    "name": tags.get("name"),
                    "osm_type": element["type"],
                    "osm_id": element["id"],
                    "osm_version": element.get("version"),
                    "osm_timestamp": element.get("timestamp"),
                    "osm_changeset": element.get("changeset"),
                    "geometry_type": geometry["type"],
                    "sources": [file_name],
                    "tags": kept_tags(tags),
                },
                "geometry": geometry,
            }
    return sorted(features.values(), key=lambda feature: (feature["properties"]["category"], feature["properties"]["osm_id"]))


def segment_distance(point, start, end) -> float:
    dx = end[0] - start[0]
    dz = end[1] - start[1]
    length_sq = dx * dx + dz * dz
    t = 0.0
    if length_sq > 0:
        t = max(0.0, min(1.0, ((point[0] - start[0]) * dx + (point[1] - start[1]) * dz) / length_sq))
    return math.hypot(point[0] - (start[0] + t * dx), point[1] - (start[1] + t * dz))


def polyline_distance(point, coords) -> float:
    return min(segment_distance(point, coords[index], coords[index + 1]) for index in range(len(coords) - 1))


def ring_contains(point, ring) -> bool:
    inside = False
    for index in range(len(ring) - 1):
        x1, z1 = ring[index]
        x2, z2 = ring[index + 1]
        if (z1 > point[1]) != (z2 > point[1]):
            crossing = x1 + (point[1] - z1) * (x2 - x1) / (z2 - z1)
            if point[0] < crossing:
                inside = not inside
    return inside


def distance_to_feature(point, feature) -> tuple[float, bool]:
    geometry = feature["geometry"]
    coords = geometry["coordinates"]
    if geometry["type"] == "Point":
        return math.dist(point, coords), False
    if geometry["type"] == "LineString":
        return polyline_distance(point, coords), False
    ring = coords[0]
    if ring_contains(point, ring):
        return 0.0, True
    return polyline_distance(point, ring), False


def vertices_of(geometry: dict) -> list:
    if geometry["type"] == "Point":
        return [geometry["coordinates"]]
    if geometry["type"] == "LineString":
        return geometry["coordinates"]
    return geometry["coordinates"][0]


def gap_to_ring(feature, ring) -> float:
    vertices = vertices_of(feature["geometry"])
    if any(ring_contains(vertex, ring) for vertex in vertices):
        return 0.0
    from_feature = min(polyline_distance(vertex, ring) for vertex in vertices)
    from_ring = min(distance_to_feature(vertex, feature)[0] for vertex in ring[:-1])
    return min(from_feature, from_ring)


def summary(feature, distance: float, inside: bool) -> dict:
    props = feature["properties"]
    return {
        "category": props["category"],
        "subtype": props["subtype"],
        "name": props["name"],
        "osm_type": props["osm_type"],
        "osm_id": props["osm_id"],
        "distance_m": round(distance, 2),
        "inside": inside,
    }


def nearby(point, features, radius: float) -> list[dict]:
    rows = []
    for feature in features:
        distance, inside = distance_to_feature(point, feature)
        if distance <= radius:
            rows.append(summary(feature, distance, inside))
    return sorted(rows, key=lambda row: row["distance_m"])


def nearest_by_category(point, features) -> dict:
    best: dict[str, dict] = {}
    for feature in features:
        distance, inside = distance_to_feature(point, feature)
        category = feature["properties"]["category"]
        if category not in best or distance < best[category]["distance_m"]:
            best[category] = summary(feature, distance, inside)
    return best


def name_matches(pattern: str, features) -> list[dict]:
    matcher = re.compile(pattern, re.IGNORECASE)
    rows = []
    for feature in features:
        props = feature["properties"]
        if props["name"] and matcher.search(props["name"]):
            rows.append({
                "category": props["category"],
                "subtype": props["subtype"],
                "name": props["name"],
                "osm_type": props["osm_type"],
                "osm_id": props["osm_id"],
            })
    return rows


def bend_degrees(vertices, index: int) -> float:
    ax, az = vertices[index - 1]
    bx, bz = vertices[index]
    cx, cz = vertices[index + 1]
    turn = math.degrees(math.atan2(cz - bz, cx - bx) - math.atan2(bz - az, bx - ax))
    return round((turn + 180.0) % 360.0 - 180.0, 2)


def checkpoint_report(feature: dict, vertices, features) -> dict:
    props = feature["properties"]
    index = props["route_vertex_index"]
    point = vertices[index]
    near = nearby(point, features, CHECKPOINT_RADIUS_M)
    pattern = NAME_PATTERNS.get(props["name"])
    bend = bend_degrees(vertices, index) if 0 < index < len(vertices) - 1 else None
    return {
        "checkpoint": props["checkpoint"],
        "name": props["name"],
        "route_vertex_index": index,
        "local_m": point,
        "runtime_local_m": [props["local_x_m"], props["local_z_m"]],
        "wgs84": [props["wgs84_lat"], props["wgs84_lon"]],
        "route_bend_deg": bend,
        "features_within_150m_by_category": dict(Counter(row["category"] for row in near)),
        "named_features_within_150m": [row for row in near if row["name"]][:15],
        "containing_features": [row for row in near if row["inside"]],
        "nearest_by_category": nearest_by_category(point, features),
        "name_pattern": pattern,
        "name_pattern_matches": name_matches(pattern, features) if pattern else [],
    }


def highway_junctions(features) -> list[dict]:
    ends: dict[tuple[float, float], dict] = defaultdict(dict)
    for feature in features:
        if feature["properties"]["category"] != "highway" or feature["geometry"]["type"] != "LineString":
            continue
        coords = feature["geometry"]["coordinates"]
        for end in (coords[0], coords[-1]):
            ends[tuple(end)][feature["properties"]["osm_id"]] = feature["properties"]
    junctions = []
    for point, ways in ends.items():
        if len(ways) >= 2:
            junctions.append({
                "local_m": list(point),
                "ways": [
                    {"osm_id": way_id, "name": props["name"], "highway": props["subtype"], "surface": props["tags"].get("surface")}
                    for way_id, props in ways.items()
                ],
            })
    return junctions


def court_report(features, pitch: dict) -> dict:
    ring = pitch["geometry"]["coordinates"][0]
    gaps = []
    for feature in features:
        if feature is pitch:
            continue
        gaps.append((gap_to_ring(feature, ring), feature))
    gaps.sort(key=lambda item: item[0])
    within = [summary(feature, gap, False) for gap, feature in gaps if gap <= COURT_RADIUS_M]
    barrier_like = [summary(feature, gap, False) for gap, feature in gaps if feature["properties"]["category"] in ("barrier", "entrance") or "gate" in feature["properties"]["tags"]]
    return {
        "pitch_osm_id": pitch["properties"]["osm_id"],
        "pitch_vertices_local_m": ring[:-1],
        "radius_m": COURT_RADIUS_M,
        "features_within_radius_by_category": dict(Counter(row["category"] for row in within)),
        "features_within_radius": within,
        "nearest_barrier_or_entrance_or_gate": barrier_like[:5],
    }


def route_gap_rows(features, vertices) -> list[dict]:
    rows = []
    for feature in features:
        if feature["properties"]["category"] == "highway":
            continue
        gap = min(distance_to_feature(vertex, feature)[0] for vertex in vertices)
        rows.append(summary(feature, gap, False))
    return sorted(rows, key=lambda row: row["distance_m"])[:40]


def attribute_summary(features) -> dict:
    buildings = [f["properties"] for f in features if "building" in f["properties"]["tags"] or "building:part" in f["properties"]["tags"]]
    roads = [f["properties"] for f in features if "highway" in f["properties"]["tags"] and f["properties"]["subtype"] != "street_lamp"]
    barriers = [f["properties"] for f in features if "barrier" in f["properties"]["tags"]]
    return {
        "building_features": len(buildings),
        "building_levels_tag": sum("building:levels" in p["tags"] for p in buildings),
        "building_roof_tag": sum(any(k in p["tags"] for k in ROOF_KEYS) for p in buildings),
        "building_height_tag": sum("height" in p["tags"] for p in buildings),
        "road_features": len(roads),
        "road_surface_tag": sum("surface" in p["tags"] for p in roads),
        "road_width_tag": sum("width" in p["tags"] for p in roads),
        "road_lanes_tag": sum("lanes" in p["tags"] for p in roads),
        "road_highway_values": dict(Counter(p["subtype"] for p in roads)),
        "road_surface_values": dict(Counter(p["tags"]["surface"] for p in roads if "surface" in p["tags"])),
        "barrier_values": dict(Counter(p["tags"]["barrier"] for p in barriers)),
        "barrier_fence_type_values": dict(Counter(p["tags"]["fence_type"] for p in barriers if "fence_type" in p["tags"])),
        "street_lamp_features": sum(f["properties"]["category"] == "street_lamp" for f in features),
        "tree_features": sum(f["properties"]["subtype"] == "tree" for f in features),
    }


def count_block(features) -> dict:
    return {
        "features": len(features),
        "by_category": dict(Counter(f["properties"]["category"] for f in features)),
        "by_category_subtype": dict(Counter(f"{f['properties']['category']}={f['properties']['subtype']}" for f in features)),
        "attributes": attribute_summary(features),
    }


def wide_counts(document: dict) -> dict:
    totals = [int(element["tags"]["total"]) for element in document.get("elements", [])]
    return dict(zip(COUNT_LABELS, totals))


def timestamps(documents: dict) -> dict:
    return {name: document.get("osm3s", {}).get("timestamp_osm_base") for name, document in documents.items()}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("details_dir", type=Path)
    parser.add_argument("repo_tools", type=Path)
    arguments = parser.parse_args()
    sys.path.insert(0, str(arguments.repo_tools))
    from geo_to_local import wgs84_to_local_xz
    details = arguments.details_dir
    raw = details / "raw"
    documents = {}
    for name in FEATURE_FILES:
        documents[name] = sanitize(load_json(raw / name))
        write_json(raw / name, documents[name])
    count_document = sanitize(load_json(raw / COUNT_FILE))
    write_json(raw / COUNT_FILE, count_document)

    checkpoints_document = load_json(details / "route-checkpoints.geojson")
    route_feature = next(f for f in checkpoints_document["features"] if f["properties"]["kind"] == "route_centerline")
    vertices = [project(lat, lon, wgs84_to_local_xz) for lon, lat in route_feature["geometry"]["coordinates"]]
    checkpoint_features = [f for f in checkpoints_document["features"] if f["properties"]["kind"] == "checkpoint"]

    features = build_features(documents, wgs84_to_local_xz)
    route_features = [f for f in features if ROUTE_ENVELOPE in f["properties"]["sources"]]
    other_features = [f for f in features if ROUTE_ENVELOPE not in f["properties"]["sources"]]
    pitch = next(f for f in features if f["properties"]["osm_id"] == PITCH_ID and f["properties"]["category"] == "leisure")

    metadata = {
        "coordinate_frame": "local metres: x east, z south from origin WGS84 lat 1.251290 lon 101.203248 (tools/geo_to_local.py)",
        "source": "OpenStreetMap contributors via Overpass API, ODbL-1.0",
        "osm_base_timestamps": timestamps(documents),
        "note": "Contributor-mapped geometry and tags, not survey data. Missing features are not evidence of absence.",
    }
    write_json(details / "street-features-local.geojson", {
        "type": "FeatureCollection",
        "metadata": metadata,
        "features": features,
    })

    checkpoint_rows = [checkpoint_report(f, vertices, features) for f in checkpoint_features]
    junctions = highway_junctions(features)
    gate_points = [vertices[94], vertices[98]]
    gate_junctions = []
    for junction in junctions:
        distances = [round(math.dist(junction["local_m"], point), 2) for point in gate_points]
        if min(distances) <= CHECKPOINT_RADIUS_M:
            gate_junctions.append({**junction, "distance_from_gate3_m": distances[0], "distance_from_gate3_turn_m": distances[1]})
    park = next(f for f in features if f["properties"]["name"] == "Taman Kolaborasi")
    park_report = {
        "osm_id": park["properties"]["osm_id"],
        "tags": park["properties"]["tags"],
        "centroid_local_m": [round(sum(p[0] for p in park["geometry"]["coordinates"][0][:-1]) / (len(park["geometry"]["coordinates"][0]) - 1), 2),
                             round(sum(p[1] for p in park["geometry"]["coordinates"][0][:-1]) / (len(park["geometry"]["coordinates"][0]) - 1), 2)],
        "min_route_vertex_gap_m": round(min(distance_to_feature(v, park)[0] for v in vertices), 2),
        "nearest_route_vertex_index": min(range(len(vertices)), key=lambda i: distance_to_feature(vertices[i], park)[0]),
        "checkpoint5_distance_to_park_m": round(distance_to_feature(vertices[145], park)[0], 2),
    }
    evidence = {
        "metadata": metadata,
        "checkpoints": checkpoint_rows,
        "gate3_junctions_within_150m": gate_junctions,
        "taman_kolaborasi_park": park_report,
        "merapi_court": court_report(features, pitch),
        "nearest_features_to_route": route_gap_rows(features, vertices),
    }
    write_json(details / "checkpoint-evidence.json", evidence)

    counts = {
        "osm_base_timestamps": timestamps(documents),
        "route_envelope": count_block(route_features),
        "targeted_outside_route_envelope": count_block(other_features),
        "wide_box_counts_1.20_101.15_to_1.30_101.27": wide_counts(count_document),
    }
    write_json(details / "feature-counts.json", counts)

    for row in checkpoint_rows:
        print(row["checkpoint"], row["name"], row["route_vertex_index"], row["local_m"], "bend", row["route_bend_deg"], "name_matches", len(row["name_pattern_matches"]), "cats", row["features_within_150m_by_category"])
    print("park", park_report)
    print("court", evidence["merapi_court"]["features_within_radius_by_category"], evidence["merapi_court"]["nearest_barrier_or_entrance_or_gate"])
    print("counts route", counts["route_envelope"]["by_category"])
    print("wide", counts["wide_box_counts_1.20_101.15_to_1.30_101.27"])
    print("features", len(features), "route_features", len(route_features))


if __name__ == "__main__":
    main()
