# Block 1 fidelity candidate

The candidate is a meter-scale approximation. Field acceptance is pending. The checked-in default release at `9d9d8928abbe70fffa4c2603a422eb5b59767987` is the rollback reference. The historical [acceptance report](acceptance-report.md) and [trace report](trace-report.md) retain their original verdicts.

The current verification tooling and regression evidence are recorded in the [verification regression report](regression-report.md). Candidate and release commands remain scoped to the exact bundle under test.

## Mapped golf-course excerpt

The pinned district OSM footprints contain way `306143197`, tagged `leisure=golf_course`. The candidate district builder renders its polygon as a low green base beneath the WorldCover cells and mapped road surfaces. This makes the mapped golf-course area visible without treating its perimeter as a surveyed boundary. Nearby residential road geometry includes OSM ways `171586557` and `171588703` from the pinned site extract. The attached map crop helps identify this road layout, but it has no usable coordinate grid. Its orange mark is not promoted to a feature because no matching pinned object or exact position is supported; no entrance, fence, or waypoint is added from it.

Source pins: the route OSM snapshot is SHA-256 `5c45bcc2274c2ab6d4b02f9149999b520191e5e8bef0b07df2192c1fb2bc4dd4` and its derived footprints are `8a6f766908ad9b9c1bd5065240376eb7f9be73af64a4af133116872a9b086a66`; the site OSM snapshot is SHA-256 `2f7809de0ca37fed680bb0d2e54ce150eaaf20e141c54fa153cd2d44fdfff877`. OSM feature references: [golf-course way 306143197](https://www.openstreetmap.org/way/306143197), [road way 171586557](https://www.openstreetmap.org/way/171586557), and [road way 171588703](https://www.openstreetmap.org/way/171588703). The source registers describe the extracts, dates, license, and accuracy limits.

## Baseline runtime

| Layer | Default release |
| --- | --- |
| Static | `/assets/block1/block1.glb` contains the flat Block 1 scene, both road presentations, procedural landmarks and the painted court. The cafe and court have separate lightmaps. |
| Procedural fallback | The loader can substitute a low-detail Block 1 scene after a base GLB load failure. A fallback frame is ineligible for site verification. |
| Streamed | `/assets/district/campsite/spatial-chunks.v1.json` describes 23 chunks. The older report totals 501,268 asset bytes and 8,034,384 estimated resident bytes across the index. Concurrent residency requires a device measurement. |
| Simulation and sync | `/wasm/project_duri_sim.wasm` supplies dynamic character and prop transforms, pickups and gate state through the existing zero-copy bridge. |
| Diagnostics | Debug timing and rendering overlays are optional. Renderer, DPR, viewport, asset URL, fallback state and save should be recorded with each visual or replay capture. |

## Coverage

| Extent | Basis | Status |
| --- | --- | --- |
| Block 1 | Existing design anchors and the pinned site OSM extract | Candidate roads are provisional. The cafe seating, service point and court geometry still need independent controls. |
| Extended journey | Two stored route legs and a 100 m corridor on either side | Locked-origin Cafe-to-Gate 3 plus the Gate 3 road approach to the court Plus Code. The combined 5,018.8 m includes repeated segments. |
| Whole camp | Awaiting an approved boundary and independent inventory | Extent and completeness unknown. |

## Landmark conflicts

| Item | Existing gameplay | Candidate evidence | Promotion requirement |
| --- | --- | --- | --- |
| Datum and spawn | WGS84 `1.251290, 101.203248` at local `(0, 0)` | OSM cafe way `173664276` identifies a mapped shell, about 26 m from spawn at the nearest edge. Seating and the counter are separate claims. | Locate the actual shell, seating, service point and accessible paved connections with independent controls. |
| Court | Local center `(127.2, -57.8)`, yaw 0° | OSM pitch way `887556859` has centroid about `(120.03, -50.64)` and long axis near 81.5° from X. The corresponding physical edges remain uncertain. | Survey the painted corners, apron, hoops, fence and gate separately. Record a documented owner decision before changing the locked gameplay frame. |
| Terrain | Flat gameplay baseline | Three DEMNAS samples returned no data. | Measure the relief, curb heights, breaklines and building elevations against a named datum. |

## Owner route correction

The runtime follows the locked-origin route to Gate 3, then follows a separately routed foot approach from Gate 3 toward the court Plus Code. The owner-provided Cafe-to-Gate 3 foot route uses the same ordered 17 OSM ways as the runtime route. The owner cafe pin is about 37.4 m from the locked origin, so the runtime keeps its established start and saved route cursors. Candidate road geometry includes the additional OSM ways sourced for the owner route comparisons at their mapped meter-scale coordinates.

The owner screenshots show Gate 3 to Gate 4 and Wisma Antara to the cafe in a car profile. Independent foot routes were sourced for comparison, but the Gate 3 to Gate 4 route differs from the pinned OSM road centerlines by up to 15.15 m. The Gate 4 to Wisma connector is inferred because no screenshot shows it; its foot route and the Wisma to cafe route differ from pinned centerlines by up to 43.06 m. Those legs are not used for gameplay guidance. The court approach does not establish a court entrance. Route pins and names remain unsurveyed references.

The source register in [block1-route](../block1-route/source-register.md) records the screenshot distances, foot-router results, OSM way pins, and uncertainty for each leg.

## Street asset audit

The pinned extracts support road centerlines and selected building footprints. They do not support a 1:1 street scene inventory. The route corridor contains 16 closed building footprints; none has `height`, `building:levels`, `building:material`, `roof:material`, or `roof:shape`. The candidate generator extrudes those outlines with a 4 m estimated default and generic wall and roof materials. Footprint alignment is contributor geometry, while massing and appearance are proxies.

The site extract contains 44 highway ways. Surface is tagged on 23: 10 `asphalt` and 13 `concrete`; the remaining 21 have no surface value. The shared candidate road union currently renders one road material and estimates widths by highway class. Therefore neither all roads nor their materials can be described as surveyed asphalt. A source-backed material correction would need to carry each way's `surface` tag through overlap ownership into the generated road material groups; do not assign an appearance to the untagged ways.

Neither the route corridor footprints nor the site extract contains a `barrier` or `street_lamp` feature. This is an extract omission, not evidence that fences or lamps are absent. No street lamps or roadside fences are generated from these sources. The gameplay court fence and gate remain design geometry and are not validated by the road audit.

Audit inputs are the pinned `../block1-route/footprints.geojson` (SHA-256 `8a6f766908ad9b9c1bd5065240376eb7f9be73af64a4af133116872a9b086a66`) and `site-footprints.geojson` (SHA-256 `16761b3d4fc01515a2d9cf46afc1bce16f93c1bbd0f23ff117f486dbc8b12b93`). Their source dates, coverage and ODbL limits are recorded in the respective source registers. OSM requires attribution and states its data is open under ODbL; that license does not supply positional accuracy or completeness guarantees ([OSM copyright and license](https://www.openstreetmap.org/copyright)).

## Candidate build

From the repository root on a prepared build machine, use the pinned Python asset libraries, system Bun ≥1.5, Cargo and the `wasm32-unknown-unknown` target. Keep the checked-in WorldCover extract unless refreshing it intentionally.

```sh
export SYSTEM_BUN="$(command -v bun)"
"$SYSTEM_BUN" --version
python3 -B tools/data/build_block1_route_footprints.py
python3 -B tools/export_campsite_route.py
python3 -B tools/assets/build_world.py --candidate
python3 -B tools/assets/build_district_chunks.py --candidate
git show 49380826a48d409540ae000a34bde5a264577caa:public/assets/block1/block1.glb > public/assets/site-candidate/legacy-block1.glb
cargo build -j2 --manifest-path crates/sim/Cargo.toml --target wasm32-unknown-unknown --release
"$SYSTEM_BUN" tools/assets/finalize_wasm.ts --candidate
```

Generate and publish the candidate GLBs, district index, feature ledger and candidate WASM together under `/assets/site-candidate/`. Keep the base release paths available as the coherent rollback. Candidate world and district roads share the seam X −30 to 160 m and Z −90 to 30 m. The rendered road plate is at Y 0.01 m. Source elevation remains unknown.

Open `/?site=candidate` to run the candidate simulation and inspect the Legacy, Current, Candidate and Difference views from its camera. Append `&renderer=webgl` to exercise the forced WebGL2 path. The historical view loads the archived static Block 1 GLB on demand. Open `/` for the default release.

## Verification

Run the historical diagnostics and confirm the pinned inputs and rollback assets:

```sh
python3 -B tools/data/test_verify_site.py
python3 -B tools/data/verify_site.py --mode baseline
python3 -B tools/data/verify_site.py --mode geometry
```

Geometry mode checks the compiler and the planned road union and ownership split before GLB or WASM serialization. It also runs a fixed-seed lateral walk against the pinned release WASM. Candidate mode repeats that walk against the newly generated WASM with the same start and input.

The candidate verifier runs its strict TypeScript WASM checks through Bun. It rejects missing candidate chunks, malformed or stale-hash GLBs, incomplete feature ledger rows, and decoded compressed sidecars that differ from their raw assets.

After generating a complete candidate, verify GLB scene positions against district bounds, sample compiled and exported road surfaces at 0.5 m intervals, compare exported road probes with WASM walkability, and verify the historical GLB and ledger:

```sh
python3 -B tools/data/verify_site.py --mode candidate
python3 -B tools/data/verify_site.py --mode candidate --public-root .output/public --require-compressed
```

The second command compares decoded Brotli and gzip sidecars against the raw WASM and one district GLB. It checks the generated static tree. Deployed content-negotiation response checks require a deployment. Release mode fails while required evidence is pending.

The full prepared-machine suite also includes:

```sh
cargo test -j2 --manifest-path crates/sim/Cargo.toml
"$SYSTEM_BUN" test app/engine/debug-timing.test.ts
"$SYSTEM_BUN" app/engine/spatial-streaming.test.ts
"$SYSTEM_BUN" node_modules/nuxt/bin/nuxt.mjs prepare
"$SYSTEM_BUN" node_modules/vue-tsc/bin/vue-tsc.js --noEmit -p .nuxt/tsconfig.json
"$SYSTEM_BUN" node_modules/typescript/bin/tsc --noEmit -p tsconfig.tools.json
"$SYSTEM_BUN" node_modules/nuxt/bin/nuxt.mjs generate
"$SYSTEM_BUN" tools/assets/compress_static.ts .output/public
python3 -B tools/assets/validate_assets.py
```

## Evidence for promotion

1. Collect at least six distributed controls, four separate withheld checkpoints, two independent long baselines and short building dimensions. Record method, accuracy, date, repeats and permission.
2. Collect a measured road and terrain inventory with junctions, widths, curbs, grades, drains, breaklines and a vertical datum. Survey entries and layout features that affect movement separately.
3. Capture authorized current photos at the cafe, court and route decisions from both directions. Record camera calibration, pose, crop and usage rights. Keep restricted originals outside the public build.
4. Agree the camp boundary and assess independent inventory coverage. Record omissions and restricted or unobserved areas.
5. Run matched visual reviews, traversal replays and device profiles. Report residuals plus combined uncertainty and bind the results to the tested build.

Add `--residuals path/to/residuals.csv` to summarize supplied independent comparisons. The CSV columns are `gate,feature_id,sample_id,residual_m,combined_uncertainty_m`. Accepted measurement gates are `absolute_position`, `hero_geometry`, `streets`, `walkable_elevation` and `roof_elevation`. Include only corresponding observed features, sample line and polygon boundaries in both directions at intervals of 0.25 m or less, and keep fit controls out of the holdout set. The vertical thresholds remain proposals pending owner adoption.

Release mode also requires `--release-evidence path/to/evidence.json`. Keep that record with the approved evidence. It contains `date` (ISO date), `extent` (named approved area), `site_hash`, `world_sha256`, `district_manifest_sha256`, `wasm_sha256`, `residuals_sha256` and `gates`. Each gate shown in the verifier output requires a reviewed `status: "pass"`, a `reviewer` and an accessible evidence `reference`. The command checks the artifact binding and submitted residuals. Reviewers are responsible for survey validity, coverage, permissions and the recorded decisions.
