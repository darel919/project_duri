# Block 1 route footprints and elevation source check

Checked 2026-12-30 UTC. This evidence covers the committed Cafe-to-Gate 3 pedestrian route and the Gate 3-to-court pedestrian approach in `tools/data/block1-geospatial-reference.geojson`. It does not change runtime geometry or establish survey accuracy.

## Route coverage

| Route | Stored length | Vertices |
| --- | ---: | ---: |
| Cafe to Gate 3 | 2,629.8 m | 95 |
| Gate 3 to court approach | 2,389.0 m | 88 |

Both data products use a 100 m half-width around these stored route centerlines. The OSM query envelope is about 1,490.71 m by 1,512.49 m, or 2.255 km². These are route and query coverage measurements, not evidence that the map data is complete.

## OpenStreetMap vector data

`overpass-snapshot.json` records an Overpass API response with base timestamp `2026-12-30T14:31:28Z`, retrieved at `2026-12-30T14:32:45Z`. The query envelope is `[south 1.249806762, west 101.192596766, north 1.263485238, east 101.205991234]`. The sanitized snapshot contains 153 ways. It preserves OSM id, version, timestamp, selected geometry tags, and coordinates. Name, operator, and address tags are removed.

`footprints.geojson` contains 26 unique source polygons intersecting the 100 m corridor: 16 building polygons, 4 `landuse` areas, and 7 `leisure` areas. Counts overlap where one OSM object has more than one mapping class. No `natural` or explicit `landcover` polygon is mapped within the corridor. Ninety-nine queried ways were open or invalid as polygon rings and were not exported. Large `landuse` or recreation polygons retain their complete OSM geometry and can extend beyond the route corridor and query envelope.

Source: [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), retrieved through the [Overpass API](https://overpass-api.de/api/interpreter). License: ODbL-1.0. OSM does not publish per-feature positional accuracy or a completeness guarantee. An unmapped feature is not evidence that the real feature is absent.

Integrity:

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
