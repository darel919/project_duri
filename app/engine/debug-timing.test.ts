import { createDebugOverlay, createDebugTimingRecorder } from './debug'
import { createLoop } from './loop'
import type { LoopTimingSample } from './loop'

function assert(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message)
}

function equal(actual: unknown, expected: unknown, message: string): void {
  if (actual !== expected) throw new Error(`${message}: expected ${String(expected)}, received ${String(actual)}`)
}

function verifyBoundedTimingWindow(): void {
  const recorder = createDebugTimingRecorder()
  const sample: LoopTimingSample = {
    rafMs: 16,
    simulationMs: 5,
    syncMs: 1,
    renderSubmitMs: 2,
  }
  for (let index = 0; index < 120; index += 1) recorder.recordFrame(sample)

  let snapshot = recorder.snapshot('supported')
  equal(snapshot.simulation.sampleCount, 120, 'timing window keeps at most 120 samples')
  equal(snapshot.simulation.p95Ms, 5, 'p95 uses the bounded sample window')
  equal(snapshot.simulation.spikeCount, 120, 'spike count is bounded with the sample window')

  recorder.recordFrame({ ...sample, rafMs: 21, simulationMs: 2 })
  snapshot = recorder.snapshot('supported')
  equal(snapshot.raf.spikeCount, 1, 'rAF spikes use the 20 ms cutoff')
  equal(snapshot.simulation.spikeCount, 119, 'overwriting a sample removes its old spike')

  for (let index = 0; index < 119; index += 1) recorder.recordFrame({ ...sample, simulationMs: 2 })
  snapshot = recorder.snapshot('supported')
  equal(snapshot.simulation.p95Ms, 2, 'p95 advances after old samples leave the window')
  equal(snapshot.simulation.spikeCount, 0, 'spike count reaches zero after old spikes leave the window')

  recorder.recordGpu(4.5)
  snapshot = recorder.snapshot('supported')
  equal(snapshot.gpu.p95Ms, 4.5, 'GPU samples contribute their measured durations')
  equal(snapshot.gpu.spikeCount, 1, 'GPU spikes use the 4 ms cutoff')
}

function verifyDefaultDebugOverlayText(): void {
  const element = { style: {}, textContent: '', remove: () => undefined } as unknown as HTMLElement
  const overlay = createDebugOverlay(element)
  overlay.update({
    fps: 60,
    ms: 16.7,
    draws: 12,
    tris: 1400,
    dpr: 1.5,
    x: 1.2,
    z: -3.4,
    distCourt: 131.7,
    monkeys: 2,
    backend: 'webgpu',
    bossPhase: 1,
    safe: true,
    locked: false,
  })
  equal(
    element.textContent,
    'FPS 60 | ms 16.7 | draws 12 tris 1400 | DPR 1.50 | pos (1.2, -3.4) | court 131.7m | monkeys 2 | webgpu | bossPhase 1 | safe',
    'default debug overlay text is unchanged',
  )
  overlay.destroy()
}

function verifyTimingOverlayShowsCurrentSampleCount(): void {
  const created: Array<{ style: Record<string, string>; textContent: string }> = []
  const previousDocument = Object.getOwnPropertyDescriptor(globalThis, 'document')
  Object.defineProperty(globalThis, 'document', {
    configurable: true,
    value: {
      createElement: (): { style: Record<string, string>; textContent: string } => {
        const element = { style: {}, textContent: '' }
        created.push(element)
        return element
      },
    },
  })

  const root = {
    style: {},
    textContent: '',
    replaceChildren: (..._children: unknown[]): void => undefined,
    remove: (): void => undefined,
  } as unknown as HTMLElement

  try {
    const overlay = createDebugOverlay(root, () => ({
      raf: { p95Ms: 1013.9, spikeCount: 19, sampleCount: 8 },
      simulation: { p95Ms: 0.2, spikeCount: 0, sampleCount: 8 },
      sync: { p95Ms: 1.2, spikeCount: 1, sampleCount: 8 },
      renderSubmit: { p95Ms: 9.9, spikeCount: 7, sampleCount: 8 },
      gpu: { p95Ms: 8.7, spikeCount: 5, sampleCount: 8 },
      gpuStatus: 'supported',
    }))
    overlay.update({
      fps: 25,
      ms: 40,
      draws: 96,
      tris: 70765,
      dpr: 1.5,
      x: 0,
      z: 0,
      distCourt: 139.7,
      monkeys: 6,
      backend: 'webgpu',
      bossPhase: 0,
      safe: true,
      locked: false,
    })

    equal(
      created[1]?.textContent,
      'Timing p95/spikes, rAF n=8/120f (>20 ms rAF, >4 ms work)',
      'timing header reports the current rAF sample count and spike thresholds',
    )
    overlay.destroy()
  } finally {
    if (previousDocument) Object.defineProperty(globalThis, 'document', previousDocument)
    else Reflect.deleteProperty(globalThis, 'document')
  }
}

function verifyLoopTimingGate(): void {
  const originalRequestAnimationFrame = globalThis.requestAnimationFrame
  const originalCancelAnimationFrame = globalThis.cancelAnimationFrame
  const originalNowDescriptor = Object.getOwnPropertyDescriptor(performance, 'now')
  let nextFrame: FrameRequestCallback | null = null
  let clockMs = 0
  globalThis.requestAnimationFrame = (callback: FrameRequestCallback): number => {
    nextFrame = callback
    return 1
  }
  globalThis.cancelAnimationFrame = (): void => undefined
  Object.defineProperty(performance, 'now', {
    configurable: true,
    value: (): number => {
      clockMs += 1
      return clockMs
    },
  })

  const runFrame = (timestamp: number): void => {
    const callback = nextFrame
    assert(callback !== null, 'loop schedules a frame')
    nextFrame = null
    callback(timestamp)
  }

  try {
    const order: string[] = []
    const samples: LoopTimingSample[] = []
    const timedLoop = createLoop({
      step: () => {
        order.push('step')
        return 0
      },
      onFlags: () => order.push('flags'),
      onFrame: () => order.push('frame'),
      sync: () => order.push('sync'),
      render: () => order.push('render'),
      onTiming: (sample) => samples.push(sample),
      applyDpr: () => undefined,
      graphicsMode: () => 'low',
    })
    timedLoop.start()
    runFrame(100)
    timedLoop.stop()
    equal(order.join(','), 'step,flags,frame,sync,render', 'timing preserves frame callback order')
    equal(samples.length, 1, 'timing emits one sample per frame')
    equal(samples[0]?.rafMs, 16.7, 'rAF cadence comes from the animation timestamp')
    equal(samples[0]?.simulationMs, 1, 'simulation CPU duration is measured independently')
    equal(samples[0]?.syncMs, 1, 'sync CPU duration is measured independently')
    equal(samples[0]?.renderSubmitMs, 1, 'render submission CPU duration is measured independently')

    Object.defineProperty(performance, 'now', {
      configurable: true,
      value: (): number => {
        throw new Error('performance.now was called while timing was disabled')
      },
    })
    const untimedLoop = createLoop({
      step: () => 0,
      onFlags: () => undefined,
      sync: () => undefined,
      render: () => undefined,
      applyDpr: () => undefined,
      graphicsMode: () => 'low',
    })
    untimedLoop.start()
    runFrame(116.7)
    untimedLoop.stop()
  } finally {
    globalThis.requestAnimationFrame = originalRequestAnimationFrame
    globalThis.cancelAnimationFrame = originalCancelAnimationFrame
    if (originalNowDescriptor) Object.defineProperty(performance, 'now', originalNowDescriptor)
    else Reflect.deleteProperty(performance, 'now')
  }
}

verifyBoundedTimingWindow()
verifyDefaultDebugOverlayText()
verifyTimingOverlayShowsCurrentSampleCount()
verifyLoopTimingGate()
