from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from geo_to_local import wgs84_to_local_xz
from gltf_builder import GlbBuilder, MeshData, PbrMaterial, make_box, merge_meshes

EVIDENCE_DIR = REPO_ROOT / "docs" / "evidence" / "block1-site"
SNAPSHOT_PATH = EVIDENCE_DIR / "openstreetmap-overpass-snapshot.json"
GEOJSON_PATH = EVIDENCE_DIR / "site-footprints.geojson"
CONTROL_PATH = EVIDENCE_DIR / "control-points.csv"
REPORT_PATH = EVIDENCE_DIR / "trace-report.md"
COURT_ANCHOR = (127.2, -57.8)
SPAWN = (0.0, 0.0)
CAFE_PIN = (1.251537, 101.203172)
CROP = (-60.0, 190.0, -100.0, 80.0)
ROAD_WIDTHS = {
    "tertiary": 7.0,
    "unclassified": 5.0,
    "residential": 4.5,
    "service": 3.2,
    "footway": 1.6,
}
PRD_POINTS = [
    ("Cafe seating origin", "6PH37623+G79", 1.251290, 101.203248),
    ("Cafe venue pin", "7623+J77", 1.251537, 101.203172),
    ("Basketball court", "7623+PQC", 1.251812, 101.204391),
    ("Tennis court", "7622+7J4", 1.250638, 101.201578),
    ("Library", "66X3+MM7", 1.249162, 101.204172),
    ("Kerinci Complex", "7633+JVX", 1.254112, 101.204734),
    ("Golf course", "7622+92V", 1.250987, 101.200047),
    ("Swimming pool", "66W3+73C", 1.245688, 101.202641),
]


def xy(lat_lon: tuple[float, float]) -> tuple[float, float]:
    lat, lon = lat_lon
    return wgs84_to_local_xz(lat, lon)


def way_points(element: dict) -> list[tuple[float, float]]:
    return [wgs84_to_local_xz(float(p["lat"]), float(p["lon"])) for p in element.get("geometry", [])]


def is_closed(points: list[tuple[float, float]]) -> bool:
    return len(points) >= 4 and math.dist(points[0], points[-1]) < 1e-7


def clean_ring(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    result = points[:-1] if is_closed(points) else points[:]
    if len(result) > 1 and math.dist(result[0], result[-1]) < 1e-7:
        result.pop()
    return result


def signed_area(points: list[tuple[float, float]]) -> float:
    return sum(points[i][0] * points[(i + 1) % len(points)][1] - points[(i + 1) % len(points)][0] * points[i][1] for i in range(len(points))) * 0.5


def polygon_area_centroid(points: list[tuple[float, float]]) -> tuple[float, tuple[float, float]]:
    ring = clean_ring(points)
    cross_sum = 0.0
    cx = 0.0
    cz = 0.0
    for i, p0 in enumerate(ring):
        p1 = ring[(i + 1) % len(ring)]
        cross = p0[0] * p1[1] - p1[0] * p0[1]
        cross_sum += cross
        cx += (p0[0] + p1[0]) * cross
        cz += (p0[1] + p1[1]) * cross
    area = cross_sum * 0.5
    if abs(area) < 1e-8:
        return 0.0, (sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring))
    return abs(area), (cx / (6.0 * area), cz / (6.0 * area))


def point_in_polygon(point: tuple[float, float], points: list[tuple[float, float]]) -> bool:
    x, z = point
    ring = clean_ring(points)
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, zi = ring[i]
        xj, zj = ring[j]
        if (zi > z) != (zj > z) and x < (xj - xi) * (z - zi) / (zj - zi) + xi:
            inside = not inside
        j = i
    return inside


def point_segment_distance(point: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    dx = b[0] - a[0]
    dz = b[1] - a[1]
    length_sq = dx * dx + dz * dz
    if length_sq <= 1e-12:
        return math.dist(point, a)
    t = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dz) / length_sq))
    nearest = (a[0] + t * dx, a[1] + t * dz)
    return math.dist(point, nearest)


def point_polygon_distance(point: tuple[float, float], points: list[tuple[float, float]]) -> float:
    ring = clean_ring(points)
    if point_in_polygon(point, ring):
        return 0.0
    return min(point_segment_distance(point, ring[i], ring[(i + 1) % len(ring)]) for i in range(len(ring)))


def geojson_geometry(element: dict) -> dict:
    tags = element.get("tags", {})
    coords = [[float(p["lon"]), float(p["lat"])] for p in element.get("geometry", [])]
    area = is_closed(way_points(element)) and bool(tags.get("building") or tags.get("leisure") or tags.get("landuse"))
    return {"type": "Polygon", "coordinates": [coords]} if area else {"type": "LineString", "coordinates": coords}


def build_geojson(data: dict) -> dict:
    features = []
    for element in data.get("elements", []):
        if element.get("type") != "way" or not element.get("geometry"):
            continue
        features.append({
            "type": "Feature",
            "id": f"way/{element['id']}",
            "properties": {
                "osm_id": int(element["id"]),
                "version": element.get("version"),
                "timestamp": element.get("timestamp"),
                "tags": element.get("tags", {}),
                "source": "OpenStreetMap",
                "license": "ODbL-1.0",
            },
            "geometry": geojson_geometry(element),
        })
    return {
        "type": "FeatureCollection",
        "name": "Block 1 OSM site context",
        "source": "OpenStreetMap contributors",
        "license": "ODbL-1.0",
        "coordinate_reference_system": "EPSG:4326",
        "features": features,
    }


def write_control_points(path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "control_id", "plus_code", "design_lat_deg", "design_lon_deg", "measured_lat_deg",
            "measured_lon_deg", "horizontal_accuracy_m", "elevation_m", "vertical_datum",
            "local_x_m", "local_y_m", "local_z_m", "evidence_status",
        ])
        for name, code, lat, lon in PRD_POINTS:
            x, z = wgs84_to_local_xz(lat, lon)
            if abs(x) < 0.0000005:
                x = 0.0
            if abs(z) < 0.0000005:
                z = 0.0
            writer.writerow([name, code, f"{lat:.6f}", f"{lon:.6f}", "", "", "", "", "", f"{x:.6f}", "0.000000", f"{z:.6f}", "unverified PRD design reference"])


def feature_counts(data: dict) -> dict[str, int]:
    elements = data.get("elements", [])
    return {
        "ways": len([e for e in elements if e.get("type") == "way"]),
        "roads": len([e for e in elements if e.get("tags", {}).get("highway")]),
        "buildings": len([e for e in elements if e.get("tags", {}).get("building")]),
        "sport_pitches": len([e for e in elements if e.get("tags", {}).get("leisure") == "pitch"]),
    }


def trace_metrics(data: dict) -> dict:
    by_id = {int(e["id"]): e for e in data.get("elements", []) if e.get("type") == "way"}
    cafe = by_id[173664276]
    court = by_id[887556859]
    cafe_points = way_points(cafe)
    court_points = way_points(court)
    cafe_area, cafe_center = polygon_area_centroid(cafe_points)
    court_area, court_center = polygon_area_centroid(court_points)
    cafe_pin = xy(CAFE_PIN)
    bbox = (
        min(p[0] for p in cafe_points), max(p[0] for p in cafe_points),
        min(p[1] for p in cafe_points), max(p[1] for p in cafe_points),
    )
    court_bbox = (
        min(p[0] for p in court_points), max(p[0] for p in court_points),
        min(p[1] for p in court_points), max(p[1] for p in court_points),
    )
    edge_lengths = [math.dist(court_points[i], court_points[i + 1]) for i in range(len(court_points) - 1)]
    return {
        "cafe": cafe,
        "court": court,
        "cafe_area": cafe_area,
        "cafe_center": cafe_center,
        "cafe_bbox": bbox,
        "spawn_to_cafe_edge_m": point_polygon_distance(SPAWN, cafe_points),
        "cafe_pin_inside_osm_footprint": point_in_polygon(cafe_pin, cafe_points),
        "cafe_pin_to_cafe_edge_m": point_polygon_distance(cafe_pin, cafe_points),
        "court_area": court_area,
        "court_center": court_center,
        "court_bbox": court_bbox,
        "court_edge_lengths": edge_lengths,
        "court_anchor_residual_m": math.dist(court_center, COURT_ANCHOR),
    }


def write_trace_report(path: Path, data: dict, snapshot_hash: str) -> None:
    metrics = trace_metrics(data)
    counts = feature_counts(data)
    cafe_bbox = metrics["cafe_bbox"]
    court_bbox = metrics["court_bbox"]
    court_lengths = sorted(metrics["court_edge_lengths"])
    court_center = metrics["court_center"]
    cafe_center = metrics["cafe_center"]
    snapshot_time = data.get("osm3s", {}).get("timestamp_osm_base", "not provided")
    lines = [
        "# Block 1 OpenStreetMap trace report",
        "",
        "This report describes a reproducible vector extract, not a site survey. OSM geometry and contributor accuracy are not independently verified.",
        "",
        f"- OSM snapshot base time: `{snapshot_time}`.",
        f"- Sanitized snapshot SHA-256: `{snapshot_hash}`.",
        f"- Ways in query extract: {counts['ways']} ({counts['roads']} highway ways, {counts['buildings']} building-tagged ways, {counts['sport_pitches']} sport pitches).",
        "- CRS: WGS84 longitude/latitude (`EPSG:4326`); local conversion uses the PRD f64 constants and 1.0 m per unit.",
        "- The GeoJSON preserves source coordinates. Candidate GLB coordinates are projected to local meters and converted to float32 only for glTF storage.",
        "",
        "## Site geometry and anchor comparisons",
        "",
        f"- Cafe way `173664276`: local bounds x `{cafe_bbox[0]:.3f}..{cafe_bbox[1]:.3f}` m, z `{cafe_bbox[2]:.3f}..{cafe_bbox[3]:.3f}` m; polygon area `{metrics['cafe_area']:.1f}` m²; polygon centroid `({cafe_center[0]:.3f}, {cafe_center[1]:.3f})` m.",
        f"- The locked PRD seating origin `(0, 0)` is `{metrics['spawn_to_cafe_edge_m']:.2f}` m from the OSM cafe polygon edge. The PRD cafe pin is inside or on that polygon: `{str(metrics['cafe_pin_inside_osm_footprint']).lower()}`; its edge distance is `{metrics['cafe_pin_to_cafe_edge_m']:.2f}` m.",
        f"- Basketball pitch way `887556859`: local polygon centroid `({court_center[0]:.3f}, {court_center[1]:.3f})` m; area `{metrics['court_area']:.1f}` m²; edge lengths `{court_lengths[0]:.2f}` m and `{court_lengths[-1]:.2f}` m.",
        f"- Its centroid is `{metrics['court_anchor_residual_m']:.2f}` m from the locked PRD court anchor `({COURT_ANCHOR[0]:.1f}, {COURT_ANCHOR[1]:.1f})` m. The polygon bounding-box dimensions are `{court_bbox[1] - court_bbox[0]:.2f}` m by `{court_bbox[3] - court_bbox[2]:.2f}` m.",
        "- These values are OSM-to-design differences, not measured residuals. No independent control coordinates, survey accuracy, road edges, building heights, or elevation observations were available.",
        "",
        "## Candidate assumptions",
        "",
        "- Roads are centerlines in the OSM extract. Candidate display widths are visual estimates: tertiary 7.0 m, unclassified 5.0 m, residential 4.5 m, service 3.2 m, footway 1.6 m. None is asserted as measured width.",
        "- Building and pitch surfaces use the OSM polygons at their source horizontal coordinates. Building heights, court markings, fence, hoops, gate, road edges, and terrain are not inferred from OSM geometry.",
        "- The separate cafe hall graybox is a visual reference study from the Cakap Riau event photograph. Its dimensions and placement within the OSM building polygon are estimates; no photo pixels, logos, text, people, or textures are included.",
        "- No production GLB, simulation geometry, or locked anchor was changed. The candidate is not a validated or integrated playable world.",
        "",
        "## Reproduction",
        "",
        "```powershell",
        "python tools/assets/build_osm_site_candidate.py",
        "python tools/geo_to_local.py --geojson docs/evidence/block1-site/site-footprints.geojson",
        "```",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def polygon_clip(points: list[tuple[float, float]], crop: tuple[float, float, float, float]) -> list[tuple[float, float]]:
    xmin, xmax, zmin, zmax = crop
    output = clean_ring(points)
    boundaries = [
        (lambda p: p[0] >= xmin, lambda a, b: (xmin, a[1] + (b[1] - a[1]) * (xmin - a[0]) / (b[0] - a[0]))),
        (lambda p: p[0] <= xmax, lambda a, b: (xmax, a[1] + (b[1] - a[1]) * (xmax - a[0]) / (b[0] - a[0]))),
        (lambda p: p[1] >= zmin, lambda a, b: (a[0] + (b[0] - a[0]) * (zmin - a[1]) / (b[1] - a[1]), zmin)),
        (lambda p: p[1] <= zmax, lambda a, b: (a[0] + (b[0] - a[0]) * (zmax - a[1]) / (b[1] - a[1]), zmax)),
    ]
    for inside, intersect in boundaries:
        if not output:
            break
        source = output
        output = []
        previous = source[-1]
        previous_inside = inside(previous)
        for current in source:
            current_inside = inside(current)
            if current_inside:
                if not previous_inside:
                    output.append(intersect(previous, current))
                output.append(current)
            elif previous_inside:
                output.append(intersect(previous, current))
            previous = current
            previous_inside = current_inside
    return output


def segment_clip(a: tuple[float, float], b: tuple[float, float], crop: tuple[float, float, float, float]) -> tuple[tuple[float, float], tuple[float, float]] | None:
    xmin, xmax, zmin, zmax = crop
    dx = b[0] - a[0]
    dz = b[1] - a[1]
    t0 = 0.0
    t1 = 1.0
    for p, q in ((-dx, a[0] - xmin), (dx, xmax - a[0]), (-dz, a[1] - zmin), (dz, zmax - a[1])):
        if abs(p) < 1e-12:
            if q < 0.0:
                return None
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return None
                t0 = max(t0, r)
            else:
                if r < t0:
                    return None
                t1 = min(t1, r)
    return ((a[0] + t0 * dx, a[1] + t0 * dz), (a[0] + t1 * dx, a[1] + t1 * dz))


def polygon_mesh(points: list[tuple[float, float]], y: float, material: str) -> MeshData:
    ring = clean_ring(points)
    if len(ring) < 3:
        raise ValueError("polygon requires at least three unique points")
    order = list(range(len(ring)))
    if signed_area(ring) < 0.0:
        order.reverse()
    triangles: list[tuple[int, int, int]] = []
    while len(order) > 3:
        ear_index = None
        for position, current in enumerate(order):
            previous = order[position - 1]
            following = order[(position + 1) % len(order)]
            a = ring[previous]
            b = ring[current]
            c = ring[following]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-9:
                continue
            contains = False
            for candidate in order:
                if candidate in (previous, current, following):
                    continue
                p = ring[candidate]
                c1 = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
                c2 = (c[0] - b[0]) * (p[1] - b[1]) - (c[1] - b[1]) * (p[0] - b[0])
                c3 = (a[0] - c[0]) * (p[1] - c[1]) - (a[1] - c[1]) * (p[0] - c[0])
                if c1 >= -1e-9 and c2 >= -1e-9 and c3 >= -1e-9:
                    contains = True
                    break
            if not contains:
                ear_index = position
                triangles.append((previous, current, following))
                break
        if ear_index is None:
            raise ValueError("polygon could not be triangulated")
        order.pop(ear_index)
    triangles.append((order[0], order[1], order[2]))
    positions = np.asarray([(x, y, z) for x, z in ring], dtype=np.float32)
    normals = np.tile(np.asarray([[0.0, 1.0, 0.0]], dtype=np.float32), (len(ring), 1))
    uvs = np.asarray([(x / 8.0, z / 8.0) for x, z in ring], dtype=np.float32)
    indices: list[int] = []
    for a, b, c in triangles:
        va = positions[a]
        vb = positions[b]
        vc = positions[c]
        cross_y = (vb[2] - va[2]) * (vc[0] - va[0]) - (vb[0] - va[0]) * (vc[2] - va[2])
        indices.extend((a, c, b) if cross_y < 0.0 else (a, b, c))
    return MeshData(positions, normals, uvs, np.asarray(indices, dtype=np.uint32), material=material)


def road_mesh(a: tuple[float, float], b: tuple[float, float], width: float, material: str) -> MeshData | None:
    dx = b[0] - a[0]
    dz = b[1] - a[1]
    length = math.hypot(dx, dz)
    if length < 0.05:
        return None
    nx = -dz / length * width * 0.5
    nz = dx / length * width * 0.5
    return polygon_mesh([(a[0] + nx, a[1] + nz), (b[0] + nx, b[1] + nz), (b[0] - nx, b[1] - nz), (a[0] - nx, a[1] - nz)], 0.005, material)


def color_linear(hex_color: str) -> tuple[float, float, float, float]:
    values = [int(hex_color[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in values]
    return (linear[0], linear[1], linear[2], 1.0)


def add_materials(builder: GlbBuilder) -> None:
    palette = {
        "candidate_ground": "#527249",
        "candidate_tertiary_road": "#4A4945",
        "candidate_unclassified_road": "#55534E",
        "candidate_residential_road": "#5D5A54",
        "candidate_service_road": "#66635C",
        "candidate_footway": "#918B7E",
        "candidate_building_footprint": "#BCA98F",
        "candidate_cafe_footprint": "#D1B48E",
        "candidate_pitch_surface": "#326477",
        "candidate_spawn_marker": "#F39B38",
        "candidate_cafe_pin_marker": "#38B9A4",
        "candidate_court_anchor_marker": "#E6B63F",
        "candidate_osm_court_center_marker": "#EFE7D2",
        "hall_floor": "#C6B89C",
        "hall_wall": "#DBD6CD",
        "hall_ceiling": "#F0EFEA",
        "hall_fixture": "#333538",
        "hall_screen": "#ECEDEB",
        "hall_backdrop": "#35516A",
    }
    for name, color in palette.items():
        builder.add_material(PbrMaterial(name, base_color_factor=color_linear(color), metallic_factor=0.0, roughness_factor=0.82))


def merge_group(parts: list[MeshData], material: str) -> list[MeshData]:
    return [merge_meshes(parts, material=material)] if parts else []


def event_hall_parts(center: tuple[float, float]) -> dict[str, list[MeshData]]:
    cx, cz = center
    groups: dict[str, list[MeshData]] = {name: [] for name in ("hall_floor", "hall_wall", "hall_ceiling", "hall_fixture", "hall_screen", "hall_backdrop")}
    groups["hall_floor"].append(make_box(10.0, 0.12, 8.0, center=(cx, 0.16, cz), material="hall_floor"))
    groups["hall_wall"].extend([
        make_box(10.0, 3.2, 0.18, center=(cx, 1.82, cz - 3.91), material="hall_wall"),
        make_box(0.18, 3.2, 8.0, center=(cx - 4.91, 1.82, cz), material="hall_wall"),
        make_box(0.18, 3.2, 8.0, center=(cx + 4.91, 1.82, cz), material="hall_wall"),
    ])
    groups["hall_ceiling"].append(make_box(10.0, 0.12, 8.0, center=(cx, 3.43, cz), material="hall_ceiling"))
    for rail_x in (cx - 2.0, cx + 2.0):
        groups["hall_fixture"].append(make_box(0.08, 0.08, 6.2, center=(rail_x, 3.30, cz), material="hall_fixture"))
        for zoff in (-2.3, 0.0, 2.3):
            groups["hall_fixture"].append(make_box(0.20, 0.14, 0.36, center=(rail_x, 3.18, cz + zoff), material="hall_fixture"))
    groups["hall_screen"].append(make_box(0.08, 1.95, 2.55, center=(cx - 4.72, 1.43, cz - 0.65), material="hall_screen"))
    groups["hall_fixture"].extend([
        make_box(0.12, 0.65, 0.12, center=(cx - 4.72, 0.40, cz - 1.75), material="hall_fixture"),
        make_box(0.12, 0.65, 0.12, center=(cx - 4.72, 0.40, cz + 0.45), material="hall_fixture"),
    ])
    groups["hall_backdrop"].append(make_box(0.08, 1.55, 4.8, center=(cx, 2.18, cz - 3.79), material="hall_backdrop"))
    return groups


def add_candidate_geometry(builder: GlbBuilder, data: dict) -> dict:
    add_materials(builder)
    ground = make_box(CROP[1] - CROP[0], 0.12, CROP[3] - CROP[2], center=((CROP[0] + CROP[1]) * 0.5, -0.12, (CROP[2] + CROP[3]) * 0.5), material="candidate_ground")
    builder.add_static_mesh("candidate_ground_plane", [ground])
    roads: dict[str, list[MeshData]] = {k: [] for k in ROAD_WIDTHS}
    building_parts: list[MeshData] = []
    cafe_parts: list[MeshData] = []
    pitch_parts: list[MeshData] = []
    road_count = 0
    building_count = 0
    pitch_count = 0
    for element in data.get("elements", []):
        if element.get("type") != "way":
            continue
        tags = element.get("tags", {})
        points = way_points(element)
        highway = tags.get("highway")
        if highway:
            width_class = highway if highway in ROAD_WIDTHS else "service"
            material = f"candidate_{width_class}_road"
            width = ROAD_WIDTHS[width_class]
            for a, b in zip(points, points[1:]):
                clipped = segment_clip(a, b, CROP)
                if clipped is None:
                    continue
                mesh = road_mesh(clipped[0], clipped[1], width, material)
                if mesh is not None:
                    roads[width_class].append(mesh)
                    road_count += 1
        if not is_closed(points):
            continue
        clipped_ring = polygon_clip(points, CROP)
        if len(clipped_ring) < 3:
            continue
        if tags.get("building"):
            material = "candidate_cafe_footprint" if int(element["id"]) == 173664276 else "candidate_building_footprint"
            mesh = polygon_mesh(clipped_ring, 0.065, material)
            (cafe_parts if int(element["id"]) == 173664276 else building_parts).append(mesh)
            building_count += 1
        elif tags.get("leisure") == "pitch":
            pitch_parts.append(polygon_mesh(clipped_ring, 0.09, "candidate_pitch_surface"))
            pitch_count += 1
    builder.add_static_mesh("osm_road_centerlines_rendered_with_estimated_widths", [part for key, parts in roads.items() for part in merge_group(parts, f"candidate_{key}_road")])
    builder.add_static_mesh("osm_building_footprint_surfaces", merge_group(building_parts, "candidate_building_footprint"))
    builder.add_static_mesh("osm_cafe_footprint_surface", merge_group(cafe_parts, "candidate_cafe_footprint"))
    builder.add_static_mesh("osm_sport_pitch_footprints", merge_group(pitch_parts, "candidate_pitch_surface"))
    markers = [
        make_box(2.6, 0.16, 2.6, center=(0.0, 0.17, 0.0), material="candidate_spawn_marker"),
        make_box(1.8, 0.18, 1.8, center=(COURT_ANCHOR[0], 0.18, COURT_ANCHOR[1]), material="candidate_court_anchor_marker"),
        make_box(0.9, 0.20, 0.9, center=(xy(CAFE_PIN)[0], 0.20, xy(CAFE_PIN)[1]), material="candidate_cafe_pin_marker"),
    ]
    court = next(e for e in data["elements"] if int(e.get("id", -1)) == 887556859)
    _, court_center = polygon_area_centroid(way_points(court))
    markers.append(make_box(0.9, 0.2, 0.9, center=(court_center[0], 0.21, court_center[1]), material="candidate_osm_court_center_marker"))
    builder.add_static_mesh("locked_design_and_osm_comparison_markers", markers)
    cafe = next(e for e in data["elements"] if int(e.get("id", -1)) == 173664276)
    _, cafe_center = polygon_area_centroid(way_points(cafe))
    hall_groups = event_hall_parts(cafe_center)
    for name, parts in hall_groups.items():
        builder.add_static_mesh(f"reference_informed_{name}", merge_group(parts, name))
    return {
        "road_segments_rendered": road_count,
        "building_surfaces_rendered": building_count,
        "pitch_surfaces_rendered": pitch_count,
        "estimated_road_widths_m": ROAD_WIDTHS,
        "event_hall_estimated_dimensions_m": [10.0, 8.0, 3.2],
        "event_hall_estimated_center_xz_m": [round(cafe_center[0], 3), round(cafe_center[1], 3)],
        "candidate_crop_local_xz_m": list(CROP),
    }


def patch_glb_metadata(path: Path, snapshot_hash: str) -> None:
    data = path.read_bytes()
    magic, version, total = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67 or version != 2 or total != len(data):
        raise ValueError("invalid GLB header")
    offset = 12
    chunks: list[tuple[int, bytes]] = []
    while offset < len(data):
        size, kind = struct.unpack_from("<II", data, offset)
        offset += 8
        payload = data[offset:offset + size]
        if len(payload) != size:
            raise ValueError("truncated GLB chunk")
        chunks.append((kind, payload))
        offset += size
    json_index = next(i for i, (kind, _) in enumerate(chunks) if kind == 0x4E4F534A)
    gltf = json.loads(chunks[json_index][1].decode("utf-8"))
    gltf["asset"]["copyright"] = "OpenStreetMap contributors, ODbL-1.0; procedural visualization by Komplek D"
    gltf["asset"]["extras"] = {
        "source_dataset": "OpenStreetMap contributors",
        "source_license": "ODbL-1.0",
        "source_snapshot_sha256": snapshot_hash,
        "coordinate_origin_wgs84": [1.251290, 101.203248],
        "scale_m_per_unit": 1.0,
        "candidate_status": "unverified site-context graybox",
        "road_widths_are_estimates": True,
        "event_hall_dimensions_are_estimates": True,
    }
    encoded = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    encoded += b" " * ((-len(encoded)) % 4)
    chunks[json_index] = (0x4E4F534A, encoded)
    body = bytearray()
    for kind, payload in chunks:
        body.extend(struct.pack("<II", len(payload), kind))
        body.extend(payload)
    total_length = 12 + len(body)
    path.write_bytes(struct.pack("<III", 0x46546C67, 2, total_length) + body)


def validate_glb(path: Path, snapshot_hash: str) -> dict:
    data = path.read_bytes()
    magic, version, total = struct.unpack_from("<III", data, 0)
    if (magic, version, total) != (0x46546C67, 2, len(data)):
        raise ValueError("candidate GLB header validation failed")
    json_length, json_kind = struct.unpack_from("<II", data, 12)
    if json_kind != 0x4E4F534A:
        raise ValueError("candidate GLB JSON chunk missing")
    gltf = json.loads(data[20:20 + json_length].decode("utf-8"))
    if gltf.get("asset", {}).get("extras", {}).get("source_snapshot_sha256") != snapshot_hash:
        raise ValueError("candidate source hash metadata mismatch")
    positions = [gltf["accessors"][p["attributes"]["POSITION"]] for mesh in gltf.get("meshes", []) for p in mesh.get("primitives", [])]
    if not positions:
        raise ValueError("candidate has no positions")
    return {
        "glb_bytes": len(data),
        "mesh_nodes": len(gltf.get("nodes", [])),
        "meshes": len(gltf.get("meshes", [])),
        "primitives": sum(len(mesh.get("primitives", [])) for mesh in gltf.get("meshes", [])),
        "position_accessors": len(positions),
        "source_hash_matches": True,
        "copyright": gltf["asset"].get("copyright"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT_PATH)
    parser.add_argument("--candidate-output", type=Path, default=Path(tempfile.gettempdir()) / "project_duri_site_candidate" / "block1_osm_context_candidate.glb")
    args = parser.parse_args()
    data = json.loads(args.snapshot.read_text(encoding="utf-8"))
    snapshot_hash = hashlib.sha256(args.snapshot.read_bytes()).hexdigest().upper()
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    GEOJSON_PATH.write_text(json.dumps(build_geojson(data), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_control_points(CONTROL_PATH)
    write_trace_report(REPORT_PATH, data, snapshot_hash)
    builder = GlbBuilder("Block 1 OSM context candidate")
    summary = add_candidate_geometry(builder, data)
    build_stats = builder.write(args.candidate_output)
    patch_glb_metadata(args.candidate_output, snapshot_hash)
    validation = validate_glb(args.candidate_output, snapshot_hash)
    candidate_hash = hashlib.sha256(args.candidate_output.read_bytes()).hexdigest().upper()
    build_stats["bytes"] = validation["glb_bytes"]
    manifest = {
        "candidate": str(args.candidate_output),
        "candidate_sha256": candidate_hash,
        "candidate_status": "unverified site-context graybox",
        "source_snapshot": str(args.snapshot),
        "source_snapshot_sha256": snapshot_hash,
        "source_license": "ODbL-1.0",
        "attribution": "OpenStreetMap contributors",
        "build": build_stats,
        "content": summary,
        "validation": validation,
    }
    manifest_path = args.candidate_output.parent / "candidate-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"evidence_dir": str(EVIDENCE_DIR), "manifest": str(manifest_path), "content": summary, "validation": validation}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
