import { readFileSync } from 'node:fs'
import { brotliDecompressSync, gunzipSync } from 'node:zlib'

type RoadProbe = readonly [x: number, z: number, radius: number, expected: boolean]

interface RoadProbeFailure {
  readonly x: number
  readonly z: number
  readonly radius: number
  readonly expected: boolean
  readonly actual: boolean
}

interface BundleReport {
  readonly samples: number
  readonly capsuleSamples: number
  readonly mismatchCount: number
  readonly mismatchCountByRadius: Readonly<Record<string, number>>
  readonly failures: readonly RoadProbeFailure[]
}

function requireArgument(value: string | undefined, name: string): string {
  if (!value) throw new Error(`Missing ${name}`)
  return value
}

function finiteNumber(value: unknown, field: string): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new Error(`Invalid ${field} in WASM probes`)
  }
  return value
}

function parseProbes(value: unknown): readonly RoadProbe[] {
  if (!Array.isArray(value)) throw new Error('WASM probes must be an array')
  return value.map((probe, index): RoadProbe => {
    if (!Array.isArray(probe) || probe.length !== 4 || typeof probe[3] !== 'boolean') {
      throw new Error(`Invalid WASM probe at index ${index}`)
    }
    return [
      finiteNumber(probe[0], `probe ${index} x`),
      finiteNumber(probe[1], `probe ${index} z`),
      finiteNumber(probe[2], `probe ${index} radius`),
      probe[3],
    ]
  })
}

function requireWasmFunction<Signature extends (...args: never[]) => unknown>(
  exports: WebAssembly.Exports,
  name: string,
): Signature {
  const value = exports[name]
  if (typeof value !== 'function') throw new Error(`WASM is missing ${name} export`)
  return value as Signature
}

const [wasmArgument, hashArgument, ...compressedPaths] = process.argv.slice(2)
const wasmPath = requireArgument(wasmArgument, 'WASM path')
const expectedHash = requireArgument(hashArgument, 'expected site hash')
if (!/^[0-9a-f]{64}$/.test(expectedHash)) throw new Error('Invalid expected site hash')
const wasm = readFileSync(wasmPath)
const { instance } = await WebAssembly.instantiate(new Uint8Array(wasm), {})
const exports = instance.exports
const memory = exports.memory
if (!(memory instanceof WebAssembly.Memory)) throw new Error('WASM is missing memory export')
const siteHashPointer = requireWasmFunction<() => number>(exports, 'site_hash_ptr')
requireWasmFunction<(value: number) => void>(exports, 'set_candidate_site')
const candidateSiteContains = requireWasmFunction<(x: number, z: number, radius: number) => number>(
  exports,
  'candidate_site_contains',
)

const actualHash = new TextDecoder().decode(new Uint8Array(memory.buffer, siteHashPointer(), 64))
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

const probes = parseProbes(JSON.parse(readFileSync(0, 'utf8')) as unknown)
const failures: RoadProbeFailure[] = []
let mismatchCount = 0
let capsuleSamples = 0
const mismatchCountByRadius: Record<string, number> = {}

for (const [x, z, radius, expected] of probes) {
  const actual = candidateSiteContains(x, z, radius) === 1
  if (radius > 0) capsuleSamples++
  if (actual === expected) continue
  mismatchCount++
  const radiusKey = radius.toString()
  mismatchCountByRadius[radiusKey] = (mismatchCountByRadius[radiusKey] ?? 0) + 1
  if (failures.length < 10) failures.push({ x, z, radius, expected, actual })
}

const report: BundleReport = { samples: probes.length, capsuleSamples, mismatchCount, mismatchCountByRadius, failures }
process.stdout.write(JSON.stringify(report))
