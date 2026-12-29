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

## 5. Out of Scope (Pending World/Map Pass)
World/map assets (`block1.glb`, split UV2 lightmaps, Riau afternoon `.hdr` sky) are intentionally deferred per current task scope. When added, record OSM / aerial / HDRI provenance here before public release.
