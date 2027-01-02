export type RouteCursor = {
  segmentIndex: number
  fraction: number
}

export type SaveState = {
  schemaVersion: 1
  coinsBanked: number
  coinsTotalBanked: number
  upgradesMask: number
  bountiesCleared: number
  bossDefeated: boolean
  graphicsMode: 'auto' | 'low'
  audioEnabled: boolean
  routeCursor: RouteCursor
}

const storageKey = 'project_duri.save.v1'
const maxU32 = 0xffff_ffff
export const ROUTE_SEGMENT_COUNT = 181
const maxRouteFraction = 0xff

export function createDefaultSave(): SaveState {
  return {
    schemaVersion: 1,
    coinsBanked: 0,
    coinsTotalBanked: 0,
    upgradesMask: 0,
    bountiesCleared: 0,
    bossDefeated: false,
    graphicsMode: 'auto',
    audioEnabled: true,
    routeCursor: { segmentIndex: 0, fraction: 0 },
  }
}

function copySave(save: SaveState): SaveState {
  return { ...save, routeCursor: { ...save.routeCursor } }
}

function clampU32(value: unknown): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 0
  return Math.min(maxU32, Math.max(0, Math.floor(value)))
}

function normalizeRouteCursor(value: unknown): RouteCursor {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    return { segmentIndex: 0, fraction: 0 }
  }
  const candidate = value as Record<string, unknown>
  const segmentIndex = candidate.segmentIndex
  const fraction = candidate.fraction
  if (
    typeof segmentIndex !== 'number'
    || !Number.isInteger(segmentIndex)
    || segmentIndex < 0
    || segmentIndex > ROUTE_SEGMENT_COUNT
    || typeof fraction !== 'number'
    || !Number.isInteger(fraction)
    || fraction < 0
    || fraction > maxRouteFraction
    || (segmentIndex === ROUTE_SEGMENT_COUNT && fraction !== 0)
  ) {
    return { segmentIndex: 0, fraction: 0 }
  }
  return { segmentIndex, fraction }
}

export function parseSaveState(value: unknown): SaveState | null {
  if (typeof value !== 'object' || value === null || !('schemaVersion' in value)) return null
  const candidate = value as Record<string, unknown>
  if (candidate.schemaVersion !== 1) return null
  return {
    schemaVersion: 1,
    coinsBanked: clampU32(candidate.coinsBanked),
    coinsTotalBanked: clampU32(candidate.coinsTotalBanked),
    upgradesMask: clampU32(candidate.upgradesMask) & 0x3f,
    bountiesCleared: Math.min(3, clampU32(candidate.bountiesCleared)),
    bossDefeated: typeof candidate.bossDefeated === 'boolean' ? candidate.bossDefeated : false,
    graphicsMode: candidate.graphicsMode === 'low' ? 'low' : 'auto',
    audioEnabled: typeof candidate.audioEnabled === 'boolean' ? candidate.audioEnabled : true,
    routeCursor: normalizeRouteCursor(candidate.routeCursor),
  }
}

let memorySave = createDefaultSave()
let storageOutOfSync = false

export function loadSave(): SaveState {
  if (!import.meta.client) return createDefaultSave()
  if (storageOutOfSync) return copySave(memorySave)
  let stored: string | null
  try {
    stored = localStorage.getItem(storageKey)
  } catch {
    return copySave(memorySave)
  }
  if (stored === null) {
    memorySave = createDefaultSave()
    return copySave(memorySave)
  }
  try {
    memorySave = parseSaveState(JSON.parse(stored)) ?? createDefaultSave()
  } catch {
    memorySave = createDefaultSave()
  }
  return copySave(memorySave)
}

export function writeSave(save: SaveState): void {
  if (!import.meta.client) return
  memorySave = parseSaveState(save) ?? createDefaultSave()
  try {
    localStorage.setItem(storageKey, JSON.stringify(memorySave))
    storageOutOfSync = false
  } catch {
    storageOutOfSync = true
  }
}

export function resetSaveStorage(): void {
  if (!import.meta.client) return
  memorySave = createDefaultSave()
  try {
    localStorage.removeItem(storageKey)
    storageOutOfSync = false
  } catch {
    storageOutOfSync = true
  }
}

const saveWriteDelayMs = 1000

export type SaveWriter = {
  schedule(): void
  flush(): void
  cancel(): void
}

export function createSaveWriter(readSnapshot: () => SaveState | null): SaveWriter {
  let timer: ReturnType<typeof setTimeout> | null = null
  let dirty = false

  function clearTimer(): void {
    if (timer !== null) clearTimeout(timer)
    timer = null
  }

  function flush(): void {
    clearTimer()
    if (!dirty) return
    dirty = false
    const snapshot = readSnapshot()
    if (snapshot) writeSave(snapshot)
  }

  return {
    schedule(): void {
      dirty = true
      if (timer === null) timer = setTimeout(flush, saveWriteDelayMs)
    },
    flush,
    cancel(): void {
      clearTimer()
      dirty = false
    },
  }
}
