from __future__ import annotations

import argparse
import collections
import json
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BLOCK1_DIR = REPO_ROOT / "public" / "assets" / "block1"
KTX2_IDENTIFIER = b"\xabKTX 20\xbb\r\n\x1a\n"
MESHOPT_EXTENSION = "EXT_meshopt_compression"
BASIS_EXTENSION = "KHR_texture_basisu"
SPECIAL_UASTC_COLOR_IMAGES = {"stucco_cafe_albedo"}
TEXTURE_CLASS_MODELS = {"color": 163, "normal": 166, "attrib": 166}
TRANSFER_SRGB = 2
TRANSFER_LINEAR = 1


def tool_path(environment_name: str, command_name: str) -> Path:
    configured = os.environ.get(environment_name)
    path = Path(configured) if configured else Path(shutil.which(command_name) or "")
    if not str(path) or not path.is_file():
        raise RuntimeError(f"{environment_name} or {command_name} must name an installed tool")
    return path.resolve()


def read_glb(path: Path) -> tuple[bytes, dict, bytes]:
    raw = path.read_bytes()
    if len(raw) < 28:
        raise ValueError(f"{path.name}: GLB is too small")
    magic, version, total_length = struct.unpack_from("<III", raw, 0)
    if magic != 0x46546C67 or version != 2 or total_length != len(raw):
        raise ValueError(f"{path.name}: invalid GLB header")
    json_length, json_type = struct.unpack_from("<II", raw, 12)
    if json_type != 0x4E4F534A or json_length % 4:
        raise ValueError(f"{path.name}: invalid JSON chunk")
    gltf = json.loads(raw[20:20 + json_length].decode("utf-8"))
    bin_offset = 20 + json_length
    bin_length, bin_type = struct.unpack_from("<II", raw, bin_offset)
    if bin_type != 0x004E4942 or bin_length % 4 or bin_offset + 8 + bin_length != len(raw):
        raise ValueError(f"{path.name}: invalid BIN chunk")
    return raw, gltf, raw[bin_offset + 8:bin_offset + 8 + bin_length]


def write_glb(path: Path, gltf: dict, binary: bytes) -> None:
    gltf["buffers"][0]["byteLength"] = len(binary)
    json_chunk = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    json_chunk += b" " * ((-len(json_chunk)) % 4)
    binary += b"\0" * ((-len(binary)) % 4)
    total_length = 12 + 8 + len(json_chunk) + 8 + len(binary)
    header = struct.pack("<III", 0x46546C67, 2, total_length)
    path.write_bytes(header + struct.pack("<II", len(json_chunk), 0x4E4F534A) + json_chunk + struct.pack("<II", len(binary), 0x004E4942) + binary)


def image_payload(gltf: dict, binary: bytes, image: dict) -> bytes:
    view_index = image.get("bufferView")
    if not isinstance(view_index, int) or not 0 <= view_index < len(gltf.get("bufferViews", [])):
        raise ValueError(f"image {image.get('name', '<unnamed>')}: missing bufferView")
    view = gltf["bufferViews"][view_index]
    if MESHOPT_EXTENSION in view.get("extensions", {}):
        raise ValueError(f"image {image.get('name', '<unnamed>')}: image view is meshopt-compressed")
    start = int(view.get("byteOffset", 0))
    end = start + int(view["byteLength"])
    if start < 0 or end > len(binary):
        raise ValueError(f"image {image.get('name', '<unnamed>')}: bufferView exceeds BIN chunk")
    return binary[start:end]


def inspect_ktx2(data: bytes, label: str) -> dict:
    if len(data) < 80 or not data.startswith(KTX2_IDENTIFIER):
        raise ValueError(f"{label}: invalid KTX2 identifier or header")
    width, height = struct.unpack_from("<II", data, 20)
    level_count, supercompression = struct.unpack_from("<II", data, 40)
    dfd_offset, dfd_length = struct.unpack_from("<II", data, 48)
    if width <= 0 or height <= 0 or level_count <= 0 or dfd_length < 16:
        raise ValueError(f"{label}: invalid KTX2 dimensions or DFD")
    if dfd_offset + dfd_length > len(data):
        raise ValueError(f"{label}: DFD exceeds KTX2 file")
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


def texture_classes(gltf: dict) -> dict[int, set[str]]:
    classes: dict[int, set[str]] = collections.defaultdict(set)

    def add(info: dict | None, texture_class: str) -> None:
        if not info or not isinstance(info.get("index"), int):
            return
        texture_index = info["index"]
        if not 0 <= texture_index < len(gltf.get("textures", [])):
            raise ValueError("material texture index is out of range")
        source = texture_source(gltf["textures"][texture_index])
        if source is None or not 0 <= source < len(gltf.get("images", [])):
            raise ValueError("material texture image source is out of range")
        classes[source].add(texture_class)

    for material in gltf.get("materials", []):
        pbr = material.get("pbrMetallicRoughness", {})
        add(pbr.get("baseColorTexture"), "color")
        add(pbr.get("metallicRoughnessTexture"), "attrib")
        add(material.get("normalTexture"), "normal")
        add(material.get("occlusionTexture"), "attrib")
        add(material.get("emissiveTexture"), "color")
    return classes


def texture_mode(image: dict, classes: set[str]) -> tuple[int, int]:
    if not classes:
        raise ValueError(f"image {image.get('name', '<unnamed>')}: no material texture use found")
    if "color" in classes and ("normal" in classes or "attrib" in classes):
        raise ValueError(f"image {image.get('name', '<unnamed>')}: mixed color and data texture use")
    if image.get("name") in SPECIAL_UASTC_COLOR_IMAGES:
        if classes != {"color"}:
            raise ValueError(f"image {image.get('name')}: unexpected texture classes {sorted(classes)}")
        return 166, TRANSFER_SRGB
    if "normal" in classes or "attrib" in classes:
        return 166, TRANSFER_LINEAR
    return 163, TRANSFER_SRGB


def named_values(gltf: dict, key: str) -> collections.Counter:
    return collections.Counter(entry["name"] for entry in gltf.get(key, []) if entry.get("name"))


def triangle_count(gltf: dict) -> int:
    accessors = gltf.get("accessors", [])
    triangles = 0
    for mesh in gltf.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            if primitive.get("mode", 4) != 4:
                raise ValueError("non-triangle primitive found in Block 1 asset")
            index = primitive.get("indices")
            count = accessors[index]["count"] if isinstance(index, int) else accessors[primitive["attributes"]["POSITION"]]["count"]
            if count % 3:
                raise ValueError("triangle primitive count is not divisible by three")
            triangles += count // 3
    return triangles


def uv1_contract(gltf: dict, target_name: str) -> tuple[int, bool]:
    nodes = gltf.get("nodes", [])
    meshes = gltf.get("meshes", [])
    target_indices = [index for index, node in enumerate(nodes) if node.get("name") == target_name]
    if not target_indices:
        return 0, False
    primitive_count = 0
    valid = True
    pending = list(target_indices)
    visited: set[int] = set()
    while pending:
        node_index = pending.pop()
        if node_index in visited or not 0 <= node_index < len(nodes):
            continue
        visited.add(node_index)
        node = nodes[node_index]
        mesh_index = node.get("mesh")
        if isinstance(mesh_index, int):
            if not 0 <= mesh_index < len(meshes):
                valid = False
            else:
                for primitive in meshes[mesh_index].get("primitives", []):
                    primitive_count += 1
                    attrs = primitive.get("attributes", {})
                    uv_index = attrs.get("TEXCOORD_1")
                    pos_index = attrs.get("POSITION")
                    accessors = gltf.get("accessors", [])
                    if not isinstance(uv_index, int) or not isinstance(pos_index, int):
                        valid = False
                        continue
                    if not 0 <= uv_index < len(accessors) or not 0 <= pos_index < len(accessors):
                        valid = False
                        continue
                    uv = accessors[uv_index]
                    pos = accessors[pos_index]
                    if uv.get("type") != "VEC2" or uv.get("count") != pos.get("count"):
                        valid = False
        pending.extend(node.get("children", []))
    return primitive_count, bool(primitive_count and valid)


def validate_compressed_glb(path: Path, gltf: dict, binary: bytes) -> list[tuple[str, bytes]]:
    used = set(gltf.get("extensionsUsed", []))
    required = set(gltf.get("extensionsRequired", []))
    if MESHOPT_EXTENSION not in used or MESHOPT_EXTENSION not in required:
        raise ValueError(f"{path.name}: {MESHOPT_EXTENSION} must be used and required")
    if gltf.get("images") and (BASIS_EXTENSION not in used or BASIS_EXTENSION not in required):
        raise ValueError(f"{path.name}: {BASIS_EXTENSION} must be used and required")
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
        if buffer_index != 0 and not fallback:
            raise ValueError(f"{path.name}: unsupported buffer index in bufferView {index}")
        if start < 0 or length < 0 or start + length > int(buffers[buffer_index]["byteLength"]):
            raise ValueError(f"{path.name}: invalid bufferView {index} (buffer={buffer_index}, offset={start}, length={length})")
    classes = texture_classes(gltf)
    checked: list[tuple[str, bytes]] = []
    for texture in gltf.get("textures", []):
        source = texture_source(texture)
        if source is None or not 0 <= source < len(gltf.get("images", [])):
            raise ValueError(f"{path.name}: texture source is out of range")
    for index, image in enumerate(gltf.get("images", [])):
        if image.get("mimeType") != "image/ktx2":
            raise ValueError(f"{path.name}: image {image.get('name', index)} is not KTX2")
        data = image_payload(gltf, binary, image)
        info = inspect_ktx2(data, f"{path.name}:{image.get('name', index)}")
        expected_model, expected_transfer = texture_mode(image, classes.get(index, set()))
        if info["model"] != expected_model or info["transfer"] != expected_transfer:
            raise ValueError(f"{path.name}: wrong KTX2 class or transfer for {image.get('name', index)}")
        checked.append((f"{path.stem}-{index}.ktx2", data))
    return checked


def pack_named_glb(gltfpack: Path, source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    command = [
        str(gltfpack),
        "-cc",
        "-kn",
        "-km",
        "-ke",
        "-kv",
        "-vpf",
        "-vnf",
        "-vtf",
        "-tc",
        "color",
        "-tu",
        "normal,attrib",
        "-tq",
        "color",
        "8",
        "-tj",
        "1",
        "-i",
        str(source),
        "-o",
        str(destination),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"gltfpack failed for {source.name}: {result.stderr or result.stdout}")


def is_fully_compressed(path: Path) -> bool:
    _, gltf, _ = read_glb(path)
    used = set(gltf.get("extensionsUsed", []))
    required = set(gltf.get("extensionsRequired", []))
    images = gltf.get("images", [])
    return MESHOPT_EXTENSION in used and MESHOPT_EXTENSION in required and (not images or (BASIS_EXTENSION in used and BASIS_EXTENSION in required and all(image.get("mimeType") == "image/ktx2" for image in images)))


def encode_uastc(toktx: Path, source: Path, destination: Path) -> None:
    command = [
        str(toktx),
        "--upper_left_maps_to_s0t0",
        "--encode",
        "uastc",
        "--uastc_quality",
        "2",
        "--zcmp",
        "9",
        "--genmipmap",
        "--assign_oetf",
        "srgb",
        "--threads",
        "1",
        str(destination),
        str(source),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"toktx failed for {source.name}: {result.stderr or result.stdout}")


def make_special_world_albedo_uastc(toktx: Path, source: Path, compressed: Path, work_dir: Path) -> None:
    _, source_gltf, source_binary = read_glb(source)
    image = next((item for item in source_gltf.get("images", []) if item.get("name") == "stucco_cafe_albedo"), None)
    if not image or image.get("mimeType") != "image/png":
        raise ValueError("block1.glb must contain the source image stucco_cafe_albedo")
    png_path = work_dir / "stucco_cafe_albedo.png"
    png_path.write_bytes(image_payload(source_gltf, source_binary, image))
    ktx_path = work_dir / "stucco_cafe_albedo.ktx2"
    encode_uastc(toktx, png_path, ktx_path)
    replacement = ktx_path.read_bytes()
    inspect_ktx2(replacement, "stucco_cafe_albedo.ktx2")

    raw, gltf, binary = read_glb(compressed)
    image = next((item for item in gltf.get("images", []) if item.get("name") == "stucco_cafe_albedo"), None)
    if not image or image.get("mimeType") != "image/ktx2":
        raise ValueError("compressed block1.glb must retain the stucco_cafe_albedo image")
    current = inspect_ktx2(image_payload(gltf, binary, image), "compressed stucco_cafe_albedo")
    if current["model"] == 166 and current["transfer"] == TRANSFER_SRGB:
        return
    padding = (-len(binary)) % 4
    offset = len(binary) + padding
    binary = binary + b"\0" * padding + replacement
    image["bufferView"] = len(gltf.get("bufferViews", []))
    gltf.setdefault("bufferViews", []).append({"buffer": 0, "byteOffset": offset, "byteLength": len(replacement)})
    write_glb(compressed, gltf, binary)


def validate_named_contract(source: Path, candidate: Path) -> list[tuple[str, bytes]]:
    _, source_gltf, _ = read_glb(source)
    _, gltf, binary = read_glb(candidate)
    for key in ("nodes", "materials", "animations"):
        if named_values(source_gltf, key) != named_values(gltf, key):
            raise ValueError(f"{candidate.name}: named {key} changed during optimization")
    if triangle_count(source_gltf) != triangle_count(gltf):
        raise ValueError(f"{candidate.name}: triangle count changed during optimization")
    if candidate.name == "block1.glb":
        for target in ("cafe_shell", "basketball_court"):
            primitive_count, valid = uv1_contract(gltf, target)
            if not primitive_count or not valid:
                raise ValueError(f"{candidate.name}: missing TEXCOORD_1 under {target}")
    return validate_compressed_glb(candidate, gltf, binary)


def update_manifest(block_dir: Path, lightmap_outputs: dict[str, Path]) -> None:
    manifest_path = block_dir / "manifest.json"
    if not manifest_path.is_file():
        return
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for entry in manifest.get("world", []):
        if not isinstance(entry, dict):
            continue
        source_file = entry.get("source_file") or entry.get("file", "")
        filename = Path(str(source_file)).name
        if filename not in lightmap_outputs:
            continue
        source_path = REPO_ROOT / str(source_file)
        compressed_path = lightmap_outputs[filename]
        runtime_file = str(compressed_path.relative_to(REPO_ROOT)).replace("\\", "/")
        entry["source_file"] = str(source_file).replace("\\", "/")
        entry["source_bytes"] = source_path.stat().st_size if source_path.is_file() else entry.get("source_bytes")
        entry["file"] = runtime_file
        entry["bytes"] = compressed_path.stat().st_size
        entry["compressed_file"] = runtime_file
        entry["compressed_format"] = "KTX2 UASTC with Zstandard supercompression, sRGB"
        entry["format"] = entry["compressed_format"]
    manifest["compression"] = {
        "mesh": MESHOPT_EXTENSION,
        "texture": BASIS_EXTENSION,
        "color_textures": "ETC1S",
        "normal_and_attribute_textures": "UASTC",
        "uastc_color_images": sorted(SPECIAL_UASTC_COLOR_IMAGES),
        "lightmaps": "UASTC with Zstandard supercompression, sRGB",
        "lightmap_source_pngs_preserved": True,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_BLOCK1_DIR)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    input_dir = args.input_dir.resolve()
    output_dir = (args.output_dir or input_dir).resolve()
    if not input_dir.is_dir():
        raise FileNotFoundError(f"input asset directory does not exist: {input_dir}")
    gltfpack = tool_path("GLTFPACK", "gltfpack")
    toktx = tool_path("TOKTX", "toktx")
    ktx2check = tool_path("KTX2CHECK", "ktx2check")
    in_place = input_dir == output_dir
    if not in_place:
        existing = [output_dir / path.relative_to(input_dir) for path in input_dir.rglob("*.glb")]
        existing.extend(output_dir / f"{name}.ktx2" for name in ("cafe_lightmap", "court_lightmap"))
        if any(path.exists() for path in existing):
            raise FileExistsError(f"candidate output directory already contains asset outputs: {output_dir}")

    models = sorted(input_dir.rglob("*.glb"))
    if not models:
        raise FileNotFoundError(f"no GLB files found under {input_dir}")
    generated: list[tuple[Path, Path]] = []
    ktx_payloads: list[tuple[str, bytes]] = []
    lightmap_outputs: dict[str, Path] = {}
    source_bytes = 0
    compressed_bytes = 0

    with tempfile.TemporaryDirectory(prefix="project-duri-m4-") as temporary:
        work_dir = Path(temporary)
        candidate_root = work_dir / "assets"
        check_root = work_dir / "ktx2-check"
        check_root.mkdir()
        for source in models:
            relative = source.relative_to(input_dir)
            candidate = candidate_root / relative
            candidate.parent.mkdir(parents=True, exist_ok=True)
            source_is_compressed = is_fully_compressed(source)
            if source_is_compressed:
                shutil.copyfile(source, candidate)
            else:
                pack_named_glb(gltfpack, source, candidate)
            if relative.as_posix() == "block1.glb" and not source_is_compressed:
                make_special_world_albedo_uastc(toktx, source, candidate, work_dir)
            payloads = validate_named_contract(source, candidate)
            for label, payload in payloads:
                check_path = check_root / label
                if check_path.exists():
                    check_path = check_root / f"{candidate.stem}-{len(ktx_payloads)}.ktx2"
                check_path.write_bytes(payload)
                ktx_payloads.append((str(check_path), payload))
            generated.append((candidate, output_dir / relative))
            source_bytes += source.stat().st_size
            compressed_bytes += candidate.stat().st_size

        for name, dimensions in (("cafe_lightmap", (1024, 1024)), ("court_lightmap", (512, 512))):
            source = input_dir / f"{name}.png"
            if not source.is_file():
                raise FileNotFoundError(f"missing lightmap source: {source}")
            candidate = candidate_root / f"{name}.ktx2"
            encode_uastc(toktx, source, candidate)
            info = inspect_ktx2(candidate.read_bytes(), candidate.name)
            if (info["width"], info["height"]) != dimensions or info["model"] != 166 or info["transfer"] != TRANSFER_SRGB:
                raise ValueError(f"{candidate.name}: expected sRGB UASTC at {dimensions[0]}x{dimensions[1]}")
            check_path = check_root / candidate.name
            shutil.copyfile(candidate, check_path)
            ktx_payloads.append((str(check_path), check_path.read_bytes()))
            generated.append((candidate, output_dir / candidate.name))
            lightmap_outputs[source.name] = output_dir / candidate.name

        for start in range(0, len(ktx_payloads), 24):
            batch = [path for path, _ in ktx_payloads[start:start + 24]]
            result = subprocess.run([str(ktx2check), "--quiet", *batch], capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(f"ktx2check failed: {result.stderr or result.stdout}")

        output_dir.mkdir(parents=True, exist_ok=True)
        for source, destination in generated:
            destination.parent.mkdir(parents=True, exist_ok=True)
            if in_place:
                os.replace(source, destination)
            else:
                shutil.copyfile(source, destination)

    if in_place:
        update_manifest(output_dir, lightmap_outputs)
    print(f"compressed_glbs={len(models)}")
    print(f"glb_bytes_before={source_bytes}")
    print(f"glb_bytes_after={compressed_bytes}")
    print(f"glb_savings_bytes={source_bytes - compressed_bytes}")
    for name, path in lightmap_outputs.items():
        print(f"{name} -> {path.name} ({path.stat().st_size} bytes)")
    print(f"output_dir={output_dir}")


if __name__ == "__main__":
    main()
