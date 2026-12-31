export interface InputWriter {
  setMove(x: number, y: number): void
  addLook(dx: number, dy: number): void
  setButton(bit: number, down: boolean): void
  setSprint(down: boolean): void
  clearAll(): void
}

export interface PointerController {
  destroy(): void
  clear(): void
  mode(): 'touch' | 'kbm'
}

export interface PointerControllerOptions {
  stickZone: HTMLElement | null
  lookZone: HTMLElement | null
  ring: HTMLElement | null
  nub: HTMLElement | null
  writer: InputWriter
  onFirstMove?: () => void
  onModeChange?: (m: 'touch' | 'kbm') => void
  onPauseKey?: () => void
  canvas?: HTMLElement | null
}

function clamp(value: number, min: number, max: number): number {
  if (value < min) return min
  if (value > max) return max
  return value
}

export function createPointerController(opts: PointerControllerOptions): PointerController {
  const writer = opts.writer
  const stickZone = opts.stickZone
  const lookZone = opts.lookZone
  const ring = opts.ring
  const nub = opts.nub
  const canvas = opts.canvas || null

  let currentMode: 'touch' | 'kbm' = 'kbm'
  try {
    if (typeof window !== 'undefined' && window.matchMedia?.('(pointer: coarse)')?.matches) {
      currentMode = 'touch'
    }
  } catch {
    currentMode = 'kbm'
  }

  let firedFirstMove = false
  const fireFirstMove = (): void => {
    if (firedFirstMove) return
    firedFirstMove = true
    try {
      opts.onFirstMove?.()
    } catch {
      /* ignore */
    }
  }

  const setMode = (next: 'touch' | 'kbm'): void => {
    if (currentMode === next) return
    currentMode = next
    try {
      opts.onModeChange?.(next)
    } catch {
      /* ignore */
    }
  }

  let stickId: number | null = null
  let stickOriginX = 0
  let stickOriginY = 0
  let nubAppliedX = 0
  let nubAppliedY = 0
  let mouseToolId: number | null = null

  const lookPointers = new Map<number, { x: number; y: number }>()
  const keys = new Set<string>()
  const tapTimers = new Map<number, ReturnType<typeof setTimeout>>()
  let interactTimer: ReturnType<typeof setTimeout> | null = null

  const ringRadius = (): number => {
    try {
      const w = ring?.clientWidth || 0
      const h = ring?.clientHeight || 0
      const half = Math.max(w, h) / 2
      return half > 0 ? half : 60
    } catch {
      return 60
    }
  }

  const resetNub = (): void => {
    nubAppliedX = 0
    nubAppliedY = 0
    if (nub) {
      try {
        nub.style.transform = 'translate3d(0px, 0px, 0px)'
      } catch {
        /* ignore */
      }
    }
  }

  const layoutNub = (clientX: number, clientY: number): void => {
    if (!nub) return
    try {
      const rect = nub.getBoundingClientRect()
      const width = rect.width || nub.clientWidth || 0
      const height = rect.height || nub.clientHeight || 0
      const baseCx = rect.left + width / 2 - nubAppliedX
      const baseCy = rect.top + height / 2 - nubAppliedY
      const tx = clientX - baseCx
      const ty = clientY - baseCy
      nubAppliedX = tx
      nubAppliedY = ty
      nub.style.transform = `translate3d(${tx}px, ${ty}px, 0px)`
    } catch {
      /* ignore */
    }
  }

  const layoutRing = (clientX: number, clientY: number): void => {
    if (!ring) return
    try {
      ring.style.transform = 'translate3d(0px, 0px, 0px)'
      ring.style.opacity = '1'
      const rect = ring.getBoundingClientRect()
      const width = rect.width || ring.clientWidth || 0
      const height = rect.height || ring.clientHeight || 0
      const baseCx = rect.left + width / 2
      const baseCy = rect.top + height / 2
      const tx = width > 0 ? clientX - baseCx : clientX
      const ty = height > 0 ? clientY - baseCy : clientY
      ring.style.transform = `translate3d(${tx}px, ${ty}px, 0px)`
    } catch {
      /* ignore */
    }
  }

  const dimRing = (dim: boolean): void => {
    if (!ring) return
    try {
      ring.style.opacity = dim ? '0.35' : '1'
    } catch {
      /* ignore */
    }
  }

  const keyboardVector = (): { x: number; y: number } => {
    const has = (code: string): boolean => keys.has(code)
    let x = 0
    let y = 0
    if (has('KeyD') || has('ArrowRight')) x += 1
    if (has('KeyA') || has('ArrowLeft')) x -= 1
    if (has('KeyW') || has('ArrowUp')) y += 1
    if (has('KeyS') || has('ArrowDown')) y -= 1
    const len = Math.hypot(x, y)
    if (len > 1) {
      x /= len
      y /= len
    }
    return { x, y }
  }

  const applyKeyboardMove = (): void => {
    if (stickId !== null) return
    const vec = keyboardVector()
    try {
      writer.setMove(vec.x, vec.y)
    } catch {
      /* ignore */
    }
  }

  const tapButton = (bit: number, holdMs: number): void => {
    const existing = tapTimers.get(bit)
    if (existing) clearTimeout(existing)
    try {
      writer.setButton(bit, true)
    } catch {
      /* ignore */
    }
    const timer = setTimeout(() => {
      tapTimers.delete(bit)
      try {
        writer.setButton(bit, false)
      } catch {
        /* ignore */
      }
    }, holdMs)
    tapTimers.set(bit, timer)
  }

  const clearTimers = (): void => {
    for (const timer of tapTimers.values()) clearTimeout(timer)
    tapTimers.clear()
    if (interactTimer) {
      clearTimeout(interactTimer)
      interactTimer = null
    }
  }

  const safetyClear = (): void => {
    stickId = null
    mouseToolId = null
    lookPointers.clear()
    keys.clear()
    clearTimers()
    resetNub()
    dimRing(true)
    try {
      writer.clearAll()
    } catch {
      /* ignore */
    }
    try {
      if (typeof document !== 'undefined' && document.pointerLockElement && document.exitPointerLock) {
        document.exitPointerLock()
      }
    } catch {
      /* ignore */
    }
  }

  const tryCapture = (target: any, pointerId: number): void => {
    try {
      if (target && typeof target.setPointerCapture === 'function') target.setPointerCapture(pointerId)
    } catch {
      /* ignore */
    }
  }

  const startMouseTool = (event: PointerEvent): void => {
    if (event.pointerType !== 'mouse' || event.button !== 0) return
    if (mouseToolId !== null) return
    tryCapture(event.currentTarget, event.pointerId)
    mouseToolId = event.pointerId
    try {
      writer.setButton(2, true)
    } catch {
      /* ignore */
    }
    try {
      const target: any = canvas as any
      if (target && typeof target.requestPointerLock === 'function') {
        const result = target.requestPointerLock()
        if (result && typeof result.catch === 'function') result.catch(() => undefined)
      }
    } catch {
      /* ignore */
    }
  }

  const onPointerMode = (event: PointerEvent): void => {
    if (event.pointerType === 'touch' || event.pointerType === 'pen') setMode('touch')
    else if (event.pointerType === 'mouse') setMode('kbm')
  }

  const onStickDown = (event: PointerEvent): void => {
    try {
      event.preventDefault()
    } catch {
      /* ignore */
    }
    if (event.pointerType === 'mouse') {
      setMode('kbm')
      startMouseTool(event)
      return
    }
    if (event.pointerType === 'touch' || event.pointerType === 'pen') setMode('touch')
    if (stickId !== null) return
    stickId = event.pointerId
    stickOriginX = event.clientX
    stickOriginY = event.clientY
    tryCapture(stickZone, event.pointerId)
    resetNub()
    layoutRing(event.clientX, event.clientY)
    layoutNub(event.clientX, event.clientY)
  }

  const onLookDown = (event: PointerEvent): void => {
    try {
      event.preventDefault()
    } catch {
      /* ignore */
    }
    if (event.pointerType === 'mouse') {
      setMode('kbm')
      startMouseTool(event)
      return
    }
    if (event.pointerType === 'touch' || event.pointerType === 'pen') setMode('touch')
    lookPointers.set(event.pointerId, { x: event.clientX, y: event.clientY })
    tryCapture(lookZone, event.pointerId)
  }

  const onPointerMove = (event: PointerEvent): void => {
    if (stickId !== null && event.pointerId === stickId) {
      fireFirstMove()
      const radius = ringRadius()
      const dx = event.clientX - stickOriginX
      const dy = event.clientY - stickOriginY
      const len = Math.hypot(dx, dy)
      let clampedX = dx
      let clampedY = dy
      if (len > radius && len > 0) {
        clampedX = (dx / len) * radius
        clampedY = (dy / len) * radius
      }
      layoutNub(stickOriginX + clampedX, stickOriginY + clampedY)
      const nx = clamp(clampedX / radius, -1, 1)
      const ny = clamp(-clampedY / radius, -1, 1)
      const mag = Math.hypot(nx, ny)
      try {
        if (mag < 0.12) writer.setMove(0, 0)
        else writer.setMove(nx, ny)
      } catch {
        /* ignore */
      }
      return
    }
    const look = lookPointers.get(event.pointerId)
    if (look) {
      fireFirstMove()
      const dx = event.clientX - look.x
      const dy = event.clientY - look.y
      look.x = event.clientX
      look.y = event.clientY
      try {
        writer.addLook(-dx * 0.0045, dy * 0.0045)
      } catch {
        /* ignore */
      }
    }
  }

  const onPointerUp = (event: PointerEvent): void => {
    if (mouseToolId === event.pointerId) {
      mouseToolId = null
      try {
        writer.setButton(2, false)
      } catch {
        /* ignore */
      }
    }
    if (stickId !== null && event.pointerId === stickId) {
      stickId = null
      resetNub()
      dimRing(true)
      const vec = keyboardVector()
      try {
        if (vec.x !== 0 || vec.y !== 0) writer.setMove(vec.x, vec.y)
        else writer.setMove(0, 0)
      } catch {
        /* ignore */
      }
    }
    if (lookPointers.has(event.pointerId)) lookPointers.delete(event.pointerId)
  }

  const onPointerCancel = (_event: PointerEvent): void => {
    safetyClear()
  }

  const onLostPointerCapture = (event: PointerEvent): void => {
    onPointerUp(event)
  }

  const onContextMenu = (event: Event): void => {
    try {
      event.preventDefault()
    } catch {
      /* ignore */
    }
  }

  const onCanvasDown = (event: PointerEvent): void => {
    if (event.pointerType === 'mouse') setMode('kbm')
    else setMode('touch')
    startMouseTool(event)
  }

  const onLockedMouseMove = (event: MouseEvent): void => {
    try {
      if (typeof document === 'undefined') return
      if (!canvas || document.pointerLockElement !== canvas) return
      fireFirstMove()
      writer.addLook(-event.movementX * 0.0025, event.movementY * 0.0025)
    } catch {
      /* ignore */
    }
  }

  const onKeyDown = (event: KeyboardEvent): void => {
    if (typeof document !== 'undefined' && document.querySelector('[aria-modal="true"]')) return
    setMode('kbm')
    const code = event.code || ''
    const movementCodes = ['KeyW', 'KeyA', 'KeyS', 'KeyD', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight']
    if (movementCodes.includes(code) || code === 'Space') {
      try {
        event.preventDefault()
      } catch {
        /* ignore */
      }
    }
    keys.add(code)
    applyKeyboardMove()
    if (code === 'ShiftLeft' || code === 'ShiftRight') {
      writer.setSprint(true)
    }
    if (movementCodes.includes(code)) fireFirstMove()
    if (event.repeat) return
    if (code === 'Space') {
      try {
        writer.setButton(0, true)
      } catch {
        /* ignore */
      }
    } else if (code === 'KeyB' && !event.ctrlKey && !event.metaKey && !event.altKey) {
      tapButton(1, 90)
    } else if (code === 'KeyE') {
      try {
        writer.setButton(3, true)
      } catch {
        /* ignore */
      }
      if (interactTimer) clearTimeout(interactTimer)
      interactTimer = setTimeout(() => {
        interactTimer = null
        try {
          writer.setButton(3, false)
        } catch {
          /* ignore */
        }
      }, 80)
    } else if (code === 'KeyQ') {
      try {
        writer.setButton(2, true)
      } catch {
        /* ignore */
      }
    } else if (code === 'Digit1') {
      tapButton(5, 90)
    } else if (code === 'Digit2') {
      tapButton(6, 90)
    } else if (code === 'Digit3') {
      tapButton(7, 90)
    } else if (code === 'Escape' || code === 'KeyP') {
      try {
        opts.onPauseKey?.()
      } catch {
        /* ignore */
      }
    }
  }

  const onKeyUp = (event: KeyboardEvent): void => {
    const code = event.code || ''
    keys.delete(code)
    applyKeyboardMove()
    if (code === 'Space') {
      try {
        writer.setButton(0, false)
      } catch {
        /* ignore */
      }
    } else if (code === 'ShiftLeft' || code === 'ShiftRight') {
      writer.setSprint(keys.has('ShiftLeft') || keys.has('ShiftRight'))
    } else if (code === 'KeyE') {
      if (interactTimer) {
        clearTimeout(interactTimer)
        interactTimer = null
      }
      try {
        writer.setButton(3, false)
      } catch {
        /* ignore */
      }
    } else if (code === 'KeyQ') {
      try {
        writer.setButton(2, false)
      } catch {
        /* ignore */
      }
    }
  }

  const onBlur = (): void => {
    safetyClear()
  }

  const onVisibility = (): void => {
    try {
      if (typeof document !== 'undefined' && document.hidden) safetyClear()
    } catch {
      /* ignore */
    }
  }

  try {
    stickZone?.addEventListener('pointerdown', onStickDown, { passive: false })
    stickZone?.addEventListener('contextmenu', onContextMenu)
  } catch {
    /* ignore */
  }
  try {
    lookZone?.addEventListener('pointerdown', onLookDown, { passive: false })
    lookZone?.addEventListener('contextmenu', onContextMenu)
  } catch {
    /* ignore */
  }
  try {
    canvas?.addEventListener('pointerdown', onCanvasDown)
    canvas?.addEventListener('contextmenu', onContextMenu)
  } catch {
    /* ignore */
  }
  try {
    window.addEventListener('pointermove', onPointerMove, { passive: false })
    window.addEventListener('pointerup', onPointerUp)
    window.addEventListener('pointercancel', onPointerCancel)
    window.addEventListener('lostpointercapture', onLostPointerCapture)
    window.addEventListener('pointerdown', onPointerMode)
    window.addEventListener('keydown', onKeyDown)
    window.addEventListener('keyup', onKeyUp)
    window.addEventListener('blur', onBlur)
    document.addEventListener('mousemove', onLockedMouseMove)
    document.addEventListener('visibilitychange', onVisibility)
  } catch {
    /* ignore */
  }

  dimRing(true)

  return {
    destroy(): void {
      clearTimers()
      try {
        stickZone?.removeEventListener('pointerdown', onStickDown)
        stickZone?.removeEventListener('contextmenu', onContextMenu)
      } catch {
        /* ignore */
      }
      try {
        lookZone?.removeEventListener('pointerdown', onLookDown)
        lookZone?.removeEventListener('contextmenu', onContextMenu)
      } catch {
        /* ignore */
      }
      try {
        canvas?.removeEventListener('pointerdown', onCanvasDown)
        canvas?.removeEventListener('contextmenu', onContextMenu)
      } catch {
        /* ignore */
      }
      try {
        window.removeEventListener('pointermove', onPointerMove)
        window.removeEventListener('pointerup', onPointerUp)
        window.removeEventListener('pointercancel', onPointerCancel)
        window.removeEventListener('lostpointercapture', onLostPointerCapture)
        window.removeEventListener('pointerdown', onPointerMode)
        window.removeEventListener('keydown', onKeyDown)
        window.removeEventListener('keyup', onKeyUp)
        window.removeEventListener('blur', onBlur)
        document.removeEventListener('mousemove', onLockedMouseMove)
        document.removeEventListener('visibilitychange', onVisibility)
      } catch {
        /* ignore */
      }
      stickId = null
      mouseToolId = null
      lookPointers.clear()
      keys.clear()
      resetNub()
      dimRing(true)
      try {
        writer.clearAll()
      } catch {
        /* ignore */
      }
    },
    clear(): void {
      safetyClear()
    },
    mode(): 'touch' | 'kbm' {
      return currentMode
    },
  }
}
