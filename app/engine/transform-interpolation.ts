import type { SimBridge } from './bridge'

export type TransformSource = Pick<SimBridge, 'transforms' | 'previousTransforms' | 'renderAlpha'>

export interface TransformInterpolator {
  sample(source: TransformSource): Float32Array
}

const slotFloats = 8
const slotCount = 33
const transformFloats = slotFloats * slotCount
const playerSlot = 0
const cameraSlot = 1
const bossSlot = 2
const firstMonkeySlot = 3
const lastMonkeySlot = 14
const positionFloats = 3
const yawIndex = 3
const visibleIndex = 4
const cameraShakeIndex = 7
const teleportDistanceM = 1.5
const fullTurn = Math.PI * 2

export function createTransformInterpolator(): TransformInterpolator {
  const output = new Float32Array(transformFloats)
  return {
    sample(source) {
      const previous = source.previousTransforms
      const current = source.transforms
      const alpha = source.renderAlpha()
      output.set(current)
      blendActor(previous, current, output, playerSlot, alpha, false)
      blendCamera(previous, current, output, alpha)
      blendActor(previous, current, output, bossSlot, alpha, true)
      for (let slot = firstMonkeySlot; slot <= lastMonkeySlot; slot += 1) {
        blendActor(previous, current, output, slot, alpha, true)
      }
      return output
    },
  }
}

function blendActor(
  previous: Float32Array,
  current: Float32Array,
  output: Float32Array,
  slot: number,
  alpha: number,
  gatedByVisibility: boolean,
): void {
  const base = slot * slotFloats
  if (gatedByVisibility && !(isVisible(previous, base) && isVisible(current, base))) return
  if (jumped(previous, current, base)) return
  for (let axis = 0; axis < positionFloats; axis += 1) {
    blendLinear(previous, current, output, base + axis, alpha)
  }
  blendAngle(previous, current, output, base + yawIndex, alpha)
}

function blendCamera(previous: Float32Array, current: Float32Array, output: Float32Array, alpha: number): void {
  const base = cameraSlot * slotFloats
  if (jumped(previous, current, base)) return
  for (let index = 0; index < cameraShakeIndex; index += 1) {
    blendLinear(previous, current, output, base + index, alpha)
  }
}

function blendLinear(previous: Float32Array, current: Float32Array, output: Float32Array, index: number, alpha: number): void {
  const before = previous[index] ?? 0
  output[index] = before + ((current[index] ?? 0) - before) * alpha
}

function blendAngle(previous: Float32Array, current: Float32Array, output: Float32Array, index: number, alpha: number): void {
  const before = previous[index] ?? 0
  const delta = (current[index] ?? 0) - before
  output[index] = before + (delta - fullTurn * Math.round(delta / fullTurn)) * alpha
}

function isVisible(values: Float32Array, base: number): boolean {
  return (values[base + visibleIndex] ?? 0) > 0.5
}

function jumped(previous: Float32Array, current: Float32Array, base: number): boolean {
  const dx = (current[base] ?? 0) - (previous[base] ?? 0)
  const dy = (current[base + 1] ?? 0) - (previous[base + 1] ?? 0)
  const dz = (current[base + 2] ?? 0) - (previous[base + 2] ?? 0)
  return Math.hypot(dx, dy, dz) > teleportDistanceM
}
