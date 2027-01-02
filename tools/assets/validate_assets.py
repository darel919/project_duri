"""Validate all Block 1 small game assets for Komplek D (project_duri)
and write public/assets/block1/manifest.json.

Checks:
- GLB v2 header, chunk lengths, 4-byte alignment, JSON index integrity
- PRD §13.3 triangle budgets & real-world heights
- 8 mono AAC .m4a SFX presence + MP4 ftyp header + byte sizes
- VFX textures, monkey coat variants, shop icons, PWA icons, HUD SVG sprite
- Total initial download size vs PRD §1.4 / §13.2 (< 15 MB mobile)
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
BLOCK1_DIR = REPO_ROOT / "public" / "assets" / "block1"
PROPS_DIR = BLOCK1_DIR / "props"
SFX_DIR = BLOCK1_DIR / "sfx"
TEX_DIR = BLOCK1_DIR / "tex"
UI_DIR = BLOCK1_DIR / "ui"
ICONS_DIR = REPO_ROOT / "public" / "icons"
HUD_SPRITE = REPO_ROOT / "app" / "assets" / "icons" / "hud-sprite.svg"
WORLD_LIGHTMAPS = {
    "cafe_lightmap": {"size_px": [1024, 1024], "node": "cafe_shell"},
    "court_lightmap": {"size_px": [512, 512], "node": "basketball_court"},
}
KTX2_IDENTIFIER = b"\xabKTX 20\xbb\r\n\x1a\n"
MESHOPT_EXTENSION = "EXT_meshopt_compression"
BASIS_EXTENSION = "KHR_texture_basisu"
SPECIAL_UASTC_COLOR_IMAGES = {"stucco_cafe_albedo"}
TEXTURE_CLASS_MODELS = {"color": 163, "normal": 166, "attrib": 166}
TRANSFER_SRGB = 2
TRANSFER_LINEAR = 1
COMPONENT_DTYPES = {
    5120: np.dtype("int8"),
    5121: np.dtype("uint8"),
    5122: np.dtype("int16"),
    5123: np.dtype("uint16"),
    5125: np.dtype("uint32"),
    5126: np.dtype("float32"),
}
COMPONENT_COUNTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}


def asset_path(path: Path) -> str:
    try:
        return str(path.relative_to(REPO_ROOT)).replace("\\", "/")
    except ValueError:
        return path.name


def gltfpack_path() -> Path:
    configured = os.environ.get("GLTFPACK")
    resolved = Path(configured) if configured else Path(shutil.which("gltfpack") or "")
    if not str(resolved) or not resolved.is_file():
        raise FileNotFoundError("GLTFPACK or gltfpack is required to inspect Meshopt-compressed GLBs")
    return resolved.resolve()


def inspect_ktx2(data: bytes, label: str) -> dict:
    assert len(data) >= 80 and data.startswith(KTX2_IDENTIFIER), f"{label}: invalid KTX2 identifier or header"
    width, height = struct.unpack_from("<II", data, 20)
    level_count, supercompression = struct.unpack_from("<II", data, 40)
    dfd_offset, dfd_length = struct.unpack_from("<II", data, 48)
    assert width > 0 and height > 0 and level_count > 0 and dfd_length >= 16, f"{label}: invalid KTX2 dimensions or DFD"
    assert dfd_offset + dfd_length <= len(data), f"{label}: DFD exceeds KTX2 file"
    return {
        "width": width,
        "height": height,
        "levels": level_count,
        "supercompression": supercompression,
        "model": data[dfd_offset + 12],
        "transfer": data[dfd_offset + 14],
    }


def texture_source(texture: dict) -> int | None:
    basis = texture.get("extensions", {}).get(BASIS_EXTENSION, {})
    source = basis.get("source", texture.get("source"))
    return source if isinstance(source, int) else None


def material_texture_classes(gltf: dict) -> dict[int, set[str]]:
    classes: dict[int, set[str]] = defaultdict(set)

    def add(info: dict | None, texture_class: str) -> None:
        if not info or not isinstance(info.get("index"), int):
            return
        texture_index = info["index"]
        assert 0 <= texture_index < len(gltf.get("textures", [])), "material texture index is out of range"
        source = texture_source(gltf["textures"][texture_index])
        assert source is not None and 0 <= source < len(gltf.get("images", [])), "material image source is out of range"
        classes[source].add(texture_class)

    for material in gltf.get("materials", []):
        pbr = material.get("pbrMetallicRoughness", {})
        add(pbr.get("baseColorTexture"), "color")
        add(pbr.get("metallicRoughnessTexture"), "attrib")
        add(material.get("normalTexture"), "normal")
        add(material.get("occlusionTexture"), "attrib")
        add(material.get("emissiveTexture"), "color")
    return classes


def expected_texture_encoding(image: dict, classes: set[str]) -> tuple[int, int]:
    assert classes, f"image {image.get('name', '<unnamed>')}: no material texture use found"
    assert not ("color" in classes and ("normal" in classes or "attrib" in classes)), f"image {image.get('name', '<unnamed>')}: mixed color and data use"
    if image.get("name") in SPECIAL_UASTC_COLOR_IMAGES:
        assert classes == {"color"}, f"image {image.get('name')}: unexpected texture classes {sorted(classes)}"
        return 166, TRANSFER_SRGB
    if "normal" in classes or "attrib" in classes:
        return 166, TRANSFER_LINEAR
    return 163, TRANSFER_SRGB


def image_bytes(gltf: dict, blob: bytes, image: dict) -> bytes:
    view_index = image.get("bufferView")
    assert isinstance(view_index, int) and 0 <= view_index < len(gltf.get("bufferViews", [])), f"image {image.get('name', '<unnamed>')}: missing bufferView"
    view = gltf["bufferViews"][view_index]
    assert MESHOPT_EXTENSION not in view.get("extensions", {}), f"image {image.get('name', '<unnamed>')}: image view cannot be Meshopt-compressed"
    start = int(view.get("byteOffset", 0))
    end = start + int(view["byteLength"])
    assert start >= 0 and end <= len(blob), f"image {image.get('name', '<unnamed>')}: bufferView exceeds BIN chunk"
    return blob[start:end]


def validate_glb_images(gltf: dict, blob: bytes, require_ktx2: bool) -> tuple[int, bool]:
    images = gltf.get("images", [])
    classes = material_texture_classes(gltf)
    for texture in gltf.get("textures", []):
        source = texture_source(texture)
        assert source is not None and 0 <= source < len(images), "texture source is out of range"
    for index, image in enumerate(images):
        data = image_bytes(gltf, blob, image)
        mime = image.get("mimeType")
        if mime == "image/ktx2":
            info = inspect_ktx2(data, f"{image.get('name', index)}")
            expected_model, expected_transfer = expected_texture_encoding(image, classes.get(index, set()))
            assert info["model"] == expected_model, f"{image.get('name', index)}: unexpected KTX2 encoding model"
            assert info["transfer"] == expected_transfer, f"{image.get('name', index)}: unexpected KTX2 transfer function"
        else:
            assert mime == "image/png" and data.startswith(b"\x89PNG\r\n\x1a\n"), f"{image.get('name', index)}: unsupported image payload"
            assert not require_ktx2, f"{image.get('name', index)}: KTX2 is required for M4 assets"
    return len(images), bool(images and all(image.get("mimeType") == "image/ktx2" for image in images))


def read_accessor(gltf: dict, blob: bytes, accessor: dict) -> np.ndarray:
    component_type = accessor["componentType"]
    dtype = COMPONENT_DTYPES[component_type]
    component_count = COMPONENT_COUNTS[accessor["type"]]
    view = gltf["bufferViews"][accessor["bufferView"]]
    offset = int(view.get("byteOffset", 0)) + int(accessor.get("byteOffset", 0))
    packed_stride = dtype.itemsize * component_count
    stride = int(view.get("byteStride", packed_stride))
    values = np.ndarray(
        shape=(int(accessor["count"]), component_count),
        dtype=dtype,
        buffer=blob,
        offset=offset,
        strides=(stride, dtype.itemsize),
    )
    if accessor.get("normalized") and component_type != 5126:
        if np.issubdtype(dtype, np.unsignedinteger):
            values = values.astype(np.float32) / np.iinfo(dtype).max
        else:
            values = np.maximum(values.astype(np.float32) / np.iinfo(dtype).max, -1.0)
    return values


def validate_compressed_container(gltf: dict, blob: bytes, label: str) -> bool:
    used = set(gltf.get("extensionsUsed", []))
    required = set(gltf.get("extensionsRequired", []))
    assert MESHOPT_EXTENSION in used and MESHOPT_EXTENSION in required, f"{label}: Meshopt extension is not required"
    images = gltf.get("images", [])
    if images:
        assert BASIS_EXTENSION in used and BASIS_EXTENSION in required, f"{label}: KTX2 extension is not required"
    buffers = gltf.get("buffers", [])
    for index, view in enumerate(gltf.get("bufferViews", [])):
        compressed = view.get("extensions", {}).get(MESHOPT_EXTENSION)
        if compressed:
            buffer_index = int(compressed.get("buffer", -1))
            start = int(compressed.get("byteOffset", 0))
            length = int(compressed.get("byteLength", 0))
        else:
            buffer_index = int(view.get("buffer", -1))
            start = int(view.get("byteOffset", 0))
            length = int(view.get("byteLength", 0))
        fallback = False
        if 0 <= buffer_index < len(buffers):
            fallback = buffers[buffer_index].get("extensions", {}).get(MESHOPT_EXTENSION, {}).get("fallback") is True
        assert buffer_index == 0 or fallback, f"{label}: unsupported buffer index in bufferView {index}"
        assert start >= 0 and length >= 0 and start + length <= int(buffers[buffer_index]["byteLength"]), f"{label}: invalid bufferView {index}"
    _, ktx2 = validate_glb_images(gltf, blob, bool(images))
    return ktx2

CHAR_BUDGETS = {
    "player.glb": {"max_tris": 4500, "height_m": 1.75, "role": "TransformSlots[0] player rig (idle/run/jump/skate)"},
    "monkey.glb": {"max_tris": 1800, "height_m": 1.15, "role": "TransformSlots[3..14] pooled macaque rig (cloned 12x)"},
    "boss_monkey.glb": {"max_tris": 6000, "height_m": 3.60, "role": "TransformSlots[2] Giant Evil Monkey boss rig"},
}

PROP_ROLES = {
    "snack_coin.glb": "PickupSlots kind 1 (Common, 10 coins, 18 nodes, 60 s respawn)",
    "supply_crate.glb": "PickupSlots kind 2 (Rare, 25 coins, 6 nodes, 60 s respawn)",
    "stamina_mango.glb": "PickupSlots kind 3 (Boss Phase 2 drop, +40 stamina, +15 HP)",
    "court_coconut.glb": "PickupSlots kind 4 & Shot kind 4/6 (Boss arena coconut pickup/volley)",
    "coin_drop_cluster.glb": "TransformSlots[15] dropped unbanked coin pouch (45 s expiry)",
    "skateboard.glb": "upgradesMask bit 0 (120 coins, mount toggle, 10.2 m/s)",
    "banana_decoy.glb": "upgradesMask bit 1 & Shot kind 1 (60 coins, 11 m lure radius)",
    "water_blaster.glb": "upgradesMask bit 2 (180 coins, 8 m cone stream)",
    "megaphone.glb": "upgradesMask bit 3 (250 coins, 7.5 m radial stun)",
    "energy_can.glb": "upgradesMask bit 4 (100 coins, Stamina T1 prop/display)",
    "scout_drone.glb": "upgradesMask bit 5 (200 coins, secondary compass ping)",
    "twig_coconut_lob.glb": "Shot kind 5 (Monkey AntiCheeseLob projectile, 10 dmg)",
    "trash_bin.glb": "Shot kind 7 & BOUNTY_BINS / trash_bins_cafe (0.95 m Indonesian bin)",
    "boss_bell.glb": "BOSS_BELL interactable prop (context_id=4, arms at 300 banked / 3 bounties)",
    "bounty_bandana.glb": "Attachable crimson/gold batik collar for 3 Bounty Monkeys (flags=1.0)",
}

SFX_META = {
    "step_skate.m4a": {"id": 1, "max_s": 0.25, "spatial": "2D", "polyphony": 2},
    "coin_bank.m4a": {"id": 2, "max_s": 0.40, "spatial": "2D", "polyphony": 3},
    "monkey_chatter.m4a": {"id": 3, "max_s": 0.70, "spatial": "3D (maxDist 40 m)", "polyphony": 2},
    "hit_screech.m4a": {"id": 4, "max_s": 0.60, "spatial": "3D (maxDist 40 m)", "polyphony": 2},
    "tool_fire.m4a": {"id": 5, "max_s": 0.80, "spatial": "2D", "polyphony": 2},
    "court_bell.m4a": {"id": 6, "max_s": 1.50, "spatial": "3D (maxDist 200 m)", "polyphony": 1},
    "boss_slam.m4a": {"id": 7, "max_s": 1.10, "spatial": "3D (maxDist 40 m)", "polyphony": 2},
    "shop_chime.m4a": {"id": 8, "max_s": 0.50, "spatial": "2D", "polyphony": 1},
}


def named_node_bounds(gltf: dict, target_name: str) -> dict | None:
    nodes = gltf.get("nodes", [])
    meshes = gltf.get("meshes", [])
    accessors = gltf.get("accessors", [])
    targets = [index for index, node in enumerate(nodes) if node.get("name") == target_name]
    if not targets:
        return None
    minimum = np.full(3, np.inf, dtype=np.float64)
    maximum = np.full(3, -np.inf, dtype=np.float64)
    pending = list(targets)
    visited: set[int] = set()
    found_mesh = False
    while pending:
        node_index = pending.pop()
        if node_index in visited or not 0 <= node_index < len(nodes):
            continue
        visited.add(node_index)
        node = nodes[node_index]
        mesh_index = node.get("mesh")
        if isinstance(mesh_index, int) and 0 <= mesh_index < len(meshes):
            for primitive in meshes[mesh_index].get("primitives", []):
                position_index = primitive.get("attributes", {}).get("POSITION")
                if not isinstance(position_index, int) or not 0 <= position_index < len(accessors):
                    continue
                position = accessors[position_index]
                if "min" not in position or "max" not in position:
                    continue
                minimum = np.minimum(minimum, np.asarray(position["min"], dtype=np.float64))
                maximum = np.maximum(maximum, np.asarray(position["max"], dtype=np.float64))
                found_mesh = True
        pending.extend(node.get("children", []))
    if not found_mesh:
        return None
    return {"min": minimum.tolist(), "max": maximum.tolist()}


def inspect_glb(path: Path, allow_meshopt_decode: bool = True) -> dict:
    raw = path.read_bytes()
    assert len(raw) >= 28, f"{path.name}: too small"
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    assert magic == 0x46546C67, f"{path.name}: bad magic"
    assert version == 2, f"{path.name}: bad glTF version {version}"
    assert total_len == len(raw), f"{path.name}: length mismatch ({total_len} vs {len(raw)})"

    jlen, jtype = struct.unpack_from("<II", raw, 12)
    assert jtype == 0x4E4F534A and jlen % 4 == 0, f"{path.name}: bad JSON chunk"
    gltf = json.loads(raw[20:20 + jlen].decode("utf-8"))

    boff = 20 + jlen
    blen, btype = struct.unpack_from("<II", raw, boff)
    assert btype == 0x004E4942 and blen % 4 == 0, f"{path.name}: bad BIN chunk"
    blob = raw[boff + 8:boff + 8 + blen]
    assert boff + 8 + blen == len(raw), f"{path.name}: trailing bytes"

    extensions_used = set(gltf.get("extensionsUsed", []))
    if MESHOPT_EXTENSION in extensions_used:
        assert allow_meshopt_decode, f"{path.name}: Meshopt decoding remained after validation decode"
        ktx2_compressed = validate_compressed_container(gltf, blob, path.name)
        with tempfile.TemporaryDirectory(prefix="project-duri-validate-") as temporary:
            decoded_path = Path(temporary) / "decoded.glb"
            result = subprocess.run(
                [
                    str(gltfpack_path()),
                    "-kn",
                    "-km",
                    "-ke",
                    "-kv",
                    "-vpf",
                    "-vnf",
                    "-vtf",
                    "-i",
                    str(path),
                    "-o",
                    str(decoded_path),
                ],
                capture_output=True,
                text=True,
            )
            assert result.returncode == 0, f"{path.name}: Meshopt decode failed: {result.stderr or result.stdout}"
            info = inspect_glb(decoded_path, allow_meshopt_decode=False)
        info["file"] = asset_path(path)
        info["bytes"] = len(raw)
        info["meshopt_compressed"] = True
        info["ktx2_compressed"] = ktx2_compressed
        info["compression"] = {
            "mesh": MESHOPT_EXTENSION,
            "texture": BASIS_EXTENSION if ktx2_compressed else None,
            "extensions_used": sorted(extensions_used),
        }
        return info

    image_count, ktx2_compressed = validate_glb_images(gltf, blob, BASIS_EXTENSION in extensions_used)

    # Integrity checks on all indices
    bvs = gltf.get("bufferViews", [])
    accs = gltf.get("accessors", [])
    mats = gltf.get("materials", [])
    texs = gltf.get("textures", [])
    imgs = gltf.get("images", [])
    nodes = gltf.get("nodes", [])
    for bv in bvs:
        assert bv["buffer"] == 0
        assert bv.get("byteOffset", 0) + bv["byteLength"] <= blen
    for acc in accs:
        assert 0 <= acc["bufferView"] < len(bvs)
    for image in imgs:
        assert 0 <= image["bufferView"] < len(bvs)

    tris = 0
    bmin = np.array([1e9, 1e9, 1e9], dtype=np.float32)
    bmax = np.array([-1e9, -1e9, -1e9], dtype=np.float32)
    for mesh in gltf.get("meshes", []):
        for prim in mesh["primitives"]:
            idx_acc = accs[prim["indices"]]
            assert idx_acc["count"] % 3 == 0
            tris += idx_acc["count"] // 3
            pos_acc = accs[prim["attributes"]["POSITION"]]
            assert "min" in pos_acc and "max" in pos_acc, f"{path.name}: missing POSITION min/max"
            bmin = np.minimum(bmin, np.array(pos_acc["min"], dtype=np.float32))
            bmax = np.maximum(bmax, np.array(pos_acc["max"], dtype=np.float32))
            if "material" in prim:
                assert 0 <= prim["material"] < len(mats)
            # Check skin weight normalization if skinned
            if "WEIGHTS_0" in prim["attributes"]:
                w_acc = accs[prim["attributes"]["WEIGHTS_0"]]
                w = read_accessor(gltf, blob, w_acc)
                sums = w.sum(axis=1)
                assert np.allclose(sums, 1.0, atol=1e-3), f"{path.name}: unnormalized skin weights"

    for skin in gltf.get("skins", []):
        assert 0 <= skin["inverseBindMatrices"] < len(accs)
        for ji in skin["joints"]:
            assert 0 <= ji < len(nodes)
    for anim in gltf.get("animations", []):
        for ch in anim["channels"]:
            assert 0 <= ch["target"]["node"] < len(nodes)
            assert 0 <= ch["sampler"] < len(anim["samplers"])

    uv1_nodes = {}
    for target_name in dict.fromkeys(spec["node"] for spec in WORLD_LIGHTMAPS.values()):
        target_indices = [index for index, node in enumerate(nodes) if node.get("name") == target_name]
        if not target_indices:
            continue
        pending = list(target_indices)
        visited: set[int] = set()
        primitives = []
        while pending:
            node_index = pending.pop()
            if node_index in visited or not 0 <= node_index < len(nodes):
                continue
            visited.add(node_index)
            node = nodes[node_index]
            mesh_index = node.get("mesh")
            if isinstance(mesh_index, int):
                assert 0 <= mesh_index < len(gltf["meshes"]), f"{path.name}: invalid mesh under {target_name}"
                primitives.extend(gltf["meshes"][mesh_index]["primitives"])
            pending.extend(node.get("children", []))
        all_primitives_uv1 = bool(primitives)
        valid_uv1 = bool(primitives)
        uv_bounds = []
        for prim in primitives:
            uv_index = prim["attributes"].get("TEXCOORD_1")
            pos_index = prim["attributes"].get("POSITION")
            if uv_index is None or pos_index is None:
                all_primitives_uv1 = False
                valid_uv1 = False
                continue
            uv_acc = accs[uv_index]
            pos_acc = accs[pos_index]
            if uv_acc["type"] != "VEC2" or uv_acc["count"] != pos_acc["count"]:
                valid_uv1 = False
                continue
            uv = read_accessor(gltf, blob, uv_acc).astype(np.float32)
            uv_min = uv.min(axis=0)
            uv_max = uv.max(axis=0)
            uv_bounds.append([float(uv_min[0]), float(uv_min[1]), float(uv_max[0]), float(uv_max[1])])
            if not np.all(np.isfinite(uv)) or np.any(uv_min < -1e-5) or np.any(uv_max > 1.00001):
                valid_uv1 = False
        uv1_nodes[target_name] = {
            "primitive_count": len(primitives),
            "all_primitives_uv1": all_primitives_uv1,
            "valid_uv1": valid_uv1,
            "bounds": uv_bounds,
        }

    return {
        "file": asset_path(path),
        "bytes": len(raw),
        "tris": tris,
        "materials": len(mats),
        "textures": len(texs),
        "joints": len(gltf["skins"][0]["joints"]) if gltf.get("skins") else 0,
        "animations": [a["name"] for a in gltf.get("animations", [])],
        "size_m": [round(float(bmax[i] - bmin[i]), 3) for i in range(3)],
        "y_range_m": [round(float(bmin[1]), 3), round(float(bmax[1]), 3)],
        "uv1_nodes": uv1_nodes,
        "node_names": [node.get("name") for node in nodes if isinstance(node.get("name"), str)],
        "court_markings_bounds": named_node_bounds(gltf, "court_markings"),
        "asset_extras": gltf.get("asset", {}).get("extras", {}),
        "meshopt_compressed": MESHOPT_EXTENSION in extensions_used,
        "ktx2_compressed": ktx2_compressed,
        "compression": {
            "mesh": MESHOPT_EXTENSION if MESHOPT_EXTENSION in extensions_used else None,
            "texture": BASIS_EXTENSION if ktx2_compressed else None,
            "images": image_count,
        },
    }


def main() -> None:
    errors: list[str] = []
    previous_manifest = json.loads((BLOCK1_DIR / "manifest.json").read_text(encoding="utf-8"))
    manifest: dict = {
        "title": "Komplek D (project_duri) - Block 1 Small Game Assets",
        "scope": "Block 1 world, characters, boss, pickups, upgrades, projectiles, arena props, VFX textures, SFX, HUD/PWA icons",
        "coordinateSystem": "glTF 2.0 right-handed Y-up, 1.0 unit = 1.0 m, forward = -Z",
        "characters": [],
        "props": [],
        "sfx": [],
        "textures": [],
        "ui": [],
        "icons": [],
        "world": [],
        "wasm": [],
        "compression": {
            "mesh": MESHOPT_EXTENSION,
            "texture": BASIS_EXTENSION,
            "color_textures": "ETC1S",
            "normal_and_attribute_textures": "UASTC",
            "uastc_color_images": sorted(SPECIAL_UASTC_COLOR_IMAGES),
            "lightmaps": "UASTC with Zstandard supercompression, sRGB",
        },
        "summary": {},
    }

    total_bytes = 0

    # Characters
    for fname, spec in CHAR_BUDGETS.items():
        p = BLOCK1_DIR / fname
        if not p.exists():
            errors.append(f"MISSING character {fname}")
            continue
        info = inspect_glb(p)
        if not info["meshopt_compressed"]:
            errors.append(f"MISSING Meshopt compression: {fname}")
        if info["textures"] and not info["ktx2_compressed"]:
            errors.append(f"MISSING KTX2 textures: {fname}")
        info["budget_max_tris"] = spec["max_tris"]
        info["target_height_m"] = spec["height_m"]
        info["role"] = spec["role"]
        if info["tris"] > spec["max_tris"]:
            errors.append(f"OVER BUDGET {fname}: {info['tris']} > {spec['max_tris']} tris")
        if abs(info["size_m"][1] - spec["height_m"]) > 0.08:
            errors.append(f"HEIGHT DRIFT {fname}: {info['size_m'][1]} m vs target {spec['height_m']} m")
        total_bytes += info["bytes"]
        manifest["characters"].append(info)

    # Props
    for fname, role in PROP_ROLES.items():
        p = PROPS_DIR / fname
        if not p.exists():
            errors.append(f"MISSING prop {fname}")
            continue
        info = inspect_glb(p)
        if not info["meshopt_compressed"]:
            errors.append(f"MISSING Meshopt compression: {fname}")
        if info["textures"] and not info["ktx2_compressed"]:
            errors.append(f"MISSING KTX2 textures: {fname}")
        info["role"] = role
        total_bytes += info["bytes"]
        manifest["props"].append(info)

    # SFX
    for fname, meta in SFX_META.items():
        p = SFX_DIR / fname
        if not p.exists():
            errors.append(f"MISSING sfx {fname}")
            continue
        raw = p.read_bytes()
        if len(raw) < 512 or b"ftyp" not in raw[:32]:
            errors.append(f"INVALID MP4/M4A container: {fname}")
        total_bytes += len(raw)
        manifest["sfx"].append({
            "file": str(p.relative_to(REPO_ROOT)).replace("\\", "/"),
            "bytes": len(raw),
            **meta,
        })

    # Textures
    for p in sorted(TEX_DIR.glob("*.png")):
        with Image.open(p) as im:
            w, h = im.size
            mode = im.mode
        b = p.stat().st_size
        total_bytes += b
        manifest["textures"].append({
            "file": str(p.relative_to(REPO_ROOT)).replace("\\", "/"),
            "bytes": b,
            "size_px": [w, h],
            "mode": mode,
        })

    # UI icons
    for p in sorted(UI_DIR.glob("*.png")):
        with Image.open(p) as im:
            w, h = im.size
        b = p.stat().st_size
        total_bytes += b
        manifest["ui"].append({
            "file": str(p.relative_to(REPO_ROOT)).replace("\\", "/"),
            "bytes": b,
            "size_px": [w, h],
        })

    # PWA icons
    for p in sorted(ICONS_DIR.glob("*.png")):
        with Image.open(p) as im:
            w, h = im.size
        b = p.stat().st_size
        total_bytes += b
        manifest["icons"].append({
            "file": str(p.relative_to(REPO_ROOT)).replace("\\", "/"),
            "bytes": b,
            "size_px": [w, h],
        })

    # SVG sprite & favicon check
    if not HUD_SPRITE.exists():
        errors.append("MISSING app/assets/icons/hud-sprite.svg")
    else:
        tree = ET.parse(HUD_SPRITE)
        syms = [el.attrib.get("id") for el in tree.iter() if el.tag.endswith("symbol")]
        manifest["hudSprite"] = {
            "file": str(HUD_SPRITE.relative_to(REPO_ROOT)).replace("\\", "/"),
            "bytes": HUD_SPRITE.stat().st_size,
            "symbols": syms,
        }
        total_bytes += HUD_SPRITE.stat().st_size

    fav = REPO_ROOT / "public" / "favicon.svg"
    if fav.exists():
        ET.parse(fav)
        total_bytes += fav.stat().st_size

    for entry in previous_manifest.get("world", []):
        if not isinstance(entry, dict) or not isinstance(entry.get("file"), str):
            continue
        path = REPO_ROOT / entry["file"]
        if not path.is_file():
            errors.append(f"MISSING world asset {entry['file']}")
            continue
        world_entry = dict(entry)
        world_entry["bytes"] = path.stat().st_size
        if path.suffix == ".glb":
            info = inspect_glb(path)
            world_entry.update({key: info[key] for key in ("tris", "materials", "textures", "size_m", "meshopt_compressed", "ktx2_compressed", "compression")})
            if not info["meshopt_compressed"]:
                errors.append(f"MISSING Meshopt compression: {path.name}")
            if info["textures"] and not info["ktx2_compressed"]:
                errors.append(f"MISSING KTX2 textures: {path.name}")
            if info["tris"] > 80000:
                errors.append(f"OVER BUDGET {path.name}: {info['tris']} > 80000 tris")
            if path.name == "block1.glb":
                court_layout = info["asset_extras"].get("court_markings")
                if "court_markings" not in info["node_names"]:
                    errors.append("MISSING court_markings node in block1.glb")
                if not isinstance(court_layout, dict):
                    errors.append("MISSING court_markings metadata in block1.glb")
                else:
                    if court_layout.get("playing_dimensions_m") != [28.0, 15.0]:
                        errors.append("INVALID court_markings playing dimensions in block1.glb")
                    if abs(float(court_layout.get("line_width_m", 0.0)) - 0.05) > 1e-6:
                        errors.append("INVALID court_markings line width in block1.glb")
                    if court_layout.get("openstreetmap_reference_way_id") != 887556859:
                        errors.append("INVALID court_markings OSM reference in block1.glb")
                bounds = info["court_markings_bounds"]
                if bounds is None:
                    errors.append("MISSING court_markings geometry bounds in block1.glb")
                else:
                    actual_size = [bounds["max"][axis] - bounds["min"][axis] for axis in (0, 2)]
                    expected_size = [28.10, 15.40]
                    if not np.allclose(actual_size, expected_size, atol=0.08):
                        errors.append(f"INVALID court_markings geometry bounds in block1.glb: {actual_size}")
                    world_entry["court_markings_bounds_m"] = [round(float(value), 3) for value in actual_size]
            world_entry["uv1_nodes"] = {
                name: {
                    "primitives": contract["primitive_count"],
                    "valid": bool(contract["all_primitives_uv1"] and contract["valid_uv1"]),
                }
                for name, contract in info["uv1_nodes"].items()
            }
            for lightmap_spec in WORLD_LIGHTMAPS.values():
                node_contract = info["uv1_nodes"].get(lightmap_spec["node"])
                if node_contract is None:
                    errors.append(f"MISSING UV2 node {lightmap_spec['node']} in {path.name}")
                elif not node_contract["all_primitives_uv1"] or not node_contract["valid_uv1"]:
                    errors.append(f"INVALID TEXCOORD_1 on {lightmap_spec['node']} in {path.name}")
        elif path.suffix == ".hdr" and not path.read_bytes().startswith(b"#?RADIANCE"):
            errors.append(f"INVALID Radiance HDR header: {path.name}")
        elif path.suffix == ".png":
            with Image.open(path) as im:
                size_px = list(im.size)
                mode = im.mode
            world_entry["size_px"] = size_px
            if path.stem in WORLD_LIGHTMAPS:
                spec = WORLD_LIGHTMAPS[path.stem]
                if world_entry.get("node") != spec["node"]:
                    errors.append(f"INVALID LIGHTMAP NODE {path.name}: {world_entry.get('node')} != {spec['node']}")
                if size_px != spec["size_px"]:
                    errors.append(f"INVALID LIGHTMAP SIZE {path.name}: {size_px} != {spec['size_px']}")
                if mode != "RGB":
                    errors.append(f"INVALID LIGHTMAP MODE {path.name}: {mode} != RGB")
        elif path.suffix == ".ktx2":
            spec = WORLD_LIGHTMAPS.get(path.stem)
            info = inspect_ktx2(path.read_bytes(), path.name)
            if spec is None:
                errors.append(f"UNKNOWN KTX2 world asset: {path.name}")
            else:
                if [info["width"], info["height"]] != spec["size_px"]:
                    errors.append(f"INVALID LIGHTMAP SIZE {path.name}: {[info['width'], info['height']]} != {spec['size_px']}")
                if info["model"] != 166 or info["transfer"] != TRANSFER_SRGB or info["supercompression"] != 2:
                    errors.append(f"INVALID LIGHTMAP KTX2 ENCODING {path.name}")
                if world_entry.get("node") != spec["node"]:
                    errors.append(f"INVALID LIGHTMAP NODE {path.name}: {world_entry.get('node')} != {spec['node']}")
                world_entry["size_px"] = [info["width"], info["height"]]
                world_entry["format"] = "KTX2 UASTC with Zstandard supercompression, sRGB"

        source_file = world_entry.get("source_file")
        if isinstance(source_file, str):
            source_path = REPO_ROOT / source_file
            if not source_path.is_file():
                errors.append(f"MISSING world source asset {source_file}")
            elif source_path.suffix == ".png":
                with Image.open(source_path) as im:
                    source_size = list(im.size)
                    source_mode = im.mode
                spec = WORLD_LIGHTMAPS.get(source_path.stem)
                if spec and (source_size != spec["size_px"] or source_mode != "RGB"):
                    errors.append(f"INVALID LIGHTMAP SOURCE {source_path.name}")

        compressed_file = world_entry.get("compressed_file")
        if isinstance(compressed_file, str) and compressed_file != entry["file"]:
            compressed_path = REPO_ROOT / compressed_file
            if not compressed_path.is_file():
                errors.append(f"MISSING compressed world asset {compressed_file}")
            else:
                compressed_info = inspect_ktx2(compressed_path.read_bytes(), compressed_path.name)
                spec = WORLD_LIGHTMAPS.get(compressed_path.stem)
                if spec is None or [compressed_info["width"], compressed_info["height"]] != spec["size_px"]:
                    errors.append(f"INVALID compressed lightmap dimensions: {compressed_path.name}")
                if compressed_info["model"] != 166 or compressed_info["transfer"] != TRANSFER_SRGB or compressed_info["supercompression"] != 2:
                    errors.append(f"INVALID compressed lightmap encoding: {compressed_path.name}")
                world_entry["compressed_bytes"] = compressed_path.stat().st_size
                world_entry["compressed_size_px"] = [compressed_info["width"], compressed_info["height"]]
        total_bytes += world_entry["bytes"]
        manifest["world"].append(world_entry)

    world_entries_by_stem = {
        Path(entry["file"]).stem: entry
        for entry in manifest["world"]
        if isinstance(entry, dict) and isinstance(entry.get("file"), str)
    }
    for lightmap_name in WORLD_LIGHTMAPS:
        entry = world_entries_by_stem.get(lightmap_name)
        if entry is None:
            errors.append(f"MISSING world lightmap manifest entry {lightmap_name}")
            continue
        if Path(entry["file"]).suffix != ".ktx2":
            errors.append(f"RUNTIME LIGHTMAP MUST USE KTX2: {lightmap_name}")
        if entry.get("source_file") is None or Path(str(entry["source_file"])).suffix != ".png":
            errors.append(f"MISSING PNG LIGHTMAP SOURCE: {lightmap_name}")
        if entry.get("compressed_file") != entry["file"]:
            errors.append(f"INVALID RUNTIME LIGHTMAP MAPPING: {lightmap_name}")

    wasm_path = REPO_ROOT / "public" / "wasm" / "project_duri_sim.wasm"
    if wasm_path.is_file():
        wasm_bytes = wasm_path.read_bytes()
        if not wasm_bytes.startswith(b"\x00asm"):
            errors.append("INVALID WASM magic: public/wasm/project_duri_sim.wasm")
        manifest["wasm"].append({
            "file": str(wasm_path.relative_to(REPO_ROOT)).replace("\\", "/"),
            "bytes": len(wasm_bytes),
            "role": "Rust gameplay simulation",
        })
        total_bytes += len(wasm_bytes)

    # Summary check
    manifest["summary"] = {
        "total_characters": len(manifest["characters"]),
        "total_props": len(manifest["props"]),
        "total_sfx": len(manifest["sfx"]),
        "total_textures": len(manifest["textures"]),
        "total_shop_icons": len(manifest["ui"]),
        "total_pwa_icons": len(manifest["icons"]),
        "total_world_assets": len(manifest["world"]),
        "total_wasm_modules": len(manifest["wasm"]),
        "total_bytes": total_bytes,
        "total_mb": round(total_bytes / (1024 * 1024), 2),
        "mobile_15mb_budget_ok": total_bytes < 15 * 1024 * 1024,
        "errors": errors,
    }

    if total_bytes >= 15 * 1024 * 1024:
        errors.append(f"INITIAL DOWNLOAD OVER BUDGET: {total_bytes} >= 15728640 bytes")
        manifest["summary"]["errors"] = errors

    (BLOCK1_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest["summary"], indent=2))
    if errors:
        print("ERRORS:")
        for e in errors:
            print("  -", e)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
