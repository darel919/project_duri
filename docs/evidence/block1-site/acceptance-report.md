# Block 1 Site Evidence Acceptance Report

Date: 2026-12-31

## Result

**FAIL / NOT ACCEPTED as a verified 1:1 site world.** OSM road centerlines and qualitative cafe interior cues now contribute visible geometry to the playable static GLB. They do not meet the PRD site-accuracy gate. The simulation, collision data, and locked anchors remain unchanged.

| Acceptance area | Status | Evidence and remaining gap |
| --- | --- | --- |
| Coordinate scale and origin | Incomplete | The candidate uses the PRD WGS84-to-local constants, with `1.0 m/unit`, fixed origin `(1.251290, 101.203248)`, and the required `+X` east, `-Z` north axes. No surveyed baseline or independently measured control exists to verify real-world scale. |
| Horizontal geometry | Incomplete | OSM cafe way `173664276` is 26.41 m from the locked spawn point to its nearest footprint edge; the PRD cafe pin lies on or within the mapped footprint. OSM basketball way `887556859` has centroid `(120.030, -50.638)` m, 10.13 m from the locked PRD court anchor `(127.2, -57.8)` m. These are OSM-to-design differences, not survey residuals. OSM source accuracy is unspecified. |
| Feature completeness | Incomplete | The playable world renders clipped OSM road centerlines with estimated widths and original cafe event-hall details guided by general photo cues. A 28 m x 15 m PRD-sized court marking layout is now visible at the locked gameplay court; it is not traced or verified against an as-built court. OSM building and pitch polygons and candidate comparison markers are not imported as production surfaces. |
| Elevation | Not verified | No site elevations, breaklines, licensed elevation raster, or vertical datum are available. The candidate is a flat visualization and cannot establish that relief is below the PRD `0.5 m` threshold. `elevation-survey.csv` has no measured rows. |
| Visual fidelity | Not accepted | The Cakap Riau event photo informed general indoor-room cues only. It does not show measured exterior geometry or a matched survey viewpoint. No authorized on-site capture with game-use permission is available; no human visual acceptance has been recorded. |
| Simulation and playability | Partially integrated | The production generator emits OSM road surfaces, original cafe event-hall detail, and static court markings. Existing collision volumes and PRD landmark positions remain unchanged. The new court mesh is visual only and does not verify site geometry or collision against a survey. |

## Candidate file

The generator writes `block1_osm_context_candidate.glb` under `%TEMP%\project_duri_site_candidate\` by default, with `candidate-manifest.json` beside it. Candidate SHA-256: `EFC18BBDE3B552B022252B8CB39AB2221398C3CBDE869F617FF1D7759D989340`. It includes OSM source/license metadata, a flat local ground plane, cropped OSM road and polygon surfaces, explicit PRD/OSM comparison markers, and a reference-informed but dimension-estimated cafe event-hall graybox. The GLB container and source hash metadata were validated by the generator. No production asset was overwritten.

## Playable world integration

`tools/assets/build_world.py` reads the ODbL `site-footprints.geojson`, converts WGS84 coordinates through the PRD projection constants, clips OSM road centerline segments to the gameplay corridor, and generates estimated-width road surfaces. Coincident centerline segments are deduplicated. The existing direct cafe-to-court road remains, with OSM roads appearing as intersecting site context. No OSM pitch, OSM building surface, or PRD/OSM marker is added to the production GLB. A separate single-mesh `court_markings` node adds 5 cm lines on the PRD 28 m x 15 m playing area without changing the locked court center, gate, fence, hoops, or simulation collision. Boundary and line dimensions follow FIBA Official Basketball Rules 2024, Rule 2; three-point and restricted-area arcs stay aligned to the existing gameplay hoop positions, so the layout is not fully regulation-compliant. OSM way `887556859` remains a semantic cross-check only because its source polygon is offset and rotated relative to the locked playable layout. The existing `basketball_court` and `cafe_shell` node names and lightmap UV contract are retained.

The existing cafe exterior shell dimensions and location remain fixed. Original geometry inside that shell represents a pale floor and ceiling, track lighting, a projection screen, and a plain backdrop. Interior dimensions and placement are estimated; the photo is not bundled or traced. These visual additions do not change simulation collision.

The regenerated world contains 24 clipped road segments from six OSM ways; no coincident centerline segments were found in this extract. The new `court_markings` node is one static mesh with 378 triangles. Its compressed GLB bounds are `28.094 m x 15.398 m`: the 28 m x 15 m playing area includes 5 cm boundary lines, and the centerline extends 0.15 m past each sideline. The compressed `block1.glb` is 3,464,036 bytes with 73,034 triangles, 378 more than the prior 72,656-triangle asset. The full manifest package is 9,140,397 bytes (`8.72 MB`) against the `<15 MB` mobile budget and the world remains below the `80,000`-triangle generator limit. The cafe and court lightmap dimensions and UV1 node contracts remain valid. This is asset-budget evidence, not a frame-time or device-performance result.

## Required follow-up evidence

- Surveyed WGS84 controls and horizontal accuracy for seating, cafe, court, gate, and route tie-ins.
- Authorized imagery or original captures with permission for game use, including exterior, veranda, court, fence, gate, street, and matched viewpoints.
- Verified road edges and widths, court markings, hoops, building heights, and relevant housing footprints.
- Elevation points or a specifically licensed raster with accuracy and vertical datum.
- Owner review against the PRD tolerances, with pass/fail results recorded separately for scale, geometry, elevation, and appearance.
