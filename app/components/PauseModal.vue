<template>
  <div v-if="open" class="pd-modal-backdrop">
    <div
      ref="dialogRef"
      class="pd-modal pd-modal-small"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="dialogTitleId"
      tabindex="-1"
      @keydown.stop="onDialogKeydown"
    >
      <h2 :id="dialogTitleId" class="pd-modal-title">{{ strings.paused }}</h2>
      <div class="pd-pause-rows">
        <button type="button" class="pd-btn-row" @click="emit('resume')">
          {{ strings.resume }}
        </button>
        <button type="button" class="pd-btn-row" @click="emit('toggleGraphics')">
          {{ strings.graphics }}: {{ graphicsMode === 'low' ? strings.low : strings.auto }}
        </button>
        <button type="button" class="pd-btn-row" @click="emit('toggleAudio')">
          {{ strings.audio }}: {{ audioEnabled ? strings.on : strings.off }}
        </button>
        <button
          type="button"
          class="pd-btn-row pd-btn-row-danger"
          :class="{ 'pd-confirming': confirming }"
          :aria-live="confirming ? 'polite' : 'off'"
          @click="onResetTap"
        >
          {{ confirming ? strings.tapAgainErase : strings.resetSave }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onUnmounted, ref, watch } from 'vue'
import type { Strings } from '../utils/strings'

const props = defineProps<{
  open: boolean
  graphicsMode: 'auto' | 'low'
  audioEnabled: boolean
  strings: Strings
}>()

const emit = defineEmits<{
  (e: 'resume'): void
  (e: 'toggleGraphics'): void
  (e: 'toggleAudio'): void
  (e: 'reset'): void
}>()

const confirming = ref(false)
const dialogRef = ref<HTMLElement | null>(null)
const dialogTitleId = 'pd-pause-title'
let returnFocus: HTMLElement | null = null

watch(
  () => props.open,
  async (value) => {
    if (value) {
      confirming.value = false
      returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
      await nextTick()
      if (props.open) dialogRef.value?.querySelector<HTMLElement>('button:not(:disabled)')?.focus()
      return
    }
    returnFocus?.focus()
    returnFocus = null
  },
  { flush: 'post' },
)

onUnmounted(() => returnFocus?.focus())

function onDialogKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') {
    event.preventDefault()
    emit('resume')
    return
  }
  if (event.key !== 'Tab') return
  const focusable = Array.from(dialogRef.value?.querySelectorAll<HTMLElement>('button:not(:disabled)') ?? [])
  if (focusable.length === 0) {
    event.preventDefault()
    dialogRef.value?.focus()
    return
  }
  const first = focusable[0]!
  const last = focusable[focusable.length - 1]!
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}

function onResetTap(): void {
  if (!confirming.value) {
    confirming.value = true
    return
  }
  confirming.value = false
  emit('reset')
}
</script>
