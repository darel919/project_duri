"""Pure-Python glTF 2.0 binary (.glb) builder for Komplek D (project_duri).

Produces spec-compliant Y-up, 1 unit = 1 m glTF 2.0 binaries with:
- Embedded PNG PBR textures (baseColor, ORM metallicRoughness+occlusion, normal, emissive)
- Procedural organic & hard-surface mesh builders (lathe, loft/tube, ellipsoid, rounded box, extrude)
- Skeletal rigging (skins, inverseBindMatrices, JOINTS_0, WEIGHTS_0)
- Keyframe animations (translation, rotation quaternions, scale)
- Strict 4-byte aligned binary chunks and glTF accessor min/max bounds
"""

from __future__ import annotations

import io
import json
import math
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter


# ---------------------------------------------------------------------------
# Math helpers
# ---------------------------------------------------------------------------

def normalize(v: np.ndarray, eps: float = 1e-8) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, eps)


def quat_from_euler(rx: float = 0.0, ry: float = 0.0, rz: float = 0.0) -> list[float]:
    """XYZ intrinsic Euler (radians) -> glTF quaternion [x, y, z, w]."""
    cx, sx = math.cos(rx * 0.5), math.sin(rx * 0.5)
    cy, sy = math.cos(ry * 0.5), math.sin(ry * 0.5)
    cz, sz = math.cos(rz * 0.5), math.sin(rz * 0.5)
    x = sx * cy * cz + cx * sy * sz
    y = cx * sy * cz - sx * cy * sz
    z = cx * cy * sz + sx * sy * cz
    w = cx * cy * cz - sx * sy * sz
    q = np.array([x, y, z, w], dtype=np.float64)
    q /= np.linalg.norm(q)
    return [float(q[0]), float(q[1]), float(q[2]), float(q[3])]


def quat_from_axis_angle(axis: tuple[float, float, float], angle: float) -> list[float]:
    a = np.asarray(axis, dtype=np.float64)
    a /= max(float(np.linalg.norm(a)), 1e-9)
    s = math.sin(angle * 0.5)
    return [float(a[0] * s), float(a[1] * s), float(a[2] * s), float(math.cos(angle * 0.5))]


def quat_mul(a: list[float], b: list[float]) -> list[float]:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    q = np.array([
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ], dtype=np.float64)
    q /= max(float(np.linalg.norm(q)), 1e-9)
    return [float(c) for c in q]


def mat4_translate(t: tuple[float, float, float]) -> np.ndarray:
    m = np.eye(4, dtype=np.float32)
    m[0, 3], m[1, 3], m[2, 3] = t
    return m


# ---------------------------------------------------------------------------
# Procedural texture synthesis
# ---------------------------------------------------------------------------

def fbm_noise(h: int, w: int, seed: int = 0, octaves: list[tuple[float, float]] | None = None) -> np.ndarray:
    """Smooth tileable-ish 2D fractional Brownian motion in [0, 1]."""
    rng = np.random.default_rng(seed)
    if octaves is None:
        octaves = [(32.0, 0.5), (14.0, 0.28), (6.0, 0.14), (2.2, 0.08)]
    acc = np.zeros((h, w), dtype=np.float32)
    total_w = 0.0
    for sigma, weight in octaves:
        raw = rng.random((h, w), dtype=np.float32)
        layer = gaussian_filter(raw, sigma=sigma, mode="wrap")
        mn, mx = float(layer.min()), float(layer.max())
        if mx > mn:
            layer = (layer - mn) / (mx - mn)
        acc += layer * weight
        total_w += weight
    return np.clip(acc / max(total_w, 1e-6), 0.0, 1.0)


def height_to_normal_png(height: np.ndarray, strength: float = 2.5) -> bytes:
    """Convert [0,1] height map to OpenGL tangent-space normal map PNG bytes."""
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5 * strength
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5 * strength
    nx = -dx
    ny = dy  # OpenGL +Y up
    nz = np.ones_like(height)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-8
    rgb = np.stack([
        (nx / norm * 0.5 + 0.5),
        (ny / norm * 0.5 + 0.5),
        (nz / norm * 0.5 + 0.5),
    ], axis=-1)
    img = Image.fromarray(np.clip(rgb * 255.0, 0, 255).astype(np.uint8), mode="RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def rgb_to_png(arr: np.ndarray, mode: str = "RGB") -> bytes:
    if arr.dtype != np.uint8:
        arr = np.clip(arr * 255.0, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode=mode)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def make_orm_png(ao: np.ndarray | float, roughness: np.ndarray | float, metalness: np.ndarray | float, size: tuple[int, int]) -> bytes:
    """Pack ORM map per PRD §13.1: R=AO, G=Roughness, B=Metalness."""
    h, w = size
    r = np.full((h, w), ao, dtype=np.float32) if np.isscalar(ao) else np.asarray(ao, dtype=np.float32)
    g = np.full((h, w), roughness, dtype=np.float32) if np.isscalar(roughness) else np.asarray(roughness, dtype=np.float32)
    b = np.full((h, w), metalness, dtype=np.float32) if np.isscalar(metalness) else np.asarray(metalness, dtype=np.float32)
    return rgb_to_png(np.stack([r, g, b], axis=-1), mode="RGB")


def directional_fur_noise(h: int, w: int, seed: int = 1, streak_y: float = 10.0, streak_x: float = 1.4) -> np.ndarray:
    rng = np.random.default_rng(seed)
    base = rng.random((h, w), dtype=np.float32)
    fine = gaussian_filter(base, sigma=(streak_y, streak_x), mode="wrap")
    coarse = gaussian_filter(rng.random((h, w), dtype=np.float32), sigma=(streak_y * 2.5, streak_x * 6.0), mode="wrap")
    mix = 0.65 * (fine - fine.min()) / max(fine.max() - fine.min(), 1e-6) + 0.35 * (coarse - coarse.min()) / max(coarse.max() - coarse.min(), 1e-6)
    return np.clip(mix, 0.0, 1.0)


def wood_grain_noise(h: int, w: int, seed: int = 7, rings: float = 9.0) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u = xx / max(w - 1, 1)
    v = yy / max(h - 1, 1)
    warp = fbm_noise(h, w, seed=seed, octaves=[(28.0, 0.6), (10.0, 0.3), (3.5, 0.1)])
    wave = np.sin((u * rings + warp * 2.8 + v * 0.6) * math.tau) * 0.5 + 0.5
    fine = gaussian_filter(np.random.default_rng(seed + 11).random((h, w), dtype=np.float32), sigma=(18.0, 0.8), mode="wrap")
    fine = (fine - fine.min()) / max(fine.max() - fine.min(), 1e-6)
    return np.clip(wave * 0.72 + fine * 0.28, 0.0, 1.0)


# ---------------------------------------------------------------------------
# Mesh container & procedural geometry builders
# ---------------------------------------------------------------------------

@dataclass
class MeshData:
    positions: np.ndarray  # (N, 3) float32
    normals: np.ndarray    # (N, 3) float32
    uvs: np.ndarray        # (N, 2) float32
    indices: np.ndarray    # (M,) uint32
    joints: Optional[np.ndarray] = None   # (N, 4) uint16
    weights: Optional[np.ndarray] = None  # (N, 4) float32
    material: str = "default"
    colors: Optional[np.ndarray] = None  # (N, 3) float32 COLOR_0, optional
    uvs2: Optional[np.ndarray] = None

    def transform(self, mat: np.ndarray) -> "MeshData":
        p_h = np.concatenate([self.positions, np.ones((len(self.positions), 1), dtype=np.float32)], axis=1)
        pos = (mat @ p_h.T).T[:, :3].astype(np.float32)
        nmat = np.linalg.inv(mat[:3, :3]).T.astype(np.float32)
        nrm = normalize((nmat @ self.normals.T).T).astype(np.float32)
        return MeshData(
            positions=pos,
            normals=nrm,
            uvs=self.uvs.copy(),
            indices=self.indices.copy(),
            joints=None if self.joints is None else self.joints.copy(),
            weights=None if self.weights is None else self.weights.copy(),
            material=self.material,
            colors=None if self.colors is None else self.colors.copy(),
            uvs2=None if self.uvs2 is None else self.uvs2.copy(),
        )

    def translate(self, x: float, y: float, z: float) -> "MeshData":
        self.positions = self.positions + np.array([x, y, z], dtype=np.float32)
        return self

    def scale(self, sx: float, sy: float, sz: float) -> "MeshData":
        self.positions = self.positions * np.array([sx, sy, sz], dtype=np.float32)
        n = self.normals / np.array([max(abs(sx), 1e-6), max(abs(sy), 1e-6), max(abs(sz), 1e-6)], dtype=np.float32)
        self.normals = normalize(n).astype(np.float32)
        return self

    def rotate_euler(self, rx: float = 0.0, ry: float = 0.0, rz: float = 0.0) -> "MeshData":
        cx, sx = math.cos(rx), math.sin(rx)
        cy, sy = math.cos(ry), math.sin(ry)
        cz, sz = math.cos(rz), math.sin(rz)
        Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float32)
        Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float32)
        Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float32)
        R = Rz @ Ry @ Rx
        self.positions = (R @ self.positions.T).T.astype(np.float32)
        self.normals = normalize((R @ self.normals.T).T).astype(np.float32)
        return self

    def set_joint(self, j0: int, w0: float = 1.0, j1: int = 0, w1: float = 0.0) -> "MeshData":
        n = len(self.positions)
        s = max(w0 + w1, 1e-6)
        self.joints = np.zeros((n, 4), dtype=np.uint16)
        self.weights = np.zeros((n, 4), dtype=np.float32)
        self.joints[:, 0] = j0
        self.joints[:, 1] = j1
        self.weights[:, 0] = w0 / s
        self.weights[:, 1] = w1 / s
        return self

    def remap_uv(self, u0: float, v0: float, u1: float, v1: float) -> "MeshData":
        self.uvs = np.stack([
            u0 + self.uvs[:, 0] * (u1 - u0),
            v0 + self.uvs[:, 1] * (v1 - v0),
        ], axis=-1).astype(np.float32)
        return self

    def paint_joint_gradient_y(self, y0: float, y1: float, j0: int, j1: int) -> "MeshData":
        t = np.clip((self.positions[:, 1] - y0) / max(y1 - y0, 1e-6), 0.0, 1.0)
        n = len(self.positions)
        self.joints = np.zeros((n, 4), dtype=np.uint16)
        self.weights = np.zeros((n, 4), dtype=np.float32)
        self.joints[:, 0] = j0
        self.joints[:, 1] = j1
        self.weights[:, 0] = (1.0 - t).astype(np.float32)
        self.weights[:, 1] = t.astype(np.float32)
        return self

    def recompute_normals(self) -> "MeshData":
        nrm = np.zeros_like(self.positions, dtype=np.float32)
        tris = self.indices.reshape(-1, 3)
        p0 = self.positions[tris[:, 0]]
        p1 = self.positions[tris[:, 1]]
        p2 = self.positions[tris[:, 2]]
        fn = np.cross(p1 - p0, p2 - p0)
        np.add.at(nrm, tris[:, 0], fn)
        np.add.at(nrm, tris[:, 1], fn)
        np.add.at(nrm, tris[:, 2], fn)
        self.normals = normalize(nrm).astype(np.float32)
        return self


def merge_meshes(parts: list[MeshData], material: str | None = None) -> MeshData:
    if not parts:
        raise ValueError("merge_meshes requires at least one part")
    use_skin = any(p.joints is not None for p in parts)
    use_colors = any(p.colors is not None for p in parts)
    use_uvs2 = any(p.uvs2 is not None for p in parts)
    if use_uvs2 and any(p.uvs2 is None for p in parts):
        raise ValueError("merge_meshes requires TEXCOORD_1 on every part when any part has it")
    pos_list, nrm_list, uv_list, uv2_list, idx_list, j_list, w_list, c_list = [], [], [], [], [], [], [], []
    offset = 0
    for p in parts:
        pos_list.append(p.positions.astype(np.float32))
        nrm_list.append(p.normals.astype(np.float32))
        uv_list.append(p.uvs.astype(np.float32))
        if use_uvs2:
            uv2 = np.asarray(p.uvs2, dtype=np.float32)
            if uv2.shape != (len(p.positions), 2):
                raise ValueError("TEXCOORD_1 must match POSITION count")
            uv2_list.append(uv2)
        idx_list.append((p.indices + offset).astype(np.uint32))
        if use_colors:
            if p.colors is not None:
                c_list.append(p.colors.astype(np.float32))
            else:
                c_list.append(np.ones((len(p.positions), 3), dtype=np.float32))
        if use_skin:
            if p.joints is not None and p.weights is not None:
                j_list.append(p.joints.astype(np.uint16))
                w_list.append(p.weights.astype(np.float32))
            else:
                j = np.zeros((len(p.positions), 4), dtype=np.uint16)
                w = np.zeros((len(p.positions), 4), dtype=np.float32)
                w[:, 0] = 1.0
                j_list.append(j)
                w_list.append(w)
        offset += len(p.positions)
    return MeshData(
        positions=np.concatenate(pos_list, axis=0),
        normals=np.concatenate(nrm_list, axis=0),
        uvs=np.concatenate(uv_list, axis=0),
        indices=np.concatenate(idx_list, axis=0),
        joints=np.concatenate(j_list, axis=0) if use_skin else None,
        weights=np.concatenate(w_list, axis=0) if use_skin else None,
        material=material or parts[0].material,
        colors=np.concatenate(c_list, axis=0) if use_colors else None,
        uvs2=np.concatenate(uv2_list, axis=0) if use_uvs2 else None,
    )


def make_ellipsoid(
    rx: float, ry: float, rz: float,
    rings: int = 10, sectors: int = 14,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    deform: Optional[Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray]] = None,
    material: str = "default",
) -> MeshData:
    pos, nrm, uvs, idx = [], [], [], []
    cx, cy, cz = center
    for i in range(rings + 1):
        v = i / rings
        phi = v * math.pi
        sp, cp = math.sin(phi), math.cos(phi)
        for j in range(sectors + 1):
            u = j / sectors
            theta = u * math.tau
            st, ct = math.sin(theta), math.cos(theta)
            nx = sp * ct
            ny = cp
            nz = sp * st
            p = np.array([rx * nx, ry * ny, rz * nz], dtype=np.float32)
            if deform is not None:
                p = deform(p, np.array([u, v], dtype=np.float32), np.array([nx, ny, nz], dtype=np.float32))
            pos.append([cx + float(p[0]), cy + float(p[1]), cz + float(p[2])])
            nrm.append([nx / max(rx, 1e-5), ny / max(ry, 1e-5), nz / max(rz, 1e-5)])
            uvs.append([u, v])
    stride = sectors + 1
    for i in range(rings):
        for j in range(sectors):
            a = i * stride + j
            b = a + 1
            c = a + stride
            d = c + 1
            if i > 0:
                idx.extend([a, b, c])
            if i < rings - 1:
                idx.extend([b, d, c])
    m = MeshData(
        positions=np.asarray(pos, dtype=np.float32),
        normals=normalize(np.asarray(nrm, dtype=np.float32)).astype(np.float32),
        uvs=np.asarray(uvs, dtype=np.float32),
        indices=np.asarray(idx, dtype=np.uint32),
        material=material,
    )
    if deform is not None:
        m.recompute_normals()
    return m


def make_lathe(
    profile: list[tuple[float, float]],
    sectors: int = 16,
    cap_bottom: bool = False,
    cap_top: bool = False,
    material: str = "default",
    v_scale: float = 1.0,
) -> MeshData:
    """Revolve list of (radius, y) points around +Y axis. Profile runs bottom->top."""
    pos, uvs, idx = [], [], []
    # Arc-length V parameter for clean texture mapping
    arc = [0.0]
    for i in range(1, len(profile)):
        dr = profile[i][0] - profile[i - 1][0]
        dy = profile[i][1] - profile[i - 1][1]
        arc.append(arc[-1] + math.hypot(dr, dy))
    total = max(arc[-1], 1e-6)

    for i, (r, y) in enumerate(profile):
        v = (arc[i] / total) * v_scale
        for j in range(sectors + 1):
            u = j / sectors
            theta = u * math.tau
            pos.append([r * math.cos(theta), y, r * math.sin(theta)])
            uvs.append([u, v])
    stride = sectors + 1
    for i in range(len(profile) - 1):
        for j in range(sectors):
            a = i * stride + j
            b = a + 1
            c = a + stride
            d = c + 1
            idx.extend([a, b, c, b, d, c])

    if cap_bottom and profile[0][0] > 1e-5:
        r0, y0 = profile[0]
        ci = len(pos)
        pos.append([0.0, y0, 0.0])
        uvs.append([0.5, 0.5])
        ring_start = len(pos)
        for j in range(sectors + 1):
            th = (j / sectors) * math.tau
            pos.append([r0 * math.cos(th), y0, r0 * math.sin(th)])
            uvs.append([0.5 + 0.5 * math.cos(th), 0.5 + 0.5 * math.sin(th)])
        for j in range(sectors):
            idx.extend([ci, ring_start + j, ring_start + j + 1])

    if cap_top and profile[-1][0] > 1e-5:
        r1, y1 = profile[-1]
        ci = len(pos)
        pos.append([0.0, y1, 0.0])
        uvs.append([0.5, 0.5])
        ring_start = len(pos)
        for j in range(sectors + 1):
            th = (j / sectors) * math.tau
            pos.append([r1 * math.cos(th), y1, r1 * math.sin(th)])
            uvs.append([0.5 + 0.5 * math.cos(th), 0.5 + 0.5 * math.sin(th)])
        for j in range(sectors):
            idx.extend([ci, ring_start + j + 1, ring_start + j])

    m = MeshData(
        positions=np.asarray(pos, dtype=np.float32),
        normals=np.zeros((len(pos), 3), dtype=np.float32),
        uvs=np.asarray(uvs, dtype=np.float32),
        indices=np.asarray(idx, dtype=np.uint32),
        material=material,
    )
    return m.recompute_normals()


def make_tube(
    points: list[tuple[float, float, float]],
    radii: list[float] | list[tuple[float, float]],
    sectors: int = 10,
    cap_start: bool = True,
    cap_end: bool = True,
    material: str = "default",
) -> MeshData:
    """Sweep elliptical/circular cross-section along a 3D polyline using parallel transport."""
    pts = [np.asarray(p, dtype=np.float32) for p in points]
    n_pts = len(pts)
    assert n_pts >= 2
    tangents = []
    for i in range(n_pts):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n_pts - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        tangents.append(normalize(t.astype(np.float32)))

    # Initial frame
    t0 = tangents[0]
    ref = np.array([0.0, 1.0, 0.0], dtype=np.float32) if abs(float(t0[1])) < 0.9 else np.array([1.0, 0.0, 0.0], dtype=np.float32)
    normal = normalize(np.cross(t0, ref))
    binormal = normalize(np.cross(t0, normal))

    pos, uvs, idx = [], [], []
    arc = [0.0]
    for i in range(1, n_pts):
        arc.append(arc[-1] + float(np.linalg.norm(pts[i] - pts[i - 1])))
    total = max(arc[-1], 1e-6)

    frames = []
    for i in range(n_pts):
        if i > 0:
            t_prev, t_cur = tangents[i - 1], tangents[i]
            normal = normal - np.dot(normal, t_cur) * t_cur
            if np.linalg.norm(normal) < 1e-5:
                ref2 = np.array([0.0, 0.0, 1.0], dtype=np.float32) if abs(float(t_cur[2])) < 0.9 else np.array([1.0, 0.0, 0.0], dtype=np.float32)
                normal = np.cross(t_cur, ref2)
            normal = normalize(normal)
            binormal = normalize(np.cross(t_cur, normal))
        frames.append((normal.copy(), binormal.copy()))

        rad = radii[i]
        rx, rz = (rad, rad) if isinstance(rad, (int, float)) else rad
        v = arc[i] / total
        for j in range(sectors + 1):
            u = j / sectors
            th = u * math.tau
            offset = normal * (math.cos(th) * rx) + binormal * (math.sin(th) * rz)
            pos.append(pts[i] + offset)
            uvs.append([u, v])

    stride = sectors + 1
    for i in range(n_pts - 1):
        for j in range(sectors):
            a = i * stride + j
            b = a + 1
            c = a + stride
            d = c + 1
            idx.extend([a, c, b, b, c, d])

    if cap_start:
        rad = radii[0]
        rx, rz = (rad, rad) if isinstance(rad, (int, float)) else rad
        if rx > 1e-4 and rz > 1e-4:
            ci = len(pos)
            pos.append(pts[0].copy())
            uvs.append([0.5, 0.5])
            n0, b0 = frames[0]
            rs = len(pos)
            for j in range(sectors + 1):
                th = (j / sectors) * math.tau
                pos.append(pts[0] + n0 * (math.cos(th) * rx) + b0 * (math.sin(th) * rz))
                uvs.append([0.5 + 0.5 * math.cos(th), 0.5 + 0.5 * math.sin(th)])
            for j in range(sectors):
                idx.extend([ci, rs + j, rs + j + 1])

    if cap_end:
        rad = radii[-1]
        rx, rz = (rad, rad) if isinstance(rad, (int, float)) else rad
        if rx > 1e-4 and rz > 1e-4:
            ci = len(pos)
            pos.append(pts[-1].copy())
            uvs.append([0.5, 0.5])
            n1, b1 = frames[-1]
            rs = len(pos)
            for j in range(sectors + 1):
                th = (j / sectors) * math.tau
                pos.append(pts[-1] + n1 * (math.cos(th) * rx) + b1 * (math.sin(th) * rz))
                uvs.append([0.5 + 0.5 * math.cos(th), 0.5 + 0.5 * math.sin(th)])
            for j in range(sectors):
                idx.extend([ci, rs + j + 1, rs + j])

    m = MeshData(
        positions=np.asarray(pos, dtype=np.float32),
        normals=np.zeros((len(pos), 3), dtype=np.float32),
        uvs=np.asarray(uvs, dtype=np.float32),
        indices=np.asarray(idx, dtype=np.uint32),
        material=material,
    )
    return m.recompute_normals()


def make_box(
    sx: float, sy: float, sz: float,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bevel: float = 0.0,
    material: str = "default",
) -> MeshData:
    """Create a box (optionally softly rounded by bevel ratio) with crisp face normals & full UVs."""
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    cx, cy, cz = center
    faces = [
        # +Z front
        ([(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)], (0, 0, 1)),
        # -Z back
        ([(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz)], (0, 0, -1)),
        # +X right
        ([(hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz)], (1, 0, 0)),
        # -X left
        ([(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)], (-1, 0, 0)),
        # +Y top
        ([(-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz)], (0, 1, 0)),
        # -Y bottom
        ([(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)], (0, -1, 0)),
    ]
    pos, nrm, uvs, idx = [], [], [], []
    base_uv = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    for verts, normal in faces:
        base = len(pos)
        for v, uv in zip(verts, base_uv):
            pos.append([cx + v[0], cy + v[1], cz + v[2]])
            nrm.append(list(normal))
            uvs.append(list(uv))
        idx.extend([base, base + 1, base + 2, base, base + 2, base + 3])
    m = MeshData(
        positions=np.asarray(pos, dtype=np.float32),
        normals=np.asarray(nrm, dtype=np.float32),
        uvs=np.asarray(uvs, dtype=np.float32),
        indices=np.asarray(idx, dtype=np.uint32),
        material=material,
    )
    if bevel > 0.0:
        # Gentle corner softening via cube-sphere lerp
        m_sub = make_rounded_box(sx, sy, sz, radius=bevel, center=center, material=material)
        return m_sub
    return m


def make_rounded_box(
    sx: float, sy: float, sz: float,
    radius: float = 0.03,
    segments: int = 3,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    material: str = "default",
) -> MeshData:
    """Create a smooth rounded box by clamping an ellipsoid grid to inner core."""
    hx = max(sx * 0.5 - radius, 1e-4)
    hy = max(sy * 0.5 - radius, 1e-4)
    hz = max(sz * 0.5 - radius, 1e-4)
    r = min(radius, sx * 0.49, sy * 0.49, sz * 0.49)
    n = max(segments * 2 + 2, 6)
    m = make_ellipsoid(1.0, 1.0, 1.0, rings=n, sectors=n + 4, material=material)
    # Push sphere toward superellipsoid / rounded box
    p = m.positions
    s_pow = 0.28
    ap = np.abs(p)
    sp = np.sign(p) * np.power(np.maximum(ap, 1e-8), s_pow)
    out = np.stack([
        sp[:, 0] * (hx + r),
        sp[:, 1] * (hy + r),
        sp[:, 2] * (hz + r),
    ], axis=-1).astype(np.float32)
    out += np.asarray(center, dtype=np.float32)
    m.positions = out
    return m.recompute_normals()


def make_extruded_polygon(
    poly_xz: list[tuple[float, float]],
    y_min: float,
    y_max: float,
    material: str = "default",
) -> MeshData:
    """Extrude a convex/star-shaped CCW 2D polygon in XZ from y_min to y_max."""
    n = len(poly_xz)
    cx = sum(p[0] for p in poly_xz) / n
    cz = sum(p[1] for p in poly_xz) / n
    xs = [p[0] for p in poly_xz]
    zs = [p[1] for p in poly_xz]
    mnx, mxx = min(xs), max(xs)
    mnz, mxz = min(zs), max(zs)
    rx, rz = max(mxx - mnx, 1e-5), max(mxz - mnz, 1e-5)

    pos, uvs, idx = [], [], []
    # Side wall
    for i in range(n):
        x0, z0 = poly_xz[i]
        x1, z1 = poly_xz[(i + 1) % n]
        u0, u1 = i / n, (i + 1) / n
        b = len(pos)
        pos.extend([[x0, y_min, z0], [x1, y_min, z1], [x1, y_max, z1], [x0, y_max, z0]])
        uvs.extend([[u0, 0.0], [u1, 0.0], [u1, 1.0], [u0, 1.0]])
        idx.extend([b, b + 1, b + 2, b, b + 2, b + 3])
    # Top fan
    tc = len(pos)
    pos.append([cx, y_max, cz])
    uvs.append([(cx - mnx) / rx, (cz - mnz) / rz])
    ts = len(pos)
    for x, z in poly_xz:
        pos.append([x, y_max, z])
        uvs.append([(x - mnx) / rx, (z - mnz) / rz])
    for i in range(n):
        idx.extend([tc, ts + (i + 1) % n, ts + i])
    # Bottom fan
    bc = len(pos)
    pos.append([cx, y_min, cz])
    uvs.append([(cx - mnx) / rx, (cz - mnz) / rz])
    bs = len(pos)
    for x, z in poly_xz:
        pos.append([x, y_min, z])
        uvs.append([(x - mnx) / rx, (z - mnz) / rz])
    for i in range(n):
        idx.extend([bc, bs + i, bs + (i + 1) % n])

    m = MeshData(
        positions=np.asarray(pos, dtype=np.float32),
        normals=np.zeros((len(pos), 3), dtype=np.float32),
        uvs=np.asarray(uvs, dtype=np.float32),
        indices=np.asarray(idx, dtype=np.uint32),
        material=material,
    )
    return m.recompute_normals()


def make_cylinder_between(
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    r0: float,
    r1: float | None = None,
    sectors: int = 10,
    cap: bool = True,
    material: str = "default",
) -> MeshData:
    if r1 is None:
        r1 = r0
    return make_tube([p0, p1], [r0, r1], sectors=sectors, cap_start=cap, cap_end=cap, material=material)


def make_disc(radius: float, sectors: int = 20, y: float = 0.0, double_sided: bool = False, material: str = "default") -> MeshData:
    pos = [[0.0, y, 0.0]]
    uvs = [[0.5, 0.5]]
    idx = []
    for i in range(sectors + 1):
        th = (i / sectors) * math.tau
        pos.append([radius * math.cos(th), y, radius * math.sin(th)])
        uvs.append([0.5 + 0.5 * math.cos(th), 0.5 + 0.5 * math.sin(th)])
    for i in range(sectors):
        idx.extend([0, i + 2, i + 1])
    if double_sided:
        base = len(pos)
        pos.extend([[p[0], p[1], p[2]] for p in pos])
        uvs.extend([[u[0], u[1]] for u in uvs])
        for i in range(sectors):
            idx.extend([base, base + i + 1, base + i + 2])
    m = MeshData(
        positions=np.asarray(pos, dtype=np.float32),
        normals=np.zeros((len(pos), 3), dtype=np.float32),
        uvs=np.asarray(uvs, dtype=np.float32),
        indices=np.asarray(idx, dtype=np.uint32),
        material=material,
    )
    return m.recompute_normals()


# ---------------------------------------------------------------------------
# Material, Joint, Animation descriptors
# ---------------------------------------------------------------------------

@dataclass
class PbrMaterial:
    name: str
    base_color_factor: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)
    metallic_factor: float = 0.0
    roughness_factor: float = 0.6
    emissive_factor: tuple[float, float, float] = (0.0, 0.0, 0.0)
    alpha_mode: str = "OPAQUE"  # OPAQUE, MASK, BLEND
    double_sided: bool = False
    base_color_png: Optional[bytes] = None
    orm_png: Optional[bytes] = None
    normal_png: Optional[bytes] = None
    emissive_png: Optional[bytes] = None
    env_map_intensity: Optional[float] = None


@dataclass
class JointDef:
    name: str
    parent: int  # -1 for root joint
    rest_pos: tuple[float, float, float]  # local translation relative to parent
    rest_rot: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)


@dataclass
class AnimClip:
    name: str
    duration: float
    # channels: list of (joint_name, path['rotation'|'translation'|'scale'], times, values)
    channels: list[tuple[str, str, list[float], list[list[float]]]] = field(default_factory=list)


# ---------------------------------------------------------------------------
# GLB Writer
# ---------------------------------------------------------------------------

class GlbBuilder:
    def __init__(self, asset_name: str):
        self.asset_name = asset_name
        self._buf = bytearray()
        self._buffer_views: list[dict] = []
        self._accessors: list[dict] = []
        self._images: list[dict] = []
        self._textures: list[dict] = []
        self._samplers: list[dict] = [
            {"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}
        ]
        self._materials: list[dict] = []
        self._mat_index: dict[str, int] = {}
        self._meshes: list[dict] = []
        self._nodes: list[dict] = []
        self._skins: list[dict] = []
        self._animations: list[dict] = []
        self._scene_nodes: list[int] = []
        self._png_cache: dict[bytes, int] = {}
        self.total_tris = 0
        self.bbox_min = np.array([1e9, 1e9, 1e9], dtype=np.float32)
        self.bbox_max = np.array([-1e9, -1e9, -1e9], dtype=np.float32)

    def _pad4(self) -> None:
        rem = len(self._buf) % 4
        if rem:
            self._buf.extend(b"\x00" * (4 - rem))

    def _add_bv(self, data: bytes, target: Optional[int] = None) -> int:
        self._pad4()
        offset = len(self._buf)
        self._buf.extend(data)
        bv: dict = {"buffer": 0, "byteOffset": offset, "byteLength": len(data)}
        if target is not None:
            bv["target"] = target
        idx = len(self._buffer_views)
        self._buffer_views.append(bv)
        return idx

    def _add_accessor(
        self,
        arr: np.ndarray,
        component_type: int,
        acc_type: str,
        target: Optional[int] = None,
        with_minmax: bool = False,
    ) -> int:
        bv = self._add_bv(arr.tobytes(), target=target)
        acc: dict = {
            "bufferView": bv,
            "byteOffset": 0,
            "componentType": component_type,
            "count": int(arr.shape[0]),
            "type": acc_type,
        }
        if with_minmax:
            mn = arr.min(axis=0)
            mx = arr.max(axis=0)
            if arr.ndim == 1:
                acc["min"] = [float(mn)]
                acc["max"] = [float(mx)]
            else:
                acc["min"] = [float(v) for v in mn]
                acc["max"] = [float(v) for v in mx]
        idx = len(self._accessors)
        self._accessors.append(acc)
        return idx

    def _add_png_texture(self, png_bytes: bytes, label: str) -> int:
        cached = self._png_cache.get(png_bytes)
        if cached is not None:
            return cached
        bv = self._add_bv(png_bytes)
        img_idx = len(self._images)
        self._images.append({"bufferView": bv, "mimeType": "image/png", "name": label})
        tex_idx = len(self._textures)
        self._textures.append({"sampler": 0, "source": img_idx, "name": label})
        self._png_cache[png_bytes] = tex_idx
        return tex_idx

    def add_material(self, mat: PbrMaterial) -> int:
        if mat.name in self._mat_index:
            return self._mat_index[mat.name]
        pbr: dict = {
            "baseColorFactor": [float(c) for c in mat.base_color_factor],
            "metallicFactor": float(mat.metallic_factor),
            "roughnessFactor": float(mat.roughness_factor),
        }
        if mat.base_color_png is not None:
            pbr["baseColorTexture"] = {"index": self._add_png_texture(mat.base_color_png, f"{mat.name}_albedo")}
        if mat.orm_png is not None:
            orm_tex = self._add_png_texture(mat.orm_png, f"{mat.name}_orm")
            pbr["metallicRoughnessTexture"] = {"index": orm_tex}
            # Metallic/roughness factor should be 1.0 when texture drives them
            pbr["metallicFactor"] = 1.0
            pbr["roughnessFactor"] = 1.0
        gmat: dict = {"name": mat.name, "pbrMetallicRoughness": pbr}
        if mat.orm_png is not None:
            gmat["occlusionTexture"] = {"index": pbr["metallicRoughnessTexture"]["index"], "strength": 0.85}
        if mat.normal_png is not None:
            gmat["normalTexture"] = {"index": self._add_png_texture(mat.normal_png, f"{mat.name}_normal"), "scale": 1.0}
        if mat.emissive_png is not None:
            gmat["emissiveTexture"] = {"index": self._add_png_texture(mat.emissive_png, f"{mat.name}_emissive")}
            gmat["emissiveFactor"] = [float(c) for c in (mat.emissive_factor if any(mat.emissive_factor) else (1.0, 1.0, 1.0))]
        elif any(v > 0.0 for v in mat.emissive_factor):
            gmat["emissiveFactor"] = [float(c) for c in mat.emissive_factor]
        if mat.alpha_mode != "OPAQUE":
            gmat["alphaMode"] = mat.alpha_mode
            if mat.alpha_mode == "MASK":
                gmat["alphaCutoff"] = 0.5
        if mat.double_sided:
            gmat["doubleSided"] = True
        if mat.env_map_intensity is not None:
            gmat["extras"] = {"envMapIntensity": float(mat.env_map_intensity)}
        idx = len(self._materials)
        self._materials.append(gmat)
        self._mat_index[mat.name] = idx
        return idx

    def _build_primitive(self, mesh: MeshData) -> dict:
        pos = np.ascontiguousarray(mesh.positions, dtype=np.float32)
        nrm = np.ascontiguousarray(normalize(mesh.normals), dtype=np.float32)
        uv = np.ascontiguousarray(mesh.uvs, dtype=np.float32)
        indices = np.ascontiguousarray(mesh.indices, dtype=np.uint32)

        self.total_tris += len(indices) // 3
        self.bbox_min = np.minimum(self.bbox_min, pos.min(axis=0))
        self.bbox_max = np.maximum(self.bbox_max, pos.max(axis=0))

        # Use UNSIGNED_SHORT indices when vertex count fits (smaller buffer!)
        if len(pos) < 65535:
            idx_arr = indices.astype(np.uint16)
            idx_ct = 5123
        else:
            idx_arr = indices
            idx_ct = 5125

        attrs: dict = {
            "POSITION": self._add_accessor(pos, 5126, "VEC3", target=34962, with_minmax=True),
            "NORMAL": self._add_accessor(nrm, 5126, "VEC3", target=34962),
            "TEXCOORD_0": self._add_accessor(uv, 5126, "VEC2", target=34962),
        }
        if mesh.uvs2 is not None:
            uv2 = np.ascontiguousarray(mesh.uvs2, dtype=np.float32)
            assert uv2.shape == (len(pos), 2), "TEXCOORD_1 must match POSITION count"
            attrs["TEXCOORD_1"] = self._add_accessor(uv2, 5126, "VEC2", target=34962)
        if mesh.colors is not None:
            col = np.ascontiguousarray(mesh.colors, dtype=np.float32)
            assert col.shape == (len(pos), 3), "COLOR_0 must match POSITION count"
            attrs["COLOR_0"] = self._add_accessor(col, 5126, "VEC3", target=34962, with_minmax=True)
        if mesh.joints is not None and mesh.weights is not None:
            j = np.ascontiguousarray(mesh.joints, dtype=np.uint16)
            w = np.ascontiguousarray(mesh.weights, dtype=np.float32)
            # Ensure normalized weights summing to 1.0
            ws = np.maximum(w.sum(axis=1, keepdims=True), 1e-6)
            w = (w / ws).astype(np.float32)
            attrs["JOINTS_0"] = self._add_accessor(j, 5123, "VEC4", target=34962)
            attrs["WEIGHTS_0"] = self._add_accessor(w, 5126, "VEC4", target=34962)

        prim: dict = {
            "attributes": attrs,
            "indices": self._add_accessor(idx_arr, idx_ct, "SCALAR", target=34963),
            "mode": 4,
        }
        if mesh.material in self._mat_index:
            prim["material"] = self._mat_index[mesh.material]
        return prim

    def add_static_mesh(self, name: str, parts: list[MeshData]) -> int:
        prims = [self._build_primitive(p) for p in parts]
        mesh_idx = len(self._meshes)
        self._meshes.append({"name": name, "primitives": prims})
        node_idx = len(self._nodes)
        self._nodes.append({"name": name, "mesh": mesh_idx})
        self._scene_nodes.append(node_idx)
        return node_idx

    def add_skinned_model(
        self,
        name: str,
        parts: list[MeshData],
        joints: list[JointDef],
        animations: list[AnimClip],
    ) -> None:
        # Compute world rest positions for inverseBindMatrices
        world_mats: list[np.ndarray] = []
        joint_node_indices: list[int] = []
        joint_name_to_node: dict[str, int] = {}

        for j in joints:
            local = mat4_translate(j.rest_pos)
            world = local if j.parent < 0 else (world_mats[j.parent] @ local)
            world_mats.append(world)

        # Create joint nodes
        node_base = len(self._nodes)
        children_map: dict[int, list[int]] = {}
        for i, j in enumerate(joints):
            ni = node_base + i
            joint_node_indices.append(ni)
            joint_name_to_node[j.name] = ni
            node_dict: dict = {
                "name": j.name,
                "translation": [float(v) for v in j.rest_pos],
            }
            if j.rest_rot != (0.0, 0.0, 0.0, 1.0):
                node_dict["rotation"] = [float(v) for v in j.rest_rot]
            self._nodes.append(node_dict)
            if j.parent >= 0:
                children_map.setdefault(node_base + j.parent, []).append(ni)

        for parent_ni, ch in children_map.items():
            self._nodes[parent_ni]["children"] = ch

        # Inverse bind matrices stored column-major for glTF!
        ibm = np.stack([np.linalg.inv(w).T.astype(np.float32) for w in world_mats], axis=0)
        # Flatten each matrix in column-major order (numpy .T then C-order)
        ibm_flat = np.ascontiguousarray(ibm.reshape(len(joints), 16), dtype=np.float32)
        ibm_acc = self._add_accessor(ibm_flat, 5126, "MAT4")

        skin_idx = len(self._skins)
        self._skins.append({
            "name": f"{name}_skin",
            "inverseBindMatrices": ibm_acc,
            "skeleton": joint_node_indices[0],
            "joints": joint_node_indices,
        })

        prims = [self._build_primitive(p) for p in parts]
        mesh_idx = len(self._meshes)
        self._meshes.append({"name": name, "primitives": prims})

        mesh_node_idx = len(self._nodes)
        self._nodes.append({"name": name, "mesh": mesh_idx, "skin": skin_idx})

        # Root container node holding skeleton root + skinned mesh
        root_node_idx = len(self._nodes)
        self._nodes.append({
            "name": f"{name}_root",
            "children": [joint_node_indices[0], mesh_node_idx],
        })
        self._scene_nodes.append(root_node_idx)

        # Build animations
        for clip in animations:
            samplers: list[dict] = []
            channels: list[dict] = []
            for jname, path, times, values in clip.channels:
                if jname not in joint_name_to_node:
                    continue
                t_arr = np.ascontiguousarray(times, dtype=np.float32)
                t_acc = self._add_accessor(t_arr, 5126, "SCALAR", with_minmax=True)
                v_arr = np.ascontiguousarray(values, dtype=np.float32)
                acc_type = "VEC4" if path == "rotation" else "VEC3"
                v_acc = self._add_accessor(v_arr, 5126, acc_type)
                s_idx = len(samplers)
                samplers.append({"input": t_acc, "output": v_acc, "interpolation": "LINEAR"})
                channels.append({
                    "sampler": s_idx,
                    "target": {"node": joint_name_to_node[jname], "path": path},
                })
            if channels:
                self._animations.append({
                    "name": clip.name,
                    "samplers": samplers,
                    "channels": channels,
                })

    def write(self, out_path: Path) -> dict:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        self._pad4()
        gltf: dict = {
            "asset": {
                "version": "2.0",
                "generator": "project_duri pure-Python glTF 2.0 builder",
                "copyright": "Komplek D (project_duri) - Original Generated Asset",
            },
            "scene": 0,
            "scenes": [{"name": self.asset_name, "nodes": self._scene_nodes}],
            "nodes": self._nodes,
            "meshes": self._meshes,
            "materials": self._materials,
            "buffers": [{"byteLength": len(self._buf)}],
            "bufferViews": self._buffer_views,
            "accessors": self._accessors,
        }
        if self._textures:
            gltf["samplers"] = self._samplers
            gltf["images"] = self._images
            gltf["textures"] = self._textures
        if self._skins:
            gltf["skins"] = self._skins
        if self._animations:
            gltf["animations"] = self._animations

        json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
        # Pad JSON chunk with ASCII spaces (0x20) to 4-byte boundary per glTF 2.0 spec
        jrem = len(json_bytes) % 4
        if jrem:
            json_bytes += b" " * (4 - jrem)

        bin_bytes = bytes(self._buf)
        brem = len(bin_bytes) % 4
        if brem:
            bin_bytes += b"\x00" * (4 - brem)

        total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_bytes)
        header = struct.pack("<III", 0x46546C67, 2, total_len)
        json_hdr = struct.pack("<II", len(json_bytes), 0x4E4F534A)
        bin_hdr = struct.pack("<II", len(bin_bytes), 0x004E4942)

        with open(out_path, "wb") as f:
            f.write(header)
            f.write(json_hdr)
            f.write(json_bytes)
            f.write(bin_hdr)
            f.write(bin_bytes)

        return {
            "file": out_path.name,
            "bytes": total_len,
            "tris": self.total_tris,
            "materials": len(self._materials),
            "textures": len(self._textures),
            "joints": len(self._skins[0]["joints"]) if self._skins else 0,
            "animations": [a["name"] for a in self._animations],
            "bbox_min": [round(float(v), 3) for v in self.bbox_min],
            "bbox_max": [round(float(v), 3) for v in self.bbox_max],
            "size_m": [round(float(self.bbox_max[i] - self.bbox_min[i]), 3) for i in range(3)],
        }
