import json
import math
import struct
from pathlib import Path
from typing import Iterator


IDENTITY = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0,
            0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0)


def read_glb(path: Path) -> tuple[dict, bytes]:
    raw = path.read_bytes()
    if len(raw) < 28:
        raise ValueError(f"Truncated GLB header: {path}")
    magic, version, size, json_size, chunk_type = struct.unpack_from("<4sIII4s", raw)
    if (magic, version, size, chunk_type) != (b"glTF", 2, len(raw), b"JSON"):
        raise ValueError(f"Invalid GLB header: {path}")
    end_json = 20 + json_size
    if json_size == 0 or end_json + 8 > size:
        raise ValueError(f"Invalid GLB JSON length: {path}")
    bin_size, bin_type = struct.unpack_from("<I4s", raw, end_json)
    if bin_type != b"BIN\0" or end_json + 8 + bin_size != size:
        raise ValueError(f"Invalid GLB binary chunk: {path}")
    document = json.loads(raw[20:end_json])
    if not isinstance(document, dict):
        raise ValueError(f"Expected GLB JSON object: {path}")
    return document, raw[end_json + 8:]


def compose(parent: tuple, local: tuple) -> tuple:
    return tuple(
        sum(parent[4 * index + row] * local[4 * column + index] for index in range(4))
        for column in range(4) for row in range(4)
    )


def node_matrix(node: dict) -> tuple:
    if "matrix" in node:
        matrix = tuple(node["matrix"])
        if len(matrix) != 16:
            raise ValueError("Invalid glTF node matrix")
        return matrix
    x, y, z, w = node.get("rotation", (0, 0, 0, 1))
    sx, sy, sz = node.get("scale", (1, 1, 1))
    tx, ty, tz = node.get("translation", (0, 0, 0))
    return (
        sx * (1 - 2 * (y * y + z * z)), sx * 2 * (x * y + z * w), sx * 2 * (x * z - y * w), 0,
        sy * 2 * (x * y - z * w), sy * (1 - 2 * (x * x + z * z)), sy * 2 * (y * z + x * w), 0,
        sz * 2 * (x * z + y * w), sz * 2 * (y * z - x * w), sz * (1 - 2 * (x * x + y * y)), 0,
        tx, ty, tz, 1,
    )


def scene_nodes(doc: dict) -> Iterator[tuple[dict, tuple]]:
    roots = doc["scenes"][doc.get("scene", 0)]["nodes"]
    pending = [(node, IDENTITY) for node in roots]
    visited = set()
    while pending:
        index, parent = pending.pop()
        if index in visited:
            raise ValueError(f"Repeated glTF node {index}")
        visited.add(index)
        node = doc["nodes"][index]
        world = compose(parent, node_matrix(node))
        yield node, world
        pending.extend((child, world) for child in node.get("children", []))


def unpack_accessor(doc: dict, binary: bytes, accessor_index: int, layout: str) -> Iterator[tuple]:
    accessor = doc["accessors"][accessor_index]
    view = doc["bufferViews"][accessor["bufferView"]]
    fmt = struct.Struct(layout)
    if "sparse" in accessor or view.get("buffer", 0) != 0 or view.get("extensions"):
        raise ValueError("Candidate verification expects a raw, embedded buffer view")
    stride = view.get("byteStride", fmt.size)
    start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    stop = view.get("byteOffset", 0) + view["byteLength"]
    count = accessor["count"]
    if stride < fmt.size or count < 1 or start < 0 or start + (count - 1) * stride + fmt.size > min(stop, len(binary)):
        raise ValueError("Candidate accessor exceeds its binary view")
    for offset in range(start, start + count * stride, stride):
        yield fmt.unpack_from(binary, offset)


def transformed_positions(doc: dict, binary: bytes, primitive: dict, matrix: tuple) -> Iterator[tuple]:
    accessor_index = primitive["attributes"]["POSITION"]
    accessor = doc["accessors"][accessor_index]
    if (accessor["type"], accessor["componentType"]) != ("VEC3", 5126):
        raise ValueError("Candidate verification expects raw float32 positions")
    for x, y, z in unpack_accessor(doc, binary, accessor_index, "<3f"):
        yield tuple(matrix[row] * x + matrix[4 + row] * y + matrix[8 + row] * z + matrix[12 + row]
                    for row in range(3))


def scene_primitives(doc: dict, mesh_names: set[str] | None) -> Iterator[tuple[dict, tuple]]:
    for node, matrix in scene_nodes(doc):
        if "mesh" not in node or (mesh_names is not None and node.get("name") not in mesh_names):
            continue
        if "EXT_mesh_gpu_instancing" in node.get("extensions", {}):
            raise ValueError("Candidate verification expects explicit positions for audited meshes")
        for primitive in doc["meshes"][node["mesh"]]["primitives"]:
            yield primitive, matrix


def scene_positions(doc: dict, binary: bytes, mesh_names: set[str] | None = None) -> Iterator[tuple]:
    for primitive, matrix in scene_primitives(doc, mesh_names):
        yield from transformed_positions(doc, binary, primitive, matrix)


def triangle_indices(doc: dict, binary: bytes, primitive: dict, count: int) -> Iterator[int]:
    if primitive.get("mode", 4) != 4:
        raise ValueError("Expected triangle primitive in candidate road")
    if "indices" not in primitive:
        yield from range(count)
        return
    accessor_index = primitive["indices"]
    accessor = doc["accessors"][accessor_index]
    layout = {5121: "<B", 5123: "<H", 5125: "<I"}.get(accessor["componentType"])
    if accessor["type"] != "SCALAR" or layout is None:
        raise ValueError("Invalid index accessor in candidate road")
    for (index,) in unpack_accessor(doc, binary, accessor_index, layout):
        yield index


def scene_road_triangles(doc: dict, binary: bytes, mesh_names: set[str]) -> Iterator[tuple]:
    for primitive, matrix in scene_primitives(doc, mesh_names):
        positions = [(x, z) for x, _, z in transformed_positions(doc, binary, primitive, matrix)]
        indices = triangle_indices(doc, binary, primitive, len(positions))
        for a, b, c in zip(indices, indices, indices, strict=True):
            first, second, third = positions[a], positions[b], positions[c]
            winding = ((second[0] - first[0]) * (third[1] - first[1])
                       - (second[1] - first[1]) * (third[0] - first[0]))
            if winding > 1e-8:
                raise ValueError("Candidate road is back-face culled from above")
            yield first, second, third


def xz_bounds(points: Iterator[tuple]) -> dict:
    min_x = min_z = math.inf
    max_x = max_z = -math.inf
    for x, y, z in points:
        if not all(math.isfinite(value) for value in (x, y, z)):
            raise ValueError("Non-finite exported position")
        min_x, max_x = min(min_x, x), max(max_x, x)
        min_z, max_z = min(min_z, z), max(max_z, z)
    if not math.isfinite(min_x):
        raise ValueError("No inspected vertices in candidate GLB")
    return {"minX": min_x, "maxX": max_x, "minZ": min_z, "maxZ": max_z}


def check_locked_court(doc: dict, binary: bytes) -> dict:
    expected = {
        "basketball_court": {"minX": 110.2, "maxX": 144.2, "minZ": -68.8, "maxZ": -46.8},
        "court_markings": {"minX": 113.15, "maxX": 141.25, "minZ": -65.5, "maxZ": -50.1},
    }
    observed = {}
    for mesh, bounds in expected.items():
        actual = xz_bounds(scene_positions(doc, binary, {mesh}))
        if any(abs(actual[axis] - bounds[axis]) > .02 for axis in bounds):
            raise ValueError(f"Exported {mesh} differs from the locked court frame by more than 0.02 m")
        observed[mesh] = actual
    return observed
