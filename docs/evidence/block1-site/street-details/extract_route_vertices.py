import json
import re
import sys
from pathlib import Path

ORIGIN_LAT = 1.251290
ORIGIN_LON = 101.203248
M_PER_DEG_LAT = 110574.8053
M_PER_DEG_LON = 111293.1227

RUST_SOURCE = Path(sys.argv[1])
OUTPUT = Path(sys.argv[2])
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def array_body(text: str, name: str) -> str:
    start = text.index(f"const {name}:")
    open_index = text.index("= [", start) + 2
    depth = 0
    for index in range(open_index, len(text)):
        char = text[index]
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return text[open_index:index + 1]
    raise ValueError(f"unterminated array {name}")


def pairs(body: str) -> list[list[float]]:
    numbers = [float(value) for value in NUMBER.findall(body)]
    return [numbers[index:index + 2] for index in range(0, len(numbers), 2)]


def quads(body: str) -> list[list[float]]:
    numbers = [float(value) for value in NUMBER.findall(body)]
    return [numbers[index:index + 4] for index in range(0, len(numbers), 4)]


def local_to_wgs84(x_east: float, z_south: float) -> tuple[float, float]:
    lat = ORIGIN_LAT - z_south / M_PER_DEG_LAT
    lon = ORIGIN_LON + x_east / M_PER_DEG_LON
    return lat, lon


def main() -> None:
    text = RUST_SOURCE.read_text(encoding="utf-8")
    to_gate3 = pairs(array_body(text, "CAMPSITE_ROUTE_TO_GATE3_WAYPOINT_CENTERLINE"))
    approach = pairs(array_body(text, "CAMPSITE_ROUTE_TO_COURT_APPROACH_CENTERLINE"))
    segments = quads(array_body(text, "CAMPSITE_ROUTE_SEGMENTS"))
    vertices = to_gate3 + approach[1:]
    if len(to_gate3) != 95 or len(approach) != 88:
        raise SystemExit("unexpected waypoint array sizes")
    if len(vertices) != len(segments) + 1:
        raise SystemExit(f"vertex/segment mismatch {len(vertices)} vs {len(segments)}")
    for index, segment in enumerate(segments):
        if [segment[0], segment[1]] != vertices[index] or [segment[2], segment[3]] != vertices[index + 1]:
            raise SystemExit(f"segment {index} does not match centerline vertices")
    checkpoint_indices = [29, 94, 98, 108, 120, 145, 181]
    names = [
        "Kerinci Complex entrance",
        "Gate 3",
        "Gate 3 Main Road turn",
        "Sibayak Complex",
        "Tangki Putih",
        "Taman Kolaborasi",
        "Merapi Complex court (route end)",
    ]
    features = []
    route_coords = []
    for index, (x_east, z_south) in enumerate(vertices):
        lat, lon = local_to_wgs84(x_east, z_south)
        route_coords.append([round(lon, 9), round(lat, 9)])
    features.append({
        "type": "Feature",
        "properties": {"kind": "route_centerline", "vertex_count": len(vertices), "segment_count": len(segments)},
        "geometry": {"type": "LineString", "coordinates": route_coords},
    })
    for checkpoint_number, (vertex_index, name) in enumerate(zip(checkpoint_indices, names)):
        x_east, z_south = vertices[vertex_index]
        lat, lon = local_to_wgs84(x_east, z_south)
        features.append({
            "type": "Feature",
            "properties": {
                "kind": "checkpoint",
                "checkpoint": checkpoint_number,
                "name": name,
                "route_vertex_index": vertex_index,
                "local_x_m": round(x_east, 3),
                "local_z_m": round(z_south, 3),
                "wgs84_lat": round(lat, 9),
                "wgs84_lon": round(lon, 9),
                "status": "runtime_route_vertex_not_surveyed",
            },
            "geometry": {"type": "Point", "coordinates": [round(lon, 9), round(lat, 9)]},
        })
    document = {
        "type": "FeatureCollection",
        "metadata": {
            "description": "Runtime route centerline and checkpoint vertices from crates/sim/src/campsite_route_geometry.rs and crates/sim/src/itinerary.rs",
            "local_frame": "metres; x east, z south, origin WGS84 lat 1.251290 lon 101.203248 (tools/geo_to_local.py)",
            "projection": "lat = origin_lat - z/110574.8053; lon = origin_lon + x/111293.1227 (exact inverse of tools/geo_to_local.py)",
            "coordinates_note": "GeoJSON coordinates are WGS84 lon/lat; local metres are in properties.",
        },
        "features": features,
    }
    OUTPUT.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for feature in features[1:]:
        props = feature["properties"]
        print(props["checkpoint"], props["route_vertex_index"], props["name"], props["local_x_m"], props["local_z_m"], props["wgs84_lat"], props["wgs84_lon"])
    print("vertices", len(vertices), "segments", len(segments))


if __name__ == "__main__":
    main()
