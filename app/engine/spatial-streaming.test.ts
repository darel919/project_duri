import {
  fetchSpatialChunkBytes,
  parseSpatialChunkManifest,
  parseSpatialChunkManifestJson,
  SpatialChunkStreamer,
  SPATIAL_CHUNK_COORDINATE_FRAME,
  SPATIAL_CHUNK_RETRY_BASE_DELAY_MS,
  SPATIAL_WORLD_ORIGIN_WGS84,
  type SpatialChunkManifest,
} from './spatial-streaming.ts'

interface TestPayload {
  readonly id: string
}

function assert(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message)
}

function equal(actual: unknown, expected: unknown, message: string): void {
  if (actual !== expected) throw new Error(`${message}: expected ${String(expected)}, received ${String(actual)}`)
}

function listEqual(actual: readonly string[], expected: readonly string[], message: string): void {
  equal(actual.length, expected.length, `${message} length`)
  for (let index = 0; index < actual.length; index += 1) {
    equal(actual[index], expected[index], `${message} at ${index}`)
  }
}

function createManifest(): SpatialChunkManifest {
  return {
    version: 1,
    coordinateFrame: SPATIAL_CHUNK_COORDINATE_FRAME,
    siteHash: null,
    originWgs84: SPATIAL_WORLD_ORIGIN_WGS84,
    chunks: [
      { id: 'cafe', url: '/assets/komplek/chunks/cafe.glb', bounds: { minX: -10, minZ: -10, maxX: 10, maxZ: 10 }, assetBytes: 100, residentBytes: 12 },
      { id: 'east', url: '/assets/komplek/chunks/east.glb', bounds: { minX: 90, minZ: -10, maxX: 110, maxZ: 10 }, assetBytes: 100, residentBytes: 12 },
      { id: 'south', url: '/assets/komplek/chunks/south.glb', bounds: { minX: -10, minZ: 90, maxX: 10, maxZ: 110 }, assetBytes: 100, residentBytes: 12 },
      { id: 'far', url: '/assets/komplek/chunks/far.glb', bounds: { minX: 490, minZ: -10, maxX: 510, maxZ: 10 }, assetBytes: 100, residentBytes: 12 },
    ],
  }
}

function createOptions(
  loadChunk: (id: string) => Promise<TestPayload>,
  attached: string[],
  detached: string[],
  disposed: string[],
) {
  return {
    loadRadiusMeters: 150,
    retainRadiusMeters: 250,
    updateIntervalMs: 100,
    maxResidentChunks: 2,
    maxResidentBytes: 24,
    loadChunk: (chunk: { readonly id: string }, _signal: AbortSignal) => loadChunk(chunk.id),
    attachChunk: (_chunk: { readonly id: string }, payload: TestPayload) => attached.push(payload.id),
    detachChunk: (_chunk: { readonly id: string }, payload: TestPayload) => detached.push(payload.id),
    disposeChunk: (payload: TestPayload) => disposed.push(payload.id),
  }
}

async function flushMicrotasks(): Promise<void> {
  await Promise.resolve()
  await Promise.resolve()
}

function verifyManifestBoundary(): void {
  const manifest = createManifest()
  const parsed = parseSpatialChunkManifest(manifest)
  equal(parsed.chunks.length, 4, 'manifest chunk count')
  equal(parseSpatialChunkManifestJson(JSON.stringify(manifest)).chunks.length, 4, 'JSON manifest entry point')
  const invalidVersion = { ...manifest, version: 2 }
  let rejectedVersion = false
  try {
    parseSpatialChunkManifest(invalidVersion)
  } catch {
    rejectedVersion = true
  }
  assert(rejectedVersion, 'unsupported manifest version is rejected')
  const invalidOrigin = { ...manifest, originWgs84: { lat: 1.251291, lon: SPATIAL_WORLD_ORIGIN_WGS84.lon } }
  let rejectedOrigin = false
  try {
    parseSpatialChunkManifest(invalidOrigin)
  } catch {
    rejectedOrigin = true
  }
  assert(rejectedOrigin, 'mismatched world origin is rejected')
  const duplicate = { ...manifest, chunks: [manifest.chunks[0], manifest.chunks[0]] }
  let rejectedDuplicate = false
  try {
    parseSpatialChunkManifest(duplicate)
  } catch {
    rejectedDuplicate = true
  }
  assert(rejectedDuplicate, 'duplicate chunk ids are rejected')
}

function verifyMissingChunkCoverage(): void {
  const streamer = new SpatialChunkStreamer<TestPayload>(
    createManifest(),
    createOptions(async (id) => ({ id }), [], [], []),
  )
  equal(streamer.getActiveChunkId(0, 0), 'cafe', 'active player position resolves to its chunk')
  equal(streamer.getActiveChunkId(900, 900), null, 'uncovered player position reports a missing chunk')
  streamer.dispose()
}

async function verifyBoundedAssetFetch(): Promise<void> {
  const chunk = { ...createManifest().chunks[0]!, assetBytes: 3 }
  const bytes = await fetchSpatialChunkBytes(
    chunk,
    new AbortController().signal,
    async () => new Response(new Uint8Array([1, 2, 3]).buffer as ArrayBuffer),
  )
  equal(new Uint8Array(bytes).join(','), '1,2,3', 'asset fetch returns exact bounded bytes')
  let rejectedOversize = false
  try {
    await fetchSpatialChunkBytes(
      { ...chunk, assetBytes: 2 },
      new AbortController().signal,
      async () => new Response(new Uint8Array([1, 2, 3]).buffer as ArrayBuffer),
    )
  } catch {
    rejectedOversize = true
  }
  assert(rejectedOversize, 'asset fetch rejects data beyond the declared byte budget')
}

async function verifyStreamFetchTimeout(): Promise<void> {
  let requestSignal: AbortSignal | undefined
  let timedOut = false
  try {
    await fetchSpatialChunkBytes(
      { ...createManifest().chunks[0]!, assetBytes: 3 },
      new AbortController().signal,
      async (_input, init) => {
        requestSignal = init?.signal ?? undefined
        return new Response(new ReadableStream<Uint8Array>({ start() {} }))
      },
      5,
    )
  } catch (error) {
    timedOut = error instanceof Error && error.message.includes('timed out')
  }
  assert(timedOut, 'stalled streamed asset fetch rejects at its deadline')
  assert(requestSignal?.aborted, 'stalled streamed asset fetch aborts its request')
}

async function verifyStreamFetchAbort(): Promise<void> {
  const controller = new AbortController()
  let requestSignal: AbortSignal | undefined
  let aborted = false
  const pending = fetchSpatialChunkBytes(
    { ...createManifest().chunks[0]!, assetBytes: 3 },
    controller.signal,
    async (_input, init) => {
      requestSignal = init?.signal ?? undefined
      return new Response(new ReadableStream<Uint8Array>({ start() {} }))
    },
    1000,
  ).then(
    () => false,
    () => true,
  )
  await flushMicrotasks()
  controller.abort()
  aborted = await pending
  assert(aborted, 'caller abort rejects the streamed asset fetch')
  assert(requestSignal?.aborted, 'caller abort reaches the active request')
}

async function verifyBoundedDeterministicStreaming(): Promise<void> {
  const starts: string[] = []
  const attached: string[] = []
  const detached: string[] = []
  const disposed: string[] = []
  const pending: Array<{ readonly id: string; readonly resolve: (payload: TestPayload) => void }> = []
  const streamer = new SpatialChunkStreamer<TestPayload>(
    createManifest(),
    createOptions((id) => {
      starts.push(id)
      return new Promise((resolve) => pending.push({ id, resolve }))
    }, attached, detached, disposed),
  )

  streamer.update(0, 0, 0)
  listEqual(starts, ['cafe'], 'nearest chunk starts first')
  equal(streamer.getLoadingChunkId(), 'cafe', 'only one chunk is in flight')
  streamer.update(0, 0, 16)
  listEqual(starts, ['cafe'], 'throttled update does not start another load')

  pending[0]!.resolve({ id: pending[0]!.id })
  await flushMicrotasks()
  assert(streamer.isChunkResident('cafe'), 'first loaded chunk becomes resident')
  listEqual(starts, ['cafe', 'east'], 'equal-distance tie is resolved by stable id order')

  pending[1]!.resolve({ id: pending[1]!.id })
  await flushMicrotasks()
  equal(streamer.getResidentCount(), 2, 'resident count respects its cap')
  equal(streamer.getResidentBytes(), 24, 'resident byte budget is respected')
  assert(!streamer.isChunkResident('south'), 'third nearby chunk waits outside the resident cap')

  streamer.update(500, 0, 120)
  listEqual(detached, ['cafe', 'east'], 'chunks outside retain radius are detached')
  listEqual(starts, ['cafe', 'east', 'far'], 'new nearest chunk loads after eviction')
  equal(streamer.getResidentCount(), 0, 'evicted chunks release resident budget')

  pending[2]!.resolve({ id: pending[2]!.id })
  await flushMicrotasks()
  assert(streamer.isChunkResident('far'), 'new chunk becomes resident')
  streamer.dispose()
  listEqual(detached, ['cafe', 'east', 'far'], 'dispose detaches every resident chunk')
  listEqual(disposed, ['cafe', 'east', 'far'], 'dispose frees every resident payload')
  equal(streamer.getResidentBytes(), 0, 'dispose releases all resident bytes')
}

async function verifyBoundedAutomaticRetry(): Promise<void> {
  const attached: string[] = []
  const detached: string[] = []
  const disposed: string[] = []
  const errors: string[] = []
  const starts: string[] = []
  const pending: Array<{
    readonly id: string
    readonly resolve: (payload: TestPayload) => void
    readonly reject: (reason?: unknown) => void
  }> = []
  const manifest = createManifest()
  const streamer = new SpatialChunkStreamer<TestPayload>(
    { ...manifest, chunks: manifest.chunks.slice(0, 2) },
    {
      ...createOptions((id) => {
        starts.push(id)
        return new Promise((resolve, reject) => pending.push({ id, resolve, reject }))
      }, attached, detached, disposed),
      onChunkError: (id) => errors.push(id),
    },
  )
  streamer.update(0, 0, 0)
  listEqual(starts, ['cafe'], 'nearest chunk starts first')
  pending[0]!.reject(new Error('network failed'))
  await flushMicrotasks()
  listEqual(starts, ['cafe', 'east'], 'the next chunk starts while the failed chunk backs off')
  equal(streamer.getLoadingChunkId(), 'east', 'retry backoff does not hold the serial pump')
  pending[1]!.resolve({ id: 'east' })
  await flushMicrotasks()

  streamer.update(0, 0, SPATIAL_CHUNK_RETRY_BASE_DELAY_MS - 50)
  streamer.update(0, 0, SPATIAL_CHUNK_RETRY_BASE_DELAY_MS - 1)
  equal(starts.length, 2, 'first retry waits for its backoff')
  const firstRetryAt = SPATIAL_CHUNK_RETRY_BASE_DELAY_MS + 50
  streamer.update(0, 0, firstRetryAt)
  listEqual(starts, ['cafe', 'east', 'cafe'], 'first automatic retry starts after its backoff')
  pending[2]!.reject(new Error('network failed again'))
  await flushMicrotasks()

  const secondRetryAt = firstRetryAt + SPATIAL_CHUNK_RETRY_BASE_DELAY_MS * 2
  streamer.update(0, 0, secondRetryAt - 100)
  streamer.update(0, 0, secondRetryAt - 1)
  equal(starts.length, 3, 'second retry also waits for its longer backoff')
  streamer.update(0, 0, secondRetryAt)
  listEqual(starts, ['cafe', 'east', 'cafe', 'cafe'], 'second automatic retry starts after exponential backoff')
  pending[3]!.reject(new Error('network failed permanently'))
  await flushMicrotasks()
  equal(starts.length, 4, 'automatic retries stop after the bounded attempt count')
  listEqual(errors, ['cafe'], 'exhausted retries report the unavailable chunk once')
  listEqual(streamer.getFailedChunkIds(), ['cafe'], 'exhausted chunk appears in the failure snapshot')

  streamer.retryFailed()
  await flushMicrotasks()
  equal(starts.length, 5, 'explicit retry remains available after automatic retries')
  pending[4]!.resolve({ id: 'cafe' })
  await flushMicrotasks()
  assert(streamer.isChunkResident('cafe'), 'explicit retry can make the chunk resident')
  streamer.dispose()
}

async function verifyDisposeDuringLoad(): Promise<void> {
  const attached: string[] = []
  const detached: string[] = []
  const disposed: string[] = []
  const errors: string[] = []
  let requestSignal: AbortSignal | undefined
  const manifest = createManifest()
  const streamer = new SpatialChunkStreamer<TestPayload>(
    { ...manifest, chunks: [manifest.chunks[0]!] },
    {
      ...createOptions(() => Promise.resolve({ id: 'unused' }), attached, detached, disposed),
      loadChunk: (_chunk, signal) => {
        requestSignal = signal
        return new Promise((_resolve, reject) => {
          signal.addEventListener('abort', () => reject(signal.reason), { once: true })
        })
      },
      onChunkError: (id) => errors.push(id),
    },
  )
  streamer.update(0, 0, 0)
  streamer.dispose()
  await flushMicrotasks()
  assert(requestSignal?.aborted, 'disposing the streamer aborts its active load')
  listEqual(attached, [], 'disposed active load never attaches a payload')
  listEqual(errors, [], 'disposed active load is not reported as a chunk failure')
}

async function run(): Promise<void> {
  verifyManifestBoundary()
  await verifyBoundedAssetFetch()
  verifyMissingChunkCoverage()
  await verifyBoundedDeterministicStreaming()
  await verifyBoundedAutomaticRetry()
  await verifyStreamFetchTimeout()
  await verifyStreamFetchAbort()
  await verifyDisposeDuringLoad()
  console.log('spatial streaming checks passed')
}

void run()
