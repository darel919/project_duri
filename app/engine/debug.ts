import type { LoopTimingSample } from './loop'
import type { GpuTimingStatus } from './renderer'

export interface DebugStats {
  fps: number
  ms: number
  draws: number
  tris: number
  dpr: number
  x: number
  z: number
  distCourt: number
  monkeys: number
  backend: string
  bossPhase: number
  safe: boolean
  locked: boolean
}

export interface DebugTimingMetric {
  p95Ms: number | null
  spikeCount: number
  sampleCount: number
}

export interface DebugTimingSnapshot {
  raf: DebugTimingMetric
  simulation: DebugTimingMetric
  sync: DebugTimingMetric
  renderSubmit: DebugTimingMetric
  gpu: DebugTimingMetric
  gpuStatus: GpuTimingStatus
}

export interface DebugTimingRecorder {
  recordFrame(sample: LoopTimingSample): void
  recordGpu(durationMs: number): void
  snapshot(gpuStatus: GpuTimingStatus): DebugTimingSnapshot
}

const TIMING_SAMPLE_CAPACITY = 120

interface TimingWindow {
  values: Float64Array
  spikes: Uint8Array
  index: number
  count: number
  spikeCount: number
  spikeThresholdMs: number
}

function createTimingWindow(spikeThresholdMs: number): TimingWindow {
  return {
    values: new Float64Array(TIMING_SAMPLE_CAPACITY),
    spikes: new Uint8Array(TIMING_SAMPLE_CAPACITY),
    index: 0,
    count: 0,
    spikeCount: 0,
    spikeThresholdMs,
  }
}

function recordTiming(window: TimingWindow, value: number): void {
  if (!Number.isFinite(value) || value < 0) return
  if (window.count === TIMING_SAMPLE_CAPACITY && window.spikes[window.index] === 1) {
    window.spikeCount -= 1
  }
  if (window.count < TIMING_SAMPLE_CAPACITY) window.count += 1
  window.values[window.index] = value
  const isSpike = value > window.spikeThresholdMs
  window.spikes[window.index] = isSpike ? 1 : 0
  if (isSpike) window.spikeCount += 1
  window.index = (window.index + 1) % TIMING_SAMPLE_CAPACITY
}

function summarizeTiming(window: TimingWindow): DebugTimingMetric {
  if (window.count === 0) return { p95Ms: null, spikeCount: 0, sampleCount: 0 }
  const sorted = window.values.slice(0, window.count)
  sorted.sort()
  const p95Index = Math.max(0, Math.ceil(window.count * 0.95) - 1)
  return {
    p95Ms: sorted[p95Index] ?? null,
    spikeCount: window.spikeCount,
    sampleCount: window.count,
  }
}

export function createDebugTimingRecorder(): DebugTimingRecorder {
  const windows: Record<'raf' | 'simulation' | 'sync' | 'renderSubmit' | 'gpu', TimingWindow> = {
    raf: createTimingWindow(20),
    simulation: createTimingWindow(4),
    sync: createTimingWindow(4),
    renderSubmit: createTimingWindow(4),
    gpu: createTimingWindow(4),
  }

  return {
    recordFrame(sample: LoopTimingSample): void {
      recordTiming(windows.raf, sample.rafMs)
      recordTiming(windows.simulation, sample.simulationMs)
      recordTiming(windows.sync, sample.syncMs)
      recordTiming(windows.renderSubmit, sample.renderSubmitMs)
    },
    recordGpu(durationMs: number): void {
      recordTiming(windows.gpu, durationMs)
    },
    snapshot(gpuStatus: GpuTimingStatus): DebugTimingSnapshot {
      return {
        raf: summarizeTiming(windows.raf),
        simulation: summarizeTiming(windows.simulation),
        sync: summarizeTiming(windows.sync),
        renderSubmit: summarizeTiming(windows.renderSubmit),
        gpu: summarizeTiming(windows.gpu),
        gpuStatus,
      }
    },
  }
}

function formatTiming(metric: DebugTimingMetric): string {
  return metric.p95Ms === null ? '--/0' : `${metric.p95Ms.toFixed(1)}/${metric.spikeCount}`
}

export function createDebugOverlay(
  el: HTMLElement,
  getTimingSnapshot?: () => DebugTimingSnapshot,
): { update(s: DebugStats): void; destroy(): void } {
  try {
    el.style.position = 'fixed'
    el.style.top = '8px'
    el.style.left = '50%'
    el.style.transform = 'translateX(-50%)'
    el.style.zIndex = '60'
    el.style.pointerEvents = 'none'
    el.style.fontFamily = 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace'
    el.style.fontSize = '11px'
    el.style.lineHeight = '1.4'
    el.style.color = '#d7f0dd'
    el.style.background = 'rgba(10, 16, 12, 0.92)'
    el.style.padding = '6px 10px'
    el.style.borderRadius = '6px'
    el.style.whiteSpace = 'nowrap'
    el.style.maxWidth = '96vw'
    el.style.overflow = 'hidden'
  } catch {
    /* ignore */
  }

  const timingEnabled = typeof getTimingSnapshot === 'function'
  let baseRow: HTMLElement | null = null
  let timingHeaderRow: HTMLElement | null = null
  let timingMetricsRow: HTMLElement | null = null
  if (timingEnabled) {
    baseRow = document.createElement('div')
    timingHeaderRow = document.createElement('div')
    timingMetricsRow = document.createElement('div')
    timingHeaderRow.style.fontSize = '10px'
    timingHeaderRow.style.color = '#a8c8b0'
    timingMetricsRow.style.fontSize = '10px'
    el.replaceChildren(baseRow, timingHeaderRow, timingMetricsRow)
  }

  let lastMs = -10000

  return {
    update(s: DebugStats): void {
      const now = typeof performance !== 'undefined' ? performance.now() : Date.now()
      if (now - lastMs < 500) return
      lastMs = now
      const flags: string[] = []
      if (s.safe) flags.push('safe')
      if (s.locked) flags.push('lock')
      const flagText = flags.length > 0 ? flags.join('/') : '-'
      try {
        const text =
          `FPS ${Math.round(s.fps)} | ms ${s.ms.toFixed(1)} | draws ${s.draws} tris ${s.tris} | ` +
          `DPR ${s.dpr.toFixed(2)} | pos (${s.x.toFixed(1)}, ${s.z.toFixed(1)}) | court ${s.distCourt.toFixed(1)}m | ` +
          `monkeys ${s.monkeys} | ${s.backend} | bossPhase ${s.bossPhase} | ${flagText}`
        if (timingEnabled && baseRow && timingHeaderRow && timingMetricsRow && getTimingSnapshot) {
          const timing = getTimingSnapshot()
          baseRow.textContent = text
          timingHeaderRow.textContent =
            `Timing p95/spikes, rAF n=${timing.raf.sampleCount}/${TIMING_SAMPLE_CAPACITY}f (>20 ms rAF, >4 ms work)`
          const gpuText = timing.gpuStatus !== 'supported'
            ? 'unsupported'
            : timing.gpu.sampleCount === 0
              ? 'pending'
              : formatTiming(timing.gpu)
          timingMetricsRow.textContent =
            `rAF ${formatTiming(timing.raf)} sim CPU ${formatTiming(timing.simulation)} ` +
            `sync CPU ${formatTiming(timing.sync)} submit CPU ${formatTiming(timing.renderSubmit)} GPU ${gpuText}`
        } else {
          el.textContent = text
        }
      } catch {
        /* ignore */
      }
    },
    destroy(): void {
      try {
        el.textContent = ''
      } catch {
        /* ignore */
      }
      try {
        el.remove()
      } catch {
        /* ignore */
      }
    },
  }
}
