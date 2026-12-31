import { readFileSync } from 'node:fs'

interface ReplayFixture {
  readonly segment_index: number
  readonly fraction: number
  readonly steps: number
  readonly distance_m: number
  readonly position: readonly [number, number]
  readonly direction: readonly [number, number]
}

function requireWasmFunction<Signature extends (...args: never[]) => unknown>(
  exports: WebAssembly.Exports,
  name: string,
): Signature {
  const value = exports[name]
  if (typeof value !== 'function') throw new Error(`WASM is missing ${name} export`)
  return value as Signature
}

function finiteNumber(value: unknown, field: string): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new Error(`Invalid ${field} in replay fixture`)
  }
  return value
}

function integer(value: unknown, field: string, maximum: number): number {
  const parsed = finiteNumber(value, field)
  if (!Number.isSafeInteger(parsed) || parsed < 0 || parsed > maximum) {
    throw new Error(`Invalid ${field} in replay fixture`)
  }
  return parsed
}

function vector2(value: unknown, field: string): readonly [number, number] {
  if (!Array.isArray(value) || value.length !== 2) {
    throw new Error(`Invalid ${field} in replay fixture`)
  }
  return [finiteNumber(value[0], `${field}[0]`), finiteNumber(value[1], `${field}[1]`)]
}

function parseFixture(value: unknown): ReplayFixture {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new Error('Invalid replay fixture')
  }
  const record = value as Record<string, unknown>
  const distance = finiteNumber(record.distance_m, 'distance_m')
  if (distance < 0) throw new Error('Invalid distance_m in replay fixture')
  return {
    segment_index: integer(record.segment_index, 'segment_index', 0x7fffff),
    fraction: integer(record.fraction, 'fraction', 255),
    steps: integer(record.steps, 'steps', 1000000),
    distance_m: distance,
    position: vector2(record.position, 'position'),
    direction: vector2(record.direction, 'direction'),
  }
}

function requiredArgument(value: string | undefined, name: string): string {
  if (!value) throw new Error(`Missing ${name}`)
  return value
}

const [wasmArgument, modeArgument] = process.argv.slice(2)
const wasmPath = requiredArgument(wasmArgument, 'WASM path')
if (modeArgument !== 'candidate' && modeArgument !== 'legacy') {
  throw new Error('Mode must be candidate or legacy')
}
const mode = modeArgument
const fixture = parseFixture(JSON.parse(readFileSync(0, 'utf8')) as unknown)
const { instance } = await WebAssembly.instantiate(new Uint8Array(readFileSync(wasmPath)), {})
const sim = instance.exports
if (!(sim.memory instanceof WebAssembly.Memory)) throw new Error('WASM is missing memory export')
const memory = sim.memory as WebAssembly.Memory
const simTransformsPointer = requireWasmFunction<() => number>(sim, 'sim_transforms_ptr')
const simInputPointer = requireWasmFunction<() => number>(sim, 'sim_input_ptr')
const simInit = requireWasmFunction<(seed: number) => void>(sim, 'sim_init')
const simApplySave = requireWasmFunction<(a: number, b: number, c: number, d: number, e: number) => void>(
  sim,
  'sim_apply_save',
)
const simStep = requireWasmFunction<(dt: number) => void>(sim, 'sim_step')
const setCandidateSite = mode === 'candidate'
  ? requireWasmFunction<(value: number) => void>(sim, 'set_candidate_site')
  : null
const seed = 0

function playerPosition(): readonly [number, number] {
  const transform = new Float32Array(memory.buffer, simTransformsPointer(), 8)
  return [transform[0], transform[2]]
}

simInit(seed)
setCandidateSite?.(1)

const packedCursor = (fixture.segment_index << 8) | fixture.fraction
simApplySave(0, 0, packedCursor << 6, 0, 0)
const start = playerPosition()
const input = new DataView(memory.buffer, simInputPointer(), 24)
const [dx, dz] = fixture.direction
const heading = Math.atan2(-dx, -dz)
const cameraYaw = -1.1443
input.setFloat32(0, Math.sin(cameraYaw - heading), true)
input.setFloat32(4, Math.cos(cameraYaw - heading), true)
for (let step = 0; step < fixture.steps; step++) simStep(1 / 60)
const end = playerPosition()
const lateral = (end[0] - start[0]) * dx + (end[1] - start[1]) * dz

process.stdout.write(JSON.stringify({
  mode,
  seed,
  segmentIndex: fixture.segment_index,
  fraction: fixture.fraction,
  steps: fixture.steps,
  start,
  end,
  startErrorMeters: Math.hypot(start[0] - fixture.position[0], start[1] - fixture.position[1]),
  movedMeters: lateral,
  targetMeters: fixture.distance_m,
}))
