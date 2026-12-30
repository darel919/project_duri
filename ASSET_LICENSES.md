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
- **Files:** `public/assets/block1/block1.glb`, `public/assets/block1/cafe_lightmap.png`, `public/assets/block1/court_lightmap.png`, and `public/assets/block1/env_afternoon.hdr`.
- **Provenance:** Geometry, PBR maps, split lightmaps, and the 512x256 Radiance sky are generated procedurally from the locked local-coordinate layout. The GLB also renders OSM road centerlines from the documented site extract using original mesh geometry and estimated widths. Its cafe shell contains original generic event-hall geometry informed by qualitative cues from the cited article photo. The GLB keeps its PBR maps embedded. The separate lightmaps are original PNG images referenced by the cafe and court UV2 coordinates. No OSM imagery, aerial imagery, third-party HDRI, or external world textures are included.
- **Limit:** The scene remains a procedural approximation. Its geometry has not been traced against verified site measurements or aerial imagery, and the afternoon sky is not a captured Riau HDRI. Meshopt/KTX2 compression validates delivery format and payload integrity; it does not verify site accuracy.

## 6. OpenStreetMap Site Evidence and Candidate
- **Source:** OpenStreetMap contributors, retrieved through Overpass API on 2026-12-30. The sanitized geometry extract and derived `site-footprints.geojson` are in `docs/evidence/block1-site/`.
- **License and attribution:** Open Database License 1.0 (ODbL-1.0). Attribute `© OpenStreetMap contributors` and link to [OpenStreetMap copyright and licence](https://www.openstreetmap.org/copyright). The GeoJSON is a derivative database; follow ODbL share-alike terms when distributing derived database geometry. The candidate and playable GLBs embed source attribution and license metadata.
- **Candidate output:** `tools/assets/build_osm_site_candidate.py` writes `block1_osm_context_candidate.glb` under the system temporary directory by default. It is not a checked-in or production game asset. If the GLB is later distributed, retain the OSM attribution and review ODbL obligations for the derivative geometry.
- **Playable world integration:** `tools/assets/build_world.py` reads the sanitized `site-footprints.geojson` and renders the OSM road centerlines that fall inside the existing gameplay corridor. It does not import OSM building or pitch surfaces or comparison markers. The PRD-locked court, cafe, gate, and direct gameplay road remain in their existing positions. Road widths are estimates, not measured edges. The generated GLB includes OSM attribution, source hashes, source way identifiers, and estimate metadata.
- **Other visual references:** A Cakap Riau article photo was inspected only for qualitative indoor-event-room features. Original geometry represents a pale floor and ceiling, track lighting, a projection screen, and a plain event backdrop. The photo was not downloaded into the repository, embedded, redistributed, or traced, and no reuse grant was located. Room dimensions and placement inside the existing cafe shell are estimates. Google Maps was consulted only to identify the venue; its imagery and user photos were not traced or included.
