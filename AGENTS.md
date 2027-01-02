# AGENTS.md — Komplek D (`project_duri`)

Concise onboarding & contract guide for future LLM/coding agents working in this repository.

## 1. Project Identity & License

- **Public Title:** `Komplek D`
- **Internal Codename / Repo:** `project_duri`
- **WASM Crate:** `project_duri_sim` (`crates/sim/`)
- **Scope:** Block 1 vertical slice — a meter-scale browser-based extraction & chase game set around Rock'an Cafe and the adjacent basketball court (`7623+PQC`) in Duri, Riau.
- **Target Platforms:** Mobile & tablet landscape web (touch first-class), desktop browser (lazy KB/M takeover).
- **Licensing:**
  - Source code: **`AGPL-3.0-only`** (see [LICENSE](LICENSE) and `crates/sim/Cargo.toml`).
  - 3D/audio/icon assets: tracked separately in [ASSET_LICENSES.md](ASSET_LICENSES.md).
- **Save Key (`localStorage`):** `project_duri.save.v1` (guarded by `try/catch`, schema v1 in `app/engine/save.ts`).
- **DOM / CSS Prefix:** `data-pd-*`.

## 2. Current Repository Layout & Status

| Path | Status | Contents |
| :--- | :--- | :--- |
| `crates/sim/` | Implemented | Pure-Rust zero-dependency fixed-timestep simulation (`lib.rs`, `types.rs`, `world.rs`, `collision.rs`, `player.rs`, `cafe.rs`, `monkey.rs`, `boss.rs`, `economy.rs`, `audio.rs`, `campsite_route.rs`, `campsite_route_geometry.rs`, `candidate_site.rs`). |
| `app/engine/bridge.ts` | Implemented | Zero-copy WASM bridge exposing `InputState`, `HudDelta`, `MetaDelta`, `TransformSlots`, `PickupSlots`, `SfxEventRing` with detached-buffer guards. |
| `app/engine/save.ts` | Implemented | `localStorage` save schema v1 load/validate/write/reset helpers. |
| `app/assets/icons/hud-sprite.svg` | Implemented | 21-symbol SVG HUD sprite matching PRD §15. |
| `public/assets/block1/` | Implemented (manifest package `8.72 MB`, `9,143,972` bytes) | Procedural world `block1.glb` with split cafe/court lightmaps (PNG sources + KTX2 runtime files) and `env_afternoon.hdr`; `player.glb`, `monkey.glb`, `boss_monkey.glb`, 15 props under `props/`, 8 mono AAC SFX under `sfx/`, 9 textures under `tex/`, 6 shop icons under `ui/`, and `manifest.json`. |
| `public/assets/site-candidate/`, `public/assets/district/campsite/` | Implemented | Developer fidelity candidate (candidate world/WASM, 53 streamed chunks, feature ledger, site hash `4c67672a…`) and the default release's 33 streamed campsite chunks. The candidate is not promoted; see [fidelity-candidate.md](docs/evidence/block1-site/fidelity-candidate.md). |
| `public/icons/`, `public/favicon.svg`, `public/manifest.webmanifest` | Implemented | PWA icons (`192`, `512`, `maskable-512`, `apple-touch-icon`) and landscape fullscreen manifest. |
| `tools/geo_to_local.py` | Implemented | `f64` WGS84/GeoJSON -> local `(x, z)` meter converter for `world.rs` / Blender. |
| `tools/assets/` | Implemented | Reproducible pure-Python GLB builder, character/prop/VFX/UI generators, SFX synth + WinRT AAC encoder, software preview renderer, and asset validator. |
| `docs/ASSET_FOLLOWUPS.md` | Active | Tracks pending `upgrade_skateboard.png` regeneration (quota-blocked), the open independent site-verification gate for the generated world assets, and optional M4 compression/upgrades. |

The Nuxt app, game HUD and Three.js engine are implemented. The default game loads `public/assets/block1/block1.glb` with lightmaps, afternoon HDR and streamed district chunks. The procedural fallback exists for load errors. The developer candidate uses its own asset root and site hash. See [candidate verification](docs/evidence/block1-site/fidelity-candidate.md) for source pins, status and build commands.

## 3. World Coordinate & Geo-Anchor Contract

- **Units:** `1.0 unit = 1.0 m`, with no map compression. Independent site verification is still pending.
- **Axes:** glTF 2.0 / Three.js right-handed **`+Y` Up**, **`+X` East**, **`-Z` North** (`+Z` South). Character/prop forward is **`-Z`**.
- **Locked Origin `(0.0, 0.0, 0.0)`:** WGS84 `(1.251290, 101.203248)` — reference coordinate datum and existing gameplay spawn near Rock'an Cafe (`SPAWN_POS = RESPAWN_POS`, `safe_zone = true`).
- **Locked gameplay Boss Arena (`7623+PQC`):** `COURT_CENTER = (+127.2, 0.0, -57.8)` (`139.7 m` ENE straight-line from seating).
- **Landmark promotion:** Keep the datum stable. Record proposed physical and gameplay changes with uncertainty in the candidate. Moving the locked anchors requires authorized evidence and a documented owner decision.
- **Conversion:** Always compute WGS84 offsets in `f64` via `tools/geo_to_local.py` before emitting `f32` meters to `world.rs` or glTF.

## 4. Non-Negotiable Architecture & Performance Invariants

Keep TypeScript strict type checking enabled and run it before handing off TypeScript changes. Run the project linter when configured and fix the underlying violations. Do not suppress diagnostics with ignore directives, rule disables, file exclusions, or weaker configuration.

Do not add source code comments of any kind. Use clear names, straightforward control flow, and explicit types. If a change needs a comment to be understandable, simplify the code until the intent is clear from the implementation.

The parent agent owns routine implementation and delegation decisions. Use the available evidence, make reasonable reversible assumptions, and keep taking the next authorized step until the task is complete or the owner redirects the work. Share material progress without asking for routine approval. Ask the owner only when a decision genuinely requires their input, authorization is missing, or a blocker prevents further meaningful progress.

Agents and subagents coordinate directly with peers and the parent through agent messaging when their work intersects. Share file ownership, interface changes, dependencies, blockers, and handoff timing with the affected agents. If you need a change in another agent's files, message the owner and agree who will make it before editing. The parent shares agent contacts and ownership at delegation, resolves conflicts, and relays messages when direct messaging is unavailable.

Every delegated task requires two reviews before the parent accepts it:

1. **Subagent self-review.** Before handing off, inspect the actual changes or deliverable against the task requirements, run relevant checks, and report the results and any gaps.
2. **Independent parent review.** Inspect the actual changes or deliverable against the original request and independently verify the relevant behavior. Resolve findings and recheck the corrected work before accepting it.

After both reviews pass, the parent promptly commits and pushes each completed implementation package to the active PR branch. Keep commits scoped to their packages and run an integration check after all packages land on the branch.

1. **Zero-Copy ABI Lock (`1,780 B` total):** Never change `#[repr(C)]` struct field offsets or sizes in `crates/sim/src/types.rs` without updating `app/engine/bridge.ts` in the same commit. Always check/rebuild views if WASM memory detaches.
2. **No Per-Frame Vue Reactivity:** Never put per-frame transforms, timers, or touch deltas into Vue `ref` / `reactive` state. Poll `HudDelta`/`MetaDelta` at `5–10 Hz`; move stick DOM via `translate3d`.
3. **Renderer Rules:** Use Three.js `WebGPURenderer` + **TSL** node materials (dual WGSL/GLSL) with automatic WebGL2 fallback (`?renderer=webgl`). **Never** use raw GLSL `ShaderMaterial`. Call `compileAsync` + 1 offscreen VFX warm-up frame before dismissing loading screen.
4. **Banned Dependencies & CSS:**
   - **No** `backdrop-filter: blur()`.
   - **No** physics engines (Rapier/PhysX) — keep custom capsule vs AABB/`Obb2d` in `crates/sim/src/collision.rs`.
   - **No** `SharedArrayBuffer` / COOP / COEP multithreading requirements (single-threaded WASM only).
   - **No** global shop button outside Rock'an Cafe's veranda trigger (`context_id = 3`).
5. **Budgets (Mobile Baseline):**
   - Initial download `< 15 MB` (`< 25 MB` desktop); current manifest package is `8.72 MB` (`9,143,972` bytes).
   - WASM binary `< 300 KB` gzip.
   - VRAM `<= 150 MB`, draw calls `< 100`, visible tris `<= 150,000`, DPR capped at `1.5` (auto-steps down if `< 45 FPS`).
   - Asset triangle caps: `player.glb <= 4,500`, `monkey.glb <= 1,800` (cloned 12x), `boss_monkey.glb <= 6,000`.
6. **File Ownership Boundaries (if parallelizing):**
   - Simulation: `crates/sim/**`
   - Rendering: `app/engine/renderer.ts`, `assets.ts`, `sync.ts`
   - HUD/Input: `app/components/**`, `app/assets/css/hud.css`, `app/engine/pointer.ts`
   - Assets & tools: `tools/assets/**`, `public/assets/**`

## 5. Key Simulation / Asset Mappings

- **`TransformSlots` (33 × 8 `f32`):**
  - `0`: Player (`anim_id`: `0` idle, `1` run, `2` jump; `flags=1.0` skate)
  - `1`: Camera spring-arm
  - `2`: Boss (`boss_phase`: `0` Idle, `1/2/3` Waves, `11/12` Retreats, `99` Defeated)
  - `3..14`: 12 pooled monkeys (`3..5` reserve for Boss Phase 2 helpers; `flags`: `1.0` Bounty, `2.0` BossHelper)
  - `15`: `CoinDropCluster`
  - `16`: `court_gate`
  - `17..20`: Boss telegraphs & shockwave rings
  - `21..32`: Projectiles (`Shot.kind`: `1` banana, `4` player coconut, `5` monkey twig-coconut lob, `6` boss coconut volley, `7` boss trash bin toss)
- **`PickupSlots` (32 × 4 `f32`):** kind `1` `snack_coin` (`18`), `2` `supply_crate` (`6`), `3` `stamina_mango` (`3`), `4` `court_coconut` (slot `27`).
- **`upgradesMask` bits (`0..5`):** `0` Skateboard (`120`), `1` Banana Decoy (`60`), `2` Water Blaster (`180`), `3` Megaphone (`250`), `4` Stamina T1 (`100`), `5` Scout Drone (`200`).
- **SFX Event IDs (`1..8`):** `1` `step_skate`, `2` `coin_bank`, `3` `monkey_chatter`, `4` `hit_screech`, `5` `tool_fire`, `6` `court_bell` (3D `maxDist 200 m`), `7` `boss_slam`, `8` `shop_chime`.

## 6. Common Commands

Rebuild and validate small assets (requires Python 3 with `numpy`, `scipy`, `pillow`; no Blender or `ffmpeg` required):

```powershell
python tools/assets/build_characters.py
python tools/assets/build_props.py
python tools/assets/generate_sfx.py
powershell -ExecutionPolicy Bypass -File tools/assets/encode_sfx.ps1
python tools/assets/build_vfx_and_ui.py
python tools/assets/render_previews.py
python tools/assets/validate_assets.py
```

Build the Rust WASM simulation with Bun (requires `cargo` + the `wasm32-unknown-unknown` target; `tools/assets/finalize_wasm.ts` runs `wasm-opt -Oz --enable-bulk-memory --enable-nontrapping-float-to-int` when available, falls back to the optimized Rust release artifact, and enforces the `< 300 KB` gzip budget):

```powershell
bun run build:wasm
python tools/assets/validate_assets.py
```

Commit the rebuilt `public/wasm/project_duri_sim.wasm` and refreshed `public/assets/block1/manifest.json` in the same PR. The Vercel build does compile Rust: its `bun run generate` runs `tools/assets/build_wasm.ts`, which installs rustup only on `VERCEL=1` or CI when Rust is missing and installs nothing elsewhere. The preview's WASM hash must match the committed binary (see `docs/STATIC_HOSTING.md`).

Run the app locally and type-check before handing off TypeScript changes:

```powershell
bun install --frozen-lockfile
bun run dev
bun run check
bun run generate
```

## 7. Asset & Follow-Up Notes

- `tools/assets/encode_sfx.ps1` uses built-in WinRT `MediaTranscoder` to produce mono 48 kHz / 48 kbps AAC `.m4a` files without `ffmpeg`.
- When adding external assets, record provenance in [ASSET_LICENSES.md](ASSET_LICENSES.md) and scrub corporate trademarks/gate codes prior to public release.
- See [docs/ASSET_FOLLOWUPS.md](docs/ASSET_FOLLOWUPS.md) before starting asset or map tasks.

## 8. Dependency & Tool Installs

- The owner gives standing approval for dependency and tool installs in this project. Agents never ask for install approval and install what the work needs immediately.
- This does not change memory or resource limits, or the rules for deleting data.
