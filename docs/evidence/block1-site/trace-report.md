# Block 1 OpenStreetMap trace report

This report describes a reproducible vector extract, not a site survey. OSM geometry and contributor accuracy are not independently verified.

- OSM snapshot base time: `2026-12-29T23:59:01Z`.
- Sanitized snapshot SHA-256: `274D479DFEAB77A8636CF34B95DA43B93B3A4387D4E748D64123860F619F79D1`.
- Ways in query extract: 75 (44 highway ways, 24 building-tagged ways, 7 sport pitches).
- CRS: WGS84 longitude/latitude (`EPSG:4326`); local conversion uses the PRD f64 constants and 1.0 m per unit.
- The GeoJSON preserves source coordinates. Candidate GLB coordinates are projected to local meters and converted to float32 only for glTF storage.

## Site geometry and anchor comparisons

- Cafe way `173664276`: local bounds x `-23.305..2.905` m, z `-45.678..-26.317` m; polygon area `503.2` m²; polygon centroid `(-10.201, -36.000)` m.
- The locked PRD seating origin `(0, 0)` is `26.41` m from the OSM cafe polygon edge. The PRD cafe pin is inside or on that polygon: `true`; its edge distance is `0.00` m.
- Basketball pitch way `887556859`: local polygon centroid `(120.030, -50.638)` m; area `547.8` m²; edge lengths `18.32` m and `29.89` m.
- Its centroid is `10.13` m from the locked PRD court anchor `(127.2, -57.8)` m. The polygon bounding-box dimensions are `22.53` m by `32.23` m.
- These values are OSM-to-design differences, not measured residuals. No independent control coordinates, survey accuracy, road edges, building heights, or elevation observations were available.

## Candidate assumptions

- Roads are centerlines in the OSM extract. Candidate display widths are visual estimates: tertiary 7.0 m, unclassified 5.0 m, residential 4.5 m, service 3.2 m, footway 1.6 m. None is asserted as measured width.
- Building and pitch surfaces use the OSM polygons at their source horizontal coordinates. Building heights, court markings, fence, hoops, gate, road edges, and terrain are not inferred from OSM geometry.
- The separate cafe hall graybox is a visual reference study from the Cakap Riau event photograph. Its dimensions and placement within the OSM building polygon are estimates; no photo pixels, logos, text, people, or textures are included.
- At candidate generation, no production GLB, simulation geometry, or locked anchor was changed. The candidate remains separate from the playable GLB; the later visual integration is documented in `acceptance-report.md`.

## Reproduction

```powershell
python tools/assets/build_osm_site_candidate.py
python tools/geo_to_local.py --geojson docs/evidence/block1-site/site-footprints.geojson
```
