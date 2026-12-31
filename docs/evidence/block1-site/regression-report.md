# Block 1 Verification Regression Report

Date: 2026-12-31

## Scope

This report records verifier tooling and negative-artifact checks for work based on `375b90098d474b66d73c18003e31c5b825c7f7ed`. It does not accept or promote a site build. At the initial checkout inspection, `public/assets/site-candidate/` did not exist, so candidate asset parity, decoded deployment assets, and release mode could not pass.

The acceptance report remains the historical site verdict. These checks cover reproducibility and fail-closed behavior only.

## Verification changes

The JavaScript verification entry points are now strictly checked TypeScript files run through Bun. `tools/data/verify_site.py` invokes both files through the selected `SYSTEM_BUN` executable or the `bun` found on `PATH`.

Candidate verification now rejects candidate chunk IDs missing from the legacy index unless the manifest retains them. It validates each feature ledger row for a unique ID, source, allowed disposition, and nonempty reason. Every ledger omission also needs an ID and reason.

The regression suite exercises missing and malformed GLBs, missing physical chunks, omitted manifest chunks, a one metre court-anchor shift, a rotated court-marking mesh, removed road surface coverage, mismatched GLB and WASM site hashes, and compressed sidecars that decode to different bytes.

## Checks run

| Check | Result |
| --- | --- |
| `python -B tools/data/test_verify_site.py` | Pass, 14 tests. |
| `bun node_modules/typescript/bin/tsc --noEmit -p tsconfig.tools.json` | Pass. |
| `bun run check` | Pass. Nuxt emitted a warning that Node.js 24.3.0 is outside its supported versions. |
| `bun test app/engine/site-candidate.test.ts app/engine/spatial-streaming.test.ts` | Both app check scripts completed and printed their pass messages. Bun reported 0 framework tests because these files use executable assertions rather than `bun:test`. |
| `python -B tools/data/verify_site.py --mode baseline` | Fail. Historical road and court diagnostics reproduce, but three configured artifact/input pins differ. |
| `python -B tools/data/verify_site.py --mode candidate` | Fail as required because the candidate manifest and bundle are absent. |
| `python -B tools/data/verify_site.py --mode geometry` | Fail. Road surface parity reports 36 mismatches. A concurrent road-compiler edit changed the source hash during this task, so the result is interim and must be rerun after integration. |

The TypeScript checks and Bun smoke tests ran with Bun `1.3.11`. The repository declares Bun `>=1.5.0`; the required toolchain floor was not available in this environment.

The current app assertion scripts inject a failed candidate base GLB load and a mismatched base GLB hash, and exercise failed chunk retries and error reporting. An app-level test for the final verification-blocked status is pending integration with the app owner.

## Baseline diagnostics

The baseline verifier reports these differences against its configured hashes:

| File | Observed SHA-256 | Configured SHA-256 |
| --- | --- | --- |
| `docs/evidence/block1-site/site-footprints.geojson` | `c99ff5c1fef6fd3f3afb26229032d32e47ebafe56de1aa5271117b9f3179c144` | `16761b3d4fc01515a2d9cf46afc1bce16f93c1bbd0f23ff117f486dbc8b12b93` |
| `tools/data/block1-geospatial-reference.geojson` | `2bb3ade078b2af70a233c4a41291a4691b782a9df6619fc09b966ae86295a4ce` | `25d30f59d3cdd1196b5fa2763e64ca878ee0e034da710456cf05a35c4fdcc603` |
| `public/assets/block1/manifest.json` | `891a742af59e14d6300bc919a338b9ff3010f39916fe9fa7c30b0738a30389a8` | `8f5a07806a52625a3d4655a5c37d17ecc0fad5700f1ec0749641e59ab18b2217` |

The frozen road diagnostic still reports 500 segments, 101 samples, 83 samples over 3.5 m, 54 over 10 m, median 11.506 m, and maximum 36.539 m. The court long-edge diagnostic remains 81.543 degrees. Both match their existing tolerances.

## Remaining acceptance evidence

No candidate bundle was available to verify candidate GLB transforms, matching chunk and WASM hashes, or compressed and uncompressed production outputs. The verifier's synthetic bundle tests prove its checks reject stale hashes and altered compressed payloads, but they are not release-bundle evidence.

Site acceptance also remains pending authorized controls and withheld checkpoints, matched current imagery, a named vertical datum and measured elevations, an approved coverage inventory, human visual review, and cold and warm device profiles. Keep the site verdict failed until those gates and the regenerated candidate bundle pass against one pinned compiler hash.

The full section 6 suite is not complete. Hole-aware polygon verification and elevation interpolation have no current evidence-backed implementation to exercise. Rust attachment parity and bidirectional walk, skate, gate, and route-transition replays need the regenerated candidate bundle. Device, network, cache, and deployed content-negotiation checks need their target environments.
