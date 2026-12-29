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

export function createDebugOverlay(el: HTMLElement): { update(s: DebugStats): void; destroy(): void } {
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
        el.textContent =
          `FPS ${Math.round(s.fps)} | ms ${s.ms.toFixed(1)} | draws ${s.draws} tris ${s.tris} | ` +
          `DPR ${s.dpr.toFixed(2)} | pos (${s.x.toFixed(1)}, ${s.z.toFixed(1)}) | court ${s.distCourt.toFixed(1)}m | ` +
          `monkeys ${s.monkeys} | ${s.backend} | bossPhase ${s.bossPhase} | ${flagText}`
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
