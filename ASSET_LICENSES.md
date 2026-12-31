# Asset Licenses & Provenance (`project_duri` / Komplek D)

All Block 1 **small game assets** currently checked into this repository were created originally for **Komplek D (`project_duri`)** with zero third-party copyrighted logos, trademarks, or external unlicensed downloads (satisfying PRD §6.5 IP scrub rules and §2.1 provenance tracking).

## 1. Original Procedural 3D Models (`.glb`, glTF 2.0)
- **Source / Generator:** `tools/assets/gltf_builder.py`, `tools/assets/build_characters.py`, `tools/assets/build_props.py`
- **Textures:** Synthesized procedurally via NumPy/SciPy/Pillow (embedded PNGs: Base Color, ORM `R=AO/G=Roughness/B=Metalness`, OpenGL Normal, Emissive).
- **License:** Project-original (compatible with `AGPL-3.0` / project asset rights).
- **Files:**
  - `public/assets/block1/player.glb`
  - `public/assets/block1/monkey.glb`
  - `public/assets/block1/boss_monkey.glb`
  - `public/assets/block1/props/*.glb` (15 gameplay props, pickups, upgrades, projectiles, arena props)

## 2. Original Procedural VFX Textures, Coat Variants & SVG Sprites
- **Source / Generator:** `tools/assets/build_vfx_and_ui.py`, `tools/assets/build_characters.py`
- **Files:**
  - `public/assets/block1/tex/monkey_bounty_albedo.png`, `monkey_helper_albedo.png`
  - `public/assets/block1/tex/blob_shadow.png`, `telegraph_ring.png`, `telegraph_lane.png`, `coin_beacon.png`, `water_droplet.png`, `sonic_ring.png`, `dust_puff.png`
  - `app/assets/icons/hud-sprite.svg`
  - `public/favicon.svg`

## 3. Original Synthesized Mono AAC SFX (`.m4a`, 48 kHz, 48 kbps)
- **Source / Generator:** `tools/assets/generate_sfx.py` (NumPy/SciPy physical-inspired acoustic synthesis) -> `tools/assets/encode_sfx.ps1` (Windows Media Foundation AAC encoder).
- **Files:** `public/assets/block1/sfx/*.m4a` (all 8 PRD §14 manifest clips: `step_skate`, `coin_bank`, `monkey_chatter`, `hit_screech`, `tool_fire`, `court_bell`, `boss_slam`, `shop_chime`).

## 4. Generated Raster Art (Icons)
- **PWA App Icons** (`public/icons/icon-192.png`, `icon-512.png`, `icon-maskable-512.png`, `apple-touch-icon.png`): Generated originally for Komplek D via internal AI image generation (no text, no corporate marks).
- **Shop Upgrade Cards** (`public/assets/block1/ui/upgrade_*.png`):
  - `upgrade_banana.png`, `upgrade_blaster.png`, `upgrade_megaphone.png`, `upgrade_stamina.png`, `upgrade_drone.png`: Generated originally for Komplek D via internal AI image generation.
  - `upgrade_skateboard.png`: Rendered directly from `public/assets/block1/props/skateboard.glb` via `tools/assets/render_previews.py`.

## 5. Procedural Block 1 World
- **Source / Generator:** `tools/assets/build_world.py`, `tools/assets/site_geometry.py`, and `tools/assets/gltf_builder.py`.
- **Files:** `public/assets/block1/block1.glb`, `public/assets/block1/cafe_lightmap.png`, `public/assets/block1/court_lightmap.png`, `public/assets/block1/cafe_lightmap.ktx2`, `public/assets/block1/court_lightmap.ktx2` (UASTC runtime lightmaps generated from the PNG sources), and `public/assets/block1/env_afternoon.hdr`.
- **Provenance:** Geometry, PBR maps, split lightmaps, and the 512x256 Radiance sky are generated procedurally from the locked local-coordinate layout. The GLB also renders OSM road centerlines from the documented site extract using original mesh geometry and estimated widths. Its cafe shell contains original generic event-hall geometry informed by qualitative cues from the cited article photo. The basketball court has original 5 cm line geometry on the PRD's 28 m x 15 m playing area, centered on the locked gameplay court. Boundary and line dimensions follow FIBA Official Basketball Rules 2024, Rule 2; court arcs remain centered on the existing gameplay hoop positions, so this is not a complete regulation layout. OSM way 887556859 is used only as a basketball and two-hoop classification cross-check; its polygon is not used for static court placement. The GLB keeps its PBR maps embedded. The separate lightmaps are original PNG images referenced by the cafe and court UV2 coordinates. No OSM imagery, aerial imagery, third-party HDRI, or external world textures are included.
- **Limit:** The scene remains a procedural approximation. Its geometry has not been traced against verified site measurements or aerial imagery, and the afternoon sky is not a captured Riau HDRI. Meshopt/KTX2 compression validates delivery format and payload integrity; it does not verify site accuracy.

## 6. OpenStreetMap Site Evidence and Candidate
- **Source:** OpenStreetMap contributors, retrieved through Overpass API on 2026-12-30. The sanitized geometry extract and derived `site-footprints.geojson` are in `docs/evidence/block1-site/`.
- **License and attribution:** Open Database License 1.0 (ODbL-1.0). Attribute `© OpenStreetMap contributors` and link to [OpenStreetMap copyright and licence](https://www.openstreetmap.org/copyright). The GeoJSON is a derivative database; follow ODbL share-alike terms when distributing derived database geometry. The candidate and playable GLBs embed source attribution and license metadata.
- **Candidate output:** `tools/assets/build_osm_site_candidate.py` writes `block1_osm_context_candidate.glb` under the system temporary directory by default; that standalone file is not a checked-in or production game asset. With `--candidate` it instead writes the checked-in developer bundle under `public/assets/site-candidate/` (see "Fidelity candidate" below). Retain the OSM attribution and review ODbL obligations for the derivative geometry wherever the GLB is distributed.
- **Playable world integration:** `tools/assets/build_world.py` reads the sanitized `site-footprints.geojson` and renders the OSM road centerlines that fall inside the existing gameplay corridor. It does not import OSM building or pitch surfaces or comparison markers. The PRD-locked court, cafe, gate, and direct gameplay road remain in their existing positions. The painted 28 m x 15 m court layout follows the PRD design size; its as-built line position is unverified. Road widths are estimates, not measured edges. The generated GLB includes OSM attribution, source hashes, source way identifiers, and estimate metadata.
- **Other visual references:** A Cakap Riau article photo was inspected only for qualitative indoor-event-room features. Original geometry represents a pale floor and ceiling, track lighting, a projection screen, and a plain event backdrop. The photo was not downloaded into the repository, embedded, redistributed, or traced, and no reuse grant was located. Room dimensions and placement inside the existing cafe shell are estimates. Google Maps was consulted only to identify the venue; its imagery and user photos were not traced or included.

## 7. Streamed Campsite Route Context

- **Source / generator:** `tools/assets/build_district_chunks.py` reads `docs/evidence/block1-route/footprints.geojson` and `docs/evidence/block1-route/worldcover-cells.geojson`, converts their WGS84 geometry to the locked local frame, clips the meshes to 256 m chunks, and excludes the Block 1 world bounds.
- **OpenStreetMap footprints:** Attribute `© OpenStreetMap contributors` and link to [OpenStreetMap copyright and licence](https://www.openstreetmap.org/copyright). The mapped building polygons are distributed as derivative ODbL-1.0 geometry. The source extract was retrieved through Overpass on 2026-12-30. The 16 mapped buildings have no OSM `height`, `building:levels`, `building:material`, or `roof:material` tags. Their massing uses a uniform estimated height of 4.0 m, generic rendered masonry/plaster walls, and a muted neutral roof finish. These dimensions and materials are visual estimates, not surveyed or source-verified properties.
- **ESA WorldCover:** The ground surfaces use the 2021 v200 10 m classification from tile `N00E099`, available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) with [dataset DOI](https://doi.org/10.5281/zenodo.7254221). Attribute `© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium`. Only `grassland` and `tree_cover` cells are rendered as broad flat cover polygons. The cells do not place individual trees or claim current vegetation edges.
- **Elevation and road visibility:** No verified elevation is used. Ground cover and building bases sit at local `Y=0` as a modeling baseline, not a measured ground elevation. The checked DEMNAS samples returned no-data, as recorded in `docs/evidence/block1-route/elevation-source-check.json`. The existing estimated-width road ribbon remains at local `Y=0.01` above ground cover. Each source layer is clipped outside the existing Block 1 bounds.
- **Runtime delivery:** The generated chunks and `spatial-chunks.v1.json` are streamed through `app/engine/spatial-world.ts`. GLB extras retain corrected source attributions, licenses, evidence-file hashes, source resolution, and the estimated building model. The chunk builder gates chunk bytes, resident bytes, manifest size, draw calls, and visible triangles against the runtime limits.

## Fidelity candidate

Candidate road surfaces and streamed district shapes under `public/assets/site-candidate/` use the same OpenStreetMap attribution and ODbL-1.0 terms as the pinned [site](docs/evidence/block1-site/source-register.md) and [route](docs/evidence/block1-route/source-register.md) evidence. Candidate land-cover surfaces use the same ESA WorldCover 2021 v200 source and CC BY 4.0 attribution listed above. The candidate retains the original procedural landmark meshes pending independent evidence.
