import type { GraphicsMode } from './renderer'

type FoliageLodRange = {
  batch: FoliageLodBatch
  start: number
  count: number
}

type FoliageLodBatch = {
  id: string
  tier: 'high' | 'billboard'
  mesh: any
  indexAttribute: any
  sourceIndices: Uint16Array | Uint32Array
  outputIndices: Uint16Array | Uint32Array
  selectedRanges: FoliageLodRange[]
}

type FoliageLodInstance = {
  x: number
  z: number
  high: FoliageLodRange[]
  billboard: FoliageLodRange[]
}

const UPDATE_INTERVAL_S = 0.2
const DEFAULT_AUTO_DISTANCE = 35
const DEFAULT_LOW_DISTANCE = 22

function readPositiveNumber(value: unknown, fallback: number): number {
  const number = Number(value)
  return Number.isFinite(number) && number > 0 ? number : fallback
}

function createBatch(trees: any, definition: any, dynamicUsage: number): FoliageLodBatch | null {
  const name = String(definition.node ?? '')
  const mesh = name.length > 0 ? trees.getObjectByName?.(name) : null
  const indexAttribute = mesh?.geometry?.getIndex?.()
  const originalIndices = indexAttribute?.array
  if (!(originalIndices instanceof Uint16Array) && !(originalIndices instanceof Uint32Array)) return null
  const sourceIndices = originalIndices.slice() as Uint16Array | Uint32Array
  const outputIndices = sourceIndices.slice() as Uint16Array | Uint32Array
  indexAttribute.array = outputIndices
  indexAttribute.setUsage(dynamicUsage)
  indexAttribute.needsUpdate = true
  const batch: FoliageLodBatch = {
    id: String(definition.id ?? ''),
    tier: definition.tier,
    mesh,
    indexAttribute,
    sourceIndices,
    outputIndices,
    selectedRanges: [],
  }
  if (batch.id.length === 0) return null
  if (batch.tier === 'billboard') {
    mesh.geometry.setDrawRange(0, 0)
    mesh.visible = false
  }
  return batch
}

function collectBatches(trees: any, definitions: any[], dynamicUsage: number): Map<string, FoliageLodBatch> {
  const batches = new Map<string, FoliageLodBatch>()
  for (const definition of definitions) {
    if (definition?.tier !== 'high' && definition?.tier !== 'billboard') continue
    const batch = createBatch(trees, definition, dynamicUsage)
    if (batch) batches.set(batch.id, batch)
  }
  return batches
}

function createInstance(item: any, batches: Map<string, FoliageLodBatch>): FoliageLodInstance | null {
  const x = Number(item.position[0])
  const z = Number(item.position[1])
  if (!Number.isFinite(x) || !Number.isFinite(z)) return null
  const instance: FoliageLodInstance = { x, z, high: [], billboard: [] }
  for (const [id, batch] of batches) {
    const value = item.ranges[id]
    if (!Array.isArray(value) || value.length !== 2) continue
    const start = Math.floor(Number(value[0]))
    const count = Math.floor(Number(value[1]))
    if (!Number.isFinite(start) || !Number.isFinite(count) || start < 0 || count < 0) continue
    if (start + count > batch.sourceIndices.length || count === 0) continue
    const range: FoliageLodRange = { batch, start, count }
    if (batch.tier === 'high') instance.high.push(range)
    else instance.billboard.push(range)
  }
  return instance.high.length > 0 && instance.billboard.length > 0 ? instance : null
}

function collectInstances(items: any[], batches: Map<string, FoliageLodBatch>): FoliageLodInstance[] {
  const instances: FoliageLodInstance[] = []
  for (const item of items) {
    if (!Array.isArray(item?.position) || item.position.length !== 2 || !item.ranges) continue
    const instance = createInstance(item, batches)
    if (instance) instances.push(instance)
  }
  return instances
}

export class FoliageLod {
  private batches: FoliageLodBatch[] = []
  private instances: FoliageLodInstance[] = []
  private near: Int8Array = new Int8Array(0)
  private elapsed = 0
  private mode: GraphicsMode | null = null
  private autoDistance = DEFAULT_AUTO_DISTANCE
  private lowDistance = DEFAULT_LOW_DISTANCE

  constructor(world: any, dynamicUsage: number) {
    const trees = world?.getObjectByName?.('trees')
    const data = trees?.userData?.foliageLod
    if (!trees || !Array.isArray(data?.batches) || !Array.isArray(data?.instances)) return
    this.autoDistance = readPositiveNumber(data.autoDistance, DEFAULT_AUTO_DISTANCE)
    this.lowDistance = readPositiveNumber(data.lowDistance, DEFAULT_LOW_DISTANCE)
    const batches = collectBatches(trees, data.batches, dynamicUsage)
    this.batches = Array.from(batches.values())
    this.instances = collectInstances(data.instances, batches)
    this.near = new Int8Array(this.instances.length).fill(-1)
  }

  update(dt: number, camera: any, mode: GraphicsMode): void {
    this.elapsed += dt
    if (mode === this.mode && this.elapsed < UPDATE_INTERVAL_S) return
    this.elapsed = 0
    this.mode = mode
    if (!camera || this.instances.length === 0 || this.batches.length === 0) return
    const distance = mode === 'low' ? this.lowDistance : this.autoDistance
    if (!this.updateNearFlags(camera.position.x as number, camera.position.z as number, distance * distance)) return
    this.applySelection()
  }

  private updateNearFlags(x: number, z: number, distanceSquared: number): boolean {
    let changed = false
    for (let index = 0; index < this.instances.length; index += 1) {
      const instance = this.instances[index] as FoliageLodInstance
      const dx = instance.x - x
      const dz = instance.z - z
      const near = dx * dx + dz * dz <= distanceSquared ? 1 : 0
      if (this.near[index] === near) continue
      this.near[index] = near
      changed = true
    }
    return changed
  }

  private applySelection(): void {
    for (const batch of this.batches) batch.selectedRanges.length = 0
    for (let index = 0; index < this.instances.length; index += 1) {
      const instance = this.instances[index] as FoliageLodInstance
      const ranges = this.near[index] === 1 ? instance.high : instance.billboard
      for (const range of ranges) range.batch.selectedRanges.push(range)
    }
    for (const batch of this.batches) {
      let outputOffset = 0
      for (const range of batch.selectedRanges) {
        for (let index = 0; index < range.count; index += 1) {
          batch.outputIndices[outputOffset + index] = batch.sourceIndices[range.start + index] as number
        }
        outputOffset += range.count
      }
      const indexAttribute = batch.indexAttribute
      indexAttribute.clearUpdateRanges()
      if (outputOffset > 0) {
        indexAttribute.addUpdateRange(0, outputOffset)
        indexAttribute.needsUpdate = true
      }
      batch.mesh.geometry.setDrawRange(0, outputOffset)
      batch.mesh.visible = outputOffset > 0
    }
  }
}
