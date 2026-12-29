export type SaveState = {
  schemaVersion: 1
  coinsBanked: number
  coinsTotalBanked: number
  upgradesMask: number
  bountiesCleared: number
  bossDefeated: boolean
  graphicsMode: 'auto' | 'low'
  audioEnabled: boolean
}

const storageKey = 'project_duri.save.v1'
const maxU32 = 0xffff_ffff

function createDefaultSave(): SaveState {
  return {
    schemaVersion: 1,
    coinsBanked: 0,
    coinsTotalBanked: 0,
    upgradesMask: 0,
    bountiesCleared: 0,
    bossDefeated: false,
    graphicsMode: 'auto',
    audioEnabled: true,
  }
}

function copySave(save: SaveState): SaveState {
  return { ...save }
}

function clampU32(value: unknown): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 0
  return Math.min(maxU32, Math.max(0, Math.floor(value)))
}

function normalizeSave(value: unknown): SaveState | null {
  if (typeof value !== 'object' || value === null || !('schemaVersion' in value)) return null
  const candidate = value as Record<string, unknown>
  if (candidate.schemaVersion !== 1) return null
  return {
    schemaVersion: 1,
    coinsBanked: clampU32(candidate.coinsBanked),
    coinsTotalBanked: clampU32(candidate.coinsTotalBanked),
    upgradesMask: clampU32(candidate.upgradesMask),
    bountiesCleared: Math.min(3, clampU32(candidate.bountiesCleared)),
    bossDefeated: typeof candidate.bossDefeated === 'boolean' ? candidate.bossDefeated : false,
    graphicsMode: candidate.graphicsMode === 'low' ? 'low' : 'auto',
    audioEnabled: typeof candidate.audioEnabled === 'boolean' ? candidate.audioEnabled : true,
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
    memorySave = normalizeSave(JSON.parse(stored)) ?? createDefaultSave()
  } catch {
    memorySave = createDefaultSave()
  }
  return copySave(memorySave)
}

export function writeSave(save: SaveState): void {
  if (!import.meta.client) return
  memorySave = normalizeSave(save) ?? createDefaultSave()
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
