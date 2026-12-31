# Block 1 Site Source Register

## Reusable vector data

| Source | Retrieval and coverage | Coordinate system and resolution | License and attribution | Imported files and integrity |
| --- | --- | --- | --- | --- |
| OpenStreetMap contributors, queried through the [Overpass API](https://overpass-api.de/api/interpreter) | Retrieved 2026-12-30 around 08:01 AWST. Snapshot base timestamp: `2026-12-29T23:59:01Z`. Query bbox: south `1.2495`, west `101.2005`, north `1.254`, east `101.2065`. Query requested ways tagged `building`, `highway`, or `leisure=pitch`, plus way `887556859`, with metadata and geometry. The extract contains 75 ways. | WGS84 longitude/latitude (`EPSG:4326`). OSM supplies no per-feature horizontal accuracy for these ways and no fixed source map scale. Local projection uses the PRD constants and is exactly `1.0 m/unit`; this does not establish the real-world accuracy of source geometry. | ODbL-1.0. Attribute `© OpenStreetMap contributors`; link to [OpenStreetMap copyright and licence](https://www.openstreetmap.org/copyright). Derived databases remain subject to ODbL share-alike terms. | `openstreetmap-overpass-snapshot.json` SHA-256 `274D479DFEAB77A8636CF34B95DA43B93B3A4387D4E748D64123860F619F79D1`; `site-footprints.geojson` SHA-256 `C99FF5C1FEF6FD3F3AFB26229032D32E47EBAFE56DE1AA5271117B9F3179C144`. The saved snapshot removes name, operator, and address tags while preserving feature identifiers, versions, timestamps, geometry, and classification tags. The unfiltered Overpass response hash before this project filter was `EEE124BA9DEF1466150AF10FFE4F665DA98E517FFD40EA49E990DBC296FEB57F`. |

Reproduction:

```powershell
python tools/assets/build_osm_site_candidate.py
python tools/geo_to_local.py --geojson docs/evidence/block1-site/site-footprints.geojson
```

The exact OSM ways used for the site comparison are `173664276` (cafe-tagged building) and `887556859` (basketball pitch). The candidate also uses local road centerlines and nearby building and pitch ways from the query extract. OSM geometry is treated as a contributor-mapped reference, not survey truth.

The playable-world generator reads `site-footprints.geojson` for highway `LineString` centerlines that intersect the existing corridor bounds. It clips centerlines in projected local meters and creates original road surfaces with estimated display widths. It does not import the OSM cafe or basketball-pitch footprint as a production surface, and it does not add design-anchor markers. The existing PRD court and cafe anchors remain authoritative for gameplay.

The playable court now includes original 5 cm line geometry on the PRD's 28 m x 15 m playing area, centered at the locked gameplay court. OSM way `887556859` confirms the feature is tagged `sport=basketball`, `leisure=pitch`, and `hoops=2`, but its polygon is not used for placement: the documented centroid is 10.13 m from the locked PRD court center and its long axis is approximately perpendicular to the current gameplay layout. The line geometry is a design reference, not a traced or survey-verified court marking.

## Court geometry reference

FIBA, [Official Basketball Rules 2024, Rule 2](https://assets.fiba.basketball/image/upload/documents-corporate-fiba-official-rules-2024-v10a.pdf#page=6), supplies standard playing-area and line dimensions: a 28 m x 15 m court measured to the inner boundary edges, 5 cm lines, a 1.8 m center circle, 3.6 m free-throw lines, 4.9 m lane width, and a 6.75 m three-point arc. The generator uses these dimensions and adds the FIBA 0.15 m centerline extension. The center and free-throw geometry follow those dimensions; three-point and restricted-area arcs are centered on the existing gameplay hoop positions at +/-13.38 m from court center to preserve their alignment. The artwork therefore does not claim a fully regulation-compliant or as-built hoop layout. FIBA's text is a dimension reference only; no court diagram, site image, or geometry was copied.

## Visual references inspected but not imported

| Source | What it supports | Use and rights status |
| --- | --- | --- |
| Cakap Riau, [Belasan Wartawan di Duri Ikuti Sosialisasi Anugerah Jurnalistik Pertamina 2022](https://www.cakapriau.com/daerah/belasan-wartawan-di-duri-ikuti-sosialisasi-anugerah-jurnalistik-pertamina-2022/), 2022-10-06. Article image: [Picsart_22-10-06_14-08-01-057.jpg](https://www.cakapriau.com/wp-content/uploads/2022/10/Picsart_22-10-06_14-08-01-057.jpg). The article text places the event at Rockan Cafe Duri Camp. | The inspected photo shows an indoor event room with a hard light-colored floor, pale walls, a light ceiling, track-light rails and recessed lights, a large projection screen at the left, and an event backdrop on the far wall. | Publisher: Cakap Riau; photo creator is not identified on the page. Inspected in the browser as a qualitative visual reference only. No photo file was downloaded or bundled; SHA-256 was not computed. No explicit reuse grant was found. Do not redistribute the photo or claim the resulting graybox is a measured reconstruction. Room dimensions and placement in the building are estimated. |
| Google Maps place listing for [Rock’an Cafe, Komplek PHR (Komperta) Duri](https://www.google.com/maps/place/Rock%E2%80%99an+Cafe,+Komplek+PHR+(Komperta)+Duri/@1.2515342,101.2031836,17z/data=!3m1!4b1!4m6!3m5!1s0x31d37c896ca4022b:0xa2f5c1e5546c17ba!8m2!3d1.2515342!4d101.2031836!16s%2Fg%2F11bxjfjzpf?entry=ttu) | Venue identity and place listing only. | No imagery or user photo was used for geometry, textures, proportions, or placement. Google’s [Maps terms](https://www.google.com/help/terms_maps/) and [Earth and Maps guidelines](https://about.google/brand-resource-center/products-and-services/geo-guidelines/) were reviewed; Maps/Earth content is not a source for this candidate geometry. |
| BIG `CTSRT_2021_RIAU` imagery service | Possible orthophoto coverage lead. | Service metadata advertises imagery; no project reuse license was identified. | Not imported. [BIG image service metadata](https://geoservices.big.go.id/raster/rest/services/IMAGERY/CTSRT_2021_RIAU/ImageServer). |

Searches for an exact-site openly licensed photograph found no usable Commons or Openverse result. A Duri-area Flickr basketball photo was marked all rights reserved and was excluded. No aerial image, map tile, reviewer photo, or third-party texture is present in the evidence bundle or candidate GLB.

## Design references, not independent measurements

The origin, Plus Code coordinates, and all eight PRD §6.2 points are design references. `control-points.csv` preserves their coordinates and computed local positions while leaving measured coordinates, accuracy, elevation, and vertical datum blank. No field control, authorized site survey, ground elevation data, or camera calibration is available. Their absence is recorded in `acceptance-report.md`.

## Fidelity candidate inputs

The candidate pins the committed bytes from revision `9d9d8928abbe70fffa4c2603a422eb5b59767987`. The site file is also byte-identical at the frozen diagnostic revision `49380826a48d409540ae000a34bde5a264577caa`. The table records the Git bytes used by this build. The hashes in the earlier entry differ from these committed bytes.

| Source ID | Pinned input | SHA-256 | Candidate use and limits |
| --- | --- | --- | --- |
| osm-site-footprints | `site-footprints.geojson` | `16761b3d4fc01515a2d9cf46afc1bce16f93c1bbd0f23ff117f486dbc8b12b93` | Contributor geometry in WGS84. ODbL-1.0. Source feature timestamps are map edits. Observation dates and per-feature accuracy are unknown. |
| osm-site-snapshot | `openstreetmap-overpass-snapshot.json` | `2f7809de0ca37fed680bb0d2e54ce150eaaf20e141c54fa153cd2d44fdfff877` | Frozen Overpass response. Attribution, query and retrieval details above. |
| osm-route-snapshot | `../block1-route/overpass-snapshot.json` | `5c45bcc2274c2ab6d4b02f9149999b520191e5e8bef0b07df2192c1fb2bc4dd4` | ODbL-1.0 district source with independent query coverage. |
| osm-route-footprints | `../block1-route/footprints.geojson` | `8a6f766908ad9b9c1bd5065240376eb7f9be73af64a4af133116872a9b086a66` | Derived corridor polygons. No established building heights or measured setbacks. |
| worldcover-2021 | `../block1-route/worldcover-cells.geojson` | `fb8b6a72469d45cdba631d8693e2be2e755e64884190957e6d97a4bd9f149df6` | ESA WorldCover 2021 v200, nominal 10 m, CC BY 4.0. Historical context for land classes. |
| demnas-check | `../block1-route/elevation-source-check.json` | `0d567f5141b150c514322d4a5bfa70129a703361228b8cb766f147a0f5845000` | All three samples returned no data. Elevation stays unknown. |

The [route source register](../block1-route/source-register.md) contains source dates, envelope, terms and attribution for district data. The [fidelity candidate report](fidelity-candidate.md) tracks the independent evidence still needed.
