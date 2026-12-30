import { ROUTE_SEGMENT_COUNT, type RouteCursor, type SaveState } from './save'

const inputBytes = 24
const hudBytes = 36
const metaBytes = 24
const transformFloats = 33 * 8
const pickupFloats = 32 * 4
const sfxEvents = 8
const sfxEventBytes = 16

type SimExports = {
  memory: WebAssembly.Memory
  sim_init(seed: number): void
  sim_step(dt: number): number
  sim_buy_upgrade(bit: number): number
  sim_apply_save(banked: number, totalBanked: number, upgradesMask: number, bounties: number, bossDefeated: number): void
  sim_get_coins_total_banked(): number
  sim_get_route_cursor?(): number
  sim_reset_save(): void
  sim_input_ptr(): number
  sim_hud_ptr(): number
  sim_meta_ptr(): number
  sim_transforms_ptr(): number
  sim_pickups_ptr(): number
  sim_sfx_ptr(): number
  sim_sfx_write_idx(): number
}

type Views = {
  buffer: ArrayBuffer
  input: DataView
  hud: DataView
  meta: DataView
  transforms: Float32Array
  pickups: Float32Array
  sfx: DataView
}

export type SfxEvent = { id: number; x: number; y: number; z: number }
export type SimBridge = {
  readonly input: DataView
  readonly hud: DataView
  readonly meta: DataView
  readonly transforms: Float32Array
  readonly pickups: Float32Array
  readonly sfx: DataView
  ensureViews(): void
  step(dt: number): number
  buyUpgrade(bit: number): number
  applySave(save: SaveState): void
  getTotalBanked(): number
  getRouteCursor(): RouteCursor | null
  resetSave(): void
  drainSfx(cb: (event: SfxEvent) => void): void
}

function buildViews(exports: SimExports): Views {
  const buffer = exports.memory.buffer
  return {
    buffer,
    input: new DataView(buffer, exports.sim_input_ptr(), inputBytes),
    hud: new DataView(buffer, exports.sim_hud_ptr(), hudBytes),
    meta: new DataView(buffer, exports.sim_meta_ptr(), metaBytes),
    transforms: new Float32Array(buffer, exports.sim_transforms_ptr(), transformFloats),
    pickups: new Float32Array(buffer, exports.sim_pickups_ptr(), pickupFloats),
    sfx: new DataView(buffer, exports.sim_sfx_ptr(), sfxEvents * sfxEventBytes),
  }
}

function decodeRouteCursor(packed: number): RouteCursor | null {
  if (!Number.isInteger(packed) || packed < 0 || packed > 0xffff) return null
  const segmentIndex = packed >>> 8
  const fraction = packed & 0xff
  if (segmentIndex > ROUTE_SEGMENT_COUNT || (segmentIndex === ROUTE_SEGMENT_COUNT && fraction !== 0)) return null
  return { segmentIndex, fraction }
}

export async function initSim(wasmUrl = '/wasm/project_duri_sim.wasm'): Promise<SimBridge> {
  const response = await fetch(wasmUrl)
  if (!response.ok) throw new Error(`Simulation WASM request failed (${response.status})`)
  const mime = response.headers.get('content-type')?.split(';')[0]?.trim()
  const { instance } = mime === 'application/wasm'
    ? await WebAssembly.instantiateStreaming(response, {})
    : await WebAssembly.instantiate(await response.arrayBuffer(), {})
  const exports = instance.exports as unknown as SimExports
  exports.sim_init(0)
  let views = buildViews(exports)
  let sfxReadCursor = exports.sim_sfx_write_idx() >>> 0
  const ensureViews = () => {
    if (views.buffer !== exports.memory.buffer || views.buffer.byteLength === 0) {
      views = buildViews(exports)
    }
  }
  return {
    get input() {
      ensureViews()
      return views.input
    },
    get hud() {
      ensureViews()
      return views.hud
    },
    get meta() {
      ensureViews()
      return views.meta
    },
    get transforms() {
      ensureViews()
      return views.transforms
    },
    get pickups() {
      ensureViews()
      return views.pickups
    },
    get sfx() {
      ensureViews()
      return views.sfx
    },
    ensureViews,
    step(dt) {
      ensureViews()
      const result = exports.sim_step(dt) >>> 0
      ensureViews()
      return result
    },
    buyUpgrade(bit) {
      if (!Number.isInteger(bit) || bit < 0 || bit > 5) return 0
      const bought = exports.sim_buy_upgrade(bit) & 0xff
      ensureViews()
      return bought
    },
    applySave(save) {
      const routeCursor = save.routeCursor
      const packedCursor = (routeCursor.segmentIndex << 8) | routeCursor.fraction
      const packedUpgrades = ((packedCursor << 6) | (save.upgradesMask & 63)) >>> 0
      exports.sim_apply_save(save.coinsBanked >>> 0, save.coinsTotalBanked >>> 0, packedUpgrades, save.bountiesCleared & 0xff, save.bossDefeated ? 1 : 0)
      ensureViews()
    },
    getTotalBanked() {
      return exports.sim_get_coins_total_banked() >>> 0
    },
    getRouteCursor() {
      return exports.sim_get_route_cursor ? decodeRouteCursor(exports.sim_get_route_cursor() >>> 0) : null
    },
    resetSave() {
      exports.sim_reset_save()
      sfxReadCursor = exports.sim_sfx_write_idx() >>> 0
      ensureViews()
    },
    drainSfx(cb) {
      ensureViews()
      const writeCursor = exports.sim_sfx_write_idx() >>> 0
      let pending = (writeCursor - sfxReadCursor) >>> 0
      if (pending > sfxEvents) {
        sfxReadCursor = (writeCursor - sfxEvents) >>> 0
        pending = sfxEvents
      }
      for (let index = 0; index < pending; index += 1) {
        const offset = (sfxReadCursor & (sfxEvents - 1)) * sfxEventBytes
        const event = {
          id: views.sfx.getUint32(offset, true),
          x: views.sfx.getFloat32(offset + 4, true),
          y: views.sfx.getFloat32(offset + 8, true),
          z: views.sfx.getFloat32(offset + 12, true),
        }
        sfxReadCursor = (sfxReadCursor + 1) >>> 0
        cb(event)
      }
    },
  }
}
