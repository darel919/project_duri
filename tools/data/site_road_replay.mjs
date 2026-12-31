import { readFileSync } from 'node:fs'

const [wasmPath, mode] = process.argv.slice(2)
const fixture = JSON.parse(readFileSync(0, 'utf8'))
const { instance } = await WebAssembly.instantiate(readFileSync(wasmPath), {})
const sim = instance.exports
const seed = 0

function playerPosition() {
  const transform = new Float32Array(sim.memory.buffer, sim.sim_transforms_ptr(), 8)
  return [transform[0], transform[2]]
}

sim.sim_init(seed)
if (mode === 'candidate') sim.set_candidate_site(1)

const packedCursor = (fixture.segment_index << 8) | fixture.fraction
sim.sim_apply_save(0, 0, packedCursor << 6, 0, 0)
const start = playerPosition()
const input = new DataView(sim.memory.buffer, sim.sim_input_ptr(), 24)
const [dx, dz] = fixture.direction
const heading = Math.atan2(-dx, -dz)
const cameraYaw = -1.1443
input.setFloat32(0, Math.sin(cameraYaw - heading), true)
input.setFloat32(4, Math.cos(cameraYaw - heading), true)
for (let step = 0; step < fixture.steps; step++) sim.sim_step(1 / 60)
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
