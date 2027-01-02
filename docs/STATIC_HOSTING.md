# Static hosting

The generated site in `.output/public` is served by the Caddy configuration in `deploy/Caddyfile`. Caddy can use the same config behind a Dokploy managed proxy by exposing port `8080` to that proxy.

Use Bun 1.5 or later for Nuxt commands. Nuxt checks the runtime's Node compatibility version during builds; the generated Caddy site does not require Node at runtime.

## Build and precompress

Generate the static output, then create Brotli and gzip sidecars for WASM, JavaScript, CSS, and GLB files:

```powershell
bun run generate
bun tools/assets/compress_static.ts .output/public
```

Caddy negotiates `br` and `gzip` from those sidecars and sets `Content-Encoding` and `Vary: Accept-Encoding`. Keep the uncompressed files beside their `.br` and `.gz` sidecars.

## Cache and response headers

The Caddy config returns `Content-Type: application/wasm` for every `.wasm` URL. Responses default to `Cache-Control: no-cache`, which requires revalidation for mutable paths such as `/wasm/project_duri_sim.wasm`, `/assets/block1/*`, `/manifest.webmanifest`, and `/`.

Only fingerprinted Nuxt assets under `/_nuxt/` receive a one year immutable cache policy. The matcher accepts Nuxt's hash-only filenames and filenames with an eight-or-more-character URL-safe hash after a dot or hyphen. Other paths, including the stable `/icons/*` files, remain `no-cache`. Nuxt build metadata such as `/_nuxt/builds/latest.json` also remains revalidatable.

No COOP or COEP headers are configured because the simulation uses single-threaded WASM.

## Local verification

After building and precompressing, start the static server in one PowerShell terminal:

```powershell
docker run --rm --name project-duri-static `
  --publish 127.0.0.1:8080:8080 `
  --mount "type=bind,source=$((Get-Location).Path)\.output\public,target=/srv/site,readonly" `
  --mount "type=bind,source=$((Get-Location).Path)\deploy\Caddyfile,target=/etc/caddy/Caddyfile,readonly" `
  caddy:2-alpine
```

In a second PowerShell terminal, inspect WASM MIME, mutable and fingerprinted cache policies, compression negotiation, and the absence of cross-origin isolation headers:

```powershell
$origin = [UriBuilder]::new('http', '127.0.0.1', 8080).Uri
$wasmUri = [Uri]::new($origin, '/wasm/project_duri_sim.wasm')
curl.exe --head --silent --show-error $wasmUri.AbsoluteUri
curl.exe --head --silent --show-error --header 'Accept-Encoding: br' $wasmUri.AbsoluteUri
curl.exe --head --silent --show-error --header 'Accept-Encoding: gzip' $wasmUri.AbsoluteUri

$hashedName = (Get-ChildItem -LiteralPath '.output/public/_nuxt' -File | Where-Object Name -Match '\.[A-Za-z0-9_-]{8,}\.(js|css)$' | Select-Object -First 1).Name
$hashedUri = [Uri]::new($origin, "/_nuxt/$hashedName")
curl.exe --head --silent --show-error $hashedUri.AbsoluteUri

$hashOnlyName = (Get-ChildItem -LiteralPath '.output/public/_nuxt' -File | Where-Object Name -Match '^[A-Za-z0-9_-]{8,}\.(js|css)$' | Select-Object -First 1).Name
$hashOnlyUri = [Uri]::new($origin, "/_nuxt/$hashOnlyName")
curl.exe --head --silent --show-error $hashOnlyUri.AbsoluteUri

$iconUris = @('/icons/apple-touch-icon.png', '/icons/icon-maskable-512.png') | ForEach-Object { [Uri]::new($origin, $_) }
foreach ($iconUri in $iconUris) { curl.exe --head --silent --show-error $iconUri.AbsoluteUri }

$nuxtMetadataUri = [Uri]::new($origin, '/_nuxt/builds/latest.json')
curl.exe --head --silent --show-error $nuxtMetadataUri.AbsoluteUri

$manifestUri = [Uri]::new($origin, '/manifest.webmanifest')
curl.exe --head --silent --show-error $manifestUri.AbsoluteUri
$mutableAssetUri = [Uri]::new($origin, '/assets/block1/monkey.glb')
curl.exe --head --silent --show-error $mutableAssetUri.AbsoluteUri

$mutableHeaders = curl.exe --head --silent --show-error $wasmUri.AbsoluteUri
$mutableHeaders | Select-String 'Content-Type|Cache-Control|Content-Encoding|Cross-Origin-Opener-Policy|Cross-Origin-Embedder-Policy'
```

Expect the WASM response to have `Content-Type: application/wasm` and `Cache-Control: no-cache`; both fingerprinted Nuxt URL forms should have `public, max-age=31536000, immutable`. The two icon URLs, Nuxt build metadata, manifest, and mutable asset should have `Cache-Control: no-cache`. Brotli and gzip requests should return the matching `Content-Encoding`. Neither response should include COOP or COEP. Stop the local server with `Ctrl+C` when finished.

## Vercel preview

`vercel.json` installs Bun 1.5.0 with the official Bun installer, prepends `$HOME/.bun/bin` to `PATH` for both commands, installs with `bun install --frozen-lockfile`, builds with `bun run generate`, and publishes `.output/public`. Vercel's `bunVersion` setting selects a Function runtime and does not pin the static build executable. The generate script runs `build:wasm`, which executes `tools/assets/build_wasm.ts`. That script compiles the Rust simulation for `wasm32-unknown-unknown`, finalizes the WASM into `public/wasm/project_duri_sim.wasm`, and then creates the static output. On a Vercel or CI build (`VERCEL=1`, or `CI` set to `1` or `true`), the script installs Rust with the minimal rustup profile into `$CARGO_HOME` (default `$HOME/.cargo`) when `cargo` or the `wasm32-unknown-unknown` target is missing. The downloaded `rustup-init` must match the `.sha256` file published beside it. Vercel sets those variables only when the project's system environment variables are enabled. With them disabled, the build stops with a message that Rust is required. Outside those environments the script installs nothing and stops with the same message when Rust or the target is missing.

After changing `crates/sim`, the static generate command rebuilds the WASM automatically. To rebuild it without generating the full site, run:

```powershell
bun run build:wasm
python tools/assets/validate_assets.py
git diff -- crates/sim public/wasm/project_duri_sim.wasm public/assets/block1/manifest.json
git add crates/sim public/wasm/project_duri_sim.wasm public/assets/block1/manifest.json
git commit -m "Update simulation WASM"
```

`build:wasm` builds the release artifact for `wasm32-unknown-unknown`, runs `tools/assets/finalize_wasm.ts` with Bun, and checks the 300 KB gzip budget. On a developer machine, install Rust and the target first with `rustup target add wasm32-unknown-unknown`; the script never installs them locally. `wasm-opt` is used when available and the script falls back to the release artifact when it is missing. Then run the existing asset validator to regenerate `public/assets/block1/manifest.json` with the new WASM byte count. Confirm the generated binary and manifest are part of the PR before relying on its preview.

After the PR preview is ready, set its origin and inspect the responses for mutable assets. Copy a fingerprinted `/_nuxt/` asset URL from the actual preview HTML, since its generated name can differ from a local build:

```powershell
$preview = '<PR preview origin>'
$fingerprintedAssetPath = '<exact /_nuxt/...js or /_nuxt/...css path from the preview HTML>'
$paths = @(
  '/wasm/project_duri_sim.wasm',
  '/assets/block1/monkey.glb',
  '/manifest.webmanifest',
  '/'
)
foreach ($path in $paths) {
  curl.exe --fail --silent --show-error --head "$preview$path"
  if ($LASTEXITCODE -ne 0) { throw "Preview request failed: $path" }
}
curl.exe --fail --silent --show-error --head "$preview$fingerprintedAssetPath"
if ($LASTEXITCODE -ne 0) { throw "Preview request failed: $fingerprintedAssetPath" }

$campsiteManifest = Join-Path $env:TEMP 'project-duri-campsite-manifest.json'
curl.exe --fail --silent --show-error "$preview/assets/district/campsite/spatial-chunks.v1.json" --output $campsiteManifest
if ($LASTEXITCODE -ne 0) { throw 'Campsite manifest request failed.' }
$campsite = Get-Content -Raw $campsiteManifest | ConvertFrom-Json
if ($campsite.version -ne 1 -or $campsite.chunks.Count -eq 0) { throw 'Campsite manifest is invalid or has no chunks.' }
$chunkPath = $campsite.chunks[0].url
curl.exe --fail --silent --show-error --head "$preview$chunkPath"
if ($LASTEXITCODE -ne 0) { throw "Campsite chunk request failed: $chunkPath" }

$previewWasm = Join-Path $env:TEMP 'project-duri-preview.wasm'
curl.exe --fail --silent --show-error "$preview/wasm/project_duri_sim.wasm" --output $previewWasm
if ($LASTEXITCODE -ne 0) { throw 'Preview WASM download failed.' }
Get-FileHash -Algorithm SHA256 public/wasm/project_duri_sim.wasm, $previewWasm
```

Expect the WASM response to use `Content-Type: application/wasm` and `Cache-Control: no-cache`; the root, manifest, and `/assets/block1/*` should also be `no-cache`. The fingerprinted `/_nuxt/` file should have `public, max-age=31536000, immutable`. Matching SHA256 hashes confirm the preview serves the committed WASM bytes. A mismatch means the preview build produced a different binary than the committed one; rebuild and commit it with `bun run build:wasm` if that is unexpected. The campsite smoke check confirms the preview manifest is valid, lists chunks, and references a chunk that is available. Local Caddy checks above only describe local Caddy behavior; verify these headers and assets against the actual Vercel PR preview before treating them as live deployment evidence.
