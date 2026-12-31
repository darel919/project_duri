import { readFileSync } from 'node:fs'
import { brotliDecompressSync, gunzipSync } from 'node:zlib'

const [wasmPath, expectedHash, ...compressedPaths] = process.argv.slice(2)
const wasm = readFileSync(wasmPath)
const { instance } = await WebAssembly.instantiate(wasm, {})
const { memory, site_hash_ptr, set_candidate_site, candidate_site_contains } = instance.exports

if (!(memory instanceof WebAssembly.Memory)
  || typeof site_hash_ptr !== 'function'
  || typeof set_candidate_site !== 'function'
  || typeof candidate_site_contains !== 'function') {
  throw new Error('WASM is missing candidate site exports')
}

const actualHash = new TextDecoder().decode(new Uint8Array(memory.buffer, site_hash_ptr(), 64))
if (actualHash !== expectedHash) {
  throw new Error(`WASM site hash mismatch: expected ${expectedHash}, got ${actualHash}`)
}

for (const path of compressedPaths) {
  const raw = readFileSync(path)
  if (!brotliDecompressSync(readFileSync(`${path}.br`)).equals(raw)
    || !gunzipSync(readFileSync(`${path}.gz`)).equals(raw)) {
    throw new Error(`Decoded bytes differ from ${path}`)
  }
}

const probes = JSON.parse(readFileSync(0, 'utf8'))
const failures = []
let mismatchCount = 0
let capsuleSamples = 0

for (const [x, z, radius, expected] of probes) {
  const actual = candidate_site_contains(x, z, radius) === 1
  if (radius > 0) capsuleSamples++
  if (actual === expected) continue
  mismatchCount++
  if (failures.length < 10) failures.push({ x, z, radius, expected, actual })
}

process.stdout.write(JSON.stringify({ samples: probes.length, capsuleSamples, mismatchCount, failures }))
