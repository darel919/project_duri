export const SPATIAL_CHUNK_SCHEMA_VERSION = 1
export const SPATIAL_CHUNK_COORDINATE_FRAME = 'three-y-up-x-east-z-south' as const
export const SPATIAL_WORLD_ORIGIN_WGS84 = Object.freeze({ lat: 1.25129, lon: 101.203248 })
export const SPATIAL_MAX_MANIFEST_JSON_CHARS = 1024 * 1024
export const SPATIAL_MAX_CHUNK_COUNT = 4096
export const SPATIAL_MAX_CHUNK_ASSET_BYTES = 6 * 1024 * 1024
export const SPATIAL_MAX_CHUNK_RESIDENT_BYTES = 96 * 1024 * 1024
export const SPATIAL_MAX_RESIDENT_CHUNKS = 16
export const SPATIAL_CHUNK_FETCH_TIMEOUT_MS = 10_000
export const SPATIAL_CHUNK_MAX_LOAD_ATTEMPTS = 3
export const SPATIAL_CHUNK_RETRY_BASE_DELAY_MS = 250

export interface SpatialChunkBounds {
  readonly minX: number
  readonly minZ: number
  readonly maxX: number
  readonly maxZ: number
}

export interface SpatialChunkDescriptor {
  readonly id: string
  readonly url: string
  readonly bounds: SpatialChunkBounds
  readonly assetBytes: number
  readonly residentBytes: number
}

export interface SpatialChunkManifest {
  readonly version: typeof SPATIAL_CHUNK_SCHEMA_VERSION
  readonly coordinateFrame: typeof SPATIAL_CHUNK_COORDINATE_FRAME
  readonly siteHash: string | null
  readonly originWgs84: {
    readonly lat: number
    readonly lon: number
  }
  readonly chunks: readonly SpatialChunkDescriptor[]
}

export interface SpatialChunkStreamOptions<T> {
  readonly loadRadiusMeters: number
  readonly retainRadiusMeters: number
  readonly updateIntervalMs: number
  readonly maxResidentChunks: number
  readonly maxResidentBytes: number
  readonly maxChunkAssetBytes?: number
  readonly loadChunk: (chunk: SpatialChunkDescriptor, signal: AbortSignal) => Promise<T>
  readonly attachChunk: (chunk: SpatialChunkDescriptor, payload: T) => void
  readonly detachChunk: (chunk: SpatialChunkDescriptor, payload: T) => void
  readonly disposeChunk: (payload: T) => void
  readonly onChunkError?: (id: string, error: unknown) => void
}

const STATE_IDLE = 0
const STATE_LOADING = 1
const STATE_RESIDENT = 2
const STATE_FAILED = 3
const STATE_RETRY_WAIT = 4
const MAX_LOCAL_DISTANCE_METERS = 100_000

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function requireFiniteNumber(value: unknown, field: string): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) throw new Error(`Invalid ${field}`)
  return value
}

function requirePositiveSafeInteger(value: unknown, field: string, maximum: number): number {
  if (
    typeof value !== 'number' ||
    !Number.isSafeInteger(value) ||
    value <= 0 ||
    value > maximum
  ) {
    throw new Error(`Invalid ${field}`)
  }
  return value
}

function isAssetUrl(value: string): boolean {
  if (value.length < 9 || value.length > 256 || value.charCodeAt(0) !== 47 || value.charCodeAt(1) === 47) return false
  if (!value.startsWith('/assets/') || value.includes('\\') || value.includes('?') || value.includes('#')) return false
  const segments = value.split('/')
  for (const segment of segments) {
    if (segment === '.' || segment === '..') return false
  }
  return value.endsWith('.glb')
}

function parseChunkBounds(value: unknown, id: string): SpatialChunkBounds {
  if (!isRecord(value)) throw new Error(`Invalid bounds for chunk ${id}`)
  const minX = requireFiniteNumber(value.minX, `bounds.minX for chunk ${id}`)
  const minZ = requireFiniteNumber(value.minZ, `bounds.minZ for chunk ${id}`)
  const maxX = requireFiniteNumber(value.maxX, `bounds.maxX for chunk ${id}`)
  const maxZ = requireFiniteNumber(value.maxZ, `bounds.maxZ for chunk ${id}`)
  if (
    minX < -MAX_LOCAL_DISTANCE_METERS ||
    minX > MAX_LOCAL_DISTANCE_METERS ||
    minZ < -MAX_LOCAL_DISTANCE_METERS ||
    minZ > MAX_LOCAL_DISTANCE_METERS ||
    maxX < -MAX_LOCAL_DISTANCE_METERS ||
    maxX > MAX_LOCAL_DISTANCE_METERS ||
    maxZ < -MAX_LOCAL_DISTANCE_METERS ||
    maxZ > MAX_LOCAL_DISTANCE_METERS ||
    maxX <= minX ||
    maxZ <= minZ
  ) {
    throw new Error(`Invalid bounds for chunk ${id}`)
  }
  return { minX, minZ, maxX, maxZ }
}

export function parseSpatialChunkManifest(value: unknown): SpatialChunkManifest {
  if (!isRecord(value)) throw new Error('Invalid spatial chunk manifest')
  if (value.version !== SPATIAL_CHUNK_SCHEMA_VERSION) throw new Error('Unsupported spatial chunk manifest version')
  if (value.coordinateFrame !== SPATIAL_CHUNK_COORDINATE_FRAME) throw new Error('Unsupported spatial chunk coordinate frame')
  if (!isRecord(value.originWgs84)) throw new Error('Invalid spatial chunk origin')
  const lat = requireFiniteNumber(value.originWgs84.lat, 'originWgs84.lat')
  const lon = requireFiniteNumber(value.originWgs84.lon, 'originWgs84.lon')
  if (lat !== SPATIAL_WORLD_ORIGIN_WGS84.lat || lon !== SPATIAL_WORLD_ORIGIN_WGS84.lon) {
    throw new Error('Spatial chunk origin does not match the world origin')
  }
  if (!Array.isArray(value.chunks) || value.chunks.length === 0 || value.chunks.length > SPATIAL_MAX_CHUNK_COUNT) {
    throw new Error('Invalid spatial chunk list')
  }
  const siteHash = value.site_hash ?? null
  if (siteHash !== null && (typeof siteHash !== 'string' || !/^[0-9a-f]{64}$/.test(siteHash))) {
    throw new Error('Invalid spatial chunk site_hash')
  }

  const ids = new Set<string>()
  const chunks = new Array<SpatialChunkDescriptor>(value.chunks.length)
  for (let index = 0; index < value.chunks.length; index += 1) {
    const entry: unknown = value.chunks[index]
    if (!isRecord(entry)) throw new Error(`Invalid spatial chunk at index ${index}`)
    const id = entry.id
    const url = entry.url
    if (typeof id !== 'string' || !/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}$/.test(id) || ids.has(id)) {
      throw new Error(`Invalid or duplicate spatial chunk id at index ${index}`)
    }
    if (typeof url !== 'string' || !isAssetUrl(url)) throw new Error(`Invalid asset URL for chunk ${id}`)
    const bounds = parseChunkBounds(entry.bounds, id)
    const assetBytes = requirePositiveSafeInteger(entry.assetBytes, `assetBytes for chunk ${id}`, SPATIAL_MAX_CHUNK_ASSET_BYTES)
    const residentBytes = requirePositiveSafeInteger(entry.residentBytes, `residentBytes for chunk ${id}`, SPATIAL_MAX_CHUNK_RESIDENT_BYTES)
    ids.add(id)
    chunks[index] = { id, url, bounds, assetBytes, residentBytes }
  }

  return {
    version: SPATIAL_CHUNK_SCHEMA_VERSION,
    coordinateFrame: SPATIAL_CHUNK_COORDINATE_FRAME,
    siteHash,
    originWgs84: { lat, lon },
    chunks,
  }
}

export function parseSpatialChunkManifestJson(json: unknown): SpatialChunkManifest {
  if (typeof json !== 'string') throw new Error('Invalid spatial chunk manifest JSON')
  if (json.length > SPATIAL_MAX_MANIFEST_JSON_CHARS) throw new Error('Spatial chunk manifest exceeds its size budget')
  let value: unknown
  try {
    value = JSON.parse(json)
  } catch {
    throw new Error('Invalid spatial chunk manifest JSON')
  }
  return parseSpatialChunkManifest(value)
}

export async function fetchSpatialChunkBytes(
  chunk: SpatialChunkDescriptor,
  signal: AbortSignal,
  fetcher: typeof fetch = fetch,
  timeoutMs = SPATIAL_CHUNK_FETCH_TIMEOUT_MS,
): Promise<ArrayBuffer> {
  if (!isAssetUrl(chunk.url) || !Number.isSafeInteger(chunk.assetBytes) || chunk.assetBytes < 1 || chunk.assetBytes > SPATIAL_MAX_CHUNK_ASSET_BYTES) {
    throw new Error(`Invalid streamed chunk metadata: ${chunk.id}`)
  }
  if (!Number.isSafeInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 60_000) {
    throw new Error('Invalid spatial chunk fetch timeout')
  }
  const controller = new AbortController()
  let activeReader: ReadableStreamDefaultReader<Uint8Array> | null = null
  let timeout: ReturnType<typeof setTimeout> | null = null
  let rejectAbort: (reason?: unknown) => void = () => undefined
  let rejectTimeout: (reason?: unknown) => void = () => undefined
  const aborted = new Promise<never>((_resolve, reject) => {
    rejectAbort = reject
  })
  const timedOut = new Promise<never>((_resolve, reject) => {
    rejectTimeout = reject
  })
  const abortRequest = (reason: unknown): void => {
    controller.abort(reason)
    if (activeReader !== null) void activeReader.cancel(reason).catch(() => undefined)
  }
  const handleAbort = (): void => {
    const reason = signal.reason ?? new Error(`Spatial chunk request aborted: ${chunk.id}`)
    abortRequest(reason)
    rejectAbort(reason)
  }
  signal.addEventListener('abort', handleAbort, { once: true })
  if (signal.aborted) handleAbort()
  timeout = setTimeout(() => {
    const error = new Error(`Spatial chunk request timed out: ${chunk.id}`)
    abortRequest(error)
    rejectTimeout(error)
  }, timeoutMs)

  const readBytes = async (): Promise<ArrayBuffer> => {
    const response = await fetcher(chunk.url, { signal: controller.signal })
    if (!response.ok) throw new Error(`Spatial chunk request failed: ${chunk.id} ${response.status}`)
    const contentLength = response.headers.get('content-length')
    if (contentLength !== null) {
      const length = Number(contentLength)
      if (Number.isFinite(length) && length > chunk.assetBytes) throw new Error(`Spatial chunk exceeds its declared byte length: ${chunk.id}`)
    }
    if (!response.body) throw new Error(`Spatial chunk response has no stream: ${chunk.id}`)
    const reader = response.body.getReader()
    activeReader = reader
    const bytes = new Uint8Array(chunk.assetBytes)
    let offset = 0
    try {
      while (true) {
        const result = await reader.read()
        if (result.done) break
        const block = result.value
        if (offset + block.byteLength > bytes.byteLength) {
          try {
            await reader.cancel()
          } catch {
            void 0
          }
          throw new Error(`Spatial chunk exceeds its declared byte length: ${chunk.id}`)
        }
        bytes.set(block, offset)
        offset += block.byteLength
      }
    } finally {
      activeReader = null
      reader.releaseLock()
    }
    if (offset !== bytes.byteLength) throw new Error(`Spatial chunk byte length mismatch: ${chunk.id}`)
    return bytes.buffer
  }

  try {
    return await Promise.race([readBytes(), aborted, timedOut])
  } finally {
    if (timeout !== null) clearTimeout(timeout)
    signal.removeEventListener('abort', handleAbort)
  }
}

export class SpatialChunkStreamer<T extends object> {
  private readonly manifest: SpatialChunkManifest
  private readonly options: SpatialChunkStreamOptions<T>
  private readonly state: Uint8Array
  private readonly loadAttempts: Uint8Array
  private readonly retryAtMs: Float64Array
  private readonly payloads: Array<T | undefined>
  private readonly desiredIndices: Int32Array
  private readonly desiredFlags: Uint8Array
  private readonly indexById: Map<string, number>
  private desiredCount = 0
  private residentCount = 0
  private residentBytes = 0
  private loadingIndex = -1
  private loadingAbort: AbortController | null = null
  private currentX = 0
  private currentZ = 0
  private currentNowMs = 0
  private lastUpdateMs = 0
  private hasPosition = false
  private hasUpdateTime = false
  private disposed = false

  constructor(manifestValue: unknown, options: SpatialChunkStreamOptions<T>) {
    this.manifest = parseSpatialChunkManifest(manifestValue)
    this.validateOptions(options)
    this.options = options
    this.state = new Uint8Array(this.manifest.chunks.length)
    this.loadAttempts = new Uint8Array(this.manifest.chunks.length)
    this.retryAtMs = new Float64Array(this.manifest.chunks.length)
    this.payloads = new Array<T | undefined>(this.manifest.chunks.length)
    this.desiredIndices = new Int32Array(options.maxResidentChunks)
    this.desiredFlags = new Uint8Array(this.manifest.chunks.length)
    this.indexById = new Map<string, number>()
    for (let index = 0; index < this.manifest.chunks.length; index += 1) {
      this.indexById.set(this.manifest.chunks[index]!.id, index)
    }
  }

  private validateOptions(options: SpatialChunkStreamOptions<T>): void {
    if (
      !Number.isFinite(options.loadRadiusMeters) ||
      options.loadRadiusMeters <= 0 ||
      options.loadRadiusMeters > MAX_LOCAL_DISTANCE_METERS ||
      !Number.isFinite(options.retainRadiusMeters) ||
      options.retainRadiusMeters < options.loadRadiusMeters ||
      options.retainRadiusMeters > MAX_LOCAL_DISTANCE_METERS
    ) {
      throw new Error('Invalid spatial stream radii')
    }
    if (!Number.isSafeInteger(options.updateIntervalMs) || options.updateIntervalMs < 50 || options.updateIntervalMs > 5000) {
      throw new Error('Invalid spatial stream update interval')
    }
    if (!Number.isSafeInteger(options.maxResidentChunks) || options.maxResidentChunks < 1 || options.maxResidentChunks > SPATIAL_MAX_RESIDENT_CHUNKS) {
      throw new Error('Invalid spatial stream resident chunk limit')
    }
    if (!Number.isSafeInteger(options.maxResidentBytes) || options.maxResidentBytes < 1 || options.maxResidentBytes > SPATIAL_MAX_CHUNK_RESIDENT_BYTES) {
      throw new Error('Invalid spatial stream resident memory limit')
    }
    const maxChunkAssetBytes = options.maxChunkAssetBytes ?? SPATIAL_MAX_CHUNK_ASSET_BYTES
    if (!Number.isSafeInteger(maxChunkAssetBytes) || maxChunkAssetBytes < 1 || maxChunkAssetBytes > SPATIAL_MAX_CHUNK_ASSET_BYTES) {
      throw new Error('Invalid spatial stream asset limit')
    }
    for (const chunk of this.manifest.chunks) {
      if (chunk.assetBytes > maxChunkAssetBytes) throw new Error(`Spatial chunk exceeds asset budget: ${chunk.id}`)
      if (chunk.residentBytes > options.maxResidentBytes) throw new Error(`Spatial chunk exceeds resident memory budget: ${chunk.id}`)
    }
  }

  update(x: number, z: number, nowMs: number): void {
    if (this.disposed || !Number.isFinite(x) || !Number.isFinite(z) || !Number.isFinite(nowMs)) return
    this.currentX = x
    this.currentZ = z
    this.hasPosition = true
    this.currentNowMs = nowMs
    if (this.hasUpdateTime && nowMs >= this.lastUpdateMs && nowMs - this.lastUpdateMs < this.options.updateIntervalMs) return
    this.lastUpdateMs = nowMs
    this.hasUpdateTime = true
    this.refreshDesired()
    this.evictUndesired()
    this.pump()
  }

  retryFailed(): void {
    if (this.disposed) return
    for (let index = 0; index < this.state.length; index += 1) {
      if (this.state[index] === STATE_FAILED) {
        this.state[index] = STATE_IDLE
        this.loadAttempts[index] = 0
        this.retryAtMs[index] = 0
      }
    }
    if (!this.hasPosition) return
    this.refreshDesired()
    this.evictUndesired()
    this.pump()
  }

  isChunkResident(id: string): boolean {
    const index = this.indexById.get(id)
    return index !== undefined && this.state[index] === STATE_RESIDENT
  }

  getResidentCount(): number {
    return this.residentCount
  }

  getResidentBytes(): number {
    return this.residentBytes
  }

  getLoadingChunkId(): string | null {
    return this.loadingIndex < 0 ? null : this.manifest.chunks[this.loadingIndex]!.id
  }

  getActiveChunkId(x: number, z: number): string | null {
    if (!Number.isFinite(x) || !Number.isFinite(z)) return null
    let selected: SpatialChunkDescriptor | null = null
    for (const chunk of this.manifest.chunks) {
      if (x < chunk.bounds.minX || x > chunk.bounds.maxX || z < chunk.bounds.minZ || z > chunk.bounds.maxZ) continue
      if (!selected || chunk.id < selected.id) selected = chunk
    }
    return selected?.id ?? null
  }

  getFailedChunkIds(): string[] {
    const failed: string[] = []
    for (let index = 0; index < this.state.length; index += 1) {
      if (this.state[index] === STATE_FAILED) failed.push(this.manifest.chunks[index]!.id)
    }
    return failed
  }

  getResidentChunkIds(): string[] {
    const resident: string[] = []
    for (let index = 0; index < this.state.length; index += 1) {
      if (this.state[index] === STATE_RESIDENT) resident.push(this.manifest.chunks[index]!.id)
    }
    return resident
  }

  dispose(): void {
    if (this.disposed) return
    this.disposed = true
    try {
      this.loadingAbort?.abort()
    } catch {
      this.reportError(this.loadingIndex, new Error('Spatial chunk load cancellation failed'))
    }
    this.loadingAbort = null
    this.loadingIndex = -1
    for (let index = 0; index < this.state.length; index += 1) {
      if (this.state[index] === STATE_RESIDENT) this.releaseResident(index)
      else this.state[index] = STATE_IDLE
    }
    this.desiredCount = 0
  }

  private refreshDesired(): void {
    this.desiredCount = 0
    this.desiredFlags.fill(0)
    let bytes = 0
    const loadRadiusSq = this.options.loadRadiusMeters * this.options.loadRadiusMeters
    const retainRadiusSq = this.options.retainRadiusMeters * this.options.retainRadiusMeters
    for (let pass = 0; pass < 2; pass += 1) {
      for (let slot = this.desiredCount; slot < this.options.maxResidentChunks; slot += 1) {
        let bestIndex = -1
        let bestDistanceSq = Number.POSITIVE_INFINITY
        for (let index = 0; index < this.manifest.chunks.length; index += 1) {
          const state = this.state[index]
          if (
            state === STATE_FAILED ||
            (state === STATE_RETRY_WAIT && this.currentNowMs < this.retryAtMs[index]!) ||
            this.desiredFlags[index] === 1
          ) continue
          if (pass === 0 ? state !== STATE_RESIDENT : state === STATE_RESIDENT) continue
          const chunk = this.manifest.chunks[index]!
          if (chunk.residentBytes > this.options.maxResidentBytes || bytes + chunk.residentBytes > this.options.maxResidentBytes) continue
          const distanceSq = this.distanceSq(chunk.bounds, this.currentX, this.currentZ)
          const radiusSq = state === STATE_RESIDENT ? retainRadiusSq : loadRadiusSq
          if (distanceSq > radiusSq) continue
          if (
            distanceSq < bestDistanceSq ||
            (distanceSq === bestDistanceSq && (bestIndex < 0 || chunk.id < this.manifest.chunks[bestIndex]!.id))
          ) {
            bestIndex = index
            bestDistanceSq = distanceSq
          }
        }
        if (bestIndex < 0) break
        this.desiredFlags[bestIndex] = 1
        this.desiredIndices[this.desiredCount] = bestIndex
        this.desiredCount += 1
        bytes += this.manifest.chunks[bestIndex]!.residentBytes
      }
    }
  }

  private distanceSq(bounds: SpatialChunkBounds, x: number, z: number): number {
    const dx = x < bounds.minX ? bounds.minX - x : x > bounds.maxX ? x - bounds.maxX : 0
    const dz = z < bounds.minZ ? bounds.minZ - z : z > bounds.maxZ ? z - bounds.maxZ : 0
    return dx * dx + dz * dz
  }

  private evictUndesired(): void {
    for (let index = 0; index < this.state.length; index += 1) {
      if (this.state[index] === STATE_RESIDENT && this.desiredFlags[index] !== 1) this.releaseResident(index)
    }
  }

  private releaseResident(index: number): void {
    const chunk = this.manifest.chunks[index]!
    const payload = this.payloads[index]
    this.payloads[index] = undefined
    this.state[index] = STATE_IDLE
    this.loadAttempts[index] = 0
    this.retryAtMs[index] = 0
    this.residentCount -= 1
    this.residentBytes -= chunk.residentBytes
    if (payload === undefined) return
    try {
      this.options.detachChunk(chunk, payload)
    } catch (error) {
      this.reportError(index, error)
    }
    this.disposePayload(index, payload)
  }

  private pump(): void {
    if (this.disposed || this.loadingIndex >= 0) return
    for (let desired = 0; desired < this.desiredCount; desired += 1) {
      const index = this.desiredIndices[desired] as number
      if (
        this.state[index] === STATE_IDLE ||
        (this.state[index] === STATE_RETRY_WAIT && this.currentNowMs >= this.retryAtMs[index]!)
      ) {
        this.startLoad(index)
        return
      }
    }
  }

  private startLoad(index: number): void {
    const chunk = this.manifest.chunks[index]!
    const controller = new AbortController()
    this.loadingIndex = index
    this.loadingAbort = controller
    this.state[index] = STATE_LOADING
    this.retryAtMs[index] = 0
    this.loadAttempts[index] = this.loadAttempts[index]! + 1
    let pending: Promise<T>
    try {
      pending = this.options.loadChunk(chunk, controller.signal)
    } catch (error) {
      this.finishFailure(index, error)
      return
    }
    void pending.then(
      (payload) => this.finishLoad(index, payload),
      (error: unknown) => this.finishFailure(index, error),
    )
  }

  private finishLoad(index: number, payload: T): void {
    if (this.disposed || this.loadingIndex !== index || this.state[index] !== STATE_LOADING) {
      this.disposePayload(index, payload)
      return
    }
    this.loadingIndex = -1
    this.loadingAbort = null
    this.state[index] = STATE_IDLE
    this.loadAttempts[index] = 0
    this.retryAtMs[index] = 0
    this.refreshDesired()
    this.evictUndesired()
    if (this.desiredFlags[index] !== 1) {
      this.disposePayload(index, payload)
      this.pump()
      return
    }
    const chunk = this.manifest.chunks[index]!
    try {
      this.options.attachChunk(chunk, payload)
      this.payloads[index] = payload
      this.state[index] = STATE_RESIDENT
      this.residentCount += 1
      this.residentBytes += chunk.residentBytes
    } catch (error) {
      try {
        this.options.detachChunk(chunk, payload)
      } catch (detachError) {
        this.reportError(index, detachError)
      }
      this.disposePayload(index, payload)
      this.state[index] = STATE_FAILED
      this.reportError(index, error)
      this.refreshDesired()
      this.evictUndesired()
    }
    this.pump()
  }

  private finishFailure(index: number, error: unknown): void {
    if (this.loadingIndex !== index) return
    this.loadingIndex = -1
    this.loadingAbort = null
    const attempts = this.loadAttempts[index]!
    if (this.disposed) {
      this.state[index] = STATE_IDLE
      this.retryAtMs[index] = 0
    } else if (attempts >= SPATIAL_CHUNK_MAX_LOAD_ATTEMPTS) {
      this.state[index] = STATE_FAILED
      this.retryAtMs[index] = 0
      this.reportError(index, error)
    } else {
      this.state[index] = STATE_RETRY_WAIT
      this.retryAtMs[index] = this.currentNowMs + SPATIAL_CHUNK_RETRY_BASE_DELAY_MS * 2 ** (attempts - 1)
    }
    if (!this.disposed) {
      this.refreshDesired()
      this.evictUndesired()
    }
    this.pump()
  }

  private disposePayload(index: number, payload: T): void {
    try {
      this.options.disposeChunk(payload)
    } catch (error) {
      this.reportError(index, error)
    }
  }

  private reportError(index: number, error: unknown): void {
    if (index < 0 || index >= this.manifest.chunks.length) return
    try {
      this.options.onChunkError?.(this.manifest.chunks[index]!.id, error)
    } catch {
      return
    }
  }
}
