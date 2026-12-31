import { createSpatialWorldHandle } from './spatial-world'
import type { SpatialWorldHandle, SpatialWorldSnapshot } from './spatial-world'
import {
  CANDIDATE_LEGACY_WORLD_URL,
  RELEASE_SITE_CHUNKS_URL,
  RELEASE_SITE_WORLD_URL,
} from './site-candidate'
import { setComparisonTint } from './site-comparison'
import type { SiteGeometryView } from './site-comparison'

interface ComparisonScene {
  add(object: any): void
  remove(object: any): void
}

export interface SiteComparisonRuntimeOptions {
  readonly scene: ComparisonScene
  readonly candidateWorld: any
  readonly candidateSpatialWorld: SpatialWorldHandle
  readonly loadWorld: (url: string, useReleaseLightmaps?: boolean) => Promise<any>
  readonly makeFallbackWorld: () => any
  readonly setCandidateWorldVisible: (visible: boolean) => void
}

export interface SiteComparisonRuntimeSnapshot {
  readonly candidateRuntime: SpatialWorldSnapshot
  readonly currentRuntime: SpatialWorldSnapshot
  readonly currentWorldError: string | null
  readonly legacyStatus: string | null
}

const candidateColor = 0xf5a742
const currentColor = 0x40c9d4
const candidateSourceColors: Readonly<Record<string, number>> = Object.freeze({
  site_candidate_roads: candidateColor,
  district_site_roads: currentColor,
})
const currentSourceColors: Readonly<Record<string, number>> = Object.freeze({
  district_site_roads: currentColor,
  campsite_road_asphalt: currentColor,
  ground_and_road: currentColor,
  osm_site_roads: currentColor,
})

function emptySpatialStatus(): SpatialWorldSnapshot {
  return {
    manifestState: 'loading',
    hasActivePosition: false,
    activeChunkId: null,
    activeOwnerId: null,
    loadingChunkId: null,
    residentChunkIds: [],
    failedChunkIds: [],
    chunkErrors: [],
    manifestError: null,
  }
}

export function createSiteComparisonRuntime(options: SiteComparisonRuntimeOptions) {
  let view: SiteGeometryView = 'candidate'
  let currentWorld: any = null
  let legacyWorld: any = null
  let legacyFallback: any = null
  let currentHandle: SpatialWorldHandle | null = null
  let currentLoad: Promise<void> | null = null
  let legacyLoad: Promise<void> | null = null
  let currentWorldError: string | null = null
  let legacyStatus: string | null = null
  let disposed = false

  const apply = (): void => {
    if (disposed) return
    const difference = view === 'difference'
    const showCurrent = view === 'current' || difference
    const showLegacy = view === 'legacy'
    const showCandidate = view === 'candidate' || difference ||
      ((view === 'current' || view === 'legacy') && currentWorld === null && legacyWorld === null &&
        legacyFallback === null && currentWorldError === null && legacyStatus === null)

    options.setCandidateWorldVisible(showCandidate)
    if (options.candidateWorld) {
      options.candidateWorld.visible = showCandidate
      setComparisonTint(
        options.candidateWorld,
        difference ? candidateColor : null,
        -1,
        difference ? candidateSourceColors : undefined,
      )
    }
    if (currentWorld) {
      currentWorld.visible = showCurrent
      setComparisonTint(
        currentWorld,
        difference ? currentColor : null,
        1,
        difference ? currentSourceColors : undefined,
      )
    }
    if (legacyWorld) legacyWorld.visible = showLegacy
    if (legacyFallback) legacyFallback.visible = showLegacy
    options.candidateSpatialWorld.setDisplay(
      showCandidate,
      difference ? candidateColor : null,
      -1,
      difference ? candidateSourceColors : undefined,
    )
    currentHandle?.setDisplay(
      showCurrent,
      difference ? currentColor : null,
      1,
      difference ? currentSourceColors : undefined,
    )
  }

  const ensureCurrent = async (): Promise<void> => {
    if (disposed) return
    if (currentLoad === null) {
      currentLoad = (async () => {
        try {
          const world = await options.loadWorld(RELEASE_SITE_WORLD_URL, true)
          if (disposed) return
          if (!world) throw new Error('Current release GLB did not produce a scene')
          currentWorld = world
          options.scene.add(world)
        } catch (error) {
          currentWorldError = error instanceof Error ? error.message : String(error)
        }
      })()
    }
    if (currentHandle === null) {
      currentHandle = createSpatialWorldHandle(options.scene, {
        manifestUrl: RELEASE_SITE_CHUNKS_URL,
        initiallyVisible: false,
        baseOwner: {
          id: 'block1',
          bounds: { minX: -30, minZ: -90, maxX: 160, maxZ: 30 },
        },
      })
    }
    await Promise.all([currentLoad, currentHandle.ready])
    apply()
  }

  const ensureLegacy = async (): Promise<void> => {
    if (disposed || legacyWorld || legacyFallback) return
    if (legacyLoad) return legacyLoad
    legacyLoad = (async () => {
      try {
        const world = await options.loadWorld(CANDIDATE_LEGACY_WORLD_URL, false)
        if (disposed) return
        if (!world) throw new Error('Legacy GLB did not produce a scene')
        legacyWorld = world
        legacyStatus = 'Legacy view: historical Block 1 GLB.'
        options.scene.add(world)
      } catch {
        if (disposed) return
        try {
          legacyFallback = options.makeFallbackWorld()
        } catch {
          legacyFallback = null
        }
        if (legacyFallback) options.scene.add(legacyFallback)
        legacyStatus = legacyFallback
          ? 'Historical legacy GLB unavailable; showing a procedural fallback.'
          : 'Historical legacy GLB and procedural fallback are unavailable.'
      }
    })()
    await legacyLoad
    apply()
  }

  apply()

  return {
    async setView(nextView: SiteGeometryView): Promise<void> {
      if (disposed) return
      view = nextView
      apply()
      if (view === 'current' || view === 'difference') await ensureCurrent()
      if (view === 'legacy') await ensureLegacy()
      apply()
    },
    update(x: number, z: number, nowMs: number): void {
      if (disposed) return
      options.candidateSpatialWorld.update(x, z, nowMs)
      if (view === 'current' || view === 'difference') currentHandle?.update(x, z, nowMs)
    },
    snapshot(): SiteComparisonRuntimeSnapshot {
      return {
        candidateRuntime: options.candidateSpatialWorld.status(),
        currentRuntime: currentHandle?.status() ?? emptySpatialStatus(),
        currentWorldError,
        legacyStatus,
      }
    },
    retryCandidateChunks(): void {
      options.candidateSpatialWorld.retryFailed()
    },
    dispose(): void {
      if (disposed) return
      disposed = true
      options.candidateSpatialWorld.dispose()
      currentHandle?.dispose()
      currentHandle = null
      for (const world of [currentWorld, legacyWorld, legacyFallback]) {
        if (world?.parent) options.scene.remove(world)
      }
      currentWorld = null
      legacyWorld = null
      legacyFallback = null
    },
  }
}
