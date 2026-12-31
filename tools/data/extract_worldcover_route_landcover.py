import argparse
import hashlib
import json
import math
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen


from build_block1_route_footprints import (
    CORRIDOR_HALF_WIDTH_M,
    REPO_ROOT,
    ROUTE_SOURCE_PATH,
    get_routes,
    json_bytes,
    read_json,
    route_metrics,
    write_json,
)
from geo_to_local import M_PER_DEG_LAT, M_PER_DEG_LON, ORIGIN_LAT, ORIGIN_LON, wgs84_to_local_xz


OUTPUT_PATH = REPO_ROOT / "docs" / "evidence" / "block1-route" / "worldcover-cells.geojson"
TILE_NAME = "N00E099"
TILE_FILENAME = f"ESA_WorldCover_10m_2021_v200_{TILE_NAME}_Map.tif"
TILE_URL = "https:" + "/" * 2 + "esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/" + TILE_FILENAME
DOI_URL = "https:" + "/" * 2 + "doi.org/10.5281/zenodo.7254221"
TILE_SHA256 = "ec031145f98e817e26602195ed59af7366b355b99e0e90e9590c929fdcc65965"
TILE_BYTES = 43917808
CLASS_NAMES = {
    10: "tree_cover",
    20: "shrubland",
    30: "grassland",
    40: "cropland",
    50: "built_up",
    60: "bare_or_sparse_vegetation",
    70: "snow_and_ice",
    80: "permanent_water_bodies",
    90: "herbaceous_wetlands",
    95: "mangroves",
    100: "moss_and_lichen",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while True:
            block = source.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def download_tile(destination: Path) -> Path:
    if destination.exists() and destination.stat().st_size == TILE_BYTES and sha256_file(destination) == TILE_SHA256:
        return destination
    request = Request(TILE_URL, headers={"User-Agent": "project-duri-worldcover/1.0"})
    destination.parent.mkdir(parents=True, exist_ok=True)
    with urlopen(request, timeout=240) as response, destination.open("wb") as output:
        while True:
            block = response.read(1024 * 1024)
            if not block:
                break
            output.write(block)
    if destination.stat().st_size != TILE_BYTES or sha256_file(destination) != TILE_SHA256:
        destination.unlink(missing_ok=True)
        raise ValueError("downloaded ESA WorldCover tile does not match the recorded source checksum")
    return destination


def point_segment_distance(point: list[float], first: list[float], second: list[float]) -> float:
    dx = second[0] - first[0]
    dz = second[1] - first[1]
    length_squared = dx * dx + dz * dz
    if length_squared == 0.0:
        return math.hypot(point[0] - first[0], point[1] - first[1])
    fraction = max(0.0, min(1.0, ((point[0] - first[0]) * dx + (point[1] - first[1]) * dz) / length_squared))
    nearest = [first[0] + fraction * dx, first[1] + fraction * dz]
    return math.hypot(point[0] - nearest[0], point[1] - nearest[1])


def local_route_segments(routes: list[dict]) -> dict[str, list[tuple[list[float], list[float], float, float, float, float]]]:
    result = {}
    for route in routes:
        segments = []
        for line in route["lines"]:
            local = [list(wgs84_to_local_xz(point_lat, point_lon)) for point_lon, point_lat in line]
            for first, second in zip(local, local[1:]):
                segments.append((
                    first,
                    second,
                    min(first[0], second[0]) - CORRIDOR_HALF_WIDTH_M,
                    max(first[0], second[0]) + CORRIDOR_HALF_WIDTH_M,
                    min(first[1], second[1]) - CORRIDOR_HALF_WIDTH_M,
                    max(first[1], second[1]) + CORRIDOR_HALF_WIDTH_M,
                ))
        result[route["id"]] = segments
    return result


def point_to_route_distance(point: list[float], segments: list[tuple[list[float], list[float], float, float, float, float]]) -> float:
    minimum = math.inf
    for first, second, min_x, max_x, min_z, max_z in segments:
        if point[0] < min_x or point[0] > max_x or point[1] < min_z or point[1] > max_z:
            continue
        distance = point_segment_distance(point, first, second)
        if distance < minimum:
            minimum = distance
            if minimum <= 0.0:
                return 0.0
    return minimum


def route_query_bounds(routes: list[dict]) -> tuple[float, float, float, float]:
    points = [point for route in routes for line in route["lines"] for point in line]
    lat_padding = CORRIDOR_HALF_WIDTH_M / M_PER_DEG_LAT
    lon_padding = CORRIDOR_HALF_WIDTH_M / M_PER_DEG_LON
    return (
        min(point[1] for point in points) - lat_padding,
        min(point[0] for point in points) - lon_padding,
        max(point[1] for point in points) + lat_padding,
        max(point[0] for point in points) + lon_padding,
    )


def grid_window(source, bounds: tuple[float, float, float, float]):
    from rasterio.windows import Window, from_bounds

    south, west, north, east = bounds
    candidate = from_bounds(west, south, east, north, source.transform)
    column_start = max(0, math.floor(candidate.col_off))
    row_start = max(0, math.floor(candidate.row_off))
    column_end = min(source.width, math.ceil(candidate.col_off + candidate.width))
    row_end = min(source.height, math.ceil(candidate.row_off + candidate.height))
    return Window(column_start, row_start, column_end - column_start, row_end - row_start)


def build_document(tile_path: Path) -> dict:
    import rasterio

    route_document = read_json(ROUTE_SOURCE_PATH)
    routes = get_routes(route_document)
    route_segments = local_route_segments(routes)
    bounds = route_query_bounds(routes)
    features = []
    class_counts: dict[str, int] = {}
    valid_pixel_count = 0
    no_data_pixel_count = 0
    with rasterio.open(tile_path) as source:
        if source.crs is None or source.crs.to_epsg() != 4326 or source.count != 1:
            raise ValueError("ESA WorldCover tile must be a single-band EPSG:4326 raster")
        window = grid_window(source, bounds)
        classes = source.read(1, window=window, masked=True)
        window_transform = source.window_transform(window)
        column_offset = int(window.col_off)
        row_offset = int(window.row_off)
        print(f"WorldCover window: {classes.shape[1]} columns by {classes.shape[0]} rows", flush=True)
        cell_width_deg = abs(window_transform.a)
        cell_height_deg = abs(window_transform.e)
        for row in range(classes.shape[0]):
            if row % 32 == 0:
                print(f"Processed WorldCover row {row + 1} of {classes.shape[0]}", flush=True)
            for column in range(classes.shape[1]):
                if classes.mask[row, column]:
                    no_data_pixel_count += 1
                    continue
                class_code = int(classes[row, column])
                class_name = CLASS_NAMES.get(class_code)
                if class_name is None:
                    no_data_pixel_count += 1
                    continue
                valid_pixel_count += 1
                west, north = window_transform * (column, row)
                east, south = window_transform * (column + 1, row + 1)
                center_lon = (west + east) / 2.0
                center_lat = (north + south) / 2.0
                local_center = list(wgs84_to_local_xz(center_lat, center_lon))
                route_distances = {
                    route_id: point_to_route_distance(local_center, segments)
                    for route_id, segments in route_segments.items()
                }
                nearby_routes = {
                    route_id: round(distance, 1)
                    for route_id, distance in route_distances.items()
                    if distance <= CORRIDOR_HALF_WIDTH_M
                }
                if not nearby_routes:
                    continue
                class_counts[class_name] = class_counts.get(class_name, 0) + 1
                row_index = row_offset + row
                column_index = column_offset + column
                ring = [
                    [round(west, 9), round(south, 9)],
                    [round(east, 9), round(south, 9)],
                    [round(east, 9), round(north, 9)],
                    [round(west, 9), round(north, 9)],
                    [round(west, 9), round(south, 9)],
                ]
                features.append({
                    "type": "Feature",
                    "id": f"worldcover-{row_index}-{column_index}",
                    "properties": {
                        "class_code": class_code,
                        "class_name": class_name,
                        "raster_row": row_index,
                        "raster_column": column_index,
                        "route_distance_m": nearby_routes,
                        "minimum_route_distance_m": round(min(route_distances.values()), 1),
                        "cell_width_m_projected_approx": round(cell_width_deg * M_PER_DEG_LON, 3),
                        "cell_height_m_projected_approx": round(cell_height_deg * M_PER_DEG_LAT, 3),
                    },
                    "geometry": {"type": "Polygon", "coordinates": [ring]},
                })
        metadata = {
            "schema_version": 1,
            "coordinate_reference_system": "EPSG:4326",
            "local_projection": {
                "origin_latitude": ORIGIN_LAT,
                "origin_longitude": ORIGIN_LON,
                "meters_per_degree_latitude": M_PER_DEG_LAT,
                "meters_per_degree_longitude": M_PER_DEG_LON,
                "units": "metres",
                "axes": "x east; z south",
            },
            "source": {
                "name": "ESA WorldCover 10 m 2021 v200",
                "tile": TILE_NAME,
                "filename": TILE_FILENAME,
                "url": TILE_URL,
                "doi": DOI_URL,
                "license": "CC BY 4.0",
                "attribution": "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium",
                "tile_size_bytes": tile_path.stat().st_size,
                "tile_sha256": sha256_file(tile_path),
                "nominal_resolution_m": 10,
                "native_pixel_size_degrees": [round(cell_width_deg, 12), round(cell_height_deg, 12)],
            },
            "coverage": {
                "routes": route_metrics(routes),
                "corridor_half_width_m": CORRIDOR_HALF_WIDTH_M,
                "pixel_selection": "cell center within the local-projection route corridor",
                "query_bounds_south_west_north_east": list(bounds),
                "raster_window_rows": int(classes.shape[0]),
                "raster_window_columns": int(classes.shape[1]),
                "window_valid_pixels": valid_pixel_count,
                "window_nodata_or_unrecognized_pixels": no_data_pixel_count,
                "included_cells": len(features),
                "class_counts": class_counts,
            },
            "uncertainty": [
                "The 2021 global map classifies land cover from Sentinel-1 and Sentinel-2 imagery; it is not current site imagery.",
                "Each polygon is a raster cell, not an individual tree canopy, surveyed vegetation edge, or building footprint.",
                "Class boundaries have nominal 10 m grid support and can differ from the ground or newer conditions.",
                "The route centerlines are existing OSM pedestrian-route outputs and are not surveyed paths.",
                "Only cell centers within 100 m of a committed route are included, so the cell-selection boundary is grid-quantized.",
            ],
        }
    features.sort(key=lambda feature: feature["id"])
    return {
        "type": "FeatureCollection",
        "name": "ESA WorldCover 2021 10 m landcover cells within 100 m of the committed Block 1 pedestrian routes",
        "metadata": metadata,
        "features": features,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-tile", type=Path)
    args = parser.parse_args()
    tile_path = args.source_tile or Path(tempfile.gettempdir()) / TILE_FILENAME
    if args.source_tile is None:
        tile_path = download_tile(tile_path)
    if tile_path.stat().st_size != TILE_BYTES or sha256_file(tile_path) != TILE_SHA256:
        raise ValueError("source tile checksum does not match the recorded ESA WorldCover file")
    document = build_document(tile_path)
    digest = write_json(OUTPUT_PATH, document)
    summary = {
        "output_path": str(OUTPUT_PATH.relative_to(REPO_ROOT)).replace("\\", "/"),
        "output_sha256": digest,
        "tile_sha256": TILE_SHA256,
        "coverage": document["metadata"]["coverage"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
