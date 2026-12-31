import { readFile, stat } from 'node:fs/promises'
import { relative, resolve, sep } from 'node:path'
import { brotliDecompressSync, gunzipSync } from 'node:zlib'
import { fileURLToPath } from 'node:url'

export type CandidateTransportKind = 'base_glb' | 'district_glb' | 'wasm' | 'ledger'

export interface CandidateTransportFileReport {
  readonly kind: CandidateTransportKind
  readonly path: string
  readonly rawBytes: number
  readonly brotliBytes: number
  readonly gzipBytes: number
}

export interface CandidateTransportReport {
  readonly staticRoot: string
  readonly files: readonly CandidateTransportFileReport[]
  readonly counts: Readonly<Record<CandidateTransportKind, number>>
  readonly totalRawBytes: number
  readonly totalBrotliBytes: number
  readonly totalGzipBytes: number
  readonly contentNegotiationVerified: false
}

interface CandidateAsset {
  readonly kind: CandidateTransportKind
  readonly url: string
}

const candidatePrefix = '/assets/site-candidate'
const maxManifestBytes = 1024 * 1024
const maxDistrictChunks = 512
const maxReportedFailures = 20

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

function candidateUrl(value: unknown, field: string, extension: string): string {
  if (typeof value !== 'string' || value.trim().length === 0) {
    throw new Error(`Invalid ${field} in candidate manifest`)
  }
  const url = value.trim()
  const normalized = url.startsWith('/') ? url : `${candidatePrefix}/${url}`
  const segments = normalized.split('/')
  if (
    normalized.includes('\\')
    || normalized.includes('%')
    || normalized.includes('?')
    || normalized.includes('#')
    || segments.some((segment, index) => (index > 0 && segment.length === 0) || segment === '.' || segment === '..')
    || !normalized.startsWith(`${candidatePrefix}/`)
    || !normalized.endsWith(extension)
  ) {
    throw new Error(`Invalid ${field} in candidate manifest: ${url}`)
  }
  return normalized
}

function urlToPath(root: string, url: string): string {
  const path = resolve(root, ...url.split('/').filter((segment) => segment.length > 0))
  const pathFromRoot = relative(root, path)
  if (pathFromRoot.startsWith(`..${sep}`) || pathFromRoot === '..') {
    throw new Error(`Candidate asset URL escapes the static output root: ${url}`)
  }
  return path
}

function collectCandidateAssets(manifest: Record<string, unknown>): readonly CandidateAsset[] {
  const worlds = manifest.world
  if (!Array.isArray(worlds) || worlds.length === 0) {
    throw new Error('Candidate manifest is missing its world record')
  }
  const baseWorld = worlds.find((entry): entry is Record<string, unknown> => isRecord(entry) && entry.id === 'block1')
  if (!baseWorld) throw new Error('Candidate manifest is missing the Block 1 world')

  const chunks = manifest.chunks
  if (!Array.isArray(chunks) || chunks.length === 0) {
    throw new Error('Candidate manifest is missing district chunks')
  }
  if (chunks.length > maxDistrictChunks) {
    throw new Error(`Candidate manifest lists ${chunks.length} district chunks, exceeding the bound of ${maxDistrictChunks}`)
  }

  const assets: CandidateAsset[] = [
    { kind: 'base_glb', url: candidateUrl(baseWorld.url ?? baseWorld.file, 'world URL', '.glb') },
  ]
  const chunkIds = new Set<string>()
  for (const [index, chunk] of chunks.entries()) {
    if (!isRecord(chunk)) throw new Error(`Candidate chunk at index ${index} is not an object`)
    const id = chunk.id
    if (typeof id !== 'string' || id.trim().length === 0) {
      throw new Error(`Candidate chunk at index ${index} has a missing ID`)
    }
    if (chunkIds.has(id)) throw new Error(`Candidate manifest repeats district chunk ${id}`)
    chunkIds.add(id)
    assets.push({ kind: 'district_glb', url: candidateUrl(chunk.url, `chunk ${id} URL`, '.glb') })
  }
  assets.push({ kind: 'wasm', url: `${candidatePrefix}/project_duri_sim.wasm` })
  assets.push({
    kind: 'ledger',
    url: candidateUrl(manifest.ledger_url ?? 'ledger.json', 'ledger URL', '.json'),
  })

  const urls = new Set<string>()
  for (const asset of assets) {
    if (urls.has(asset.url)) throw new Error(`Candidate manifest repeats asset ${asset.url}`)
    urls.add(asset.url)
  }
  return assets
}

async function readSidecar(path: string, asset: CandidateAsset, encoding: string, failures: string[]): Promise<Buffer | null> {
  try {
    return await readFile(path)
  } catch (error) {
    failures.push(`${asset.url}: missing or unreadable ${encoding} sidecar (${errorMessage(error)})`)
    return null
  }
}

async function verifyAsset(
  root: string,
  asset: CandidateAsset,
  failures: string[],
): Promise<CandidateTransportFileReport | null> {
  const path = urlToPath(root, asset.url)
  let raw: Buffer
  try {
    raw = await readFile(path)
  } catch (error) {
    failures.push(`${asset.url}: missing or unreadable raw file (${errorMessage(error)})`)
    return null
  }
  if (raw.byteLength === 0) {
    failures.push(`${asset.url}: raw file is empty`)
    return null
  }

  const brotli = await readSidecar(`${path}.br`, asset, 'Brotli', failures)
  const gzip = await readSidecar(`${path}.gz`, asset, 'gzip', failures)
  if (brotli === null || gzip === null) return null

  let failed = false
  try {
    if (!brotliDecompressSync(brotli, { maxOutputLength: raw.byteLength }).equals(raw)) {
      failures.push(`${asset.url}: decoded Brotli bytes differ from the raw file`)
      failed = true
    }
  } catch (error) {
    failures.push(`${asset.url}: Brotli sidecar does not decode (${errorMessage(error)})`)
    failed = true
  }
  try {
    if (!gunzipSync(gzip, { maxOutputLength: raw.byteLength }).equals(raw)) {
      failures.push(`${asset.url}: decoded gzip bytes differ from the raw file`)
      failed = true
    }
  } catch (error) {
    failures.push(`${asset.url}: gzip sidecar does not decode (${errorMessage(error)})`)
    failed = true
  }
  if (failed) return null

  return {
    kind: asset.kind,
    path: asset.url,
    rawBytes: raw.byteLength,
    brotliBytes: brotli.byteLength,
    gzipBytes: gzip.byteLength,
  }
}

export async function verifyCandidateTransport(staticRoot: string): Promise<CandidateTransportReport> {
  const root = resolve(staticRoot)
  const rootInfo = await stat(root).catch(() => null)
  if (!rootInfo?.isDirectory()) throw new Error(`Static output directory does not exist: ${root}`)

  const manifestPath = resolve(root, 'assets', 'site-candidate', 'spatial-chunks.v1.json')
  const manifestInfo = await stat(manifestPath).catch(() => null)
  if (!manifestInfo?.isFile()) throw new Error(`Candidate manifest is missing: ${manifestPath}`)
  if (manifestInfo.size > maxManifestBytes) {
    throw new Error(`Candidate manifest exceeds the ${maxManifestBytes} byte bound: ${manifestPath}`)
  }

  let manifest: unknown
  try {
    manifest = JSON.parse(await readFile(manifestPath, 'utf8')) as unknown
  } catch (error) {
    throw new Error(`Candidate manifest is not valid JSON: ${errorMessage(error)}`)
  }
  if (!isRecord(manifest)) throw new Error('Candidate manifest is not an object')

  const failures: string[] = []
  const files: CandidateTransportFileReport[] = []
  for (const asset of collectCandidateAssets(manifest)) {
    const report = await verifyAsset(root, asset, failures)
    if (report !== null) files.push(report)
  }

  if (failures.length > 0) {
    const reported = failures.slice(0, maxReportedFailures)
    const remainder = failures.length - reported.length
    const suffix = remainder > 0 ? `\n...and ${remainder} more` : ''
    throw new Error(
      `Candidate transport verification failed (${failures.length} problem${failures.length === 1 ? '' : 's'}):\n${reported.join('\n')}${suffix}`,
    )
  }

  files.sort((left, right) => (left.path < right.path ? -1 : left.path > right.path ? 1 : 0))
  const counts: Record<CandidateTransportKind, number> = { base_glb: 0, district_glb: 0, wasm: 0, ledger: 0 }
  let totalRawBytes = 0
  let totalBrotliBytes = 0
  let totalGzipBytes = 0
  for (const file of files) {
    counts[file.kind] += 1
    totalRawBytes += file.rawBytes
    totalBrotliBytes += file.brotliBytes
    totalGzipBytes += file.gzipBytes
  }

  return {
    staticRoot: root,
    files,
    counts,
    totalRawBytes,
    totalBrotliBytes,
    totalGzipBytes,
    contentNegotiationVerified: false,
  }
}

const entryPoint = process.argv[1]
const isMain = entryPoint !== undefined && resolve(entryPoint) === fileURLToPath(import.meta.url)
if (isMain) {
  const cliArguments = process.argv.slice(2)
  if (cliArguments.length > 1) throw new Error('Usage: verify_candidate_transport.ts [static-output-root]')
  const report = await verifyCandidateTransport(cliArguments[0] ?? '.output/public')
  process.stdout.write(`${JSON.stringify(report, null, 2)}\n`)
}
