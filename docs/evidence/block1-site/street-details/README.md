# Block 1 street details: OpenStreetMap research extract

Evidence for the owner walk: Rock'an Cafe, Kompleks Kerinci, Gate 3, Gate 3 Main Road, Sibayak Complex, Tangki Putih, Taman Kolaborasi, Merapi Complex court.

This is a research extract, not a survey. No runtime position, route, or checkpoint was changed. Retrieved 2027-01-02 UTC. OSM base timestamps for each response are in `feature-counts.json`.

## Sources and licence

| Source | Used for | Licence and attribution |
| --- | --- | --- |
| OpenStreetMap contributors through the [Overpass API](https://overpass-api.de/api/interpreter) | All features, counts, and checkpoint comparisons | ODbL-1.0. © OpenStreetMap contributors, [copyright and licence](https://www.openstreetmap.org/copyright). `street-features-local.geojson` and `checkpoint-evidence.json` are derived from ODbL data and keep its share-alike terms. |
| Runtime route, `crates/sim/src/campsite_route_geometry.rs` and `crates/sim/src/itinerary.rs` | Route vertices and checkpoint indices | Project source, not external. |
| Projection, `tools/geo_to_local.py` | Local metres, inverted exactly for WGS84 | Project source. |
| Web search, 2027-01-02, four place-name queries | Checked whether Sibayak, Tangki Putih, Taman Kolaborasi, or a Merapi complex is published in Duri | Negative result. Not used as evidence for any position. One [journal article](https://journal.uib.ac.id/index.php/jad/article/view/11078/5155) describes a design proposal for a Duri city-centre park. It was not built and is not cited for a position. |

Overpass requests sent only bounding boxes, a 45 m radius around one way, object ids, tag or name filters, and the generic User-Agent `block1-street-research/1.0`. No project name, user data, or contact details were sent.

## Files

- `raw/`: six Overpass JSON responses, sanitised as described below.
- `queries/`: the exact Overpass QL for each response.
- `route-checkpoints.geojson`: runtime route centreline (182 vertices) and seven checkpoints. Coordinates are WGS84 lon/lat, with local metres in properties.
- `street-features-local.geojson`: 290 unique OSM features in local metres (x east, z south from origin 1.251290, 101.203248).
- `checkpoint-evidence.json`: per-checkpoint nearby features, containing polygons, nearest feature per category, name-pattern matches, route bend, junctions near Gate 3, court analysis, and park analysis.
- `feature-counts.json`: counts by category, subtype, and tag presence.
- `extract_route_vertices.py` and `build_street_details.py`: reproduce the outputs.

## Method

- Route envelope: the same envelope as the repo's existing route snapshot, south 1.249806762, west 101.192596766, north 1.263485238, east 101.205991234. It returned 273 elements.
- Name and count searches: box 1.20 to 1.30 N, 101.15 to 101.27 E. This covers the Duri area around the route.
- Court: all features within 45 m of basketball pitch way 887556859. The park was fetched by id, way 881891845.
- Projection: `x = (lon − 101.203248) × 111293.1227`, `z = −(lat − 1.251290) × 110574.8053`. Route vertices were inverted from the runtime arrays with these constants, and the script checks every segment against the vertex arrays.
- Sanitisation: the `user` and `uid` fields (OSM contributor identity) are removed from every raw file, matching the repo's existing snapshot. OSM ids, versions, timestamps, and changesets are kept. The sanitised files were re-saved as indented JSON, so their bytes differ from the raw HTTP responses, but the element content is unchanged apart from those two fields. The GeoJSON keeps only an allowlist of tags. Address, contact, and operator tags are dropped.
- Category: each feature gets one primary category, checked in order: highway, barrier, entrance, man_made, leisure, landuse, natural, amenity, sport, tourism, place, building. Building, road, and barrier attribute counts use tag presence, so a building with an amenity tag is counted in both.

## Counts per feature type

Route envelope, 273 features (primary category, one per feature):

| Category | Count | Notes |
| --- | ---: | --- |
| highway | 209 | Surface tag on 99 (asphalt 72, concrete 27). Width tag 0. Lanes tag 1. |
| building | 19 | Primary-category count. 25 features carry a building tag in total. |
| leisure | 17 | Pitches, playgrounds, swimming. No park. |
| amenity | 12 | |
| barrier | 3 | One fence (Duri Golf Course, way 306143197), two `lift_gate` nodes. |
| landuse | 4 | Includes Kompleks Kerinci (207170753) and Perumahan Pertamina Hulu Rokan (1362146526). |
| entrance | 2 | Nodes 8430581707 and 8443410312. |
| natural | 2 | Water reservoirs, not trees. |
| tourism, place, other | 2, 1, 2 | |

Building attributes in the route envelope: `building:levels` 0, roof tags 0, `height` 0. Street lamps 0, trees 0, parks 0, water towers or tanks 0, walls 0, barrier=gate 0.

Wide box, from count queries (no geometry):

| Feature | Count | Notes |
| --- | ---: | --- |
| Street lamps (`highway=street_lamp`) | 0 | |
| Trees (`natural=tree`) | 0 | |
| Tank-class `man_made` nodes (`storage_tank`) | 2 | Both south of the origin. Nearest to Tangki Putih is 1,600 m away. |
| Water towers or tanks with a building tag | 0 | |
| Parks (`leisure=park`) | 3 | Taman Kolaborasi (881891845), Taman Kasuarina (200691746), Taman Angsana (893086738). |
| Fences (`barrier=fence`) | 4 | Duri Golf Course (306143197), and SMP, SMA, and SD Cendana. |
| Walls (`barrier=wall`) | 1 | ITMG Institut Teknologi Mitra Gama (883224060). |
| Buildings (`building` tag) | 437 | 434 ways, 2 nodes, 1 relation. |
| Highway features | 4,849 | |

Only the route envelope has geometry. The wide-box figures are counts, not features.

## Checkpoint evidence

Checkpoint positions are runtime route vertices, indexed as in `crates/sim/src/itinerary.rs`.

| # | Checkpoint (vertex) | Runtime position (local m) | OSM evidence | Status | Change? |
| --- | --- | --- | --- | --- | --- |
| 0 | Kerinci Complex entrance (29) | 158.15, −312.04 | Inside OSM landuse Perumahan Pertamina Hulu Rokan (1362146526). 4.66 m outside the Kompleks Kerinci polygon (207170753), which carries the name. | Supported by name and polygon proximity. | No |
| 1 | Gate 3 (94) | −1065.41, −1228.49 | 0.03 m from way 814870022, "Gate 3 PT CPI" (tertiary, access=yes). Route reverses here (−180°). | Supported as a mapped road end. | No |
| 2 | Gate 3 Main Road turn (98) | −1022.90, −1222.18 | No OSM feature named "Gate 3 Main Road" or "Main Road". The route bends 4.8° here. The point coincides with inbound vertex 90 (0.00 m). The mapped junctions within 12 m of the gate join Gate 3 PT CPI to Jalan Rangau. The route does not pass any other named junction here. | No source for a turn here. | Owner decision. No position supports a move. |
| 3 | Sibayak Complex (108) | −592.86, −1111.06 | No OSM name match for Sibayak, including `alt_name`, `official_name`, `old_name`, `name:id`, `name:en`, and `short_name`. Nearest named feature other than the containing residential area: Duri Golf Course fence, 125.6 m away. | No source. | No (no evidence) |
| 4 | Tangki Putih (120) | 66.11, −913.02 | No tank or water tower within 150 m. Nearest tank-class node (storage_tank, 8254413296) is 1,600 m away and unnamed. The other (8254413295) is 2,764 m away. | No source. | No (no evidence) |
| 5 | Taman Kolaborasi (145) | −46.74, −561.61 | The only OSM "Taman Kolaborasi" is way 881891845, leisure=park, name:en "Collaboration Park", grass. Its polygon spans x −189 to −103 m and z 173 to 441 m, south of the origin. The nearest route vertex is 13, 162.7 m away, near the route start. Checkpoint 5 is 737.9 m from the park polygon. Checkpoint 5 sits inside the Kompleks Kerinci residential area. | Conflict. The only named park is not on the walk. | Owner decision. Moving it requires a route that passes the park. Not moved. |
| 6 | Merapi Complex court (181, route end) | 147.91, −54.51 | Basketball pitch way 887556859 (leisure=pitch, sport=basketball, hoops=2). Route end is 17.8 m from the pitch boundary and 28.2 m from its centre (120.03, −50.64). | Court sourced. Route end is a nearby routable point, not a court entrance. | No |

### Court fence and entrance

- Fence: OSM maps no fence, wall, or barrier within 45 m of the basketball pitch. The nearest barrier is the Duri Golf Course fence, 129.5 m away.
- Entrance: no `entrance` or `barrier=gate` feature within 45 m. Nearest entrance nodes are 332.5 m and 462.0 m away.
- The runtime court gate (110.2, −50.08) is not in OSM. It has no source.

## Route finding: the approach retraces the inbound road

From Gate 3 the runtime route walks back along the inbound road. Vertices 95 to 163 match inbound vertices 93 down to 25 to within 0.05 m. That is 70 vertices, about 2,147 m.

- Checkpoints 2, 3, 4, and 5 lie on this return leg, at mirrored inbound vertices 90, 80, 68, and 43.
- The route has one 180° reversal, at Gate 3. Fourteen other interior vertices bend 45° or more, and the 180° reversal at vertex 94 is the largest.
- The owner's brief names checkpoints 2 to 5 in walking order after Gate 3. The road they sit on is the inbound road, walked in reverse. That fits an out-and-back from a dead-end gate, and it matches the routed-foot result for Gate 3 to the court (2,390.8 m, in `tools/data/block1-geospatial-reference.geojson`). It does not confirm the owner's walk. Confirm with the owner whether the return leg follows the same road.

## Confirmed and unsourced

Confirmed by OSM:
- Kompleks Kerinci residential area, with checkpoint 0 inside or within 5 m of it.
- Gate 3 PT CPI road end, with checkpoint 1 within 0.03 m.
- Merapi basketball pitch (way 887556859), with the route end 17.8 m from its boundary.
- Taman Kolaborasi exists as a park in OSM, but not at checkpoint 5 and not on the route.
- Buildings, roads, barriers, and landuse in the route envelope, as counted above.

Not sourced, so no position was invented:
- Sibayak Complex, Tangki Putih, and the Gate 3 Main Road turn.
- The court fence and the court entrance or gate.
- Street lamps, trees, building levels or roof data, road widths, and any Duri park near the route.
- Elevation. No DEM values are used here.

## Data discrepancies in the repo

- `tools/data/block1-geospatial-reference.geojson` and `docs/evidence/block1-route/source-register.md` list the pitch centroid as (118.7, −53.9). The polygon's own vertices give (120.03, −50.64), which matches `docs/evidence/block1-site/source-register.md`.
- The route register says "no park named Taman Kolaborasi is mapped in the box". That is true for the old envelope, whose south edge (lat 1.249807) lies just north of the park's north edge (lat 1.249723). The park is mapped, just outside that envelope.

## Limits

- OSM geometry is contributor-mapped. Positional accuracy is unknown, and a feature missing from OSM is not evidence that it is absent.
- Overpass returns the state on the base timestamp. Later edits change these results.
- Junction detection matches shared endpoints only. T-junctions are not detected.
- Distances use the repo's local projection. Its error at this scale is small next to OSM's own positional error.

## Applied to release assets (2027-01-02 build)

`tools/assets/osm_barriers.py` reads `street-features-local.geojson`. `tools/assets/build_district_chunks.py` and `tools/assets/build_world.py` use it. The runtime route, checkpoints, and collision are unchanged.

- **Mapped fence.** OSM way 306143197 (`barrier=fence`, closed ring, 192 vertices, 4.63 km). The runtime route never crosses it (minimum distance 16.7 m). The segments inside the Block 1 box are in `block1.glb` (node `osm_barrier_fence`, 10 triangles). The rest is in the district chunks (428 triangles). Height 1.8 m is an estimate, because OSM has no height tag.
- **Mapped lift gates.** Nodes 8199155166 (0.8 m from runtime vertex 94) and 8199155167 (8.8 m from it), both `access=yes`. The release draws each as a 0.12 m post, 1.2 m estimated height (16 triangles). There is no bar and no collision.
- **Road surface.** Release district route segments take the `surface` tag of their nearest OSM centerline. Ways 306110873 and 888708329 are concrete and now render as `route_concrete`. Before, the district rendered every route segment as asphalt. The world already used these tags.
- **Buildings.** None added. Every building way within the 100 m footprint corridor was already in `docs/evidence/block1-route/footprints.geojson`. The nearest omitted ones are 104 m (907937515), 114 m (1447272989), 129 m (888708330), and 137 m (207169275) from the runtime route. Two of the omitted ways are closed `LineString`s, which the footprint builder drops (888708330, 306205215). They sit 57 m and 78 m from the owner's Wisma Antara to cafe route, which the footprint corridor does not include. Adding them is an owner decision. The change is small: they are closed rings with `building=yes`.
- **Not applied.** 137 of the 202 street highway ways are in neither road input. 53 of them carry a surface tag (38 asphalt, 15 concrete). Adding them would extend the road network, which the build does not do. Procedural features in the existing world (trees, lamps, bungalows, bins, bell, court fence) have no source in this extract. They were left unchanged and are recorded in `docs/ASSET_FOLLOWUPS.md`.

## Reproduce

From the repository root, with Python 3.13 and no network access for the second step:

```sh
python3 -I -B docs/evidence/block1-site/street-details/extract_route_vertices.py crates/sim/src/campsite_route_geometry.rs docs/evidence/block1-site/street-details/route-checkpoints.geojson
python3 -I -B docs/evidence/block1-site/street-details/build_street_details.py docs/evidence/block1-site/street-details tools
```

To refresh the raw files from Overpass, send each file in `queries/` with `curl -A block1-street-research/1.0 --data-urlencode data@<file> https://overpass-api.de/api/interpreter`, then rerun the build step. The build step sanitises the raw files again.
