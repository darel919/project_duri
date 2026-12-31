export const CANDIDATE_SITE_ROOT = '/assets/site-candidate'
export const CANDIDATE_LEGACY_WORLD_URL = `${CANDIDATE_SITE_ROOT}/legacy-block1.glb`
export const RELEASE_SITE_WASM_URL = '/wasm/project_duri_sim.wasm'
export const RELEASE_SITE_WORLD_URL = '/assets/block1/block1.glb'
export const RELEASE_SITE_CHUNKS_URL = '/assets/district/campsite/spatial-chunks.v1.json'

export interface CandidateSiteManifest {
  readonly siteHash: string
  readonly wasmUrl: string
  readonly worldUrl: string
  readonly chunkManifestUrl: string
  readonly ledgerUrl: string
}

export type SiteLedgerState = 'imported' | 'clipped' | 'excluded' | 'visible' | 'unknown'

export interface SiteLedgerEntry {
  readonly id: string
  readonly source: string
  readonly sourceRange: string
  readonly owner: string
  readonly state: SiteLedgerState
  readonly reason: string
  readonly elevation: string
  readonly width: string
  readonly widthSource: string
  readonly unknowns: readonly string[]
  readonly clipBounds: string
}

export interface SiteLedgerReport {
  readonly entries: readonly SiteLedgerEntry[]
  readonly counts: Readonly<Record<SiteLedgerState, number>>
  readonly elevationStatus: string
  readonly sourceCount: number
  readonly omissionCount: number
  readonly widthMismatchCount: number
}

const SITE_HASH_PATTERN = /^[0-9a-f]{64}$/
const LEDGER_STATES: readonly SiteLedgerState[] = ['imported', 'clipped', 'excluded', 'visible']

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function asText(value: unknown): string | null {
  if (typeof value === 'string' && value.trim().length > 0) return value.trim()
  if (typeof value === 'number' && Number.isFinite(value)) return String(value)
  return null
}

function displayValue(value: unknown): string | null {
  const text = asText(value)
  if (text) return text
  if (typeof value !== 'object' || value === null) return null
  try {
    const result = JSON.stringify(value)
    return typeof result === 'string' ? result : null
  } catch {
    return null
  }
}

function candidateAssetUrl(value: unknown, field: string, extension: string): string {
  const path = asText(value)
  if (!path) throw new Error(`Invalid ${field} in candidate site manifest`)
  const normalized = path.startsWith('/') ? path : `${CANDIDATE_SITE_ROOT}/${path}`
  if (
    !normalized.startsWith(`${CANDIDATE_SITE_ROOT}/`) ||
    normalized.includes('..') ||
    normalized.includes('?') ||
    normalized.includes('#') ||
    !normalized.endsWith(extension)
  ) {
    throw new Error(`Invalid ${field} in candidate site manifest`)
  }
  return normalized
}

function requiredHash(value: unknown, source: string): string {
  if (typeof value !== 'string' || !SITE_HASH_PATTERN.test(value)) {
    throw new Error(`Invalid site_hash in ${source}`)
  }
  return value
}

async function readJson(url: string, label: string, maxChars: number): Promise<unknown> {
  const response = await fetch(url)
  if (!response.ok) throw new Error(`${label} request failed (${response.status})`)
  const text = await response.text()
  if (text.length > maxChars) throw new Error(`${label} exceeds its size budget`)
  try {
    return JSON.parse(text) as unknown
  } catch {
    throw new Error(`${label} is not valid JSON`)
  }
}

export async function loadCandidateSiteManifest(): Promise<CandidateSiteManifest> {
  const manifestUrl = `${CANDIDATE_SITE_ROOT}/spatial-chunks.v1.json`
  const value = await readJson(manifestUrl, 'Candidate site manifest', 65_536)
  if (!isRecord(value)) throw new Error('Candidate site manifest is not an object')
  const siteHash = requiredHash(value.site_hash, manifestUrl)
  const worlds = value.world
  if (!Array.isArray(worlds)) throw new Error('Candidate site manifest is missing its world record')
  const baseWorld = worlds.find((entry) => isRecord(entry) && entry.id === 'block1')
  if (!isRecord(baseWorld)) throw new Error('Candidate site manifest is missing the Block 1 world')
  const worldUrl = candidateAssetUrl(baseWorld.url ?? baseWorld.file, 'world URL', '.glb')
  const ledgerUrl = candidateAssetUrl(value.ledger_url ?? 'ledger.json', 'ledger URL', '.json')
  return {
    siteHash,
    wasmUrl: `${CANDIDATE_SITE_ROOT}/project_duri_sim.wasm`,
    worldUrl,
    chunkManifestUrl: `${CANDIDATE_SITE_ROOT}/spatial-chunks.v1.json`,
    ledgerUrl,
  }
}

function ledgerState(value: unknown, fallback: SiteLedgerState): SiteLedgerState {
  const text = asText(value)?.toLowerCase()
  if (text === 'imported' || text === 'clipped' || text === 'excluded' || text === 'visible') return text
  return fallback
}

function ledgerElevation(record: Record<string, unknown>): string {
  const elevation = record.elevation_m ?? record.elevation ?? record.y_m ?? record.y
  if (typeof elevation === 'number' && Number.isFinite(elevation)) return `${elevation.toFixed(2)} m`
  const status = asText(record.elevation_status ?? record.vertical_status)?.toLowerCase()
  return status === 'known' ? 'value unavailable' : 'unknown'
}

function ledgerEntry(value: unknown, index: number, fallbackState: SiteLedgerState): SiteLedgerEntry {
  if (typeof value === 'string') {
    return {
      id: value,
      source: 'unspecified',
      sourceRange: 'unknown',
      owner: 'unknown',
      state: fallbackState,
      reason: 'Reason not provided by candidate bundle.',
      elevation: 'unknown',
      width: 'unknown',
      widthSource: 'unknown',
      unknowns: [],
      clipBounds: 'unknown',
    }
  }
  if (!isRecord(value)) throw new Error(`Invalid candidate ledger entry at index ${index}`)
  const id = asText(value.id ?? value.feature_id ?? value.featureId) ?? `feature-${index + 1}`
  const rawSource = value.source_way ?? value.source_id ?? value.source ?? value.source_ids
  const source = Array.isArray(rawSource) ? rawSource.map(asText).filter(Boolean).join(', ') : asText(rawSource)
  const rawRange = value.source_range ?? value.sourceRange
  const sourceRange = Array.isArray(rawRange) ? rawRange.map(asText).filter(Boolean).join('–') : displayValue(rawRange)
  const rawReason = value.reason ?? value.reasons
  const reason = Array.isArray(rawReason) ? rawReason.map(asText).filter(Boolean).join('; ') : asText(rawReason)
  const rawUnknowns = value.unknowns
  const unknowns = Array.isArray(rawUnknowns) ? rawUnknowns.map(asText).filter((entry): entry is string => entry !== null) : []
  const width = value.width_m
  return {
    id,
    source: source || 'unspecified',
    sourceRange: sourceRange ?? 'unknown',
    owner: Array.isArray(value.owner)
      ? value.owner.map(asText).filter((entry): entry is string => entry !== null).join(', ') || 'unknown'
      : asText(value.owner) ?? 'unknown',
    state: ledgerState(value.state ?? value.status ?? value.disposition, fallbackState),
    reason: reason ?? 'Reason not provided by candidate bundle.',
    elevation: ledgerElevation(value),
    width: typeof width === 'number' && Number.isFinite(width) ? `${width.toFixed(2)} m` : 'unknown',
    widthSource: asText(value.width_source) ?? 'unknown',
    unknowns,
    clipBounds: displayValue(value.clip_bounds) ?? 'unknown',
  }
}

function ledgerRecords(value: Record<string, unknown>): SiteLedgerEntry[] {
  const featureList = value.features ?? value.items
  if (Array.isArray(featureList)) {
    if (featureList.length === 0) throw new Error('Candidate ledger has no feature records')
    return featureList.map((entry, index) => ledgerEntry(entry, index, 'unknown'))
  }
  const entries: SiteLedgerEntry[] = []
  for (const state of LEDGER_STATES) {
    const rows = value[state]
    if (!Array.isArray(rows)) continue
    for (const row of rows) entries.push(ledgerEntry(row, entries.length, state))
  }
  if (entries.length === 0) throw new Error('Candidate ledger has no feature records')
  return entries
}

export async function loadCandidateSiteLedger(url: string, expectedSiteHash: string): Promise<SiteLedgerReport> {
  const value = await readJson(url, 'Candidate feature ledger', 2 * 1024 * 1024)
  if (!isRecord(value)) throw new Error('Candidate feature ledger is not an object')
  const siteHash = requiredHash(value.site_hash, url)
  if (siteHash !== expectedSiteHash) throw new Error('Candidate feature ledger site_hash does not match its bundle')
  const entries = ledgerRecords(value)
  const counts: Record<SiteLedgerState, number> = {
    imported: 0,
    clipped: 0,
    excluded: 0,
    visible: 0,
    unknown: 0,
  }
  for (const entry of entries) counts[entry.state] += 1
  const elevation = value.elevation
  const elevationStatus = isRecord(elevation)
    ? asText(elevation.status) ?? 'unknown'
    : asText(value.elevation_status) ?? 'unknown'
  const mismatches = value.width_mismatches
  const widthMismatchCount = Array.isArray(mismatches) ? mismatches.length : 0
  const omissions = value.omissions
  const omissionCount = Array.isArray(omissions) ? omissions.length : 0
  const sources = value.sources
  const sourceCount = Array.isArray(sources)
    ? sources.length
    : isRecord(sources)
      ? Object.keys(sources).length
      : 0
  return { entries, counts, elevationStatus, sourceCount, omissionCount, widthMismatchCount }
}

export function readGltfRootSiteHash(document: unknown): string | null {
  if (!isRecord(document)) return null
  const parser = document.parser
  if (!isRecord(parser) || !isRecord(parser.json)) return null
  const json = parser.json
  const extras = json.extras
  if (!isRecord(extras)) return null
  const value = extras.site_hash
  return typeof value === 'string' && SITE_HASH_PATTERN.test(value) ? value : null
}

export async function loadCandidateBaseWorld<T>(
  url: string,
  expectedSiteHash: string,
  load: () => Promise<T>,
): Promise<T> {
  try {
    const document = await load()
    if (readGltfRootSiteHash(document) !== expectedSiteHash) {
      throw new Error('GLB site_hash does not match candidate bundle')
    }
    return document
  } catch (error) {
    const detail = error instanceof Error ? `: ${error.message}` : ''
    throw new Error(`Candidate base GLB load failed (${url})${detail}`)
  }
}

