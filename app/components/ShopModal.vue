<template>
  <div v-if="open" class="pd-modal-backdrop" role="dialog" aria-modal="true">
    <div class="pd-modal">
      <div class="pd-modal-header">
        <h2 class="pd-modal-title">{{ strings.shopTitle }}</h2>
        <span class="pd-pill">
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
        <div v-for="upgrade in UPGRADES" :key="upgrade.bit" class="pd-shop-card">
          <img class="pd-shop-icon" :src="upgrade.icon" :alt="upgradeText(upgrade.bit).name" />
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
            :aria-label="strings.buy + ' ' + upgradeText(upgrade.bit).name"
            @click="emit('buy', upgrade.bit)"
          >
            {{ strings.buy }} {{ upgrade.price }}
          </button>
          <button
            v-else
            type="button"
            class="pd-shop-btn pd-need-btn pd-tabular"
            disabled
            :aria-label="strings.need + ' ' + upgradeText(upgrade.bit).name"
          >
            {{ strings.need }} {{ upgrade.price - coins }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import type { Strings } from '../utils/strings'

const props = defineProps<{
  open: boolean
  coins: number
  upgradesMask: number
  strings: Strings
}>()

function upgradeText(bit: number) {
  return props.strings.upgrades[bit]!
}

const emit = defineEmits<{
  (e: 'buy', bit: number): void
  (e: 'close'): void
}>()

const UPGRADES = [
  { bit: 0, icon: '/assets/block1/ui/upgrade_skateboard.png', price: 120 },
  { bit: 1, icon: '/assets/block1/ui/upgrade_banana.png', price: 60 },
  { bit: 2, icon: '/assets/block1/ui/upgrade_blaster.png', price: 180 },
  { bit: 3, icon: '/assets/block1/ui/upgrade_megaphone.png', price: 250 },
  { bit: 4, icon: '/assets/block1/ui/upgrade_stamina.png', price: 100 },
  { bit: 5, icon: '/assets/block1/ui/upgrade_drone.png', price: 200 },
]
</script>
