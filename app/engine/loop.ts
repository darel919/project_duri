export interface LoopCallbacks {
  step(dt: number): number
  sync(nowMs: number): void
  render(): void
  onFlags(flags: number): void
  applyDpr(dpr: number): void
  graphicsMode(): 'auto' | 'low'
  onFrame?: (dt: number) => void
  onQualityTier?: (tier: number) => void
  onTiming?: (sample: LoopTimingSample) => void
}

export interface LoopTimingSample {
  rafMs: number
  simulationMs: number
  syncMs: number
  renderSubmitMs: number
}

export function createLoop(cb: LoopCallbacks): { start(): void; stop(): void; running(): boolean } {
  let rafId = 0
  let isRunning = false
  let lastTs = 0
  const frameDts = new Float64Array(60)
  const maxDprSampleGapMs = 250
  let frameIndex = 0
  let frameCount = 0
  let frameSum = 0
  let lowTime = 0
  let previousFrameWasGap = false
  let currentDpr = 1.5
  try {
    if (typeof window !== 'undefined') currentDpr = Math.min(window.devicePixelRatio || 1, 1.5)
  } catch {
    currentDpr = 1.5
  }
  const ladder: number[] = [1.5, 1.25, 1.0]
  let currentTier = 0
  const onTiming = cb.onTiming

  const resetFpsHistory = (): void => {
    frameIndex = 0
    frameCount = 0
    frameSum = 0
    lowTime = 0
    previousFrameWasGap = false
  }

  const tierForDpr = (dpr: number): number => {
    const index = ladder.indexOf(dpr)
    if (index >= 0) return index
    return dpr <= 1.0 ? 2 : dpr <= 1.25 ? 1 : 0
  }

  const frame = (ts: number): void => {
    if (!isRunning) return
    rafId = requestAnimationFrame(frame)
    const rawMs = lastTs > 0 ? ts - lastTs : 16.7
    lastTs = ts
    const rawSec = rawMs / 1000 > 0 ? rawMs / 1000 : 0.0001
    let dt = rawSec
    if (dt > 0.05) dt = 0.05
    if (dt < 0) dt = 0

    if (onTiming) {
      let stageStart = performance.now()
      const flags = cb.step(dt)
      const simulationMs = performance.now() - stageStart
      cb.onFlags(flags)
      if (typeof cb.onFrame === 'function') cb.onFrame(dt)
      stageStart = performance.now()
      cb.sync(ts)
      const syncMs = performance.now() - stageStart
      stageStart = performance.now()
      cb.render()
      const renderSubmitMs = performance.now() - stageStart
      onTiming({ rafMs: rawMs, simulationMs, syncMs, renderSubmitMs })
    } else {
      const flags = cb.step(dt)
      cb.onFlags(flags)
      if (typeof cb.onFrame === 'function') cb.onFrame(dt)
      cb.sync(ts)
      cb.render()
    }

    let mode: 'auto' | 'low' = 'auto'
    try {
      mode = cb.graphicsMode()
    } catch {
      mode = 'auto'
    }
    const isPageHidden = typeof document !== 'undefined' && document.visibilityState === 'hidden'
    if (mode === 'low' || isPageHidden) {
      resetFpsHistory()
      return
    }
    const isFrameGap = rawMs > maxDprSampleGapMs
    if (isFrameGap && !previousFrameWasGap) {
      resetFpsHistory()
      previousFrameWasGap = true
      return
    }
    previousFrameWasGap = isFrameGap

    if (frameCount === frameDts.length) frameSum -= frameDts[frameIndex]!
    frameDts[frameIndex] = rawSec
    frameSum += rawSec
    frameIndex = (frameIndex + 1) % frameDts.length
    frameCount = Math.min(frameCount + 1, frameDts.length)
    if (frameCount === frameDts.length) {
      const avg = frameSum / frameCount
      const fps = avg > 0 ? 1 / avg : 60
      const accDt = Math.min(rawSec, 0.1)
      if (fps < 45) lowTime += accDt
      else lowTime = 0

      if (lowTime >= 3) {
        lowTime = 0
        let nextDpr: number | null = null
        for (const candidate of ladder) {
          if (candidate < currentDpr - 0.001) {
            nextDpr = candidate
            break
          }
        }
        if (nextDpr !== null) {
          currentDpr = nextDpr
          try {
            cb.applyDpr(currentDpr)
          } catch {
            /* ignore */
          }
          const nextTier = tierForDpr(currentDpr)
          if (nextTier !== currentTier) {
            currentTier = nextTier
            try {
              cb.onQualityTier?.(currentTier)
            } catch {
              /* ignore */
            }
          }
        }
      }
    }
  }

  return {
    start(): void {
      if (isRunning) return
      isRunning = true
      lastTs = 0
      resetFpsHistory()
      rafId = requestAnimationFrame(frame)
    },
    stop(): void {
      if (!isRunning) return
      isRunning = false
      try {
        cancelAnimationFrame(rafId)
      } catch {
        /* ignore */
      }
      rafId = 0
    },
    running(): boolean {
      return isRunning
    },
  }
}
