import csv
import math
import statistics
from pathlib import Path


LIMITS_METERS = {
    "absolute_position": 2.0,
    "hero_geometry": 0.5,
    "streets": 1.5,
    "walkable_elevation": 0.15,
    "roof_elevation": 0.5,
}


def read_samples(path: Path) -> dict[str, list[dict]]:
    groups = {gate: [] for gate in LIMITS_METERS}
    sample_ids = set()
    with path.open(encoding="utf-8", newline="") as source:
        reader = csv.DictReader(source)
        required = {"gate", "feature_id", "sample_id", "residual_m", "combined_uncertainty_m"}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError("Residual CSV is missing required columns")
        for row in reader:
            gate = row["gate"]
            feature = (row["feature_id"] or "").strip()
            sample = (row["sample_id"] or "").strip()
            if gate not in groups or not feature or not sample or sample in sample_ids:
                raise ValueError(f"Invalid or duplicate residual sample ID: {sample!r}")
            sample_ids.add(sample)
            residual = float(row["residual_m"])
            uncertainty = float(row["combined_uncertainty_m"])
            if not all(math.isfinite(value) and value >= 0 for value in (residual, uncertainty)):
                raise ValueError(f"Invalid residual or uncertainty: {sample}")
            groups[gate].append({"feature_id": feature, "residual_m": residual, "uncertainty_m": uncertainty})
    return groups


def summarize(samples: list[dict], limit: float) -> dict:
    if not samples:
        return {"count": 0, "limit_m": limit, "status": "unknown"}
    values = sorted(row["residual_m"] for row in samples)
    worst = max(samples, key=lambda row: row["residual_m"] + row["uncertainty_m"])
    conservative_max = worst["residual_m"] + worst["uncertainty_m"]
    status = "pass"
    if values[-1] > limit:
        status = "outside_tolerance"
    elif conservative_max > limit:
        status = "insufficient_precision"
    return {
        "count": len(values),
        "features": len({row["feature_id"] for row in samples}),
        "limit_m": limit,
        "median_m": statistics.median(values),
        "rmse_m": math.sqrt(statistics.mean(value * value for value in values)),
        "p95_m": values[math.ceil(.95 * len(values)) - 1],
        "max_m": values[-1],
        "max_residual_plus_uncertainty_m": conservative_max,
        "worst_conservative_feature": worst["feature_id"],
        "worst_conservative_uncertainty_m": worst["uncertainty_m"],
        "status": status,
    }


def residual_report(path: Path) -> dict:
    groups = read_samples(path)
    return {gate: summarize(samples, LIMITS_METERS[gate]) for gate, samples in groups.items()}
