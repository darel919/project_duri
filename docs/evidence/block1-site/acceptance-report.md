# Block 1 Site Evidence Acceptance Report

Date: 2026-12-30

## Result

**FAIL / NOT ACCEPTED as a verified 1:1 site world.** The OSM extract and isolated GLB are useful candidate evidence. They do not meet the PRD site-accuracy gate and are not integrated with the simulation.

| Acceptance area | Status | Evidence and remaining gap |
| --- | --- | --- |
| Coordinate scale and origin | Incomplete | The candidate uses the PRD WGS84-to-local constants, with `1.0 m/unit`, fixed origin `(1.251290, 101.203248)`, and the required `+X` east, `-Z` north axes. No surveyed baseline or independently measured control exists to verify real-world scale. |
| Horizontal geometry | Incomplete | OSM cafe way `173664276` is 26.41 m from the locked spawn point to its nearest footprint edge; the PRD cafe pin lies on or within the mapped footprint. OSM basketball way `887556859` has centroid `(120.030, -50.638)` m, 10.13 m from the locked PRD court anchor `(127.2, -57.8)` m. These are OSM-to-design differences, not survey residuals. OSM source accuracy is unspecified. |
| Feature completeness | Incomplete | The candidate uses OSM road centerlines and mapped building and pitch polygons. Road widths are estimates. Court lines, hoops, fence, gate, curbs, cafe veranda, counter, facade, and housing details are not traced from this data. |
| Elevation | Not verified | No site elevations, breaklines, licensed elevation raster, or vertical datum are available. The candidate is a flat visualization and cannot establish that relief is below the PRD `0.5 m` threshold. `elevation-survey.csv` has no measured rows. |
| Visual fidelity | Not accepted | The Cakap Riau event photo informed a separate generic interior hall graybox only. It does not show measured exterior geometry or a matched survey viewpoint. No authorized on-site capture with game-use permission is available; no human visual acceptance has been recorded. |
| Simulation and playability | Not integrated | The candidate GLB is isolated under the system temporary directory. No production GLB, collision geometry, simulation constants, or locked anchor was changed. The candidate cannot be treated as a playable replacement until a coordinated integration and collision review occurs. |

## Candidate file

The generator writes `block1_osm_context_candidate.glb` under `%TEMP%\project_duri_site_candidate\` by default, with `candidate-manifest.json` beside it. Candidate SHA-256: `EFC18BBDE3B552B022252B8CB39AB2221398C3CBDE869F617FF1D7759D989340`. It includes OSM source/license metadata, a flat local ground plane, cropped OSM road and polygon surfaces, explicit PRD/OSM comparison markers, and a reference-informed but dimension-estimated cafe event-hall graybox. The GLB container and source hash metadata were validated by the generator. No production asset was overwritten.

## Required follow-up evidence

- Surveyed WGS84 controls and horizontal accuracy for seating, cafe, court, gate, and route tie-ins.
- Authorized imagery or original captures with permission for game use, including exterior, veranda, court, fence, gate, street, and matched viewpoints.
- Verified road edges and widths, court markings, hoops, building heights, and relevant housing footprints.
- Elevation points or a specifically licensed raster with accuracy and vertical datum.
- Owner review against the PRD tolerances, with pass/fail results recorded separately for scale, geometry, elevation, and appearance.
