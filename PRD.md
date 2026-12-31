# Komplek D (`project_duri`) - Product Requirements Document (PRD) & Block 1 Master Spec

- **Document Status:** Locked Baseline v1.5 (1:1 Real-World Spec Complete: GIS Pipeline, OBB Colliders, Split Lightmaps, Dual-Compass ABI, 180 m Bell Audio)
- **Date:** December 29, 2026
- **Public Title:** `Komplek D`
- **Internal Codename / Repo:** `project_duri`
- **Scope:** Block 1 Vertical Slice (Rock'an Cafe + Basketball Field + 1 Housing Supply Loop)
- **Platform:** Mobile & Tablet Landscape Web (Touch First-Class, KB/M Secondary) + Desktop Browser
- **Single-Source Rule:** This single file is the authoritative contract for product, art, audio, Rust simulation, Three.js rendering, Nuxt HUD, and parallel coding agents. Any change to structs, prices, or bounds must be updated here first.

---

## Table of Contents

1. [Product Vision, Target Audience & KPIs](#1-product-vision-target-audience--kpis)
2. [Document Control, Identity & Repository Layout](#2-document-control-identity--repository-layout)
3. [Player Personas, User Stories & Acceptance Criteria](#3-player-personas-user-stories--acceptance-criteria)
4. [FTUE / First-60-Seconds Flow](#4-ftue--first-60-seconds-flow)
5. [UI/UX Screen Flows, Modals & Microcopy Inventory](#5-uiux-screen-flows-modals--microcopy-inventory)
6. [World Coordinate System, Graybox & IP Scrub](#6-world-coordinate-system-graybox--ip-scrub)
7. [Core Gameplay Loop, Economy & Upgrades](#7-core-gameplay-loop-economy--upgrades)
8. [AI State Machines: Wild Monkeys & Anti-Cheese](#8-ai-state-machines-wild-monkeys--anti-cheese)
9. [Giant Evil Monkey Boss Specification](#9-giant-evil-monkey-boss-specification)
10. [Player Controller, Physics & Camera Spring-Arm](#10-player-controller-physics--camera-spring-arm)
11. [Rust/WASM Simulation & Zero-Copy ABI](#11-rustwasm-simulation--zero-copy-abi)
12. [Renderer Architecture: WebGPU Primary + WebGL2 Fallback](#12-renderer-architecture-webgpu-primary--webgl2-fallback)
13. [Asset Pipeline, Photorealism Tricks & VRAM Budget](#13-asset-pipeline-photorealism-tricks--vram-budget)
14. [Audio System & 8-SFX Manifest](#14-audio-system--8-sfx-manifest)
15. [Touch-First Input & Landscape HUD Specification](#15-touch-first-input--landscape-hud-specification)
16. [Persistence & Save Schema v1](#16-persistence--save-schema-v1)
17. [Accessibility & Localization Baseline](#17-accessibility--localization-baseline)
18. [PWA Manifest, Build Pipeline & Static Hosting Headers](#18-pwa-manifest-build-pipeline--static-hosting-headers)
19. [Debug Overlay, Profiling & Device Acceptance Matrix](#19-debug-overlay-profiling--device-acceptance-matrix)
20. [Risk Register, Open Verification Gates & Parallel-Agent Rules](#20-risk-register-open-verification-gates--parallel-agent-rules)
21. [Production Milestones & Exit Criteria](#21-production-milestones--exit-criteria)
22. [Explicit Non-Goals (Out of Scope for Block 1)](#22-explicit-non-goals-out-of-scope-for-block-1)

---

## 1. Product Vision, Target Audience & KPIs

### 1.1 Product Pitch
**Komplek D** is a grounded, photorealistic browser-based extraction and chase game set in a 1:1 recreation of a Duri, Riau residential compound. Players roam quiet tropical housing blocks around **Rock'an Cafe** and the adjacent basketball court, scavenge camp supplies, evade or distract packs of wild macaques, sprint or skate back to the cafe veranda to bank coins, buy upgrades, and defeat the **Giant Evil Monkey** locked inside the basketball court.

### 1.2 Core Design Pillars
1. **Grounded Local Realism:** Authentic proportions, humid afternoon Riau lighting, green tiled cafe veranda, and dense canopy haze contrast deadpan against absurd monkey mugging chaos.
2. **Risk-Reward Extraction:** Coins are never safe until you cross Rock'an Cafe's veranda safe zone. No global shop button; physical space dictates tension and safety.
3. **Touch-First Ergonomics:** Mobile and tablet landscape controls are canonical. Keyboard and mouse adapt lazily into the exact same Rust input buffer.
4. **Lean Browser Performance:** Hard 60 FPS mobile budgets, under 15 MB initial download, under 150 MB VRAM, under 300 KB gzip WASM, and zero thermal runaway.

### 1.3 Target Audience
- Indonesian and Southeast Asian mobile-first players who recognize compound life, *beruk* encounters, and local cafe culture.
- Indie web-game players on phones, tablets, and laptops looking for instant-load, no-install 3D gameplay.

### 1.4 Block 1 Success KPIs

| Category | Metric | Target | Measurement Method |
| :--- | :--- | :--- | :--- |
| **Cold Load** | Time to playable veranda (4G/Wi-Fi) | `< 8 s` on Wi-Fi, `< 15 s` on 4G | Real device Lighthouse / network throttle |
| **Download Size** | Block 1 initial transfer | `< 15 MB` mobile / `< 25 MB` desktop | Browser DevTools total transferred |
| **Runtime Speed** | Sustained FPS over 5-min session | `>= 55 FPS` (`Auto` DPR) on flagship phone; `>= 45-60 FPS` on tablet | `?debug=1` 60-frame rolling average |
| **Stability** | Tab crashes / WebGL/WebGPU losses | `0` across 15-min playtest loop | iOS Safari PWA + Chrome Android |
| **Core Loop** | First coin bank + first upgrade | Reachable inside `2 to 4 min` by a new player | Playtest observation |
| **Boss Clear** | Playable full boss clear with tools | Achievable within `3 to 5 min` of ringing bell | Playtest observation |

---

## 2. Document Control, Identity & Repository Layout

### 2.1 Naming & Licensing Contract

| Surface | Value | Notes |
| :--- | :--- | :--- |
| Public Title | `Komplek D` | Shown on title screen, HUD, PWA launcher |
| Internal ID / Repo | `project_duri` | Used across folders, build scripts, env vars |
| Rust WASM Crate | `project_duri_sim` | Located at `crates/sim`; outputs `project_duri_sim.wasm` |
| Save Key (`localStorage`) | `project_duri.save.v1` | Guarded with `import.meta.client` |
| DOM / CSS Attribute Prefix | `data-pd-*` | e.g., `data-pd-input-mode="kbm"`, `data-pd-state="3"` |
| Code License | `AGPL-3.0` | Source code only; 3D/audio assets tracked in `ASSET_LICENSES.md` |
| Package Manager & Build | `Bun` + `nuxt generate` | Fully static output; no Node SSR runtime needed |
| Hosting Target | Dokploy / Static CDN | Requires `application/wasm` MIME and Brotli/gzip |

### 2.2 Directory Structure

```text
project_duri/
|- MASTER_SPEC.md                 # Optional symlink or pointer to this PRD
|- PRD.md                         # This file (single source of truth)
|- ASSET_LICENSES.md              # Provenance for CC0/Mixamo models, HDRI, SFX
|- package.json                   # Bun scripts (build:wasm, dev, generate, check)
|- nuxt.config.ts                 # viewport-fit=cover, static generate config
|- tools/
|  `- geo_to_local.py             # f64 WGS84/OSM/GeoJSON -> local (x,z) m + Blender/world.rs snippet
|- crates/
|  `- sim/
|     |- Cargo.toml               # project_duri_sim, cdylib, opt-level="z"
|     `- src/
|        |- lib.rs                # WASM exports, fixed-timestep loop, save IO
|        |- types.rs              # #[repr(C)] ABI structs, constants, bitmasks
|        |- world.rs              # Block 1 AABBs + rotated OBB2d zones, supply nodes, bounty spawns
|        |- collision.rs          # Capsule vs AABB/OBB2d, step-up, slab raycast
|        |- player.rs             # Movement, skate physics, coyote/buffer, tool aim
|        |- cafe.rs               # Safe zone AABB, shop hysteresis, compass delta
|        |- monkey.rs             # 12-slot monkey FSM, boids separation, anti-cheese
|        |- boss.rs               # 3-phase Giant Monkey FSM, gate lock, telegraphs
|        |- economy.rs            # Coins, drop cluster, upgrades, bounties, bell gate
|        `- audio.rs              # 8-slot SfxEventRing push helper
|- app/
|  |- pages/
|  |  `- index.vue                # Mounts canvas, loading bar, rotate-guard, ?debug=1
|  |- components/
|  |  |- GameHud.vue              # Permanent buttons, SVG sprite, stick DOM, compass
|  |  |- ShopModal.vue            # Rock'an Cafe upgrade menu (mounts only on open)
|  |  `- PauseModal.vue           # Strictly 4 rows (Resume, Graphics, Audio, Reset)
|  |- assets/css/
|  |  `- hud.css                  # Safe-area vars, clamp() sizing, no backdrop-filter
|  `- engine/
|     |- loop.ts                  # rAF driver, dt clamp, pause/resume, auto-DPR
|     |- bridge.ts                # WASM init, memory detach guards, TypedArray views
|     |- pointer.ts               # Pointer Events floating stick + lazy KB/M adapter
|     |- renderer.ts              # WebGPURenderer + WebGL2 fallback + TSL materials
|     |- assets.ts                # GLB Meshopt + KTX2Loader + post-upload worker dispose
|     |- sync.ts                  # TransformSlots -> Player/Boss/12 Monkeys/Instanced
|     |- audio.ts                 # Single AudioContext, PannerNode, 8 mono buffers
|     |- save.ts                  # localStorage schema v1 read/validate/write/reset
|     `- debug.ts                 # 2 Hz ?debug=1 overlay (ms, FPS, draws, tris, backend)
`- public/
   |- manifest.webmanifest        # Fullscreen landscape PWA config
   |- wasm/
   |  `- project_duri_sim.[hash].wasm
   `- assets/block1/
      |- block1.[hash].glb        # Meshopt-compressed static world + collision refs
      |- player.[hash].glb        # Back-facing rigged player (idle/run/jump/skate)
      |- monkey.[hash].glb        # Single rigged base macaque cloned 12x + boss variant
      |- tex/*.ktx2               # UASTC (hero/normals/ORM/lightmap) & ETC1S (world)
      |- env_afternoon.[hash].hdr # 512px equirectangular Riau afternoon sky
      `- sfx/*.m4a                # 8 mono AAC SFX clips (fallback Web Audio synth)
```

---

## 3. Player Personas, User Stories & Acceptance Criteria

### 3.1 Core Personas
- **Mobile Commuter (Primary):** Plays landscape on phone (6.3-inch notch) or compact tablet (8.8-inch). Uses both thumbs exclusively, switches apps frequently, sensitive to battery heat and accidental edge-swipes.
- **Desktop Explorer (Secondary):** Plays on laptop or external 2K monitor using WASD + Pointer Lock mouse. Expects immediate KB/M takeover with touch UI hidden.

### 3.2 User Stories & Verifiable Acceptance Criteria

| ID | User Story | Acceptance Criteria (Pass / Fail) |
| :--- | :--- | :--- |
| **US-01** | As a mobile player, I can move and steer smoothly at the same time with zero dead zones. | Left thumb spawns floating stick anywhere inside left zone; right thumb drags camera concurrently via `pointerId` capture; `pointercancel` or `blur` stops motion instantly with zero stuck keys. |
| **US-02** | As a desktop player, I can play with keyboard and mouse without touching mobile overlays. | First key press or fine-pointer click sets `data-pd-input-mode="kbm"` and hides `[data-pd-touch-only]` elements without scene reload. |
| **US-03** | As a player, I risk carried coins outside and bank them safely at Rock'an Cafe. | Carrying coins shows edge compass chevron + distance to cafe; crossing `cafe_safe_zone` transfers 100% `coins_carried` to `coins_banked` and `coins_total_banked`, stops chasing monkeys at lawn edge, heals at `25 HP/s`, and writes save. |
| **US-04** | As a player, I only access the shop physically at the cafe counter. | No global shop button exists. `context_id = 3` (`Shop`) appears only inside `2.5 m` enter / `3.2 m` exit ring with `150 ms` min hold, and disables when `SHOP_LOCKED` is set during active boss waves. |
| **US-05** | As a player, getting hit drops my unbanked coins with a fair recovery chance. | Monkey melee deals `20 dmg`, triggers `0.9 s` i-frames, drops `100%` `coins_carried` into 1 `CoinDropCluster` lasting `45 s`. Entering within `1.8 m` reclaims coins. `coins_banked` is never lost. |
| **US-06** | As a player, I cannot cheese monkeys by standing on low props. | Staying `> 1.1 m` higher within `9.0 m` horizontal distance for `1.5 s` switches monkeys into `AntiCheeseLob` (`10 dmg`, `2.5 s` cooldown). |
| **US-07** | As a player, spending my coins never locks me out of the Giant Monkey boss. | Boss bell arms once `coinsTotalBanked >= 300 || bountiesCleared >= 3`, regardless of current spendable `coinsBanked`. |
| **US-08** | As a player, I fight a fair 3-phase boss with clear telegraphs and structured retreats. | Bell seals `court_gate` and sets `SHOP_LOCKED`. Waves 1/2/3 match Section 9.2 HP bands and telegraphs. Retreats (`11`, `12`) open gate and cafe for `60 s` (matches 1:1 `~165 m` street round-trip; timer pauses while `SHOP_OPEN` and can be skipped at `boss_bell`). Boss cannot be stalled forever (heals `+10 HP/s` up to phase floor if player camps outside). Defeat grants `+500` coins and Free Skate. |
| **US-09** | As a player, my progress persists safely across refreshes and interruptions. | Reloading restores `coinsBanked`, `coinsTotalBanked`, `upgradesMask`, `bountiesCleared`, `bossDefeated`, `graphicsMode`, and `audioEnabled`. Corrupt JSON falls back cleanly to defaults without crashing. |
| **US-10** | As a mobile user, rotating to portrait or switching apps never breaks physics or audio. | Portrait orientation triggers `rotate-guard` and sets `ROTATE_GUARD` flag to pause `sim_step`. Returning from background keeps `dt <= 0.05 s` and resumes `AudioContext` on next `pointerdown`. |
| **US-11** | As a player on older mobile GPU drivers, the game still renders cleanly. | If WebGPU `init()` fails or `?renderer=webgl` is set, renderer falls back seamlessly to WebGL2. GPU/context loss freezes `sim_step` and displays a clean reload prompt. |

---

## 4. FTUE / First-60-Seconds Flow

Zero tutorial modal walls. Teach every mechanic visually along the opening sightline from the veranda:

1. **0 to 5 s (Spawn & Orientation):** Player spawns directly on **Rock'an Cafe's IRL customer seating veranda** at `(0.0, 0.0, 0.0)` (`1.251290, 101.203248`, `safe_zone = true`), facing `SPAWN_YAW = -1.1443 rad` (`65.6 deg` ENE toward the IRL basketball court `7623+PQC`, `139.7 m` away). A single spinning Snack Coin (`10`) sits just past the veranda/lawn edge along the corridor street so the first coin pickup and first monkey chase occur within `15 to 40 m` of the cafe (no `140 m` trek required for FTUE).
2. **5 to 15 s (First Input & Pickup):** Brief translucent ghost label (`Drag left to move` / `Drag right to look`) fades out permanently on the first `pointermove`. Touching the first coin plays `coin_bank` ping and increments the carried counter (`+10`) with subtle amber pulse.
3. **15 to 30 s (First Chase & Cafe Safety):** Approaching the first supply cluster alerts one patrolling monkey (`0.45 s` bark telegraph + directional `PannerNode` chatter). Compass chevron gently pulses pointing back to Rock'an Cafe with distance in meters.
4. **30 to 45 s (First Bank & Counter Prompt):** Crossing back onto the green walkway stops the monkey at the lawn line (player immediately sees safe-zone protection working visually). Carried coins bank with rising chime; stepping toward the counter raises the `Shop` Context button.
5. **45 to 60 s (First Goal Set):** Opening Shop displays 6 upgrades with affordable first goal (`Banana Decoy - 60 coins`). A tiny non-intrusive status chip in the top strip shows Boss Unlock progress (`Bank 300 or Tag 3 Bounties`).

---

## 5. UI/UX Screen Flows, Modals & Microcopy Inventory

### 5.1 State Transition Flow

`Loading` -> `Title Overlay (Live 3D Cafe Backdrop)` -> `Playing (Veranda / World / Boss / Retreat)` -> `{ Shop Modal | Pause Modal | Knockout Fade (1.5s) | Victory Banner | Context Loss | Rotate Guard }`

### 5.2 Screen & Microcopy Table

All primary UI strings are intentionally crisp and short to fit compact 6.3-inch landscape screens without wrapping.

| Screen / Element | Trigger | Exact Copy / Elements (EN Default) | Behavior |
| :--- | :--- | :--- | :--- |
| **Loading Screen** | Initial boot | `Komplek D` + thin progress bar + `Loading Block 1...` / `Warming shaders...` | Dismisses only after `compileAsync` + 1 offscreen VFX warm-up frame |
| **Title Overlay** | Assets ready | `Komplek D` + single `PLAY` button (starts audio unlock on tap) | Live camera orbits Rock'an Cafe veranda; tapping `PLAY` hands off straight to spawn |
| **Top HUD Strip** | Active play | Banked icon + `tabular-nums`, Carried amber pill (only if `> 0`), HP bar, Stamina bar, Pause icon | `max-height: 40px` inside `--sa-top` |
| **Compass Chevron** | Primary: `coins_carried > 0`; Secondary: `secondary_compass_id != 0` | Directional arrow + `{n}m` (`Cafe` teal; secondary `Drop` red-amber / `Court` gold / `Drone` amber) | Updates at `5 Hz`; `Cafe` hides inside `cafe_safe_zone`; secondary reads `MetaDelta` offsets `7, 16..24` |
| **Boss HUD Header** | `boss_phase` in `1..3` | `GIANT MACAQUE` + red HP bar + `SHOP LOCKED` pill | Replaces top-center area |
| **Retreat Banner** | `boss_phase` in `11, 12` | `GATE OPEN - {60..0}s` / `Cafe Unlocked` | Compact pill, no screen dimming; tap `Ring Bell` to skip timer immediately |
| **Anti-Cheese Cue** | `ANTI_CHEESE_WARN` bit | Subtle target-arc flash near monkey | Avoid text clutter |
| **Knockout Fade** | `hp <= 0` | `Knocked Out` (1.5 s fade to black) + `Banked coins kept.` | Respawns on veranda at full HP |
| **Shop Modal** | `context_id = 3` tap | Header: `Rock'an Cafe` + `Coins: {n}` + 6 upgrade cards + `X` Close | Button states: `BUY {price}` / `NEED {diff}` / `OWNED` |
| **Pause Modal** | Pause icon / `Esc` / `P` | Strictly 4 rows: `Resume`, `Graphics: Auto / Low`, `Audio: On / Off`, `Reset Save` | `Reset Save` requires 2nd inline tap: `Tap again to erase` |
| **Victory Overlay** | `boss_phase = 99` | `Court Cleared! +500 Coins` + `Free Skate Unlocked` + `Keep Exploring` | Does not interrupt flow permanently |
| **Rotate Guard** | Portrait + `(pointer: coarse)` | Phone rotate icon + `Rotate to landscape to play` | Sets `ROTATE_GUARD` flag to pause `sim_step` |
| **Context Loss** | `device.lost` / `webglcontextlost` | `Graphics context interrupted.` + `Reload Game` button | Pauses `sim_step` and zeroes inputs |

---

## 6. World Coordinate System, Graybox & IP Scrub

### 6.1 Coordinate, Geo-Anchor & Scale Contract
- **Units:** `1.0 unit = 1.0 meter` (exported Y-up from Blender to glTF 2.0).
- **Locked Geo-Anchor & Starting Spawn (WGS84 / `EPSG:4326`):** `lat = 1.251290`, `lon = 101.203248` maps to local world origin **`(0.0, 0.0, 0.0)`** at ground level (`y = 0`).
- **Right-Handed Axes:** `+Y` Up, `+X` East, `-Z` North (`+Z` South). Looking North (`-Z`), East (`+X`) sits to the right.
- **WGS84 to Local Meters Conversion (compute in `f64` during Blender/tool export, store local meters in `f32`):**
  - `x = (lon - 101.203248) * 111293.1227` (`+X` East)
  - `z = -(lat - 1.251290) * 110574.8053` (`-Z` North, `+Z` South)
  - `y = ground_elevation_m - spawn_elevation_m` (`+Y` Up)
- **Why Local Origin Is Mandatory:** Storing raw longitude (`101.203248`) in `f32` quantizes to `~0.849 m` steps (heavy jitter). Anchoring `(0, 0, 0)` permanently at `1.251290, 101.203248` keeps `f32` step precision at `0.0076 mm` (`100 m`), `0.0153 mm` (`200 m`), `0.0305 mm` (`500 m`), and `0.0610 mm` (`650 m`, covering future Block 2+ landmarks like Swimming Pool `623.2 m` S without re-anchoring).
- **World Scale Lock:** Exact **1:1 real-world copy** (`1.0 unit = 1.0 meter`). Zero layout compression between Rock'an Cafe, streets, housing lots, and the basketball court.
- **Initial Spawn & Respawn Constants (`crates/sim/src/world.rs`):** `SPAWN_POS = [0.0, 0.0, 0.0]` and `RESPAWN_POS = [0.0, 0.0, 0.0]` (`1.251290, 101.203248`, `6PH37623+G79`), confirmed as **Rock'an Cafe's IRL customer seating veranda** (`safe_zone = true`). `SPAWN_YAW = -1.1443` rad (`-65.6 deg` Y-up CW from `-Z` North, compass bearing `65.6 deg` ENE toward IRL basketball court `7623+PQC` at `[+127.2, -57.8]`). Adjust slightly on graybox trace if the physical walkway faces a different street angle. Assumes standard Three.js forward `(0, 0, -1)` at `yaw = 0`.
- **Map Sourcing:** Trace 1:1 building footprints and road widths in Blender from legal OpenStreetMap / aerial imagery references centered on `1.251290, 101.203248`. Export a rough graybox `block1.glb` first to verify exact offsets from spawn to Rock'an Cafe, basketball court gate, and housing loop before baking any lightmaps or textures.

### 6.2 Block 1 Logical Zones (Baseline Estimates - VERIFY ON TRACE)

**Real-world Google Maps Plus Code (`OLC`, `2.76 m x 3.48 m` cell center precision) offsets** relative to locked exact WGS84 origin `(0.0, 0.0)` (`1.251290, 101.203248`, Rock'an Cafe IRL customer seating, which sits `1.54 m` ENE of the `6PH37623+G79` cell center) are:

| Real-World Landmark | Plus Code | Decoded Center `(lat, lon)` | Local `(x East, z South)` m | Distance & Bearing |
| :--- | :--- | :--- | :--- | :--- |
| **Cafe Seating Origin (Exact)** | `6PH37623+G79` (cell `-1.5, +0.3`) | `1.251290, 101.203248` | `(0.0, 0.0)` | `0.0 m` (Block 1 Spawn) |
| **Rock'an Cafe (GMaps pin, offset)** | `7623+J77` | `1.251537, 101.203172` | `(-8.5, -27.4)` | `28.6 m` NNW (`342.8 deg`) |
| **Lapangan Bola Basket PHR Duri** | `7623+PQC` | `1.251812, 101.204391` | `(+127.2, -57.8)` | `139.7 m` ENE (`65.6 deg`) |
| **Lapangan Tenis PHR Duri** | `7622+7J4` | `1.250638, 101.201578` | `(-185.8, +72.2)` | `199.4 m` WSW (`248.8 deg`) |
| **Perpustakaan PHR Duri** | `66X3+MM7` | `1.249162, 101.204172` | `(+102.8, +235.2)` | `256.7 m` SSE (`156.4 deg`) |
| **Kerinci Complex PHR Duri** | `7633+JVX` | `1.254112, 101.204734` | `(+165.4, -312.1)` | `353.2 m` NNE (`27.9 deg`) |
| **Golf Course PHR Duri** | `7622+92V` | `1.250987, 101.200047` | `(-356.3, +33.4)` | `357.8 m` W (`264.6 deg`) |
| **Swimming Pool PHR Duri** | `66W3+73C` | `1.245688, 101.202641` | `(-67.6, +619.5)` | `623.2 m` S (`186.2 deg`) |

**Confirmed 1:1 Alignment & Pin Note:**
- **`(0.0, 0.0)` (`1.251290, 101.203248`)** is locked as **Rock'an Cafe IRL customer seating** (`cafe_safe_zone` anchors here). Google Maps venue pin `7623+J77` (`-8.5, -27.4 m`, `28.6 m` NNW) is offset from the outdoor seating area; trace the actual cafe building footprint around `(0.0, 0.0)` from OSM/aerial imagery.
- **`(+127.2, -57.8)` (`7623+PQC`)** is locked as **Block 1's Boss Arena** (**`139.7 m` ENE** straight line from seating; `~165 m` est. street path at `1.18x` detour).

**1:1 Travel Times (`Cafe Seating <-> IRL Court 7623+PQC`):**

| Mode | Straight-Line (`139.7 m`) | Est. Street Path (`~165 m`) | Round-Trip (`~330 m`) |
| :--- | :--- | :--- | :--- |
| Walk (`4.5 m/s`) | `31.0 s` | `36.7 s` | `73.3 s` |
| Sprint Base (`100 stam`, `5.67 m/s` avg) | `24.2 s` | `28.1 s` | `56.3 s` |
| Sprint Stamina T1 (`150 stam`, `5.99 m/s` avg) | `22.6 s` | `26.3 s` | `52.6 s` |
| Skateboard (`10.2 m/s`) | `13.7 s` | `16.2 s` | `32.4 s` |

1:1 anchor-centered baseline AABBs (refine exact building rotations, roof overhangs, and road widths from OSM/aerial trace):

| Zone ID | Type | 1:1 Anchor-Centered Bounds (VERIFY ON TRACE) | `blocks_cam` | Gameplay Role |
| :--- | :--- | :--- | :--- | :--- |
| `cafe_solid` | Solid `Obb2d` | Trace cafe shell adjacent to `(0.0, 0.0)` seating using `CAFE_YAW` (verify vs `7623+J77` at `-8.5, -27.4`) | `true` | Rock'an Cafe building mass (no interior) |
| `cafe_roof_eave` | Solid `Obb2d` | Match roof overhang over seating at `(0.0, 0.0)`, `y: 3.1..4.9`, `CAFE_YAW` | `true` | Prevents camera clipping up into pitched roof |
| `cafe_safe_zone` | Trigger `Obb2d` | Centered at `(0.0, 0.0)` (`CAFE_YAW`, draft `16 m x 6.5 m` seating + green walkway) | `false` | IRL customer seating veranda; halts monkeys & banks coins |
| `cafe_counter` | Radial Trigger | Counter edge of `(0.0, 0.0)` seating (enter `2.5 m`, exit `3.2 m`) | `false` | Swaps Context button to Open Shop (`context_id = 3`) |
| `trash_bins_cafe` | Step-Up `Obb2d` | Front-edge props (`y: 0..0.95`) along cafe walkway | `false` | Natural monkey rummage & banana-decoy nodes |
| `court_arena` | Rotated Frame | `COURT_CENTER = (+127.2, -57.8)`, `COURT_YAW` (draft `34 m x 22 m` apron / `28 m x 15 m` FIBA) | `false` | IRL basketball field `7623+PQC`; Giant Monkey arena |
| `court_fence_*` | Solid `Obb2d` x4 | 4 perimeter edges in `COURT_YAW` local space, `h: 3.2 m`, `alphaTest: 0.5` | `false` | Blocks actors; ignores camera raycast so wires never snap lens |
| `court_gate` | Toggle `Obb2d` | Cafe-facing gate on west/SW edge of `7623+PQC` (`~3.6 m` wide, `y: 0..3.0`, `COURT_YAW`) | `false` | Open normally / retreats; **solid** during boss waves 1-3 |
| `boss_bell` | Radial Trigger | Outside `court_gate` (`~1.5 m` offset toward Cafe, enter `2.6 m`, exit `3.3 m`) | `false` | Activates boss (`context_id = 4`) once armed; skips retreat |
| `block1_corridor` | Outer 1:1 Block | Roughly `[-30, -90]` to `[+160, +30]` (`~190 m x 120 m`) | per-building | Real-world street loop, rotated `Obb2d` housing lots, supply pickups bridging Cafe to Court |
| `block1_boundary` | Perimeter Fence/Soft Wall | Outer edges of `block1_corridor` framed with compound foliage/road barriers | `false` | Keeps player inside modeled Block 1 until Block 2+ expands to Tennis/Perpustakaan |

### 6.3 1:1 Real-World GIS Trace, Tolerance & `tools/geo_to_local.py` Contract
- **Primary Source Layers (Legal Only):** (1) OpenStreetMap vector export (`.osm` / `.geojson`) for road centerlines and building footprints; (2) legally licensed aerial orthoimagery calibrated against the 8 Plus Code control points in Section 6.2; (3) on-site photos/measurements for vertical heights and facade details (`2.8-3.4 m` eaves, `3.05 m` basketball rim, `3.2 m` chain-link fence, `0.15 m` curbs).
- **1:1 Geometric Accuracy Tolerances:** Hero landmarks (Rock'an Cafe seating veranda/pillars/counter and court `7623+PQC` lines/hoops/gate) **`±0.5 m`**; road widths, curbs, and residential bungalows **`±1.5 m`**; global landmark tie-in **`±2.0 m`** (matching 11-char Plus Code half-cell precision).
- **Elevation / Slope Rule:** Default `y = 0.0` flat baseline if compound vertical relief across Block 1 is `< 0.5 m`. If site verification shows noticeable road grade or drainage steps, export terrain mesh `y` verbatim (zero flattening) and store a lightweight ground-height grid in `world.rs`.
- **Blender & `world.rs` Conversion Helper (`tools/geo_to_local.py`):**

```python
ORIGIN_LAT, ORIGIN_LON = 1.251290, 101.203248  # Rock'an Cafe IRL customer seating
M_PER_DEG_LAT, M_PER_DEG_LON = 110574.8053, 111293.1227  # WGS84 at 1.251290 deg

def wgs84_to_local_xz(lat: float, lon: float) -> tuple[float, float]:
    # Compute in Python float (IEEE-754 f64); write rounded f32 meters to world.rs / glTF
    x_east = (lon - ORIGIN_LON) * M_PER_DEG_LON   # +X East
    z_south = -(lat - ORIGIN_LAT) * M_PER_DEG_LAT # -Z North, +Z South
    return (x_east, z_south)

# Blender Z-up mapping (before glTF +Y-up export): (bx, by, bz) = (x_east, -z_south, y_up)
```

### 6.4 Rock'an Cafe Visual Landmark Breakdown (Zero Interior Cost)
- **Hero elements:** Single-story wide beige pitched roof, blue louvered gable, white porch pillars with stacked dark-stone bases, green patterned tiled walkway, classic double-globe black lamppost, green/yellow outdoor trash bins, tall lawn trees.
- **Tinted glass storefront:** Single flat plane with dark albedo, low roughness (`0.08`), baked cubemap reflection + TSL Fresnel rim. Zero interior geometry modeled in Block 1.

### 6.5 Public Release IP Scrub Checklist
Before making any build or repo public:
- Remove or replace real corporate trademarks (`PT. PHR`, `Pertamina`, contractor badges).
- Remove real gate pass codes, unit serial numbers, and restricted signage.
- Stylize Rock'an Cafe signage if publishing commercially; keep recognizable architectural silhouette only within permissible local homage.

---

## 7. Core Gameplay Loop, Economy & Upgrades

### 7.1 Minute-to-Minute Extraction Loop
1. Spawn on **Rock'an Cafe IRL customer seating** at **`SPAWN_POS = (0.0, 0.0, 0.0)`** (`1.251290, 101.203248`, `safe_zone = true`, `hp = 100`).
2. Exit safe zone into the **housing supply loop** or **basketball field**.
3. Collect dropped camp supplies (coins/snacks) and optionally tag/lure **bounty monkeys**.
4. Wild monkeys aggro on proximity or pickup, chase along roads/yards, and try to knock coins loose.
5. Sprint, skate, jump curbs, or distract/stun monkeys to escape back across the **Rock'an Cafe safe-zone boundary**.
6. Crossing into the safe zone **immediately banks `coins_carried` into `coins_banked` and `coins_total_banked`**, halts chasing monkeys at the lawn edge, and heals HP at `25 HP/s`.
7. Approach the veranda counter to open `ShopModal` and purchase gear.
8. Once `coins_total_banked >= 300` OR `bounties_cleared >= 3`, the **Court Bell** arms. Ring it to start the Giant Evil Monkey fight.

### 7.2 Pickups, Respawns, Bounties & Economy Pacing

| Item Type | Value | Respawn | World Count (Block 1) | Notes |
| :--- | :--- | :--- | :--- | :--- |
| Snack Coin (Common) | `10` coins | `60 s` | `18` nodes | Single spinning instanced mesh (`180` coins/sweep) |
| Supply Crate (Rare) | `25` coins | `60 s` | `6` nodes | Placed in riskier yard pockets (`150` coins/sweep) |
| Bounty Monkey Tag | `40` coins + `1` bounty | No respawn after clear | `3` marked monkeys | Distinct bandana/tag tint (`120` coins total); lure to bin or hit with tool |
| Stamina Mango (Boss Phase 2) | `+40` stamina, `+15` HP | Dropped by helpers | up to `3` | Keeps Phase 2 sustainable on touch |

- **1:1 Corridor Placement (protects `2 to 4 min` first-upgrade KPI):**
  - **Cafe Starter Pocket (`15-40 m`):** `4` Snack Coins + `1` Supply Crate (`65` coins total, funds `Banana Decoy = 60` on first quick run).
  - **Mid-Corridor Housing Lots (`40-105 m`):** `9` Snack Coins + `3` Supply Crates (`165` coins).
  - **Court Perimeter (`105-160 m`):** `5` Snack Coins + `2` Supply Crates (`100` coins, rewards full `~165 m` street run).
- **Economy Pacing Check:** One full map sweep yields **`330` coins** (`180 + 150`), and clearing all 3 bounties adds **`120` coins** (`450` total before boss). All 6 upgrades cost **`910` coins** combined (`120 + 60 + 180 + 250 + 100 + 200`). Boss unlock (`300` lifetime banked) happens naturally after ~1 full run or 2 short runs + bounties; the **`+500` boss victory reward** funds the remaining late-game gear cleanly.
- **Anti-Lockout Rule:** Track both spendable `coinsBanked` and lifetime `coinsTotalBanked` in `SaveState`. Boss unlock checks `coinsTotalBanked >= 300 || bountiesCleared >= 3` so spending coins never delays boss access.

### 7.3 Knockout & Coin-Drop Recovery Rules
- **On monkey melee hit:** `-20 HP`, `0.9 s` player i-frames, `100%` of `coins_carried` ejects into one pooled **`CoinDropCluster`** (`45.0 s` expiry timer, glowing vertical beacon marker, Slot `15`). `coins_banked` is **never** lost.
- **Recovery:** Re-enter within `1.8 m` of `CoinDropCluster` before `45.0 s` hits `0` to reclaim 100% of dropped coins. On expiry, cluster despawns.
- **Hit at 0 carried coins:** Only HP drops (`-20 HP`).
- **On `hp <= 0.0` (Knockout):** Set `DEAD` flag, lock input, fade screen to black over `1.5 s`, drop remaining carried coins (discard if killed inside sealed boss arena), restore `hp = 100` and `stamina = 100`, reset active boss wave to `Idle` (`boss_phase = 0`, gate opens, `SHOP_LOCKED = 0`), respawn player at Rock'an Cafe IRL customer seating (`RESPAWN_POS = SPAWN_POS = (0.0, 0.0, 0.0)`).

### 7.4 Upgrade Matrix (`upgradesMask: u32`)

| Bit | Upgrade Name | Price (Coins) | Type | Exact Gameplay Effect & Tuning |
| :--- | :--- | :--- | :--- | :--- |
| `0` | **Skateboard** | `120` | Mount Toggle | Raises top speed `6.8 -> 10.2 m/s`, swaps Jump to Ollie (`+0.3 m` jump apex feel via `9.4 m/s`), drift turning, unlocks `Skate` button |
| `1` | **Banana Decoy** | `60` | Active Tool `1` | Tosses decoy (`14 m/s`, `4.5 s` lure radius `11.0 m`, `3.0 s` cooldown). Boss Phase 1: triggers bonus `1.5 s` stagger on pant window hit |
| `2` | **Water Blaster** | `180` | Active Tool `2` | Continuous cone stream (`8.0 m` range, `18 deg` aim assist, slows/pushes monkeys `4.0 m/s`, interrupts Boss Phase 3 chest-beat, `4.0 s` tank / `2.0 s` refill) |
| `3` | **Megaphone** | `250` | Active Tool `3` | Radial sonic blast (`7.5 m` radius, stuns all monkeys `3.0 s`, interrupts Boss Phase 3 chest-beat, `6.0 s` cooldown) |
| `4` | **Stamina T1** | `100` | Passive | Max stamina `100 -> 150`, sprint/skate drain `-25%`, regen `+30%` |
| `5` | **Scout Drone** | `200` | Passive | Pings nearest uncollected Supply Crate or uncleared Bounty Monkey on secondary compass chevron (`5 Hz`, `DRONE_PING_ACTIVE`) |

---

## 8. AI State Machines: Wild Monkeys & Anti-Cheese

Hard cap: **12 active pooled monkey slots** (`SkinnedMesh` clones sharing 1 geometry & atlas). Across the `~190 m x 120 m` 1:1 corridor, space patrol anchors from `20 m` to `160 m` and hibernate/re-home only **regular roamers** beyond `70 m` from the player so active packs stay dense without exceeding `12` slots. Never reset/lose uncleared **Bounty Monkeys** (`bounty_id 0..2`) on hibernation, and always reserve slots `3..5` inside `7623+PQC` for **Phase 2 Boss Helpers** regardless of player distance.

### 8.1 Tuning Parameters

| Constant | Value | Note |
| :--- | :--- | :--- |
| `MONKEY_RADIUS` / `HEIGHT` | `0.42 m` / `1.15 m` | Upright capsule |
| `DETECT_RADIUS` | `13.0 m` (`17.0 m` if carrying `> 50` coins) | Aggro scales lightly with greed |
| `CHASE_SPEED` | `5.8 m/s` (roamer), `6.4 m/s` (bounty/helper) | Slower than player sprint (`6.8 m/s`) for fair escapes |
| `MELEE_RANGE` / `COOLDOWN` | `1.35 m` / `1.4 s` | `0.35 s` lunge telegraph before hit check |
| `SEPARATION_RADIUS` | `1.6 m` | Cheap O(N^2) boids push (max `12 x 11 = 132` checks/tick) |
| `LOSE_AGGRO_DIST` | `26.0 m` | Returns to patrol node if outrun |

### 8.2 Monkey FSM States

| State | Entry Trigger | Behavior | Exit Trigger |
| :--- | :--- | :--- | :--- |
| `Idle / Rummage` | Default or patrol end | Picks trash bin or lawn waypoint; brief chatter SFX every `8-16 s` | Player in `DETECT_RADIUS` or banana decoy nearby |
| `Alert` | Player spotted | `0.45 s` bark + hop facing player (telegraph) | Timer elapsed -> `Chase` |
| `Chase` | Alert done | Steers toward player with separation push; never crosses `cafe_safe_zone` AABB | Hit range -> `Melee`, safe zone -> `BoundaryHalt`, decoy -> `Distracted`, high player -> `AntiCheeseLob` |
| `BoundaryHalt` | Hits `cafe_safe_zone` edge | Paces lawn edge screeching for `3.0 s` | Player exits safe zone -> `Chase`; timer done -> `Idle` |
| `Distracted` | Banana within `11.0 m` | Runs to decoy, eats in place for `4.5 s` | Timer done -> `Idle` |
| `Stunned` | Blaster threshold or Megaphone | Sits dizzy (`3.0 s` megaphone / `1.5 s` blaster push) | Timer done -> `Idle` |
| `AntiCheeseLob` | Player `y - m.y > 1.1 m` and horiz dist `< 9.0 m` for `1.5 s` | Stops and lobs pooled coconut/twig arc (`10 dmg`, `2.5 s` cooldown) | Player drops down or leaves `11.0 m` -> `Chase` |

---

## 9. Giant Evil Monkey Boss Specification

### 9.1 Arena & Lock Rules
- **Boss Stats:** `MAX_HP = 300.0`, capsule `r = 1.4 m`, `h = 3.6 m`.
- **Unlock Condition:** `coinsTotalBanked >= 300 || bountiesCleared >= 3` sets `BOSS_BELL_ARMED` (`state_flags` bit 4).
- **Interaction:** Standing inside `boss_bell` arms `context_id = 4` (`Ring Bell`). Tapping Interact sets `boss_phase = 1`, seals `court_gate` AABB, sets `state_flags |= SHOP_LOCKED`, and disables Rock'an Cafe counter until a Retreat Window or Boss Defeat/Reset.
- **Boss Damage Sources:**
  - Banana direct hit during pant/vulnerable window: `25 dmg` + `1.5 s` stagger.
  - Water Blaster stream: `12 dmg/s` (`24 dmg/s` during Phase 3 chest-beat interrupt).
  - Megaphone blast inside `7.5 m`: `35 dmg` + interrupts chest-beat.
  - Court-edge pickup coconuts (fallback for zero-upgrade players): `20 dmg` so fight is never soft-locked.

### 9.2 Complete 3-Phase State Machine

| `boss_phase` | Name | HP Band | Gate & Shop | Attacks, Windups & Ground Telegraphs | Counterplay / Transition |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `0` | `Idle` | `300` | Gate Open, Shop Open | Perched on far hoop until bell rung | Bell rung -> `1` |
| `1` | `Wave 1: Territorial Bully` | `300 -> 200` | **SEALED**, `SHOP_LOCKED` | **Leap Slam:** `5.5 m` red ring decal, `1.2 s` windup, `25 dmg`, `2.5 s` pant window. **Trash Bin Toss:** `0.8 s` lane arrow, `20 dmg`. | Hit during pant window. At `200 HP` -> `11` |
| `11` | `Retreat Window 1` | Locked at `200` | **OPEN** (`60 s`), Shop Open | Boss climbs hoop beating chest away from gate | `60 s` fits 1:1 `~165 m` street round-trip (`56.3 s` base sprint, `32.4 s` skate; pauses during `SHOP_OPEN`). Skip early via `boss_bell`; timer `0` + court re-entry -> `2` |
| `2` | `Wave 2: Troop Call` | `200 -> 100` | **SEALED**, `SHOP_LOCKED` | Spawns **3 pooled helper monkeys** over fence (`max 3 alive`) + **Double Hoop Dash** (`0.9 s` lane strip, `11.5 m/s`, `25 dmg`, bounces once). | Clear helpers for Stamina Mangoes; dodge perpendicular. At `100 HP` -> `12` |
| `12` | `Retreat Window 2` | Locked at `100` | **OPEN** (`60 s`), Shop Open | Second `60 s` break; cafe unlocked (pauses during `SHOP_OPEN`) | Final heal + Megaphone/Blaster buy. Skip early via `boss_bell`; timer `0` + court re-entry -> `3` |
| `3` | `Wave 3: Enraged Rampage` | `100 -> 0` | **SEALED**, `SHOP_LOCKED` | **Triple Shockwave Ring:** 3 staggered rings (`2.0 -> 14.0 m` expansion at `7.5 m/s`, `0.7 s` apart, Jump/Ollie over, `20 dmg`). **Coconut Volley:** 5-cone rapid lob (`15 dmg`). **Chest-Beat Charge:** `2.2 s` windup. | Interrupt chest-beat with Water Blaster or Megaphone for `3.0 s` dizzy stun. At `0 HP` -> `99` |
| `99` | `Defeated` | `0` | **OPEN**, Shop Open | Collapses and vanishes after `2.0 s` FX burst | Awards **`+500` coins**, sets `bossDefeated = true`, unlocks Free Skate |

**Retreat Anti-Stall:** If player remains outside the court after the `60 s` retreat timer hits `0` (`sim_step` skips while `SHOP_OPEN`, pausing the countdown cleanly), `court_gate` stays open until re-entry while boss regenerates `+10 HP/s` (capped at phase entry HP `200` or `100`). If the player skips running to the cafe, tapping `boss_bell` starts the next wave immediately. All boss colliders (`court_fence_*`, `court_gate`, `boss_bell`) transform via shared `(COURT_CENTER, COURT_YAW)`.

---

## 10. Player Controller, Physics & Camera Spring-Arm

### 10.1 Player Movement & Feel Constants

| Constant | Value | Notes |
| :--- | :--- | :--- |
| `PLAYER_RADIUS` / `HEIGHT` | `0.38 m` / `1.75 m` | Upright capsule |
| `STEP_UP_HEIGHT` | `0.45 m` | Climbs curbs, veranda step, court edge without jumping |
| `WALK_SPEED` | `4.5 m/s` | Stick deflection `< 0.85` |
| `SPRINT_SPEED` | `6.8 m/s` | Stick deflection `>= 0.85` or `Shift`; drains `18 stam/s` (regen `22/s` after `0.8 s` idle) |
| `SKATE_SPEED` | `10.2 m/s` | Unlocked via Skateboard; wider turn rate (`4.2 rad/s` vs `11.0 rad/s` on foot) |
| `GRAVITY` | `-24.0 m/s^2` | Snappy arcade drop, avoids floaty jumps |
| `JUMP_VEL` / `OLLIE_VEL` | `8.6 m/s` / `9.4 m/s` | Clears shockwave rings and low walls cleanly |
| `COYOTE_TIME` | `0.10 s` | Allows jump right after leaving ledge |
| `JUMP_BUFFER` | `0.10 s` | Queues tap just before landing |
| `AIM_ASSIST_CONE` | `18.0 deg` | Soft forward snap toward nearest monkey/boss/bin when firing Banana or Blaster |

### 10.2 Collision & Camera Spring-Arm Rules
- **No physics engine (no Rapier/PhysX):** Keeps WASM binary under `300 KB` gzip. Axis-aligned props use `Aabb { min: [f32; 3], max: [f32; 3], blocks_cam: bool }`; rotated real-world buildings, `cafe_safe_zone`, fences, and `court_gate` use **`Obb2d { cx, cz, hx, hz, cos_y, sin_y, y_min, y_max, blocks_cam }`** in `world.rs` so 1:1 structures never suffer clipped AABB corners.
- **Capsule vs AABB / OBB2d:** Transform query point into OBB local frame (`cos_y`, `sin_y`), run identical NaN-safe horizontal closest-point push-out + vertical step-up (`vel_y <= 0 && pos.y >= y_max - step_h`) + fallback min-axis push, then rotate normal back to world XZ. Slab `ray_aabb` camera checks run in the same local OBB frame.
- **Camera Spring-Arm:**
  - Pivot: `(player.x, player.y + 1.55, player.z)` (on Skateboard: `+1.65`).
  - Desired offset distance: `5.0 m` (on foot), `6.2 m` (skating), `7.2 m` (active Boss waves `1..3`).
  - Pitch clamp: `-0.55 rad` (looking up) to `+0.95 rad` (top-down tactical view).
  - Slab raycast `ray_aabb` checks only `blocks_cam == true` solids (walls, roof eaves, bungalows), ignoring thin lampposts and chain-link fences.
  - Wall cushion: `(hit_t - 0.35).max(0.9)`.
  - Damping: fast pull-in (`k = 22.0`), smooth pull-out (`k = 6.0`).
  - Auto-recenter: after `1.2 s` of no right-thumb/mouse look input while moving, ease yaw toward movement direction (`k = 2.4`).

---

## 11. Rust/WASM Simulation & Zero-Copy ABI

### 11.1 `crates/sim/Cargo.toml`

```toml
[package]
name = "project_duri_sim"
version = "0.1.0"
edition = "2021"

[lib]
crate-type = ["cdylib"]

[profile.release]
opt-level = "z"
lto = true
codegen-units = 1
panic = "abort"
strip = true
```

Post-build step: `bun run build:wasm` (`tools/assets/finalize_wasm.ts`) runs `wasm-opt -Oz --enable-bulk-memory` when available, otherwise uses the optimized Rust release artifact, and fails the build unless the result is strictly under **300 KB gzip**.

### 11.2 Threading & Fixed-Timestep Rule
- **Single-threaded WASM only:** Zero `SharedArrayBuffer`, zero COOP/COEP headers required on Dokploy/CDN.
- **Frame clamping:** JS passes raw frame delta `dt_s`; Rust clamps `dt = dt_s.clamp(0.0, 0.05)`, accumulates into `acc`, and executes fixed `STEP_DT = 1.0 / 60.0` (hard cap **3 substeps per frame**).
- **Skip tick when:** `flags` has `PAUSED (0x02)` or `SHOP_OPEN (0x04)` or `ROTATE_GUARD (0x10)`.

### 11.3 Exact `#[repr(C)]` Shared Memory Structs (Total ABI: `1,780 Bytes`)

JS reads/writes directly through `TypedArray` views over `wasmExports.memory.buffer`. **Mandatory guard:** before accessing views each frame, check `view.buffer.byteLength !== 0`; if detached by WASM memory growth, rebuild all views immediately.

#### `InputState` (`24 bytes`, 4-byte aligned, JS writes / Rust reads)

| Offset | Field | Type | Values / Bitmask |
| :--- | :--- | :--- | :--- |
| `0..4` | `move_x` | `f32` | `-1.0` left to `+1.0` right |
| `4..8` | `move_y` | `f32` | `-1.0` back to `+1.0` forward |
| `8..12` | `look_dx` | `f32` | Radians delta; Rust zeros after consuming |
| `12..16` | `look_dy` | `f32` | Radians delta; Rust zeros after consuming |
| `16..20` | `buttons` | `u32` | `b0`: Jump/Ollie, `b1`: Skate Toggle, `b2`: Tool Fire/Hold, `b3`: Interact, `b4`: Cycle Tool Next (edge), `b5`: Select Banana, `b6`: Select Blaster, `b7`: Select Megaphone |
| `20..24` | `flags` | `u32` | `b0`: Touch Active, `b1`: Paused, `b2`: Shop Open, `b3`: Aim Drag Active, `b4`: Rotate Guard, `b5`: Graphics Low |

#### `HudDelta` (`36 bytes`, 4-byte aligned, polled by Vue at `5 to 10 Hz`)

| Offset | Field | Type | Values / Bitmask |
| :--- | :--- | :--- | :--- |
| `0..4` | `coins_banked` | `u32` | Spendable balance |
| `4..8` | `coins_carried` | `u32` | Unbanked coins at risk |
| `8..12` | `hp` | `f32` | `0.0..100.0` |
| `12..16` | `stamina` | `f32` | `0.0..150.0` |
| `16..20` | `boss_hp_ratio` | `f32` | `0.0..1.0` (`0.0` when idle) |
| `20..24` | `compass_rad` | `f32` | Relative angle to Rock'an Cafe vs camera yaw |
| `24..28` | `compass_dist` | `f32` | Meters to safe zone edge |
| `28` | `context_id` | `u8` | `0` None, `1` Vault, `2` Pickup, `3` Cafe Shop, `4` Boss Bell |
| `29` | `boss_phase` | `u8` | `0` Idle, `1/2/3` Waves, `11/12` Retreats, `99` Defeated |
| `30` | `state_flags` | `u8` | `b0`: SafeZone, `b1`: ShopLocked, `b2`: Skating, `b3`: Dead, `b4`: BossBellArmed, `b5`: CoinDropActive, `b6`: DronePingActive, `b7`: AntiCheeseWarn |
| `31` | `tool_id` | `u8` | `0` None, `1` Banana, `2` Blaster, `3` Megaphone |
| `32..36` | `tool_cd_ratio` | `f32` | `0.0` ready to `1.0` cooling (or tank depletion) |

#### `MetaDelta` (`24 bytes`, 4-byte aligned, polled by Vue at `5 Hz`)

| Offset | Field | Type | Notes |
| :--- | :--- | :--- | :--- |
| `0..4` | `upgrades_mask` | `u32` | Mirrors bits `0..5` from Section 7.4 |
| `4` | `bounties_cleared` | `u8` | `0..3` |
| `5` | `active_monkeys` | `u8` | `0..12` (shown in `?debug=1`) |
| `6` | `retreat_sec` | `u8` | Countdown `60..0` during `boss_phase` `11`/`12` (zero ABI byte-size change) |
| `7` | `secondary_compass_id` | `u8` | `0` None, `1` Scout Drone (amber), `2` Court Bell `7623+PQC` (gold), `3` Dropped Coin Cluster (red-amber). Priority: `3 > 2 > 1` |
| `8..12` | `drop_timer_s` | `f32` | `45.0..0.0` when `COIN_DROP_ACTIVE` |
| `12..16` | `boss_windup_ratio` | `f32` | `0.0..1.0` telegraph progress |
| `16..20` | `sec_compass_rad` | `f32` | Relative angle vs camera yaw for `secondary_compass_id` |
| `20..24` | `sec_compass_dist` | `f32` | Distance (meters) for `secondary_compass_id` |

#### `TransformSlots` (`1,056 bytes` = `33 slots x 8 f32`, read by Three.js at `60 Hz`)
Per-slot layout: `[x, y, z, yaw, scale_or_pitch, anim_id, anim_time, flags]`.
- Slot `0`: Player
- Slot `1`: Camera (`[cam_x, cam_y, cam_z, look_x, look_y, look_z, fov_deg, shake_amp]`)
- Slot `2`: Giant Evil Monkey Boss
- Slots `3..14`: 12 Pooled Monkeys (slots `3..5` double as Phase 2 helpers when active)
- Slot `15`: Active `CoinDropCluster` (`scale = 0` when inactive)
- Slot `16`: `court_gate` visual state (`x` offset slides open/closed)
- Slots `17..20`: Up to 4 Boss Telegraphs / Shockwave Rings (`[x, y, z, inner_r, outer_r, type_id, progress_01, active]`)
- Slots `21..32`: Up to 12 Active Projectiles (bananas, coconuts, water bursts, trash bins)

#### `PickupSlots` (`512 bytes` = `32 slots x 4 f32`) & `SfxEventRing` (`128 bytes` = `8 x 16 B`)
- `PickupSlots`: `[x, y, z, packed_kind_active]` for `18` coins + `6` crates + `3` boss mangoes + `5` reserved.
- `SfxEventRing`: `#[repr(C)] { event_id: u32, x: f32, y: f32, z: f32 }`; JS drains entries between `sfx_read_cursor()` and `sim_sfx_write_idx()` each frame.

### 11.4 Exported WASM Functions
- `sim_init(seed: u32)`
- `sim_step(dt_s: f32) -> u32` (returns bitfield: `b0` HUD dirty, `b1` save dirty, `b2` open shop request)
- `sim_buy_upgrade(bit: u8) -> u8` (returns `1` success, `0` insufficient/locked/owned)
- `sim_apply_save(banked: u32, total_banked: u32, upgrades_mask: u32, bounties: u8, boss_done: u8)`
- `sim_get_coins_total_banked() -> u32`
- `sim_reset_save()`
- Pointer getters: `sim_input_ptr()`, `sim_hud_ptr()`, `sim_meta_ptr()`, `sim_transforms_ptr()`, `sim_pickups_ptr()`, `sim_sfx_ptr()`, `sim_sfx_write_idx()`

---

## 12. Renderer Architecture: WebGPU Primary + WebGL2 Fallback

> **Package Verification Gate:** Before locking `package.json`, verify exact `three/webgpu` import paths, `compileAsync` signature, and `renderer.backend.isWebGPUBackend` property name against the installed `three` package version.

### 12.1 Backend Mapping Matrix

| Device / OS | Primary (`WebGPU`) Driver | Automatic Fallback | Baseline Expectation |
| :--- | :--- | :--- | :--- |
| Galaxy S23 Ultra (Android) | **Vulkan** | WebGL2 (GLES/ANGLE) | Benchmark both (`?renderer=webgl`) for thermal/frame delta |
| iPhone 17 Pro / MacBook Air M4 | **Metal** | WebGL2 | Metal delivers native tier parity with Vulkan |
| Windows / Linux Desktop | **D3D12** / **Vulkan** | WebGL2 | Auto-selected by browser |
| MatePad Mini (HarmonyOS 4.3) | Browser-dependent | **WebGL2** | Treat WebGL2 as expected baseline target |

### 12.2 Strict Rules & Flags
- **TSL only:** Write custom effects (wet asphalt sheen, canopy sway, slam telegraph rings, blob shadows, tinted-glass Fresnel) using **Three.js Shading Language (TSL)** node materials for dual **WGSL** and **GLSL** compilation. Zero raw GLSL `ShaderMaterial`.
- **Init flags:** `antialias: false` (DPR scaling handles edges cheaper on mobile), `preserveDrawingBuffer: false`, `powerPreference: 'high-performance'`.
- **Escape hatch:** `?renderer=webgl` forces `forceWebGL: true`. If WebGPU `init()` throws, retry once with `forceWebGL: true`.
- **Warm-up:** Call `renderer.compileAsync` (or `compile`) plus render 1 hidden frame displaying slam ring, blaster stream, and coin burst while loading bar is visible to eliminate 100-300 ms first-hit shader stutters.
- **Loss recovery:** Attach both WebGPU `device.lost` promise handler and WebGL2 `webglcontextlost` (`e.preventDefault()`); immediately pause `sim_step`, zero input axes, and display reload prompt.

### 12.3 Auto-DPR & Graphics Preset Matrix
- **Rolling sampler:** Track last 60 frame deltas in plain JS (no reactive refs). If average FPS stays **below 45 for 3.0 continuous seconds**, step DPR down (`1.5 -> 1.25 -> 1.0`). Never step DPR back up mid-chase or during a boss wave.
- **DPR fill math:** Capping DPR at `1.5` cuts shaded fragment count by **43.75%** vs `2.0` (`2.25x` vs `4.0x` base pixels).

| Setting | `Graphics: Auto` (Default) | `Graphics: Low` |
| :--- | :--- | :--- |
| Pixel Ratio | `min(devicePixelRatio, 1.5)` (auto-drops to `1.0`) | Locked `1.0` |
| Dynamic Sun Shadow | 1x `1024px` texel-snapped (`25 m` frustum, **player-centered sliding** across `190 m`) | **Off** (baked lightmap + blob shadows only) |
| Foliage LOD Switch | Billboard cards beyond `35 m` | Billboard cards beyond `22 m` |
| Monkey Shadows | Ground blob decal quads | Ground blob decal quads |
| Camera Far / `FogExp2` | `far: 350 m`, `density: 0.005` (`61%` clear at `140 m` court) | `far: 260 m`, `density: 0.006` (`49%` clear at `140 m`) |
| Post-Processing | None (`FogExp2` + ACES tone mapping) | None (`FogExp2` + ACES tone mapping) |

---

## 13. Asset Pipeline, Photorealism Tricks & VRAM Budget

### 13.1 Blender Export Checklist (`block1.glb`, `player.glb`, `monkey.glb`)
1. Apply Scale & Rotation (`Ctrl+A`). Verify `1 unit = 1 m`. Export `+Y Up`.
2. Bake static diffuse bounce + AO into **split UV2 lightmaps** (`margin: 4px`): **Cafe Hero `1024x1024`** (`~18 m x 14 m`, `1.9 cm/px`) and **Court `7623+PQC` `512x512`** (`~34 m x 22 m`, `6.4 cm/px`; `1024` desktop opt). Packing the entire `190 m x 120 m` 1:1 corridor into one `1024` map yields unusable `17.6 cm/px` mush; use PMREM + vertex AO for mid-corridor housing and roads.
3. Pack ORM maps (`R = AO`, `G = Roughness`, `B = Metalness`) for humid Riau asphalt sheen and stone grit with **zero SSR**.
4. Compress meshes with **Meshopt** (`EXT_meshopt_compression`).
5. Transcode textures to **KTX2 / Basis Universal**:
   - **UASTC** (`1.0 B/px` transcoded to BC7/ASTC 4x4) for hero cafe albedo, normals, ORM, alpha cutouts, and lightmaps.
   - **ETC1S** (`0.5 B/px` transcoded to BC1/ETC1) for roads, court asphalt, modular bungalows, bark, and character albedos.
6. **Worker cleanup:** Dispose `KTX2Loader` WASM transcoder workers immediately after Block 1 textures finish uploading to GPU memory.

### 13.2 Block 1 Performance & Memory Budget Table

| Metric | Mobile Baseline | Desktop / Laptop Cap |
| :--- | :--- | :--- |
| CPU Frame Time | `< 5.0 ms` | `< 5.0 ms` |
| GPU Frame Time | `< 11.0 ms` | `< 11.0 ms` |
| Total Frame Target | `16.67 ms` (`60 FPS`) | `16.67 ms` (`60 FPS`) |
| Draw Calls | `< 100` | `< 200` |
| Visible Triangles | `<= 150,000` | `<= 500,000` |
| VRAM Hard Ceiling | `<= 150 MB` | `<= 350 MB` |
| Block 1 Initial Download | `< 15 MB` | `< 25 MB` |
| WASM Gzip Size | `< 300 KB` | `< 300 KB` |

### 13.3 Exact Triangle Breakdown (Peak Mobile View)

| Asset Group | Rendering Method | Unique Tris | Rendered Peak Tris |
| :--- | :--- | :--- | :--- |
| Rock'an Cafe shell, roof, veranda, props | Static Mesh (UV2 lightmap) | `8,000` | `8,000` |
| Basketball court, hoops, curbs, decals | Static Mesh + decal atlas | `3,500` | `3,500` |
| Chain-link fence + sliding gate | Alpha-cutout planes (`alphaTest: 0.5`) | `800` | `800` |
| Modular housing corridor (`2-3` types, 1:1 lot positions) | `InstancedMesh` + frustum cull / fog | `10,000` | `24,000` |
| Roads, drainage, lampposts, trash bins | Static / `InstancedMesh` | `8,000` | `8,000` |
| Tropical trees & shrubs (`180` inst) | `InstancedMesh` + billboard `> 35 m` | `3,500` | `63,000` |
| Player rig (back-facing casual silhouette) | 1 `SkinnedMesh` (CC0/Mixamo base) | `4,500` | `4,500` |
| Wild monkeys (`12` pooled clones) | 12 `SkinnedMesh` (shared atlas) | `1,800` | `21,600` |
| Giant Evil Monkey Boss | 1 `SkinnedMesh` (scaled/retextured) | `6,000` | `6,000` |
| Coins, crates, rings, projectiles, blobs | `InstancedMesh` pools | `800` | `4,000` |
| **Total Peak Block 1** | | | **`143,400` tris** |

### 13.4 Exact Texture & GPU VRAM Budget (Mipmap Factor `4/3`)

Reference (MiB): `2048px` Raw RGBA8 = `21.33 MB`, **UASTC** = `5.33 MB`, **ETC1S** = `2.67 MB`; `1024px` **UASTC** = `1.33 MB`, **ETC1S** = `0.67 MB`.

| Group | Sheets & Format | Est. GPU VRAM |
| :--- | :--- | :--- |
| Rock'an Cafe Hero Albedo | 1x `2048` UASTC | `5.33 MB` |
| Rock'an Cafe Normal + ORM | 2x `1024` UASTC | `2.67 MB` |
| Cafe Hero Lightmap (UV2) | 1x `1024` UASTC (`1.9 cm/px`) | `1.33 MB` |
| Court `7623+PQC` Lightmap (UV2) | 1x `512` UASTC (`6.4 cm/px`; `1024` desktop opt) | `0.33 MB` |
| Court + Road Asphalt Albedo | 2x `2048` ETC1S | `5.33 MB` |
| Court + Road Normal + ORM | 2x `1024` UASTC | `2.67 MB` |
| Housing Modular Kit (2x albedo + 1x ORM) | 2x `1024` ETC1S + 1x `1024` UASTC | `2.67 MB` |
| Foliage Cutouts + Bark | 2x `1024` UASTC + 1x `512` ETC1S | `2.83 MB` |
| Fence, Decals, Trash Bins, Signage | 2x `1024` UASTC | `2.67 MB` |
| Player, Monkeys, Boss (albedo + normal) | 3x `1024` ETC1S + 3x `1024` UASTC | `6.00 MB` |
| **Compressed Texture Subtotal** | | **`31.83 MB`** |
| PMREM Afternoon Sky (`512px` HDR -> cube atlas) | RGBA16F GPU target | `~6.00 MB` |
| Sun Shadow Map | `1024x1024` D32F | `4.00 MB` |
| Geometry VBO/IBO (unpacked GPU buffers) | Static + Rigs + Instances | `~10.00 MB` |
| Swapchain / Depth Targets (Phone to Tablet DPR `1.5`) | Color + Depth | `15.0 - 28.0 MB` |
| **Total Block 1 GPU VRAM** | **Under `150 MB` mobile ceiling** | **`66.8 - 79.8 MB`** |

---

## 14. Audio System & 8-SFX Manifest

- **Lifecycle:** Single `AudioContext` created lazily and unlocked on the first `pointerdown`. Re-call `audioCtx.resume()` on the next `pointerdown` after every `visibilitychange`. Master `GainNode` honors Pause `Audio: On / Off`.
- **Spatialization:** One shared `AudioListener` synced to Camera transform (Slot `1`). Default `PannerNode` (`panningModel: 'equalpower'`, `distanceModel: 'inverse'`, `refDistance: 4`, `maxDistance: 40`). Exception for 1:1 distance: `court_bell` (`ID 6`) uses `refDistance: 12`, `maxDistance: 200` (or `2D` mix on phase transitions) so the clang reads across the `139.7 m` Cafe-to-Court span.

| Event ID | Name | Format | Max Duration | Spatial | Polyphony Cap |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `1` | `step_skate` (footstep / wheel roll slice) | Mono AAC `.m4a` 48 kbps | `0.25 s` | 2D | `2` |
| `2` | `coin_bank` (pickup ping / bank chime pitch) | Mono AAC `.m4a` 48 kbps | `0.40 s` | 2D | `3` |
| `3` | `monkey_chatter` (ambient / alert bark) | Mono AAC `.m4a` 48 kbps | `0.70 s` | **3D `PannerNode`** | `2` |
| `4` | `hit_screech` (player hit + coin spill) | Mono AAC `.m4a` 48 kbps | `0.60 s` | **3D `PannerNode`** | `2` |
| `5` | `tool_fire` (banana toss / blaster hiss / horn) | Mono AAC `.m4a` 48 kbps | `0.80 s` | 2D | `2` |
| `6` | `court_bell` (boss start / phase break clang) | Mono AAC `.m4a` 48 kbps | `1.50 s` | **3D (`maxDist 200 m`)** | `1` |
| `7` | `boss_slam` (leap slam / shockwave thud) | Mono AAC `.m4a` 48 kbps | `1.10 s` | **3D `PannerNode`** | `2` |
| `8` | `shop_chime` (Rock'an Cafe purchase confirm) | Mono AAC `.m4a` 48 kbps | `0.50 s` | 2D | `1` |

Procedural Web Audio synth fallbacks allowed during M0-M2 graybox development.

---

## 15. Touch-First Input & Landscape HUD Specification

### 15.1 Viewport & Core CSS Tokens (`app/assets/css/hud.css`)
- `nuxt.config.ts`: `width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover`.
- **Banned property:** `backdrop-filter: blur()` (triggers expensive GPU passes over live 60 FPS WebGPU/WebGL canvases).
- **Root locks:** `100dvw` / `100dvh`, `touch-action: none`, `user-select: none`, `-webkit-user-select: none`, `-webkit-touch-callout: none`, `overscroll-behavior: none`, `-webkit-tap-highlight-color: transparent`.
- **Digits:** `font-variant-numeric: tabular-nums` on coins, stamina, retreat timer, and compass meters.
- **Zero-Vue stick rendering:** Ring and nub stay mounted at `left: 0; top: 0` (`z-index: 20`) and move exclusively via `el.style.transform = \`translate3d(${x}px, ${y}px, 0)\`` inside `pointermove`.

```css
:root {
  --sa-top: max(12px, env(safe-area-inset-top, 0px));
  --sa-right: max(16px, env(safe-area-inset-right, 0px));
  --sa-bottom: max(14px, env(safe-area-inset-bottom, 0px));
  --sa-left: max(16px, env(safe-area-inset-left, 0px));
  --btn-primary: clamp(64px, 11vmin, 76px);
  --btn-secondary: clamp(54px, 9.5vmin, 66px);
  --btn-context: clamp(50px, 8.5vmin, 60px);
  --btn-skate: clamp(46px, 8vmin, 54px);
  --stick-outer: clamp(108px, 19vmin, 144px);
  --stick-nub: clamp(46px, 8vmin, 60px);
}
```

### 15.2 Z-Index Stack & Thumb Reach Zones
Layers: `0` Canvas -> `10` Invisible Capture Zones -> `20` Stick Visual -> `30` Permanent HUD/Buttons -> `40` Shop/Pause Modals -> `50` Portrait `rotate-guard`.

| Zone | Bounds / Placement | Visual Size | Hitbox (`+6px` halo) | Notes |
| :--- | :--- | :--- | :--- | :--- |
| Top Status Strip | `top: var(--sa-top); height: 40px` | Compact pills | Pause `44x44 px` | Banked/Carried coins, HP, Stamina, Boss bar, Retreat timer |
| Left Floating Stick | `left: 0; bottom: 0; top: 56px; width: min(44vw, 380px)` | `108-144 px` | Full quadrant | Spawns at thumb touch; radial deadzone `12%`; `>= 85%` triggers sprint |
| Right Look Zone | Remaining viewport right of stick zone | Transparent | Full zone | Multi-touch drag rotates camera (`0.0045 rad/px` default) |
| Primary (`Jump/Ollie`) | `right: 8px; bottom: 8px` in safe-area box | `64-76 px` | `76-88 px` | `buttons` bit `0`; icon swaps to Ollie when mounted |
| Secondary (`Tool/Aim`) | `right: calc(var(--btn-primary) + 32px); bottom: 14px` | `54-66 px` | `66-78 px` | Tap fire; hold+drag aims; **swipe-up > 32px** emits bit `4` to cycle tool; CSS `--cd-deg` radial fill |
| Context (`Interact`) | `right: 14px; bottom: calc(var(--btn-primary) + 32px)` | `50-60 px` | `62-72 px` | Hidden when `context_id == 0`; `150 ms` min state hold |
| Skate Toggle | `right: calc(var(--btn-primary) + 28px); bottom: calc(var(--btn-primary) + 28px)` | `46-54 px` | `58-66 px` | Hidden until Skateboard owned (`upgrades_mask` bit `0`) |

All adjacent hitboxes maintain **>= 12.0 px dead gap** (verified mathematically at both `64/54/50/46` phone min clamp and `76/66/60/54` tablet max clamp).

### 15.3 Pointer Safety & Lazy KB/M Adapter
- **Pointer Events only:** Call `setPointerCapture(e.pointerId)` on down; track distinct IDs for stick, look, and tool aim simultaneously.
- **OS Interrupts:** On `pointercancel`, `blur`, or `visibilitychange`, clear `pointerId` map and zero `move_x`, `move_y`, `look_dx`, `look_dy`, and `buttons`.
- **Lazy KB/M Switch:** Default to touch layout if `(pointer: coarse)`. On first key press or fine-pointer mouse click, set `data-pd-input-mode="kbm"` to hide `[data-pd-touch-only]` immediately without reloading.
- **KB/M Bindings:** `WASD`/Arrows move, `Shift` sprint/skate toggle, `Mouse` (Pointer Lock) look, `Space` jump/Ollie, `Left Click` / `Q` tool fire, `E` context interact, `1`/`2`/`3` select Banana/Blaster/Megaphone, `Esc` / `P` pause.

### 15.4 Context Button Priority (`context_id`, `150 ms` Hold Hysteresis)

| Priority | `context_id` | Enter / Exit Radius | Label / Icon | Behavior |
| :--- | :--- | :--- | :--- | :--- |
| `1` | `4` Boss Bell | `2.6 m` / `3.3 m` | `Ring Bell` | Pulsing gold border; only when `BOSS_BELL_ARMED` |
| `2` | `3` Cafe Shop | `2.5 m` / `3.2 m` | `Shop` | Disabled while `SHOP_LOCKED` during active boss waves |
| `3` | `2` Pickup / Bounty | `2.0 m` / `2.6 m` | `Grab` / `Tag` | Optional tap-collect/tag (coins also auto-pickup on walk-over) |
| `4` | `1` Vault | `1.4 m` / `1.9 m` | `Vault` | Low walls / court perimeter props |
| `5` | `0` None | Default | Hidden | `opacity: 0; pointer-events: none` |

---

## 16. Persistence & Save Schema v1

Storage key: `project_duri.save.v1` inside `localStorage` wrapped in `try/catch` (private browsing or full quota degrade gracefully in memory with zero crash).

```json
{
  "schemaVersion": 1,
  "coinsBanked": 0,
  "coinsTotalBanked": 0,
  "upgradesMask": 0,
  "bountiesCleared": 0,
  "bossDefeated": false,
  "graphicsMode": "auto",
  "audioEnabled": true
}
```

- **Validation:** On load, verify `schemaVersion === 1`, clamp integers `>= 0`, `bountiesCleared <= 3`, `graphicsMode` in `["auto", "low"]`. Corrupt JSON falls back silently to defaults.
- **Write triggers:** Only on (1) safe-zone coin bank, (2) upgrade purchase, (3) bounty clear, (4) boss defeat, (5) Pause graphics/audio toggle. Never write inside `rAF`.

---

## 17. Accessibility & Localization Baseline

- **Language Structure:** Ship Block 1 in **English** with all HUD/modal labels stored in one flat dictionary (`app/utils/strings.ts`) so **Bahasa Indonesia** (`id`) drops in cleanly in a future update with zero hardcoded template strings.
- **Readability & Contrast:** All pill overlays use opaque dark backing (`rgba(16, 22, 20, 0.72)`) with high-contrast text (`>= 4.5:1`) against the bright afternoon Riau sky.
- **Non-Color Indicators:** Boss ground telegraphs combine shape (expanding ring vs arrow strip vs pulsing boundary) with brightness; Context button pairs icon + `aria-label`; off-screen monkey threats use 3D `PannerNode` audio cues.
- **Haptics:** Optional `navigator.vibrate?.(12)` on Context tap and damage hit (safely no-ops on iOS Safari).
- **Screen-Shake Cap:** Keep boss slam camera shake subtle (`<= 0.12 m` amplitude, `0.25 s` decay) to prevent motion discomfort.

---

## 18. PWA Manifest, Build Pipeline & Static Hosting Headers

### 18.1 `public/manifest.webmanifest`

```json
{
  "name": "Komplek D",
  "short_name": "Komplek D",
  "start_url": "/",
  "display": "fullscreen",
  "orientation": "landscape",
  "background_color": "#0d1210",
  "theme_color": "#0d1210"
}
```

Note: iOS Safari ignores Fullscreen API in browser tabs; players enter full chrome-free landscape via **Add to Home Screen**.

### 18.2 Build Sequence

```powershell
# 1. Compile Rust WASM (single-threaded), size-optimize, and enforce the < 300 KB gzip budget
bun run build:wasm

# 2. Refresh the asset manifest with the new WASM byte count
python tools/assets/validate_assets.py

# 3. Generate static Nuxt bundle via Bun
bun run generate
```

Static deployments serve the committed `public/wasm/project_duri_sim.wasm` and do not compile Rust; rebuild and commit the WASM in the same PR as any `crates/sim` change.

### 18.3 Static Server Headers (Dokploy / Caddy / Nginx)
- `*.wasm`: `Content-Type: application/wasm` (required for `WebAssembly.instantiateStreaming`).
- Only fingerprinted Nuxt assets (`/_nuxt/<hash>.<ext>`) receive `Cache-Control: public, max-age=31536000, immutable`. Mutable paths — `/wasm/*`, `/assets/block1/*`, `/icons/*`, and `/_nuxt/builds/latest.json` — use `Cache-Control: no-cache` so a new WASM/asset deployment is never served stale. See `docs/STATIC_HOSTING.md` for the implemented Caddy and Vercel header rules.
- `index.html` & `manifest.webmanifest`: `Cache-Control: no-cache` (prevents stale JS glue pairing with new WASM ABI).
- Compression: Enable Brotli (`br`) and `gzip` for `.wasm`, `.js`, `.css`, `.glb`.
- **No COOP/COEP headers** needed (single-threaded WASM).

---

## 19. Debug Overlay, Profiling & Device Acceptance Matrix

### 19.1 URL Query Flags
- `?debug=1`: Displays a plain `2 Hz` fixed monospace strip in top-center containing: `FPS`, `frame ms`, `draws`, `tris`, `DPR`, `pos (x,z)`, `dist_court`, `monkeys`, `backend` (`webgpu` vs `webgl2`), `boss_phase`, `safe/lock`.
- `?timing=1`: Adds frame, simulation, sync, render-submit, and GPU timing metrics to the debug overlay (requires `?debug=1`).
- `?renderer=webgl`: Bypasses WebGPU and boots `WebGPURenderer({ forceWebGL: true })` directly for A/B driver benchmarking.
- `?site=candidate`: Runs the developer fidelity candidate under `/assets/site-candidate/` (candidate world, WASM, and streamed chunks with its own site hash) instead of the default release. The candidate is not promoted; see `docs/evidence/block1-site/fidelity-candidate.md`.

### 19.2 Device Acceptance Matrix

| Device | Target OS / Browser | Expected Backend | Pass Criteria |
| :--- | :--- | :--- | :--- |
| **Galaxy S23 Ultra** | Android / Chrome | WebGPU (Vulkan) vs `?renderer=webgl` | Sustained `>= 55 FPS` (`auto` DPR), zero thermal collapse over `5 min`; ship whichever backend benchmarks faster |
| **iPhone 17 Pro** | iOS / Safari & PWA | WebGPU (Metal) / WebGL2 | Safe-area notch flip (left/right) clean; zero tab VRAM reload; audio unlocks & resumes cleanly |
| **MatePad Mini** | HarmonyOS 4.3 browser | WebGL2 fallback | Touch stick `min(44vw, 380px)` comfortable; `>= 45-60 FPS` on `Auto` or locked `60 FPS` on `Low` |
| **MacBook Air M4** | macOS / Chrome & Safari | WebGPU (Metal) | Locked `60 FPS` at DPR `1.5` (`1440p` external monitor included); seamless lazy KB/M switch |

---

## 20. Risk Register, Open Verification Gates & Parallel-Agent Rules

### 20.1 Key Risks & Mitigations

| Risk | Severity | Mitigation |
| :--- | :--- | :--- |
| **Three.js `WebGPURenderer` API drift** | High | Lock exact `three` version in `package.json`; verify `three/webgpu` import, `compileAsync`, and `renderer.backend` flag before building TSL materials. |
| **Mobile Vulkan driver slower than WebGL2** | Medium | Ship `?renderer=webgl` toggle and run real 5-min A/B benchmark on Galaxy S23 Ultra; flip default if WebGL2 beats WebGPU on small draw counts. |
| **iOS Safari tab reload from VRAM spikes** | High | Hard cap `<= 150 MB` mobile VRAM, dispose `KTX2Loader` workers post-upload, cap DPR `1.5`, test in real PWA mode. |
| **Real-world IP / signage exposure** | Medium | Scrub corporate logos (`PT. PHR`), gate codes, and stylize cafe signage prior to any public release or open-source push. |
| **Asset creation bottleneck (rigged models)** | Medium | Block out with primitive graybox + CC0/Mixamo base rigs first; never block M0-M3 gameplay coding on hero textures. |

### 20.2 Open Pre-Coding Verification Gates
1. Run `tools/geo_to_local.py` on legal OSM/aerial traces for the `~190 m x 120 m` corridor anchored at Rock'an Cafe IRL customer seating `(0.0, 0.0)` (`1.251290, 101.203248`) to IRL basketball court `7623+PQC` (`+127.2, -57.8 m`), locking `CAFE_YAW`, `COURT_YAW`, exact street detour length (`~165 m` est.), elevation relief check (`< 0.5 m` flat vs terrain grid), cafe shell offset vs `7623+J77` (`-8.5, -27.4 m`), and final `SPAWN_YAW`.
2. Confirm exact `three` package version exports for `WebGPURenderer` and TSL node helpers.
3. Confirm CC0/Mixamo license compatibility with `ASSET_LICENSES.md` before committing `.glb` binaries.

### 20.3 Parallel-Agent / Contributor Invariants (Conflict Prevention)
If splitting work across parallel coding agents or sessions:
- **Never** change `#[repr(C)]` field offsets in Section 11.3 without updating both Rust `types.rs` and TS `bridge.ts` in the same commit.
- **Never** put per-frame coordinates, timers, or touch deltas into Vue reactive `ref` / `reactive` state.
- **Never** add `backdrop-filter: blur()`, raw GLSL `ShaderMaterial`, Rapier/PhysX, or `SharedArrayBuffer` dependencies.
- **Never** add a global shop button outside Rock'an Cafe's veranda trigger.
- Respect file ownership boundaries: `crates/sim/**` (Simulation), `app/engine/renderer.ts + assets.ts + sync.ts` (Rendering), `app/components/** + hud.css + pointer.ts` (HUD/Input).

---

## 21. Production Milestones & Exit Criteria

1. **M0 - Graybox & Repo Scaffold:** Initialize `project_duri`, `tools/geo_to_local.py`, Bun + Nuxt shell, `crates/sim` (`Aabb` + `Obb2d`, `< 300 KB` gzip), rough aerial-traced 1:1 `block1.glb` with Rock'an Cafe seating `(0,0)` + `7623+PQC` (`+127.2, -57.8`). *Exit:* Player walks full `139.7 m` corridor with OBB collision, `?debug=1` pos readout, and spring-arm camera.
2. **M1 - Touch HUD & Safe Zone Hub:** Wire `pointer.ts` (`InputState` 24 B), `GameHud.vue`, `cafe.rs` safe zone + `2.5/3.2 m` counter hysteresis, compass chevron, `ShopModal.vue`, and FTUE ghost hints. *Exit:* Verified on physical phone in both landscape orientations.
3. **M2 - Monkeys, Economy & Bounties:** Add 12 pooled `SkinnedMesh` monkeys, boids push, anti-cheese lob, `CoinDropCluster` recovery, 3 bounties, and `project_duri.save.v1`. *Exit:* Full extract-bank-buy loop completes with zero allocations in `rAF`.
4. **M3 - Giant Evil Monkey Boss:** Implement `boss.rs` waves `1, 11, 2, 12, 3, 99`, sealed gate AABB, `SHOP_LOCKED`, ground telegraphs, retreat anti-stall heal, and `+500` coin reward. *Exit:* Boss playable start-to-finish with zero porch-cheese exploits.
5. **M4 - Photoreal Pass & Device Audit:** Replace graybox with baked-lightmap KTX2/Meshopt `block1.glb`, PMREM HDRI, TSL wet-asphalt/canopy shaders, 8 mono SFX, and `KTX2Loader` disposal. *Exit:* Passes Section 19.2 device matrix under `150 MB` VRAM, `< 100` draw calls, `<= 150k` tris.

---

## 22. Explicit Non-Goals (Out of Scope for Block 1)

- No multiplayer, leaderboards, user accounts, or backend API server.
- No Rock'an Cafe interior modeling or sit-down cafe minigame.
- No real-time raytracing, SSR, SSAO, dynamic foliage global illumination, or multi-pass bloom.
- No Rapier/PhysX physics engine or `SharedArrayBuffer` multithreading.
- No distance compression or stylized layout shrinking (exact 1:1 real-world meters always apply).
- No Block 2+ streaming chunks until Block 1 hits all M4 device acceptance gates.
- No native raw-Vulkan APK/desktop wrapper (re-evaluate Rust `wgpu` native only if web limits block future releases).
