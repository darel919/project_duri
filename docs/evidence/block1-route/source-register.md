# Block 1 route footprints and elevation source check

Checked 2026-12-31 UTC. The owner-corrected Cafe-to-Gate 3 route was compared with the runtime route. Both use the same ordered 17 OSM ways. The runtime keeps its locked-origin start and existing geometry, which also preserves saved route cursors. Its Gate 3-to-court approach ends at the nearest routable road to the Plus Code cell; it does not identify a court entrance. The separate Gate 3-to-Gate 4, Gate 4-to-Wisma Antara, and Wisma Antara-to-Cafe comparisons are retained as evidence only.

## Route coverage

| Route | Stored length | Vertices |
| --- | ---: | ---: |
| Cafe to Gate 3, locked origin | 2,629.8 m | 95 |
| Gate 3 to court road approach | 2,389.0 m | 88 |

The owner Cafe-to-Gate 3 routed-foot result is 2,596.1 m with 91 raw vertices. Its snapped start is 19.47 m from the owner cafe pin; the pin is about 37.4 m from the locked gameplay origin. Its 17 ordered OSM way ids match the runtime Cafe-to-Gate 3 route exactly. The screenshot's rounded 2.6 km therefore supports the existing route while leaving the fixed origin unchanged. The owner-pinned Gate 3-to-court route is 2,390.8 m and shares the runtime approach's 21 ordered OSM ways.

The previously extracted footprints and WorldCover cells retain their original 100 m corridor and source bounds. They were not regenerated for the owner itinerary. The route-way snapshot in `tools/data/block1-geospatial-reference.geojson` additionally covers the owner-supplied route endpoints and is not evidence that all roads or access points are mapped.

| Owner screenshot leg | Screenshot profile and distance | Independent routed-foot distance | Pinned-way alignment | Runtime guidance |
| --- | --- | ---: | --- | --- |
| Cafe to Gate 3, via Kerinci | Foot, 2.6 km | 2,596.1 m | 2.81 m maximum offset | Existing route uses the same 17 ordered OSM ways from the locked origin |
| Gate 3 to Gate 4, via Jalan Aman | Car, 2.5 km | 2,081.5 m | 15.15 m maximum offset | Excluded; car maneuvers are not used for walkers |
| Gate 4 to Wisma Antara | No screenshot route | 544.9 m | 43.06 m maximum offset | Excluded; inferred connector, unverified |
| Wisma Antara to Cafe | Car, 800 m | 641.7 m | 43.06 m maximum offset | Excluded; car maneuvers are not used for walkers |
| Gate 3 to court road approach | No screenshot route | 2,390.8 m | 2.81 m maximum offset | Existing approach uses the same 21 ordered OSM ways; court entrance remains unverified |

Owner screenshot files are identified by attachment suffixes `f2b3602f-b8c9-411d-85bf-c6cd0c8d3aa2.png`, `ed0ceaee-6f60-4902-888b-6763edc6eac8.png`, and `055b8927-25c8-43da-b6e7-5531afea4e68.png`. Directions for car-profile screenshots were not copied into walking guidance. Gate, cafe, and Wisma points remain unsurveyed route references.

The owner routes are pinned in `tools/data/block1-geospatial-reference.geojson` with routed-foot geometry, router inputs and snaps, route way ids, source versions, and centerline offsets. The route service returned 2,596.1 m for Cafe to Gate 3 and 2,390.8 m for Gate 3 to the court road approach. Their local projected geometry lengths are 2,595.225 m and 2,389.872 m. The runtime continues using its existing uncompressed, locked-origin route coordinates.

## OpenStreetMap vector data

`overpass-snapshot.json` records an Overpass API response with base timestamp `2026-12-30T14:31:28Z`, retrieved at `2026-12-30T14:32:45Z`. The query envelope is `[south 1.249806762, west 101.192596766, north 1.263485238, east 101.205991234]`. The sanitized snapshot contains 153 ways. It preserves OSM id, version, timestamp, selected geometry tags, and coordinates. Name, operator, and address tags are removed.

`footprints.geojson` contains 26 unique source polygons intersecting the 100 m corridor: 16 building polygons, 4 `landuse` areas, and 7 `leisure` areas. Counts overlap where one OSM object has more than one mapping class. No `natural` or explicit `landcover` polygon is mapped within the corridor. Ninety-nine queried ways were open or invalid as polygon rings and were not exported. Large `landuse` or recreation polygons retain their complete OSM geometry and can extend beyond the route corridor and query envelope.

Source: [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), retrieved through the [Overpass API](https://overpass-api.de/api/interpreter). License: ODbL-1.0. OSM does not publish per-feature positional accuracy or a completeness guarantee. An unmapped feature is not evidence that the real feature is absent.

The owner itinerary uses an additional Overpass road-way response timestamped `2026-12-31T05:51:35Z` alongside routed-foot results retrieved at `2026-12-31T05:47:41Z` and `2026-12-31T05:51:35Z`. Route ways that deviate by more than 5 m from the recorded routed geometry remain explicitly unverified and are not used for gameplay guidance.

Integrity:

- `block1-geospatial-reference.geojson` SHA-256: `80870f8535fd4256bc80d06dde4e7c2d7516457d439446a9024bc979b15962fb`
- `overpass-snapshot.json` SHA-256: `5c45bcc2274c2ab6d4b02f9149999b520191e5e8bef0b07df2192c1fb2bc4dd4`
- `footprints.geojson` SHA-256: `8a6f766908ad9b9c1bd5065240376eb7f9be73af64a4af133116872a9b086a66`

## ESA WorldCover landcover cells

`worldcover-cells.geojson` contains 6,452 2021 landcover cells whose centers fall within 100 m of a committed route. Class counts are 3,022 tree-cover cells, 1,111 grassland cells, and 2,319 built-up cells. Built-up cells are not individual building footprints. The cells represent classified landcover, not tree canopies or surveyed boundaries.

The source is the public `N00E099` 3° tile from [ESA WorldCover 10 m 2021 v200](https://esa-worldcover.org/en/data-access), derived from Sentinel-1 and Sentinel-2 imagery. Tile pixel spacing near the route is approximately 9.27 m east-west by 9.22 m north-south in the repository's local projection. The product is described as nominal 10 m and licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Required attribution: `© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium`. Dataset DOI: [10.5281/zenodo.7254221](https://doi.org/10.5281/zenodo.7254221).

The source COG was not added to the repository. Its size is 43,917,808 bytes and SHA-256 is `ec031145f98e817e26602195ed59af7366b355b99e0e90e9590c929fdcc65965`. The GeoJSON is a vector conversion of grid cells. The 2021 observation year may not match current ground cover, and a cell class does not provide an individual plant outline.

Integrity:

- `worldcover-cells.geojson` SHA-256: `fb8b6a72469d45cdba631d8693e2be2e755e64884190957e6d97a4bd9f149df6`
- Source COG SHA-256: `ec031145f98e817e26602195ed59af7366b355b99e0e90e9590c929fdcc65965`

## Elevation availability

The official BIG DEMNAS product page specifies 0.27 arc-second grid spacing and the EGM2008 vertical datum. BIG's public `DEMNAS/DEM_Indonesia` ImageServer reports a pixel size of `0.000074985003°` and a primary catalog tile `DEMNAS_0817-23_v1.0` whose extent contains the route references. Direct samples at the cafe origin, PRD court anchor, and Gate 3 reference all returned the service's no-data sentinel. The service metadata identifies BIG as copyright holder; no raster redistribution terms were found there. No DEMNAS raster or site elevation values are bundled. Details and exact sample responses are in `elevation-source-check.json`.

USGS SRTM 1 Arc-Second Global is a public global alternative at about 30 m spacing with EGM96 vertical datum. Its spacing is too coarse to verify the PRD's 0.5 m local-relief tolerance, and USGS notes that some tiles may still contain voids. No SRTM raster was acquired for this evidence package.

Neither grid spacing nor the source product name gives vertical accuracy for these route coordinates. There are no surveyed elevations, vertical controls, or verified local relief values here.

## Owner itinerary checkpoints

The simulation requires seven ordered checkpoints before the Merapi court unlocks: Kerinci Complex, Gate 3, the Gate 3 Main Road turn, Sibayak Complex, Tangki Putih, Taman Kolaborasi, and the Merapi Complex court. Each checkpoint is a vertex of the walkable route in `crates/sim/src/campsite_route_geometry.rs`. The route cursor passes the vertex, so a checkpoint cannot be skipped and every checkpoint lies on walkable ground. Progress uses the existing saved route cursor, so no save field is added. Local coordinates are metres east (`x`) and south (`z`) from the locked origin.

| # | Checkpoint | Route segment | Local x, z (m) | Source | Status |
| --- | --- | ---: | --- | --- | --- |
| 0 | Kerinci Complex entrance | 29 | 158.15, -312.04 | OSM residential area `Kompleks Kerinci` (way 207170753, north edge at z about -312.3 m; geometry in `overpass-snapshot.json`, name from a live Overpass query on 2027-01-01 because the repository snapshot strips names). PRD design reference `7633+JVX` at 165.4, -312.0 is 7.3 m away. The owner screenshot labels the complex. | Sourced. The PRD Plus Code is unverified. |
| 1 | Gate 3 | 94 | -1065.41, -1228.49 | Owner Plus Code `756V+XF3`, recovered in `block1-geospatial-reference.geojson` as -1065.76, -1228.5 (0.4 m away). OSM ways `Gate 3 PT CPI` (814870022, 814905571, name from the same live query) lie at about -1067, -1229. | Sourced as a map reference, not surveyed. |
| 2 | Gate 3 Main Road turn | 98 | -1022.90, -1222.18 | Route vertex 43 m east of Gate 3 on the approach. No name for the road is in the OSM snapshot. | UNVERIFIED approximation |
| 3 | Sibayak Complex | 108 | -592.86, -1111.06 | Route vertex. The name does not appear in the OSM snapshot or in a live Overpass query of the route bounding box (`1.2498` to `1.2635` N, `101.1926` to `101.2060` E). | UNVERIFIED approximation |
| 4 | Tangki Putih (white water tank) | 120 | 66.11, -913.02 | Route vertex. The live query returned no tagged water tower or tank (`man_made`) in the bounding box. | UNVERIFIED approximation |
| 5 | Taman Kolaborasi | 145 | -46.74, -561.61 | Route vertex inside the `Kompleks Kerinci` area. No park named Taman Kolaborasi is mapped in the box; the nearby playgrounds (44.6, -690.7) and (19.4, -41.6) are off the route. | UNVERIFIED approximation |
| 6 | Merapi Complex court | 181 (route end) | 147.91, -54.51 | Route end, 21 m from the court Plus Code centre. OSM basketball pitch `887556859` centroid is at 118.7, -53.9. | Court sourced. The route end is the nearest routable road, and the court gate at 110.2, -50.08 is reached through the yard. |

The owner's names for checkpoints 2 to 5 come from the brief, not from a surveyed or mapped source. Their positions are best approximations on the routed walkway and must be confirmed before release. Checkpoints 0 and 1 are consistent with both the PRD and the OSM data. The mapped route bends only about 5 degrees at checkpoint 2, so the HUD names that road without giving a turn direction.

Court access rules in the simulation:

- The court gate stays closed to players outside the court until checkpoint 6 is reached, in addition to the existing boss-seal rule. A player already inside can walk out through it. The gate is the only opening in the court fence.
- The boss bell arms only when the checkpoints are complete and the coin or bounty condition is met.
- The legacy yard rectangle stays walkable up to the court fence. It is kept for the cafe economy and the route corridor. The gate and bell rules, not the yard boundary, control court entry.

The direct cafe-to-court box that `tools/assets/build_world.py` emitted for the legacy block (a 7 m wide box from the origin to the court gate, with a tree clearance corridor) is removed from the generator. `block1.glb` has not been regenerated, so the published asset keeps that box until the generator is rerun.

## Reproduction

Rebuild the OSM-derived vector from the saved snapshot without network access:

```powershell
python tools/data/build_block1_route_footprints.py
```

Refresh the source snapshot and rebuild from the live Overpass response:

```powershell
python tools/data/build_block1_route_footprints.py --refresh
```

Extract the WorldCover route cells. The script downloads and checksum-checks the pinned source tile and requires `rasterio` in the Python environment:

```powershell
python tools/data/extract_worldcover_route_landcover.py
```

To use an already downloaded source tile, pass `--source-tile <path>`. The supplied source checksum is enforced.
