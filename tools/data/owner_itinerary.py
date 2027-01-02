from __future__ import annotations

import copy
import math

from geo_to_local import wgs84_to_local_xz


ROUTE_IDS = (
    "cafe-to-gate-3-owner-foot",
    "gate-3-to-gate-4-owner-foot",
    "gate-4-to-wisma-antar-inferred-foot",
    "wisma-antar-to-cafe-owner-foot",
    "gate-3-to-court-owner-foot",
)
ENDPOINT_IDS = (
    "cafe-seating-owner-pin",
    "gate-3-owner-pin",
    "gate-4-owner-pin",
    "wisma-antar-owner-pin",
)


def _feature_index(document: dict) -> dict[str, dict]:
    features = document.get("features")
    if not isinstance(features, list):
        raise ValueError("geospatial reference has no feature list")
    indexed = {}
    for feature in features:
        if isinstance(feature, dict) and isinstance(feature.get("id"), str):
            indexed[feature["id"]] = feature
    return indexed


def _line_length(feature: dict) -> float:
    coordinates = feature.get("geometry", {}).get("coordinates", [])
    points = [wgs84_to_local_xz(float(point[1]), float(point[0])) for point in coordinates]
    if len(points) < 2:
        raise ValueError(f"owner route {feature.get('id')} has no line geometry")
    return sum(math.dist(first, second) for first, second in zip(points, points[1:]))


def _validate_route_pins(route_id: str, feature: dict, road_features: dict[str, dict]) -> None:
    properties = feature.get("properties", {})
    if properties.get("role") != "owner_itinerary_route" or properties.get("profile") != "foot":
        raise ValueError(f"owner route {route_id} is not a sourced walking route")
    distance = float(properties.get("source_geometry_length_m", math.nan))
    if not math.isfinite(distance) or abs(_line_length(feature) - distance) > 0.2:
        raise ValueError(f"owner route {route_id} does not match its recorded geometry length")
    way_ids = properties.get("osm_way_ids_in_route_order")
    way_feature_ids = properties.get("osm_route_way_feature_ids")
    if not isinstance(way_ids, list) or not isinstance(way_feature_ids, list) or not way_ids:
        raise ValueError(f"owner route {route_id} has no pinned OSM ways")
    referenced_ways = []
    for way_feature_id in way_feature_ids:
        way = road_features.get(way_feature_id)
        if way is None:
            raise ValueError(f"owner route {route_id} references a missing OSM way")
        referenced_ways.append(int(way["properties"]["osm_id"]))
    if referenced_ways != list(dict.fromkeys(int(value) for value in way_ids)):
        raise ValueError(f"owner route {route_id} has mismatched OSM way pins")
    offset = float(properties.get("max_route_to_osm_centerline_m", math.nan))
    expected_alignment = "mapped_osm_centerline_aligned" if offset <= 5.0 else "route_graph_vs_pinned_ways_unverified"
    if not math.isfinite(offset) or properties.get("alignment_status") != expected_alignment:
        raise ValueError(f"owner route {route_id} has inconsistent map alignment status")


def validate_owner_itinerary(document: dict) -> None:
    indexed = _feature_index(document)
    missing = [feature_id for feature_id in (*ROUTE_IDS, *ENDPOINT_IDS) if feature_id not in indexed]
    if missing:
        raise ValueError(f"owner itinerary is missing features: {missing}")
    road_features = {
        feature_id: feature
        for feature_id, feature in indexed.items()
        if feature.get("properties", {}).get("role") in (
            "osm_route_road_centerline",
            "owner_itinerary_osm_source_way",
        )
    }
    for route_id in ROUTE_IDS:
        _validate_route_pins(route_id, indexed[route_id], road_features)
    connector = indexed["gate-4-to-wisma-antar-inferred-foot"]["properties"]
    if connector.get("screenshot_reference") is not None or connector.get("evidence_status") != "router_inferred_connector_no_screenshot":
        raise ValueError("Gate 4-to-Wisma connector is not marked as inferred")
    court = indexed["gate-3-to-court-owner-foot"]["properties"]
    if court.get("court_entry_status") != "unverified_no_mapped_entrance":
        raise ValueError("court entrance uncertainty is missing")
    runtime_pairs = (
        ("cafe-to-gate-3-osm-pedestrian-route", "cafe-to-gate-3-owner-foot"),
        ("gate-3-to-merapi-court-osm-pedestrian-approach", "gate-3-to-court-owner-foot"),
    )
    for runtime_id, owner_id in runtime_pairs:
        runtime = indexed[runtime_id]["properties"]
        owner = indexed[owner_id]["properties"]
        matches = runtime.get("osm_way_ids_in_route_order") == owner.get("osm_way_ids_in_route_order")
        if runtime.get("owner_route_feature_id") != owner_id or runtime.get("owner_route_way_sequence_matches") is not matches:
            raise ValueError(f"runtime route {runtime_id} owner route comparison is stale")


def merge_owner_itinerary(document: dict, previous: dict) -> dict:
    previous_index = _feature_index(previous)
    existing = _feature_index(document)
    route_features = [copy.deepcopy(previous_index[route_id]) for route_id in ROUTE_IDS]
    endpoint_features = [copy.deepcopy(previous_index[feature_id]) for feature_id in ENDPOINT_IDS]
    road_features = []
    for route in route_features:
        properties = route["properties"]
        source_ids = properties["osm_route_way_feature_ids"]
        pinned_ways = [copy.deepcopy(previous_index[feature_id]) for feature_id in source_ids]
        aliases = []
        for way in pinned_ways:
            way_properties = way["properties"]
            alias = f"osm-owner-route-way-{way_properties['osm_id']}-v{way_properties['version']}"
            way["id"] = alias
            way_properties["role"] = "owner_itinerary_osm_source_way"
            if alias not in existing:
                road_features.append(way)
                existing[alias] = way
            aliases.append(alias)
        properties["osm_route_way_feature_ids"] = aliases
    runtime_pairs = (
        ("cafe-to-gate-3-osm-pedestrian-route", "cafe-to-gate-3-owner-foot"),
        ("gate-3-to-merapi-court-osm-pedestrian-approach", "gate-3-to-court-owner-foot"),
    )
    for runtime_id, owner_id in runtime_pairs:
        runtime = existing[runtime_id]["properties"]
        runtime["owner_route_feature_id"] = owner_id
        runtime["owner_route_way_sequence_matches"] = (
            runtime["osm_way_ids_in_route_order"]
            == previous_index[owner_id]["properties"]["osm_way_ids_in_route_order"]
        )
    document["features"].extend(road_features + route_features + endpoint_features)
    return document
