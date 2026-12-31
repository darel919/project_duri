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
| `python -B tools/data/test_verify_site.py` | Pass, 17 tests, including shared-edge continuity, hole-aware polygon winding and conservative residual statistics. |
| `bun node_modules/typescript/bin/tsc --noEmit -p tsconfig.tools.json` | Pass. |
| `bun run check` | Pass. Nuxt emitted a warning that Node.js 24.3.0 is outside its supported versions. |
| `bun test app/engine/site-candidate.test.ts app/engine/site-verification.test.ts app/engine/spatial-streaming.test.ts` | All three app check scripts printed their pass messages, including failed base GLB, hash mismatch, blocked status, and missing or failed chunk cases. Bun reported 0 framework tests because these files use executable assertions rather than `bun:test`. |
| `python -B tools/data/verify_site.py --mode baseline` | Fail. Historical road and court diagnostics reproduce, but three configured artifact/input pins differ. |
| `python -B tools/data/verify_site.py --mode candidate` | Fail at site hash `625e6c4c6b43f726cf313fd6981fb6a3f323557b1ea195ce283988fac18dc0a4`. It checked all 40 candidate chunks, the 4,212-row ledger and the candidate WASM. Back-face culling passes and no candidate chunks are missing. Road surface parity reports 2,732 mismatches across 908,352 samples; WASM walkability reports 4,083 mismatches across 1,067,633 probes. Three configured source or baseline pins also differ. |
| `python -B tools/data/verify_site.py --mode geometry` | Fail at the same candidate source hash. Road plan parity reports 36 mismatches across 855,216 samples. Each of the two saved itinerary legs also has six centerline samples outside the exported surface. |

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

The generated candidate base GLB, manifest, feature ledger, all 40 manifest-listed chunk GLBs and WASM are linked to site hash `625e6c4c6b43f726cf313fd6981fb6a3f323557b1ea195ce283988fac18dc0a4`. The archived comparison GLB was restored from its documented source commit and matches the frozen SHA-256. Candidate mode reports no missing chunks and passes above-view culling, but the compiled/rendered road and WASM walkability probes disagree. It also reports three configured pin mismatches. The verifier's synthetic bundle tests reject missing and malformed GLBs, missing physical chunks, stale hashes, and altered compressed payloads; those fixture checks do not stand in for target deployment evidence.

Site acceptance also remains pending authorized controls and withheld checkpoints, matched current imagery, a named vertical datum and measured elevations, an approved coverage inventory, human visual review, and cold and warm device profiles. Keep the site verdict failed until those gates and the regenerated candidate bundle pass against one pinned compiler hash.

The section 6 unit checks now exercise shared road triangle edges, polygon winding and holes against route-footprint geometry, and residual median, RMSE, p95, maximum, worst conservative feature and insufficient precision. Elevation interpolation remains unimplemented because the saved elevation sources returned no data and no measured elevation samples are available. Rust attachment parity and bidirectional walk, skate, gate, and route-transition replays remain unverified against this candidate. Device, network, cache, decoded compressed-output, and deployed content-negotiation checks need their target environments. Keep the site verdict failed until the road checks and configured pins are resolved and the required acceptance evidence is collected.
