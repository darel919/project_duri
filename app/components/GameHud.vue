<template>
  <div id="pd-stick-zone" aria-hidden="true"></div>
  <div id="pd-look-zone" aria-hidden="true"></div>
  <div id="pd-stick-ring" class="pd-touch-only" aria-hidden="true"></div>
  <div id="pd-stick-nub" class="pd-touch-only" aria-hidden="true"></div>

  <div class="pd-top-strip">
    <div class="pd-top-left">
      <span class="pd-pill" role="img" :aria-label="strings.bankedCoins + ': ' + hud.banked">
        <svg class="pd-icon" aria-hidden="true"><use href="#icon-coin" /></svg>
        <span class="pd-tabular">{{ hud.banked }}</span>
      </span>
      <span
        v-if="hud.carried > 0"
        class="pd-pill pd-pill-amber"
        :class="{ 'pd-carried-pulse': carriedPulse }"
        role="img"
        :aria-label="strings.carriedCoins + ': ' + hud.carried"
      >
        <svg class="pd-icon" aria-hidden="true"><use href="#icon-crate" /></svg>
        <span class="pd-tabular">{{ hud.carried }}</span>
      </span>
    </div>
    <div class="pd-top-center">
      <div class="pd-bar-row">
        <svg class="pd-icon" aria-hidden="true"><use href="#icon-hp" /></svg>
        <div
          class="pd-bar"
          role="progressbar"
          :aria-label="strings.health"
          aria-valuemin="0"
          aria-valuemax="100"
          :aria-valuenow="Math.round(hpPct)"
        >
          <div class="pd-bar-fill pd-hp-fill" :style="{ width: hpPct + '%' }"></div>
        </div>
      </div>
      <div class="pd-bar-row">
        <svg class="pd-icon" aria-hidden="true"><use href="#icon-stamina" /></svg>
        <div
          class="pd-bar"
          role="progressbar"
          :aria-label="strings.staminaLabel"
          aria-valuemin="0"
          aria-valuemax="100"
          :aria-valuenow="Math.round(staminaPct)"
        >
          <div class="pd-bar-fill pd-stamina-fill" :style="{ width: staminaPct + '%' }"></div>
        </div>
      </div>
    </div>
    <div class="pd-top-right">
      <button type="button" class="pd-icon-btn" :aria-label="strings.pause" @pointerdown="onPause">
        <svg class="pd-icon" aria-hidden="true"><use href="#icon-pause" /></svg>
      </button>
    </div>
  </div>

  <div v-if="bossActive" class="pd-boss-header">
    <div class="pd-boss-name">{{ strings.giantMacaque }}</div>
    <span class="pd-pill pd-shop-locked">{{ strings.shopLocked }}</span>
    <div
      class="pd-bar pd-bar-boss"
      role="progressbar"
      :aria-label="strings.giantMacaque + ' ' + strings.health"
      aria-valuemin="0"
      aria-valuemax="100"
      :aria-valuenow="Math.round(bossPct)"
    >
      <div class="pd-bar-fill pd-boss-fill" :style="{ width: bossPct + '%' }"></div>
    </div>
  </div>

  <div
    v-if="hud.bossPhase === 11 || hud.bossPhase === 12"
    class="pd-pill pd-retreat pd-tabular"
    :aria-label="strings.gateOpen + ', ' + meta.retreatSec + strings.seconds + ', ' + strings.cafeUnlocked"
  >
    {{ strings.gateOpen }} - {{ meta.retreatSec }}{{ strings.seconds }} · {{ strings.cafeUnlocked }}
  </div>

  <div
    v-if="objective"
    class="pd-objective"
    :class="{ 'pd-objective-ready': objective.kind === 'ready' }"
    role="status"
    aria-live="polite"
  >
    <div class="pd-objective-heading">
      <strong class="pd-objective-title">{{ objective.title }}</strong>
      <span v-if="objective.kind === 'locked'" class="pd-objective-progress pd-tabular">
        {{ objective.progress }}
      </span>
    </div>
    <div class="pd-objective-action">
      <span class="pd-objective-next">{{ strings.nextAction }}</span>
      <span aria-hidden="true">·</span>
      <span>{{ objective.action }}</span>
    </div>
  </div>

  <div class="pd-compass-stack">
    <span
      v-if="showPrimaryCompass"
      class="pd-pill pd-compass pd-compass-cafe"
      :class="{ 'pd-compass-return': hud.carried > 0 }"
      :aria-label="primaryCompassLabel + ': ' + Math.round(hud.compassDist) + strings.meters"
    >
      <span class="pd-compass-chevron" :style="{ transform: 'rotate(' + compassDeg + 'deg)' }">
        <svg class="pd-icon" aria-hidden="true"><use href="#icon-chevron" /></svg>
      </span>
      <span class="pd-tabular">{{ Math.round(hud.compassDist) }}{{ strings.meters }} {{ primaryCompassLabel }}</span>
    </span>
    <span
      v-if="showSecondary"
      class="pd-pill pd-compass"
      :class="secondaryClass"
      :aria-label="secondaryLabel + ': ' + Math.round(meta.secCompassDist) + strings.meters"
    >
      <span class="pd-compass-chevron" :style="{ transform: 'rotate(' + secDeg + 'deg)' }">
        <svg class="pd-icon" aria-hidden="true"><use href="#icon-chevron" /></svg>
      </span>
      <span class="pd-tabular">
        {{ secondaryLabel }} {{ Math.round(meta.secCompassDist) }}{{ strings.meters }}
        <template v-if="meta.secondaryId === 3"> · {{ dropTimerCeil }}{{ strings.seconds }}</template>
      </span>
    </span>
    <span v-if="(hud.stateFlags & 128) !== 0" class="pd-warn-dot" :aria-label="strings.warning">!</span>
  </div>

  <button
    type="button"
    class="pd-btn pd-btn-primary pd-touch-only"
    data-pd-touch-only
    :aria-label="skating ? strings.ollie : strings.jump"
    @pointerdown="jumpDown"
    @pointerup="jumpUp"
    @pointercancel="jumpUp"
    @lostpointercapture="jumpUp"
  >
    <svg class="pd-icon pd-icon-lg" aria-hidden="true"><use :href="'#' + primaryIcon" /></svg>
  </button>

  <button
    v-if="hud.toolId > 0"
    type="button"
    class="pd-btn pd-btn-secondary pd-touch-only"
    data-pd-touch-only
    :aria-label="toolLabel"
    :style="toolStyle"
    @pointerdown="toolDown"
    @pointermove="toolMove"
    @pointerup="toolUp"
    @pointercancel="toolUp"
    @lostpointercapture="toolUp"
  >
    <svg class="pd-icon pd-icon-lg" aria-hidden="true"><use :href="'#' + toolIcon" /></svg>
    <span class="pd-btn-label">{{ toolLabel }}</span>
  </button>

  <button
    v-if="hud.contextId > 0"
    type="button"
    class="pd-btn pd-btn-context pd-touch-only"
    data-pd-touch-only
    :disabled="contextDisabled"
    :class="{ 'pd-btn-gold': hud.contextId === 4, 'pd-pulse': hud.contextId === 4 }"
    :aria-label="contextDisabled ? strings.shopLocked : contextLabel"
    @pointerdown="ctxDown"
    @pointerup="ctxUp"
    @pointercancel="ctxUp"
    @lostpointercapture="ctxUp"
  >
    <svg class="pd-icon" aria-hidden="true"><use :href="'#' + contextIcon" /></svg>
    <span class="pd-btn-label">{{ contextLabel }}</span>
  </button>

  <button
    v-if="(meta.upgradesMask & 1) !== 0"
    type="button"
    class="pd-btn pd-btn-skate pd-touch-only"
    data-pd-touch-only
    :aria-label="strings.skate"
    @pointerdown="skateTap"
    @pointerup="skatePointerUp"
    @pointercancel="skatePointerCancel"
    @lostpointercapture="skatePointerCancel"
  >
    <svg class="pd-icon" aria-hidden="true"><use href="#icon-skate" /></svg>
  </button>

  <div v-if="(hud.stateFlags & 8) !== 0" class="pd-knockout" role="status" aria-live="assertive" aria-atomic="true">
    <div class="pd-knockout-title">{{ strings.knockedOut }}</div>
    <div>{{ strings.bankedKept }}</div>
  </div>

  <Transition name="pd-hint-fade">
    <div v-if="showHintsNow" class="pd-hints">
      <template v-if="inputMode === 'touch'">
        <span class="pd-pill pd-hint">{{ strings.dragMove }}</span>
        <span class="pd-pill pd-hint">{{ strings.dragLook }}</span>
      </template>
      <template v-else>
        <span v-if="showHints" class="pd-pill pd-hint">{{ strings.keyboardMove }}</span>
        <span v-if="showHints" class="pd-pill pd-hint">{{ strings.keyboardSprint }}</span>
        <span v-if="showKeyboardSkateHint" class="pd-pill pd-hint">
          {{ strings.keyboardSkate }}
        </span>
      </template>
    </div>
  </Transition>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { getUpgradeText, ROUTE_CHECKPOINTS, ROUTE_CHECKPOINT_GUIDE_BASE } from '../utils/strings'
import type { Strings } from '../utils/strings'

export type HudView = {
  banked: number
  totalBanked: number
  carried: number
  hp: number
  stamina: number
  contextId: number
  bossPhase: number
  stateFlags: number
  toolId: number
  toolCdRatio: number
  compassRad: number
  compassDist: number
  bossHpRatio: number
}

export type MetaView = {
  upgradesMask: number
  bountiesCleared: number
  retreatSec: number
  secondaryId: number
  dropTimerS: number
  secCompassRad: number
  secCompassDist: number
  bossWindupRatio: number
  activeMonkeys: number
}

type ObjectiveView =
  | { kind: 'locked'; title: string; progress: string; action: string }
  | { kind: 'ready'; title: string; action: string }

const props = defineProps<{
  hud: HudView
  meta: MetaView
  strings: Strings
  inputMode: 'touch' | 'kbm'
  showHints: boolean
  staminaMax: number
  inputLocked: boolean
}>()

const carriedPulse = ref(false)
let carriedPulseTimer: ReturnType<typeof setTimeout> | null = null

watch(
  () => props.hud.carried,
  (value, previous) => {
    if (value <= previous || value <= 0) return
    carriedPulse.value = true
    if (carriedPulseTimer) clearTimeout(carriedPulseTimer)
    carriedPulseTimer = setTimeout(() => {
      carriedPulse.value = false
      carriedPulseTimer = null
    }, 600)
  },
)

onUnmounted(() => {
  if (carriedPulseTimer) clearTimeout(carriedPulseTimer)
  if (toolCycleTimer) clearTimeout(toolCycleTimer)
  if (skateTapTimer) clearTimeout(skateTapTimer)
  clearActionPointers(false)
  window.removeEventListener('blur', onBlur)
  window.removeEventListener('pointercancel', onPointerCancel)
  document.removeEventListener('visibilitychange', onVisibilityChange)
})

const emit = defineEmits<{
  (e: 'button', bit: number, down: boolean): void
  (e: 'pause'): void
}>()

const actionPointerIds = new Map<number, number>()

const skating = computed(() => (props.hud.stateFlags & 4) !== 0)
const primaryIcon = computed(() => (skating.value ? 'icon-ollie' : 'icon-jump'))
const bossActive = computed(() => props.hud.bossPhase >= 1 && props.hud.bossPhase <= 3)
const routeCheckpoint = computed(() => {
  const index = props.meta.secondaryId - ROUTE_CHECKPOINT_GUIDE_BASE
  return index >= 0 && index < ROUTE_CHECKPOINTS.length ? ROUTE_CHECKPOINTS[index] : null
})
const carriedBankAction = computed(() =>
  routeCheckpoint.value ? props.strings.bankAtCheckpointOrCafe : props.strings.returnToCafeBank,
)
const primaryCompassLabel = computed(() => routeCheckpoint.value?.label ?? props.strings.cafe)
const objective = computed<ObjectiveView | null>(() => {
  if (props.hud.bossPhase !== 0) return null

  if ((props.hud.stateFlags & 16) !== 0) {
    const action = props.hud.contextId === 4
      ? props.inputMode === 'kbm'
        ? props.strings.pressEToRingBell
        : props.strings.tapToRingBell
      : props.strings.goToCourtBell
    return { kind: 'ready', title: props.strings.courtUnlocked, action }
  }

  const action = props.hud.carried > 0
    ? carriedBankAction.value
    : routeCheckpoint.value
      ? routeCheckpoint.value.action
      : props.hud.totalBanked === 0 && props.meta.bountiesCleared === 0
        ? props.strings.collectAndBank
        : props.strings.bankMoreOrTag

  return {
    kind: 'locked',
    title: props.strings.courtLocked,
    progress: `${props.strings.bank} ${props.hud.totalBanked}/300 ${props.strings.or} ${props.strings.tag} ${props.meta.bountiesCleared}/3`,
    action,
  }
})
const showPrimaryCompass = computed(() => props.hud.carried > 0 && (props.hud.stateFlags & 1) === 0)
const showSecondary = computed(() => props.meta.secondaryId !== 0)
const showKeyboardSkateHint = computed(() => props.inputMode === 'kbm' && (props.meta.upgradesMask & 1) !== 0)
const showHintsNow = computed(() => props.showHints || showKeyboardSkateHint.value)
const contextDisabled = computed(() => props.hud.contextId === 3 && (props.hud.stateFlags & 2) !== 0)

watch(
  () => props.inputLocked,
  (locked) => {
    if (locked) clearActionPointers(false)
  },
)

onMounted(() => {
  window.addEventListener('blur', onBlur)
  window.addEventListener('pointercancel', onPointerCancel)
  document.addEventListener('visibilitychange', onVisibilityChange)
})

const hpPct = computed(() => {
  const value = props.hud.hp <= 1 ? props.hud.hp * 100 : props.hud.hp
  return Math.max(0, Math.min(100, value))
})

const staminaPct = computed(() => {
  if (props.staminaMax <= 0) return 0
  return Math.max(0, Math.min(100, (props.hud.stamina / props.staminaMax) * 100))
})

const bossPct = computed(() => Math.max(0, Math.min(100, props.hud.bossHpRatio * 100)))
const compassDeg = computed(() => (props.hud.compassRad * 180) / Math.PI)
const secDeg = computed(() => (props.meta.secCompassRad * 180) / Math.PI)
const dropTimerCeil = computed(() => Math.ceil(props.meta.dropTimerS))

const toolIcon = computed(() => {
  if (props.hud.toolId === 1) return 'icon-banana'
  if (props.hud.toolId === 2) return 'icon-blaster'
  if (props.hud.toolId === 3) return 'icon-megaphone'
  return 'icon-interact'
})

const toolStyle = computed<Record<string, string>>(() => ({
  '--cd-deg': props.hud.toolCdRatio * 360 + 'deg',
}))

const toolLabel = computed(() => {
  return getUpgradeText(props.strings, props.hud.toolId).name
})

const contextIcon = computed(() => {
  if (props.hud.contextId === 4) return 'icon-bell'
  if (props.hud.contextId === 3) return 'icon-shop'
  if (props.hud.contextId === 1) return 'icon-vault'
  return 'icon-interact'
})

const contextLabel = computed(() => {
  if (props.hud.contextId === 4) return props.strings.ringBell
  if (props.hud.contextId === 3) return props.strings.shop
  if (props.hud.contextId === 2) return props.strings.grabOrTag
  return props.strings.vault
})

const secondaryLabel = computed(() => {
  if (props.meta.secondaryId === 1) return props.strings.drone
  if (props.meta.secondaryId === 3) return props.strings.drop
  if (routeCheckpoint.value) return routeCheckpoint.value.label
  if (props.meta.secondaryId === 5) return props.strings.merapiCourt
  return props.strings.court
})

const secondaryClass = computed(() => {
  if (props.meta.secondaryId === 3) return 'pd-compass-drop'
  if (props.meta.secondaryId === 2 || routeCheckpoint.value || props.meta.secondaryId === 5) {
    return 'pd-compass-court'
  }
  return 'pd-compass-drone'
})

function down(bit: number, event: PointerEvent): boolean {
  event.preventDefault()
  if (event.pointerType === 'mouse' || actionPointerIds.has(bit)) return false
  capturePointer(event)
  actionPointerIds.set(bit, event.pointerId)
  emit('button', bit, true)
  return true
}

function up(bit: number, event: PointerEvent): void {
  event.preventDefault()
  if (event.pointerType === 'mouse' || actionPointerIds.get(bit) !== event.pointerId) return
  actionPointerIds.delete(bit)
  emit('button', bit, false)
}

function capturePointer(event: PointerEvent): void {
  const target = event.currentTarget
  if (!(target instanceof HTMLElement)) return
  try {
    target.setPointerCapture(event.pointerId)
  } catch {
    return
  }
}

function jumpDown(event: PointerEvent): void {
  down(0, event)
}

function jumpUp(event: PointerEvent): void {
  up(0, event)
}

function ctxDown(event: PointerEvent): void {
  if (contextDisabled.value) return
  down(3, event)
}

function ctxUp(event: PointerEvent): void {
  up(3, event)
}

let toolStartY: number | null = null
let toolSwiped = false
let toolCycleTimer: ReturnType<typeof setTimeout> | null = null
let skateTapTimer: ReturnType<typeof setTimeout> | null = null
let skatePointerId: number | null = null

function toolDown(event: PointerEvent): void {
  if (!down(2, event)) return
  toolStartY = event.clientY
  toolSwiped = false
}

function toolMove(event: PointerEvent): void {
  if (actionPointerIds.get(2) !== event.pointerId || toolStartY === null || toolSwiped) return
  if (event.clientY - toolStartY < -32) {
    toolSwiped = true
    toolStartY = event.clientY
    if (toolCycleTimer) clearTimeout(toolCycleTimer)
    emit('button', 4, true)
    toolCycleTimer = setTimeout(() => {
      emit('button', 4, false)
      toolCycleTimer = null
    }, 90)
  }
}

function toolUp(event: PointerEvent): void {
  if (actionPointerIds.get(2) !== event.pointerId) return
  toolStartY = null
  toolSwiped = false
  up(2, event)
}

function skateTap(event: PointerEvent): void {
  event.preventDefault()
  if (event.pointerType === 'mouse' || skatePointerId !== null || skateTapTimer !== null) return
  capturePointer(event)
  skatePointerId = event.pointerId
  emit('button', 1, true)
  skateTapTimer = setTimeout(() => {
    emit('button', 1, false)
    skateTapTimer = null
    skatePointerId = null
  }, 90)
}

function skatePointerUp(event: PointerEvent): void {
  if (skatePointerId === event.pointerId) skatePointerId = null
}

function skatePointerCancel(event: PointerEvent): void {
  if (skatePointerId !== event.pointerId) return
  skatePointerId = null
  if (skateTapTimer) clearTimeout(skateTapTimer)
  skateTapTimer = null
  emit('button', 1, false)
}

function onPause(event: PointerEvent): void {
  event.preventDefault()
  emit('pause')
}

function clearActionPointers(releaseButtons: boolean): void {
  if (releaseButtons) {
    for (const bit of actionPointerIds.keys()) emit('button', bit, false)
  }
  actionPointerIds.clear()
  toolStartY = null
  toolSwiped = false
  if (toolCycleTimer) {
    clearTimeout(toolCycleTimer)
    toolCycleTimer = null
    if (releaseButtons) emit('button', 4, false)
  }
  if (skateTapTimer) {
    clearTimeout(skateTapTimer)
    skateTapTimer = null
    if (releaseButtons) emit('button', 1, false)
  }
  skatePointerId = null
}

function onBlur(): void {
  clearActionPointers(true)
}

function onPointerCancel(): void {
  clearActionPointers(true)
}

function onVisibilityChange(): void {
  if (document.visibilityState === 'hidden') clearActionPointers(true)
}
</script>
