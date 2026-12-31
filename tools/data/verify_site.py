import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from site_baseline import (
    LEGACY_WORLD_SHA256,
    PINNED_INPUTS,
    PINNED_RELEASE,
    PINNED_REVISION,
    compare_hashes,
    historical_court_diagnostic,
    historical_road_diagnostic,
    segment_distance,
    sha256,
)
from site_glb import check_locked_court, read_glb, scene_positions, scene_road_triangles, xz_bounds
from site_residuals import residual_report
from site_surface_parity import TriangleIndex, compare_surfaces, report_centerline_coverage


SITE_ASSET_PATH = "assets/site-candidate"
LEGACY_CHUNKS_PATH = "assets/district/campsite/spatial-chunks.v1.json"
EVIDENCE_GATES = {
    "absolute_position": "Authorized controls, withheld checkpoints and two independent baselines",
    "hero_geometry": "Matched cafe and court controls, resolved landmark identity and owner decision",
    "streets": "Observed widths, corresponding junctions, curbs and housing inventory",
    "vertical": "Named datum and independent measured profiles and breaklines",
    "visual": "Authorized calibrated captures and a local reviewer verdict",
    "coverage": "Approved camp boundary and independent feature inventory",
    "devices": "Cold and warm Android, tablet and desktop profiles and gameplay replays",
}


def load_json(path: Path) -> dict:
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return document


def check_glb(path: Path, site_hash: str, descriptor: dict, road_node: str, roads: list) -> dict:
    doc, binary = read_glb(path)
    if doc.get("extras", {}).get("site_hash") != site_hash:
        raise ValueError(f"GLB site hash mismatch: {path}")
    size = path.stat().st_size
    report = {"bytes": size, "sha256": sha256(path)}
    if size != descriptor["assetBytes"]:
        raise ValueError(f"GLB length mismatch: {path}")
    triangles = list(scene_road_triangles(doc, binary, {road_node}))
    roads.extend(triangles)
    report["roadTriangles"] = len(triangles)
    if road_node == "district_site_roads":
        actual = xz_bounds(scene_positions(doc, binary))
        for key, measured in actual.items():
            expected = descriptor["bounds"][key]
            if not math.isfinite(expected) or abs(measured - expected) > .02:
                raise ValueError(f"GLB bounds differ from district index by more than 0.02 m: {path}")
        report["actualBounds"] = actual
    return report


def chunk_index(manifest: dict) -> dict:
    chunks = manifest["chunks"]
    indexed = {chunk["id"]: chunk for chunk in chunks}
    if not indexed or len(indexed) != len(chunks):
        raise ValueError("Expected nonempty chunk manifest with unique IDs")
    return indexed


def bun_command(script_name: str, *arguments: str | Path) -> list[str]:
    executable = os.environ.get("SYSTEM_BUN") or shutil.which("bun")
    if not executable:
        raise FileNotFoundError("Bun is required to run the site verification scripts")
    script = Path(__file__).with_name(script_name)
    return [executable, str(script), *(str(argument) for argument in arguments)]


def verify_ledger(path: Path, site_hash: str) -> dict:
    ledger = load_json(path)
    features = ledger.get("features")
    if ledger.get("site_hash") != site_hash or not isinstance(features, list) or not features:
        raise ValueError("Candidate feature ledger is missing features or has a stale hash")
    dispositions: dict[str, int] = {state: 0 for state in ("imported", "clipped", "excluded", "visible")}
    identifiers: set[str] = set()
    for index, feature in enumerate(features):
        if not isinstance(feature, dict):
            raise ValueError(f"Candidate feature ledger entry {index} is not an object")
        identifier = feature.get("id")
        state = feature.get("status")
        reason = feature.get("reason")
        source = feature.get("source")
        if not isinstance(identifier, str) or not identifier.strip() or identifier in identifiers:
            raise ValueError(f"Candidate feature ledger entry {index} has a missing or duplicate ID")
        if not isinstance(state, str) or state not in dispositions:
            raise ValueError(f"Candidate feature ledger entry {identifier} has an invalid disposition")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"Candidate feature ledger entry {identifier} has no disposition reason")
        if not isinstance(source, str) or not source.strip():
            raise ValueError(f"Candidate feature ledger entry {identifier} has no source")
        identifiers.add(identifier)
        dispositions[state] += 1
    omissions = ledger.get("omissions")
    width_mismatches = ledger.get("width_mismatches")
    if not isinstance(omissions, list) or any(
        not isinstance(omission, dict)
        or not isinstance(omission.get("id"), str)
        or not omission["id"].strip()
        or not isinstance(omission.get("reason"), str)
        or not omission["reason"].strip()
        for omission in omissions
    ):
        raise ValueError("Candidate feature ledger has an omission without an ID and reason")
    if not isinstance(width_mismatches, list):
        raise ValueError("Candidate feature ledger has no width mismatch list")
    return {
        "sha256": sha256(path),
        "features": len(features),
        "dispositions": dispositions,
        "width_mismatches": width_mismatches,
        "omissions": omissions,
    }


def verify_chunks(public: Path, manifest: dict, site_hash: str, report: dict, roads: list) -> list[Path]:
    legacy = chunk_index(load_json(ROOT / "public" / LEGACY_CHUNKS_PATH))
    candidate = chunk_index(manifest)
    missing_candidate_chunks = sorted(legacy.keys() - candidate.keys())
    report["missing_candidate_chunks"] = missing_candidate_chunks
    report["errors"].extend(
        f"Candidate manifest is missing legacy chunk {chunk_id} without a feature-level disposition"
        for chunk_id in missing_candidate_chunks
    )
    paths, comparisons = [], []
    for chunk_id in sorted(legacy.keys() | candidate.keys()):
        current = candidate.get(chunk_id)
        comparison = {"id": chunk_id, "legacy": legacy.get(chunk_id), "candidate": current}
        if current:
            url = current["url"]
            if not url.startswith(f"/{SITE_ASSET_PATH}/chunks/") or ".." in Path(url).parts:
                raise ValueError(f"Unexpected chunk URL: {url}")
            path = public / url.lstrip("/")
            comparison.update(check_glb(path, site_hash, current, "district_site_roads", roads))
            paths.append(path)
        comparisons.append(comparison)
    report["chunks"] = comparisons
    return paths


def verify_candidate(public: Path, report: dict, compressed: bool) -> None:
    root = public / SITE_ASSET_PATH
    manifest = load_json(root / "spatial-chunks.v1.json")
    site_hash = manifest["site_hash"]
    if not re.fullmatch("[0-9a-f]{64}", site_hash):
        raise ValueError("Invalid candidate site hash")
    report["site_hash"] = site_hash
    report["district_manifest_sha256"] = sha256(root / "spatial-chunks.v1.json")
    world, = manifest["world"]
    if world.get("url") != f"/{SITE_ASSET_PATH}/block1.glb":
        raise ValueError("Unexpected Block 1 world URL")
    roads = []
    report["world"] = check_glb(root / "block1.glb", site_hash, world, "site_candidate_roads", roads)
    paths = verify_chunks(public, manifest, site_hash, report, roads)
    legacy_hash = sha256(root / "legacy-block1.glb")
    if legacy_hash != LEGACY_WORLD_SHA256:
        raise ValueError("Legacy comparison GLB differs from the pinned audit snapshot")
    report["legacy_comparison_sha256"] = legacy_hash
    report["locked_court_geometry"] = check_locked_court(*read_glb(root / "block1.glb"))
    ledger_path = root / "ledger.json"
    report["ledger"] = verify_ledger(ledger_path, site_hash)
    verify_road_geometry(root, report, site_hash, roads, paths[0] if compressed else None)


def verify_road_geometry(root: Path, report: dict, site_hash: str, roads: list, compressed_chunk: Path | None) -> None:
    from site_roads import compile_site_roads

    sys.path.insert(0, str(ROOT / "tools" / "assets"))
    from site_candidate_roads import compile_road_render_plan

    wasm = root / "project_duri_sim.wasm"
    wasm_bytes = wasm.stat().st_size
    compiled = compile_site_roads()
    if compiled["site_hash"] != site_hash:
        raise ValueError("Candidate site hash differs from pinned source compilation")
    render_plan = compile_road_render_plan()
    if render_plan.site_hash != site_hash:
        raise ValueError("Candidate site hash differs from pinned road render plan")
    expected_triangles = list(render_plan.block1_triangles + render_plan.district_triangles)
    expected_surface = [{"id": "render-plan-union", "triangles": expected_triangles}]
    wasm_probes = []
    record_road_parity(report, expected_surface, roads, wasm_probes, expected_vertices_f32=True)
    report["candidate_expected_surface"] = {
        "source": "render-plan union with f32 vertices",
        "block1_triangles": len(render_plan.block1_triangles),
        "district_triangles": len(render_plan.district_triangles),
    }
    command = bun_command("verify_site_bundle.ts", wasm, site_hash)
    if compressed_chunk is not None:
        command.extend((str(wasm), str(compressed_chunk)))
    checked = subprocess.run(command, capture_output=True, text=True, input=json.dumps(wasm_probes))
    if checked.returncode:
        raise ValueError(checked.stderr.strip())
    report["wasm"] = {"sha256": sha256(wasm), "bytes": wasm_bytes}
    report["wasm_walkability"] = json.loads(checked.stdout)
    if report["wasm_walkability"]["mismatchCount"]:
        report["errors"].append("Candidate WASM and exported road walkability probes disagree")
    report["sidecar_comparison"] = "passed" if compressed_chunk is not None else "not requested"
    record_road_replay(report, compiled["edges"], wasm)


def record_road_parity(
    report: dict,
    edges: list,
    triangles: list,
    wasm_probes: list | None = None,
    expected_vertices_f32: bool = False,
) -> None:
    result = compare_surfaces(edges, triangles, wasm_probes, expected_vertices_f32)
    report["road_surface_parity"] = result
    if result["mismatches"]:
        report["errors"].append("Compiled and rendered road surface probes disagree")
    if result["overlap_probes"]:
        report["errors"].append("Rendered road surfaces overlap near sampled boundaries")


def get_itinerary() -> dict:
    from export_campsite_route import local_campsite_routes

    to_gate, to_court, *_ = local_campsite_routes()
    return {"cafe_to_gate3": to_gate, "gate3_to_court_approach": to_court}


def replay_fixture(itinerary: dict, roads: list, boundaries: list) -> dict:
    indexed = TriangleIndex(roads)
    segments = (segment for points in itinerary.values() for segment in zip(points, points[1:]))
    for index, (start, end) in enumerate(segments):
        dx, dz = end[0] - start[0], end[1] - start[1]
        length = math.hypot(dx, dz)
        x, z = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2
        if length < 8.0 or (-40 < x < 170 and -100 < z < 40):
            continue
        for sign in (1, -1):
            direction = (-sign * dz / length, sign * dx / length)
            probes = [(x + direction[0] * .3 * step, z + direction[1] * .3 * step) for step in range(9)]
            if all(indexed.contains(point) and min(
                segment_distance(point, (ax, az), (bx, bz)) for ax, az, bx, bz in boundaries
            ) >= .40 for point in probes):
                return {"segment_index": index, "fraction": 128, "steps": 32, "distance_m": 2.4,
                        "position": (x, z), "direction": direction}
    raise ValueError("No mapped road supports the 2.4 m lateral replay")


def record_road_replay(report: dict, edges: list, candidate_wasm: Path | None) -> None:
    from road_boundaries import exterior_segments, normalized_triangles

    fixture = replay_fixture(get_itinerary(), normalized_triangles(edges), exterior_segments(edges))
    legacy = ROOT / "public" / "wasm" / "project_duri_sim.wasm"
    bundles = [("legacy", legacy)]
    if candidate_wasm is not None:
        bundles.append(("candidate", candidate_wasm))
    results = {}
    for name, wasm in bundles:
        command = bun_command("site_road_replay.ts", wasm, name)
        run = subprocess.run(command, input=json.dumps(fixture), capture_output=True, text=True)
        if run.returncode:
            raise ValueError(run.stderr.strip())
        result = json.loads(run.stdout)
        results[name] = result
        if result["startErrorMeters"] > .02:
            report["errors"].append(f"{name} road replay did not resume at the expected location")
    if abs(results["legacy"]["movedMeters"] - 1.62) > .05:
        report["errors"].append("Legacy road replay did not reproduce the expected 1.62 m radius-adjusted limit")
    if "candidate" in results and abs(results["candidate"]["movedMeters"] - fixture["distance_m"]) > .02:
        report["errors"].append("Candidate road replay differs from its intended lateral movement by more than 0.02 m")
    report["road_replay"] = results


def verify_geometry_plan(report: dict) -> None:
    sys.path.insert(0, str(ROOT / "tools" / "assets"))
    from road_boundaries import exterior_segments
    from site_candidate_roads import compile_road_render_plan
    from site_roads import compile_site_roads

    compiled = compile_site_roads()
    plan = compile_road_render_plan()
    if compiled["site_hash"] != plan.site_hash:
        raise ValueError("Road render plan differs from pinned source compilation")
    report["site_hash"] = plan.site_hash
    boundaries = exterior_segments(compiled["edges"])
    report["road_plan"] = {
        "source_ways": len(compiled["edges"]),
        "block1_triangles": len(plan.block1_triangles),
        "district_triangles": len(plan.district_triangles),
        "exterior_segments": len(boundaries),
    }
    roads = list(plan.block1_triangles + plan.district_triangles)
    record_road_parity(report, compiled["edges"], roads)
    report["itinerary_centerline"] = report_centerline_coverage(roads, get_itinerary())
    index = TriangleIndex(roads)
    report["gameplay_marker_distance_to_road_m"] = {
        marker: 0.0 if index.contains(point) else min(
            segment_distance(point, (ax, az), (bx, bz)) for ax, az, bx, bz in boundaries
        )
        for marker, point in {"spawn": (0.0, 0.0), "bell": (108.83438, -49.454613)}.items()
    }
    record_road_replay(report, compiled["edges"], None)


def verify_release(report: dict, evidence_path: Path | None, residuals_path: Path | None) -> None:
    if evidence_path is None or residuals_path is None:
        report["errors"].extend(f"Release evidence pending: {gate}" for gate in EVIDENCE_GATES)
        return
    evidence = load_json(evidence_path)
    date.fromisoformat(evidence["date"])
    if not evidence["extent"].strip():
        raise ValueError("Release evidence needs a named extent")
    expected = {
        "site_hash": report["site_hash"],
        "world_sha256": report["world"]["sha256"],
        "district_manifest_sha256": report["district_manifest_sha256"],
        "wasm_sha256": report["wasm"]["sha256"],
        "residuals_sha256": sha256(residuals_path),
    }
    if any(evidence.get(key) != value for key, value in expected.items()):
        raise ValueError("Release evidence is bound to a different candidate or residual set")
    for gate in EVIDENCE_GATES:
        verdict = evidence["gates"].get(gate, {})
        if verdict.get("status") != "pass" or not verdict.get("reviewer") or not verdict.get("reference"):
            report["errors"].append(f"Release evidence pending: {gate}")
    for gate, result in report["residuals"].items():
        if result["status"] != "pass":
            report["errors"].append(f"Release residuals do not pass: {gate}")
    if not report["errors"]:
        report["site_certification"] = {"extent": evidence["extent"], "date": evidence["date"]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", required=True, choices=("baseline", "geometry", "candidate", "release"))
    parser.add_argument("--public-root", type=Path, default=ROOT / "public")
    parser.add_argument("--require-compressed", action="store_true")
    parser.add_argument("--residuals", type=Path)
    parser.add_argument("--release-evidence", type=Path)
    args = parser.parse_args()

    report = {"mode": args.mode, "baseline_revision": PINNED_REVISION, "errors": []}
    report["inputs"] = compare_hashes(ROOT, PINNED_INPUTS)
    report["baseline_release_assets"] = compare_hashes(ROOT, PINNED_RELEASE)
    for records in (report["inputs"], report["baseline_release_assets"]):
        report["errors"].extend(f"Pinned hash mismatch: {path}" for path, row in records.items() if not row["matches"])

    report["site_certification"] = "pending"
    report["required_evidence"] = EVIDENCE_GATES
    try:
        features = load_json(ROOT / next(iter(PINNED_INPUTS)))["features"]
        report["historical_road"] = historical_road_diagnostic(features)
        report["historical_court"] = historical_court_diagnostic(features)
        for diagnostic in ("historical_road", "historical_court"):
            if not report[diagnostic]["matches"]:
                report["errors"].append(f"Frozen diagnostic changed: {diagnostic}")
        if args.residuals:
            report["residuals"] = residual_report(args.residuals)
            report["errors"].extend(
                f"Residual gate {gate}: {row['status']}" for gate, row in report["residuals"].items()
                if row["status"] in {"outside_tolerance", "insufficient_precision"}
            )
        if args.mode == "geometry":
            verify_geometry_plan(report)
        if args.mode in {"candidate", "release"}:
            verify_candidate(args.public_root, report, args.require_compressed or args.mode == "release")
        if args.mode == "release":
            verify_release(report, args.release_evidence, args.residuals)
    except (OSError, ValueError, KeyError, TypeError, StopIteration, IndexError, ImportError) as error:
        report["errors"].append(str(error))

    report["result"] = "fail" if report["errors"] else "pass"
    print(json.dumps(report, indent=2))
    return int(bool(report["errors"]))


if __name__ == "__main__":
    sys.exit(main())
