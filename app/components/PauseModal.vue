<template>
  <div v-if="open" class="pd-modal-backdrop" role="dialog" aria-modal="true">
    <div class="pd-modal pd-modal-small">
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
          @click="onResetTap"
        >
          {{ confirming ? strings.tapAgainErase : strings.resetSave }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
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

watch(
  () => props.open,
  (value) => {
    if (value) confirming.value = false
  },
)

function onResetTap(): void {
  if (!confirming.value) {
    confirming.value = true
    return
  }
  confirming.value = false
  emit('reset')
}
</script>
