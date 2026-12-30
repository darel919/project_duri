/* @ts-ignore */
import * as THREE from 'three'
import { disposeKtx2Workers, finishKtx2Uploads } from './assets'

export type GraphicsMode = 'auto' | 'low'
export type GpuTimingStatus = 'disabled' | 'supported' | 'unsupported'

export interface RendererHandle {
  renderer: any
  scene: any
  camera: any
  sun: any
  backend: 'webgpu' | 'webgl2'
  gpuTimingStatus: GpuTimingStatus
  graphicsMode: GraphicsMode
  setGraphicsMode(mode: GraphicsMode): void
  applyAutoQuality(tier: number): void
  resize(): void
  render(): void
  warmup(objects: any[]): Promise<void>
  onContextLost(callback: () => void): void
  dispose(): void
  envSet?(texture: any): void
}

export const SHADOW_MAP_SIZE = 1024
export const SHADOW_FRUSTUM_WIDTH = 25

const FOG_COLOR = 0xcfe4d8
const FOG_DENSITY: Record<GraphicsMode, number> = { auto: 0.005, low: 0.006 }
const CAMERA_FAR: Record<GraphicsMode, number> = { auto: 350, low: 260 }
const QUALITY_DPR = [1.5, 1.25, 1.0]

function initialAspect(canvas: HTMLCanvasElement): number {
  const width = canvas.clientWidth || (typeof window !== 'undefined' ? window.innerWidth : 1)
  const height = canvas.clientHeight || (typeof window !== 'undefined' ? window.innerHeight : 1)
  return width > 0 && height > 0 ? width / height : 1
}

function forceWebglFromUrl(): boolean {
  try {
    return new URLSearchParams(window.location.search).get('renderer') === 'webgl'
  } catch {
    return false
  }
}

function dprForMode(mode: GraphicsMode, tier: number): number {
  if (mode === 'low') return 1
  const raw = typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1
  const tierLimit = QUALITY_DPR[Math.max(0, Math.min(QUALITY_DPR.length - 1, tier))] ?? 1
  return Math.min(raw, 1.5, tierLimit)
}

async function createWebgpuRenderer(Ctor: any, canvas: HTMLCanvasElement, forceWebGL: boolean): Promise<any> {
  let candidate: any = null
  try {
    candidate = new Ctor({
      canvas,
      antialias: false,
      preserveDrawingBuffer: false,
      powerPreference: 'high-performance',
      forceWebGL,
    })
    if (typeof candidate.init === 'function') await candidate.init()
    return candidate
  } catch (error) {
    try {
      candidate?.dispose?.()
    } catch {
      void 0
    }
    try {
      candidate?.forceContextLoss?.()
    } catch {
      void 0
    }
    throw error
  }
}

function disposeTarget(target: any): void {
  try {
    target?.dispose?.()
  } catch {
    void 0
  }
}

export async function createRenderer(
  canvas: HTMLCanvasElement,
  opts: {
    graphicsMode: GraphicsMode
    onContextLost?: () => void
    enableGpuTiming?: boolean
    onGpuTimingSample?: (durationMs: number) => void
  },
): Promise<RendererHandle> {
  let graphicsMode = opts.graphicsMode
  let qualityTier = 0
  let renderer: any = null
  let backend: 'webgpu' | 'webgl2' = 'webgl2'
  let webgpuModule: any = null

  try {
    webgpuModule = await import('three/webgpu')
  } catch {
    webgpuModule = null
  }

  const WebGPURenderer = webgpuModule?.WebGPURenderer
  if (typeof WebGPURenderer === 'function') {
    const forceWebGL = forceWebglFromUrl()
    try {
      renderer = await createWebgpuRenderer(WebGPURenderer, canvas, forceWebGL)
      backend = renderer?.backend?.isWebGPUBackend === true ? 'webgpu' : 'webgl2'
    } catch {
      if (!forceWebGL) {
        try {
          renderer = await createWebgpuRenderer(WebGPURenderer, canvas, true)
          backend = 'webgl2'
        } catch {
          renderer = null
        }
      }
    }
  }

  if (!renderer) {
    renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: false,
      preserveDrawingBuffer: false,
      powerPreference: 'high-performance',
    })
    backend = 'webgl2'
  }

  let gpuTimer: any = null
  let gpuTimingStatus: GpuTimingStatus = opts.enableGpuTiming === true ? 'unsupported' : 'disabled'
  if (opts.enableGpuTiming === true) {
    try {
      const GPUTimer = webgpuModule?.GPUTimer
      if (typeof GPUTimer === 'function' && renderer?.backend?.hasTimestamp === true) {
        gpuTimer = new GPUTimer(renderer)
        gpuTimingStatus = 'supported'
      }
    } catch {
      gpuTimer = null
      gpuTimingStatus = 'unsupported'
    }
  }

  try {
    renderer.info.autoReset = false
  } catch {
    void 0
  }

  try {
    renderer.toneMapping = THREE.ACESFilmicToneMapping
    renderer.toneMappingExposure = 1.05
    renderer.outputColorSpace = THREE.SRGBColorSpace
  } catch {
    void 0
  }
  try {
    renderer.shadowMap.enabled = graphicsMode !== 'low'
    renderer.shadowMap.type = THREE.PCFShadowMap
  } catch {
    void 0
  }
  try {
    renderer.setPixelRatio(dprForMode(graphicsMode, qualityTier))
  } catch {
    void 0
  }

  const scene: any = new THREE.Scene()
  scene.background = new THREE.Color(FOG_COLOR)
  scene.fog = new THREE.FogExp2(FOG_COLOR, FOG_DENSITY[graphicsMode])

  const camera: any = new THREE.PerspectiveCamera(65, initialAspect(canvas), 0.1, CAMERA_FAR[graphicsMode])
  camera.position.set(0, 3, 8)
  camera.lookAt(0, 1, 0)

  const hemisphere: any = new THREE.HemisphereLight(0xfff3d9, 0x8a7f63, 0.75)
  scene.add(hemisphere)

  const sun: any = new THREE.DirectionalLight(0xffe3b3, 2.4)
  sun.castShadow = graphicsMode !== 'low'
  sun.position.set(30, 45, 20)
  try {
    sun.shadow.mapSize.set(SHADOW_MAP_SIZE, SHADOW_MAP_SIZE)
    const shadowCamera = sun.shadow.camera
    shadowCamera.left = -SHADOW_FRUSTUM_WIDTH / 2
    shadowCamera.right = SHADOW_FRUSTUM_WIDTH / 2
    shadowCamera.top = SHADOW_FRUSTUM_WIDTH / 2
    shadowCamera.bottom = -SHADOW_FRUSTUM_WIDTH / 2
    shadowCamera.near = 1
    shadowCamera.far = 140
    shadowCamera.layers.enable(1)
    shadowCamera.updateProjectionMatrix()
    sun.shadow.bias = -0.0004
    sun.shadow.normalBias = 0.03
  } catch {
    void 0
  }
  scene.add(sun)
  scene.add(sun.target)

  const lostCallbacks: Array<() => void> = []
  if (opts.onContextLost) lostCallbacks.push(opts.onContextLost)
  let lostNotified = false
  let disposed = false
  let environmentTarget: any = null
  let environmentSource: any = null

  const notifyLost = (): void => {
    if (lostNotified || disposed) return
    lostNotified = true
    for (const callback of lostCallbacks.slice()) {
      try {
        callback()
      } catch {
        void 0
      }
    }
  }

  const onLost = (event: Event): void => {
    try {
      event.preventDefault()
    } catch {
      void 0
    }
    notifyLost()
  }

  const onRestored = (): void => {
    lostNotified = false
    resize()
  }

  canvas.addEventListener('webglcontextlost', onLost)
  canvas.addEventListener('webglcontextrestored', onRestored)

  try {
    const deviceLost = renderer?.backend?.device?.lost
    if (deviceLost && typeof deviceLost.then === 'function') {
      deviceLost.then(() => notifyLost(), () => undefined)
    }
  } catch {
    void 0
  }

  function resize(): void {
    const width = canvas.clientWidth || (typeof window !== 'undefined' ? window.innerWidth : 1)
    const height = canvas.clientHeight || (typeof window !== 'undefined' ? window.innerHeight : 1)
    if (!(width > 0 && height > 0)) return
    try {
      renderer.setSize(width, height, false)
      camera.aspect = width / height
      camera.updateProjectionMatrix()
    } catch {
      void 0
    }
  }

  function render(): void {
    const timer = gpuTimer
    let gpuTimerStarted = false
    if (timer) {
      try {
        timer.begin()
        gpuTimerStarted = true
      } catch {
        gpuTimer = null
        gpuTimingStatus = 'unsupported'
      }
    }
    try {
      renderer.info?.reset?.()
      const result = renderer.render(scene, camera)
      if (result && typeof result.catch === 'function') result.catch(() => undefined)
    } catch {
      void 0
    } finally {
      if (gpuTimerStarted && timer) {
        try {
          const result: Promise<{ delta: number } | null> = timer.end()
          void result.then((measurement) => {
            if (disposed) return
            if (measurement === null) {
              if (gpuTimer !== timer) return
              gpuTimer = null
              gpuTimingStatus = 'unsupported'
              return
            }
            if (gpuTimer !== timer || gpuTimingStatus !== 'supported') return
            const durationMs = measurement.delta
            if (!Number.isFinite(durationMs) || durationMs < 0) {
              gpuTimer = null
              gpuTimingStatus = 'unsupported'
              return
            }
            try {
              opts.onGpuTimingSample?.(durationMs)
            } catch {
              void 0
            }
          }, () => {
            if (disposed) return
            if (gpuTimer === timer) {
              gpuTimer = null
              gpuTimingStatus = 'unsupported'
            }
          })
        } catch {
          if (gpuTimer === timer) {
            gpuTimer = null
            gpuTimingStatus = 'unsupported'
          }
        }
      }
    }
  }

  const handle: RendererHandle = {
    renderer,
    scene,
    camera,
    sun,
    backend,
    get gpuTimingStatus(): GpuTimingStatus {
      return gpuTimingStatus
    },
    graphicsMode,
    setGraphicsMode(mode: GraphicsMode): void {
      graphicsMode = mode
      handle.graphicsMode = mode
      const low = mode === 'low'
      try {
        renderer.shadowMap.enabled = !low
        sun.castShadow = !low
        scene.fog.density = FOG_DENSITY[mode]
        camera.far = CAMERA_FAR[mode]
        camera.updateProjectionMatrix()
        renderer.setPixelRatio(dprForMode(mode, qualityTier))
      } catch {
        void 0
      }
      resize()
    },
    applyAutoQuality(tierValue: number): void {
      const tier = Number.isFinite(tierValue) ? Math.floor(tierValue) : 0
      qualityTier = Math.max(0, Math.min(QUALITY_DPR.length - 1, tier))
      try {
        renderer.setPixelRatio(dprForMode(graphicsMode, qualityTier))
      } catch {
        void 0
      }
    },
    resize,
    render,
    async warmup(objects: any[]): Promise<void> {
      const added: any[] = []
      const fixture: any = scene.userData?.pdWarmupVfx
      let restoreFixture: (() => void) | null = null
      let target: any = null
      let previousTarget: any = null
      const hiddenDuringWarmup: Array<{ object: any; visible: boolean }> = []
      try {
        const nodeMaterialsReady: any = scene.userData?.pdNodeMaterialsReady
        if (nodeMaterialsReady && typeof nodeMaterialsReady.then === 'function') await nodeMaterialsReady
        for (const object of objects || []) {
          if (!object || !object.isObject3D || object.parent === scene) continue
          scene.add(object)
          added.push(object)
        }
        if (fixture && typeof fixture.prepare === 'function') {
          const restore = fixture.prepare()
          if (typeof restore === 'function') restoreFixture = restore
        }
        scene.updateMatrixWorld(true)
        if (typeof renderer.compileAsync === 'function') {
          try {
            await renderer.compileAsync(scene, camera)
          } catch {
            if (typeof renderer.compile === 'function') renderer.compile(scene, camera)
          }
        } else if (typeof renderer.compile === 'function') {
          renderer.compile(scene, camera)
        }
        for (const object of scene.children || []) {
          if (object?.isLight || object?.userData?.pdWarmupVfx === true) continue
          hiddenDuringWarmup.push({ object, visible: object.visible })
          object.visible = false
        }
        scene.updateMatrixWorld(true)
        if (typeof renderer.setRenderTarget === 'function') {
          const TargetCtor: any = backend === 'webgl2'
            ? (THREE as any).WebGLRenderTarget
            : (THREE as any).RenderTarget
          target = new TargetCtor(8, 8, { depthBuffer: true, stencilBuffer: false })
          previousTarget = typeof renderer.getRenderTarget === 'function' ? renderer.getRenderTarget() : null
          renderer.setRenderTarget(target)
        }
        const result = renderer.render(scene, camera)
        if (result && typeof result.then === 'function') await result
        await finishKtx2Uploads(renderer, scene)
      } finally {
        for (const snapshot of hiddenDuringWarmup) {
          try {
            snapshot.object.visible = snapshot.visible
          } catch {
            void 0
          }
        }
        try {
          if (typeof renderer.setRenderTarget === 'function') renderer.setRenderTarget(previousTarget)
        } catch {
          void 0
        }
        disposeTarget(target)
        try {
          restoreFixture?.()
        } catch {
          void 0
        }
        for (const object of added) {
          try {
            scene.remove(object)
          } catch {
            void 0
          }
        }
      }
    },
    onContextLost(callback: () => void): void {
      if (!disposed) lostCallbacks.push(callback)
    },
    envSet(texture: any): void {
      if (!texture || disposed) return
      disposeTarget(environmentTarget)
      environmentTarget = null
      if (environmentSource && environmentSource !== texture) disposeTarget(environmentSource)
      environmentSource = texture
      try {
        const isEquirectangular = texture.mapping === THREE.EquirectangularReflectionMapping
        const usesWebGpuRenderer = renderer?.isWebGPURenderer === true
        if (isEquirectangular && !usesWebGpuRenderer && typeof (THREE as any).PMREMGenerator === 'function') {
          const pmrem: any = new (THREE as any).PMREMGenerator(renderer)
          try {
            environmentTarget = pmrem.fromEquirectangular(texture)
            scene.environment = environmentTarget.texture
          } finally {
            pmrem.dispose()
          }
        } else {
          scene.environment = texture
        }
      } catch {
        scene.environment = texture
      }
    },
    dispose(): void {
      if (disposed) return
      disposed = true
      canvas.removeEventListener('webglcontextlost', onLost)
      canvas.removeEventListener('webglcontextrestored', onRestored)
      lostCallbacks.length = 0
      disposeTarget(environmentTarget)
      environmentTarget = null
      disposeTarget(environmentSource)
      environmentSource = null
      disposeKtx2Workers(renderer)
      scene.environment = null
      try {
        renderer.dispose?.()
      } catch {
        void 0
      }
      try {
        renderer.forceContextLoss?.()
      } catch {
        void 0
      }
    },
  }

  resize()
  return handle
}
