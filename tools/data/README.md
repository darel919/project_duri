# Komplek PHR geospatial reference

`block1-geospatial-reference.geojson` keeps the Rock'an Cafe origin, cafe place pin, OSM cafe footprint, PRD basketball anchor, OSM basketball pitch, Gate 3 waypoint, routed OSM road centerlines, and separate pedestrian route features in WGS84 longitude/latitude. The local comparison frame uses the repository's `tools/geo_to_local.py` constants and stores distances in metres.

The Gate 3 point comes from the screenshot's short Plus Code `756V+XF3`. The validator recovers it relative to the full origin code `6PH37623+G79` and records the resulting full code and Plus Code cell dimensions. This is a map reference, not a surveyed gate coordinate.

The PRD court anchor and cafe seating origin remain design references. The OSM cafe footprint comes from the existing `docs/evidence/block1-site/` extract. The basketball pitch is refreshed from its current OSM way during route refresh. OSM route roads and pedestrian routes are stored from FOSSGIS routing and Overpass responses. The user-provided Google Maps screenshot supports the Cafe-to-Gate 3 walking route label, 2.6 km distance, and 35 minute duration. Google Maps route geometry is not copied into this repository. The Cafe-to-Gate 3 line is retained as scale evidence and a waypoint approach; it does not identify the district or the boss destination.

OpenStreetMap data is available under ODbL-1.0 and must retain the attribution `© OpenStreetMap contributors`. The extracted way IDs are source references and can change when OSM ways are edited.

## Recorded comparison

| Comparison | Result | Evidence type |
| --- | ---: | --- |
| Locked cafe seating origin to OSM cafe footprint edge | 26.41 m | PRD design point against OSM way `173664276` |
| PRD cafe place pin to OSM cafe footprint | 0.00 m; pin is inside, 0.99 m from its boundary | PRD Plus Code against OSM way `173664276` |
| PRD basketball anchor minus OSM pitch centroid | `dx = -7.17 m`, `dz = +7.16 m`, `10.13 m` | Runtime design anchor against OSM way `887556859` |
| Cafe to PRD basketball anchor | 139.72 m straight line | PRD runtime anchor |
| Cafe to Gate 3 Plus Code centre | 1,625.31 m straight line | Recovered `756V+XF3` map reference |
| Cafe to Gate 3 pedestrian route | 2,629.8 m; 35.1 min | Stored FOSSGIS OSM route; screenshot shows 2.6 km and 35 min |
| Gate 3 to OSM basketball pitch centroid | 1,670.38 m | Distinct Gate 3 and court references |
| Gate 3 to mapped Merapi court road approach | 2,389.0 m; 31.9 min | FOSSGIS foot route ending on OSM residential way `171586557` |
| Road approach to OSM basketball pitch edge | 17.84 m | Router endpoint to OSM way `887556859`; no connector is inferred |
| Gate 3 route retraced along Cafe-to-Gate 3 route | 2,147.4 m; 89.9% | Continuous reverse centerline overlap within 5 m |

The PRD's approximately 165 m street-route estimate is for the Cafe-to-basketball-court trip. The separate Cafe-to-Gate 3 scale route is 2,464.8 m longer and must not replace the arena anchor.

The court identity is supported by three separate references. OSM way `887556859` is tagged `leisure=pitch`, `sport=basketball`, and `hoops=2`. The public [Lapangan Bola Basket Pertamina Hulu Rokan Duri listing](https://id.trip.com/travel-guide/attraction/mandau/lapangan-bola-basket-pertamina-hulu-rokan-duri-137400709) gives the same `7623+PQC` address. A [2025 account of playing at the Komplek Merapi basketball court](https://dzaka8ihsan25.blogspot.com/2025/02/) supports the Merapi context but does not independently geolocate the court.

The onward route is a pedestrian-profile route over the mapped OSM network. It follows the Cafe-to-Gate 3 line in reverse for 2,147.4 m, then continues on residential and service roads. The route stays within 2.812 m of its captured OSM road centerlines when sampled at one metre intervals. Its endpoint snaps 20.96 m from the court Plus Code to residential way `171586557`, which ends 17.84 m from the basketball pitch polygon. A 120 m Overpass query found no tagged entrance or barrier objects. This verifies the mapped road approach, not the last connection into the court or a pedestrian-only walkway. No off-network connector is included. FOSSGIS describes its [routed-foot service and usage policy](https://routing.openstreetmap.de/about.html).

The existing PRD and OSM comparisons are not survey residuals. OSM source accuracy is unspecified. The screenshot confirms a Google Maps route choice and displayed summary, while the stored Cafe-to-Gate 3 line is an independently generated OSM pedestrian route to the recovered Plus Code. The two route geometries are not claimed to be identical.

Run the offline source checks with:

```powershell
python tools/data/validate_block1_route.py
```

Refresh both routes, their OSM road references, and court access observations from the public services with:

```powershell
python tools/data/validate_block1_route.py --refresh-route
```

The route refresh uses the pedestrian profile exposed by `routing.openstreetmap.de` and route-bounds plus 120 m court entrance/barrier queries at `overpass-api.de`. The court query also refreshes the current pitch geometry. The GeoJSON records both router outputs, snapped endpoints, Overpass timestamps, route-to-road way IDs, and centerline deviation. The saved geometry provides an offline review snapshot; a later live refresh may differ as OSM and routing data change. Recheck the court endpoint and update the access status before treating the route as reaching the pitch.

## Route building and landcover evidence

`build_block1_route_footprints.py` queries and saves a sanitized Overpass snapshot around both committed pedestrian routes, then derives complete OSM polygons whose distance to either stored centerline is at most 100 m. The snapshot and output are under `docs/evidence/block1-route/`. Run the script without arguments to rebuild the saved evidence offline. Pass `--refresh` to query current OSM data and replace the snapshot.

`extract_worldcover_route_landcover.py` downloads the checksum-pinned ESA WorldCover 10 m 2021 v200 tile and writes its class cells whose centers are within 100 m of either route. The output cells are source raster grid cells, not individual tree or building outlines. This tool requires `rasterio` in the Python environment. Use a separate geospatial environment so its dependencies do not change the project asset-builder environment.

See `docs/evidence/block1-route/source-register.md` for provenance, licenses, coverage counts, hashes, elevation findings, and uncertainty. The public BIG DEMNAS service reports approximately 8.3 m grid spacing but returned no-data at the three recorded route reference samples. No elevation surface or survey values are included.
