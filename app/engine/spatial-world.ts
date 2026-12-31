import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import type { GLTFDocument, GLTFSceneNode } from 'three/addons/loaders/GLTFLoader.js'
import {
  fetchSpatialChunkBytes,
  parseSpatialChunkManifestJson,
  SpatialChunkStreamer,
  SPATIAL_MAX_CHUNK_ASSET_BYTES,
  SPATIAL_MAX_MANIFEST_JSON_CHARS,
  SPATIAL_MAX_RESIDENT_CHUNKS,
  type SpatialChunkDescriptor,
} from './spatial-streaming'
import { readGltfRootSiteHash } from './site-candidate'
import { setComparisonTint } from './site-comparison'

const DISTRICT_MANIFEST_URL = '/assets/district/campsite/spatial-chunks.v1.json'
const LOAD_RADIUS_METERS = 150
const RETAIN_RADIUS_METERS = 250
const UPDATE_INTERVAL_MS = 100
const MAX_RESIDENT_BYTES = 8 * 1024 * 1024
const MANIFEST_TIMEOUT_MS = 5000

interface DisposableResource {
  dispose(): void
}

interface SpatialChunkPayload {
  readonly root: GLTFSceneNode
  readonly geometries: Set<DisposableResource>
  readonly materials: Set<DisposableResource>
  readonly textures: Set<DisposableResource>
}

interface SpatialScene {
  add(object: GLTFSceneNode): void
  remove(object: GLTFSceneNode): void
}

export interface SpatialWorldHandle {
  update(x: number, z: number, nowMs: number): void
  readonly ready: Promise<void>
  status(): SpatialWorldSnapshot
  setDisplay(
    visible: boolean,
    tintColor?: number | null,
    depthOffset?: number,
    sourceColors?: Readonly<Record<string, number>>,
  ): void
  retryFailed(): void
  dispose(): void
}

export interface SpatialWorldSnapshot {
  readonly manifestState: 'loading' | 'ready' | 'failed'
  readonly hasActivePosition: boolean
  readonly activeChunkId: string | null
  readonly activeOwnerId: string | null
  readonly loadingChunkId: string | null
  readonly residentChunkIds: readonly string[]
  readonly failedChunkIds: readonly string[]
  readonly chunkErrors: readonly { id: string; message: string }[]
  readonly manifestError: string | null
}

export interface SpatialWorldOptions {
  readonly manifestUrl?: string
  readonly expectedSiteHash?: string
  readonly requireManifest?: boolean
  readonly initiallyVisible?: boolean
  readonly baseOwner?: {
    readonly id: string
    readonly bounds: {
      readonly minX: number
      readonly minZ: number
      readonly maxX: number
      readonly maxZ: number
    }
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isDisposableResource(value: unknown): value is DisposableResource & Record<string, unknown> {
  return isRecord(value) && typeof value.dispose === 'function'
}

function addTexture(value: unknown, textures: Set<DisposableResource>): void {
  if (isDisposableResource(value) && value.isTexture === true) {
    textures.add(value)
    return
  }
  if (Array.isArray(value)) {
    for (const entry of value) addTexture(entry, textures)
  }
}

function addMaterial(value: unknown, materials: Set<DisposableResource>, textures: Set<DisposableResource>): void {
  if (Array.isArray(value)) {
    for (const entry of value) addMaterial(entry, materials, textures)
    return
  }
  if (!isDisposableResource(value)) return
  materials.add(value)
  for (const entry of Object.values(value)) addTexture(entry, textures)
  const uniforms = value.uniforms
  if (!isRecord(uniforms)) return
  for (const uniform of Object.values(uniforms)) {
    addTexture(isRecord(uniform) && 'value' in uniform ? uniform.value : uniform, textures)
  }
}

function disposeResources(payload: SpatialChunkPayload): void {
  let failed = false
  let firstError: unknown
  for (const resource of [...payload.textures, ...payload.materials, ...payload.geometries]) {
    try {
      resource.dispose()
    } catch (error) {
      if (!failed) firstError = error
      failed = true
    }
  }
  if (failed) throw firstError
}

function createPayload(root: GLTFSceneNode): SpatialChunkPayload {
  const payload: SpatialChunkPayload = {
    root,
    geometries: new Set<DisposableResource>(),
    materials: new Set<DisposableResource>(),
    textures: new Set<DisposableResource>(),
  }
  try {
    root.traverse((node) => {
      if (isDisposableResource(node.geometry)) payload.geometries.add(node.geometry)
      addMaterial(node.material, payload.materials, payload.textures)
    })
  } catch (error) {
    disposeResources(payload)
    throw error
  }
  return payload
}

async function readManifestText(response: Response): Promise<string> {
  const contentLength = response.headers.get('content-length')
  if (contentLength !== null) {
    const length = Number(contentLength)
    if (Number.isFinite(length) && length > SPATIAL_MAX_MANIFEST_JSON_CHARS) {
      throw new Error('Spatial chunk manifest exceeds its size budget')
    }
  }
  if (!response.body) throw new Error('Spatial chunk manifest response has no stream')
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  const parts: string[] = []
  let received = 0
  try {
    while (true) {
      const result = await reader.read()
      if (result.done) break
      const block = result.value
      if (!block) continue
      received += block.byteLength
      if (received > SPATIAL_MAX_MANIFEST_JSON_CHARS) {
        try {
          await reader.cancel()
        } catch {
          void 0
        }
        throw new Error('Spatial chunk manifest exceeds its size budget')
      }
      parts.push(decoder.decode(block, { stream: true }))
    }
    parts.push(decoder.decode())
  } finally {
    reader.releaseLock()
  }
  return parts.join('')
}

function getScene(document: GLTFDocument): GLTFSceneNode | undefined {
  return document.scene ?? document.scenes?.[0]
}

function loadChunk(
  loader: GLTFLoader,
  chunk: SpatialChunkDescriptor,
  signal: AbortSignal,
  expectedSiteHash?: string,
): Promise<SpatialChunkPayload> {
  return fetchSpatialChunkBytes(chunk, signal).then(async (bytes) => {
    const document = await loader.parseAsync(bytes, chunk.url.slice(0, chunk.url.lastIndexOf('/') + 1))
    if (expectedSiteHash !== undefined && readGltfRootSiteHash(document) !== expectedSiteHash) {
      throw new Error(`Spatial chunk site_hash does not match candidate bundle: ${chunk.id}`)
    }
    const root = getScene(document)
    if (!root) throw new Error(`Empty spatial GLTF: ${chunk.id}`)
    return createPayload(root)
  })
}

export function createSpatialWorldHandle(
  scene: SpatialScene,
  options: SpatialWorldOptions = {},
): SpatialWorldHandle {
  const loader = new GLTFLoader()
  const manifestUrl = options.manifestUrl ?? DISTRICT_MANIFEST_URL
  const manifestController = new AbortController()
  let manifestTimeout: ReturnType<typeof setTimeout> | null = setTimeout(
    () => manifestController.abort(new Error(`Spatial chunk manifest request timed out: ${manifestUrl}`)),
    MANIFEST_TIMEOUT_MS,
  )
  let streamer: SpatialChunkStreamer<SpatialChunkPayload> | null = null
  let pendingX = 0
  let pendingZ = 0
  let pendingNowMs = 0
  let hasPendingPosition = false
  let disposed = false
  let visible = options.initiallyVisible ?? true
  let tintColor: number | null = null
  let tintDepthOffset = 0
  let tintSourceColors: Readonly<Record<string, number>> | undefined
  let activeX = 0
  let activeZ = 0
  let hasActivePosition = false
  let manifestState: SpatialWorldSnapshot['manifestState'] = 'loading'
  let manifestError: string | null = null
  const attachedRoots = new Set<GLTFSceneNode>()
  const chunkErrors = new Map<string, string>()

  const clearManifestTimeout = (): void => {
    if (manifestTimeout === null) return
    clearTimeout(manifestTimeout)
    manifestTimeout = null
  }

  const initialize = async (): Promise<void> => {
    try {
      const response = await fetch(manifestUrl, { signal: manifestController.signal })
      if (!response.ok) throw new Error(`Spatial chunk manifest request failed: ${response.status}`)
      const manifest = parseSpatialChunkManifestJson(await readManifestText(response))
      if (options.expectedSiteHash !== undefined && manifest.siteHash !== options.expectedSiteHash) {
        throw new Error('Spatial chunk manifest site_hash does not match candidate bundle')
      }
      if (disposed || manifestController.signal.aborted) return
      manifestState = 'ready'
      streamer = new SpatialChunkStreamer<SpatialChunkPayload>(manifest, {
        loadRadiusMeters: LOAD_RADIUS_METERS,
        retainRadiusMeters: RETAIN_RADIUS_METERS,
        updateIntervalMs: UPDATE_INTERVAL_MS,
        maxResidentChunks: SPATIAL_MAX_RESIDENT_CHUNKS,
        maxResidentBytes: MAX_RESIDENT_BYTES,
        maxChunkAssetBytes: SPATIAL_MAX_CHUNK_ASSET_BYTES,
        loadChunk: (chunk, signal) => loadChunk(loader, chunk, signal, options.expectedSiteHash),
        attachChunk: (chunk, payload) => {
          payload.root.visible = visible
          setComparisonTint(payload.root, tintColor, tintDepthOffset, tintSourceColors)
          scene.add(payload.root)
          attachedRoots.add(payload.root)
          chunkErrors.delete(chunk.id)
        },
        detachChunk: (_chunk, payload) => {
          scene.remove(payload.root)
          attachedRoots.delete(payload.root)
        },
        disposeChunk: disposeResources,
        onChunkError: (id, error) => {
          const message = error instanceof Error ? error.message : String(error)
          chunkErrors.set(id, message)
          console.error('Spatial chunk unavailable', id, error)
        },
      })
      if (hasPendingPosition) {
        streamer.update(pendingX, pendingZ, pendingNowMs)
        hasPendingPosition = false
      }
    } catch (error) {
      if (!disposed) {
        manifestState = 'failed'
        manifestError = error instanceof Error ? error.message : String(error)
        console.warn('Spatial streaming unavailable; continuing with Block 1 world', error)
        if (options.requireManifest) throw error
      }
    } finally {
      clearManifestTimeout()
    }
  }

  const ready = initialize()
  if (!options.requireManifest) void ready.catch(() => undefined)

  return {
    ready,
    update(x: number, z: number, nowMs: number): void {
      if (disposed || !Number.isFinite(x) || !Number.isFinite(z) || !Number.isFinite(nowMs)) return
      activeX = x
      activeZ = z
      hasActivePosition = true
      if (streamer) {
        streamer.update(x, z, nowMs)
        return
      }
      pendingX = x
      pendingZ = z
      pendingNowMs = nowMs
      hasPendingPosition = true
    },
    status(): SpatialWorldSnapshot {
      const activeChunkId = hasActivePosition ? streamer?.getActiveChunkId(activeX, activeZ) ?? null : null
      const baseOwner = options.baseOwner
      const activeOwnerId = activeChunkId ?? (
        hasActivePosition && baseOwner &&
        activeX >= baseOwner.bounds.minX && activeX <= baseOwner.bounds.maxX &&
        activeZ >= baseOwner.bounds.minZ && activeZ <= baseOwner.bounds.maxZ
          ? baseOwner.id
          : null
      )
      return {
        manifestState,
        hasActivePosition,
        activeChunkId,
        activeOwnerId,
        loadingChunkId: streamer?.getLoadingChunkId() ?? null,
        residentChunkIds: streamer?.getResidentChunkIds() ?? [],
        failedChunkIds: streamer?.getFailedChunkIds() ?? [],
        chunkErrors: Array.from(chunkErrors, ([id, message]) => ({ id, message })),
        manifestError,
      }
    },
    setDisplay(
      nextVisible: boolean,
      nextTintColor?: number | null,
      nextDepthOffset = 0,
      nextSourceColors?: Readonly<Record<string, number>>,
    ): void {
      visible = nextVisible
      if (nextTintColor !== undefined) tintColor = nextTintColor
      tintDepthOffset = nextDepthOffset
      tintSourceColors = nextSourceColors
      for (const root of attachedRoots) {
        root.visible = visible
        setComparisonTint(root, tintColor, tintDepthOffset, tintSourceColors)
      }
    },
    retryFailed(): void {
      streamer?.retryFailed()
    },
    dispose(): void {
      if (disposed) return
      disposed = true
      clearManifestTimeout()
      manifestController.abort()
      streamer?.dispose()
      streamer = null
      attachedRoots.clear()
      hasPendingPosition = false
    },
  }
}
