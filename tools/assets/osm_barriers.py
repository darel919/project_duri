from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

Point2 = tuple[float, float]
Segment2 = tuple[Point2, Point2]

REPO_ROOT = Path(__file__).resolve().parents[2]
STREET_FEATURES_PATH = REPO_ROOT / "docs" / "evidence" / "block1-site" / "street-details" / "street-features-local.geojson"
FENCE_HEIGHT_ESTIMATE_METERS = 1.8
GATE_POST_HEIGHT_ESTIMATE_METERS = 1.2
GATE_POST_HALF_WIDTH_ESTIMATE_METERS = 0.06


@dataclass(frozen=True)
class MappedFence:
    osm_id: int
    points: tuple[Point2, ...]


@dataclass(frozen=True)
class MappedLiftGate:
    osm_id: int
    point: Point2


@dataclass(frozen=True)
class MappedBarriers:
    fences: tuple[MappedFence, ...]
    lift_gates: tuple[MappedLiftGate, ...]


def read_mapped_barriers(path: Path = STREET_FEATURES_PATH) -> MappedBarriers:
    document = json.loads(path.read_text(encoding="utf-8"))
    fences: list[MappedFence] = []
    lift_gates: list[MappedLiftGate] = []
    for feature in document.get("features", []):
        properties = feature.get("properties", {})
        osm_id = properties.get("osm_id")
        if not isinstance(osm_id, int):
            raise ValueError("street feature is missing its stable OSM identifier")
        barrier = properties.get("tags", {}).get("barrier")
        geometry = feature.get("geometry", {})
        if barrier == "fence" and geometry.get("type") in ("LineString", "Polygon"):
            fences.append(MappedFence(osm_id, read_fence_points(geometry, osm_id)))
        elif barrier == "lift_gate" and geometry.get("type") == "Point":
            lift_gates.append(MappedLiftGate(osm_id, read_point(geometry["coordinates"], osm_id)))
    if not fences or not lift_gates:
        raise ValueError("street extract has no mapped fence or lift gate")
    return MappedBarriers(tuple(fences), tuple(lift_gates))


def read_point(coordinates: list[float], osm_id: int) -> Point2:
    if len(coordinates) < 2:
        raise ValueError(f"barrier point has no local position: {osm_id}")
    return (float(coordinates[0]), float(coordinates[1]))


def read_fence_points(geometry: dict, osm_id: int) -> tuple[Point2, ...]:
    coordinates = geometry["coordinates"][0] if geometry["type"] == "Polygon" else geometry["coordinates"]
    points = tuple(read_point(coordinate, osm_id) for coordinate in coordinates)
    if len(points) < 2:
        raise ValueError(f"fence has fewer than two points: {osm_id}")
    return points


def gates_inside(barriers: MappedBarriers, bounds: tuple[float, float, float, float]) -> tuple[MappedLiftGate, ...]:
    min_x, max_x, min_z, max_z = bounds
    return tuple(
        gate
        for gate in barriers.lift_gates
        if min_x <= gate.point[0] <= max_x and min_z <= gate.point[1] <= max_z
    )


def fence_segments(barriers: MappedBarriers) -> list[Segment2]:
    return [segment for fence in barriers.fences for segment in zip(fence.points, fence.points[1:])]


def lift_gate_post_segments(barriers: MappedBarriers) -> list[Segment2]:
    half = GATE_POST_HALF_WIDTH_ESTIMATE_METERS
    segments: list[Segment2] = []
    for gate in barriers.lift_gates:
        x, z = gate.point
        corners = ((x - half, z - half), (x + half, z - half), (x + half, z + half), (x - half, z + half))
        segments.extend(zip(corners, corners[1:] + corners[:1]))
    return segments
