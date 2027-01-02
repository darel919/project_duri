import hashlib
import math
import statistics
from pathlib import Path

from geo_to_local import wgs84_to_local_xz


LEGACY_WORLD_SHA256 = "13d9fda48e2c236eccbc939547149d5d0b1ef4898a7ae12ef5e6246c302e93b9"
PINNED_REVISION = "9d9d8928abbe70fffa4c2603a422eb5b59767987"
PINNED_INPUTS = {
    "docs/evidence/block1-site/site-footprints.geojson":
        "16761b3d4fc01515a2d9cf46afc1bce16f93c1bbd0f23ff117f486dbc8b12b93",
    "docs/evidence/block1-route/footprints.geojson":
        "8a6f766908ad9b9c1bd5065240376eb7f9be73af64a4af133116872a9b086a66",
    "docs/evidence/block1-route/worldcover-cells.geojson":
        "fb8b6a72469d45cdba631d8693e2be2e755e64884190957e6d97a4bd9f149df6",
    "tools/data/block1-geospatial-reference.geojson":
        "cee3821688fa9b98bfb88ea267f2cdf8b9948f21e4bd4301a0cefa4205b3fec5",
    "docs/evidence/block1-site/street-details/street-features-local.geojson":
        "ce58cb42db7800834b5dc9666c137ce0f1b20cf4f012ea73f4806ae50eaabb75",
}
PINNED_RELEASE = {
    "public/assets/block1/manifest.json":
        "939961e3d470f3aae73a49efe906ce27dba4e39b24ef3d99a14a989296af3c78",
    "public/assets/district/campsite/spatial-chunks.v1.json":
        "9d35f3ffc68298f9e3cee86a921b0401504d36e93eab4712c4e5f8fb1ed3ce4e",
    "public/assets/block1/block1.glb":
        "63e8bc2502fc9c7cb64f9830949985c8c2651bceb2a1c97d6dd05239b04229b1",
    "public/wasm/project_duri_sim.wasm":
        "706d92d9708ef32fe7c16ff9fc021089621536599f13f90b9f8b27c49e578744",
}


PINNED_TEXT_SUFFIXES = frozenset({".geojson", ".json"})


def sha256(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def pinned_sha256(path: Path) -> str:
    if path.suffix.lower() not in PINNED_TEXT_SUFFIXES:
        return sha256(path)
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def compare_hashes(root: Path, expected: dict[str, str]) -> dict[str, dict]:
    report = {}
    for relative, digest in expected.items():
        path = root / relative
        actual = pinned_sha256(path) if path.is_file() else None
        report[relative] = {"sha256": actual, "pinned": digest, "matches": actual == digest}
    return report


def local_positions(coordinates: list) -> list[tuple[float, float]]:
    return [wgs84_to_local_xz(latitude, longitude) for longitude, latitude, *_ in coordinates]


def segment_distance(point: tuple, start: tuple, end: tuple) -> float:
    dx, dz = end[0] - start[0], end[1] - start[1]
    px, pz = point[0] - start[0], point[1] - start[1]
    length_squared = dx * dx + dz * dz
    if length_squared == 0:
        return math.hypot(px, pz)
    fraction = max(0.0, min(1.0, (px * dx + pz * dz) / length_squared))
    return math.hypot(px - fraction * dx, pz - fraction * dz)


def historical_road_diagnostic(features: list[dict]) -> dict:
    segments = []
    for feature in features:
        geometry = feature["geometry"]
        if geometry["type"] == "LineString" and feature["properties"]["tags"].get("highway"):
            positions = local_positions(geometry["coordinates"])
            segments.extend(zip(positions, positions[1:]))
    distances = [
        min(segment_distance((110.2 * index / 100, -50.075157 * index / 100), start, end)
            for start, end in segments)
        for index in range(101)
    ]
    counts = (len(segments), sum(d > 3.5 for d in distances), sum(d > 10 for d in distances))
    median, maximum = statistics.median(distances), max(distances)
    return {
        "segments": counts[0],
        "samples": len(distances),
        "over_3_5_m": counts[1],
        "over_10_m": counts[2],
        "median_m": median,
        "max_m": maximum,
        "matches": counts == (500, 83, 54) and abs(median - 11.51) <= .02 and abs(maximum - 36.54) <= .02,
    }


def long_edge_yaw(ring: list[tuple[float, float]]) -> float:
    longest = max(
        ((b[0] - a[0], b[1] - a[1]) for a, b in zip(ring, ring[1:] + ring[:1])),
        key=lambda delta: math.hypot(*delta),
    )
    return math.degrees(math.atan2(abs(longest[1]), abs(longest[0])))


def historical_court_diagnostic(features: list[dict]) -> dict:
    feature = next(feature for feature in features if feature["id"] == "way/887556859")
    ring = local_positions(feature["geometry"]["coordinates"][0])[:-1]
    yaw = long_edge_yaw(ring)
    return {
        "way": 887556859,
        "long_edge_yaw_degrees": yaw,
        "matches": abs(yaw - 81.5) <= .1
        and math.isclose(yaw, long_edge_yaw(list(reversed(ring))))
        and math.isclose(yaw, long_edge_yaw(ring[1:] + ring[:1])),
    }
