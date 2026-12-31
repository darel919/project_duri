<img src="assets/icon.svg" width="64" height="64" alt="Komplek D icon">

# Komplek D

**Komplek D** (`project_duri`) is a meter-scale browser extraction-and-chase game set around Rock'an Cafe and the adjacent basketball court in Duri, Riau. Scavenge supplies, dodge or distract the wild macaques, sprint back to the cafe veranda to bank your coins, buy upgrades, and take on the Giant Monkey boss locked inside the court.

The game is a static Nuxt/Vue app: a pure-Rust simulation compiled to single-threaded WebAssembly drives gameplay at a fixed timestep, and Three.js renders it (WebGPU primary, WebGL2 fallback). Touch landscape controls are first-class; keyboard and mouse take over lazily on desktop.

## Status

- The Block 1 vertical slice is implemented: simulation, HUD, renderer, save schema v1, and the procedural Block 1 world (`public/assets/block1/block1.glb` with split lightmaps and a procedural afternoon sky).
- A higher-fidelity site candidate (OSM-derived roads and streamed district chunks under `public/assets/site-candidate/`) exists for development comparison at `?site=candidate`. It is **not** promoted: independent site verification (surveyed controls, elevations, matched imagery, human visual review) is still pending, so the site-accuracy gate remains not accepted. See [docs/evidence/block1-site/acceptance-report.md](docs/evidence/block1-site/acceptance-report.md) and [docs/evidence/block1-site/fidelity-candidate.md](docs/evidence/block1-site/fidelity-candidate.md).
- [PRD.md](PRD.md) is the locked design baseline (v1.5). Where the PRD describes targets, the evidence reports under `docs/evidence/` record what is actually verified.

## Quick start

Requires [Bun](https://bun.sh) >= 1.5.0.

```powershell
bun install --frozen-lockfile
bun run dev
```

Open the printed local URL in a landscape browser or device. For a production static build:

```powershell
bun run generate
bun tools/assets/compress_static.ts .output/public
```

The static output is served from `.output/public`; see [docs/STATIC_HOSTING.md](docs/STATIC_HOSTING.md) for Caddy/Vercel caching and compression behavior.

## Controls

- **Touch:** left stick to move, right side drag to look, on-screen buttons for jump, tool, and context actions. The shop only opens at the cafe veranda.
- **Keyboard/mouse:** `WASD`/arrow keys to move, `Shift` to sprint, `Space` for jump/action, `E` to interact, mouse pointer-lock to look around.

URL flags: `?debug=1` shows the debug overlay, `?timing=1` adds timing metrics, `?renderer=webgl` forces the WebGL2 renderer, and `?site=candidate` runs the developer fidelity candidate described above.

## Project layout

| Path | Contents |
| :--- | :--- |
| `crates/sim/` | Pure-Rust zero-dependency fixed-timestep simulation (`project_duri_sim`), built to WASM. |
| `app/engine/` | TypeScript engine: zero-copy WASM bridge, save/load, Three.js renderer, asset loading, spatial streaming, input, audio, debug overlay. |
| `app/pages/`, `app/components/`, `app/assets/` | Nuxt game page, HUD components, HUD CSS and the SVG icon sprite. |
| `public/assets/block1/` | Default release assets: world GLB, characters, props, SFX, textures, shop icons, `manifest.json`. |
| `public/assets/site-candidate/` | Developer fidelity candidate: candidate world/WASM, 40 streamed district chunks, feature ledger. |
| `public/assets/district/campsite/` | Streamed district chunks used by the default release (23 chunks). |
| `public/wasm/` | Committed release simulation binary served by static builds. |
| `tools/assets/` | Reproducible asset generators (characters, props, world, district chunks, SFX), compression pipeline, previews, and `validate_assets.py`. |
| `tools/data/`, `tools/geo_to_local.py` | Geospatial reference data, route/site evidence builders, and the WGS84-to-local-meters converter. |
| `docs/evidence/` | Source registers and verification reports for the site and route evidence. |

## Development commands

```powershell
bun run check            # strict TypeScript checks (app + tools)
bun run generate         # static Nuxt build into .output/public
bun run build:wasm       # rebuild crates/sim to public/wasm/project_duri_sim.wasm (enforces the 300 KB gzip budget)
python tools/assets/validate_assets.py   # refresh public/assets/block1/manifest.json
cargo test -j2 --manifest-path crates/sim/Cargo.toml
```

`build:wasm` runs `tools/assets/finalize_wasm.ts`, which size-optimizes with `wasm-opt` when available and otherwise uses the optimized Rust release artifact. After changing `crates/sim`, commit the rebuilt WASM and the refreshed manifest in the same PR; static deployments serve the committed binary. Rebuilding the procedural assets is documented in [AGENTS.md](AGENTS.md) section 6.

## Invariants

- World scale is exactly `1 unit = 1 m` in a right-handed `+Y` up, `+X` east, `-Z` north frame. The locked origin is WGS84 `(1.251290, 101.203248)` at the cafe; do not move locked anchors without authorized evidence and a documented owner decision.
- The Rust/TypeScript zero-copy ABI (1,780 bytes in `crates/sim/src/types.rs` and `app/engine/bridge.ts`) must change in lockstep on both sides.
- No per-frame game state in Vue reactivity, no physics engines, no `SharedArrayBuffer`/COOP/COEP requirements.
- Budgets: initial download under 15 MB mobile, WASM under 300 KB gzip, DPR capped at 1.5.

See [AGENTS.md](AGENTS.md) for the full contract guide for contributors and coding agents.

## Documentation

- [PRD.md](PRD.md) — locked Block 1 product and engineering spec.
- [AGENTS.md](AGENTS.md) — architecture invariants, file ownership, and common commands.
- [ASSET_LICENSES.md](ASSET_LICENSES.md) — asset provenance and licenses (project-original assets, OSM ODbL, ESA WorldCover CC BY 4.0).
- [docs/ASSET_FOLLOWUPS.md](docs/ASSET_FOLLOWUPS.md) — pending asset work and the site-verification acceptance gate.
- [docs/STATIC_HOSTING.md](docs/STATIC_HOSTING.md) — static deployment, caching, and precompression.
- [docs/evidence/block1-site/fidelity-candidate.md](docs/evidence/block1-site/fidelity-candidate.md) — candidate build, verification commands, and promotion evidence still required.
- [docs/evidence/block1-site/source-register.md](docs/evidence/block1-site/source-register.md) and [docs/evidence/block1-route/source-register.md](docs/evidence/block1-route/source-register.md) — pinned source data and hashes.
- [tools/data/README.md](tools/data/README.md) — geospatial route reference and recorded comparisons.

## License

Source code is licensed under **AGPL-3.0-only**; see [LICENSE](LICENSE). 3D, audio, and icon assets are tracked separately in [ASSET_LICENSES.md](ASSET_LICENSES.md), including OpenStreetMap (ODbL-1.0) and ESA WorldCover (CC BY 4.0) attributions for derived data.
