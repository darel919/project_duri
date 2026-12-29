<template>
  <div v-if="open" class="pd-modal-backdrop">
    <div
      ref="dialogRef"
      class="pd-modal"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="dialogTitleId"
      tabindex="-1"
      @keydown.stop="onDialogKeydown"
    >
      <div class="pd-modal-header">
        <h2 :id="dialogTitleId" class="pd-modal-title">{{ strings.shopTitle }}</h2>
        <span class="pd-pill" :aria-label="strings.coinsLabel + ': ' + coins">
          <svg class="pd-icon" aria-hidden="true"><use href="#icon-coin" /></svg>
          <span class="pd-tabular">{{ coins }}</span>
        </span>
        <button
          type="button"
          class="pd-close-btn"
          :aria-label="strings.close"
          @click="emit('close')"
        >
          ×
        </button>
      </div>
      <div class="pd-shop-grid">
        <div
          v-for="upgrade in UPGRADES"
          :key="upgrade.bit"
          class="pd-shop-card"
          :class="{ 'pd-shop-card-goal': upgrade.firstGoal && (upgradesMask & (1 << upgrade.bit)) === 0 }"
        >
          <img class="pd-shop-icon" :src="upgrade.icon" :alt="upgradeText(upgrade.bit).name" />
          <span v-if="upgrade.firstGoal && (upgradesMask & (1 << upgrade.bit)) === 0" class="pd-shop-goal">
            {{ strings.firstGoal }}
          </span>
          <div class="pd-shop-name">{{ upgradeText(upgrade.bit).name }}</div>
          <div class="pd-shop-desc">{{ upgradeText(upgrade.bit).desc }}</div>
          <button
            v-if="(upgradesMask & (1 << upgrade.bit)) !== 0"
            type="button"
            class="pd-shop-btn pd-owned-btn pd-tabular"
            disabled
            :aria-label="strings.owned + ' ' + upgradeText(upgrade.bit).name"
          >
            {{ strings.owned }}
          </button>
          <button
            v-else-if="coins >= upgrade.price"
            type="button"
            class="pd-shop-btn pd-buy-btn pd-tabular"
            :aria-label="strings.buy + ' ' + upgradeText(upgrade.bit).name + ' ' + upgrade.price"
            @click="emit('buy', upgrade.bit)"
          >
            {{ strings.buy }} {{ upgrade.price }}
          </button>
          <button
            v-else
            type="button"
            class="pd-shop-btn pd-need-btn pd-tabular"
            disabled
            :aria-label="strings.need + ' ' + (upgrade.price - coins) + ' ' + upgradeText(upgrade.bit).name"
          >
            {{ strings.need }} {{ upgrade.price - coins }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onUnmounted, ref, watch } from 'vue'
import { getUpgradeText } from '../utils/strings'
import type { Strings } from '../utils/strings'

const props = defineProps<{
  open: boolean
  coins: number
  upgradesMask: number
  strings: Strings
}>()

function upgradeText(bit: number) {
  return getUpgradeText(props.strings, bit)
}

const emit = defineEmits<{
  (e: 'buy', bit: number): void
  (e: 'close'): void
}>()

const dialogRef = ref<HTMLElement | null>(null)
const dialogTitleId = 'pd-shop-title'
let returnFocus: HTMLElement | null = null

watch(
  () => props.open,
  async (value) => {
    if (value) {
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
    emit('close')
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

const UPGRADES = [
  { bit: 1, icon: '/assets/block1/ui/upgrade_banana.png', price: 60, firstGoal: true },
  { bit: 0, icon: '/assets/block1/ui/upgrade_skateboard.png', price: 120 },
  { bit: 2, icon: '/assets/block1/ui/upgrade_blaster.png', price: 180 },
  { bit: 3, icon: '/assets/block1/ui/upgrade_megaphone.png', price: 250 },
  { bit: 4, icon: '/assets/block1/ui/upgrade_stamina.png', price: 100 },
  { bit: 5, icon: '/assets/block1/ui/upgrade_drone.png', price: 200 },
]
</script>
