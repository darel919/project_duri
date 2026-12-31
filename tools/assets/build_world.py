"""Static Block 1 world GLB + afternoon sky HDR for Komplek D (project_duri).

Outputs:
- public/assets/block1/block1.glb : default release output, glTF Y-up, 1 unit = 1 m.
- public/assets/site-candidate/block1.glb : isolated shared-road candidate with --candidate.
  Deterministic source GLB with embedded procedural PNG PBR textures (albedo,
  ORM, and normal) plus split cafe and court lightmaps using TEXCOORD_1.
  Run tools/assets/run_m4_pipeline.ps1 after generation for runtime compression.
- public/assets/site-candidate/env_afternoon.hdr : 512x256 Radiance HDR equirect.
- public/assets/site-candidate/cafe_lightmap.png : 1024x1024 cafe lightmap.
- public/assets/site-candidate/court_lightmap.png : 512x512 court lightmap.

The PRD-locked layout and simulation collision remain unchanged. OSM road
centerlines add visible context with estimated widths. A generic cafe event
hall interior uses qualitative photo cues with estimated dimensions and
placement; neither addition establishes site accuracy. The court gate is
deliberately NOT baked in: sync.ts builds the sliding gate from
TransformSlots[16]; the world only leaves the gap in the west fence and adds
frame posts. All transforms are baked into vertices (zero per-frame cost,
single scene root node "block1").
  The no-argument path retains the release builder and manifest update. Candidate
  mode writes to a separate directory and uses the compiled road union.
Yaw convention follows the builder rotate_euler Ry matrix, which matches
three.js rotation.y: local (x, z) maps to
(x*cos(a) + z*sin(a), -x*sin(a) + z*cos(a)).
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
import sys
import argparse
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(REPO_ROOT / "tools"))
from geo_to_local import wgs84_to_local_xz
from site_geometry import clip_segment, road_strip_segment
from site_candidate_roads import BLOCK1_OWNERSHIP_BOUNDS, ROAD_SURFACE_Y, RoadRenderPlan, compile_road_render_plan, road_mesh
from gltf_builder import (
    GlbBuilder,
    MeshData,
    PbrMaterial,
    directional_fur_noise,
    fbm_noise,
    height_to_normal_png,
    make_box,
    make_cylinder_between,
    make_disc,
    make_ellipsoid,
    make_lathe,
    make_orm_png,
    make_tube,
    merge_meshes,
    rgb_to_png,
)

BLOCK1_DIR = REPO_ROOT / "public" / "assets" / "block1"
CANDIDATE_DIR = REPO_ROOT / "public" / "assets" / "site-candidate"
OUT_GLB = BLOCK1_DIR / "block1.glb"
OUT_HDR = BLOCK1_DIR / "env_afternoon.hdr"
OUT_PREVIEW = Path(__file__).parent / "world_hdr_preview.png"
CAFE_LIGHTMAP = BLOCK1_DIR / "cafe_lightmap.png"
COURT_LIGHTMAP = BLOCK1_DIR / "court_lightmap.png"
MANIFEST_PATH = BLOCK1_DIR / "manifest.json"
SITE_GEOJSON = REPO_ROOT / "docs" / "evidence" / "block1-site" / "site-footprints.geojson"
OSM_SNAPSHOT = REPO_ROOT / "docs" / "evidence" / "block1-site" / "openstreetmap-overpass-snapshot.json"
OSM_ROAD_WIDTHS = {
    "tertiary": 7.0,
    "unclassified": 5.0,
    "residential": 4.5,
    "service": 3.2,
    "footway": 1.6,
}
FOLIAGE_AUTO_DISTANCE = 35.0
FOLIAGE_LOW_DISTANCE = 22.0

# World constants mirrored from crates/sim/src/world.rs (1 unit = 1 m).
CAFE_CX, CAFE_CZ = -8.5, -27.4
CAFE_YAW = -1.1443
CAFE_COS, CAFE_SIN = 0.41368353, -0.9104208
BUNG_COS, BUNG_SIN = 0.940, -0.341
BUNG_YAW = math.atan2(BUNG_SIN, BUNG_COS)
COURT_CX, COURT_CZ = 127.2, -57.8
COURT_YAW = 0.0
COURT_FIBA_LENGTH_M = 28.0
COURT_FIBA_WIDTH_M = 15.0
COURT_LINE_WIDTH_M = 0.05
COURT_CENTERLINE_EXTENSION_M = 0.15
COURT_HOOP_BACKBOARD_OFFSET_X_M = 13.0
COURT_HOOP_RIM_OFFSET_X_M = 0.38
COURT_HOOP_CENTER_OFFSET_X_M = COURT_HOOP_BACKBOARD_OFFSET_X_M + COURT_HOOP_RIM_OFFSET_X_M
GATE_X, GATE_Z = 110.2, -50.075157
BELL_X, BELL_Z = 108.83438, -49.454613
CORRIDOR = (-30.0, 160.0, -90.0, 30.0)
ROAD_DX, ROAD_DZ = GATE_X, GATE_Z
ROAD_LEN = math.hypot(ROAD_DX, ROAD_DZ)
ROAD_YAW = math.atan2(-ROAD_DZ, ROAD_DX)
BUNGALOWS = [
    (27.0, -28.0, (0.88, 0.78, 0.66)),
    (42.0, -7.0, (0.72, 0.82, 0.78)),
    (56.0, -35.0, (0.90, 0.82, 0.70)),
    (72.0, -18.0, (0.82, 0.74, 0.68)),
    (87.0, -54.0, (0.74, 0.80, 0.86)),
    (101.0, -32.0, (0.88, 0.80, 0.72)),
]
BOUNTY_BINS = [(27.0, -15.0), (71.0, -32.0), (108.0, -41.0)]
COURT_FENCE_RUNS = [
    (110.2, -68.8, 144.2, -68.8),
    (144.2, -68.8, 144.2, -46.8),
    (144.2, -46.8, 110.2, -46.8),
    (110.2, -68.8, 110.2, -51.875),
    (110.2, -48.275, 110.2, -46.8),
]
TO_SUN = np.array([-0.72, 0.45, 0.53], dtype=np.float64)
TO_SUN = TO_SUN / float(np.linalg.norm(TO_SUN))
PLANAR_SCALES = {"roof_tile": 2.5, "roof_tile_dark": 2.5, "concrete": 4.0, "veranda_tile": 3.2}


@dataclass(frozen=True, slots=True)
class RoadSegment:
    osm_way_id: int | None
    highway: str
    width_m: float
    start_xz: tuple[float, float]
    end_xz: tuple[float, float]


@dataclass(slots=True)
class FoliagePlacement:
    position: tuple[float, float]
    high_parts: dict[str, MeshData]
    billboard: MeshData


def lin(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    """sRGB 0..1 triple to linear values for glTF baseColorFactor."""
    out = []
    for c in rgb:
        out.append(float(((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92))
    return (out[0], out[1], out[2])


def flat_mat(name, rgb, roughness=0.9, metallic=0.0, alpha=1.0, double=False, emissive=None):
    return PbrMaterial(
        name,
        base_color_factor=lin(rgb) + (float(alpha),),
        metallic_factor=float(metallic),
        roughness_factor=float(roughness),
        emissive_factor=tuple(emissive) if emissive else (0.0, 0.0, 0.0),
        alpha_mode="BLEND" if alpha < 1.0 else "OPAQUE",
        double_sided=bool(double),
    )


def tex_mat(name, factor_rgb, alb, orm, nrm, roughness=0.9, metallic=0.0, double=False, env_map_intensity=None):
    return PbrMaterial(
        name,
        base_color_factor=lin(factor_rgb) + (1.0,),
        metallic_factor=float(metallic),
        roughness_factor=float(roughness),
        base_color_png=alb,
        orm_png=orm,
        normal_png=nrm,
        double_sided=bool(double),
        env_map_intensity=env_map_intensity,
    )


def quantize(arr: np.ndarray, levels: int = 64) -> np.ndarray:
    return (np.round(np.clip(arr, 0.0, 1.0) * float(levels - 1)) / float(levels - 1)).astype(np.float32)


def speckle_field(rng: np.random.Generator, h: int, w: int, sigma: float = 1.4) -> np.ndarray:
    layer = gaussian_filter(rng.random((h, w), dtype=np.float32), sigma=sigma, mode="wrap")
    mn, mx = float(layer.min()), float(layer.max())
    return ((layer - mn) / max(mx - mn, 1e-6)).astype(np.float32)


def planar_uv(mesh: MeshData, scale: float) -> MeshData:
    pos = mesh.positions.astype(np.float64)
    nrm = mesh.normals.astype(np.float64)
    dom = np.argmax(np.abs(nrm), axis=1)
    uv = np.empty((len(pos), 2), dtype=np.float32)
    top = dom == 1
    side_x = dom == 0
    side_z = dom == 2
    uv[top, 0] = pos[top, 0] / scale
    uv[top, 1] = pos[top, 2] / scale
    uv[side_x, 0] = pos[side_x, 2] / scale
    uv[side_x, 1] = pos[side_x, 1] / scale
    uv[side_z, 0] = pos[side_z, 0] / scale
    uv[side_z, 1] = pos[side_z, 1] / scale
    mesh.uvs = uv
    return mesh


def apply_planar_parts(parts: list[MeshData]) -> list[MeshData]:
    for p in parts:
        if p.material.startswith("stucco_"):
            planar_uv(p, 4.0)
        elif p.material in PLANAR_SCALES:
            planar_uv(p, PLANAR_SCALES[p.material])
    return parts


def grid_plane(x0, x1, z0, z1, cell, y, mat, uv_scale=8.0):
    nx = max(1, int(round((x1 - x0) / cell)))
    nz = max(1, int(round((z1 - z0) / cell)))
    xs = np.linspace(x0, x1, nx + 1, dtype=np.float64)
    zs = np.linspace(z0, z1, nz + 1, dtype=np.float64)
    xx, zz = np.meshgrid(xs, zs)
    positions = np.stack([xx.ravel(), np.full(xx.size, float(y)), zz.ravel()], axis=-1).astype(np.float32)
    normals = np.zeros_like(positions)
    normals[:, 1] = 1.0
    uvs = np.stack([positions[:, 0] / uv_scale, positions[:, 2] / uv_scale], axis=-1).astype(np.float32)
    idx = []
    stride = nx + 1
    for iz in range(nz):
        for ix in range(nx):
            a = iz * stride + ix
            b = a + 1
            c = a + stride
            d = c + 1
            idx.extend([a, c, b, b, c, d])
    return MeshData(
        positions=positions,
        normals=normals,
        uvs=uvs,
        indices=np.asarray(idx, dtype=np.uint32),
        material=mat,
    )


def road_segments_for_foliage(plan: RoadRenderPlan) -> tuple[RoadSegment, ...]:
    margin = 5.0
    bounds = (
        CORRIDOR[0] - margin,
        CORRIDOR[1] + margin,
        CORRIDOR[2] - margin,
        CORRIDOR[3] + margin,
    )
    segments: list[RoadSegment] = []
    for edge in plan.edges:
        for start, end in zip(edge.centerline, edge.centerline[1:]):
            clipped = clip_segment(start, end, bounds)
            if clipped is not None and math.dist(*clipped) >= 0.05:
                segments.append(RoadSegment(edge.source_way, edge.road_class, edge.width_m, clipped[0], clipped[1]))
    return tuple(segments)


def load_osm_road_segments() -> tuple[tuple[RoadSegment, ...], int]:
    data = json.loads(SITE_GEOJSON.read_text(encoding="utf-8"))
    if data.get("license") != "ODbL-1.0" or data.get("coordinate_reference_system") != "EPSG:4326":
        raise ValueError("site-footprints.geojson must use EPSG:4326 coordinates and ODbL-1.0 licensing")
    segments: dict[tuple[tuple[float, float], tuple[float, float]], RoadSegment] = {}
    candidates = 0
    for feature in data.get("features", []):
        tags = feature.get("properties", {}).get("tags", {})
        highway = tags.get("highway")
        geometry = feature.get("geometry", {})
        if not highway or geometry.get("type") != "LineString":
            continue
        road_class = highway if highway in OSM_ROAD_WIDTHS else "service"
        width_m = OSM_ROAD_WIDTHS[road_class]
        margin = width_m * 0.5
        bounds = (CORRIDOR[0] + margin, CORRIDOR[1] - margin, CORRIDOR[2] + margin, CORRIDOR[3] - margin)
        points = [
            wgs84_to_local_xz(float(latitude), float(longitude))
            for longitude, latitude in geometry.get("coordinates", [])
        ]
        way_id = int(feature["properties"]["osm_id"])
        for start, end in zip(points, points[1:]):
            clipped = clip_segment(start, end, bounds)
            if clipped is None or math.dist(*clipped) < 0.05:
                continue
            candidates += 1
            key = tuple(sorted(tuple(round(value, 3) for value in point) for point in clipped))
            segment = RoadSegment(way_id, road_class, width_m, clipped[0], clipped[1])
            current = segments.get(key)
            if current is None or (segment.width_m, -segment.osm_way_id) > (current.width_m, -current.osm_way_id):
                segments[key] = segment
    return tuple(segments[key] for key in sorted(segments)), candidates - len(segments)


def build_osm_roads(segments: tuple[RoadSegment, ...]) -> list[MeshData]:
    meshes = [
        mesh
        for segment in segments
        if (mesh := road_strip_segment(segment.start_xz, segment.end_xz, segment.width_m, "road_asphalt")) is not None
    ]
    return [merge_meshes(meshes, material="road_asphalt")] if meshes else []


def xform(mesh: MeshData, cx: float, cz: float, yaw: float) -> MeshData:
    """Rotate local-space mesh by yaw around origin, then translate to center."""
    mesh.rotate_euler(ry=yaw)
    mesh.translate(float(cx), 0.0, float(cz))
    return mesh


def rot_y(mesh: MeshData, yaw: float) -> MeshData:
    mesh.rotate_euler(ry=yaw)
    return mesh


def assign_cafe_lightmap_uvs(parts: list[MeshData]) -> list[MeshData]:
    for part in parts:
        dx = part.positions[:, 0].astype(np.float64) - CAFE_CX
        dz = part.positions[:, 2].astype(np.float64) - CAFE_CZ
        local_x = CAFE_COS * dx - CAFE_SIN * dz
        local_z = CAFE_SIN * dx + CAFE_COS * dz
        part.uvs2 = np.stack([(local_x + 9.0) / 18.0, (local_z + 7.0) / 14.0], axis=-1).astype(np.float32)
    return parts


def vert_cyl(x, z, y0, y1, r, mat, sectors=8, r_top=None):
    return make_cylinder_between(
        (float(x), float(y0), float(z)),
        (float(x), float(y1), float(z)),
        float(r),
        float(r if r_top is None else r_top),
        sectors=sectors,
        cap=True,
        material=mat,
    )


def quad_vertical(x0, z0, x1, z1, height, mat):
    dx, dz = float(x1 - x0), float(z1 - z0)
    length = max(math.hypot(dx, dz), 1e-6)
    n = (-dz / length, 0.0, dx / length)
    positions = np.array(
        [[x0, 0.0, z0], [x1, 0.0, z1], [x1, height, z1], [x0, height, z0]],
        dtype=np.float32,
    )
    normals = np.array([n, n, n, n], dtype=np.float32)
    uvs = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], dtype=np.float32)
    indices = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)
    return MeshData(positions=positions, normals=normals, uvs=uvs, indices=indices, material=mat)


def flat_ring(cx, cz, y, r_in, r_out, mat, sectors=28):
    positions, uvs = [], []
    normals = []
    for r in (r_in, r_out):
        for i in range(sectors + 1):
            a = (i / sectors) * math.tau
            positions.append([cx + r * math.cos(a), y, cz + r * math.sin(a)])
            normals.append([0.0, 1.0, 0.0])
            uvs.append([0.5, 0.5])
    stride = sectors + 1
    indices = []
    for i in range(sectors):
        a, b = i, i + 1
        c, d = stride + i, stride + i + 1
        indices.extend([a, b, c, b, d, c])
    return MeshData(
        positions=np.asarray(positions, dtype=np.float32),
        normals=np.asarray(normals, dtype=np.float32),
        uvs=np.asarray(uvs, dtype=np.float32),
        indices=np.asarray(indices, dtype=np.uint32),
        material=mat,
    )


def gable_prism(hz, y_base, y_apex, x0, x1, mat):
    verts: list[list[float]] = []
    idx: list[int] = []

    def tri(a, b, c):
        base = len(verts)
        verts.extend([list(a), list(b), list(c)])
        idx.extend([base, base + 1, base + 2])

    def quad(a, b, c, d):
        tri(a, b, c)
        tri(a, c, d)

    a0 = (x0, y_base, -hz)
    b0 = (x0, y_base, hz)
    c0 = (x0, y_apex, 0.0)
    a1 = (x1, y_base, -hz)
    b1 = (x1, y_base, hz)
    c1 = (x1, y_apex, 0.0)
    tri(a1, c1, b1)
    tri(a0, b0, c0)
    quad(b0, b1, c1, c0)
    quad(a1, a0, c0, c1)
    n = len(verts)
    mesh = MeshData(
        positions=np.asarray(verts, dtype=np.float32),
        normals=np.zeros((n, 3), dtype=np.float32),
        uvs=np.zeros((n, 2), dtype=np.float32),
        indices=np.asarray(idx, dtype=np.uint32),
        material=mat,
    )
    return mesh.recompute_normals()


def pitched_roof(hx, hz, wall_top, rise, mat_roof, mat_gable, ov=0.5, thick=0.12, louvers=False, mat_louver=None):
    parts = []
    length = 2.0 * (hx + ov)
    slope_w = math.hypot(hz + ov, rise) + 0.15
    pitch = math.atan2(rise, hz + ov)
    for sign in (1.0, -1.0):
        slab = make_box(length, thick, slope_w, center=(0.0, 0.0, 0.0), material=mat_roof)
        slab.rotate_euler(rx=sign * pitch)
        slab.translate(0.0, wall_top + rise * 0.5, sign * (hz + ov) * 0.5)
        parts.append(slab)
    for gx0, gx1 in ((hx - 0.3, hx), (-hx, -hx + 0.3)):
        parts.append(gable_prism(hz - 0.05, wall_top - 0.02, wall_top + rise - 0.03, gx0, gx1, mat_gable))
    if louvers and mat_louver:
        for frac in (0.3, 0.55, 0.8):
            wz = 2.0 * hz * (1.0 - frac) * 0.9
            y = wall_top + rise * frac
            for sx in (hx + 0.04, -hx - 0.04):
                parts.append(make_box(0.05, 0.09, wz, center=(sx, y, 0.0), material=mat_louver))
    return parts


def asphalt_textures(seed: int, lo, hi, size: int = 512, wet_rough_lo: float = 0.24):
    rng = np.random.default_rng(seed)
    n = fbm_noise(size, size, seed=seed, octaves=[(24.0, 0.5), (8.0, 0.3), (2.5, 0.2)])
    blotch = fbm_noise(size, size, seed=seed + 99, octaves=[(40.0, 0.6), (12.0, 0.4)])
    spk = speckle_field(rng, size, size, sigma=1.4)
    alb = np.array(lo, dtype=np.float32) + (np.array(hi, dtype=np.float32) - np.array(lo, dtype=np.float32)) * n[..., None]
    darken = 0.68 + 0.32 * np.clip((blotch - 0.15) / 0.55, 0.0, 1.0)
    alb = alb * darken[..., None] * (0.88 + 0.24 * spk)[..., None]
    height = np.clip(0.65 * n + 0.35 * spk, 0.0, 1.0)
    wet_src = fbm_noise(size, size, seed=seed + 7, octaves=[(18.0, 0.7), (6.0, 0.3)])
    wet = np.clip((wet_src - 0.52) / 0.28, 0.0, 1.0)
    wet = wet * wet * (3.0 - 2.0 * wet)
    rough = np.clip(0.62 - (0.62 - wet_rough_lo) * wet + (n - 0.5) * 0.08, 0.15, 0.9)
    ao = 0.84 + 0.16 * n
    return rgb_to_png(quantize(alb, 72)), make_orm_png(quantize(ao, 72), quantize(rough, 72), 0.0, (size, size)), height_to_normal_png(height, 1.6)


def court_textures():
    w, h = 1024, 640
    seed = 310
    rng = np.random.default_rng(seed)
    n = fbm_noise(h, w, seed=seed, octaves=[(32.0, 0.5), (10.0, 0.3), (3.0, 0.2)])
    blotch = fbm_noise(h, w, seed=seed + 99, octaves=[(48.0, 0.6), (14.0, 0.4)])
    spk = speckle_field(rng, h, w, sigma=1.4)
    lo = np.array((0.24, 0.30, 0.36), dtype=np.float32)
    hi = np.array((0.36, 0.43, 0.50), dtype=np.float32)
    alb = lo + (hi - lo) * n[..., None]
    darken = 0.68 + 0.32 * np.clip((blotch - 0.15) / 0.55, 0.0, 1.0)
    alb = alb * darken[..., None] * (0.89 + 0.22 * spk)[..., None]
    base = Image.fromarray(np.clip(alb * 255.0, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    px = w / 34.0
    py = h / 22.0

    def x_at(dx):
        return dx * px

    def y_at(dz):
        return dz * py

    paint = (238, 238, 232, 255)
    draw.rectangle([x_at(1.0), y_at(1.0), x_at(33.0), y_at(21.0)], outline=paint, width=5)
    draw.line([(x_at(17.0), y_at(1.0)), (x_at(17.0), y_at(21.0))], fill=paint, width=5)
    r = 1.8
    draw.ellipse([x_at(17.0 - r), y_at(11.0 - r), x_at(17.0 + r), y_at(11.0 + r)], outline=paint, width=5)
    draw.rectangle([x_at(3.0), y_at(11.0 - 2.45), x_at(8.8), y_at(11.0 + 2.45)], outline=paint, width=5)
    draw.rectangle([x_at(25.2), y_at(11.0 - 2.45), x_at(31.0), y_at(11.0 + 2.45)], outline=paint, width=5)
    ov = np.asarray(overlay).astype(np.float32)
    weather = fbm_noise(h, w, seed=seed + 31, octaves=[(20.0, 0.6), (5.0, 0.4)])
    ov[..., 3] = ov[..., 3] * (0.45 + 0.55 * weather)
    overlay = Image.fromarray(ov.astype(np.uint8), mode="RGBA")
    alb_img = Image.alpha_composite(base, overlay).convert("RGB")
    alb_arr = np.asarray(alb_img).astype(np.float32) / 255.0
    height = np.clip(0.65 * n + 0.35 * spk, 0.0, 1.0)
    wet_src = fbm_noise(h, w, seed=seed + 7, octaves=[(20.0, 0.7), (7.0, 0.3)])
    wet = np.clip((wet_src - 0.52) / 0.28, 0.0, 1.0)
    wet = wet * wet * (3.0 - 2.0 * wet)
    rough = np.clip(0.58 - 0.30 * wet + (n - 0.5) * 0.08, 0.18, 0.9)
    ao = 0.86 + 0.14 * n
    return (
        rgb_to_png(quantize(alb_arr, 72)),
        make_orm_png(quantize(ao, 72), quantize(rough, 72), 0.0, (h, w)),
        height_to_normal_png(height, 1.4),
    )


def stucco_textures(size: int = 512):
    n = fbm_noise(size, size, seed=410, octaves=[(30.0, 0.5), (9.0, 0.3), (2.5, 0.2)])
    warm = np.array((0.97, 0.94, 0.89), dtype=np.float32)
    alb = warm[None, None, :] * (0.90 + 0.10 * n)[..., None]
    ao = 0.93 + 0.07 * n
    rough = 0.86 + (n - 0.5) * 0.10
    return rgb_to_png(quantize(alb, 96)), make_orm_png(quantize(ao, 96), quantize(rough, 96), 0.0, (size, size)), height_to_normal_png(n, 1.1)


def roof_textures(size: int = 512):
    h, w = size, size
    n = fbm_noise(h, w, seed=520, octaves=[(26.0, 0.5), (8.0, 0.3), (2.5, 0.2)])
    warp = fbm_noise(h, w, seed=521, octaves=[(18.0, 0.7), (5.0, 0.3)])
    yy = np.arange(h, dtype=np.float32)[:, None] * np.ones((1, w), dtype=np.float32)
    stripe = 0.5 + 0.5 * np.sin((yy / float(h)) * 14.0 * math.tau + (warp - 0.5) * 2.0)
    groove = np.clip((stripe - 0.12) / 0.25, 0.0, 1.0)
    lo = np.array((0.40, 0.19, 0.12), dtype=np.float32)
    hi = np.array((0.62, 0.33, 0.21), dtype=np.float32)
    mixv = np.clip(stripe * 0.65 + n * 0.35, 0.0, 1.0)
    alb = lo + (hi - lo) * mixv[..., None]
    alb = alb * (0.62 + 0.38 * groove)[..., None] * (0.92 + 0.16 * n)[..., None]
    height = np.clip(stripe * 0.75 + n * 0.25 - (1.0 - groove) * 0.35, 0.0, 1.0)
    ao = 0.78 + 0.22 * groove
    rough = 0.84 + (n - 0.5) * 0.10
    return rgb_to_png(quantize(alb, 72)), make_orm_png(quantize(ao, 72), quantize(rough, 72), 0.0, (size, size)), height_to_normal_png(height, 2.2)


def grass_textures(size: int = 512):
    rng = np.random.default_rng(610)
    n = fbm_noise(size, size, seed=610, octaves=[(28.0, 0.5), (9.0, 0.3), (2.5, 0.2)])
    patch = fbm_noise(size, size, seed=611, octaves=[(36.0, 0.65), (10.0, 0.35)])
    spk = speckle_field(rng, size, size, sigma=1.4)
    lo = np.array((0.21, 0.33, 0.13), dtype=np.float32)
    hi = np.array((0.36, 0.48, 0.21), dtype=np.float32)
    alb = lo + (hi - lo) * n[..., None]
    brown = np.array((0.40, 0.33, 0.18), dtype=np.float32)
    bm = np.clip((patch - 0.60) / 0.25, 0.0, 1.0)[..., None]
    alb = alb * (1.0 - bm) + brown * bm
    alb = alb * (0.88 + 0.24 * spk)[..., None]
    alb = np.clip(alb, 0.0, 1.0)
    orm = make_orm_png(0.95, 0.95, 0.0, (size, size))
    return rgb_to_png(quantize(alb, 72)), orm, height_to_normal_png(n, 1.2), alb


def veranda_textures(size: int = 512):
    rng = np.random.default_rng(710)
    n = fbm_noise(size, size, seed=710, octaves=[(24.0, 0.5), (8.0, 0.3), (2.5, 0.2)])
    lo = np.array((0.13, 0.37, 0.25), dtype=np.float32)
    hi = np.array((0.21, 0.48, 0.32), dtype=np.float32)
    alb = lo + (hi - lo) * n[..., None]
    yy, xx = np.mgrid[0:size, 0:size]
    tile_id = (xx // 128 + yy // 128) % 2
    alb = alb * np.where(tile_id[..., None] == 0, 0.92, 1.0)
    grout = ((xx % 128) < 6) | ((yy % 128) < 6)
    img = Image.fromarray(np.clip(alb * 255.0, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(img)
    for ty in range(4):
        for tx in range(4):
            cx = tx * 128 + 64
            cy = ty * 128 + 64
            draw.polygon([(cx, cy - 30), (cx + 30, cy), (cx, cy + 30), (cx - 30, cy)], outline=(196, 220, 196), width=3)
    alb_arr = np.asarray(img).astype(np.float32) / 255.0
    alb_arr[grout] = np.array((0.17, 0.21, 0.18), dtype=np.float32)
    alb_arr = alb_arr * (0.90 + 0.18 * speckle_field(rng, size, size, sigma=1.6))[..., None]
    height = np.where(grout, 0.15, 0.72 + 0.18 * n).astype(np.float32)
    wet_src = fbm_noise(size, size, seed=711, octaves=[(18.0, 0.7), (6.0, 0.3)])
    wet = np.clip((wet_src - 0.52) / 0.28, 0.0, 1.0)
    rough = np.clip(0.52 - 0.22 * wet, 0.25, 0.8)
    ao = np.where(grout, 0.72, 0.95).astype(np.float32)
    return rgb_to_png(quantize(np.clip(alb_arr, 0.0, 1.0), 72)), make_orm_png(ao, quantize(rough, 72), 0.0, (size, size)), height_to_normal_png(height, 2.0)


def foliage_textures(seed: int, lo, hi, size: int = 512):
    n = fbm_noise(size, size, seed=seed, octaves=[(24.0, 0.48), (8.0, 0.32), (2.5, 0.2)])
    fleck = speckle_field(np.random.default_rng(seed + 1), size, size, sigma=1.5)
    vein = np.clip(0.5 + 0.5 * np.sin(np.arange(size, dtype=np.float32)[None, :] * (math.tau / 29.0) + n * 2.0), 0.0, 1.0)
    leaf = np.asarray(lo, dtype=np.float32) + (np.asarray(hi, dtype=np.float32) - np.asarray(lo, dtype=np.float32)) * n[..., None]
    leaf *= (0.86 + 0.14 * fleck)[..., None]
    leaf *= (0.94 + 0.06 * vein)[..., None]
    height = np.clip(0.65 * n + 0.35 * vein, 0.0, 1.0)
    ao = 0.82 + 0.18 * n
    rough = 0.86 + 0.1 * fleck
    return rgb_to_png(quantize(np.clip(leaf, 0.0, 1.0), 96)), make_orm_png(ao, rough, 0.0, (size, size)), height_to_normal_png(height, 1.35)


def bark_textures(size: int = 512):
    grain = directional_fur_noise(size, size, seed=810, streak_y=6.0, streak_x=1.3)
    broad = fbm_noise(size, size, seed=811, octaves=[(38.0, 0.65), (12.0, 0.35)])
    ridge = 0.5 + 0.5 * np.sin(np.arange(size, dtype=np.float32)[None, :] * (math.tau / 21.0) + broad * 3.0)
    wood = np.asarray((0.20, 0.12, 0.065), dtype=np.float32) + np.asarray((0.22, 0.16, 0.095), dtype=np.float32) * grain[..., None]
    wood *= (0.72 + 0.28 * ridge)[..., None]
    height = np.clip(0.55 * grain + 0.45 * ridge, 0.0, 1.0)
    ao = 0.78 + 0.22 * ridge
    rough = 0.78 + 0.18 * broad
    return rgb_to_png(quantize(np.clip(wood, 0.0, 1.0), 96)), make_orm_png(ao, rough, 0.0, (size, size)), height_to_normal_png(height, 1.8)


def lightmap_png(width: int, height: int, area: str) -> bytes:
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    u = xx / max(width - 1, 1)
    v = yy / max(height - 1, 1)
    noise = fbm_noise(height, width, seed=920 if area == "cafe" else 940, octaves=[(48.0, 0.55), (16.0, 0.3), (4.0, 0.15)])
    distance = np.minimum.reduce([u, 1.0 - u, v, 1.0 - v])
    edge_ao = 0.84 + 0.16 * smoothstep(0.0, 0.12, distance)
    warm = 0.96 + 0.06 * (0.62 * (1.0 - u) + 0.38 * v)
    cloud = 0.97 + (noise - 0.5) * 0.055
    if area == "cafe":
        local_x = (u - 0.5) * 18.0
        local_z = (v - 0.5) * 14.0
        eave = np.exp(-((np.maximum(np.abs(local_x) - 6.1, 0.0) / 1.3) ** 2 + (np.maximum(np.abs(local_z) - 4.1, 0.0) / 1.0) ** 2))
        shade = 1.0 - 0.13 * eave
        linear = np.stack([warm * cloud * edge_ao * shade, warm * 0.985 * cloud * edge_ao * shade, warm * 0.94 * cloud * edge_ao * shade], axis=-1)
    elif area == "court":
        local_x = (u - 0.5) * 34.0
        local_z = (v - 0.5) * 22.0
        hoop_shadow = np.zeros((height, width), dtype=np.float32)
        for x_at in (-13.0, 13.0):
            hoop_shadow += np.exp(-(((local_x - x_at - 1.8) / 0.85) ** 2 + ((local_z + 1.2) / 3.2) ** 2))
        shade = 1.0 - np.minimum(0.12 * hoop_shadow, 0.18)
        linear = np.stack([cloud * edge_ao * shade, cloud * 0.985 * edge_ao * shade, cloud * 0.95 * edge_ao * shade], axis=-1)
    else:
        raise ValueError(f"unsupported lightmap area: {area}")
    linear = np.clip(linear, 0.0, 1.0)
    srgb = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.power(linear, 1.0 / 2.4) - 0.055)
    return rgb_to_png(srgb, mode="RGB")


def make_all_textures():
    road = asphalt_textures(110, (0.23, 0.21, 0.18), (0.38, 0.35, 0.30))
    court = court_textures()
    stucco = stucco_textures()
    roof = roof_textures()
    grass_alb, grass_orm, grass_nrm, grass_arr = grass_textures()
    veranda = veranda_textures()
    canopy_a = foliage_textures(760, (0.055, 0.20, 0.075), (0.18, 0.40, 0.13))
    canopy_b = foliage_textures(780, (0.12, 0.26, 0.075), (0.30, 0.47, 0.15))
    bark = bark_textures()
    stats = []
    groups = [
        ("asphalt_road", road, 512, 512),
        ("asphalt_court", court, 1024, 640),
        ("stucco", stucco, 512, 512),
        ("roof_tile", roof, 512, 512),
        ("grass_ground", (grass_alb, grass_orm, grass_nrm), 512, 512),
        ("veranda_tile", veranda, 512, 512),
        ("foliage_a", canopy_a, 512, 512),
        ("foliage_b", canopy_b, 512, 512),
        ("bark", bark, 512, 512),
    ]
    for label, triple, w, h in groups:
        for kind, png in zip(("albedo", "orm", "normal"), triple):
            stats.append({"name": f"{label}_{kind}", "size_px": [w, h], "bytes": len(png)})
    tex = {
        "road": road,
        "court": court,
        "stucco": stucco,
        "roof": roof,
        "grass": (grass_alb, grass_orm, grass_nrm),
        "grass_arr": grass_arr,
        "veranda": veranda,
        "canopy_a": canopy_a,
        "canopy_b": canopy_b,
        "bark": bark,
    }
    return tex, stats


def build_cafe_event_hall() -> list[MeshData]:
    parts = [
        make_box(10.8, 0.08, 7.2, center=(0.0, 0.34, 0.0), material="hall_floor"),
        make_box(10.8, 0.08, 7.2, center=(0.0, 3.18, 0.0), material="hall_ceiling"),
        make_box(0.08, 1.7, 2.5, center=(-5.72, 1.55, 0.0), material="hall_screen"),
        make_box(0.08, 1.45, 4.4, center=(0.0, 2.05, -3.72), material="hall_backdrop"),
    ]
    for rail_x in (-2.0, 2.0):
        parts.append(make_box(0.08, 0.07, 5.8, center=(rail_x, 3.1, 0.0), material="hall_fixture"))
        for light_z in (-2.2, 0.0, 2.2):
            parts.append(make_ellipsoid(0.1, 0.05, 0.11, rings=4, sectors=8, center=(rail_x, 3.02, light_z), material="lamp_globe"))
    return parts


def build_cafe() -> list[MeshData]:
    parts: list[MeshData] = []
    parts.append(make_box(12.6, 0.3, 8.6, center=(0.0, 0.15, 0.0), material="concrete"))
    parts.extend([
        make_box(12.0, 3.4, 0.24, center=(0.0, 1.7, -3.88), material="stucco_cafe"),
        make_box(12.0, 3.4, 0.24, center=(0.0, 1.7, 3.88), material="stucco_cafe"),
        make_box(0.24, 3.4, 7.52, center=(-5.88, 1.7, 0.0), material="stucco_cafe"),
        make_box(0.24, 3.4, 0.8, center=(5.88, 1.7, -3.6), material="stucco_cafe"),
        make_box(0.24, 3.4, 0.8, center=(5.88, 1.7, 3.6), material="stucco_cafe"),
    ])
    parts.extend(
        pitched_roof(6.0, 4.0, 3.4, 1.4, "roof_tile", "cafe_gable", ov=0.55, louvers=True, mat_louver="cafe_gable_dark")
    )
    parts.append(make_box(0.06, 2.4, 6.4, center=(6.04, 1.5, 0.0), material="glass_dark"))
    parts.append(make_box(0.08, 0.55, 6.4, center=(6.06, 2.95, 0.0), material="cafe_gable"))
    for mz in (-2.1, 0.0, 2.1):
        parts.append(make_box(0.05, 2.4, 0.09, center=(6.08, 1.5, mz), material="pillar_white"))
    for wz in (-2.0, 2.0):
        parts.append(make_box(0.06, 1.2, 1.6, center=(-6.03, 1.8, wz), material="glass_dark"))
    pillars = [vert_cyl(6.5, pz, 0.0, 3.05, 0.09, "pillar_white", sectors=8) for pz in (-3.4, -1.15, 1.15, 3.4)]
    parts.append(merge_meshes(pillars, material="pillar_white"))
    awning = make_box(1.9, 0.1, 7.6, center=(0.0, 0.0, 0.0), material="roof_tile")
    awning.rotate_euler(rz=-0.16)
    awning.translate(6.85, 3.18, 0.0)
    parts.append(awning)
    parts.extend(build_cafe_event_hall())
    apply_planar_parts(parts)
    return assign_cafe_lightmap_uvs([xform(p, CAFE_CX, CAFE_CZ, CAFE_YAW) for p in parts])


def build_veranda() -> list[MeshData]:
    parts: list[MeshData] = []
    parts.append(make_box(6.5, 0.12, 16.0, center=(0.0, 0.06, 0.0), material="veranda_tile"))
    parts.append(make_box(0.9, 0.06, 16.0, center=(3.7, 0.03, 0.0), material="concrete"))
    parts.append(make_box(6.5, 0.15, 16.0, center=(0.0, 3.95, 0.0), material="wood_dark"))
    pillars = []
    for px in (-2.9, 2.9):
        for pz in (-7.3, 0.0, 7.3):
            pillars.append(vert_cyl(px, pz, 0.12, 3.875, 0.09, "pillar_white", sectors=8))
    parts.append(merge_meshes(pillars, material="pillar_white"))
    rails = [make_cylinder_between((2.9, 1.05, -7.3), (2.9, 1.05, 7.3), 0.04, 0.04, sectors=6, material="steel_dark")]
    for i in range(9):
        rz = -7.0 + i * 1.75
        rails.append(vert_cyl(2.9, rz, 0.12, 1.05, 0.02, "steel_dark", sectors=5))
    parts.append(merge_meshes(rails, material="steel_dark"))
    lamp_x, lamp_z = 1.08, 4.88
    lamp_parts = [
        vert_cyl(lamp_x, lamp_z, 0.12, 0.32, 0.1, "lamp_black", sectors=8),
        vert_cyl(lamp_x, lamp_z, 0.12, 3.0, 0.05, "lamp_black", sectors=8),
        make_ellipsoid(0.17, 0.17, 0.17, rings=6, sectors=10, center=(lamp_x, 3.12, lamp_z), material="lamp_globe"),
    ]
    parts.extend(lamp_parts)
    for bz in (-4.5, 4.5):
        parts.append(vert_cyl(2.75, bz, 0.12, 0.94, 0.32, "bin_green", sectors=12))
        parts.append(vert_cyl(2.75, bz, 0.94, 1.07, 0.34, "bin_yellow", sectors=12))
    apply_planar_parts(parts)
    return [rot_y(p, CAFE_YAW) for p in parts]


def build_court() -> list[MeshData]:
    x0, x1 = COURT_CX - 17.0, COURT_CX + 17.0
    z0, z1 = COURT_CZ - 11.0, COURT_CZ + 11.0
    apron = grid_plane(x0, x1, z0, z1, 1.5, 0.01, "asphalt_court", uv_scale=8.0)
    apron.uvs = np.stack(
        [
            (apron.positions[:, 0] - x0) / (x1 - x0),
            (apron.positions[:, 2] - z0) / (z1 - z0),
        ],
        axis=-1,
    ).astype(np.float32)
    apron.uvs2 = np.clip(apron.uvs, 0.0, 1.0).astype(np.float32)
    return [apron]


def court_arc_points(
    center_x: float,
    center_z: float,
    radius: float,
    start_degrees: float,
    end_degrees: float,
    segments: int,
) -> list[tuple[float, float]]:
    return [
        (
            center_x + radius * math.cos(math.radians(start_degrees + (end_degrees - start_degrees) * index / segments)),
            center_z + radius * math.sin(math.radians(start_degrees + (end_degrees - start_degrees) * index / segments)),
        )
        for index in range(segments + 1)
    ]


def court_circle_points(center_x: float, center_z: float, radius: float, segments: int) -> list[tuple[float, float]]:
    return [
        (
            center_x + radius * math.cos(math.tau * index / segments),
            center_z + radius * math.sin(math.tau * index / segments),
        )
        for index in range(segments)
    ]


def court_marking_paths() -> list[tuple[list[tuple[float, float]], bool]]:
    half_length = COURT_FIBA_LENGTH_M * 0.5
    half_width = COURT_FIBA_WIDTH_M * 0.5
    half_line = COURT_LINE_WIDTH_M * 0.5
    boundary_half_length = half_length + half_line
    boundary_half_width = half_width + half_line
    free_throw_depth = 5.8
    free_throw_line_half_length = 1.8 - half_line
    lane_half_width = 4.9 * 0.5 - half_line
    three_point_radius = 6.75 - half_line
    three_point_corner_z = half_width - 0.9 - half_line
    three_point_angle = math.degrees(math.asin(three_point_corner_z / three_point_radius))
    free_throw_x = half_length - free_throw_depth + half_line
    paths: list[tuple[list[tuple[float, float]], bool]] = [
        ([(-boundary_half_length, -boundary_half_width), (boundary_half_length, -boundary_half_width), (boundary_half_length, boundary_half_width), (-boundary_half_length, boundary_half_width)], True),
        ([(0.0, -(boundary_half_width + COURT_CENTERLINE_EXTENSION_M + half_line)), (0.0, boundary_half_width + COURT_CENTERLINE_EXTENSION_M + half_line)], False),
        (court_circle_points(0.0, 0.0, 1.8 - half_line, 48), True),
    ]
    for sign in (-1.0, 1.0):
        lane_x = sign * free_throw_x
        paths.append(([(sign * boundary_half_length, -lane_half_width), (lane_x, -lane_half_width)], False))
        paths.append(([(sign * boundary_half_length, lane_half_width), (lane_x, lane_half_width)], False))
        paths.append(([(lane_x, -free_throw_line_half_length), (lane_x, free_throw_line_half_length)], False))
        basket_center_x = sign * COURT_HOOP_CENTER_OFFSET_X_M
        if sign < 0.0:
            free_throw_start, free_throw_end = -90.0, 90.0
            three_point_start, three_point_end = -three_point_angle, three_point_angle
            three_point_corners = [(sign * boundary_half_length, -three_point_corner_z)]
            three_point_corners.extend(court_arc_points(
                basket_center_x,
                0.0,
                three_point_radius,
                three_point_start,
                three_point_end,
                28,
            )[1:])
            three_point_corners.append((sign * boundary_half_length, three_point_corner_z))
        else:
            free_throw_start, free_throw_end = 90.0, 270.0
            three_point_start, three_point_end = 180.0 - three_point_angle, 180.0 + three_point_angle
            three_point_corners = [(sign * boundary_half_length, three_point_corner_z)]
            three_point_corners.extend(court_arc_points(
                basket_center_x,
                0.0,
                three_point_radius,
                three_point_start,
                three_point_end,
                28,
            )[1:])
            three_point_corners.append((sign * boundary_half_length, -three_point_corner_z))
        paths.append((court_arc_points(lane_x, 0.0, 1.8 - half_line, free_throw_start, free_throw_end, 20), False))
        paths.append((three_point_corners, False))
        paths.append((court_arc_points(basket_center_x, 0.0, 1.3 - half_line, free_throw_start, free_throw_end, 16), False))
    return paths


def build_court_markings() -> MeshData:
    positions: list[tuple[float, float, float]] = []
    uvs: list[tuple[float, float]] = []
    indices: list[int] = []
    half_width = COURT_LINE_WIDTH_M * 0.5
    for points, closed in court_marking_paths():
        segment_count = len(points) if closed else len(points) - 1
        if segment_count < 1:
            continue
        segment_normals = []
        for index in range(segment_count):
            start = points[index]
            end = points[(index + 1) % len(points)]
            dx = end[0] - start[0]
            dz = end[1] - start[1]
            length = math.hypot(dx, dz)
            if length <= 1e-8:
                raise ValueError("court marking paths must not contain zero-length segments")
            segment_normals.append((-dz / length, dx / length))
        path_start = len(positions)
        for index, point in enumerate(points):
            if closed or index > 0:
                previous_normal = segment_normals[(index - 1) % segment_count]
            else:
                previous_normal = segment_normals[0]
            if closed or index < len(points) - 1:
                next_normal = segment_normals[index % segment_count]
            else:
                next_normal = segment_normals[-1]
            miter_x = previous_normal[0] + next_normal[0]
            miter_z = previous_normal[1] + next_normal[1]
            miter_length = math.hypot(miter_x, miter_z)
            if miter_length <= 1e-8:
                miter_x, miter_z = next_normal
                miter_length = 1.0
            miter_x /= miter_length
            miter_z /= miter_length
            divisor = max(abs(miter_x * next_normal[0] + miter_z * next_normal[1]), 0.25)
            offset_x = miter_x * half_width / divisor
            offset_z = miter_z * half_width / divisor
            positions.extend([
                (point[0] + offset_x, 0.035, point[1] + offset_z),
                (point[0] - offset_x, 0.035, point[1] - offset_z),
            ])
            uvs.extend([
                (point[0] + offset_x, point[1] + offset_z),
                (point[0] - offset_x, point[1] - offset_z),
            ])
        for index in range(segment_count):
            next_index = (index + 1) % len(points)
            start = path_start + index * 2
            end = path_start + next_index * 2
            indices.extend([start, end, start + 1, start + 1, end, end + 1])
    markings = MeshData(
        positions=np.asarray(positions, dtype=np.float32),
        normals=np.tile(np.asarray([[0.0, 1.0, 0.0]], dtype=np.float32), (len(positions), 1)),
        uvs=np.asarray(uvs, dtype=np.float32),
        indices=np.asarray(indices, dtype=np.uint32),
        material="hoop_white",
    )
    return xform(markings, COURT_CX, COURT_CZ, COURT_YAW)


def build_fences() -> list[MeshData]:
    quads: list[MeshData] = []
    posts: list[MeshData] = []
    rails: list[MeshData] = []
    for x0, z0, x1, z1 in COURT_FENCE_RUNS:
        quads.append(quad_vertical(x0, z0, x1, z1, 3.2, "fence_chain"))
        length = math.hypot(x1 - x0, z1 - z0)
        count = max(2, int(round(length / 4.0)) + 1)
        for i in range(count):
            t = i / (count - 1)
            posts.append(vert_cyl(x0 + (x1 - x0) * t, z0 + (z1 - z0) * t, 0.0, 3.2, 0.05, "steel_dark", sectors=6))
        rails.append(
            make_cylinder_between((x0, 3.15, z0), (x1, 3.15, z1), 0.03, 0.03, sectors=6, material="steel_dark")
        )
    for gz in (-51.875, -48.275):
        posts.append(vert_cyl(GATE_X, gz, 0.0, 3.2, 0.09, "steel_dark", sectors=8))
    rails.append(
        make_cylinder_between((GATE_X, 3.05, -51.875), (GATE_X, 3.05, -48.275), 0.05, 0.05, sectors=6, material="steel_dark")
    )
    return [
        merge_meshes(quads, material="fence_chain"),
        merge_meshes(posts, material="steel_dark"),
        merge_meshes(rails, material="steel_dark"),
    ]


def build_hoops() -> list[MeshData]:
    steel: list[MeshData] = []
    boards: list[MeshData] = []
    oranges: list[MeshData] = []
    nets: list[MeshData] = []
    for sign in (-1.0, 1.0):
        board_x = COURT_CX + sign * COURT_HOOP_BACKBOARD_OFFSET_X_M
        pole_x = board_x - sign * 1.35
        steel.append(vert_cyl(pole_x, COURT_CZ, 0.0, 3.9, 0.09, "steel_dark", sectors=8))
        steel.append(make_box(1.5, 0.12, 0.12, center=((pole_x + board_x) * 0.5, 3.82, COURT_CZ), material="steel_dark"))
        boards.append(make_box(0.06, 1.05, 1.8, center=(board_x, 3.45, COURT_CZ), material="hoop_white"))
        face_x = board_x + sign * 0.045
        oranges.append(make_box(0.02, 0.05, 0.59, center=(face_x, 3.52, COURT_CZ), material="rim_orange"))
        oranges.append(make_box(0.02, 0.05, 0.59, center=(face_x, 3.08, COURT_CZ), material="rim_orange"))
        oranges.append(make_box(0.02, 0.44, 0.05, center=(face_x, 3.3, COURT_CZ - 0.27), material="rim_orange"))
        oranges.append(make_box(0.02, 0.44, 0.05, center=(face_x, 3.3, COURT_CZ + 0.27), material="rim_orange"))
        rim_x = board_x + sign * COURT_HOOP_RIM_OFFSET_X_M
        rim_pts = [
            (rim_x + 0.23 * math.cos((i / 16.0) * math.tau), 3.05, COURT_CZ + 0.23 * math.sin((i / 16.0) * math.tau))
            for i in range(17)
        ]
        oranges.append(
            make_tube(rim_pts, [0.018] * 17, sectors=6, cap_start=False, cap_end=False, material="rim_orange")
        )
        for k in range(8):
            a1 = (k / 8.0) * math.tau
            a2 = a1 + math.pi / 8.0
            nets.append(
                make_cylinder_between(
                    (rim_x + 0.23 * math.cos(a1), 3.05, COURT_CZ + 0.23 * math.sin(a1)),
                    (rim_x + 0.13 * math.cos(a2), 2.68, COURT_CZ + 0.13 * math.sin(a2)),
                    0.008,
                    0.008,
                    sectors=4,
                    material="net_white",
                )
            )
    return [
        merge_meshes(steel, material="steel_dark"),
        merge_meshes(boards, material="hoop_white"),
        merge_meshes(oranges, material="rim_orange"),
        merge_meshes(nets, material="net_white"),
    ]


def build_boundary() -> list[MeshData]:
    hedges = [
        make_box(190.0, 1.2, 0.5, center=(65.0, 0.6, -89.75), material="hedge"),
        make_box(190.0, 1.2, 0.5, center=(65.0, 0.6, 29.75), material="hedge"),
        make_box(0.5, 1.2, 120.0, center=(-29.75, 0.6, -30.0), material="hedge"),
        make_box(0.5, 1.2, 120.0, center=(159.75, 0.6, -30.0), material="hedge"),
    ]
    posts: list[MeshData] = []
    x = -30.0
    while x <= 160.0:
        posts.append(vert_cyl(x, -89.5, 0.0, 1.55, 0.06, "trunk", sectors=5))
        posts.append(vert_cyl(x, 29.5, 0.0, 1.55, 0.06, "trunk", sectors=5))
        x += 10.0
    z = -90.0
    while z <= 30.0:
        posts.append(vert_cyl(-29.5, z, 0.0, 1.55, 0.06, "trunk", sectors=5))
        posts.append(vert_cyl(159.5, z, 0.0, 1.55, 0.06, "trunk", sectors=5))
        z += 10.0
    return [merge_meshes(hedges, material="hedge"), merge_meshes(posts, material="trunk")]


def build_bungalows() -> list[MeshData]:
    all_parts: list[MeshData] = []
    for i, (bx, bz, _rgb) in enumerate(BUNGALOWS):
        wall = f"stucco_bung{i}"
        roof = "roof_tile" if i % 2 == 0 else "roof_tile_dark"
        local: list[MeshData] = []
        local.append(make_box(10.4, 0.3, 9.2, center=(0.0, 0.15, 0.0), material="concrete"))
        local.append(make_box(10.0, 3.4, 8.8, center=(0.0, 1.7, 0.0), material=wall))
        local.extend(pitched_roof(5.0, 4.4, 3.4, 1.2, roof, wall, ov=0.45))
        local.append(make_box(0.95, 2.1, 0.08, center=(-2.8, 1.35, 4.44), material="door_dark"))
        local.append(make_box(1.3, 0.18, 0.5, center=(-2.8, 0.09, 4.65), material="concrete"))
        for wx in (0.2, 2.6):
            local.append(make_box(1.3, 1.0, 0.06, center=(wx, 1.95, 4.43), material="window_glass"))
        local.append(make_box(0.06, 1.0, 1.4, center=(5.03, 1.95, -1.2), material="window_glass"))
        local.append(make_box(0.06, 1.0, 1.4, center=(-5.03, 1.95, 1.2), material="window_glass"))
        apply_planar_parts(local)
        all_parts.extend(xform(p, bx, bz, BUNG_YAW) for p in local)
    return all_parts


def build_roadside_props() -> list[MeshData]:
    parts: list[MeshData] = []
    bodies = [vert_cyl(bx, bz, 0.0, 0.82, 0.34, "bin_green", sectors=12) for bx, bz in BOUNTY_BINS]
    lids = [vert_cyl(bx, bz, 0.82, 0.95, 0.355, "bin_yellow", sectors=12) for bx, bz in BOUNTY_BINS]
    parts.append(merge_meshes(bodies, material="bin_green"))
    parts.append(merge_meshes(lids, material="bin_yellow"))
    parts.append(make_box(1.4, 0.22, 1.0, center=(3.7, 0.11, 1.9), material="vault_wood"))
    for sz in (1.62, 2.18):
        parts.append(make_box(1.4, 0.02, 0.08, center=(3.7, 0.23, sz), material="door_dark"))
    bell_local: list[MeshData] = [
        make_box(1.15, 0.14, 0.6, center=(0.0, 0.07, 0.0), material="concrete"),
        vert_cyl(-0.44, 0.0, 0.14, 2.05, 0.05, "steel_dark", sectors=8),
        vert_cyl(0.44, 0.0, 0.14, 2.05, 0.05, "steel_dark", sectors=8),
        make_cylinder_between((-0.55, 2.02, 0.0), (0.55, 2.02, 0.0), 0.05, 0.05, sectors=8, material="steel_dark"),
        make_cylinder_between((-0.44, 1.62, 0.0), (-0.16, 2.0, 0.0), 0.02, 0.02, sectors=6, material="steel_dark"),
        make_cylinder_between((0.44, 1.62, 0.0), (0.16, 2.0, 0.0), 0.02, 0.02, sectors=6, material="steel_dark"),
        make_cylinder_between((0.0, 1.82, 0.0), (0.0, 2.02, 0.0), 0.035, 0.035, sectors=8, material="steel_dark"),
    ]
    bell_profile = [(0.32, 1.24), (0.31, 1.28), (0.24, 1.38), (0.19, 1.56), (0.16, 1.72), (0.09, 1.8), (0.001, 1.84)]
    bell_local.append(make_lathe(bell_profile, sectors=16, material="bell_gold"))
    bell_local.append(make_ellipsoid(0.06, 0.06, 0.06, rings=5, sectors=8, center=(0.0, 1.2, 0.0), material="bell_gold"))
    bell_yaw = ROAD_YAW + math.pi * 0.5
    apply_planar_parts(bell_local)
    parts.extend(xform(p, BELL_X, BELL_Z, bell_yaw) for p in bell_local)
    dir_x, dir_z = ROAD_DX / ROAD_LEN, ROAD_DZ / ROAD_LEN
    perp_x, perp_z = -dir_z, dir_x
    poles: list[MeshData] = []
    globes: list[MeshData] = []
    for dist, side in ((18.0, 1.0), (43.0, -1.0), (68.0, 1.0), (93.0, -1.0), (115.0, 1.0)):
        bx = dir_x * dist + perp_x * side * 5.2
        bz = dir_z * dist + perp_z * side * 5.2
        hx = bx - perp_x * side * 1.3
        hz = bz - perp_z * side * 1.3
        poles.append(vert_cyl(bx, bz, 0.0, 4.5, 0.07, "lamp_black", sectors=8))
        poles.append(make_cylinder_between((bx, 4.42, bz), (hx, 4.5, hz), 0.035, 0.035, sectors=6, material="lamp_black"))
        globes.append(make_ellipsoid(0.16, 0.14, 0.16, rings=6, sectors=10, center=(hx, 4.5, hz), material="lamp_globe"))
    parts.append(merge_meshes(poles, material="lamp_black"))
    parts.append(merge_meshes(globes, material="lamp_globe"))
    return parts


def point_segment_distance(px, pz, ax, az, bx, bz):
    vx, vz = bx - ax, bz - az
    wx, wz = px - ax, pz - az
    length_sq = vx * vx + vz * vz
    t = 0.0 if length_sq <= 0 else max(0.0, min(1.0, (wx * vx + wz * vz) / length_sq))
    closest_x, closest_z = ax + t * vx, az + t * vz
    return math.hypot(px - closest_x, pz - closest_z)


def inside_obb_expanded(x, z, cx, cz, hx, hz, cos_y, sin_y, expand):
    dx, dz = x - cx, z - cz
    local_x = cos_y * dx - sin_y * dz
    local_z = sin_y * dx + cos_y * dz
    return abs(local_x) < hx + expand and abs(local_z) < hz + expand


def make_foliage_billboard(x: float, z: float, trunk_h: float, lean_x: float, lean_z: float, scale: float, variant: str) -> MeshData:
    center_x = x + lean_x * 1.4
    center_z = z + lean_z * 1.4
    center_y = trunk_h + 1.0
    outline = [
        (-0.40 * scale, -0.72 * scale),
        (-0.82 * scale, -0.57 * scale),
        (-1.20 * scale, -0.28 * scale),
        (-1.42 * scale, 0.02 * scale),
        (-1.22 * scale, 0.34 * scale),
        (-0.91 * scale, 0.56 * scale),
        (-0.48 * scale, 0.69 * scale),
        (0.0, 0.75 * scale),
        (0.48 * scale, 0.69 * scale),
        (0.91 * scale, 0.56 * scale),
        (1.22 * scale, 0.34 * scale),
        (1.42 * scale, 0.02 * scale),
        (1.20 * scale, -0.28 * scale),
        (0.82 * scale, -0.57 * scale),
    ]
    base_color = np.asarray(lin((0.17, 0.38, 0.18) if variant == "canopy_a" else (0.26, 0.49, 0.22)), dtype=np.float32)
    cards: list[MeshData] = []
    orientation = math.radians(13.0 if variant == "canopy_a" else 31.0)
    for plane in range(3):
        angle = orientation + plane * math.tau / 6.0
        cosine = math.cos(angle)
        sine = math.sin(angle)
        positions = [[center_x, center_y, center_z]]
        positions.extend(
            [center_x + side * cosine, center_y + height, center_z + side * sine]
            for side, height in outline
        )
        normal = [-sine, 0.0, cosine]
        normals = [normal] * len(positions)
        uvs = [[0.5, 0.5]]
        uvs.extend([(side / (2.84 * scale) + 0.5, height / (1.47 * scale) + 0.5) for side, height in outline])
        indices = []
        for edge in range(len(outline)):
            indices.extend((0, edge + 1, (edge + 1) % len(outline) + 1))
        colors = [base_color * np.float32(0.78)]
        colors.extend(
            base_color * np.float32(0.88 + 0.12 * (index % 4) / 3.0)
            for index in range(len(outline))
        )
        cards.append(
            MeshData(
                positions=np.asarray(positions, dtype=np.float32),
                normals=np.asarray(normals, dtype=np.float32),
                uvs=np.asarray(uvs, dtype=np.float32),
                indices=np.asarray(indices, dtype=np.uint32),
                material="foliage_lod",
                colors=np.asarray(colors, dtype=np.float32),
            )
        )
    return merge_meshes(cards, material="foliage_lod")


def build_trees(road_segments: tuple[RoadSegment, ...], legacy_diagonal_clearance: bool = True):
    rng = np.random.default_rng(42)
    accepted: list[tuple[float, float]] = []
    placements: list[FoliagePlacement] = []
    attempts = 0
    while len(accepted) < 180 and attempts < 30000:
        attempts += 1
        x = float(rng.uniform(-27.0, 157.0))
        z = float(rng.uniform(-87.0, 27.0))
        if legacy_diagonal_clearance and point_segment_distance(x, z, 0.0, 0.0, GATE_X, GATE_Z) < 6.5:
            continue
        if any(
            point_segment_distance(x, z, *segment.start_xz, *segment.end_xz) < segment.width_m * 0.5 + 2.0
            for segment in road_segments
        ):
            continue
        if 107.2 < x < 147.2 and -71.8 < z < -43.8:
            continue
        if inside_obb_expanded(x, z, CAFE_CX, CAFE_CZ, 6.0, 4.0, CAFE_COS, CAFE_SIN, 2.5):
            continue
        if inside_obb_expanded(x, z, 0.0, 0.0, 3.25, 8.0, CAFE_COS, CAFE_SIN, 2.0):
            continue
        if any(inside_obb_expanded(x, z, bx, bz, 5.0, 4.4, BUNG_COS, BUNG_SIN, 2.0) for bx, bz, _ in BUNGALOWS):
            continue
        if any(math.hypot(x - bx, z - bz) < 2.5 for bx, bz in BOUNTY_BINS):
            continue
        if math.hypot(x - BELL_X, z - BELL_Z) < 2.5:
            continue
        if any(math.hypot(x - ax, z - az) < 3.6 for ax, az in accepted):
            continue
        accepted.append((x, z))
        trunk_h = float(rng.uniform(2.1, 3.1))
        lean_x = float(rng.uniform(-0.35, 0.35))
        lean_z = float(rng.uniform(-0.35, 0.35))
        canopy_mat = "canopy_a" if float(rng.random()) < 0.5 else "canopy_b"
        s = float(rng.uniform(1.5, 2.2))
        blobs = [
            (s, s * 0.72, s * 0.92, x + lean_x * 1.4, trunk_h + 1.0, z + lean_z * 1.4),
            (s * 0.62, s * 0.5, s * 0.58, x + lean_x + float(rng.uniform(-1.15, 1.15)), trunk_h + 0.55, z + lean_z + float(rng.uniform(-1.15, 1.15))),
            (s * 0.55, s * 0.45, s * 0.52, x + lean_x + float(rng.uniform(-1.3, 1.3)), trunk_h + 1.35, z + lean_z + float(rng.uniform(-1.3, 1.3))),
        ]
        tree_canopy_parts = [
            make_ellipsoid(rx, ry, rz, rings=6, sectors=9, center=(cx, cy, cz), material=canopy_mat)
            for rx, ry, rz, cx, cy, cz in blobs
        ]
        high_trunk = make_cylinder_between(
            (x, 0.0, z),
            (x + lean_x, trunk_h, z + lean_z),
            0.19,
            0.11,
            sectors=6,
            material="trunk",
        )
        high_canopy = merge_meshes(tree_canopy_parts, material=canopy_mat)
        billboard_trunk = make_cylinder_between(
            (x, 0.0, z),
            (x + lean_x, trunk_h, z + lean_z),
            0.19,
            0.11,
            sectors=6,
            material="foliage_lod",
        )
        billboard_trunk.colors = np.tile(
            np.asarray(lin((0.24, 0.15, 0.08)), dtype=np.float32),
            (len(billboard_trunk.positions), 1),
        )
        billboard = merge_meshes(
            [billboard_trunk, make_foliage_billboard(x, z, trunk_h, lean_x, lean_z, s, canopy_mat)],
            material="foliage_lod",
        )
        placements.append(
            FoliagePlacement(
                position=(x, z),
                high_parts={"trunk": high_trunk, canopy_mat: high_canopy},
                billboard=billboard,
            )
        )
    return placements, len(accepted), attempts


def foliage_distance_squared(x: float, z: float, placement: FoliagePlacement) -> float:
    dx = placement.position[0] - x
    dz = placement.position[1] - z
    return dx * dx + dz * dz


def summarize_foliage_lod(placements: list[FoliagePlacement]) -> dict:
    total_high_triangles = sum(sum(len(part.indices) // 3 for part in tree.high_parts.values()) for tree in placements)
    total_billboard_triangles = sum(len(tree.billboard.indices) // 3 for tree in placements)
    sample_points = {
        "spawn": (0.0, 0.0),
        "street_midpoint": (63.6, -28.9),
        "court": (COURT_CX, COURT_CZ),
    }
    presets = {"auto": FOLIAGE_AUTO_DISTANCE, "low": FOLIAGE_LOW_DISTANCE}
    samples = {}
    for preset, distance in presets.items():
        preset_samples = {}
        for name, (x, z) in sample_points.items():
            near_trees = [tree for tree in placements if foliage_distance_squared(x, z, tree) <= distance * distance]
            far_trees = [tree for tree in placements if foliage_distance_squared(x, z, tree) > distance * distance]
            near_triangles = sum(sum(len(part.indices) // 3 for part in tree.high_parts.values()) for tree in near_trees)
            far_triangles = sum(len(tree.billboard.indices) // 3 for tree in far_trees)
            selected_triangles = near_triangles + far_triangles
            high_draws = len({material for tree in near_trees for material in tree.high_parts})
            far_draws = int(bool(far_trees))
            preset_samples[name] = {
                "near_detail_trees": len(near_trees),
                "billboard_trees": len(far_trees),
                "foliage_draw_calls_before_frustum_culling": high_draws + far_draws,
                "triangles_before_frustum_culling": selected_triangles,
                "triangle_reduction_percent": round(100.0 * (1.0 - selected_triangles / max(total_high_triangles, 1)), 1),
            }
        samples[preset] = preset_samples
    return {
        "distance_measure": "horizontal camera distance to each tree origin",
        "auto_distance_m": FOLIAGE_AUTO_DISTANCE,
        "low_distance_m": FOLIAGE_LOW_DISTANCE,
        "tree_count": len(placements),
        "high_detail_triangles": total_high_triangles,
        "billboard_triangles": total_billboard_triangles,
        "billboard_triangle_reduction_percent": round(100.0 * (1.0 - total_billboard_triangles / max(total_high_triangles, 1)), 1),
        "samples": samples,
    }


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def build_sky_array():
    height, width = 256, 512
    theta = ((np.arange(height, dtype=np.float64) + 0.5) / height * math.pi)[:, None] + np.zeros((1, width))
    az = ((np.arange(width, dtype=np.float64) + 0.5) / width * math.tau)[None, :] + np.zeros((height, 1))
    sin_t = np.sin(theta)
    dir_x = sin_t * np.sin(az)
    dir_y = np.cos(theta)
    dir_z = sin_t * np.cos(az)
    zenith = np.array([0.25, 0.45, 0.65], dtype=np.float64) * 1.2
    horizon = np.array([1.2, 0.95, 0.7], dtype=np.float64) * 1.4
    hgt = np.clip((math.pi * 0.5 - theta) / (math.pi * 0.5), 0.0, 1.0)
    mixv = (1.0 - hgt) ** 1.35
    sky = zenith[None, None, :] * (1.0 - mixv[..., None]) + horizon[None, None, :] * mixv[..., None]
    depth = np.clip((theta - math.pi * 0.5) / (math.pi * 0.5), 0.0, 1.0)
    ground_top = np.array([0.34, 0.38, 0.22], dtype=np.float64)
    ground_bot = np.array([0.16, 0.18, 0.1], dtype=np.float64)
    ground = ground_top[None, None, :] * (1.0 - depth[..., None]) + ground_bot[None, None, :] * depth[..., None]
    col = np.where((theta < math.pi * 0.5)[..., None], sky, ground)
    col = col + np.exp(-np.abs(theta - math.pi * 0.5) * 5.0)[..., None] * np.array([0.22, 0.1, 0.02])
    cloud_n = 0.5 + 0.5 * np.sin(
        theta * 24.0 + 2.2 * np.sin(az * 2.0 + 0.8) + 0.9 * np.sin(az * 5.0 + theta * 4.0) + 0.5 * np.sin(az * 11.0)
    )
    cloud = np.clip((cloud_n - 0.6) / 0.35, 0.0, 1.0)
    cloud_mask = np.clip((math.pi * 0.5 - theta) / 0.9, 0.0, 1.0) * np.clip(theta / 0.5, 0.0, 1.0)
    cloud = cloud * cloud_mask * (theta < math.pi * 0.5)
    cloud_col = np.array([1.15, 1.08, 0.95], dtype=np.float64) * 1.15
    col = col * (1.0 - cloud[..., None] * 0.35) + cloud_col[None, None, :] * cloud[..., None] * 0.35
    elev = math.radians(25.0)
    hw_len = math.hypot(-0.92, 0.39)
    sun_x = (-0.92 / hw_len) * math.cos(elev)
    sun_y = math.sin(elev)
    sun_z = (0.39 / hw_len) * math.cos(elev)
    cosang = dir_x * sun_x + dir_y * sun_y + dir_z * sun_z
    disk = smoothstep(0.9986, 0.9993, cosang)
    col = col + disk[..., None] * np.array([8.0, 6.0, 3.5], dtype=np.float64)
    halo = np.power(np.clip(cosang, 0.0, 1.0), 180.0)
    col = col + halo[..., None] * np.array([2.2, 1.5, 0.7], dtype=np.float64)
    col = col + (np.power(np.clip(cosang, 0.0, 1.0), 18.0)[..., None] * np.array([0.55, 0.38, 0.18], dtype=np.float64))
    horiz_dot = np.clip((dir_x * sun_x + dir_z * sun_z) / np.maximum(sin_t, 1e-6), 0.0, 1.0)
    warm = np.power(horiz_dot, 3.0) * np.exp(-np.abs(theta - math.pi * 0.5) * 4.0) * (theta < math.pi * 0.5)
    col = col + warm[..., None] * np.array([0.35, 0.18, 0.05], dtype=np.float64)
    return np.maximum(col, 0.0)


def float_to_rgbe(col: np.ndarray) -> np.ndarray:
    maxc = col.max(axis=2)
    safe = np.where(maxc > 1e-12, maxc, 1.0)
    mant, expo = np.frexp(safe)
    scale = np.where(maxc > 1e-12, mant * 256.0 / safe, 0.0)
    rgbe = np.zeros(col.shape[:2] + (4,), dtype=np.uint8)
    for ch in range(3):
        rgbe[..., ch] = np.clip(np.floor(col[..., ch] * scale), 0, 255).astype(np.uint8)
    rgbe[..., 3] = np.where(maxc > 1e-12, np.clip(expo + 128, 0, 255), 0).astype(np.uint8)
    return rgbe


def encode_channel(vals: np.ndarray) -> bytes:
    change = np.flatnonzero(np.diff(vals)) + 1
    starts = np.concatenate([[0], change])
    ends = np.concatenate([change, [len(vals)]])
    runs = [(int(vals[s]), int(e - s)) for s, e in zip(starts, ends)]
    out = bytearray()
    lit = bytearray()
    for value, count in runs:
        remaining = count
        if remaining >= 3:
            while lit:
                chunk = bytes(lit[:128])
                out.append(len(chunk))
                out.extend(chunk)
                del lit[:128]
            while remaining >= 3:
                take = min(remaining, 127)
                out.append(128 + take)
                out.append(value)
                remaining -= take
        for _ in range(remaining):
            lit.append(value)
            if len(lit) == 128:
                out.append(128)
                out.extend(lit)
                lit.clear()
    if lit:
        out.append(len(lit))
        out.extend(lit)
    return bytes(out)


def decode_hdr(path: Path) -> dict:
    raw = path.read_bytes()
    split = raw.index(b"\n\n") + 2
    newline = raw.index(b"\n", split)
    parts = raw[split:newline].decode("ascii").strip().split()
    height, width = int(parts[1]), int(parts[3])
    pos = newline + 1
    rgbe = np.zeros((height, width, 4), dtype=np.uint8)
    for row in range(height):
        assert raw[pos] == 2 and raw[pos + 1] == 2, "bad scanline marker"
        scan_width = (raw[pos + 2] << 8) | raw[pos + 3]
        assert scan_width == width, "scanline width mismatch"
        pos += 4
        for ch in range(4):
            filled = 0
            while filled < width:
                count = raw[pos]
                pos += 1
                if count > 128:
                    run = count - 128
                    rgbe[row, filled : filled + run, ch] = raw[pos]
                    pos += 1
                    filled += run
                else:
                    rgbe[row, filled : filled + count, ch] = np.frombuffer(raw[pos : pos + count], dtype=np.uint8)
                    pos += count
                    filled += count
    assert pos == len(raw), "trailing HDR bytes"
    expo = rgbe[..., 3].astype(np.float64)
    scale = np.where(expo > 0, np.power(2.0, expo - 128.0) / 256.0, 0.0)
    floats = rgbe[..., :3].astype(np.float64) * scale[..., None]
    brightness = floats.sum(axis=2)
    flat_idx = int(np.argmax(brightness))
    return {
        "size_px": [width, height],
        "max_rgb": [round(float(v), 3) for v in floats.reshape(-1, 3).max(axis=0)],
        "mean_rgb": [round(float(v), 4) for v in floats.reshape(-1, 3).mean(axis=0)],
        "brightest_col_row": [int(flat_idx % width), int(flat_idx // width)],
        "decoded_bytes": len(raw),
    }


def write_hdr(path: Path, preview_path: Path = OUT_PREVIEW) -> tuple[int, dict]:
    col = build_sky_array()
    rgbe = float_to_rgbe(col)
    height, width = rgbe.shape[0], rgbe.shape[1]
    header = b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 256 +X 512\n"
    body = bytearray()
    for row in range(height):
        body.extend([2, 2, width >> 8, width & 255])
        for ch in range(4):
            body.extend(encode_channel(rgbe[row, :, ch]))
    data = header + bytes(body)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    disp = 1.0 - np.exp(-col * 1.15)
    preview = np.clip(disp * 255.0, 0, 255).astype(np.uint8)
    preview_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(preview, mode="RGB").save(preview_path)
    stats = decode_hdr(path)
    return len(data), stats


def patch_world_glb_metadata(
    path: Path,
    road_segments: tuple[RoadSegment, ...],
    road_plan: RoadRenderPlan | None = None,
) -> None:
    data = path.read_bytes()
    magic, version, total = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67 or version != 2 or total != len(data):
        raise ValueError("invalid source world GLB header")
    chunks: list[tuple[int, bytes]] = []
    offset = 12
    while offset < len(data):
        size, kind = struct.unpack_from("<II", data, offset)
        offset += 8
        payload = data[offset:offset + size]
        if len(payload) != size:
            raise ValueError("truncated source world GLB chunk")
        chunks.append((kind, payload))
        offset += size
    json_index = next(i for i, (kind, _) in enumerate(chunks) if kind == 0x4E4F534A)
    gltf = json.loads(chunks[json_index][1].decode("utf-8"))
    gltf["asset"]["copyright"] = "OpenStreetMap contributors, ODbL-1.0; original procedural asset by Komplek D"
    metadata = {
        "source_dataset": "OpenStreetMap contributors",
        "source_license": "ODbL-1.0",
        "source_snapshot_sha256": hashlib.sha256(OSM_SNAPSHOT.read_bytes()).hexdigest().upper(),
        "source_geojson_sha256": hashlib.sha256(SITE_GEOJSON.read_bytes()).hexdigest().upper(),
        "source_road_way_ids": sorted({segment.osm_way_id for segment in road_segments if segment.osm_way_id is not None}),
        "source_road_segment_count": len(road_segments),
        "road_width_estimates_m": OSM_ROAD_WIDTHS,
        "court_markings": {
            "node": "court_markings",
            "layout_source": "PRD section 6.2 and FIBA Official Basketball Rules 2024 Rule 2",
            "center_xz_m": [COURT_CX, COURT_CZ],
            "yaw_rad": COURT_YAW,
            "playing_dimensions_m": [COURT_FIBA_LENGTH_M, COURT_FIBA_WIDTH_M],
            "line_width_m": COURT_LINE_WIDTH_M,
            "hoop_center_offset_x_m": COURT_HOOP_CENTER_OFFSET_X_M,
            "hoop_alignment": "Existing gameplay hoop position",
            "openstreetmap_reference_way_id": 887556859,
            "openstreetmap_reference_tags": {"leisure": "pitch", "sport": "basketball", "hoops": "2"},
            "openstreetmap_polygon_used_for_placement": False,
            "site_accuracy_status": "PRD design geometry; court line placement is not site-survey verified",
        },
        "event_hall_dimensions_estimate_m": [10.8, 7.2, 2.8],
        "event_hall_placement": "Inside the existing PRD-anchored cafe shell; not georeferenced from the photograph",
        "event_hall_visual_reference": "Cakap Riau 2022-10-06 indoor-event photograph; qualitative cues only",
        "locked_prd_landmarks_preserved": True,
        "site_accuracy_status": "unverified procedural approximation",
    }
    if road_plan is not None:
        gltf["extras"] = {"site_hash": road_plan.site_hash}
        metadata.update({
            "site_hash": road_plan.site_hash,
            "source_road_edge_ids": [edge.identifier for edge in road_plan.edges],
            "rendered_road_node": "site_candidate_roads",
            "road_ownership_bounds_xz_m": list(BLOCK1_OWNERSHIP_BOUNDS),
            "road_surface_y_modeling_baseline_m": ROAD_SURFACE_Y,
            "elevation_status": "unknown; surface Y is a render baseline, not measured ground elevation",
            "road_width_source": "shared site road compiler; highway-class estimate",
        })
    gltf["asset"]["extras"] = metadata
    encoded = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    encoded += b" " * ((-len(encoded)) % 4)
    chunks[json_index] = (0x4E4F534A, encoded)
    body = bytearray()
    for kind, payload in chunks:
        body.extend(struct.pack("<II", len(payload), kind))
        body.extend(payload)
    total_length = 12 + len(body)
    path.write_bytes(struct.pack("<III", 0x46546C67, 2, total_length) + body)


def update_manifest(glb_stats: dict, hdr_bytes: int, cafe_lightmap_bytes: int, court_lightmap_bytes: int) -> dict:
    data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    previous_world = sum(int(entry.get("bytes", 0)) for entry in data.get("world", []) if isinstance(entry, dict))
    glb_entry = {
        "file": "public/assets/block1/block1.glb",
        "bytes": int(glb_stats["bytes"]),
        "tris": int(glb_stats["tris"]),
        "materials": int(glb_stats["materials"]),
        "textures": int(glb_stats["textures"]),
        "bbox_min": glb_stats["bbox_min"],
        "bbox_max": glb_stats["bbox_max"],
        "size_m": glb_stats["size_m"],
        "court_markings": {
            "node": "court_markings",
            "playing_dimensions_m": [COURT_FIBA_LENGTH_M, COURT_FIBA_WIDTH_M],
            "line_width_m": COURT_LINE_WIDTH_M,
            "placement": "Locked PRD court center and yaw",
            "layout_reference": "FIBA Official Basketball Rules 2024 Rule 2",
            "hoop_alignment": "Existing gameplay hoop position",
            "site_accuracy_status": "PRD design geometry; not site-survey verified",
        },
        "role": "Static Block 1 world with OSM road context, PRD-sized court markings, and photo-informed cafe interior detail; estimated features remain unverified",
        "route": "public/assets/block1/block1.glb",
    }
    hdr_entry = {
        "file": "public/assets/block1/env_afternoon.hdr",
        "bytes": int(hdr_bytes),
        "size_px": [512, 256],
        "format": "Radiance HDR 32-bit_rle_rgbe equirect",
        "role": "Afternoon sky IBL and environment light for Block 1",
    }
    lightmap_entries = [
        {
            "file": "public/assets/block1/cafe_lightmap.png",
            "bytes": int(cafe_lightmap_bytes),
            "size_px": [1024, 1024],
            "format": "PNG RGB sRGB lightmap",
            "role": "Cafe shell UV2 procedural diffuse and ambient occlusion approximation",
            "node": "cafe_shell",
            "mapping": "Local cafe XZ projection",
        },
        {
            "file": "public/assets/block1/court_lightmap.png",
            "bytes": int(court_lightmap_bytes),
            "size_px": [512, 512],
            "format": "PNG RGB sRGB lightmap",
            "role": "Basketball court UV2 procedural diffuse and ambient occlusion approximation",
            "node": "basketball_court",
            "mapping": "Court plane projection",
        },
    ]
    data["world"] = [glb_entry, hdr_entry, *lightmap_entries]
    summary = data.get("summary", {})
    world_bytes = int(glb_stats["bytes"]) + int(hdr_bytes) + int(cafe_lightmap_bytes) + int(court_lightmap_bytes)
    total = int(summary.get("total_bytes", 0)) - previous_world + world_bytes
    summary["total_bytes"] = total
    summary["total_mb"] = round(total / (1024 * 1024), 2)
    summary["mobile_15mb_budget_ok"] = bool(total < 15 * 1024 * 1024)
    data["summary"] = summary
    MANIFEST_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return summary


def register_materials(builder: GlbBuilder, textures: dict, candidate: bool = False) -> None:
    builder.add_material(tex_mat("ground_grass", (0.34, 0.44, 0.24), *textures["grass"], roughness=0.95))
    builder.add_material(tex_mat("road_asphalt", (0.33, 0.30, 0.26), *textures["road"], roughness=0.92))
    if candidate:
        builder.add_material(flat_mat("road_concrete", (0.58, 0.57, 0.53), roughness=0.92))
    builder.add_material(tex_mat("asphalt_court", (0.30, 0.37, 0.43), *textures["court"], roughness=0.6))
    builder.add_material(tex_mat("stucco_cafe", (0.93, 0.89, 0.81), *textures["stucco"], roughness=0.85))
    builder.add_material(tex_mat("roof_tile", (0.58, 0.27, 0.19), *textures["roof"], roughness=0.8))
    builder.add_material(tex_mat("roof_tile_dark", (0.32, 0.30, 0.32), *textures["roof"], roughness=0.82))
    builder.add_material(tex_mat("veranda_tile", (0.16, 0.42, 0.29), *textures["veranda"], roughness=0.55))
    builder.add_material(tex_mat("trunk", (0.33, 0.23, 0.15), *textures["bark"], roughness=0.9))
    builder.add_material(tex_mat("canopy_a", (0.17, 0.38, 0.18), *textures["canopy_a"], roughness=0.95))
    builder.add_material(tex_mat("canopy_b", (0.26, 0.49, 0.22), *textures["canopy_b"], roughness=0.95))
    builder.add_material(flat_mat("foliage_lod", (1.0, 1.0, 1.0), roughness=0.95, double=True))
    for i, (_bx, _bz, rgb) in enumerate(BUNGALOWS):
        builder.add_material(tex_mat(f"stucco_bung{i}", rgb, *textures["stucco"], roughness=0.88))
    specs = [
        ("cafe_gable", (0.16, 0.36, 0.58), {"roughness": 0.8}),
        ("cafe_gable_dark", (0.1, 0.24, 0.42), {"roughness": 0.8}),
        ("glass_dark", (0.06, 0.11, 0.14), {"roughness": 0.18, "metallic": 0.2, "alpha": 0.42}),
        ("pillar_white", (0.95, 0.95, 0.93), {"roughness": 0.6}),
        ("concrete", (0.64, 0.62, 0.57), {"roughness": 0.9}),
        ("hall_floor", (0.82, 0.79, 0.72), {"roughness": 0.88}),
        ("hall_ceiling", (0.91, 0.91, 0.87), {"roughness": 0.88}),
        ("hall_fixture", (0.14, 0.16, 0.18), {"roughness": 0.5, "metallic": 0.55}),
        ("hall_screen", (0.91, 0.92, 0.9), {"roughness": 0.62}),
        ("hall_backdrop", (0.13, 0.24, 0.34), {"roughness": 0.82}),
        ("wood_dark", (0.32, 0.22, 0.14), {"roughness": 0.85}),
        ("steel_dark", (0.15, 0.17, 0.19), {"roughness": 0.45, "metallic": 0.65}),
        ("lamp_black", (0.08, 0.09, 0.1), {"roughness": 0.5, "metallic": 0.4}),
        ("lamp_globe", (0.98, 0.88, 0.68), {"roughness": 0.4, "emissive": (1.0, 0.78, 0.45)}),
        ("fence_chain", (0.62, 0.66, 0.68), {"roughness": 0.5, "metallic": 0.3, "alpha": 0.35, "double": True}),
        ("hedge", (0.15, 0.31, 0.15), {"roughness": 0.95}),
        ("bin_green", (0.13, 0.47, 0.23), {"roughness": 0.5}),
        ("bin_yellow", (0.9, 0.7, 0.1), {"roughness": 0.45}),
        ("bell_gold", (0.85, 0.62, 0.18), {"roughness": 0.3, "metallic": 0.9}),
        ("hoop_white", (0.94, 0.94, 0.92), {"roughness": 0.5}),
        ("rim_orange", (0.96, 0.46, 0.09), {"roughness": 0.45}),
        ("net_white", (0.9, 0.9, 0.87), {"roughness": 0.9}),
        ("door_dark", (0.26, 0.17, 0.1), {"roughness": 0.8}),
        ("window_glass", (0.52, 0.68, 0.76), {"roughness": 0.25, "metallic": 0.1}),
        ("vault_wood", (0.48, 0.35, 0.2), {"roughness": 0.85}),
    ]
    for name, rgb, kwargs in specs:
        builder.add_material(flat_mat(name, rgb, **kwargs))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", action="store_true")
    candidate = parser.parse_args().candidate
    output_dir = CANDIDATE_DIR if candidate else BLOCK1_DIR
    output_dir.mkdir(parents=True, exist_ok=True)
    out_glb = output_dir / "block1.glb"
    out_hdr = output_dir / "env_afternoon.hdr"
    out_preview = output_dir / "world_hdr_preview.png" if candidate else OUT_PREVIEW
    cafe_lightmap_path = output_dir / "cafe_lightmap.png"
    court_lightmap_path = output_dir / "court_lightmap.png"
    if candidate:
        road_plan = compile_road_render_plan()
        road_segments = road_segments_for_foliage(road_plan)
        if not road_plan.block1_triangles:
            raise ValueError("the shared road compiler produced no road surface inside the Block 1 owner bounds")
        duplicate_road_segments = 0
    else:
        road_plan = None
        road_segments, duplicate_road_segments = load_osm_road_segments()
        if not road_segments:
            raise ValueError("site-footprints.geojson contains no road segments in the playable corridor")
    textures, texture_stats = make_all_textures()
    builder = GlbBuilder("block1")
    register_materials(builder, textures, candidate)
    node_ids: list[int] = []

    def add_group(name: str, parts: list[MeshData]) -> None:
        node_ids.append(builder.add_static_mesh(name, parts))

    ground = planar_uv(make_box(190.0, 0.04, 120.0, center=(65.0, -0.04, -30.0), material="ground_grass"), 8.0)
    if candidate:
        add_group("ground", [ground])
        candidate_road_meshes = []
        for edge in road_plan.edges:
            material = "road_concrete" if edge.surface == "concrete" else "road_asphalt"
            candidate_roads = road_mesh(edge.block1_triangles, material)
            if candidate_roads is not None:
                candidate_road_meshes.append(candidate_roads)
        if candidate_road_meshes:
            add_group("site_candidate_roads", candidate_road_meshes)
    else:
        road = make_box(ROAD_LEN, 0.04, 7.0, center=(0.0, -0.02, 0.0), material="road_asphalt")
        road.rotate_euler(ry=ROAD_YAW)
        road.translate(ROAD_DX * 0.5, 0.0, ROAD_DZ * 0.5)
        planar_uv(road, 8.0)
        add_group("ground_and_road", [ground, road])
        add_group("osm_site_roads", build_osm_roads(road_segments))
    add_group("cafe_shell", build_cafe())
    add_group("cafe_veranda", build_veranda())
    add_group("basketball_court", build_court())
    court_markings = build_court_markings()
    add_group("court_markings", [court_markings])
    add_group("court_fences", build_fences())
    add_group("hoops", build_hoops())
    add_group("corridor_boundary", build_boundary())
    add_group("bungalows", build_bungalows())
    add_group("roadside_props", build_roadside_props())
    foliage_instances, tree_count, tree_attempts = build_trees(road_segments, legacy_diagonal_clearance=not candidate)
    high_parts_by_material: dict[str, list[MeshData]] = {"trunk": [], "canopy_a": [], "canopy_b": []}
    high_offsets = {material: 0 for material in high_parts_by_material}
    billboard_parts: list[MeshData] = []
    billboard_offset = 0
    instance_metadata = []
    for foliage_instance in foliage_instances:
        ranges = {}
        for material in high_parts_by_material:
            part = foliage_instance.high_parts.get(material)
            start = high_offsets[material]
            count = len(part.indices) if part is not None else 0
            if part is not None:
                high_parts_by_material[material].append(part)
                high_offsets[material] += count
            ranges[material] = [start, count]
        billboard_start = billboard_offset
        billboard_count = len(foliage_instance.billboard.indices)
        billboard_parts.append(foliage_instance.billboard)
        billboard_offset += billboard_count
        ranges["billboard"] = [billboard_start, billboard_count]
        instance_metadata.append(
            {
                "position": [float(value) for value in foliage_instance.position],
                "ranges": ranges,
            }
        )
    tree_node_ids = []
    batch_metadata = []
    for material, parts in high_parts_by_material.items():
        if not parts:
            continue
        node_name = f"trees_high_{material}"
        high_node_id = builder.add_static_mesh(node_name, [merge_meshes(parts, material=material)])
        tree_node_ids.append(high_node_id)
        batch_metadata.append({"id": material, "node": node_name, "tier": "high"})
    billboard_node_name = "trees_billboard"
    billboard_node_id = builder.add_static_mesh(
        billboard_node_name,
        [merge_meshes(billboard_parts, material="foliage_lod")],
    )
    tree_node_ids.append(billboard_node_id)
    batch_metadata.append({"id": "billboard", "node": billboard_node_name, "tier": "billboard"})
    tree_root_id = len(builder._nodes)
    builder._nodes.append(
        {
            "name": "trees",
            "children": tree_node_ids,
            "extras": {
                "foliageLod": {
                    "autoDistance": FOLIAGE_AUTO_DISTANCE,
                    "lowDistance": FOLIAGE_LOW_DISTANCE,
                    "batches": batch_metadata,
                    "instances": instance_metadata,
                }
            },
        }
    )
    node_ids.append(tree_root_id)
    foliage_lod_stats = summarize_foliage_lod(foliage_instances)
    root_idx = len(builder._nodes)
    builder._nodes.append({"name": "block1", "children": node_ids})
    builder._scene_nodes = [root_idx]
    glb_stats = builder.write(out_glb)
    patch_world_glb_metadata(out_glb, road_segments, road_plan)
    glb_stats["bytes"] = out_glb.stat().st_size
    hdr_bytes, hdr_stats = write_hdr(out_hdr, out_preview)
    cafe_lightmap_bytes = lightmap_png(1024, 1024, "cafe")
    court_lightmap_bytes = lightmap_png(512, 512, "court")
    cafe_lightmap_path.write_bytes(cafe_lightmap_bytes)
    court_lightmap_path.write_bytes(court_lightmap_bytes)
    summary = None if candidate else update_manifest(glb_stats, hdr_bytes, len(cafe_lightmap_bytes), len(court_lightmap_bytes))
    if summary is not None:
        assert summary["mobile_15mb_budget_ok"], f"world assets exceed 15 MB: {summary['total_bytes']} bytes"
    report = {
        **({"site_hash": road_plan.site_hash} if road_plan is not None else {}),
        "glb": glb_stats,
        "hdr_bytes": hdr_bytes,
        "hdr_decode": hdr_stats,
        "pbr_textures": texture_stats,
        "lightmaps": {
            "cafe": {"file": str(cafe_lightmap_path), "bytes": len(cafe_lightmap_bytes), "size_px": [1024, 1024]},
            "court": {"file": str(court_lightmap_path), "bytes": len(court_lightmap_bytes), "size_px": [512, 512]},
        },
        "trees": tree_count,
        "tree_attempts": tree_attempts,
        "foliage_lod": foliage_lod_stats,
        **({
            "site_candidate_roads": {
                "node": "site_candidate_roads",
                "edge_count": len(road_plan.edges),
                "way_ids": sorted({edge.source_way for edge in road_plan.edges if edge.source_way is not None}),
                "block1_triangle_count": len(road_plan.block1_triangles),
                "district_triangle_count": len(road_plan.district_triangles),
                "width_source": "shared site road compiler; highway-class estimate",
                "surface_y_modeling_baseline_m": ROAD_SURFACE_Y,
                "elevation_status": "unknown",
                "ownership_bounds_xz_m": list(BLOCK1_OWNERSHIP_BOUNDS),
            }
        } if road_plan is not None else {
            "osm_site_roads": {
                "segment_count": len(road_segments),
                "duplicate_segments_removed": duplicate_road_segments,
                "way_ids": sorted({segment.osm_way_id for segment in road_segments}),
                "segments_by_class": {road_class: sum(segment.highway == road_class for segment in road_segments) for road_class in OSM_ROAD_WIDTHS},
                "width_estimates_m": OSM_ROAD_WIDTHS,
            }
        }),
        "court_markings": {
            "node": "court_markings",
            "playing_dimensions_m": [COURT_FIBA_LENGTH_M, COURT_FIBA_WIDTH_M],
            "line_width_m": COURT_LINE_WIDTH_M,
            "paths": len(court_marking_paths()),
            "triangles": len(court_markings.indices) // 3,
        },
        **({
            "manifest_total_bytes": summary["total_bytes"],
            "manifest_total_mb": summary["total_mb"],
            "mobile_15mb_budget_ok": summary["mobile_15mb_budget_ok"],
        } if summary is not None else {}),
        "preview": str(out_preview),
    }
    print(json.dumps(report, indent=2))
    assert glb_stats["tris"] < 80000, f"world over tri budget: {glb_stats['tris']}"
    assert hdr_stats["max_rgb"][0] > 5.0, "HDR sun disk missing"
    assert struct.unpack_from("<I", out_glb.read_bytes()[:4], 0)[0] == 0x46546C67


if __name__ == "__main__":
    main()
