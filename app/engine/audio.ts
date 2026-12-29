const SFX_NAMES: string[] = [
  'step_skate',
  'coin_bank',
  'monkey_chatter',
  'hit_screech',
  'tool_fire',
  'court_bell',
  'boss_slam',
  'shop_chime',
]

const POLYPHONY: Record<number, number> = {
  1: 2,
  2: 3,
  3: 2,
  4: 2,
  5: 2,
  6: 1,
  7: 2,
  8: 1,
}

const SPATIAL_IDS = new Set<number>([3, 4, 6, 7])
const SYNTH_FREQ: Record<number, number> = {
  1: 220,
  2: 880,
  3: 1400,
  4: 320,
  5: 180,
  6: 660,
  7: 90,
  8: 990,
}

export class GameAudio {
  private ctx: any = null
  private master: any = null
  private enabled = true
  private encoded = new Map<number, ArrayBuffer>()
  private buffers: Array<any | null> = [null, null, null, null, null, null, null, null]
  private counts: number[] = [0, 0, 0, 0, 0, 0, 0, 0, 0]

  constructor() {
    this.buffers = [null, null, null, null, null, null, null, null]
    this.counts = [0, 0, 0, 0, 0, 0, 0, 0, 0]
  }

  private ensureContext(): any {
    if (this.ctx) return this.ctx
    try {
      const Ctor = (typeof window !== 'undefined' ? (window as any).AudioContext || (window as any).webkitAudioContext : null)
      if (!Ctor) return null
      this.ctx = new Ctor()
      this.master = this.ctx.createGain()
      this.master.gain.value = this.enabled ? 0.9 : 0
      this.master.connect(this.ctx.destination)
      return this.ctx
    } catch {
      this.ctx = null
      this.master = null
      return null
    }
  }

  private makeSynthBuffer(id: number): any {
    const ctx = this.ensureContext()
    if (!ctx) return null
    try {
      const duration = id === 6 ? 0.6 : 0.28
      const sampleRate = ctx.sampleRate || 44100
      const length = Math.max(1, Math.floor(sampleRate * duration))
      const buffer = ctx.createBuffer(1, length, sampleRate)
      const data = buffer.getChannelData(0)
      const freq = SYNTH_FREQ[id] || 440
      const noisy = id === 1 || id === 3 || id === 5 || id === 7
      for (let i = 0; i < length; i += 1) {
        const t = i / sampleRate
        const env = Math.exp(-t * (id === 6 ? 5 : 11))
        let value = Math.sin(2 * Math.PI * freq * t) * 0.55 * env
        if (noisy) value += (Math.random() * 2 - 1) * 0.22 * env
        if (id === 4) value = Math.sin(2 * Math.PI * (freq - t * 350) * t) * 0.5 * env
        if (id === 3) {
          const gate = Math.sin(2 * Math.PI * 18 * t) > 0 ? 1 : 0.25
          value *= gate
        }
        data[i] = Math.max(-1, Math.min(1, value))
      }
      return buffer
    } catch {
      return null
    }
  }

  unlock(): void {
    const ctx = this.ensureContext()
    if (!ctx) return
    try {
      if (ctx.state !== 'running' && typeof ctx.resume === 'function') {
        const result = ctx.resume()
        if (result && typeof result.catch === 'function') result.catch(() => undefined)
      }
    } catch {
      /* ignore */
    }
    for (const [index, bytes] of this.encoded) {
      this.encoded.delete(index)
      void this.decode(ctx, index, bytes)
    }
  }

  resume(): void {
    this.unlock()
  }

  setEnabled(on: boolean): void {
    this.enabled = on
    try {
      if (this.master && this.master.gain) this.master.gain.value = on ? 0.9 : 0
    } catch {
      /* ignore */
    }
  }

  async loadAll(baseUrl: string = '/'): Promise<void> {
    const base = baseUrl.endsWith('/') ? baseUrl : `${baseUrl}/`
    const jobs = SFX_NAMES.map(async (name: string, index: number) => {
      try {
        const response = await fetch(`${base}assets/block1/sfx/${name}.m4a`)
        if (!response.ok) throw new Error(`SFX ${response.status}`)
        const raw = await response.arrayBuffer()
        if (this.ctx) await this.decode(this.ctx, index, raw)
        else this.encoded.set(index, raw)
      } catch {
        this.buffers[index] = null
      }
    })
    await Promise.all(jobs)
  }

  private async decode(ctx: AudioContext, index: number, raw: ArrayBuffer): Promise<void> {
    try {
      const buffer = await ctx.decodeAudioData(raw)
      if (this.ctx === ctx) this.buffers[index] = buffer
    } catch {
      if (this.ctx === ctx) this.buffers[index] = this.makeSynthBuffer(index + 1)
    }
  }

  setListener(x: number, y: number, z: number, yaw: number): void {
    if (!this.ctx || !this.ctx.listener) return
    const listener: any = this.ctx.listener
    const fx = -Math.sin(yaw)
    const fz = -Math.cos(yaw)
    try {
      if ('positionX' in listener) {
        listener.positionX.value = x
        listener.positionY.value = y
        listener.positionZ.value = z
        listener.forwardX.value = fx
        listener.forwardY.value = 0
        listener.forwardZ.value = fz
        listener.upX.value = 0
        listener.upY.value = 1
        listener.upZ.value = 0
      } else if (typeof listener.setPosition === 'function') {
        listener.setPosition(x, y, z)
        if (typeof listener.setOrientation === 'function') listener.setOrientation(fx, 0, fz, 0, 1, 0)
      }
    } catch {
      /* ignore */
    }
  }

  play(id: number, x: number, y: number, z: number): void {
    if (!this.enabled) return
    const ctx = this.ctx
    if (!ctx || !this.master) return
    if (!Number.isInteger(id) || id < 1 || id > 8) return
    const cap = POLYPHONY[id] || 1
    if ((this.counts[id] as number) >= cap) return
    this.counts[id] = (this.counts[id] as number) + 1

    let buffer = this.buffers[id - 1]
    if (!buffer) {
      buffer = this.makeSynthBuffer(id)
      this.buffers[id - 1] = buffer
    }

    let source: any = null
    try {
      source = ctx.createBufferSource()
      if (buffer) source.buffer = buffer
      if (id === 1 || id === 3) source.playbackRate.value = 0.92 + Math.random() * 0.16

      let released = false
      source.onended = (): void => {
        if (released) return
        released = true
        this.counts[id] = Math.max(0, (this.counts[id] as number) - 1)
      }

      if (SPATIAL_IDS.has(id)) {
        const panner: any = ctx.createPanner()
        panner.panningModel = 'equalpower'
        panner.distanceModel = 'inverse'
        panner.refDistance = id === 6 ? 12 : 4
        panner.maxDistance = id === 6 ? 200 : 40
        panner.rolloffFactor = 1
        try {
          if ('positionX' in panner) {
            panner.positionX.value = x
            panner.positionY.value = y
            panner.positionZ.value = z
          } else if (typeof panner.setPosition === 'function') {
            panner.setPosition(x, y, z)
          }
        } catch {
          /* ignore */
        }
        source.connect(panner)
        panner.connect(this.master)
      } else {
        source.connect(this.master)
      }
      source.start()
    } catch {
      try {
        if (source) source.onended = null
      } catch {
        /* ignore */
      }
      this.counts[id] = Math.max(0, (this.counts[id] as number) - 1)
    }
  }

  dispose(): void {
    this.encoded.clear()
    try {
      this.master?.disconnect?.()
    } catch {
      /* ignore */
    }
    try {
      const result = this.ctx?.close?.()
      if (result && typeof result.catch === 'function') result.catch(() => undefined)
    } catch {
      /* ignore */
    }
    this.ctx = null
    this.master = null
    this.counts = [0, 0, 0, 0, 0, 0, 0, 0, 0]
  }
}
