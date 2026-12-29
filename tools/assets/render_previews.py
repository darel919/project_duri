"""Software PBR z-buffer renderer for inspecting GLB assets visually +
rendering a studio icon for upgrade_skateboard.png (matching the #121a17 shop icon style).

Outputs:
- <artifact_dir>/preview_characters.png  (player, monkey, boss_monkey front/3-4/back)
- <artifact_dir>/preview_props.png       (all 15 gameplay props in a labeled grid)
- public/assets/block1/ui/upgrade_skateboard.png (512x512 studio render, resized to 256x256)
"""

from __future__ import annotations

import io
import json
import math
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[2]
BLOCK1_DIR = REPO_ROOT / "public" / "assets" / "block1"
PROPS_DIR = BLOCK1_DIR / "props"
UI_DIR = BLOCK1_DIR / "ui"
ARTIFACT_DIR = Path(r"C:\Users\alifa\.gemini\antigravity-cli\brain\ed2c6f61-0676-4951-8eea-a89ddfa86bd4")


def load_glb(path: Path) -> tuple[list[dict], dict]:
    raw = path.read_bytes()
    magic, ver, length = struct.unpack_from("<III", raw, 0)
    assert magic == 0x46546C67 and ver == 2
    jlen, jtype = struct.unpack_from("<II", raw, 12)
    assert jtype == 0x4E4F534A
    gltf = json.loads(raw[20:20 + jlen].decode("utf-8"))
    boff = 20 + jlen
    blen, btype = struct.unpack_from("<II", raw, boff)
    assert btype == 0x004E4942
    blob = raw[boff + 8:boff + 8 + blen]

    def get_acc(idx: int) -> np.ndarray:
        acc = gltf["accessors"][idx]
        bv = gltf["bufferViews"][acc["bufferView"]]
        off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        ct_map = {5126: np.float32, 5123: np.uint16, 5125: np.uint32, 5121: np.uint8}
        n_comp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[acc["type"]]
        dt = ct_map[acc["componentType"]]
        arr = np.frombuffer(blob, dtype=dt, count=acc["count"] * n_comp, offset=off).copy()
        return arr.reshape((acc["count"], n_comp)) if n_comp > 1 else arr

    # Load embedded images
    images: list[np.ndarray] = []
    for im_def in gltf.get("images", []):
        bv = gltf["bufferViews"][im_def["bufferView"]]
        off = bv.get("byteOffset", 0)
        data = blob[off:off + bv["byteLength"]]
        im = Image.open(io.BytesIO(data)).convert("RGB")
        images.append(np.asarray(im, dtype=np.float32) / 255.0)

    prims: list[dict] = []
    mats = gltf.get("materials", [])
    texs = gltf.get("textures", [])
    for mesh in gltf.get("meshes", []):
        for p in mesh["primitives"]:
            pos = get_acc(p["attributes"]["POSITION"])
            nrm = get_acc(p["attributes"]["NORMAL"])
            uv = get_acc(p["attributes"]["TEXCOORD_0"])
            ind = get_acc(p["indices"]).astype(np.int32).reshape(-1, 3)
            base_color = np.array([0.8, 0.8, 0.8], dtype=np.float32)
            tex_img = None
            emi_img = None
            emi_fac = np.array([0.0, 0.0, 0.0], dtype=np.float32)
            rough = 0.55
            metal = 0.0
            if "material" in p:
                m = mats[p["material"]]
                pbr = m.get("pbrMetallicRoughness", {})
                base_color = np.array(pbr.get("baseColorFactor", [1, 1, 1, 1])[:3], dtype=np.float32)
                rough = float(pbr.get("roughnessFactor", 0.55))
                metal = float(pbr.get("metallicFactor", 0.0))
                if "baseColorTexture" in pbr:
                    ti = pbr["baseColorTexture"]["index"]
                    tex_img = images[texs[ti]["source"]]
                if "emissiveFactor" in m:
                    emi_fac = np.array(m["emissiveFactor"], dtype=np.float32)
                if "emissiveTexture" in m:
                    ti = m["emissiveTexture"]["index"]
                    emi_img = images[texs[ti]["source"]]
            prims.append({
                "pos": pos, "nrm": nrm, "uv": uv, "ind": ind,
                "base_color": base_color, "tex": tex_img,
                "emi": emi_img, "emi_fac": emi_fac,
                "rough": rough, "metal": metal,
            })
    return prims, gltf


def render_model(
    prims: list[dict],
    width: int = 320,
    height: int = 320,
    yaw: float = 0.55,
    pitch: float = 0.24,
    bg_rgb: tuple[int, int, int] = (18, 26, 23),
    dist_scale: float = 1.65,
    rim_warm: bool = True,
) -> Image.Image:
    # Compute global bbox
    all_p = np.concatenate([p["pos"] for p in prims], axis=0)
    bmin = all_p.min(axis=0)
    bmax = all_p.max(axis=0)
    center = (bmin + bmax) * 0.5
    extent = float(np.linalg.norm(bmax - bmin))
    radius = max(extent * 0.5, 0.05)

    # Rotate model around center (camera stays on +Z looking toward -Z)
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float32)
    Rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]], dtype=np.float32)
    R = Rx @ Ry

    cam_dist = radius * dist_scale * 2.1
    f = min(width, height) * 1.15

    # Crisp radial vignette studio backdrop
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    rr = np.sqrt(((xx - width * 0.5) / width) ** 2 + ((yy - height * 0.5) / height) ** 2)
    bg = np.asarray(bg_rgb, dtype=np.float32)[None, None, :] / 255.0
    color_buf = np.clip(bg * (1.25 - rr[..., None] * 0.9), 0.0, 1.0)
    z_buf = np.full((height, width), -1e9, dtype=np.float32)

    # Warm Riau afternoon key light + cool sky fill + warm amber rim light
    l_key = np.array([0.52, 0.72, 0.46], dtype=np.float32)
    l_key /= np.linalg.norm(l_key)
    l_fill = np.array([-0.68, 0.25, 0.42], dtype=np.float32)
    l_fill /= np.linalg.norm(l_fill)
    l_rim = np.array([-0.32, 0.45, -0.82], dtype=np.float32)
    l_rim /= np.linalg.norm(l_rim)
    c_key = np.array([1.05, 0.96, 0.80], dtype=np.float32)
    c_fill = np.array([0.38, 0.50, 0.58], dtype=np.float32)
    c_rim = np.array([1.05, 0.74, 0.34] if rim_warm else [0.7, 0.9, 0.9], dtype=np.float32)

    for p in prims:
        vp = (R @ (p["pos"] - center).T).T
        vn = (R @ p["nrm"].T).T
        vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-6)
        uv = p["uv"]
        ind = p["ind"]

        z_cam = vp[:, 2] - cam_dist  # negative in front of camera
        inv_z = 1.0 / np.maximum(-z_cam, 0.05)
        sx = width * 0.5 + vp[:, 0] * f * inv_z
        sy = height * 0.5 - vp[:, 1] * f * inv_z

        tex = p["tex"]
        emi = p["emi"]
        emi_fac = p["emi_fac"]
        bc = p["base_color"]
        th, tw = (tex.shape[0], tex.shape[1]) if tex is not None else (0, 0)
        eh, ew = (emi.shape[0], emi.shape[1]) if emi is not None else (0, 0)

        for t in ind:
            i0, i1, i2 = int(t[0]), int(t[1]), int(t[2])
            x0, y0, x1, y1, x2, y2 = sx[i0], sy[i0], sx[i1], sy[i1], sx[i2], sy[i2]
            area = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
            if abs(area) < 0.05:
                continue
            # Slight backface culling disabled to visually confirm solidness
            minx = max(int(math.floor(min(x0, x1, x2))), 0)
            maxx = min(int(math.ceil(max(x0, x1, x2))), width - 1)
            miny = max(int(math.floor(min(y0, y1, y2))), 0)
            maxy = min(int(math.ceil(max(y0, y1, y2))), height - 1)
            if minx > maxx or miny > maxy:
                continue

            xs = np.arange(minx, maxx + 1, dtype=np.float32)
            ys = np.arange(miny, maxy + 1, dtype=np.float32)
            gx, gy = np.meshgrid(xs, ys)

            inv_area = 1.0 / area
            w0 = ((x1 - gx) * (y2 - gy) - (y1 - gy) * (x2 - gx)) * inv_area
            w1 = ((x2 - gx) * (y0 - gy) - (y2 - gy) * (x0 - gx)) * inv_area
            w2 = 1.0 - w0 - w1
            inside = (w0 >= -1e-3) & (w1 >= -1e-3) & (w2 >= -1e-3)
            if not np.any(inside):
                continue

            zp = w0 * z_cam[i0] + w1 * z_cam[i1] + w2 * z_cam[i2]
            zb_slice = z_buf[miny:maxy + 1, minx:maxx + 1]
            mask = inside & (zp > zb_slice)
            if not np.any(mask):
                continue

            zb_slice[mask] = zp[mask]
            mw0, mw1, mw2 = w0[mask], w1[mask], w2[mask]

            # Interpolated normal
            nn = mw0[:, None] * vn[i0] + mw1[:, None] * vn[i1] + mw2[:, None] * vn[i2]
            nn /= np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-6)
            # Flip normal if hit back face
            flip = np.where(nn[:, 2:3] < 0, -1.0, 1.0)
            # Only flip when triangle is backfacing in screen space
            if area > 0:
                nn = nn * np.where(nn[:, 2:3] < -0.1, -1.0, 1.0)

            # Albedo sample
            mu = (mw0 * uv[i0, 0] + mw1 * uv[i1, 0] + mw2 * uv[i2, 0]) % 1.0
            mv = (mw0 * uv[i0, 1] + mw1 * uv[i1, 1] + mw2 * uv[i2, 1]) % 1.0
            if tex is not None:
                tx = np.clip((mu * (tw - 1)).astype(np.int32), 0, tw - 1)
                ty = np.clip((mv * (th - 1)).astype(np.int32), 0, th - 1)
                alb = tex[ty, tx] * bc
            else:
                alb = np.broadcast_to(bc, (len(mw0), 3)).copy()

            # Lighting (key + fill + hemisphere + blinn spec + warm rim)
            ndotl = np.maximum(nn @ l_key, 0.0)[:, None]
            ndotf = np.maximum(nn @ l_fill, 0.0)[:, None]
            hemi = (nn[:, 1:2] * 0.5 + 0.5)
            amb = 0.22 * (hemi * np.array([0.92, 0.96, 1.0]) + (1.0 - hemi) * np.array([0.36, 0.34, 0.28]))
            v_dir = np.array([0.0, 0.0, 1.0], dtype=np.float32)
            half_k = l_key + v_dir
            half_k /= np.linalg.norm(half_k)
            spec = (np.maximum(nn @ half_k, 0.0) ** 28.0)[:, None] * (0.28 + 0.45 * p["metal"])
            rim = (np.maximum(1.0 - np.abs(nn[:, 2]), 0.0) ** 2.6 * np.maximum(nn @ l_rim + 0.35, 0.0))[:, None]

            col = alb * (amb + ndotl * c_key * 0.88 + ndotf * c_fill * 0.45) + spec * c_key + rim * c_rim * 0.42
            if emi is not None:
                ex = np.clip((mu * (ew - 1)).astype(np.int32), 0, ew - 1)
                ey = np.clip((mv * (eh - 1)).astype(np.int32), 0, eh - 1)
                col += emi[ey, ex] * emi_fac * 0.85
            elif np.any(emi_fac > 0):
                col += emi_fac * 0.4

            # Subtle ACES-like filmic tone map
            col = np.clip((col * (2.51 * col + 0.03)) / (col * (2.43 * col + 0.59) + 0.14), 0.0, 1.0)
            cb_slice = color_buf[miny:maxy + 1, minx:maxx + 1]
            cb_slice[mask] = col

    img = Image.fromarray(np.clip(color_buf * 255.0, 0, 255).astype(np.uint8), mode="RGB")
    return img


def make_label(img: Image.Image, text: str) -> Image.Image:
    d = ImageDraw.Draw(img)
    d.rectangle((0, img.height - 26, img.width, img.height), fill=(10, 15, 13))
    d.text((8, img.height - 20), text, fill=(240, 232, 200))
    return img


def main() -> None:
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    UI_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Character multi-angle turnaround sheet (front, 3/4, back)
    chars = [("player.glb", "PLAYER (1.75m)"), ("monkey.glb", "MONKEY (1.15m)"), ("boss_monkey.glb", "BOSS MONKEY (3.60m)")]
    CW, CH = 300, 320
    sheet_c = Image.new("RGB", (CW * 3, CH * len(chars)), (12, 18, 15))
    for row, (fname, label) in enumerate(chars):
        prims, gltf = load_glb(BLOCK1_DIR / fname)
        # Note: forward = -Z, so yaw=pi faces camera (+Z), yaw=0 shows back (-Z facing away)!
        for col, (yaw, angle_label) in enumerate([(math.pi, "FRONT"), (math.pi + 0.65, "3/4"), (0.0, "BACK")]):
            im = render_model(prims, CW, CH, yaw=yaw, pitch=0.14, dist_scale=1.22)
            make_label(im, f"{label} - {angle_label}")
            sheet_c.paste(im, (col * CW, row * CH))
    sheet_c.save(ARTIFACT_DIR / "preview_characters.png", optimize=True)
    print("saved preview_characters.png")

    # 2. All 15 props contact sheet (5 cols x 3 rows)
    prop_files = sorted(PROPS_DIR.glob("*.glb"))
    PW, PH = 240, 220
    cols = 5
    rows = math.ceil(len(prop_files) / cols)
    sheet_p = Image.new("RGB", (PW * cols, PH * rows), (12, 18, 15))
    for i, pf in enumerate(prop_files):
        prims, _ = load_glb(pf)
        yaw = math.pi + 0.58 if pf.stem in ("water_blaster", "megaphone", "scout_drone", "skateboard", "bounty_bandana") else 0.55
        pitch = 0.30 if pf.stem in ("skateboard", "coin_drop_cluster", "scout_drone") else 0.18
        im = render_model(prims, PW, PH, yaw=yaw, pitch=pitch, dist_scale=1.18)
        make_label(im, pf.stem)
        sheet_p.paste(im, ((i % cols) * PW, (i // cols) * PH))
    sheet_p.save(ARTIFACT_DIR / "preview_props.png", optimize=True)
    print("saved preview_props.png")

    # 3. Studio icon render for upgrade_skateboard.png (underside tilted toward key light!)
    sb_prims, _ = load_glb(PROPS_DIR / "skateboard.glb")
    # Flip board upside-down around Z so underside deck faces camera & warm key light!
    sb_flipped = []
    for p in sb_prims:
        pos = p["pos"].copy()
        nrm = p["nrm"].copy()
        pos[:, 0] = -pos[:, 0]
        pos[:, 1] = -pos[:, 1]
        nrm[:, 0] = -nrm[:, 0]
        nrm[:, 1] = -nrm[:, 1]
        sb_flipped.append({**p, "pos": pos, "nrm": nrm})
    sb_icon = render_model(sb_flipped, 512, 512, yaw=0.78, pitch=0.52, bg_rgb=(18, 26, 23), dist_scale=1.12)
    sb_icon.resize((256, 256), Image.Resampling.LANCZOS).save(UI_DIR / "upgrade_skateboard.png", format="PNG", optimize=True)
    print("saved public/assets/block1/ui/upgrade_skateboard.png")


if __name__ == "__main__":
    main()
