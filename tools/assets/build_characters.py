"""Generate rigged, animated, PBR-textured character GLBs for Komplek D (project_duri):
- public/assets/block1/player.glb       (1.75 m tall, <= 4,500 tris, 4 animations)
- public/assets/block1/monkey.glb       (1.15 m tall, <= 1,800 tris, 8 animations)
- public/assets/block1/boss_monkey.glb  (3.60 m tall, <= 6,000 tris, 7 animations)
- public/assets/block1/tex/monkey_bounty_albedo.png
- public/assets/block1/tex/monkey_helper_albedo.png

Coordinate convention: Y-up, 1 unit = 1 meter, forward = -Z (Three.js / PRD §6.1).
"""

from __future__ import annotations

import io
import json
import math
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parent))
from gltf_builder import (
    AnimClip,
    GlbBuilder,
    JointDef,
    MeshData,
    PbrMaterial,
    directional_fur_noise,
    fbm_noise,
    height_to_normal_png,
    make_box,
    make_cylinder_between,
    make_ellipsoid,
    make_lathe,
    make_rounded_box,
    make_tube,
    merge_meshes,
    quat_from_euler,
    quat_mul,
    rgb_to_png,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = REPO_ROOT / "public" / "assets" / "block1"
TEX_DIR = OUT_DIR / "tex"


# ---------------------------------------------------------------------------
# Animation keyframe helpers
# ---------------------------------------------------------------------------

def sample_times(n: int, duration: float) -> list[float]:
    return [round((i / (n - 1)) * duration, 5) for i in range(n)]


def wave_rot(
    times: list[float],
    duration: float,
    fn,
) -> list[list[float]]:
    out = []
    for t in times:
        phase = (t / max(duration, 1e-6)) * math.tau
        rx, ry, rz = fn(phase, t / max(duration, 1e-6))
        out.append(quat_from_euler(rx, ry, rz))
    return out


def wave_pos(
    times: list[float],
    duration: float,
    base: tuple[float, float, float],
    fn,
) -> list[list[float]]:
    out = []
    for t in times:
        phase = (t / max(duration, 1e-6)) * math.tau
        dx, dy, dz = fn(phase, t / max(duration, 1e-6))
        out.append([base[0] + dx, base[1] + dy, base[2] + dz])
    return out


# ---------------------------------------------------------------------------
# Player Atlas Texture (1024x1024, 4x2 quadrant layout)
# Row 0 (v 0.0..0.5): Skin | Teal Tee | Cargo Olive | Backpack Canvas
# Row 1 (v 0.5..1.0): Dark Hair | Sneaker Teal/White | Amber Strap/Accent | Dark Belt/Sole
# ---------------------------------------------------------------------------

def make_player_textures() -> tuple[bytes, bytes, bytes]:
    W, H = 1024, 1024
    albedo = np.zeros((H, W, 3), dtype=np.float32)
    rough = np.full((H, W), 0.78, dtype=np.float32)
    metal = np.zeros((H, W), dtype=np.float32)
    ao = np.ones((H, W), dtype=np.float32)
    height = np.full((H, W), 0.5, dtype=np.float32)

    n_fine = fbm_noise(256, 256, seed=11, octaves=[(12.0, 0.5), (4.0, 0.35), (1.5, 0.15)])
    n_weave = fbm_noise(256, 256, seed=23, octaves=[(6.0, 0.4), (2.0, 0.4), (0.8, 0.2)])
    n_hair = directional_fur_noise(256, 256, seed=31, streak_y=14.0, streak_x=1.3)
    # 4x4 grid of 256px tiles -> actually 4 cols x 2 rows of 256x512 (scaled cleanly)
    def tile_fill(col: int, row: int, color_a: tuple, color_b: tuple, noise: np.ndarray, r_val: float, m_val: float = 0.0, h_scale: float = 0.2):
        x0, x1 = col * 256, (col + 1) * 256
        y0, y1 = row * 512, (row + 1) * 512
        n_rep = np.vstack([noise, noise])
        ca = np.array(color_a, dtype=np.float32)
        cb = np.array(color_b, dtype=np.float32)
        albedo[y0:y1, x0:x1] = ca + (cb - ca) * n_rep[..., None]
        rough[y0:y1, x0:x1] = np.clip(r_val + (n_rep - 0.5) * 0.10, 0.12, 0.98)
        metal[y0:y1, x0:x1] = m_val
        height[y0:y1, x0:x1] = 0.5 + (n_rep - 0.5) * h_scale

    # Row 0 (glTF UV v in 0..0.5 -> numpy y in 0..512)
    # Tile (0,0): warm SEA skin tone
    tile_fill(0, 0, (0.72, 0.51, 0.37), (0.82, 0.61, 0.46), n_fine, 0.62, 0.0, 0.08)
    # Tile (1,0): tropical teal camp shirt
    tile_fill(1, 0, (0.09, 0.43, 0.41), (0.14, 0.56, 0.52), n_weave, 0.82, 0.0, 0.18)
    # subtle cream shirt horizontal accent stripe near bottom
    albedo[400:435, 256:512] = np.array([0.88, 0.85, 0.76], dtype=np.float32)
    # Tile (2,0): khaki olive cargo shorts
    tile_fill(2, 0, (0.28, 0.31, 0.22), (0.37, 0.40, 0.29), n_weave, 0.88, 0.0, 0.25)
    # Tile (3,0): warm sand canvas backpack
    tile_fill(3, 0, (0.58, 0.46, 0.31), (0.72, 0.58, 0.40), n_weave, 0.86, 0.0, 0.30)

    # Row 1 (glTF UV v in 0.5..1.0 -> numpy y in 512..1024)
    # Tile (0,1): dark espresso hair
    tile_fill(0, 1, (0.09, 0.07, 0.055), (0.18, 0.13, 0.095), n_hair, 0.68, 0.0, 0.42)
    # Tile (1,1): off-white / slate sneakers
    tile_fill(1, 1, (0.78, 0.79, 0.76), (0.90, 0.90, 0.87), n_fine, 0.58, 0.0, 0.16)
    albedo[620:760, 256:512] = np.array([0.14, 0.36, 0.38], dtype=np.float32)
    # Tile (2,1): amber strap / badge / hardware
    tile_fill(2, 1, (0.82, 0.52, 0.10), (0.96, 0.68, 0.18), n_fine, 0.38, 0.25, 0.15)
    # Tile (3,1): dark rubber / belt / zippers / eyes
    tile_fill(3, 1, (0.08, 0.09, 0.10), (0.15, 0.16, 0.18), n_fine, 0.55, 0.08, 0.15)

    # Gentle edge AO inside tiles
    for col in range(4):
        x0, x1 = col * 256, (col + 1) * 256
        ao[:, x0:x0 + 8] *= 0.86
        ao[:, x1 - 8:x1] *= 0.86

    # Note: glTF UV v=0 maps to image top (row 0)
    return (
        rgb_to_png(albedo),
        rgb_to_png(np.stack([ao, rough, metal], axis=-1)),
        height_to_normal_png(height, strength=2.0),
    )


def uv_tile(col: int, row: int, pad: float = 0.04) -> tuple[float, float, float, float]:
    u0 = col * 0.25 + pad * 0.25
    u1 = (col + 1) * 0.25 - pad * 0.25
    v0 = row * 0.5 + pad * 0.5
    v1 = (row + 1) * 0.5 - pad * 0.5
    return u0, v0, u1, v1


def build_player() -> dict:
    # 16 joints, rest pose upright facing -Z, feet at y = 0.0, top of head ~1.75 m
    joints = [
        JointDef("root", -1, (0.0, 0.0, 0.0)),           # 0
        JointDef("pelvis", 0, (0.0, 0.90, 0.0)),         # 1
        JointDef("spine", 1, (0.0, 0.16, 0.0)),          # 2
        JointDef("chest", 2, (0.0, 0.24, 0.0)),          # 3
        JointDef("neck", 3, (0.0, 0.17, 0.0)),           # 4
        JointDef("head", 4, (0.0, 0.09, -0.01)),         # 5
        JointDef("arm_l", 3, (-0.23, 0.12, 0.0)),        # 6
        JointDef("forearm_l", 6, (-0.02, -0.27, 0.0)),   # 7
        JointDef("arm_r", 3, (0.23, 0.12, 0.0)),         # 8
        JointDef("forearm_r", 8, (0.02, -0.27, 0.0)),    # 9
        JointDef("thigh_l", 1, (-0.105, -0.04, 0.0)),    # 10
        JointDef("shin_l", 10, (0.0, -0.40, 0.0)),       # 11
        JointDef("thigh_r", 1, (0.105, -0.04, 0.0)),     # 12
        JointDef("shin_r", 12, (0.0, -0.40, 0.0)),       # 13
    ]

    SKIN = uv_tile(0, 0)
    SHIRT = uv_tile(1, 0)
    SHORTS = uv_tile(2, 0)
    PACK = uv_tile(3, 0)
    HAIR = uv_tile(0, 1)
    SHOE = uv_tile(1, 1)
    AMBER = uv_tile(2, 1)
    DARK = uv_tile(3, 1)

    parts: list[MeshData] = []

    # Pelvis / cargo shorts waist
    parts.append(make_rounded_box(0.32, 0.20, 0.22, radius=0.05, segments=2, center=(0.0, 0.90, 0.0)).remap_uv(*SHORTS).set_joint(1))
    # Belt
    parts.append(make_rounded_box(0.33, 0.045, 0.23, radius=0.01, segments=1, center=(0.0, 0.985, 0.0)).remap_uv(*DARK).set_joint(1))
    parts.append(make_box(0.06, 0.05, 0.02, center=(0.0, 0.985, -0.118)).remap_uv(*AMBER).set_joint(1))

    # Torso (tapered shirt)
    torso = make_lathe(
        [(0.14, 0.98), (0.155, 1.09), (0.185, 1.24), (0.205, 1.38), (0.17, 1.47), (0.08, 1.49)],
        sectors=14, cap_bottom=True, cap_top=True,
    ).scale(1.06, 1.0, 0.72)
    torso.remap_uv(*SHIRT).paint_joint_gradient_y(1.00, 1.32, 2, 3)
    parts.append(torso)

    # Collar rim
    parts.append(make_ellipsoid(0.095, 0.025, 0.085, rings=6, sectors=12, center=(0.0, 1.485, 0.0)).remap_uv(*AMBER).set_joint(3))

    # Neck & head
    parts.append(make_cylinder_between((0.0, 1.46, 0.0), (0.0, 1.56, -0.01), 0.058, 0.052, sectors=10).remap_uv(*SKIN).set_joint(4))
    head = make_ellipsoid(0.11, 0.132, 0.118, rings=10, sectors=14, center=(0.0, 1.635, -0.01))
    head.remap_uv(*SKIN).set_joint(5)
    parts.append(head)
    # Ears
    parts.append(make_ellipsoid(0.022, 0.032, 0.018, rings=5, sectors=8, center=(-0.108, 1.632, 0.0)).remap_uv(*SKIN).set_joint(5))
    parts.append(make_ellipsoid(0.022, 0.032, 0.018, rings=5, sectors=8, center=(0.108, 1.632, 0.0)).remap_uv(*SKIN).set_joint(5))
    # Nose & simple eyes (facing -Z)
    parts.append(make_ellipsoid(0.018, 0.026, 0.022, rings=5, sectors=8, center=(0.0, 1.622, -0.125)).remap_uv(*SKIN).set_joint(5))
    parts.append(make_ellipsoid(0.014, 0.014, 0.01, rings=4, sectors=6, center=(-0.038, 1.65, -0.115)).remap_uv(*DARK).set_joint(5))
    parts.append(make_ellipsoid(0.014, 0.014, 0.01, rings=4, sectors=6, center=(0.038, 1.65, -0.115)).remap_uv(*DARK).set_joint(5))
    # Hair cap + back taper (reads clearly from behind!)
    def hair_deform(p, uv, n):
        # Longer slightly ruffled back & top crest
        if p[2] > 0.0:
            p[1] -= 0.022 * p[2]
        if p[1] > 0.05:
            p[1] += 0.014 * math.sin(uv[0] * math.tau * 3.0)
        return p
    hair = make_ellipsoid(0.118, 0.115, 0.126, rings=8, sectors=12, center=(0.0, 1.675, 0.008), deform=hair_deform)
    hair.remap_uv(*HAIR).set_joint(5)
    parts.append(hair)

    # Signature extraction backpack on +Z back!
    parts.append(make_rounded_box(0.28, 0.36, 0.145, radius=0.04, segments=2, center=(0.0, 1.24, 0.185)).remap_uv(*PACK).set_joint(3))
    # Top flap / rolled mat
    parts.append(make_cylinder_between((-0.13, 1.445, 0.195), (0.13, 1.445, 0.195), 0.048, 0.048, sectors=10).remap_uv(*SHORTS).set_joint(3))
    # Front zip pocket
    parts.append(make_rounded_box(0.21, 0.15, 0.05, radius=0.02, segments=1, center=(0.0, 1.16, 0.26)).remap_uv(*PACK).set_joint(3))
    # Amber accent straps & buckles
    for sx in (-0.095, 0.095):
        # Back vertical strap
        parts.append(make_box(0.032, 0.32, 0.018, center=(sx, 1.26, 0.262)).remap_uv(*AMBER).set_joint(3))
        # Shoulder strap wrapping forward
        strap = make_tube([(sx, 1.44, 0.12), (sx * 1.18, 1.46, -0.02), (sx * 1.25, 1.28, -0.135), (sx * 1.18, 1.04, -0.09)], [0.018] * 4, sectors=6)
        strap.remap_uv(*DARK).set_joint(3)
        parts.append(strap)
    # Amber side water bottle pouch
    parts.append(make_cylinder_between((0.158, 1.10, 0.185), (0.158, 1.24, 0.185), 0.034, 0.032, sectors=8).remap_uv(*AMBER).set_joint(3))

    # Arms (left=-X, right=+X) with smooth deltoid shoulder caps
    for side, j_up, j_lo in ((-1, 6, 7), (1, 8, 9)):
        sx = side * 0.23
        parts.append(make_ellipsoid(0.074, 0.074, 0.070, rings=6, sectors=10, center=(sx, 1.41, 0.0)).remap_uv(*SHIRT).set_joint(j_up))
        # Short sleeve
        parts.append(make_cylinder_between((sx, 1.42, 0.0), (sx + side * 0.025, 1.28, 0.0), 0.068, 0.056, sectors=10).remap_uv(*SHIRT).set_joint(j_up))
        # Upper arm skin
        parts.append(make_cylinder_between((sx + side * 0.022, 1.29, 0.0), (sx + side * 0.028, 1.15, 0.0), 0.048, 0.043, sectors=8).remap_uv(*SKIN).set_joint(j_up))
        # Smooth elbow cap
        parts.append(make_ellipsoid(0.043, 0.043, 0.043, rings=5, sectors=8, center=(sx + side * 0.028, 1.15, 0.0)).remap_uv(*SKIN).set_joint(j_lo))
        # Forearm
        parts.append(make_cylinder_between((sx + side * 0.028, 1.15, 0.0), (sx + side * 0.025, 0.90, -0.02), 0.042, 0.034, sectors=8).remap_uv(*SKIN).set_joint(j_lo))
        # Hand
        parts.append(make_ellipsoid(0.036, 0.048, 0.028, rings=5, sectors=8, center=(sx + side * 0.024, 0.855, -0.022)).remap_uv(*SKIN).set_joint(j_lo))

    # Legs (left=-X, right=+X)
    for side, j_th, j_sh in ((-1, 10, 11), (1, 12, 13)):
        lx = side * 0.105
        # Cargo short leg
        parts.append(make_cylinder_between((lx, 0.86, 0.0), (lx, 0.56, 0.0), 0.088, 0.078, sectors=10).remap_uv(*SHORTS).set_joint(j_th))
        # Cargo pocket bulge
        parts.append(make_rounded_box(0.035, 0.11, 0.095, radius=0.012, segments=1, center=(lx + side * 0.082, 0.70, 0.01)).remap_uv(*SHORTS).set_joint(j_th))
        # Knee / lower leg skin
        parts.append(make_cylinder_between((lx, 0.57, 0.0), (lx, 0.15, 0.0), 0.060, 0.044, sectors=10).remap_uv(*SKIN).set_joint(j_sh))
        # Crew sock
        parts.append(make_cylinder_between((lx, 0.19, 0.0), (lx, 0.085, 0.0), 0.048, 0.046, sectors=8).remap_uv(*SHOE).set_joint(j_sh))
        # Sneaker upper + sole (facing -Z)
        parts.append(make_rounded_box(0.105, 0.082, 0.24, radius=0.026, segments=2, center=(lx, 0.060, -0.055)).remap_uv(*SHOE).set_joint(j_sh))
        parts.append(make_rounded_box(0.112, 0.030, 0.25, radius=0.01, segments=1, center=(lx, 0.016, -0.055)).remap_uv(*DARK).set_joint(j_sh))
        parts.append(make_box(0.07, 0.032, 0.022, center=(lx, 0.062, 0.056)).remap_uv(*AMBER).set_joint(j_sh))

    body = merge_meshes(parts, material="player_mat")
    # Calibrate exact PRD §10.1 capsule height = 1.75 m
    h_scale = 1.75 / max(float(body.positions[:, 1].max() - body.positions[:, 1].min()), 1e-5)
    y_min = float(body.positions[:, 1].min())
    body.positions[:, 1] = (body.positions[:, 1] - y_min) * h_scale
    body.positions[:, 0] *= h_scale
    body.positions[:, 2] *= h_scale
    joints = [JointDef(j.name, j.parent, (j.rest_pos[0] * h_scale, (j.rest_pos[1] - (y_min if j.parent == -1 else 0.0)) * h_scale, j.rest_pos[2] * h_scale), j.rest_rot) for j in joints]

    # Animations matching types.rs slot 0 (0=idle, 1=run, 2=jump, flags=1.0=skate)
    ti = sample_times(9, 2.0)
    idle = AnimClip("idle", 2.0, [
        ("pelvis", "translation", ti, wave_pos(ti, 2.0, (0.0, 0.90, 0.0), lambda p, u: (0.0, 0.014 * math.sin(p), 0.0))),
        ("spine", "rotation", ti, wave_rot(ti, 2.0, lambda p, u: (0.03 * math.sin(p), 0.0, 0.0))),
        ("head", "rotation", ti, wave_rot(ti, 2.0, lambda p, u: (0.03 * math.sin(p - 0.6), 0.06 * math.sin(p * 0.5), 0.0))),
        ("arm_l", "rotation", ti, wave_rot(ti, 2.0, lambda p, u: (0.04 * math.sin(p), 0.0, -0.10 - 0.02 * math.sin(p)))),
        ("arm_r", "rotation", ti, wave_rot(ti, 2.0, lambda p, u: (-0.04 * math.sin(p), 0.0, 0.10 + 0.02 * math.sin(p)))),
    ])

    tr = sample_times(13, 0.62)
    run = AnimClip("run", 0.62, [
        ("pelvis", "translation", tr, wave_pos(tr, 0.62, (0.0, 0.90, 0.0), lambda p, u: (0.0, 0.055 * abs(math.sin(p)) - 0.02, 0.0))),
        ("pelvis", "rotation", tr, wave_rot(tr, 0.62, lambda p, u: (0.14, 0.10 * math.sin(p), 0.04 * math.sin(p)))),
        ("spine", "rotation", tr, wave_rot(tr, 0.62, lambda p, u: (0.16, -0.12 * math.sin(p), 0.0))),
        ("thigh_l", "rotation", tr, wave_rot(tr, 0.62, lambda p, u: (0.68 * math.sin(p), 0.0, 0.0))),
        ("shin_l", "rotation", tr, wave_rot(tr, 0.62, lambda p, u: (-0.65 * max(0.0, math.sin(p - 0.8)) - 0.12, 0.0, 0.0))),
        ("thigh_r", "rotation", tr, wave_rot(tr, 0.62, lambda p, u: (-0.68 * math.sin(p), 0.0, 0.0))),
        ("shin_r", "rotation", tr, wave_rot(tr, 0.62, lambda p, u: (-0.65 * max(0.0, -math.sin(p - 0.8)) - 0.12, 0.0, 0.0))),
        ("arm_l", "rotation", tr, wave_rot(tr, 0.62, lambda p, u: (-0.72 * math.sin(p), 0.0, -0.14))),
        ("forearm_l", "rotation", tr, wave_rot(tr, 0.62, lambda p, u: (0.68, 0.0, 0.0))),
        ("arm_r", "rotation", tr, wave_rot(tr, 0.62, lambda p, u: (0.72 * math.sin(p), 0.0, 0.14))),
        ("forearm_r", "rotation", tr, wave_rot(tr, 0.62, lambda p, u: (0.68, 0.0, 0.0))),
    ])

    tj = sample_times(7, 0.80)
    jump = AnimClip("jump", 0.80, [
        ("pelvis", "translation", tj, wave_pos(tj, 0.80, (0.0, 0.90, 0.0), lambda p, u: (0.0, 0.08 * math.sin(u * math.pi), 0.0))),
        ("spine", "rotation", tj, wave_rot(tj, 0.80, lambda p, u: (0.18 * math.sin(u * math.pi), 0.0, 0.0))),
        ("thigh_l", "rotation", tj, wave_rot(tj, 0.80, lambda p, u: (0.65 * math.sin(u * math.pi) + 0.15, 0.0, 0.0))),
        ("shin_l", "rotation", tj, wave_rot(tj, 0.80, lambda p, u: (-0.85 * math.sin(u * math.pi), 0.0, 0.0))),
        ("thigh_r", "rotation", tj, wave_rot(tj, 0.80, lambda p, u: (0.35 * math.sin(u * math.pi) - 0.15, 0.0, 0.0))),
        ("shin_r", "rotation", tj, wave_rot(tj, 0.80, lambda p, u: (-0.55 * math.sin(u * math.pi), 0.0, 0.0))),
        ("arm_l", "rotation", tj, wave_rot(tj, 0.80, lambda p, u: (0.9 * math.sin(u * math.pi), 0.0, -0.45))),
        ("arm_r", "rotation", tj, wave_rot(tj, 0.80, lambda p, u: (0.9 * math.sin(u * math.pi), 0.0, 0.45))),
    ])

    ts = sample_times(9, 1.2)
    skate = AnimClip("skate", 1.2, [
        ("pelvis", "translation", ts, wave_pos(ts, 1.2, (0.0, 0.84, 0.0), lambda p, u: (0.0, 0.022 * math.sin(p), 0.0))),
        ("pelvis", "rotation", ts, wave_rot(ts, 1.2, lambda p, u: (0.10, -0.58, 0.06 * math.sin(p)))),
        ("spine", "rotation", ts, wave_rot(ts, 1.2, lambda p, u: (0.18, 0.35, 0.05 * math.sin(p)))),
        ("head", "rotation", ts, wave_rot(ts, 1.2, lambda p, u: (-0.08, 0.28, 0.0))),
        ("thigh_l", "rotation", ts, wave_rot(ts, 1.2, lambda p, u: (0.34, 0.0, -0.14))),
        ("shin_l", "rotation", ts, wave_rot(ts, 1.2, lambda p, u: (-0.52, 0.0, 0.0))),
        ("thigh_r", "rotation", ts, wave_rot(ts, 1.2, lambda p, u: (0.28, 0.0, 0.14))),
        ("shin_r", "rotation", ts, wave_rot(ts, 1.2, lambda p, u: (-0.48, 0.0, 0.0))),
        ("arm_l", "rotation", ts, wave_rot(ts, 1.2, lambda p, u: (0.15, 0.0, -0.78 - 0.08 * math.sin(p)))),
        ("arm_r", "rotation", ts, wave_rot(ts, 1.2, lambda p, u: (-0.15, 0.0, 0.78 + 0.08 * math.sin(p)))),
    ])

    def scale_anim_pos(clip: AnimClip, s: float) -> AnimClip:
        return AnimClip(clip.name, clip.duration, [
            (jn, path, ts, [[v[0] * s, v[1] * s, v[2] * s] for v in vals] if path == "translation" else vals)
            for jn, path, ts, vals in clip.channels
        ])
    idle, run, jump, skate = [scale_anim_pos(c, h_scale) for c in (idle, run, jump, skate)]
    alb, orm, nrm = make_player_textures()
    b = GlbBuilder("player")
    b.add_material(PbrMaterial("player_mat", base_color_png=alb, orm_png=orm, normal_png=nrm))
    b.add_skinned_model("player", [body], joints, [idle, run, jump, skate])
    return b.write(OUT_DIR / "player.glb")


# ---------------------------------------------------------------------------
# Monkey Atlas Texture (512x512, 2x2 tiles)
# (0,0): Fur coat  | (1,0): Pale belly/muzzle skin
# (0,1): Accent/face dark/ears | (1,1): Dark eyes/nose/claws
# ---------------------------------------------------------------------------

def make_monkey_textures(
    coat_a: tuple[float, float, float],
    coat_b: tuple[float, float, float],
    skin_a: tuple[float, float, float],
    skin_b: tuple[float, float, float],
    accent_a: tuple[float, float, float],
    accent_b: tuple[float, float, float],
    seed: int = 51,
) -> tuple[bytes, bytes, bytes]:
    W, H = 512, 512
    albedo = np.zeros((H, W, 3), dtype=np.float32)
    rough = np.full((H, W), 0.85, dtype=np.float32)
    metal = np.zeros((H, W), dtype=np.float32)
    ao = np.ones((H, W), dtype=np.float32)
    height = np.full((H, W), 0.5, dtype=np.float32)

    fur = directional_fur_noise(256, 256, seed=seed, streak_y=12.0, streak_x=1.5)
    skin = fbm_noise(256, 256, seed=seed + 7, octaves=[(10.0, 0.55), (3.5, 0.3), (1.2, 0.15)])

    def fill(col, row, ca, cb, n, r_val, h_s):
        x0, x1 = col * 256, (col + 1) * 256
        y0, y1 = row * 256, (row + 1) * 256
        ca_a, cb_a = np.array(ca, dtype=np.float32), np.array(cb, dtype=np.float32)
        albedo[y0:y1, x0:x1] = ca_a + (cb_a - ca_a) * n[..., None]
        rough[y0:y1, x0:x1] = np.clip(r_val + (n - 0.5) * 0.10, 0.15, 0.98)
        height[y0:y1, x0:x1] = 0.5 + (n - 0.5) * h_s

    fill(0, 0, coat_a, coat_b, fur, 0.90, 0.55)
    fill(1, 0, skin_a, skin_b, skin, 0.68, 0.16)
    fill(0, 1, accent_a, accent_b, fur, 0.82, 0.35)
    fill(1, 1, (0.04, 0.035, 0.03), (0.10, 0.08, 0.07), skin, 0.24, 0.10)

    return (
        rgb_to_png(albedo),
        rgb_to_png(np.stack([ao, rough, metal], axis=-1)),
        height_to_normal_png(height, strength=2.8),
    )


def mtile(col: int, row: int, pad: float = 0.05) -> tuple[float, float, float, float]:
    return col * 0.5 + pad * 0.5, row * 0.5 + pad * 0.5, (col + 1) * 0.5 - pad * 0.5, (row + 1) * 0.5 - pad * 0.5


def build_monkey() -> dict:
    # Macaque ~1.15 m tall, agile crouched primate stance, facing -Z
    joints = [
        JointDef("root", -1, (0.0, 0.0, 0.0)),         # 0
        JointDef("pelvis", 0, (0.0, 0.44, 0.04)),      # 1
        JointDef("spine", 1, (0.0, 0.16, -0.02)),      # 2
        JointDef("chest", 2, (0.0, 0.17, -0.03)),      # 3
        JointDef("neck", 3, (0.0, 0.12, -0.04)),       # 4
        JointDef("head", 4, (0.0, 0.08, -0.04)),       # 5
        JointDef("tail_1", 1, (0.0, 0.0, 0.15)),       # 6
        JointDef("tail_2", 6, (0.0, 0.22, 0.22)),      # 7
        JointDef("arm_l", 3, (-0.17, 0.08, -0.02)),    # 8
        JointDef("arm_r", 3, (0.17, 0.08, -0.02)),     # 9
        JointDef("leg_l", 1, (-0.12, -0.03, 0.0)),     # 10
        JointDef("leg_r", 1, (0.12, -0.03, 0.0)),      # 11
    ]

    FUR = mtile(0, 0)
    SKIN = mtile(1, 0)
    CHEST = mtile(0, 1)
    DARK = mtile(1, 1)

    parts: list[MeshData] = []
    # Pelvis & rounded torso
    parts.append(make_ellipsoid(0.16, 0.14, 0.16, rings=7, sectors=10, center=(0.0, 0.44, 0.04)).remap_uv(*FUR).set_joint(1))
    torso = make_ellipsoid(0.18, 0.24, 0.17, rings=8, sectors=10, center=(0.0, 0.67, 0.0)).remap_uv(*FUR).paint_joint_gradient_y(0.52, 0.78, 2, 3)
    parts.append(torso)
    # Pale belly patch
    parts.append(make_ellipsoid(0.135, 0.17, 0.075, rings=6, sectors=8, center=(0.0, 0.65, -0.12)).remap_uv(*SKIN).set_joint(2))
    # Ruffed shoulders
    parts.append(make_ellipsoid(0.20, 0.12, 0.15, rings=6, sectors=10, center=(0.0, 0.80, -0.02)).remap_uv(*CHEST).set_joint(3))

    # Head & expressive macaque muzzle
    parts.append(make_ellipsoid(0.145, 0.14, 0.14, rings=8, sectors=10, center=(0.0, 0.99, -0.07)).remap_uv(*FUR).set_joint(5))
    # Pale face mask + snout
    parts.append(make_ellipsoid(0.112, 0.105, 0.065, rings=6, sectors=8, center=(0.0, 0.98, -0.155)).remap_uv(*SKIN).set_joint(5))
    parts.append(make_ellipsoid(0.068, 0.056, 0.075, rings=5, sectors=8, center=(0.0, 0.935, -0.215)).remap_uv(*SKIN).set_joint(5))
    # Brow ridge
    parts.append(make_rounded_box(0.17, 0.036, 0.06, radius=0.015, segments=1, center=(0.0, 1.045, -0.168)).remap_uv(*CHEST).set_joint(5))
    # Eyes & nose
    for sx in (-0.045, 0.045):
        parts.append(make_ellipsoid(0.021, 0.021, 0.015, rings=4, sectors=6, center=(sx, 1.005, -0.208)).remap_uv(*DARK).set_joint(5))
    parts.append(make_ellipsoid(0.024, 0.016, 0.016, rings=4, sectors=6, center=(0.0, 0.955, -0.278)).remap_uv(*DARK).set_joint(5))
    # Ears
    for sx in (-0.148, 0.148):
        parts.append(make_ellipsoid(0.028, 0.046, 0.024, rings=4, sectors=6, center=(sx, 1.01, -0.05)).remap_uv(*SKIN).set_joint(5))
    # Cheek fur tufts / crown peak (hits 1.15 m exact height!)
    parts.append(make_ellipsoid(0.10, 0.06, 0.10, rings=5, sectors=8, center=(0.0, 1.09, -0.045)).remap_uv(*CHEST).set_joint(5))

    # Long expressive macaque tail
    tail1 = make_tube(
        [(0.0, 0.44, 0.17), (0.0, 0.48, 0.30), (0.0, 0.62, 0.40)],
        [0.038, 0.032, 0.026], sectors=7, cap_start=True, cap_end=False,
    ).remap_uv(*FUR).set_joint(6)
    tail2 = make_tube(
        [(0.0, 0.62, 0.40), (0.0, 0.78, 0.46), (0.0, 0.90, 0.41), (0.0, 0.87, 0.33)],
        [0.026, 0.022, 0.017, 0.011], sectors=7, cap_start=False, cap_end=True,
    ).remap_uv(*CHEST).set_joint(7)
    parts.extend([tail1, tail2])

    # Agile arms & hands with compact rounded shoulder caps (stays <= 1,800 tris budget!)
    for side, ja in ((-1, 8), (1, 9)):
        sx = side * 0.18
        parts.append(make_ellipsoid(0.060, 0.060, 0.056, rings=4, sectors=6, center=(sx, 0.78, -0.02)).remap_uv(*FUR).set_joint(ja))
        arm = make_tube(
            [(sx, 0.78, -0.02), (sx + side * 0.055, 0.56, -0.08), (sx + side * 0.035, 0.34, -0.14)],
            [0.052, 0.042, 0.033], sectors=6,
        ).remap_uv(*FUR).set_joint(ja)
        hand = make_ellipsoid(0.038, 0.042, 0.052, rings=4, sectors=6, center=(sx + side * 0.035, 0.31, -0.165)).remap_uv(*SKIN).set_joint(ja)
        parts.extend([arm, hand])

    # Legs & agile grasping feet grounded at y = 0.0 with compact rounded hip caps
    for side, jl in ((-1, 10), (1, 11)):
        lx = side * 0.12
        parts.append(make_ellipsoid(0.074, 0.072, 0.072, rings=4, sectors=6, center=(lx, 0.42, 0.04)).remap_uv(*FUR).set_joint(jl))
        leg = make_tube(
            [(lx, 0.42, 0.04), (lx + side * 0.03, 0.24, -0.02), (lx, 0.07, 0.02)],
            [0.068, 0.052, 0.038], sectors=6,
        ).remap_uv(*FUR).set_joint(jl)
        foot = make_rounded_box(0.078, 0.052, 0.165, radius=0.018, segments=1, center=(lx, 0.028, -0.04)).remap_uv(*SKIN).set_joint(jl)
        parts.extend([leg, foot])

    body = merge_meshes(parts, material="monkey_mat")

    # 8 Animations matching MonkeyState in crates/sim/src/monkey.rs
    t_idle = sample_times(9, 2.0)
    idle = AnimClip("idle", 2.0, [
        ("pelvis", "translation", t_idle, wave_pos(t_idle, 2.0, (0.0, 0.44, 0.04), lambda p, u: (0.0, 0.018 * math.sin(p), 0.0))),
        ("head", "rotation", t_idle, wave_rot(t_idle, 2.0, lambda p, u: (0.08 * math.sin(p), 0.22 * math.sin(p * 0.5), 0.0))),
        ("tail_1", "rotation", t_idle, wave_rot(t_idle, 2.0, lambda p, u: (0.08 * math.sin(p), 0.24 * math.sin(p), 0.0))),
        ("tail_2", "rotation", t_idle, wave_rot(t_idle, 2.0, lambda p, u: (0.14 * math.cos(p), 0.18 * math.sin(p), 0.0))),
    ])

    t_al = sample_times(7, 0.45)
    alert = AnimClip("alert", 0.45, [
        ("pelvis", "translation", t_al, wave_pos(t_al, 0.45, (0.0, 0.44, 0.04), lambda p, u: (0.0, 0.16 * math.sin(u * math.pi), 0.0))),
        ("chest", "rotation", t_al, wave_rot(t_al, 0.45, lambda p, u: (-0.25 * math.sin(u * math.pi), 0.0, 0.0))),
        ("arm_l", "rotation", t_al, wave_rot(t_al, 0.45, lambda p, u: (0.8 * math.sin(u * math.pi), 0.0, -0.5))),
        ("arm_r", "rotation", t_al, wave_rot(t_al, 0.45, lambda p, u: (0.8 * math.sin(u * math.pi), 0.0, 0.5))),
        ("tail_1", "rotation", t_al, wave_rot(t_al, 0.45, lambda p, u: (-0.35 * math.sin(u * math.pi), 0.0, 0.0))),
    ])

    t_ch = sample_times(11, 0.50)
    chase = AnimClip("chase", 0.50, [
        ("pelvis", "translation", t_ch, wave_pos(t_ch, 0.50, (0.0, 0.42, 0.04), lambda p, u: (0.0, 0.10 * abs(math.sin(p)), 0.0))),
        ("spine", "rotation", t_ch, wave_rot(t_ch, 0.50, lambda p, u: (0.38, 0.10 * math.sin(p), 0.0))),
        ("arm_l", "rotation", t_ch, wave_rot(t_ch, 0.50, lambda p, u: (0.85 * math.sin(p), 0.0, -0.18))),
        ("arm_r", "rotation", t_ch, wave_rot(t_ch, 0.50, lambda p, u: (-0.85 * math.sin(p), 0.0, 0.18))),
        ("leg_l", "rotation", t_ch, wave_rot(t_ch, 0.50, lambda p, u: (-0.75 * math.sin(p), 0.0, 0.0))),
        ("leg_r", "rotation", t_ch, wave_rot(t_ch, 0.50, lambda p, u: (0.75 * math.sin(p), 0.0, 0.0))),
        ("tail_1", "rotation", t_ch, wave_rot(t_ch, 0.50, lambda p, u: (-0.3, 0.25 * math.sin(p), 0.0))),
    ])

    t_me = sample_times(8, 0.60)
    melee = AnimClip("melee", 0.60, [
        ("spine", "rotation", t_me, wave_rot(t_me, 0.60, lambda p, u: (-0.25 if u < 0.4 else 0.55 * math.sin((u - 0.4) / 0.6 * math.pi), 0.0, 0.0))),
        ("arm_r", "rotation", t_me, wave_rot(t_me, 0.60, lambda p, u: (1.7 if u < 0.45 else -0.8, 0.0, 0.45))),
        ("arm_l", "rotation", t_me, wave_rot(t_me, 0.60, lambda p, u: (0.6 * math.sin(p), 0.0, -0.35))),
    ])

    t_ha = sample_times(9, 0.90)
    halt = AnimClip("halt", 0.90, [
        ("pelvis", "translation", t_ha, wave_pos(t_ha, 0.90, (0.0, 0.44, 0.04), lambda p, u: (0.07 * math.sin(p), 0.04 * abs(math.sin(p * 2)), 0.0))),
        ("arm_l", "rotation", t_ha, wave_rot(t_ha, 0.90, lambda p, u: (0.9 + 0.35 * math.sin(p * 2), 0.0, -0.6))),
        ("arm_r", "rotation", t_ha, wave_rot(t_ha, 0.90, lambda p, u: (0.9 - 0.35 * math.sin(p * 2), 0.0, 0.6))),
        ("head", "rotation", t_ha, wave_rot(t_ha, 0.90, lambda p, u: (-0.18, 0.25 * math.sin(p * 2), 0.0))),
    ])

    t_di = sample_times(9, 1.2)
    distracted = AnimClip("distracted", 1.2, [
        ("pelvis", "translation", t_di, wave_pos(t_di, 1.2, (0.0, 0.34, 0.04), lambda p, u: (0.0, 0.0, 0.0))),
        ("spine", "rotation", t_di, wave_rot(t_di, 1.2, lambda p, u: (0.48, 0.0, 0.0))),
        ("head", "rotation", t_di, wave_rot(t_di, 1.2, lambda p, u: (0.25 + 0.14 * math.sin(p * 3), 0.08 * math.sin(p), 0.0))),
        ("arm_l", "rotation", t_di, wave_rot(t_di, 1.2, lambda p, u: (0.9 + 0.25 * math.sin(p * 3), 0.0, 0.15))),
        ("arm_r", "rotation", t_di, wave_rot(t_di, 1.2, lambda p, u: (0.9 - 0.25 * math.sin(p * 3), 0.0, -0.15))),
    ])

    t_st = sample_times(9, 1.4)
    stunned = AnimClip("stunned", 1.4, [
        ("pelvis", "translation", t_st, wave_pos(t_st, 1.4, (0.0, 0.36, 0.04), lambda p, u: (0.02 * math.sin(p), 0.0, 0.0))),
        ("spine", "rotation", t_st, wave_rot(t_st, 1.4, lambda p, u: (0.12 * math.sin(p), 0.0, 0.14 * math.cos(p)))),
        ("head", "rotation", t_st, wave_rot(t_st, 1.4, lambda p, u: (0.18 * math.cos(p), 0.45 * math.sin(p), 0.26 * math.sin(p)))),
        ("tail_1", "rotation", t_st, wave_rot(t_st, 1.4, lambda p, u: (0.4, 0.0, 0.0))),
    ])

    t_lo = sample_times(8, 0.80)
    lob = AnimClip("lob", 0.80, [
        ("spine", "rotation", t_lo, wave_rot(t_lo, 0.80, lambda p, u: (-0.30 + 0.72 * u if u < 0.65 else 0.42 * (1.0 - (u - 0.65) / 0.35), 0.0, 0.0))),
        ("arm_r", "rotation", t_lo, wave_rot(t_lo, 0.80, lambda p, u: (2.35 * (1.0 - u) - 0.5 * u, 0.0, 0.22))),
        ("arm_l", "rotation", t_lo, wave_rot(t_lo, 0.80, lambda p, u: (-0.25, 0.0, -0.35))),
    ])

    # Default wild macaque (olive-brown)
    alb, orm, nrm = make_monkey_textures(
        (0.28, 0.22, 0.14), (0.48, 0.38, 0.24),
        (0.76, 0.62, 0.50), (0.86, 0.73, 0.60),
        (0.36, 0.27, 0.17), (0.56, 0.45, 0.29),
        seed=51,
    )
    # Save texture variants for Bounty & Boss Helper clones (share 1 geometry!)
    TEX_DIR.mkdir(parents=True, exist_ok=True)
    bounty_alb, _, _ = make_monkey_textures(
        (0.46, 0.29, 0.12), (0.72, 0.48, 0.19),
        (0.84, 0.66, 0.50), (0.92, 0.76, 0.60),
        (0.68, 0.16, 0.12), (0.92, 0.66, 0.16),
        seed=63,
    )
    helper_alb, _, _ = make_monkey_textures(
        (0.16, 0.12, 0.12), (0.31, 0.19, 0.18),
        (0.62, 0.45, 0.40), (0.74, 0.55, 0.49),
        (0.48, 0.10, 0.10), (0.64, 0.16, 0.14),
        seed=77,
    )
    (TEX_DIR / "monkey_bounty_albedo.png").write_bytes(bounty_alb)
    (TEX_DIR / "monkey_helper_albedo.png").write_bytes(helper_alb)

    b = GlbBuilder("monkey")
    b.add_material(PbrMaterial("monkey_mat", base_color_png=alb, orm_png=orm, normal_png=nrm))
    b.add_skinned_model("monkey", [body], joints, [idle, alert, chase, melee, halt, distracted, stunned, lob])
    return b.write(OUT_DIR / "monkey.glb")


# ---------------------------------------------------------------------------
# Boss Giant Evil Monkey (3.60 m tall, glowing amber eyes, jaw, scarred chest)
# ---------------------------------------------------------------------------

def make_boss_textures() -> tuple[bytes, bytes, bytes, bytes]:
    W, H = 1024, 1024
    albedo = np.zeros((H, W, 3), dtype=np.float32)
    rough = np.full((H, W), 0.88, dtype=np.float32)
    metal = np.zeros((H, W), dtype=np.float32)
    ao = np.ones((H, W), dtype=np.float32)
    height = np.full((H, W), 0.5, dtype=np.float32)
    emissive = np.zeros((H, W, 3), dtype=np.float32)

    fur = directional_fur_noise(512, 512, seed=99, streak_y=16.0, streak_x=1.8)
    skin = fbm_noise(512, 512, seed=105, octaves=[(16.0, 0.55), (5.0, 0.3), (1.8, 0.15)])

    # 2x2 tiles of 512x512:
    # (0,0) Dark charcoal-umber boss fur
    albedo[0:512, 0:512] = np.array([0.11, 0.085, 0.075]) + np.array([0.16, 0.115, 0.085]) * fur[..., None]
    height[0:512, 0:512] = 0.5 + (fur - 0.5) * 0.65
    rough[0:512, 0:512] = np.clip(0.90 + (fur - 0.5) * 0.08, 0.2, 0.98)

    # (1,0) Battle-scarred muscular chest/face skin
    albedo[0:512, 512:1024] = np.array([0.36, 0.26, 0.22]) + np.array([0.20, 0.14, 0.12]) * skin[..., None]
    rough[0:512, 512:1024] = 0.62
    height[0:512, 512:1024] = 0.5 + (skin - 0.5) * 0.25
    # Paint dramatic pale scar slashes on chest tile
    scar_img = Image.fromarray(np.clip(albedo[0:512, 512:1024] * 255, 0, 255).astype(np.uint8))
    sd = ImageDraw.Draw(scar_img)
    for k in range(3):
        sd.line([(120 + k * 55, 110), (260 + k * 50, 390)], fill=(195, 138, 128), width=9)
    albedo[0:512, 512:1024] = np.asarray(scar_img, dtype=np.float32) / 255.0

    # (0,1) Crimson-amber tyrant wraps & collar markings
    albedo[512:1024, 0:512] = np.array([0.52, 0.09, 0.07]) + np.array([0.26, 0.12, 0.05]) * skin[..., None]
    # Gold chevron stripe
    albedo[700:755, 0:512] = np.array([0.92, 0.62, 0.12])
    rough[512:1024, 0:512] = 0.72
    height[512:1024, 0:512] = 0.5 + (skin - 0.5) * 0.30

    # (1,1) Glowing amber-red eye tile + fangs (split top/bottom!)
    # Top half (y 512..768): glowing amber eyes!
    albedo[512:768, 512:1024] = np.array([1.0, 0.62, 0.08])
    emissive[512:768, 512:1024] = np.array([1.0, 0.55, 0.05])
    rough[512:768, 512:1024] = 0.15
    # Bottom half (y 768..1024): ivory fangs
    albedo[768:1024, 512:1024] = np.array([0.92, 0.88, 0.76])
    rough[768:1024, 512:1024] = 0.32

    return (
        rgb_to_png(albedo),
        rgb_to_png(np.stack([ao, rough, metal], axis=-1)),
        height_to_normal_png(height, strength=3.0),
        rgb_to_png(emissive),
    )


def build_boss_monkey() -> dict:
    # Hulking Giant Evil Monkey: 3.60 m tall, capsule r=1.4 m, facing -Z
    joints = [
        JointDef("root", -1, (0.0, 0.0, 0.0)),           # 0
        JointDef("pelvis", 0, (0.0, 1.32, 0.12)),        # 1
        JointDef("spine", 1, (0.0, 0.52, -0.05)),        # 2
        JointDef("chest", 2, (0.0, 0.58, -0.10)),        # 3
        JointDef("neck", 3, (0.0, 0.44, -0.16)),         # 4
        JointDef("head", 4, (0.0, 0.32, -0.18)),         # 5
        JointDef("jaw", 5, (0.0, -0.16, -0.14)),         # 6
        JointDef("shoulder_l", 3, (-0.78, 0.28, -0.08)), # 7
        JointDef("arm_l", 7, (-0.18, -0.22, 0.0)),       # 8
        JointDef("forearm_l", 8, (-0.12, -0.68, -0.05)), # 9
        JointDef("shoulder_r", 3, (0.78, 0.28, -0.08)),  # 10
        JointDef("arm_r", 10, (0.18, -0.22, 0.0)),       # 11
        JointDef("forearm_r", 11, (0.12, -0.68, -0.05)), # 12
        JointDef("thigh_l", 1, (-0.42, -0.10, 0.0)),     # 13
        JointDef("shin_l", 13, (0.0, -0.62, 0.0)),       # 14
        JointDef("thigh_r", 1, (0.42, -0.10, 0.0)),      # 15
        JointDef("shin_r", 15, (0.0, -0.62, 0.0)),       # 16
    ]

    FUR = (0.02, 0.02, 0.48, 0.48)
    SKIN = (0.52, 0.02, 0.98, 0.48)
    WRAP = (0.02, 0.52, 0.48, 0.98)
    EYE = (0.54, 0.54, 0.96, 0.72)
    FANG = (0.54, 0.78, 0.96, 0.96)

    parts: list[MeshData] = []
    # Pelvis & massive barrel chest
    parts.append(make_ellipsoid(0.62, 0.48, 0.54, rings=8, sectors=12, center=(0.0, 1.32, 0.12)).remap_uv(*FUR).set_joint(1))
    belly = make_ellipsoid(0.68, 0.66, 0.56, rings=9, sectors=12, center=(0.0, 1.98, 0.02)).remap_uv(*FUR).paint_joint_gradient_y(1.45, 2.35, 2, 3)
    parts.append(belly)
    # Huge pectoral/upper torso
    parts.append(make_ellipsoid(0.84, 0.56, 0.60, rings=9, sectors=14, center=(0.0, 2.48, -0.06)).remap_uv(*FUR).set_joint(3))
    # Scarred bare chest plates
    parts.append(make_ellipsoid(0.60, 0.44, 0.25, rings=7, sectors=10, center=(0.0, 2.38, -0.44)).remap_uv(*SKIN).set_joint(3))
    # Silverback dorsal hump
    parts.append(make_ellipsoid(0.58, 0.38, 0.44, rings=7, sectors=10, center=(0.0, 2.86, 0.18)).remap_uv(*FUR).set_joint(3))
    # Tyrant court-champ crimson-gold sash/collar draping cleanly in front of chest
    sash = make_tube([(-0.62, 2.86, 0.10), (-0.72, 2.52, -0.48), (0.0, 2.02, -0.74), (0.68, 2.48, -0.48), (0.58, 2.86, 0.10)], [0.095] * 5, sectors=8)
    sash.remap_uv(*WRAP).set_joint(3)
    parts.append(sash)

    # Head with broad silverback brow/crown crest (menacing, not pointy!)
    def boss_head_deform(p, uv, n):
        if p[1] > 0.18:
            crest = max(0.0, 1.0 - (p[0] / 0.34) ** 2)
            p[1] += 0.08 * crest
        return p
    parts.append(make_ellipsoid(0.45, 0.42, 0.44, rings=9, sectors=12, center=(0.0, 3.08, -0.34), deform=boss_head_deform).remap_uv(*FUR).set_joint(5))
    # Fierce overhanging brow ridge
    parts.append(make_rounded_box(0.64, 0.14, 0.28, radius=0.05, segments=2, center=(0.0, 3.24, -0.66)).remap_uv(*FUR).set_joint(5))
    # Dark face mask
    parts.append(make_ellipsoid(0.32, 0.26, 0.18, rings=6, sectors=10, center=(0.0, 3.04, -0.64)).remap_uv(*SKIN).set_joint(5))
    # Glowing amber eyes!
    for sx in (-0.15, 0.15):
        parts.append(make_ellipsoid(0.072, 0.054, 0.042, rings=5, sectors=8, center=(sx, 3.14, -0.75)).remap_uv(*EYE).set_joint(5))
    # Wide flat ape nose
    parts.append(make_ellipsoid(0.11, 0.072, 0.068, rings=5, sectors=8, center=(0.0, 2.98, -0.78)).remap_uv(*FUR).set_joint(5))
    # Ears
    for sx in (-0.43, 0.43):
        parts.append(make_ellipsoid(0.075, 0.12, 0.07, rings=4, sectors=6, center=(sx, 3.10, -0.28)).remap_uv(*SKIN).set_joint(5))

    # Articulated roaring jaw + sharp ivory canine fangs!
    parts.append(make_rounded_box(0.42, 0.22, 0.36, radius=0.07, segments=2, center=(0.0, 2.82, -0.62)).remap_uv(*SKIN).set_joint(6))
    for sx in (-0.13, 0.13):
        fang_lo = make_lathe([(0.04, 0.0), (0.025, 0.08), (0.004, 0.14)], sectors=6, cap_bottom=True).translate(sx, 2.90, -0.76)
        fang_lo.remap_uv(*FANG).set_joint(6)
        parts.append(fang_lo)
        fang_hi = make_lathe([(0.004, 0.0), (0.026, 0.06), (0.042, 0.14)], sectors=6, cap_top=True).translate(sx, 2.86, -0.78)
        fang_hi.remap_uv(*FANG).set_joint(5)
        parts.append(fang_hi)

    # Massive muscular arms, crimson wrist wraps & heavy fists
    for side, j_sh, j_ar, j_fa in ((-1, 7, 8, 9), (1, 10, 11, 12)):
        sx = side * 0.84
        # Deltoid boulder
        parts.append(make_ellipsoid(0.36, 0.34, 0.34, rings=7, sectors=10, center=(sx, 2.68, -0.06)).remap_uv(*FUR).set_joint(j_sh))
        # Upper arm
        parts.append(make_cylinder_between((sx + side * 0.10, 2.52, -0.06), (sx + side * 0.28, 1.78, -0.10), 0.26, 0.22, sectors=10).remap_uv(*FUR).set_joint(j_ar))
        # Forearm (extra chunky!)
        parts.append(make_cylinder_between((sx + side * 0.28, 1.78, -0.10), (sx + side * 0.30, 0.92, -0.24), 0.25, 0.28, sectors=10).remap_uv(*FUR).set_joint(j_fa))
        # Crimson-gold wrist wrap
        parts.append(make_cylinder_between((sx + side * 0.30, 1.12, -0.20), (sx + side * 0.30, 0.90, -0.24), 0.295, 0.295, sectors=10).remap_uv(*WRAP).set_joint(j_fa))
        # Massive clenched fist
        parts.append(make_rounded_box(0.46, 0.44, 0.48, radius=0.14, segments=2, center=(sx + side * 0.30, 0.72, -0.28)).remap_uv(*SKIN).set_joint(j_fa))

    # Thick grounded legs & plantigrade feet
    for side, j_th, j_sh in ((-1, 13, 14), (1, 15, 16)):
        lx = side * 0.44
        parts.append(make_cylinder_between((lx, 1.24, 0.10), (lx + side * 0.06, 0.68, 0.06), 0.28, 0.22, sectors=10).remap_uv(*FUR).set_joint(j_th))
        parts.append(make_cylinder_between((lx + side * 0.06, 0.68, 0.06), (lx + side * 0.04, 0.18, 0.08), 0.22, 0.18, sectors=10).remap_uv(*FUR).set_joint(j_sh))
        parts.append(make_rounded_box(0.36, 0.20, 0.62, radius=0.07, segments=2, center=(lx + side * 0.04, 0.10, -0.10)).remap_uv(*SKIN).set_joint(j_sh))

    body = merge_meshes(parts, material="boss_mat")
    # Calibrate exact PRD §9.1 boss capsule height = 3.60 m
    b_scale = 3.60 / max(float(body.positions[:, 1].max() - body.positions[:, 1].min()), 1e-5)
    by_min = float(body.positions[:, 1].min())
    body.positions[:, 1] = (body.positions[:, 1] - by_min) * b_scale
    body.positions[:, 0] *= b_scale
    body.positions[:, 2] *= b_scale
    joints = [JointDef(j.name, j.parent, (j.rest_pos[0] * b_scale, (j.rest_pos[1] - (by_min if j.parent == -1 else 0.0)) * b_scale, j.rest_pos[2] * b_scale), j.rest_rot) for j in joints]

    # 7 Boss animations
    t_id = sample_times(9, 2.2)
    idle = AnimClip("idle", 2.2, [
        ("pelvis", "translation", t_id, wave_pos(t_id, 2.2, (0.0, 1.32, 0.12), lambda p, u: (0.0, 0.05 * math.sin(p), 0.0))),
        ("chest", "rotation", t_id, wave_rot(t_id, 2.2, lambda p, u: (0.08 * math.sin(p), 0.0, 0.0))),
        ("jaw", "rotation", t_id, wave_rot(t_id, 2.2, lambda p, u: (0.08 * max(0.0, math.sin(p)), 0.0, 0.0))),
        ("arm_l", "rotation", t_id, wave_rot(t_id, 2.2, lambda p, u: (0.08 * math.sin(p), 0.0, -0.12))),
        ("arm_r", "rotation", t_id, wave_rot(t_id, 2.2, lambda p, u: (0.08 * math.sin(p), 0.0, 0.12))),
    ])

    t_ls = sample_times(11, 1.4)
    leap_slam = AnimClip("leap_slam", 1.4, [
        ("pelvis", "translation", t_ls, wave_pos(t_ls, 1.4, (0.0, 1.32, 0.12), lambda p, u: (0.0, 0.95 * math.sin(min(u / 0.72, 1.0) * math.pi) if u < 0.72 else -0.26 * math.sin((u - 0.72) / 0.28 * math.pi), 0.0))),
        ("spine", "rotation", t_ls, wave_rot(t_ls, 1.4, lambda p, u: (-0.35 if u < 0.45 else 0.70, 0.0, 0.0))),
        ("arm_l", "rotation", t_ls, wave_rot(t_ls, 1.4, lambda p, u: (2.2 if u < 0.55 else -0.55, 0.0, -0.35))),
        ("arm_r", "rotation", t_ls, wave_rot(t_ls, 1.4, lambda p, u: (2.2 if u < 0.55 else -0.55, 0.0, 0.35))),
        ("jaw", "rotation", t_ls, wave_rot(t_ls, 1.4, lambda p, u: (0.42 * math.sin(u * math.pi), 0.0, 0.0))),
    ])

    t_cb = sample_times(13, 1.2)
    chest_beat = AnimClip("chest_beat", 1.2, [
        ("chest", "rotation", t_cb, wave_rot(t_cb, 1.2, lambda p, u: (-0.18, 0.08 * math.sin(p * 3), 0.0))),
        ("jaw", "rotation", t_cb, wave_rot(t_cb, 1.2, lambda p, u: (0.46, 0.0, 0.0))),
        ("arm_l", "rotation", t_cb, wave_rot(t_cb, 1.2, lambda p, u: (1.15, 0.45 + 0.3 * math.sin(p * 3), -0.45))),
        ("forearm_l", "rotation", t_cb, wave_rot(t_cb, 1.2, lambda p, u: (1.25 + 0.35 * math.sin(p * 3), 0.0, 0.0))),
        ("arm_r", "rotation", t_cb, wave_rot(t_cb, 1.2, lambda p, u: (1.15, -0.45 - 0.3 * math.sin(p * 3 + math.pi), 0.45))),
        ("forearm_r", "rotation", t_cb, wave_rot(t_cb, 1.2, lambda p, u: (1.25 - 0.35 * math.sin(p * 3), 0.0, 0.0))),
    ])

    t_da = sample_times(9, 0.75)
    dash = AnimClip("dash", 0.75, [
        ("pelvis", "translation", t_da, wave_pos(t_da, 0.75, (0.0, 1.12, 0.12), lambda p, u: (0.0, 0.14 * abs(math.sin(p)), 0.0))),
        ("spine", "rotation", t_da, wave_rot(t_da, 0.75, lambda p, u: (0.55, 0.14 * math.sin(p), 0.0))),
        ("arm_l", "rotation", t_da, wave_rot(t_da, 0.75, lambda p, u: (0.95 * math.sin(p) + 0.25, 0.0, -0.25))),
        ("arm_r", "rotation", t_da, wave_rot(t_da, 0.75, lambda p, u: (-0.95 * math.sin(p) + 0.25, 0.0, 0.25))),
        ("thigh_l", "rotation", t_da, wave_rot(t_da, 0.75, lambda p, u: (-0.75 * math.sin(p), 0.0, 0.0))),
        ("thigh_r", "rotation", t_da, wave_rot(t_da, 0.75, lambda p, u: (0.75 * math.sin(p), 0.0, 0.0))),
    ])

    t_pa = sample_times(9, 1.6)
    pant = AnimClip("pant_vulnerable", 1.6, [
        ("pelvis", "translation", t_pa, wave_pos(t_pa, 1.6, (0.0, 1.10, 0.12), lambda p, u: (0.0, -0.06 * math.sin(p * 2), 0.0))),
        ("spine", "rotation", t_pa, wave_rot(t_pa, 1.6, lambda p, u: (0.52 + 0.12 * math.sin(p * 2), 0.0, 0.0))),
        ("head", "rotation", t_pa, wave_rot(t_pa, 1.6, lambda p, u: (0.28, 0.0, 0.0))),
        ("jaw", "rotation", t_pa, wave_rot(t_pa, 1.6, lambda p, u: (0.24 + 0.10 * math.sin(p * 2), 0.0, 0.0))),
        ("arm_l", "rotation", t_pa, wave_rot(t_pa, 1.6, lambda p, u: (0.25, 0.0, -0.18))),
        ("arm_r", "rotation", t_pa, wave_rot(t_pa, 1.6, lambda p, u: (0.25, 0.0, 0.18))),
    ])

    t_sn = sample_times(9, 1.5)
    stunned = AnimClip("stunned", 1.5, [
        ("spine", "rotation", t_sn, wave_rot(t_sn, 1.5, lambda p, u: (-0.18, 0.15 * math.sin(p), 0.18 * math.cos(p)))),
        ("head", "rotation", t_sn, wave_rot(t_sn, 1.5, lambda p, u: (0.24 * math.sin(p), 0.35 * math.cos(p), 0.22 * math.sin(p)))),
        ("arm_l", "rotation", t_sn, wave_rot(t_sn, 1.5, lambda p, u: (0.3, 0.0, -0.55))),
        ("arm_r", "rotation", t_sn, wave_rot(t_sn, 1.5, lambda p, u: (0.3, 0.0, 0.55))),
    ])

    t_df = sample_times(9, 2.0)
    defeat = AnimClip("defeat", 2.0, [
        ("pelvis", "translation", t_df, wave_pos(t_df, 2.0, (0.0, 1.32, 0.12), lambda p, u: (0.0, -0.92 * min(u * 1.4, 1.0), 0.0))),
        ("spine", "rotation", t_df, wave_rot(t_df, 2.0, lambda p, u: (1.28 * min(u * 1.4, 1.0), 0.0, 0.22 * u))),
        ("jaw", "rotation", t_df, wave_rot(t_df, 2.0, lambda p, u: (0.35 * (1.0 - u), 0.0, 0.0))),
        ("arm_l", "rotation", t_df, wave_rot(t_df, 2.0, lambda p, u: (0.5 * u, 0.0, -0.9 * u))),
        ("arm_r", "rotation", t_df, wave_rot(t_df, 2.0, lambda p, u: (0.5 * u, 0.0, 0.9 * u))),
    ])

    def scale_boss_pos(clip: AnimClip, s: float) -> AnimClip:
        return AnimClip(clip.name, clip.duration, [
            (jn, path, ts, [[v[0] * s, v[1] * s, v[2] * s] for v in vals] if path == "translation" else vals)
            for jn, path, ts, vals in clip.channels
        ])
    idle, leap_slam, chest_beat, dash, pant, stunned, defeat = [scale_boss_pos(c, b_scale) for c in (idle, leap_slam, chest_beat, dash, pant, stunned, defeat)]
    alb, orm, nrm, emi = make_boss_textures()
    b = GlbBuilder("boss_monkey")
    b.add_material(PbrMaterial(
        "boss_mat",
        base_color_png=alb,
        orm_png=orm,
        normal_png=nrm,
        emissive_png=emi,
        emissive_factor=(1.8, 1.2, 0.4),
    ))
    b.add_skinned_model("boss_monkey", [body], joints, [idle, leap_slam, chest_beat, dash, pant, stunned, defeat])
    return b.write(OUT_DIR / "boss_monkey.glb")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    TEX_DIR.mkdir(parents=True, exist_ok=True)
    stats = [
        build_player(),
        build_monkey(),
        build_boss_monkey(),
    ]
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
