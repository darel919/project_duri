# Asset Follow-Ups (`project_duri` / Komplek D)

Tracks deferred or quota-blocked asset items from the Block 1 small-asset pass. All currently committed small game assets remain valid (`0` errors in `public/assets/block1/manifest.json`, `6.72 MB` total).

## 1. Regenerate `upgrade_skateboard.png` (Quota-Blocked)

- **Target Path:** `public/assets/block1/ui/upgrade_skateboard.png` (`256x256` PNG, square, center-cropped)
- **Current Fallback:** Rendered directly from `public/assets/block1/props/skateboard.glb` via `tools/assets/render_previews.py` on the matching `#121a17` dark forest-charcoal studio backdrop.
- **Reason Pending:** Image generator returned `HTTP 429 RESOURCE_EXHAUSTED` on retry (`2026-12-29T12:27:59Z`):
  > `You have exhausted your capacity on this model. Your quota will reset after 167h50m54s.`
- **Estimated Reset Window:** ~`2027-01-05` (~7 days from `2026-12-29`).
- **Prompt to Reuse (matches the other 5 shop icons):**
  > Generate a single clean square game shop item icon (no text, no labels, no watermark) of a worn wooden street skateboard with teal (`#14b8a6`) and warm amber (`#f59e0b`) graphic stripes on the underside, black grip tape visible on edge, silver metal trucks, cream urethane wheels. Style: grounded photorealistic studio product render on a solid dark forest-charcoal background (`#121a17`), soft warm tropical afternoon rim lighting, centered with generous padding, readable at small mobile sizes.
- **Post-Generation Steps:**
  1. Resize/crop the generated image to `256x256` PNG at `public/assets/block1/ui/upgrade_skateboard.png` (or run `python tools/assets/build_vfx_and_ui.py` after saving it with a matching prefix in the artifact dir).
  2. Update the `upgrade_skateboard.png` provenance line in `ASSET_LICENSES.md`.
  3. Re-run `python tools/assets/validate_assets.py` to refresh `public/assets/block1/manifest.json`.

## 2. World / Map Assets (Pending)

- `public/assets/block1/block1.glb` (Meshopt-compressed static Block 1 world + collision refs)
- Split UV2 lightmaps: Cafe Hero (`1024x1024`) and Court `7623+PQC` (`512x512`)
- World environment textures (asphalt, modular housing kit, foliage cutouts, bark, fence, decals, signage)
- `public/assets/block1/env_afternoon.hdr` (`512px` equirectangular Riau afternoon sky)

## 3. Optional Future Asset Upgrades

- **M4 Compression Pass:** Once `gltfpack` and `toktx` are available, transcode `.glb` meshes with Meshopt and textures to KTX2 (`UASTC` for hero/normals/ORM/lightmaps, `ETC1S` for albedos) per PRD §13.1.
- **Higher-Detail Art / Audio Swaps (Optional):** Any procedural `.glb` model or synthesized `.m4a` SFX can be replaced later with Blender-sculpted meshes or recorded masters as long as filenames, `1.0 unit = 1.0 m` Y-up scale, animation clip names, and capsule heights in `public/assets/block1/manifest.json` stay unchanged.
