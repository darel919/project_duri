<template>
  <div id="pd-game" :data-pd-input-mode="inputMode" :data-pd-state="hud.bossPhase">
    <canvas id="pd-canvas" ref="canvasRef"></canvas>
    <ClientOnly>
      <div v-if="spriteSvg" class="pd-sprite-holder" v-html="spriteSvg"></div>
    </ClientOnly>
    <div v-if="debugEnabled" id="pd-debug" ref="debugRef" class="pd-debug"></div>
    <SiteComparisonPanel
      v-if="candidateMode"
      :view="siteGeometryView"
      :site-hash="candidateSiteHash"
      :ledger="candidateLedger"
      :ledger-error="candidateLedgerError"
      :candidate-error="candidateLoadError"
      :current-world-error="siteComparisonStatus.currentWorldError"
      :legacy-status="siteComparisonStatus.legacyStatus"
      :candidate-runtime="siteComparisonStatus.candidateRuntime"
      :current-runtime="siteComparisonStatus.currentRuntime"
      @view-change="changeSiteGeometryView"
      @retry-failed="retryCandidateChunks"
    />

    <GameHud
      v-if="started"
      :hud="hud"
      :meta="meta"
      :strings="STRINGS"
      :input-mode="inputMode"
      :show-hints="showHints"
      :stamina-max="staminaMax"
      :input-locked="shopOpen || pauseOpen || rotateGuard || contextLost"
      @button="onButton"
      @pause="openPause"
    />

    <div v-if="loading" class="pd-overlay" aria-busy="true">
      <h1 class="pd-title">{{ STRINGS.title }}</h1>
      <div
        class="pd-load-bar"
        role="progressbar"
        :aria-label="STRINGS.loading"
        aria-valuemin="0"
        aria-valuemax="100"
        :aria-valuenow="Math.round(loadPct)"
      >
        <div class="pd-load-fill" :style="{ width: loadPct + '%' }"></div>
      </div>
      <div class="pd-load-label" role="status" aria-live="polite">{{ loadLabel }}</div>
      <button v-if="loadFailed" type="button" class="pd-reload-btn" @click="reloadGame">
        {{ STRINGS.reloadGame }}
      </button>
      <p v-if="candidateMode && loadFailed && loadErrorDetail" class="pd-load-error-detail" role="alert">{{ loadErrorDetail }}</p>
    </div>

    <div v-if="!started && !loading" class="pd-overlay">
      <h1 class="pd-title">{{ STRINGS.title }}</h1>
      <button type="button" class="pd-play-btn" @click="startGame">{{ STRINGS.play }}</button>
    </div>

    <div v-if="victory" class="pd-victory" aria-labelledby="pd-victory-title">
      <h2 id="pd-victory-title" class="pd-victory-title" aria-live="polite" aria-atomic="true">
        {{ STRINGS.victoryTitle }}
      </h2>
      <span class="pd-pill pd-pill-amber pd-tabular">{{ STRINGS.victoryReward }}</span>
      <div>{{ STRINGS.freeSkate }}</div>
      <button type="button" class="pd-play-btn" @click="dismissVictory">
        {{ STRINGS.keepExploring }}
      </button>
    </div>

    <ShopModal
      :open="shopOpen"
      :coins="hud.banked"
      :upgrades-mask="meta.upgradesMask"
      :strings="STRINGS"
      @buy="buyUpgrade"
      @close="closeShop"
    />

    <PauseModal
      :open="pauseOpen"
      :graphics-mode="saveState.graphicsMode"
      :audio-enabled="saveState.audioEnabled"
      :strings="STRINGS"
      @resume="closePause"
      @toggle-graphics="toggleGraphics"
      @toggle-audio="toggleAudio"
      @reset="resetAll"
    />

    <div v-if="contextLost" class="pd-overlay">
      <div role="alert" aria-live="assertive">{{ STRINGS.contextLost }}</div>
      <button type="button" class="pd-reload-btn" @click="reloadGame">
        {{ STRINGS.reloadGame }}
      </button>
    </div>

    <div v-if="rotateGuard" class="pd-rotate-guard" role="alert" aria-live="assertive">
      <svg class="pd-rotate-icon" aria-hidden="true"><use href="#icon-rotate" /></svg>
      <div>{{ STRINGS.rotateGuard }}</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref } from 'vue'
import { initSim } from '../engine/bridge'
import type { SimBridge } from '../engine/bridge'
import { createDefaultSave, loadSave, resetSaveStorage, writeSave } from '../engine/save'
import type { SaveState } from '../engine/save'
import { createRenderer } from '../engine/renderer'
import { loadBlock1Assets } from '../engine/assets'
import { WorldSync } from '../engine/sync'
import { createSpatialWorldHandle } from '../engine/spatial-world'
import type { SpatialWorldSnapshot } from '../engine/spatial-world'
import { RELEASE_SITE_WASM_URL, loadCandidateSiteLedger, loadCandidateSiteManifest } from '../engine/site-candidate'
import type { CandidateSiteManifest, SiteLedgerReport } from '../engine/site-candidate'
import type { SiteGeometryView } from '../engine/site-comparison'
import { createSiteComparisonRuntime } from '../engine/site-comparison-runtime'
import type { SiteComparisonRuntimeSnapshot } from '../engine/site-comparison-runtime'
import { createPointerController } from '../engine/pointer'
import { createLoop } from '../engine/loop'
import { GameAudio } from '../engine/audio'
import { createDebugOverlay, createDebugTimingRecorder } from '../engine/debug'
import type { DebugTimingRecorder } from '../engine/debug'
import { STRINGS } from '../utils/strings'
import GameHud from '../components/GameHud.vue'
import SiteComparisonPanel from '../components/SiteComparisonPanel.vue'
import type { HudView, MetaView } from '../components/GameHud.vue'
import ShopModal from '../components/ShopModal.vue'
import PauseModal from '../components/PauseModal.vue'
import '../assets/css/hud.css'
/* @ts-ignore */
import spriteRaw from '../assets/icons/hud-sprite.svg?raw'

const spriteSvg = ref<string>(typeof spriteRaw === 'string' ? spriteRaw : '')
const canvasRef = ref<HTMLCanvasElement | null>(null)
const debugRef = ref<HTMLElement | null>(null)
const loading = ref(true)
const loadFailed = ref(false)
const loadErrorDetail = ref('')
const loadPct = ref(0)
const loadLabel = ref<string>(STRINGS.loading)
const started = ref(false)
const inputMode = ref<'touch' | 'kbm'>('kbm')
const showHints = ref(true)
const shopOpen = ref(false)
const pauseOpen = ref(false)
const rotateGuard = ref(false)
const contextLost = ref(false)
const victory = ref(false)
const victoryDismissed = ref(false)
const debugEnabled = ref(false)
const candidateMode = ref(false)
const siteGeometryView = ref<SiteGeometryView>('candidate')
const candidateSiteHash = ref('')
const candidateLedger = ref<SiteLedgerReport | null>(null)
const candidateLedgerError = ref<string | null>(null)
const candidateLoadError = ref<string | null>(null)
const emptySpatialWorldStatus: SpatialWorldSnapshot = {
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
const siteComparisonStatus = ref<SiteComparisonRuntimeSnapshot>({
  candidateRuntime: emptySpatialWorldStatus,
  currentRuntime: emptySpatialWorldStatus,
  currentWorldError: null,
  legacyStatus: null,
})
let debugTimingRecorder: DebugTimingRecorder | null = null
const saveState = ref<SaveState>(loadSave())

const hud = reactive<HudView>({
  banked: 0,
  totalBanked: 0,
  carried: 0,
  hp: 100,
  stamina: 100,
  contextId: 0,
  bossPhase: 0,
  stateFlags: 0,
  toolId: 0,
  toolCdRatio: 0,
  compassRad: 0,
  compassDist: 0,
  bossHpRatio: 0,
})

const meta = reactive<MetaView>({
  upgradesMask: 0,
  bountiesCleared: 0,
  retreatSec: 0,
  secondaryId: 0,
  dropTimerS: 0,
  secCompassRad: 0,
  secCompassDist: 0,
  bossWindupRatio: 0,
  activeMonkeys: 0,
})

const staminaMax = computed(() => ((meta.upgradesMask & 16) !== 0 ? 150 : 100))

let bridge: SimBridge | null = null
let rendererHandle: any = null
let syncHandle: any = null
let spatialWorldHandle: ReturnType<typeof createSpatialWorldHandle> | null = null
let siteComparisonRuntime: ReturnType<typeof createSiteComparisonRuntime> | null = null
let candidateSiteManifest: CandidateSiteManifest | null = null
let siteStatusPollMs = 0
let audioHandle: any = null
let pointerHandle: any = null
let loopHandle: any = null
let debugHandle: any = null
let inputWriter: any = null
let lastPollMs = 0
let lastFrameMs = 0
let fpsEma = 60
let rotateQuery: MediaQueryList | null = null
let lastHpForHaptics: number | null = null
let pendingSaveWrite: SaveState | null = null
let saveWriteTimer: ReturnType<typeof setTimeout> | null = null
let sprintHeld = false

function buzz(ms: number): void {
  try {
    navigator.vibrate?.(ms)
  } catch {
    /* vibration unavailable */
  }
}

function writeFlags(): void {
  if (!bridge) return
  let composed = 0
  if (inputMode.value === 'touch') composed |= 1
  if (pauseOpen.value || !started.value || contextLost.value) composed |= 2
  if (shopOpen.value) composed |= 4
  if (inputMode.value === 'kbm' && sprintHeld) composed |= 8
  if (rotateGuard.value) composed |= 16
  if (saveState.value.graphicsMode === 'low') composed |= 32
  bridge.input.setUint32(20, composed >>> 0, true)
}

function makeWriter(activeBridge: SimBridge): any {
  return {
    setMove(x: number, y: number): void {
      activeBridge.input.setFloat32(0, x, true)
      activeBridge.input.setFloat32(4, y, true)
    },
    addLook(dx: number, dy: number): void {
      const nextX = activeBridge.input.getFloat32(8, true) + dx
      const nextY = activeBridge.input.getFloat32(12, true) + dy
      if (Number.isFinite(nextX)) activeBridge.input.setFloat32(8, nextX, true)
      if (Number.isFinite(nextY)) activeBridge.input.setFloat32(12, nextY, true)
    },
    setButton(bit: number, down: boolean): void {
      const current = activeBridge.input.getUint32(16, true)
      const next = down ? current | (1 << bit) : current & ~(1 << bit)
      activeBridge.input.setUint32(16, next >>> 0, true)
    },
    setSprint(down: boolean): void {
      sprintHeld = down
    },
    clearAll(): void {
      activeBridge.input.setFloat32(0, 0, true)
      activeBridge.input.setFloat32(4, 0, true)
      activeBridge.input.setFloat32(8, 0, true)
      activeBridge.input.setFloat32(12, 0, true)
      activeBridge.input.setUint32(16, 0, true)
      sprintHeld = false
    },
  }
}

function queueSaveWrite(snapshot: SaveState): void {
  if (candidateMode.value) {
    pendingSaveWrite = null
    return
  }
  pendingSaveWrite = { ...snapshot }
  if (saveWriteTimer !== null) return
  saveWriteTimer = setTimeout(() => {
    saveWriteTimer = null
    const pending = pendingSaveWrite
    pendingSaveWrite = null
    if (pending) writeSave(pending)
  }, 0)
}

function flushPendingSaveWrite(): void {
  if (saveWriteTimer !== null) clearTimeout(saveWriteTimer)
  saveWriteTimer = null
  const pending = pendingSaveWrite
  pendingSaveWrite = null
  if (pending && !candidateMode.value) writeSave(pending)
}

function cancelPendingSaveWrite(): void {
  if (saveWriteTimer !== null) clearTimeout(saveWriteTimer)
  saveWriteTimer = null
  pendingSaveWrite = null
}

function persistSave(): void {
  if (!bridge) return
  const routeCursor = bridge.getRouteCursor()
  saveState.value = {
    ...saveState.value,
    coinsBanked: hud.banked >>> 0,
    coinsTotalBanked: bridge.getTotalBanked() >>> 0,
    upgradesMask: meta.upgradesMask >>> 0,
    bountiesCleared: meta.bountiesCleared,
    bossDefeated: saveState.value.bossDefeated || hud.bossPhase === 99,
    routeCursor: routeCursor ?? saveState.value.routeCursor,
  }
  queueSaveWrite(saveState.value)
}

function pollHud(): void {
  if (!bridge) return
  bridge.ensureViews()
  const hudView = bridge.hud
  const metaView = bridge.meta
  hud.banked = hudView.getUint32(0, true)
  hud.carried = hudView.getUint32(4, true)
  hud.hp = hudView.getFloat32(8, true)
  if (lastHpForHaptics !== null && hud.hp < lastHpForHaptics) buzz(12)
  lastHpForHaptics = hud.hp
  hud.stamina = hudView.getFloat32(12, true)
  hud.bossHpRatio = hudView.getFloat32(16, true)
  hud.compassRad = hudView.getFloat32(20, true)
  hud.compassDist = hudView.getFloat32(24, true)
  hud.contextId = hudView.getUint8(28)
  hud.bossPhase = hudView.getUint8(29)
  hud.stateFlags = hudView.getUint8(30)
  hud.toolId = hudView.getUint8(31)
  hud.toolCdRatio = hudView.getFloat32(32, true)
  hud.totalBanked = bridge.getTotalBanked()
  meta.upgradesMask = metaView.getUint32(0, true)
  meta.bountiesCleared = metaView.getUint8(4)
  meta.activeMonkeys = metaView.getUint8(5)
  meta.retreatSec = metaView.getUint8(6)
  meta.secondaryId = metaView.getUint8(7)
  meta.dropTimerS = metaView.getFloat32(8, true)
  meta.bossWindupRatio = metaView.getFloat32(12, true)
  meta.secCompassRad = metaView.getFloat32(16, true)
  meta.secCompassDist = metaView.getFloat32(20, true)

  const routeCursor = bridge.getRouteCursor()
  if (routeCursor && (
    routeCursor.segmentIndex !== saveState.value.routeCursor.segmentIndex
    || routeCursor.fraction !== saveState.value.routeCursor.fraction
  )) {
    saveState.value = { ...saveState.value, routeCursor }
    queueSaveWrite(saveState.value)
  }

  if (hud.bossPhase === 99 && !saveState.value.bossDefeated && !victoryDismissed.value) {
    victory.value = true
  }

  const transforms = bridge.transforms

  if (debugHandle && rendererHandle && transforms && transforms.length >= 3) {
    let draws = 0
    let tris = 0
    try {
      const renderer = rendererHandle.renderer
      const renderInfo = renderer?.info?.render
      if (typeof renderInfo?.drawCalls === 'number') draws = renderInfo.drawCalls
      else if (renderer?.isWebGLRenderer === true) draws = renderInfo?.calls ?? 0
      tris = renderInfo?.triangles ?? 0
    } catch {
      /* info unavailable */
    }
    const px = transforms[0] ?? 0
    const pz = transforms[2] ?? 0
    try {
      debugHandle.update({
        fps: Math.round(fpsEma),
        ms: fpsEma > 0 ? Math.round(1000 / fpsEma) : 0,
        draws,
        tris,
        dpr: rendererHandle.renderer?.getPixelRatio?.() ?? 1,
        x: px,
        z: pz,
        distCourt: Math.hypot(px - 127.2, pz + 57.8),
        monkeys: meta.activeMonkeys,
        backend: rendererHandle.backend ?? 'webgl2',
        bossPhase: hud.bossPhase,
        safe: (hud.stateFlags & 1) !== 0,
        locked: (hud.stateFlags & 2) !== 0,
      })
    } catch {
      /* debug overlay unavailable */
    }
  }
}

function handleFlags(flags: number): void {
  if (!bridge) return
  if ((flags & 2) !== 0) {
    pollHud()
    persistSave()
  }
  if ((flags & 4) !== 0 && !shopOpen.value) {
    clearInput()
    shopOpen.value = true
    buzz(12)
  }
  const now = performance.now()
  if (now - lastPollMs >= 100) {
    pollHud()
    lastPollMs = now
  }
}

function onButton(bit: number, down: boolean): void {
  if (shopOpen.value || pauseOpen.value) return
  inputWriter?.setButton?.(bit, down)
  if (bit === 3 && down) buzz(12)
}

function clearInput(): void {
  if (pointerHandle) pointerHandle.clear?.()
  else inputWriter?.clearAll?.()
}

function ensurePointer(): void {
  if (!bridge || pointerHandle || !inputWriter) return
  const stickZone = document.getElementById('pd-stick-zone')
  const lookZone = document.getElementById('pd-look-zone')
  const ring = document.getElementById('pd-stick-ring')
  const nub = document.getElementById('pd-stick-nub')
  if (!stickZone || !lookZone || !ring || !nub) return
  pointerHandle = createPointerController({
    stickZone,
    lookZone,
    ring,
    nub,
    writer: inputWriter,
    canvas: canvasRef.value || undefined,
    onFirstMove: () => {
      showHints.value = false
    },
    onModeChange: (mode?: unknown) => {
      if (mode === 'touch' || mode === 'kbm') inputMode.value = mode
    },
    onPauseKey: () => {
      openPause()
    },
  })
}

async function startGame(): Promise<void> {
  try {
    audioHandle?.unlock?.()
  } catch {
    /* audio unlock unavailable */
  }
  try {
    audioHandle?.resume?.()
  } catch {
    /* audio resume unavailable */
  }
  started.value = true
  await nextTick()
  ensurePointer()
  pollHud()
}

function openPause(): void {
  if (!started.value || shopOpen.value) return
  pauseOpen.value = !pauseOpen.value
  clearInput()
}

function closePause(): void {
  pauseOpen.value = false
  clearInput()
}

function closeShop(): void {
  shopOpen.value = false
  clearInput()
}

function buyUpgrade(bit: number): void {
  if (!bridge) return
  if (bridge.buyUpgrade(bit) === 1) {
    pollHud()
    persistSave()
  }
}

function dismissVictory(): void {
  victory.value = false
  victoryDismissed.value = true
}

function toggleAudio(): void {
  saveState.value = { ...saveState.value, audioEnabled: !saveState.value.audioEnabled }
  try {
    audioHandle?.setEnabled?.(saveState.value.audioEnabled)
  } catch {
    /* audio toggle unavailable */
  }
  queueSaveWrite(saveState.value)
}

function toggleGraphics(): void {
  const nextMode = saveState.value.graphicsMode === 'low' ? 'auto' : 'low'
  saveState.value = { ...saveState.value, graphicsMode: nextMode }
  try {
    rendererHandle?.setGraphicsMode?.(nextMode)
  } catch {
    /* graphics toggle unavailable */
  }
  try {
    rendererHandle?.resize?.()
  } catch {
    /* resize unavailable */
  }
  queueSaveWrite(saveState.value)
}

function resetAll(): void {
  if (!bridge) return
  cancelPendingSaveWrite()
  bridge.resetSave()
  if (candidateMode.value) {
    saveState.value = createDefaultSave()
  } else {
    resetSaveStorage()
    saveState.value = loadSave()
  }
  bridge.applySave(saveState.value)
  try {
    rendererHandle?.setGraphicsMode?.(saveState.value.graphicsMode)
  } catch {
    /* graphics reset unavailable */
  }
  try {
    audioHandle?.setEnabled?.(saveState.value.audioEnabled)
  } catch {
    /* audio reset unavailable */
  }
  shopOpen.value = false
  pauseOpen.value = false
  victory.value = false
  victoryDismissed.value = false
  clearInput()
  pollHud()
}

function reloadGame(): void {
  window.location.reload()
}

function applyRotate(): void {
  rotateGuard.value = rotateQuery ? rotateQuery.matches : false
  if (rotateGuard.value) clearInput()
}

function onAnyPointerDown(event: PointerEvent): void {
  if (event.pointerType === 'mouse') inputMode.value = 'kbm'
  else if (event.pointerType === 'touch' || event.pointerType === 'pen') inputMode.value = 'touch'
  try {
    audioHandle?.resume?.()
  } catch {
    /* audio resume unavailable */
  }
}

function onVisibilityChange(): void {
  if (document.visibilityState === 'hidden') {
    clearInput()
    flushPendingSaveWrite()
  }
}

function onResize(): void {
  applyRotate()
  try {
    rendererHandle?.resize?.()
  } catch {
    /* resize unavailable */
  }
}

function refreshSiteComparisonStatus(): void {
  if (siteComparisonRuntime) siteComparisonStatus.value = siteComparisonRuntime.snapshot()
}

async function changeSiteGeometryView(view: SiteGeometryView): Promise<void> {
  if (!candidateMode.value) return
  siteGeometryView.value = view
  await siteComparisonRuntime?.setView(view)
  refreshSiteComparisonStatus()
}

function retryCandidateChunks(): void {
  siteComparisonRuntime?.retryCandidateChunks()
  refreshSiteComparisonStatus()
}

async function boot(): Promise<void> {
  try {
    loadLabel.value = STRINGS.loading
    candidateLoadError.value = null
    candidateSiteManifest = candidateMode.value ? await loadCandidateSiteManifest() : null
    if (candidateSiteManifest) {
      saveState.value = {
        ...createDefaultSave(),
        graphicsMode: saveState.value.graphicsMode,
        audioEnabled: saveState.value.audioEnabled,
      }
      candidateSiteHash.value = candidateSiteManifest.siteHash
      void loadCandidateSiteLedger(candidateSiteManifest.ledgerUrl, candidateSiteManifest.siteHash).then(
        (ledger) => {
          candidateLedger.value = ledger
          candidateLedgerError.value = null
        },
        (error: unknown) => {
          candidateLedgerError.value = error instanceof Error ? error.message : String(error)
        },
      )
      bridge = await initSim(candidateSiteManifest.wasmUrl, {
        candidateSiteId: 1,
        expectedSiteHash: candidateSiteManifest.siteHash,
      })
      if (bridge.siteHash !== candidateSiteManifest.siteHash) {
        throw new Error('Candidate WASM site hash does not match the candidate manifest')
      }
    } else {
      bridge = await initSim(RELEASE_SITE_WASM_URL)
    }
    bridge.applySave(saveState.value)
    const canvas = canvasRef.value
    if (!canvas) throw new Error('Game canvas is missing.')
    const timingRecorder = debugTimingRecorder
    rendererHandle = await createRenderer(canvas, {
      graphicsMode: saveState.value.graphicsMode,
      enableGpuTiming: timingRecorder !== null,
      onGpuTimingSample: timingRecorder ? (durationMs: number) => timingRecorder.recordGpu(durationMs) : undefined,
      onContextLost: () => {
        contextLost.value = true
        clearInput()
      },
    })
    const assets = await loadBlock1Assets((label: string, pct: number) => {
      loadLabel.value = label || STRINGS.loading
      loadPct.value = Math.max(0, Math.min(100, Math.round(pct)))
    }, rendererHandle.renderer, candidateSiteManifest
      ? {
          worldUrl: candidateSiteManifest.worldUrl,
          worldSiteHash: candidateSiteManifest.siteHash,
          requireWorld: true,
        }
      : {})
    loadPct.value = 85

    try {
      const envTex = assets.envTex
      if (envTex && typeof rendererHandle.envSet === 'function') {
        rendererHandle.envSet(envTex)
      } else if (envTex && rendererHandle.scene) {
        /* 302 = EquirectangularReflectionMapping */
        envTex.mapping = 302
        rendererHandle.scene.environment = envTex
      }
    } catch {
      /* environment texture unavailable */
    }

    syncHandle = new WorldSync(rendererHandle, assets)
    if (candidateSiteManifest) {
      const candidateSpatialWorld = createSpatialWorldHandle(rendererHandle.scene, {
        manifestUrl: candidateSiteManifest.chunkManifestUrl,
        expectedSiteHash: candidateSiteManifest.siteHash,
        requireManifest: true,
        initiallyVisible: true,
        baseOwner: {
          id: 'block1',
          bounds: { minX: -30, minZ: -90, maxX: 160, maxZ: 30 },
        },
      })
      await candidateSpatialWorld.ready
      siteComparisonRuntime = createSiteComparisonRuntime({
        scene: rendererHandle.scene,
        candidateWorld: assets.world,
        candidateSpatialWorld,
        loadWorld: assets.loadComparisonWorld,
        makeFallbackWorld: assets.makeFallbackWorld,
        setCandidateWorldVisible: (visible) => syncHandle?.setWorldVisible?.(visible),
      })
      await siteComparisonRuntime.setView(siteGeometryView.value)
      refreshSiteComparisonStatus()
    } else {
      spatialWorldHandle = createSpatialWorldHandle(rendererHandle.scene)
    }

    audioHandle = new GameAudio()
    try {
      audioHandle.setEnabled?.(saveState.value.audioEnabled)
    } catch {
      /* audio enable unavailable */
    }
    try {
      await audioHandle.loadAll()
    } catch (error) {
      console.error(error)
    }

    inputWriter = makeWriter(bridge)
    await nextTick()
    if (debugEnabled.value && debugRef.value) {
      try {
        debugHandle = createDebugOverlay(
          debugRef.value,
          timingRecorder
            ? () => timingRecorder.snapshot(rendererHandle?.gpuTimingStatus ?? 'unsupported')
            : undefined,
        )
      } catch {
        /* debug overlay unavailable */
      }
    }

    loopHandle = createLoop({
      step: (dt: number) => {
        writeFlags()
        return bridge ? bridge.step(dt) : 0
      },
      sync: (now: number) => {
        if (!bridge) return
        syncHandle?.sync?.(bridge, now)
        try {
          const transforms = bridge.transforms
          if (!transforms || transforms.length < 14) return
          if (candidateMode.value) {
            siteComparisonRuntime?.update(transforms[0] ?? 0, transforms[2] ?? 0, now)
          } else {
            spatialWorldHandle?.update(transforms[0] ?? 0, transforms[2] ?? 0, now)
          }
          audioHandle?.setListenerTransform?.(
            transforms[8] ?? 0,
            transforms[9] ?? 0,
            transforms[10] ?? 0,
            transforms[11] ?? 0,
            transforms[12] ?? 0,
            transforms[13] ?? 0,
          )
        } catch {
          /* audio listener unavailable */
        }
      },
      render: () => {
        rendererHandle?.render?.()
      },
      onFlags: (flags: number) => {
        handleFlags(flags)
      },
      onFrame: () => {
        const now = performance.now()
        if (lastFrameMs > 0) {
          const delta = now - lastFrameMs
          if (delta > 0) fpsEma = fpsEma * 0.9 + (1000 / delta) * 0.1
        }
        lastFrameMs = now
        if (now - lastPollMs >= 100) {
          pollHud()
          lastPollMs = now
        }
        if (candidateMode.value && now - siteStatusPollMs >= 500) {
          refreshSiteComparisonStatus()
          siteStatusPollMs = now
        }
        bridge?.drainSfx?.((event: { id: number; x: number; y: number; z: number }) => {
          try {
            audioHandle?.play?.(event.id, event.x, event.y, event.z)
          } catch {
            /* sfx playback unavailable */
          }
        })
      },
      onTiming: timingRecorder ? (sample) => timingRecorder.recordFrame(sample) : undefined,
      applyDpr: (dpr: number) => {
        try {
          rendererHandle?.renderer?.setPixelRatio?.(dpr)
        } catch {
          /* pixel ratio unavailable */
        }
      },
      onQualityTier: (tier: number) => {
        try {
          rendererHandle?.applyAutoQuality?.(tier)
        } catch {
          /* quality tier unavailable */
        }
      },
      graphicsMode: () => saveState.value.graphicsMode,
    })

    loadLabel.value = STRINGS.warming
    loadPct.value = 92
    const warmObjects: any[] = []
    if (assets.world) warmObjects.push(assets.world)
    if (assets.player) warmObjects.push(assets.player)
    if (assets.monkey) warmObjects.push(assets.monkey)
    if (assets.boss) warmObjects.push(assets.boss)
    if (assets.props) {
      for (const prop of Object.values(assets.props)) {
        if (prop) warmObjects.push(prop)
      }
    }
    if (assets.envTex) warmObjects.push(assets.envTex)
    if (!assets.world && typeof assets.makeFallbackWorld === 'function') {
      try {
        const fallback = assets.makeFallbackWorld()
        if (fallback) warmObjects.push(fallback)
      } catch {
        /* fallback world unavailable */
      }
    }
    await rendererHandle.warmup(warmObjects)
    loadPct.value = 100
    loopHandle.start()
    loading.value = false
    pollHud()
  } catch (error) {
    console.error(error)
    loadFailed.value = true
    loadLabel.value = STRINGS.loadFailed
    loadErrorDetail.value = error instanceof Error ? error.message : String(error)
    if (candidateMode.value) candidateLoadError.value = loadErrorDetail.value
  }
}

onMounted(() => {
  if (typeof window === 'undefined') return
  try {
    inputMode.value = window.matchMedia('(pointer: coarse)').matches ? 'touch' : 'kbm'
  } catch {
    inputMode.value = 'kbm'
  }
  saveState.value = loadSave()
  const query = new URLSearchParams(window.location.search)
  debugEnabled.value = query.get('debug') === '1'
  candidateMode.value = query.get('site') === 'candidate'
  if (candidateMode.value) siteGeometryView.value = 'candidate'
  debugTimingRecorder = debugEnabled.value && query.get('timing') === '1' ? createDebugTimingRecorder() : null
  rotateQuery = window.matchMedia('(orientation: portrait) and (pointer: coarse)')
  applyRotate()
  rotateQuery.addEventListener('change', applyRotate)
  window.addEventListener('resize', onResize)
  window.addEventListener('pointerdown', onAnyPointerDown)
  window.addEventListener('pagehide', flushPendingSaveWrite)
  document.addEventListener('visibilitychange', onVisibilityChange)
  void boot()
})

onUnmounted(() => {
  try {
    loopHandle?.stop?.()
  } catch {
    /* loop stop unavailable */
  }
  flushPendingSaveWrite()
  try {
    pointerHandle?.destroy?.()
  } catch {
    /* pointer destroy unavailable */
  }
  window.removeEventListener('resize', onResize)
  window.removeEventListener('pointerdown', onAnyPointerDown)
  window.removeEventListener('pagehide', flushPendingSaveWrite)
  document.removeEventListener('visibilitychange', onVisibilityChange)
  if (rotateQuery) rotateQuery.removeEventListener('change', applyRotate)
  spatialWorldHandle?.dispose()
  spatialWorldHandle = null
  siteComparisonRuntime?.dispose()
  siteComparisonRuntime = null
  try {
    syncHandle?.dispose?.()
  } catch {
    /* sync dispose unavailable */
  }
  try {
    debugHandle?.destroy?.()
  } catch {
    /* debug destroy unavailable */
  }
  try {
    audioHandle?.dispose?.()
  } catch {
    /* audio dispose unavailable */
  }
  try {
    rendererHandle?.dispose?.()
  } catch {
    /* renderer dispose unavailable */
  }
})
</script>
