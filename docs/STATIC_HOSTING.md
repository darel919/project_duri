# Static hosting

The generated site in `.output/public` is served by the Caddy configuration in `deploy/Caddyfile`. Caddy can use the same config behind a Dokploy managed proxy by exposing port `8080` to that proxy.

## Build and precompress

Generate the static output, then create Brotli and gzip sidecars for WASM, JavaScript, CSS, and GLB files:

```powershell
bun run generate
node tools/assets/compress_static.mjs .output/public
```

Caddy negotiates `br` and `gzip` from those sidecars and sets `Content-Encoding` and `Vary: Accept-Encoding`. Keep the uncompressed files beside their `.br` and `.gz` sidecars.

## Cache and response headers

The Caddy config returns `Content-Type: application/wasm` for every `.wasm` URL. Responses default to `Cache-Control: no-cache`, which requires revalidation for mutable paths such as `/wasm/project_duri_sim.wasm`, `/assets/block1/*`, `/manifest.webmanifest`, and `/`.

Only fingerprinted filenames receive a one year immutable cache policy. The matcher recognizes a token of at least eight URL safe characters after a dot or hyphen, plus Nuxt's hash-only filenames directly under `/_nuxt/`. Nuxt build metadata such as `/_nuxt/builds/latest.json` remains revalidatable.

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

$manifestUri = [Uri]::new($origin, '/manifest.webmanifest')
curl.exe --head --silent --show-error $manifestUri.AbsoluteUri
$mutableAssetUri = [Uri]::new($origin, '/assets/block1/monkey.glb')
curl.exe --head --silent --show-error $mutableAssetUri.AbsoluteUri

$mutableHeaders = curl.exe --head --silent --show-error $wasmUri.AbsoluteUri
$mutableHeaders | Select-String 'Content-Type|Cache-Control|Content-Encoding|Cross-Origin-Opener-Policy|Cross-Origin-Embedder-Policy'
```

Expect the WASM response to have `Content-Type: application/wasm` and `Cache-Control: no-cache`; the fingerprinted Nuxt URL should have `public, max-age=31536000, immutable`. Brotli and gzip requests should return the matching `Content-Encoding`. Neither response should include COOP or COEP. Stop the local server with `Ctrl+C` when finished.
