<template>
  <section class="pd-site-panel" aria-labelledby="pd-site-panel-title">
    <header class="pd-site-panel-header">
      <h2 id="pd-site-panel-title">Site comparison</h2>
      <span class="pd-site-panel-tag">candidate runtime</span>
    </header>

    <div class="pd-site-view-controls" role="group" aria-label="Geometry view">
      <button
        v-for="mode in views"
        :key="mode.value"
        type="button"
        :aria-pressed="view === mode.value"
        @click="emit('view-change', mode.value)"
      >
        {{ mode.label }}
      </button>
    </div>

    <p class="pd-site-shared-camera">All geometry views use the candidate simulation camera.</p>
    <p class="pd-site-hash">site_hash <code>{{ siteHash }}</code></p>
    <p class="pd-site-view-note">Geometry view: {{ viewLabel }}. WASM and collision remain candidate.</p>
    <section
      class="pd-site-verification"
      :class="`pd-site-verification-${verificationStatus.state}`"
      :role="verificationStatus.state === 'blocked' ? 'alert' : 'status'"
      :aria-live="verificationStatus.state === 'blocked' ? 'assertive' : 'polite'"
    >
      <strong>{{ verificationStatus.label }}</strong>
      <span>{{ verificationStatus.message }}</span>
      <ul v-if="verificationStatus.details.length > 0">
        <li v-for="detail in verificationStatus.details" :key="detail">{{ detail }}</li>
      </ul>
    </section>
    <p v-if="currentWorldError" class="pd-site-error" role="status">Current geometry unavailable: {{ currentWorldError }}</p>

    <div class="pd-site-source-legend" aria-label="Difference view layer colors and ledger source IDs">
      <span><i class="pd-site-source-current"></i>Current release</span>
      <span><i class="pd-site-source-candidate"></i>Candidate</span>
      <span><i class="pd-site-source-ledger"></i>Feature source IDs in ledger</span>
    </div>

    <div class="pd-site-chunk-status" aria-live="polite">
      <div><strong>Candidate active chunk</strong> {{ candidateRuntime.activeChunkId ?? activeChunkLabel(candidateRuntime) }}</div>
      <div><strong>Candidate streaming</strong> {{ candidateRuntime.loadingChunkId ?? 'idle' }}</div>
      <div><strong>Candidate resident</strong> {{ candidateRuntime.residentChunkIds.length }}</div>
      <div><strong>Candidate active owner</strong> {{ activeOwnerLabel(candidateRuntime) }}</div>
      <div><strong>Current active chunk</strong> {{ currentRuntime.activeChunkId ?? activeChunkLabel(currentRuntime) }}</div>
      <div><strong>Current active owner</strong> {{ activeOwnerLabel(currentRuntime) }}</div>
      <div v-if="candidateRuntime.manifestError" class="pd-site-error">Candidate manifest: {{ candidateRuntime.manifestError }}</div>
      <div v-if="candidateRuntime.manifestState === 'ready' && candidateRuntime.hasActivePosition && !candidateRuntime.activeOwnerId" class="pd-site-error">
        No candidate chunk or Block 1 base covers the player position. Verification is blocked.
      </div>
      <div v-if="currentRuntime.manifestError" class="pd-site-current-error">Current manifest: {{ currentRuntime.manifestError }}</div>
      <div v-if="currentRuntime.manifestState === 'ready' && currentRuntime.hasActivePosition && !currentRuntime.activeOwnerId" class="pd-site-current-error">
        No current chunk or Block 1 base covers the player position.
      </div>
      <div v-for="failure in candidateChunkFailures" :key="failure.id" class="pd-site-error">
        Missing candidate chunk {{ failure.id }}: {{ failure.message }}
      </div>
      <div v-for="failure in currentRuntime.chunkErrors" :key="`current-${failure.id}`" class="pd-site-current-error">
        Current chunk {{ failure.id }} unavailable: {{ failure.message }}
      </div>
      <button
        v-if="candidateChunkFailures.length > 0"
        type="button"
        class="pd-site-retry"
        @click="emit('retry-failed')"
      >
        Retry failed candidate chunks
      </button>
    </div>
    <p v-if="legacyStatus" class="pd-site-view-note">{{ legacyStatus }}</p>

    <section class="pd-site-ledger" aria-labelledby="pd-site-ledger-title">
      <h3 id="pd-site-ledger-title">Feature ledger</h3>
      <p v-if="ledgerError" class="pd-site-error" role="status">Verification blocked: {{ ledgerError }}</p>
      <template v-else-if="ledger">
        <div class="pd-site-ledger-counts">
          <span>Imported {{ ledger.counts.imported }}</span>
          <span>Clipped {{ ledger.counts.clipped }}</span>
          <span>Excluded {{ ledger.counts.excluded }}</span>
          <span>Visible {{ ledger.counts.visible }}</span>
        </div>
        <p class="pd-site-ledger-summary">
          Sources {{ ledger.sourceCount }} · Width mismatches {{ ledger.widthMismatchCount }} · Omissions {{ ledger.omissionCount }}
        </p>
        <p class="pd-site-elevation">Elevation source status: <strong>{{ ledger.elevationStatus }}</strong>. Unknown elevation stays unknown; a numeric 0.00 m is shown as a measured value.</p>
        <label class="pd-site-search">
          Find a feature or source ID
          <input v-model="ledgerSearch" type="search" autocomplete="off" spellcheck="false" />
        </label>
        <ol v-if="visibleEntries.length > 0" class="pd-site-feature-list">
          <li v-for="entry in visibleEntries" :key="entry.id">
            <div class="pd-site-feature-heading">
              <strong>{{ entry.id }}</strong>
              <span class="pd-site-feature-state">{{ entry.state }}</span>
            </div>
            <dl>
              <div><dt>Source way</dt><dd :style="{ color: sourceColor(entry.source) }">{{ entry.source }}</dd></div>
              <div><dt>Range</dt><dd>{{ entry.sourceRange }}</dd></div>
              <div><dt>Owner</dt><dd>{{ entry.owner }}</dd></div>
              <div><dt>Width</dt><dd>{{ entry.width }} · {{ entry.widthSource }}</dd></div>
              <div><dt>Clip bounds</dt><dd>{{ entry.clipBounds }}</dd></div>
              <div><dt>Elevation</dt><dd :class="{ 'pd-site-unknown': entry.elevation === 'unknown' }">{{ entry.elevation }}</dd></div>
              <div><dt>Reason</dt><dd>{{ entry.reason }}</dd></div>
              <div v-if="entry.unknowns.length > 0"><dt>Unknowns</dt><dd>{{ entry.unknowns.join(', ') }}</dd></div>
            </dl>
          </li>
        </ol>
        <p v-else class="pd-site-empty-ledger">No feature rows match this filter.</p>
        <p v-if="filteredEntries.length > visibleEntries.length" class="pd-site-ledger-summary">
          Showing {{ visibleEntries.length }} of {{ filteredEntries.length }} matches.
        </p>
      </template>
      <p v-else class="pd-site-ledger-summary">Loading candidate ledger…</p>
    </section>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { SiteGeometryView } from '../engine/site-comparison'
import type { SiteLedgerReport } from '../engine/site-candidate'
import type { SpatialWorldSnapshot } from '../engine/spatial-world'
import { resolveCandidateVerificationStatus } from '../engine/site-verification'

const props = defineProps<{
  view: SiteGeometryView
  siteHash: string
  ledger: SiteLedgerReport | null
  ledgerError: string | null
  candidateError: string | null
  currentWorldError: string | null
  legacyStatus: string | null
  candidateRuntime: SpatialWorldSnapshot
  currentRuntime: SpatialWorldSnapshot
}>()

const emit = defineEmits<{
  'view-change': [view: SiteGeometryView]
  'retry-failed': []
}>()
const ledgerSearch = ref('')

const views: Array<{ value: SiteGeometryView; label: string }> = [
  { value: 'legacy', label: 'Legacy' },
  { value: 'current', label: 'Current' },
  { value: 'candidate', label: 'Proposed' },
  { value: 'difference', label: 'Difference' },
]

const viewLabel = computed(() => views.find((mode) => mode.value === props.view)?.label ?? 'Candidate')
const verificationStatus = computed(() => resolveCandidateVerificationStatus({
  candidateError: props.candidateError,
  siteHash: props.siteHash,
  ledgerState: props.ledgerError ? 'failed' : props.ledger ? 'ready' : 'loading',
  ledgerError: props.ledgerError,
  runtime: props.candidateRuntime,
}))
const candidateChunkFailures = computed(() => {
  const errors = new Map(props.candidateRuntime.chunkErrors.map((failure) => [failure.id, failure.message]))
  const ids = [...new Set([
    ...props.candidateRuntime.failedChunkIds,
    ...props.candidateRuntime.chunkErrors.map((failure) => failure.id),
  ])]
  return ids.map((id) => ({ id, message: errors.get(id) ?? 'load failed after retries' }))
})
const filteredEntries = computed(() => {
  const needle = ledgerSearch.value.trim().toLowerCase()
  if (!needle) return props.ledger?.entries ?? []
  return (props.ledger?.entries ?? []).filter((entry) =>
    [entry.id, entry.source, entry.sourceRange, entry.owner, entry.state, entry.reason, entry.widthSource]
      .some((value) => value.toLowerCase().includes(needle)),
  )
})
const visibleEntries = computed(() => filteredEntries.value.slice(0, 18))

function activeChunkLabel(runtime: SpatialWorldSnapshot): string {
  if (!runtime.hasActivePosition) return 'waiting for player position'
  if (runtime.activeOwnerId === 'block1') return 'not required (Block 1 base)'
  return runtime.manifestState === 'ready' ? 'missing' : runtime.manifestState
}

function activeOwnerLabel(runtime: SpatialWorldSnapshot): string {
  if (!runtime.hasActivePosition) return 'waiting for player position'
  return runtime.activeOwnerId ?? 'missing coverage'
}

function sourceColor(source: string): string {
  let hash = 0
  for (let index = 0; index < source.length; index += 1) hash = (hash * 31 + source.charCodeAt(index)) >>> 0
  const colors = ['#54d2d0', '#f3a449', '#bb91ff', '#e778aa', '#8bcf72', '#f2785d']
  return colors[hash % colors.length] ?? '#54d2d0'
}
</script>
