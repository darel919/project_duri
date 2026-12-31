from __future__ import annotations

import math

import numpy as np

from gltf_builder import MeshData


def clip_segment(
    a: tuple[float, float],
    b: tuple[float, float],
    bounds: tuple[float, float, float, float],
) -> tuple[tuple[float, float], tuple[float, float]] | None:
    xmin, xmax, zmin, zmax = bounds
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


def road_strip_segment(
    a: tuple[float, float],
    b: tuple[float, float],
    width_m: float,
    material: str,
) -> MeshData | None:
    dx = b[0] - a[0]
    dz = b[1] - a[1]
    length = math.hypot(dx, dz)
    if length < 0.05:
        return None
    nx = -dz / length * width_m * 0.5
    nz = dx / length * width_m * 0.5
    points = (
        (a[0] + nx, a[1] + nz),
        (b[0] + nx, b[1] + nz),
        (b[0] - nx, b[1] - nz),
        (a[0] - nx, a[1] - nz),
    )
    positions = np.asarray([(x, 0.005, z) for x, z in points], dtype=np.float32)
    normals = np.tile(np.asarray([[0.0, 1.0, 0.0]], dtype=np.float32), (4, 1))
    uvs = np.asarray([(x / 8.0, z / 8.0) for x, z in points], dtype=np.float32)
    indices = np.asarray([0, 1, 2, 0, 2, 3], dtype=np.uint32)
    return MeshData(positions, normals, uvs, indices, material=material)
