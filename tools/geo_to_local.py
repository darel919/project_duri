import argparse
import json
import math
import re
import struct
import sys
from pathlib import Path


ORIGIN_LAT = 1.251290
ORIGIN_LON = 101.203248
M_PER_DEG_LAT = 110574.8053
M_PER_DEG_LON = 111293.1227


def wgs84_to_local_xz(lat: float, lon: float) -> tuple[float, float]:
    x_east = (lon - ORIGIN_LON) * M_PER_DEG_LON
    z_south = -(lat - ORIGIN_LAT) * M_PER_DEG_LAT
    return x_east, z_south


def wgs84_to_local(
    lat: float,
    lon: float,
    elevation: float = 0.0,
    origin_elevation: float = 0.0,
) -> tuple[float, float, float]:
    x_east, z_south = wgs84_to_local_xz(lat, lon)
    return x_east, elevation - origin_elevation, z_south


def local_to_blender(position: tuple[float, float, float]) -> tuple[float, float, float]:
    x_east, y_up, z_south = position
    return x_east, -z_south, y_up


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _positions(value: object) -> list[list[float]]:
    if not isinstance(value, list):
        return []
    if len(value) >= 2 and _is_number(value[0]) and _is_number(value[1]):
        return [value]
    found: list[list[float]] = []
    for child in value:
        found.extend(_positions(child))
    return found


def _collect_geojson(document: object) -> list[tuple[str, list[float]]]:
    if not isinstance(document, dict):
        raise ValueError("GeoJSON root must be an object")
    collected: list[tuple[str, list[float]]] = []

    def add_geometry(geometry: object, name: str) -> None:
        if not isinstance(geometry, dict):
            return
        if geometry.get("type") == "GeometryCollection":
            geometries = geometry.get("geometries", [])
            if not isinstance(geometries, list):
                raise ValueError("GeometryCollection geometries must be an array")
            for index, child in enumerate(geometries, 1):
                add_geometry(child, f"{name}_{index}")
            return
        positions = _positions(geometry.get("coordinates"))
        for index, position in enumerate(positions, 1):
            point_name = name if len(positions) == 1 else f"{name}_{index}"
            collected.append((point_name, position))

    document_type = document.get("type")
    if document_type == "FeatureCollection":
        features = document.get("features", [])
        if not isinstance(features, list):
            raise ValueError("FeatureCollection features must be an array")
        for index, feature in enumerate(features, 1):
            properties = feature.get("properties", {}) if isinstance(feature, dict) else {}
            feature_name = properties.get("name") if isinstance(properties, dict) else None
            add_geometry(feature.get("geometry") if isinstance(feature, dict) else None,
                         str(feature_name or f"FEATURE_{index}"))
    elif document_type == "Feature":
        properties = document.get("properties", {})
        feature_name = properties.get("name") if isinstance(properties, dict) else None
        add_geometry(document.get("geometry"), str(feature_name or "FEATURE"))
    else:
        add_geometry(document, str(document.get("name") or document_type or "GEOMETRY"))
    if not collected:
        raise ValueError("GeoJSON contains no coordinate positions")
    return collected


def _validate_coordinate(lat: float, lon: float, elevation: float) -> None:
    if not all(math.isfinite(value) for value in (lat, lon, elevation)):
        raise ValueError("coordinates and elevation must be finite numbers")
    if not -90.0 <= lat <= 90.0:
        raise ValueError("latitude must be between -90 and 90")
    if not -180.0 <= lon <= 180.0:
        raise ValueError("longitude must be between -180 and 180")


def _rust_ident(name: str) -> str:
    identifier = re.sub(r"[^A-Za-z0-9_]+", "_", name).strip("_").upper() or "POINT"
    if identifier[0].isdigit():
        identifier = f"P_{identifier}"
    if identifier in {
        "AS", "BREAK", "CONST", "CONTINUE", "CRATE", "ELSE", "ENUM", "EXTERN",
        "FALSE", "FN", "FOR", "IF", "IMPL", "IN", "LET", "LOOP", "MATCH", "MOD",
        "MOVE", "MUT", "PUB", "REF", "RETURN", "SELF", "STATIC", "STRUCT", "SUPER",
        "TRAIT", "TRUE", "TYPE", "UNSAFE", "USE", "WHERE", "WHILE",
    }:
        identifier = f"{identifier}_POINT"
    return identifier


def _local_f32(value: float) -> float:
    try:
        rounded, = struct.unpack("<f", struct.pack("<f", value))
    except OverflowError as error:
        raise ValueError("local coordinate exceeds the finite f32 range") from error
    if not math.isfinite(rounded):
        raise ValueError("local coordinate exceeds the finite f32 range")
    return rounded or 0.0


def convert_points(
    points: list[tuple[str, list[float]]], origin_elevation: float
) -> dict[str, object]:
    results: list[dict[str, object]] = []
    snippets: list[str] = []
    symbols: set[str] = set()
    for name, coordinate in points:
        lon, lat = float(coordinate[0]), float(coordinate[1])
        elevation = float(coordinate[2]) if len(coordinate) > 2 else origin_elevation
        _validate_coordinate(lat, lon, elevation)
        x, y, z = wgs84_to_local(lat, lon, elevation, origin_elevation)
        local = (_local_f32(x), _local_f32(y), _local_f32(z))
        blender = local_to_blender(local)
        base = _rust_ident(name)
        identifier = base
        suffix = 2
        while identifier in symbols:
            identifier = f"{base}_{suffix}"
            suffix += 1
        symbols.add(identifier)
        values = ", ".join(f"{value!r}f32" for value in local)
        snippets.append(f"pub const {identifier}: [f32; 3] = [{values}];")
        results.append({
            "name": name,
            "wgs84": [lat, lon, elevation],
            "local": {"x": local[0], "y": local[1], "z": local[2]},
            "blender": {"bx": blender[0], "by": blender[1], "bz": blender[2]},
            "rust": snippets[-1],
        })
    return {
        "origin": {"lat": ORIGIN_LAT, "lon": ORIGIN_LON, "scale_m_per_unit": 1.0},
        "points": results,
        "rust_world_snippets": snippets,
    }


def _read_geojson(path: str) -> object:
    if path == "-":
        return json.load(sys.stdin)
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("coordinates", nargs="*", type=float)
    parser.add_argument("--geojson", metavar="PATH")
    parser.add_argument("--name", default="POINT")
    parser.add_argument("--origin-elevation", type=float, default=0.0)
    arguments = parser.parse_args()
    try:
        if not math.isfinite(arguments.origin_elevation):
            raise ValueError("origin elevation must be finite")
        if arguments.geojson is not None:
            if arguments.coordinates:
                raise ValueError("provide either latitude/longitude or --geojson")
            points = _collect_geojson(_read_geojson(arguments.geojson))
        else:
            if len(arguments.coordinates) not in (2, 3):
                raise ValueError("provide latitude longitude [elevation] or --geojson PATH")
            lat, lon = arguments.coordinates[:2]
            elevation = arguments.coordinates[2] if len(arguments.coordinates) == 3 \
                else arguments.origin_elevation
            points = [(arguments.name, [lon, lat, elevation])]
        output = convert_points(points, arguments.origin_elevation)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
