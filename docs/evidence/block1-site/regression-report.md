# Block 1 Verification Regression Report

Date: 2026-12-31

## Scope

This report records verifier tooling and negative-artifact checks for work based on `375b90098d474b66d73c18003e31c5b825c7f7ed`. It does not accept or promote a site build. `public/assets/site-candidate/` was absent at the initial checkout inspection; a generated candidate bundle is now present and has been checked below.

The acceptance report remains the historical site verdict. These checks cover reproducibility and fail-closed behavior only.

## Verification changes

The JavaScript verification entry points are now strictly checked TypeScript files run through Bun. `tools/data/verify_site.py` invokes both files through the selected `SYSTEM_BUN` executable or the `bun` found on `PATH`.

Candidate verification now rejects candidate chunk IDs missing from the legacy index unless the manifest retains them. It validates each feature ledger row for a unique ID, source, allowed disposition, and nonempty reason. Every ledger omission also needs an ID and reason.

The regression suite exercises missing and malformed GLBs, missing physical chunks, omitted manifest chunks, a one metre court-anchor shift, a rotated court-marking mesh, removed road surface coverage, mismatched GLB and WASM site hashes, and compressed sidecars that decode to different bytes.

## Checks run

| Check | Result |
| --- | --- |
| `python -B tools/data/test_verify_site.py` | Pass, 20 tests, including shared-edge continuity, hole-aware polygon winding, conservative residual statistics, f32 ABI probe quantization, and WASM mismatch counts by probe radius. |
| `python -B tools/data/test_site_baseline_pins.py` | Pass, 5 pin and line-ending normalization tests. |
| `bun node_modules/typescript/bin/tsc --noEmit -p tsconfig.tools.json` | Pass. |
| `bun run check` | Pass. Nuxt emitted a warning that Node.js 24.3.0 is outside its supported versions. |
| `bun test app/engine/site-candidate.test.ts app/engine/site-verification.test.ts app/engine/spatial-streaming.test.ts` | All three app check scripts printed their pass messages, including failed base GLB, hash mismatch, blocked status, and missing or failed chunk cases. Bun reported 0 framework tests because these files use executable assertions rather than `bun:test`. |
| `python -B tools/data/verify_site.py --mode baseline` | Pass at baseline revision `9d9d8928abbe70fffa4c2603a422eb5b59767987`. All configured text and binary pins match. Historical road and court diagnostics reproduce within their existing tolerances. |
| `python -B tools/data/verify_site.py --mode candidate` | Pass at site hash `625e6c4c6b43f726cf313fd6981fb6a3f323557b1ea195ce283988fac18dc0a4`, with WASM `8b413f826044b6bc4f92ac8ec8099f879e3746898a06cf840d48c4c0a71e0cf9` (468,192 bytes, 252,059 bytes gzip). All 40 chunks and the 4,212-row ledger verify; no chunks are missing. Render-plan-to-GLB parity passes with 0 mismatches across 1,172,814 samples and no overlaps. WASM walkability parity passes with 0 mismatches across 1,332,910 probes. |
| `python -B tools/data/verify_site.py --mode geometry` | Fail at the same candidate source hash. Raw source-to-render-plan parity reports 33 mismatches across 855,216 samples. Each saved itinerary leg has six centerline samples outside the planned road surface. |
| Parent transport run with Bun `1.5.0` | Pass at that run: Brotli and gzip decoded byte-for-byte for the base world, 40 district chunks, WASM and feature ledger (43 payloads). The current checkout no longer has the sidecars. |
| `bun run tools/assets/verify_candidate_transport.ts public` | Fail in the current checkout. It found 86 missing Brotli or gzip sidecars across the 43 candidate payloads. |
| `bun run tools/assets/verify_candidate_transport.ts .output/public` | Fail in the current static output. The candidate manifest is missing. |

The TypeScript checks and Bun smoke tests ran with Bun `1.3.11`. The repository declares Bun `>=1.5.0`; the required toolchain floor was not available in this environment.

The app assertion scripts inject a failed candidate base GLB load and a mismatched base GLB hash, assert that verification becomes blocked, and exercise missing chunk state, retries and error reporting. These are executable assertion scripts; Bun's `0 pass` count is not a report of absent checks.

## Baseline diagnostics

The baseline verifier reports these differences against its configured hashes:

| File | Observed SHA-256 | Configured SHA-256 |
| --- | --- | --- |
| `docs/evidence/block1-site/site-footprints.geojson` | `c99ff5c1fef6fd3f3afb26229032d32e47ebafe56de1aa5271117b9f3179c144` | `16761b3d4fc01515a2d9cf46afc1bce16f93c1bbd0f23ff117f486dbc8b12b93` |
| `tools/data/block1-geospatial-reference.geojson` | `2bb3ade078b2af70a233c4a41291a4691b782a9df6619fc09b966ae86295a4ce` | `25d30f59d3cdd1196b5fa2763e64ca878ee0e034da710456cf05a35c4fdcc603` |
| `public/assets/block1/manifest.json` | `891a742af59e14d6300bc919a338b9ff3010f39916fe9fa7c30b0738a30389a8` | `8f5a07806a52625a3d4655a5c37d17ecc0fad5700f1ec0749641e59ab18b2217` |

The frozen road diagnostic still reports 500 segments, 101 samples, 83 samples over 3.5 m, 54 over 10 m, median 11.506 m, and maximum 36.539 m. The court long-edge diagnostic remains 81.543 degrees. Both match their existing tolerances.

## Remaining acceptance evidence

The regenerated candidate base GLB, manifest, feature ledger, all 40 manifest-listed chunk GLBs and stable candidate WASM are linked to site hash `625e6c4c6b43f726cf313fd6981fb6a3f323557b1ea195ce283988fac18dc0a4`. The base GLB SHA-256 is `958fd5c09a2ff0c404b5a836faaea697f84a3e99639305f63494f4a6d82da4f2`, the manifest SHA-256 is `8b9bcead06dbc90c4e031a3dfcf0377e2f3e2fe3a9ff9a4e19e3f3594681a4be`, the ledger SHA-256 is `7de8c0380fb982035351899d9f8181a7389cdfd31488018e6d1a22fbf855ec15`, and the final candidate WASM SHA-256 is `8b413f826044b6bc4f92ac8ec8099f879e3746898a06cf840d48c4c0a71e0cf9`. It is 468,192 bytes with 252,059 bytes gzip, under the 300 KB gzip budget. The owner used the optimized Rust release artifact because `wasm-opt` was unavailable. An earlier stable WASM `aaa226731331fb8de8c782c264498253a4ab6945559da20c9b2ff3bbf20f7ca2` had 184 clearance mismatches. The owner traced those to pre-f32 boundary extraction and rebuilt the boundaries from f32-quantized partitioned triangles. The final candidate scan now passes surface parity and all 1,332,910 WASM probes. Baseline source and binary pins also pass. A parent Bun `1.5.0` transport check verified both encodings for all 43 candidate payloads at that run. The current checkout has no sidecars for those payloads, and its static output has no candidate manifest, so current transport and build-output checks fail. The verifier's synthetic bundle tests reject missing and malformed GLBs, missing physical chunks, stale hashes, and altered compressed payloads; those fixture checks do not stand in for target deployment evidence.

Site acceptance also remains pending authorized controls and withheld checkpoints, matched current imagery, a named vertical datum and measured elevations, an approved coverage inventory, human visual review, and cold and warm device profiles. Keep the site verdict failed until those gates and the regenerated candidate bundle pass against one pinned compiler hash.

The section 6 unit checks now exercise shared road triangle edges, polygon winding and holes against route-footprint geometry, residual statistics, f32 ABI coordinates, and mismatch counts by radius. The final stable WASM run passes surface parity and all 1,332,910 walkability probes. Raw source-to-render-plan parity remains 33/855,216, and each itinerary leg retains six centerline misses. Baseline pins pass. The earlier 43-payload compression check passed, but current `public` sidecars are missing and the generated static output omits the candidate manifest. Elevation interpolation remains unimplemented because the saved elevation sources returned no data and no measured elevation samples are available. Rust attachment parity and bidirectional walk, skate, gate, and route-transition replays remain unverified against this candidate. Device profiles, network/cache behavior and deployed content negotiation still need their target environments. Keep site certification pending until the candidate output is present in the current static build and the remaining geographic and target-environment acceptance evidence is collected.

## Follow-up run, 2027-01-02

Scope: candidate verification after candidate mode began to override the court-lock route corridor, with refreshed release pins. A sub-millimetre sliver filter was tried and reverted; it is not part of this change.

| Check | Result |
| --- | --- |
| `cargo test -j2 --manifest-path crates/sim/Cargo.toml` | Pass, 75 tests, including `candidate_site_overrides_the_court_lock_corridor`. |
| Python suites: `test_verify_site.py` (20), `test_site_baseline_pins.py` (5), `test_site_roads.py` (4), `test_export_campsite_route.py` (2), `test_build_district_chunks.py` (7) | Pass. |
| `validate_assets.py` | Pass. The block1 manifest is byte-stable across hash seeds. |
| `bun run check` | Pass. |
| `verify_site.py --mode baseline` | Pass. Release pins are refreshed to manifest `939961e3…` and WASM `706d92d9…`. |
| `verify_site.py --mode geometry` | Fail. Raw source-to-render-plan parity still reports 37 mismatches across 1,273,442 samples. |
| `verify_site.py --mode candidate` | Fail. Road-surface parity still reports 10 mismatches and WASM walkability 18. The candidate road replay now moves 2.4001 m against the 2.4 m target. |
| Candidate with sidecars (`--public-root` on a scratch copy, `--require-compressed`) | Sidecar check passes for the WASM and one chunk. The same 10 and 18 mismatches remain. |
| `verify_site.py --mode release` | Fail. The committed `public` tree has no sidecars for the candidate payloads, so release stops before the evidence gates. On the scratch copy with sidecars, the same 10 and 18 mismatches remain and all seven evidence gates report pending: `absolute_position`, `hero_geometry`, `streets`, `vertical`, `visual`, `coverage`, `devices`. |

The candidate and release WASM are 390,702 bytes, or 167,926 bytes gzip, under the 307,200-byte budget. HEAD sources built with the same toolchain (rustc 1.100.1) give 390,675 bytes, so the increase over the committed 381,644-byte build comes from the compiler. `wasm-opt` is not installed, so the Rust release artifact was used.

Removing the 486 triangles under 1 mm altitude from the plan removed 0.50 m² of a 107,459 m² plan, but it opened seams in the road. The longest road centerline then lies on an exterior boundary, and two candidate clearance checks fail. The 10 and 18 mismatches need a seam-aware fix, such as merging nearly coincident vertices before triangulation.

Python bytecode caches are ignored and no longer tracked.
