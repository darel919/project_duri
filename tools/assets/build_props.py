"""Generate all 15 small gameplay prop, pickup, upgrade, projectile, and arena prop GLBs
for Komplek D (project_duri) under public/assets/block1/props/.

Every prop is centered cleanly on X/Z, grounded at y = 0.0 (or centered for projectiles/pickups),
Y-up, 1 unit = 1 meter, with embedded procedural PBR textures (albedo + ORM + normal + emissive).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parent))
from gltf_builder import (
    GlbBuilder,
    MeshData,
    PbrMaterial,
    fbm_noise,
    height_to_normal_png,
    make_box,
    make_cylinder_between,
    make_disc,
    make_ellipsoid,
    make_extruded_polygon,
    make_lathe,
    make_orm_png,
    make_rounded_box,
    make_tube,
    merge_meshes,
    rgb_to_png,
    wood_grain_noise,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
PROPS_DIR = REPO_ROOT / "public" / "assets" / "block1" / "props"


# ---------------------------------------------------------------------------
# Small texture helpers
# ---------------------------------------------------------------------------

def solid_pbr(
    color_a: tuple[float, float, float],
    color_b: tuple[float, float, float],
    size: int = 256,
    roughness: float = 0.55,
    metalness: float = 0.0,
    seed: int = 1,
    normal_strength: float = 1.6,
) -> tuple[bytes, bytes, bytes]:
    n = fbm_noise(size, size, seed=seed, octaves=[(14.0, 0.55), (5.0, 0.30), (1.8, 0.15)])
    ca = np.array(color_a, dtype=np.float32)
    cb = np.array(color_b, dtype=np.float32)
    alb = ca + (cb - ca) * n[..., None]
    r = np.clip(roughness + (n - 0.5) * 0.12, 0.06, 0.98)
    m = np.full((size, size), metalness, dtype=np.float32)
    ao = np.ones((size, size), dtype=np.float32)
    return rgb_to_png(alb), rgb_to_png(np.stack([ao, r, m], axis=-1)), height_to_normal_png(n, normal_strength)


def make_coin_tex() -> tuple[bytes, bytes, bytes, bytes]:
    """256x256 radial embossed coin texture with stylized star/D emblem."""
    S = 256
    img = Image.new("RGB", (S, S), (235, 178, 42))
    draw = ImageDraw.Draw(img)
    # Subtle radial sheen & raised rim
    draw.ellipse((6, 6, S - 6, S - 6), outline=(255, 218, 98), width=14)
    draw.ellipse((24, 24, S - 24, S - 24), outline=(170, 114, 18), width=6)
    draw.ellipse((32, 32, S - 32, S - 32), fill=(228, 168, 34), outline=(255, 212, 92), width=4)
    # Crisp 5-point star emblem in center
    pts = []
    cx, cy = S * 0.5, S * 0.5
    for i in range(10):
        ang = -math.pi * 0.5 + i * math.pi / 5.0
        r = 62 if i % 2 == 0 else 28
        pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    draw.polygon(pts, fill=(255, 224, 108), outline=(165, 105, 12))
    alb_arr = np.asarray(img, dtype=np.float32) / 255.0

    # Emboss height from rim + star
    h_img = Image.new("L", (S, S), 115)
    hd = ImageDraw.Draw(h_img)
    hd.ellipse((6, 6, S - 6, S - 6), outline=235, width=16)
    hd.ellipse((26, 26, S - 26, S - 26), outline=75, width=6)
    hd.polygon(pts, fill=230, outline=95)
    h_arr = np.asarray(h_img, dtype=np.float32) / 255.0
    n_micro = fbm_noise(S, S, seed=42, octaves=[(6.0, 0.5), (2.0, 0.5)])
    h_arr = np.clip(h_arr * 0.88 + n_micro * 0.12, 0.0, 1.0)

    orm = make_orm_png(1.0, 0.24, 0.92, (S, S))
    emi = rgb_to_png(alb_arr * 0.25)
    return rgb_to_png(alb_arr), orm, height_to_normal_png(h_arr, 3.0), emi


def make_crate_tex() -> tuple[bytes, bytes, bytes]:
    S = 256
    grain = wood_grain_noise(S, S, seed=19, rings=11.0)
    ca = np.array([0.42, 0.27, 0.14], dtype=np.float32)
    cb = np.array([0.62, 0.43, 0.23], dtype=np.float32)
    alb = ca + (cb - ca) * grain[..., None]
    # Plank seams
    for y in (64, 128, 192):
        alb[y - 2:y + 2, :] *= 0.42
    # Painted amber camp supply stripe
    alb[108:148, :] = alb[108:148, :] * 0.35 + np.array([0.92, 0.62, 0.12]) * 0.65
    # Height map with grooves
    h = grain * 0.6 + 0.2
    for y in (64, 128, 192):
        h[y - 2:y + 2, :] = 0.05
    orm = make_orm_png(0.95, 0.78, 0.0, (S, S))
    return rgb_to_png(alb), orm, height_to_normal_png(h, 2.8)


def make_skate_deck_tex() -> tuple[bytes, bytes, bytes]:
    S = 256
    grain = wood_grain_noise(S, S, seed=37, rings=8.0)
    alb = np.array([0.58, 0.42, 0.24]) + np.array([0.18, 0.13, 0.07]) * grain[..., None]
    # Bold teal + amber diagonal racing stripes (mirrors shop icon!)
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32) / S
    diag = xx * 0.6 + yy
    stripe1 = (diag > 0.68) & (diag < 0.84)
    stripe2 = (diag >= 0.84) & (diag < 0.94)
    stripe3 = (diag >= 0.94) & (diag < 1.00)
    alb[stripe1] = [0.08, 0.72, 0.65]   # teal
    alb[stripe2] = [0.96, 0.62, 0.08]   # amber
    alb[stripe3] = [0.09, 0.14, 0.13]   # charcoal pin
    orm = make_orm_png(1.0, 0.44, 0.04, (S, S))
    return rgb_to_png(alb), orm, height_to_normal_png(grain, 1.4)


def make_mango_tex() -> tuple[bytes, bytes, bytes]:
    S = 256
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32) / S
    n = fbm_noise(S, S, seed=88, octaves=[(12.0, 0.6), (4.0, 0.4)])
    # Blend lush golden bottom -> warm tropical orange-red cheek -> fresh green stem crown
    c_bot = np.array([0.96, 0.76, 0.11])
    c_mid = np.array([0.96, 0.46, 0.08])
    c_top = np.array([0.34, 0.66, 0.16])
    t_top = np.clip((0.28 - yy) / 0.28, 0.0, 1.0)
    t_blush = np.clip(np.sin(xx * math.tau) * 0.5 + 0.5, 0.0, 1.0) * np.clip(1.0 - yy * 1.1, 0.0, 1.0)
    alb = c_bot * (1.0 - t_blush[..., None]) + c_mid * t_blush[..., None]
    alb = alb * (1.0 - t_top[..., None]) + c_top * t_top[..., None]
    alb = np.clip(alb + (n[..., None] - 0.5) * 0.10, 0.0, 1.0)
    orm = make_orm_png(1.0, 0.36, 0.0, (S, S))
    return rgb_to_png(alb), orm, height_to_normal_png(n, 1.1)


def make_coconut_tex(green: bool = False) -> tuple[bytes, bytes, bytes]:
    S = 256
    n = fbm_noise(S, S, seed=73 if not green else 74, octaves=[(16.0, 0.5), (5.0, 0.3), (1.8, 0.2)])
    fibers = np.sin(np.mgrid[0:S, 0:S][1].astype(np.float32) * 0.45 + n * 4.5) * 0.5 + 0.5
    if green:
        ca, cb = np.array([0.22, 0.40, 0.12]), np.array([0.38, 0.58, 0.20])
    else:
        ca, cb = np.array([0.25, 0.15, 0.08]), np.array([0.48, 0.31, 0.17])
    alb = ca + (cb - ca) * (n * 0.65 + fibers * 0.35)[..., None]
    orm = make_orm_png(0.95, 0.90, 0.0, (S, S))
    return rgb_to_png(alb), orm, height_to_normal_png(fibers * 0.6 + n * 0.4, 3.2)


def make_energy_can_tex() -> tuple[bytes, bytes, bytes]:
    S = 256
    img = Image.new("RGB", (S, S), (28, 128, 72))
    draw = ImageDraw.Draw(img)
    # Warm mango gradient band in middle
    for y in range(60, 196):
        t = (y - 60) / 136.0
        r = int(26 + (244 - 26) * math.sin(t * math.pi))
        g = int(128 + (168 - 128) * math.sin(t * math.pi))
        b = int(68 * (1.0 - 0.7 * math.sin(t * math.pi)))
        draw.line([(0, y), (S, y)], fill=(r, g, b))
    # Subtle golden lightning bolt emblem (zero text!)
    bolt = [(138, 68), (96, 132), (126, 132), (112, 188), (160, 120), (128, 120)]
    draw.polygon(bolt, fill=(255, 232, 92), outline=(145, 92, 10))
    # Metallic top/bottom stripes
    draw.rectangle((0, 0, S, 18), fill=(210, 214, 216))
    draw.rectangle((0, S - 18, S, S), fill=(195, 200, 204))
    alb = np.asarray(img, dtype=np.float32) / 255.0
    # Slight condensation bump
    n = fbm_noise(S, S, seed=133, octaves=[(5.0, 0.6), (1.8, 0.4)])
    orm = make_orm_png(1.0, 0.26, 0.78, (S, S))
    return rgb_to_png(alb), orm, height_to_normal_png(n, 1.4)


def make_bandana_tex() -> tuple[bytes, bytes, bytes]:
    S = 256
    img = Image.new("RGB", (S, S), (196, 28, 28))
    draw = ImageDraw.Draw(img)
    # Border stripe in gold & cream
    draw.rectangle((0, 12, S, 24), fill=(246, 194, 48))
    draw.rectangle((0, S - 24, S, S - 12), fill=(246, 194, 48))
    # Repeating geometric diamond batik motif (Indonesian nod!)
    for y in range(44, S - 40, 48):
        for x in range(24, S, 48):
            draw.polygon([(x, y - 14), (x + 14, y), (x, y + 14), (x - 14, y)], fill=(248, 204, 62), outline=(255, 244, 214))
            draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill=(168, 22, 22))
    alb = np.asarray(img, dtype=np.float32) / 255.0
    n = fbm_noise(S, S, seed=151, octaves=[(4.0, 0.6), (1.5, 0.4)])
    orm = make_orm_png(1.0, 0.88, 0.0, (S, S))
    return rgb_to_png(alb), orm, height_to_normal_png(n, 1.6)


# ---------------------------------------------------------------------------
# 15 Prop Builders
# ---------------------------------------------------------------------------

def build_snack_coin() -> dict:
    b = GlbBuilder("snack_coin")
    alb, orm, nrm, emi = make_coin_tex()
    b.add_material(PbrMaterial("gold_coin", base_color_png=alb, orm_png=orm, normal_png=nrm, emissive_png=emi, emissive_factor=(0.45, 0.34, 0.08)))
    # Thick beveled coin standing upright in XY plane so it spins cleanly around Y!
    prof = [
        (0.001, -0.048), (0.21, -0.048), (0.24, -0.036), (0.248, 0.0),
        (0.24, 0.036), (0.21, 0.048), (0.001, 0.048),
    ]
    coin = make_lathe(prof, sectors=24, cap_bottom=False, cap_top=False, material="gold_coin")
    coin.rotate_euler(rx=math.pi * 0.5).translate(0.0, 0.46, 0.0)
    # Remap planar XY UVs to display star emblem cleanly on both faces
    u = (coin.positions[:, 0] / 0.50) + 0.5
    v = ((coin.positions[:, 1] - 0.46) / 0.50) + 0.5
    coin.uvs = np.stack([np.clip(u, 0.0, 1.0), np.clip(1.0 - v, 0.0, 1.0)], axis=-1).astype(np.float32)
    b.add_static_mesh("snack_coin", [coin])
    return b.write(PROPS_DIR / "snack_coin.glb")


def build_supply_crate() -> dict:
    b = GlbBuilder("supply_crate")
    w_alb, w_orm, w_nrm = make_crate_tex()
    m_alb, m_orm, m_nrm = solid_pbr((0.18, 0.21, 0.20), (0.28, 0.32, 0.30), roughness=0.38, metalness=0.72, seed=2)
    s_alb, s_orm, s_nrm = solid_pbr((0.86, 0.56, 0.10), (0.98, 0.68, 0.18), roughness=0.52, metalness=0.05, seed=3)
    b.add_material(PbrMaterial("crate_wood", base_color_png=w_alb, orm_png=w_orm, normal_png=w_nrm))
    b.add_material(PbrMaterial("crate_metal", base_color_png=m_alb, orm_png=m_orm, normal_png=m_nrm))
    b.add_material(PbrMaterial("crate_strap", base_color_png=s_alb, orm_png=s_orm, normal_png=s_nrm))
    parts = [
        make_rounded_box(0.66, 0.48, 0.48, radius=0.02, segments=1, center=(0.0, 0.24, 0.0), material="crate_wood"),
        # Recessed-feel lid overhang
        make_rounded_box(0.70, 0.08, 0.52, radius=0.015, segments=1, center=(0.0, 0.46, 0.0), material="crate_wood"),
    ]
    # Straps
    for sx in (-0.21, 0.21):
        parts.append(make_box(0.055, 0.515, 0.535, center=(sx, 0.255, 0.0), material="crate_strap"))
    # Corner metal bumpers
    for sx in (-0.33, 0.33):
        for sz in (-0.24, 0.24):
            parts.append(make_box(0.05, 0.48, 0.05, center=(sx, 0.24, sz), material="crate_metal"))
    # Front latch
    parts.append(make_box(0.11, 0.08, 0.03, center=(0.0, 0.40, 0.255), material="crate_metal"))
    b.add_static_mesh("supply_crate", parts)
    return b.write(PROPS_DIR / "supply_crate.glb")


def build_stamina_mango() -> dict:
    b = GlbBuilder("stamina_mango")
    m_alb, m_orm, m_nrm = make_mango_tex()
    l_alb, l_orm, l_nrm = solid_pbr((0.14, 0.46, 0.14), (0.28, 0.68, 0.22), roughness=0.45, seed=9)
    st_alb, st_orm, st_nrm = solid_pbr((0.26, 0.18, 0.09), (0.38, 0.26, 0.13), roughness=0.85, seed=10)
    b.add_material(PbrMaterial("mango_skin", base_color_png=m_alb, orm_png=m_orm, normal_png=m_nrm))
    b.add_material(PbrMaterial("mango_leaf", base_color_png=l_alb, orm_png=l_orm, normal_png=l_nrm, double_sided=True))
    b.add_material(PbrMaterial("mango_stem", base_color_png=st_alb, orm_png=st_orm, normal_png=st_nrm))

    def mango_deform(p, uv, n):
        # Classic slightly kidney-curved tropical Harumanis mango
        p[0] += 0.045 * (1.0 - (p[1] / 0.19) ** 2) - 0.025 * p[1]
        if p[1] < -0.05:
            p[0] += 0.022 * abs(p[1] + 0.05) / 0.14
            t = 1.0 - 0.38 * abs(p[1] + 0.05) / 0.14
            p[2] *= t
        return p

    body = make_ellipsoid(0.13, 0.185, 0.11, rings=10, sectors=14, center=(0.0, 0.24, 0.0), deform=mango_deform, material="mango_skin")
    stem = make_tube([(0.0, 0.415, 0.0), (0.012, 0.46, 0.0), (0.032, 0.485, 0.0)], [0.011, 0.009, 0.007], sectors=6, material="mango_stem")
    leaf = make_extruded_polygon(
        [(0.01, 0.0), (0.09, -0.035), (0.19, -0.015), (0.24, 0.0), (0.19, 0.022), (0.09, 0.038)],
        y_min=0.0, y_max=0.008, material="mango_leaf",
    ).rotate_euler(rx=0.18, rz=-0.38).translate(0.015, 0.455, 0.0)
    b.add_static_mesh("stamina_mango", [body, stem, leaf])
    return b.write(PROPS_DIR / "stamina_mango.glb")


def build_court_coconut() -> dict:
    b = GlbBuilder("court_coconut")
    c_alb, c_orm, c_nrm = make_coconut_tex(green=False)
    e_alb, e_orm, e_nrm = solid_pbr((0.08, 0.05, 0.03), (0.14, 0.09, 0.06), roughness=0.82, seed=11)
    b.add_material(PbrMaterial("coconut_husk", base_color_png=c_alb, orm_png=c_orm, normal_png=c_nrm))
    b.add_material(PbrMaterial("coconut_eye", base_color_png=e_alb, orm_png=e_orm, normal_png=e_nrm))

    def coco_deform(p, uv, n):
        # Three gentle longitudinal husk ridges
        ridge = 0.012 * math.cos(uv[0] * math.tau * 3.0)
        return p + n * ridge

    body = make_ellipsoid(0.16, 0.175, 0.16, rings=10, sectors=14, center=(0.0, 0.175, 0.0), deform=coco_deform, material="coconut_husk")
    parts = [body]
    for ang in (0.0, 2.1, 4.2):
        parts.append(make_ellipsoid(0.022, 0.018, 0.018, rings=4, sectors=6, center=(0.042 * math.cos(ang), 0.34, 0.042 * math.sin(ang)), material="coconut_eye"))
    b.add_static_mesh("court_coconut", parts)
    return b.write(PROPS_DIR / "court_coconut.glb")


def build_coin_drop_cluster() -> dict:
    b = GlbBuilder("coin_drop_cluster")
    p_alb, p_orm, p_nrm = solid_pbr((0.52, 0.38, 0.22), (0.68, 0.52, 0.31), roughness=0.88, seed=21)
    c_alb, c_orm, c_nrm, c_emi = make_coin_tex()
    g_alb, g_orm, g_nrm = solid_pbr((0.98, 0.66, 0.10), (1.0, 0.80, 0.24), roughness=0.32, seed=22)
    b.add_material(PbrMaterial("pouch_canvas", base_color_png=p_alb, orm_png=p_orm, normal_png=p_nrm))
    b.add_material(PbrMaterial("drop_coin", base_color_png=c_alb, orm_png=c_orm, normal_png=c_nrm, emissive_png=c_emi, emissive_factor=(0.55, 0.40, 0.10)))
    b.add_material(PbrMaterial("beacon_ring", base_color_png=g_alb, orm_png=g_orm, normal_png=g_nrm, emissive_factor=(0.95, 0.52, 0.08)))

    pouch = make_lathe(
        [(0.001, 0.0), (0.20, 0.01), (0.26, 0.12), (0.23, 0.28), (0.12, 0.38), (0.16, 0.46), (0.09, 0.48), (0.001, 0.42)],
        sectors=14, material="pouch_canvas",
    )
    parts = [pouch]
    # Spilled gold coins around pouch base
    rng = np.random.default_rng(7)
    for i in range(9):
        ang = (i / 9.0) * math.tau + 0.2
        r = 0.24 + float(rng.uniform(0.02, 0.18))
        tilt = float(rng.uniform(-0.25, 0.25))
        c = make_lathe([(0.001, -0.018), (0.085, -0.018), (0.088, 0.0), (0.085, 0.018), (0.001, 0.018)], sectors=12, material="drop_coin")
        c.rotate_euler(rx=tilt, ry=ang, rz=float(rng.uniform(-0.18, 0.18)))
        c.translate(math.cos(ang) * r, 0.028 + (i % 2) * 0.02, math.sin(ang) * r)
        parts.append(c)
    # Glowing amber base beacon ring (visibility cue!)
    ring = make_tube(
        [(0.52 * math.cos(i / 20.0 * math.tau), 0.025, 0.52 * math.sin(i / 20.0 * math.tau)) for i in range(21)],
        [0.024] * 21, sectors=6, cap_start=False, cap_end=False, material="beacon_ring",
    )
    parts.append(ring)
    b.add_static_mesh("coin_drop_cluster", parts)
    return b.write(PROPS_DIR / "coin_drop_cluster.glb")


def build_skateboard() -> dict:
    b = GlbBuilder("skateboard")
    d_alb, d_orm, d_nrm = make_skate_deck_tex()
    g_alb, g_orm, g_nrm = solid_pbr((0.06, 0.065, 0.07), (0.12, 0.13, 0.14), roughness=0.95, seed=31, normal_strength=3.0)
    m_alb, m_orm, m_nrm = solid_pbr((0.68, 0.72, 0.74), (0.86, 0.88, 0.90), roughness=0.28, metalness=0.92, seed=32)
    w_alb, w_orm, w_nrm = solid_pbr((0.92, 0.88, 0.76), (0.98, 0.95, 0.86), roughness=0.42, seed=33)
    b.add_material(PbrMaterial("skate_deck", base_color_png=d_alb, orm_png=d_orm, normal_png=d_nrm))
    b.add_material(PbrMaterial("skate_grip", base_color_png=g_alb, orm_png=g_orm, normal_png=g_nrm))
    b.add_material(PbrMaterial("skate_metal", base_color_png=m_alb, orm_png=m_orm, normal_png=m_nrm))
    b.add_material(PbrMaterial("skate_wheel", base_color_png=w_alb, orm_png=w_orm, normal_png=w_nrm))

    # Rounded stadium deck silhouette (0.82 m long, 0.22 m wide)
    poly = []
    for i in range(16):
        th = (i / 16.0) * math.tau
        px = 0.11 * math.cos(th)
        pz = 0.41 * math.sin(th)
        # Flatten sides slightly
        px = math.copysign(min(abs(px) * 1.15, 0.11), px)
        poly.append((px, pz))

    def curve_kick(m: MeshData) -> MeshData:
        z = m.positions[:, 2]
        kick = np.maximum(np.abs(z) - 0.26, 0.0)
        m.positions[:, 1] += kick * kick * 2.2
        return m.recompute_normals()

    deck = curve_kick(make_extruded_polygon(poly, 0.088, 0.104, material="skate_deck"))
    grip = curve_kick(make_extruded_polygon([(x * 0.96, z * 0.96) for x, z in poly], 0.104, 0.109, material="skate_grip"))
    parts = [deck, grip]
    # Trucks & 4 wheels resting at y = 0.0
    for tz in (-0.23, 0.23):
        parts.append(make_box(0.06, 0.032, 0.06, center=(0.0, 0.072, tz), material="skate_metal"))
        parts.append(make_cylinder_between((-0.115, 0.032, tz), (0.115, 0.032, tz), 0.012, 0.012, sectors=8, material="skate_metal"))
        for wx in (-0.098, 0.098):
            whl = make_lathe([(0.001, -0.022), (0.030, -0.022), (0.033, 0.0), (0.030, 0.022), (0.001, 0.022)], sectors=14, material="skate_wheel")
            whl.rotate_euler(rz=math.pi * 0.5).translate(wx, 0.033, tz)
            parts.append(whl)
    b.add_static_mesh("skateboard", parts)
    return b.write(PROPS_DIR / "skateboard.glb")


def build_banana_decoy() -> dict:
    b = GlbBuilder("banana_decoy")
    y_alb, y_orm, y_nrm = solid_pbr((0.92, 0.76, 0.10), (0.99, 0.87, 0.22), roughness=0.44, seed=41)
    t_alb, t_orm, t_nrm = solid_pbr((0.24, 0.16, 0.07), (0.38, 0.26, 0.11), roughness=0.88, seed=42)
    b.add_material(PbrMaterial("banana_peel", base_color_png=y_alb, orm_png=y_orm, normal_png=y_nrm))
    b.add_material(PbrMaterial("banana_tip", base_color_png=t_alb, orm_png=t_orm, normal_png=t_nrm))

    parts = []
    # Trio of gracefully curved tropical bananas joined at top stem
    for ox, yaw, tilt in ((-0.055, -0.22, 0.12), (0.0, 0.0, 0.0), (0.055, 0.22, -0.12)):
        pts = [(0.0, 0.26, 0.0), (0.0, 0.19, -0.035), (0.0, 0.11, -0.045), (0.0, 0.04, -0.015), (0.0, 0.01, 0.055)]
        ban = make_tube(pts, [0.014, 0.028, 0.032, 0.026, 0.011], sectors=8, material="banana_peel")
        tip = make_ellipsoid(0.012, 0.014, 0.014, rings=4, sectors=6, center=(0.0, 0.008, 0.062), material="banana_tip")
        ban.rotate_euler(ry=yaw, rz=tilt).translate(ox * 0.65, 0.04, 0.0)
        tip.rotate_euler(ry=yaw, rz=tilt).translate(ox * 0.65, 0.04, 0.0)
        parts.extend([ban, tip])
    # Joined stem + decoy twine loop
    parts.append(make_rounded_box(0.085, 0.042, 0.032, radius=0.01, segments=1, center=(0.0, 0.305, 0.0), material="banana_tip"))
    loop = make_tube(
        [(0.025 * math.cos(i / 12.0 * math.tau), 0.35 + 0.035 * math.sin(i / 12.0 * math.tau), 0.0) for i in range(13)],
        [0.006] * 13, sectors=5, cap_start=False, cap_end=False, material="banana_tip",
    )
    parts.append(loop)
    b.add_static_mesh("banana_decoy", parts)
    return b.write(PROPS_DIR / "banana_decoy.glb")


def build_water_blaster() -> dict:
    b = GlbBuilder("water_blaster")
    c_alb, c_orm, c_nrm = solid_pbr((0.08, 0.72, 0.88), (0.24, 0.86, 0.96), roughness=0.18, seed=51)
    o_alb, o_orm, o_nrm = solid_pbr((0.92, 0.38, 0.06), (0.99, 0.52, 0.12), roughness=0.35, seed=52)
    s_alb, s_orm, s_nrm = solid_pbr((0.14, 0.18, 0.20), (0.24, 0.29, 0.32), roughness=0.62, seed=53)
    b.add_material(PbrMaterial("blaster_tank", base_color_png=c_alb, orm_png=c_orm, normal_png=c_nrm))
    b.add_material(PbrMaterial("blaster_orange", base_color_png=o_alb, orm_png=o_orm, normal_png=o_nrm))
    b.add_material(PbrMaterial("blaster_grip", base_color_png=s_alb, orm_png=s_orm, normal_png=s_nrm))

    parts = [
        # Main blaster body (facing -Z!)
        make_rounded_box(0.11, 0.14, 0.50, radius=0.025, segments=2, center=(0.0, 0.22, -0.02), material="blaster_orange"),
        # Translucent cyan top water tank cylinder
        make_cylinder_between((0.0, 0.34, -0.18), (0.0, 0.34, 0.20), 0.082, 0.082, sectors=14, material="blaster_tank"),
        # Tank cap
        make_cylinder_between((0.0, 0.42, 0.12), (0.0, 0.45, 0.12), 0.032, 0.032, sectors=10, material="blaster_orange"),
        # Pump slide under front barrel
        make_cylinder_between((0.0, 0.13, -0.10), (0.0, 0.13, -0.28), 0.044, 0.044, sectors=10, material="blaster_orange"),
        make_cylinder_between((0.0, 0.13, -0.26), (0.0, 0.13, -0.34), 0.020, 0.020, sectors=8, material="blaster_grip"),
        # Nozzle tip
        make_cylinder_between((0.0, 0.22, -0.27), (0.0, 0.22, -0.37), 0.038, 0.024, sectors=10, material="blaster_grip"),
        make_cylinder_between((0.0, 0.22, -0.36), (0.0, 0.22, -0.40), 0.030, 0.026, sectors=10, material="blaster_orange"),
        # Pistol grip
        make_rounded_box(0.068, 0.18, 0.092, radius=0.018, segments=1, center=(0.0, 0.09, 0.15), material="blaster_grip").rotate_euler(rx=0.22),
    ]
    b.add_static_mesh("water_blaster", parts)
    return b.write(PROPS_DIR / "water_blaster.glb")


def build_megaphone() -> dict:
    b = GlbBuilder("megaphone")
    r_alb, r_orm, r_nrm = solid_pbr((0.76, 0.12, 0.10), (0.88, 0.20, 0.15), roughness=0.34, seed=61)
    w_alb, w_orm, w_nrm = solid_pbr((0.88, 0.86, 0.80), (0.96, 0.94, 0.88), roughness=0.36, seed=62)
    g_alb, g_orm, g_nrm = solid_pbr((0.12, 0.13, 0.14), (0.20, 0.22, 0.24), roughness=0.68, seed=63)
    b.add_material(PbrMaterial("mega_red", base_color_png=r_alb, orm_png=r_orm, normal_png=r_nrm))
    b.add_material(PbrMaterial("mega_cream", base_color_png=w_alb, orm_png=w_orm, normal_png=w_nrm))
    b.add_material(PbrMaterial("mega_dark", base_color_png=g_alb, orm_png=g_orm, normal_png=g_nrm))

    # Flared horn revolved along +Y then rotated to point -Z
    horn = make_lathe(
        [(0.068, 0.0), (0.072, 0.10), (0.095, 0.18), (0.145, 0.28), (0.205, 0.37), (0.195, 0.38), (0.13, 0.27), (0.055, 0.12)],
        sectors=18, cap_bottom=True, material="mega_cream",
    ).rotate_euler(rx=-math.pi * 0.5).translate(0.0, 0.26, 0.18)
    rim = make_tube(
        [(0.202 * math.cos(i / 20.0 * math.tau), 0.26 + 0.202 * math.sin(i / 20.0 * math.tau), -0.19) for i in range(21)],
        [0.015] * 21, sectors=6, cap_start=False, cap_end=False, material="mega_red",
    )
    rear = make_cylinder_between((0.0, 0.26, 0.17), (0.0, 0.26, 0.29), 0.074, 0.064, sectors=14, material="mega_red")
    speaker_cone = make_ellipsoid(0.058, 0.058, 0.045, rings=6, sectors=10, center=(0.0, 0.26, -0.05), material="mega_red")
    grip = make_rounded_box(0.052, 0.20, 0.075, radius=0.016, segments=1, center=(0.0, 0.10, 0.16), material="mega_dark").rotate_euler(rx=0.22)
    b.add_static_mesh("megaphone", [horn, rim, rear, speaker_cone, grip])
    return b.write(PROPS_DIR / "megaphone.glb")


def build_energy_can() -> dict:
    b = GlbBuilder("energy_can")
    alb, orm, nrm = make_energy_can_tex()
    m_alb, m_orm, m_nrm = solid_pbr((0.76, 0.78, 0.80), (0.88, 0.90, 0.92), roughness=0.22, metalness=0.92, seed=71)
    b.add_material(PbrMaterial("can_label", base_color_png=alb, orm_png=orm, normal_png=nrm))
    b.add_material(PbrMaterial("can_metal", base_color_png=m_alb, orm_png=m_orm, normal_png=m_nrm))
    body = make_lathe([(0.062, 0.02), (0.074, 0.04), (0.074, 0.23), (0.062, 0.255)], sectors=18, material="can_label")
    top = make_lathe([(0.001, 0.252), (0.062, 0.255), (0.066, 0.262), (0.058, 0.266), (0.001, 0.260)], sectors=18, material="can_metal")
    bot = make_lathe([(0.001, 0.006), (0.056, 0.0), (0.064, 0.02)], sectors=18, material="can_metal")
    tab = make_box(0.028, 0.006, 0.048, center=(0.0, 0.268, 0.0), material="can_metal")
    b.add_static_mesh("energy_can", [body, top, bot, tab])
    return b.write(PROPS_DIR / "energy_can.glb")


def build_scout_drone() -> dict:
    b = GlbBuilder("scout_drone")
    d_alb, d_orm, d_nrm = solid_pbr((0.16, 0.19, 0.20), (0.28, 0.31, 0.33), roughness=0.45, metalness=0.28, seed=81)
    a_alb, a_orm, a_nrm = solid_pbr((0.92, 0.56, 0.08), (1.0, 0.72, 0.18), roughness=0.35, seed=82)
    b.add_material(PbrMaterial("drone_body", base_color_png=d_alb, orm_png=d_orm, normal_png=d_nrm))
    b.add_material(PbrMaterial("drone_amber", base_color_png=a_alb, orm_png=a_orm, normal_png=a_nrm))
    b.add_material(PbrMaterial("drone_led", base_color_factor=(1.0, 0.68, 0.10, 1.0), emissive_factor=(2.0, 1.2, 0.2), roughness_factor=0.15))

    parts = [
        # Core chassis
        make_rounded_box(0.24, 0.10, 0.30, radius=0.032, segments=2, center=(0.0, 0.22, 0.0), material="drone_body"),
        # Amber top shell hood
        make_rounded_box(0.18, 0.042, 0.22, radius=0.018, segments=1, center=(0.0, 0.275, 0.0), material="drone_amber"),
        # Glowing beacon LED on top
        make_ellipsoid(0.026, 0.022, 0.026, rings=5, sectors=8, center=(0.0, 0.308, 0.02), material="drone_led"),
        # Front camera gimbal
        make_ellipsoid(0.046, 0.046, 0.046, rings=6, sectors=10, center=(0.0, 0.155, -0.15), material="drone_body"),
        make_cylinder_between((0.0, 0.155, -0.185), (0.0, 0.155, -0.205), 0.026, 0.022, sectors=10, material="drone_amber"),
    ]
    # Landing skids
    for sx in (-0.11, 0.11):
        parts.append(make_cylinder_between((sx, 0.19, -0.07), (sx, 0.02, -0.07), 0.010, 0.010, sectors=6, material="drone_body"))
        parts.append(make_cylinder_between((sx, 0.19, 0.07), (sx, 0.02, 0.07), 0.010, 0.010, sectors=6, material="drone_body"))
        parts.append(make_cylinder_between((sx, 0.015, -0.16), (sx, 0.015, 0.16), 0.013, 0.013, sectors=6, material="drone_body"))
    # 4 arms & rotor discs
    for sx in (-1, 1):
        for sz in (-1, 1):
            px, pz = sx * 0.28, sz * 0.26
            parts.append(make_cylinder_between((sx * 0.09, 0.22, sz * 0.10), (px, 0.23, pz), 0.018, 0.015, sectors=6, material="drone_body"))
            parts.append(make_cylinder_between((px, 0.20, pz), (px, 0.27, pz), 0.026, 0.022, sectors=8, material="drone_amber"))
            parts.append(make_box(0.28, 0.008, 0.028, center=(px, 0.274, pz), material="drone_body"))
            parts.append(make_box(0.028, 0.008, 0.28, center=(px, 0.274, pz), material="drone_body"))
    b.add_static_mesh("scout_drone", parts)
    return b.write(PROPS_DIR / "scout_drone.glb")


def build_twig_coconut_lob() -> dict:
    b = GlbBuilder("twig_coconut_lob")
    c_alb, c_orm, c_nrm = make_coconut_tex(green=True)
    w_alb, w_orm, w_nrm = solid_pbr((0.30, 0.20, 0.11), (0.44, 0.31, 0.18), roughness=0.92, seed=91)
    b.add_material(PbrMaterial("green_coco", base_color_png=c_alb, orm_png=c_orm, normal_png=c_nrm))
    b.add_material(PbrMaterial("twig_bark", base_color_png=w_alb, orm_png=w_orm, normal_png=w_nrm))

    parts = [
        make_ellipsoid(0.14, 0.15, 0.14, rings=8, sectors=12, center=(0.0, 0.15, 0.0), material="green_coco"),
        # Crossed protruding twigs for unmistakable silhouette as monkey anti-cheese lob
        make_cylinder_between((-0.24, 0.18, -0.05), (0.25, 0.13, 0.06), 0.018, 0.012, sectors=6, material="twig_bark"),
        make_cylinder_between((-0.08, 0.09, 0.22), (0.10, 0.23, -0.22), 0.016, 0.010, sectors=6, material="twig_bark"),
    ]
    b.add_static_mesh("twig_coconut_lob", parts)
    return b.write(PROPS_DIR / "twig_coconut_lob.glb")


def build_trash_bin() -> dict:
    """Exact 0.95 m tall Indonesian green/yellow outdoor cafe bin (world.rs BOUNTY_BINS & Shot kind 7)."""
    b = GlbBuilder("trash_bin")
    g_alb, g_orm, g_nrm = solid_pbr((0.12, 0.46, 0.22), (0.19, 0.58, 0.29), roughness=0.46, seed=101)
    y_alb, y_orm, y_nrm = solid_pbr((0.88, 0.68, 0.09), (0.96, 0.78, 0.16), roughness=0.42, seed=102)
    d_alb, d_orm, d_nrm = solid_pbr((0.10, 0.11, 0.12), (0.16, 0.17, 0.19), roughness=0.72, seed=103)
    b.add_material(PbrMaterial("bin_green", base_color_png=g_alb, orm_png=g_orm, normal_png=g_nrm))
    b.add_material(PbrMaterial("bin_yellow", base_color_png=y_alb, orm_png=y_orm, normal_png=y_nrm))
    b.add_material(PbrMaterial("bin_dark", base_color_png=d_alb, orm_png=d_orm, normal_png=d_nrm))

    body_prof = [
        (0.24, 0.0), (0.26, 0.05), (0.275, 0.25), (0.29, 0.27), (0.28, 0.29),
        (0.295, 0.55), (0.31, 0.57), (0.30, 0.59), (0.315, 0.78), (0.34, 0.80), (0.33, 0.83),
    ]
    body = make_lathe(body_prof, sectors=16, cap_bottom=True, cap_top=True, material="bin_green")
    # Classic yellow hinged dome lid (hits exact 0.95 m!)
    lid_prof = [(0.345, 0.82), (0.345, 0.86), (0.31, 0.91), (0.20, 0.945), (0.001, 0.95)]
    lid = make_lathe(lid_prof, sectors=16, cap_bottom=False, cap_top=False, material="bin_yellow")
    # Lid handle + base rim
    handle = make_rounded_box(0.16, 0.032, 0.04, radius=0.01, segments=1, center=(0.0, 0.95, 0.0), material="bin_dark")
    # Small side wheels
    parts = [body, lid, handle]
    for sx in (-0.28, 0.28):
        whl = make_lathe([(0.001, -0.025), (0.085, -0.025), (0.085, 0.025), (0.001, 0.025)], sectors=12, material="bin_dark")
        whl.rotate_euler(rz=math.pi * 0.5).translate(sx, 0.085, 0.22)
        parts.append(whl)
    b.add_static_mesh("trash_bin", parts)
    return b.write(PROPS_DIR / "trash_bin.glb")


def build_boss_bell() -> dict:
    """Interactable brass court bell mounted on steel/timber frame (BOSS_BELL trigger)."""
    b = GlbBuilder("boss_bell")
    br_alb, br_orm, br_nrm = solid_pbr((0.82, 0.60, 0.14), (0.98, 0.78, 0.28), roughness=0.26, metalness=0.94, seed=111)
    fr_alb, fr_orm, fr_nrm = solid_pbr((0.14, 0.20, 0.18), (0.22, 0.29, 0.27), roughness=0.54, metalness=0.68, seed=112)
    rp_alb, rp_orm, rp_nrm = solid_pbr((0.68, 0.16, 0.12), (0.86, 0.24, 0.18), roughness=0.86, seed=113)
    b.add_material(PbrMaterial("bell_brass", base_color_png=br_alb, orm_png=br_orm, normal_png=br_nrm))
    b.add_material(PbrMaterial("bell_frame", base_color_png=fr_alb, orm_png=fr_orm, normal_png=fr_nrm))
    b.add_material(PbrMaterial("bell_cord", base_color_png=rp_alb, orm_png=rp_orm, normal_png=rp_nrm))

    parts = [
        # Heavy concrete/steel base plinth
        make_rounded_box(1.10, 0.14, 0.56, radius=0.02, segments=1, center=(0.0, 0.07, 0.0), material="bell_frame"),
        # Twin vertical posts + crossbar
        make_cylinder_between((-0.44, 0.12, 0.0), (-0.44, 2.05, 0.0), 0.048, 0.042, sectors=10, material="bell_frame"),
        make_cylinder_between((0.44, 0.12, 0.0), (0.44, 2.05, 0.0), 0.048, 0.042, sectors=10, material="bell_frame"),
        make_cylinder_between((-0.52, 2.02, 0.0), (0.52, 2.02, 0.0), 0.052, 0.052, sectors=10, material="bell_frame"),
        # Decorative corner braces
        make_cylinder_between((-0.44, 1.65, 0.0), (-0.18, 2.02, 0.0), 0.022, 0.022, sectors=6, material="bell_frame"),
        make_cylinder_between((0.44, 1.65, 0.0), (0.18, 2.02, 0.0), 0.022, 0.022, sectors=6, material="bell_frame"),
    ]
    # Heavy flared brass bell hanging down
    bell_prof = [
        (0.32, 1.24), (0.31, 1.28), (0.24, 1.38), (0.19, 1.56), (0.16, 1.72), (0.09, 1.80), (0.001, 1.84),
    ]
    parts.append(make_lathe(bell_prof, sectors=20, cap_bottom=False, cap_top=False, material="bell_brass"))
    # Yoke bracket
    parts.append(make_cylinder_between((0.0, 1.80, 0.0), (0.0, 2.02, 0.0), 0.036, 0.036, sectors=8, material="bell_frame"))
    # Clapper + pull cord
    parts.append(make_ellipsoid(0.058, 0.058, 0.058, rings=6, sectors=10, center=(0.0, 1.22, 0.0), material="bell_brass"))
    parts.append(make_cylinder_between((0.0, 1.20, 0.0), (0.0, 0.72, 0.0), 0.012, 0.012, sectors=6, material="bell_cord"))
    parts.append(make_ellipsoid(0.038, 0.052, 0.038, rings=5, sectors=8, center=(0.0, 0.69, 0.0), material="bell_cord"))
    b.add_static_mesh("boss_bell", parts)
    return b.write(PROPS_DIR / "boss_bell.glb")


def build_bounty_bandana() -> dict:
    """Attachable crimson/gold batik bandana collar for the 3 Bounty Monkeys."""
    b = GlbBuilder("bounty_bandana")
    alb, orm, nrm = make_bandana_tex()
    b.add_material(PbrMaterial("bandana_cloth", base_color_png=alb, orm_png=orm, normal_png=nrm, double_sided=True))

    # Collar ring around macaque neck (~0.19 m radius)
    ring = make_tube(
        [(0.185 * math.cos(i / 18.0 * math.tau), 0.0, 0.165 * math.sin(i / 18.0 * math.tau)) for i in range(19)],
        [0.036] * 19, sectors=8, cap_start=False, cap_end=False, material="bandana_cloth",
    )
    # Front triangular bib draping downward toward -Z chest
    bib = make_extruded_polygon(
        [(-0.15, 0.0), (0.15, 0.0), (0.0, -0.22)], y_min=-0.012, y_max=0.012, material="bandana_cloth",
    ).rotate_euler(rx=-math.pi * 0.44).translate(0.0, -0.02, -0.175)
    # Back knot tails (+Z)
    tail1 = make_box(0.05, 0.16, 0.014, center=(-0.035, -0.04, 0.21), material="bandana_cloth").rotate_euler(rx=0.45, rz=-0.32)
    tail2 = make_box(0.05, 0.14, 0.014, center=(0.035, -0.04, 0.21), material="bandana_cloth").rotate_euler(rx=0.48, rz=0.35)
    b.add_static_mesh("bounty_bandana", [ring, bib, tail1, tail2])
    return b.write(PROPS_DIR / "bounty_bandana.glb")


def main() -> None:
    PROPS_DIR.mkdir(parents=True, exist_ok=True)
    builders = [
        build_snack_coin,
        build_supply_crate,
        build_stamina_mango,
        build_court_coconut,
        build_coin_drop_cluster,
        build_skateboard,
        build_banana_decoy,
        build_water_blaster,
        build_megaphone,
        build_energy_can,
        build_scout_drone,
        build_twig_coconut_lob,
        build_trash_bin,
        build_boss_bell,
        build_bounty_bandana,
    ]
    stats = [fn() for fn in builders]
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
