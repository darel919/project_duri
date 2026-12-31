type SfxId = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8

type SfxSpatialSpec =
  | { enabled: false }
  | { enabled: true; refDistance: number; maxDistance: number }

type SfxSpec = {
  id: SfxId
  file: string
  maxDuration: number
  polyphony: number
  spatial: SfxSpatialSpec
  synthFrequency: number
  synthNoise: boolean
}

const SFX_CATALOG: Readonly<Record<SfxId, SfxSpec>> = {
  1: {
    id: 1,
    file: 'step_skate.m4a',
    maxDuration: 0.25,
    polyphony: 2,
    spatial: { enabled: false },
    synthFrequency: 220,
    synthNoise: true,
  },
  2: {
    id: 2,
    file: 'coin_bank.m4a',
    maxDuration: 0.4,
    polyphony: 3,
    spatial: { enabled: false },
    synthFrequency: 880,
    synthNoise: false,
  },
  3: {
    id: 3,
    file: 'monkey_chatter.m4a',
    maxDuration: 0.7,
    polyphony: 2,
    spatial: { enabled: true, refDistance: 4, maxDistance: 40 },
    synthFrequency: 1400,
    synthNoise: true,
  },
  4: {
    id: 4,
    file: 'hit_screech.m4a',
    maxDuration: 0.6,
    polyphony: 2,
    spatial: { enabled: true, refDistance: 4, maxDistance: 40 },
    synthFrequency: 320,
    synthNoise: false,
  },
  5: {
    id: 5,
    file: 'tool_fire.m4a',
    maxDuration: 0.8,
    polyphony: 2,
    spatial: { enabled: false },
    synthFrequency: 180,
    synthNoise: true,
  },
  6: {
    id: 6,
    file: 'court_bell.m4a',
    maxDuration: 1.5,
    polyphony: 1,
    spatial: { enabled: true, refDistance: 12, maxDistance: 200 },
    synthFrequency: 660,
    synthNoise: false,
  },
  7: {
    id: 7,
    file: 'boss_slam.m4a',
    maxDuration: 1.1,
    polyphony: 2,
    spatial: { enabled: true, refDistance: 4, maxDistance: 40 },
    synthFrequency: 90,
    synthNoise: true,
  },
  8: {
    id: 8,
    file: 'shop_chime.m4a',
    maxDuration: 0.5,
    polyphony: 1,
    spatial: { enabled: false },
    synthFrequency: 990,
    synthNoise: false,
  },
}

type ActiveVoice = {
  id: SfxId
  source: any
  spatialNode: any | null
  released: boolean
}

function isSfxId(id: number): id is SfxId {
  return Number.isInteger(id) && id >= 1 && id <= 8
}

export class GameAudio {
  private ctx: any = null
  private master: any = null
  private enabled = true
  private encoded = new Map<SfxId, ArrayBuffer>()
  private buffers = new Map<SfxId, any>()
  private counts: Record<SfxId, number> = {
    1: 0,
    2: 0,
    3: 0,
    4: 0,
    5: 0,
    6: 0,
    7: 0,
    8: 0,
  }
  private voices = new Set<ActiveVoice>()

  private ensureContext(): any {
    if (this.ctx) return this.ctx
    try {
      const Ctor =
        typeof window !== 'undefined'
          ? (window as any).AudioContext || (window as any).webkitAudioContext
          : null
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

  private makeSynthBuffer(spec: SfxSpec): any {
    const ctx = this.ensureContext()
    if (!ctx) return null
    try {
      const sampleRate = ctx.sampleRate || 44100
      const length = Math.max(1, Math.floor(sampleRate * spec.maxDuration))
      const buffer = ctx.createBuffer(1, length, sampleRate)
      const data = buffer.getChannelData(0)
      for (let i = 0; i < length; i += 1) {
        const t = i / sampleRate
        const envelope = Math.exp(-t * (spec.id === 6 ? 5 : 11))
        let value = Math.sin(2 * Math.PI * spec.synthFrequency * t) * 0.55 * envelope
        if (spec.synthNoise) value += (Math.random() * 2 - 1) * 0.22 * envelope
        if (spec.id === 4) value = Math.sin(2 * Math.PI * (spec.synthFrequency - t * 350) * t) * 0.5 * envelope
        if (spec.id === 3) {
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

  private releaseVoice(voice: ActiveVoice): void {
    if (voice.released) return
    voice.released = true
    this.voices.delete(voice)
    this.counts[voice.id] = Math.max(0, this.counts[voice.id] - 1)
    try {
      voice.source.onended = null
    } catch {
      /* ignore */
    }
    try {
      voice.source.disconnect?.()
    } catch {
      /* ignore */
    }
    try {
      voice.spatialNode?.disconnect?.()
    } catch {
      /* ignore */
    }
  }

  private releaseAllVoices(): void {
    for (const voice of Array.from(this.voices)) {
      try {
        voice.source.stop?.()
      } catch {
        /* ignore */
      }
      this.releaseVoice(voice)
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
    for (const [id, bytes] of this.encoded) {
      this.encoded.delete(id)
      void this.decode(ctx, id, bytes)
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
    const jobs = (Object.values(SFX_CATALOG) as SfxSpec[]).map(async (spec) => {
      try {
        const response = await fetch(`${base}assets/block1/sfx/${spec.file}`)
        if (!response.ok) throw new Error(`SFX ${response.status}`)
        const raw = await response.arrayBuffer()
        if (this.ctx) await this.decode(this.ctx, spec.id, raw)
        else this.encoded.set(spec.id, raw)
      } catch {
        this.buffers.delete(spec.id)
      }
    })
    await Promise.all(jobs)
  }

  private async decode(ctx: any, id: SfxId, raw: ArrayBuffer): Promise<void> {
    try {
      const buffer = await ctx.decodeAudioData(raw)
      if (this.ctx === ctx) this.buffers.set(id, buffer)
    } catch {
      if (this.ctx === ctx) this.buffers.set(id, this.makeSynthBuffer(SFX_CATALOG[id]))
    }
  }

  setListener(x: number, y: number, z: number, yaw: number): void {
    this.setListenerDirection(x, y, z, -Math.sin(yaw), 0, -Math.cos(yaw))
  }

  setListenerTransform(x: number, y: number, z: number, lookX: number, lookY: number, lookZ: number): void {
    const forwardX = lookX - x
    const forwardY = lookY - y
    const forwardZ = lookZ - z
    const length = Math.hypot(forwardX, forwardY, forwardZ)
    if (!(length > 0) || !Number.isFinite(length)) return
    this.setListenerDirection(x, y, z, forwardX / length, forwardY / length, forwardZ / length)
  }

  private setListenerDirection(x: number, y: number, z: number, forwardX: number, forwardY: number, forwardZ: number): void {
    if (!this.ctx || !this.ctx.listener) return
    const listener: any = this.ctx.listener
    try {
      if ('positionX' in listener) {
        listener.positionX.value = x
        listener.positionY.value = y
        listener.positionZ.value = z
        listener.forwardX.value = forwardX
        listener.forwardY.value = forwardY
        listener.forwardZ.value = forwardZ
        listener.upX.value = 0
        listener.upY.value = 1
        listener.upZ.value = 0
      } else if (typeof listener.setPosition === 'function') {
        listener.setPosition(x, y, z)
        if (typeof listener.setOrientation === 'function') listener.setOrientation(forwardX, forwardY, forwardZ, 0, 1, 0)
      }
    } catch {
      /* ignore */
    }
  }

  play(id: number, x: number, y: number, z: number): void {
    if (!this.enabled || !isSfxId(id)) return
    const spec = SFX_CATALOG[id]
    const ctx = this.ctx
    if (!ctx || !this.master || this.counts[id] >= spec.polyphony) return
    this.counts[id] += 1

    let source: any = null
    try {
      source = ctx.createBufferSource()
    } catch {
      this.counts[id] = Math.max(0, this.counts[id] - 1)
      return
    }
    const voice: ActiveVoice = { id, source, spatialNode: null, released: false }
    this.voices.add(voice)
    source.onended = (): void => this.releaseVoice(voice)

    try {
      const buffer = this.buffers.get(id) || this.makeSynthBuffer(spec)
      if (buffer) {
        this.buffers.set(id, buffer)
        source.buffer = buffer
      }
      if (id === 1 || id === 3) source.playbackRate.value = 0.92 + Math.random() * 0.16

      if (spec.spatial.enabled) {
        const panner: any = ctx.createPanner()
        voice.spatialNode = panner
        panner.panningModel = 'equalpower'
        panner.distanceModel = 'inverse'
        panner.refDistance = spec.spatial.refDistance
        panner.maxDistance = spec.spatial.maxDistance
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
      source.start(0, 0, spec.maxDuration)
    } catch {
      this.releaseVoice(voice)
    }
  }

  dispose(): void {
    this.releaseAllVoices()
    this.encoded.clear()
    this.buffers.clear()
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
    this.counts = { 1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 0, 7: 0, 8: 0 }
  }
}
