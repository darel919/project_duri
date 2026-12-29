/* @ts-ignore */
import * as THREE from 'three'

export type GraphicsMode = 'auto' | 'low'

export interface RendererHandle {
  renderer: any
  scene: any
  camera: any
  sun: any
  backend: 'webgpu' | 'webgl2'
  graphicsMode: GraphicsMode
  setGraphicsMode(m: GraphicsMode): void
  applyAutoQuality(tier: number): void
  resize(): void
  render(): void
  warmup(objects: any[]): Promise<void>
  onContextLost(cb: () => void): void
  dispose(): void
  envSet?(tex: any): void
}

const FOG_COLOR = 0xcfe4d8
const FOG_DENSITY: Record<GraphicsMode, number> = { auto: 0.005, low: 0.006 }
const CAMERA_FAR: Record<GraphicsMode, number> = { auto: 350, low: 260 }

function initialAspect(canvas: HTMLCanvasElement): number {
  const w = canvas.clientWidth || (typeof window !== 'undefined' ? window.innerWidth : 1)
  const h = canvas.clientHeight || (typeof window !== 'undefined' ? window.innerHeight : 1)
  return w > 0 && h > 0 ? w / h : 1
}

function forceWebglFromUrl(): boolean {
  try {
    return new URLSearchParams(window.location.search).get('renderer') === 'webgl'
  } catch {
    return false
  }
}

function dprForMode(mode: GraphicsMode): number {
  if (mode === 'low') return 1.0
  const raw = typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1
  return Math.min(raw, 1.5)
}

export async function createRenderer(
  canvas: HTMLCanvasElement,
  opts: { graphicsMode: GraphicsMode; onContextLost?: () => void },
): Promise<RendererHandle> {
  let graphicsMode: GraphicsMode = opts.graphicsMode
  let renderer: any = null
  let backend: 'webgpu' | 'webgl2' = 'webgl2'
  let webgpuModule: any = null

  try {
    /* @ts-ignore */
    const wg: any = await import('three/webgpu')
    webgpuModule = wg
    const Ctor = wg.WebGPURenderer
    if (typeof Ctor !== 'function') throw new Error('WebGPURenderer unavailable')
    renderer = new Ctor({
      canvas,
      antialias: false,
      powerPreference: 'high-performance',
      forceWebGL: forceWebglFromUrl(),
    })
    if (renderer && typeof renderer.init === 'function') await renderer.init()
    const isWebGpu = renderer?.backend?.isWebGPUBackend
    backend = isWebGpu === false ? 'webgl2' : 'webgpu'
  } catch {
    renderer = null
    backend = 'webgl2'
  }

  if (!renderer) {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: false, powerPreference: 'high-performance' })
    backend = 'webgl2'
  }

  try {
    renderer.toneMapping = THREE.ACESFilmicToneMapping
  } catch {
    /* ignore */
  }
  try {
    renderer.toneMappingExposure = 1.05
  } catch {
    /* ignore */
  }
  try {
    if ('outputColorSpace' in renderer) renderer.outputColorSpace = THREE.SRGBColorSpace
  } catch {
    /* ignore */
  }
  try {
    renderer.shadowMap.enabled = graphicsMode !== 'low'
    renderer.shadowMap.type = THREE.PCFSoftShadowMap
  } catch {
    /* ignore */
  }
  try {
    renderer.setPixelRatio(dprForMode(graphicsMode))
  } catch {
    /* ignore */
  }

  const scene: any = new THREE.Scene()
  scene.background = new THREE.Color(FOG_COLOR)
  scene.fog = new THREE.FogExp2(FOG_COLOR, FOG_DENSITY[graphicsMode])

  const camera: any = new THREE.PerspectiveCamera(65, initialAspect(canvas), 0.1, CAMERA_FAR[graphicsMode])
  camera.position.set(0, 3, 8)
  camera.lookAt(0, 1, 0)

  const hemi: any = new THREE.HemisphereLight(0xfff3d9, 0x8a7f63, 0.75)
  scene.add(hemi)

  const sun: any = new THREE.DirectionalLight(0xffe3b3, 2.4)
  sun.castShadow = graphicsMode !== 'low'
  sun.position.set(30, 45, 20)
  try {
    sun.shadow.mapSize.set(1024, 1024)
    const sc = sun.shadow.camera
    sc.left = -25
    sc.right = 25
    sc.top = 25
    sc.bottom = -25
    sc.near = 1
    sc.far = 140
    sc.updateProjectionMatrix()
    sun.shadow.bias = -0.0004
    sun.shadow.normalBias = 0.03
  } catch {
    /* ignore */
  }
  scene.add(sun)
  try {
    scene.add(sun.target)
  } catch {
    /* ignore */
  }

  const lostCallbacks: Array<() => void> = []
  if (opts.onContextLost) lostCallbacks.push(opts.onContextLost)
  let lostNotified = false

  const notifyLost = (): void => {
    if (lostNotified) return
    lostNotified = true
    for (const cb of lostCallbacks.slice()) {
      try {
        cb()
      } catch {
        /* ignore */
      }
    }
  }

  const onLost = (event: Event): void => {
    try {
      event.preventDefault()
    } catch {
      /* ignore */
    }
    notifyLost()
  }
  const onRestored = (): void => {
    lostNotified = false
    try {
      resize()
    } catch {
      /* ignore */
    }
  }
  try {
    canvas.addEventListener('webglcontextlost', onLost)
    canvas.addEventListener('webglcontextrestored', onRestored)
  } catch {
    /* ignore */
  }
  try {
    const deviceLost = renderer?.backend?.device?.lost
    if (deviceLost && typeof deviceLost.then === 'function') {
      deviceLost.then(
        () => notifyLost(),
        () => undefined,
      )
    }
  } catch {
    /* ignore */
  }

  let qualityTier = 0
  let builtTier = -1
  let pipelineFailed = false
  let pipelineWarned = false
  let renderPipeline: any = null
  let pipelineNodes: any[] = []
  let postModules: any = null
  let pipelineBuildSeq = 0

  const warnPipelineOnce = (error: unknown): void => {
    if (pipelineWarned) return
    pipelineWarned = true
    try {
      console.warn('TSL post pipeline unavailable, using direct render', error)
    } catch {
      /* ignore */
    }
  }

  const disposePipeline = (): void => {
    const oldPipeline: any = renderPipeline
    const oldNodes: any[] = pipelineNodes
    renderPipeline = null
    pipelineNodes = []
    builtTier = -1
    if (oldPipeline) {
      try {
        oldPipeline.dispose?.()
      } catch {
        /* ignore */
      }
    }
    for (const node of oldNodes) {
      try {
        node?.dispose?.()
      } catch {
        /* ignore */
      }
    }
  }

  const disablePipeline = (error: unknown): void => {
    pipelineFailed = true
    warnPipelineOnce(error)
    disposePipeline()
  }

  function sizePipelinePasses(): void {
    if (!renderPipeline || pipelineNodes.length === 0) return
    let width = canvas.clientWidth || (typeof window !== 'undefined' ? window.innerWidth : 1)
    let height = canvas.clientHeight || (typeof window !== 'undefined' ? window.innerHeight : 1)
    try {
      if (renderer && typeof renderer.getDrawingBufferSize === 'function') {
        const sizeVec: any = new THREE.Vector2()
        renderer.getDrawingBufferSize(sizeVec)
        if (sizeVec.x > 0 && sizeVec.y > 0) {
          width = sizeVec.x
          height = sizeVec.y
        }
      }
    } catch {
      /* ignore */
    }
    if (!(width > 0 && height > 0)) return
    for (const node of pipelineNodes) {
      try {
        if (node && typeof node.setSize === 'function') node.setSize(width, height)
      } catch {
        /* ignore */
      }
    }
  }

  async function loadPostModules(): Promise<any> {
    if (postModules) return postModules
    const wg: any =
      webgpuModule ??
      /* @ts-ignore */
      (await import('three/webgpu'))
    /* @ts-ignore */
    const tsl: any = await import('three/tsl')
    /* @ts-ignore */
    const gtaoModule: any = await import('three/addons/tsl/display/GTAONode.js')
    /* @ts-ignore */
    const ssgiModule: any = await import('three/addons/tsl/display/SSGINode.js')
    /* @ts-ignore */
    const ssrModule: any = await import('three/addons/tsl/display/SSRNode.js')
    /* @ts-ignore */
    const smaaModule: any = await import('three/addons/tsl/display/SMAANode.js')
    postModules = { wg, tsl, gtaoModule, ssgiModule, ssrModule, smaaModule }
    return postModules
  }

  async function buildPipeline(tier: number): Promise<void> {
    if (pipelineFailed) return
    if (graphicsMode === 'low') return
    if (!renderer || !renderer.backend) {
      pipelineFailed = true
      warnPipelineOnce(new Error('WebGPURenderer backend unavailable'))
      return
    }
    if (renderPipeline && builtTier === tier) return
    pipelineBuildSeq += 1
    const seq = pipelineBuildSeq
    disposePipeline()
    const newNodes: any[] = []
    let newPipeline: any = null
    try {
      const modules: any = await loadPostModules()
      if (seq !== pipelineBuildSeq) return
      const wg: any = modules.wg
      const tsl: any = modules.tsl
      const RenderPipelineCtor: any = wg?.RenderPipeline
      const passFn: any = tsl?.pass
      const mrtFn: any = tsl?.mrt
      const normalViewNode: any = tsl?.normalView
      const builtinAOContextFn: any = tsl?.builtinAOContext
      const builtinIndirectDiffuseContextFn: any = tsl?.builtinIndirectDiffuseContext
      const builtinIndirectSpecularContextFn: any = tsl?.builtinIndirectSpecularContext
      const screenUVNode: any = tsl?.screenUV
      const aoFn: any = modules.gtaoModule?.ao
      if (
        typeof RenderPipelineCtor !== 'function' ||
        typeof passFn !== 'function' ||
        typeof mrtFn !== 'function' ||
        !normalViewNode ||
        typeof builtinAOContextFn !== 'function' ||
        typeof aoFn !== 'function'
      ) {
        throw new Error('TSL pipeline entry points unavailable')
      }
      newPipeline = new RenderPipelineCtor(renderer)
      const prePass: any = passFn(scene, camera)
      newNodes.push(prePass)
      try {
        prePass.transparent = false
      } catch {
        /* ignore */
      }
      if (typeof prePass.setMRT === 'function') prePass.setMRT(mrtFn({ output: normalViewNode }))
      const prePassDepth: any = prePass.getTextureNode('depth')
      const prePassNormal: any = prePass.getTextureNode()
      const scenePass: any = passFn(scene, camera)
      newNodes.push(scenePass)
      const aoPass: any = aoFn(prePassDepth, prePassNormal, camera)
      newNodes.push(aoPass)
      try {
        aoPass.resolutionScale = tier >= 2 ? 0.5 : 1
      } catch {
        /* ignore */
      }
      const aoOutput: any = typeof aoPass.getTextureNode === 'function' ? aoPass.getTextureNode() : aoPass
      const aoSample: any =
        aoOutput && typeof aoOutput.sample === 'function' && screenUVNode ? aoOutput.sample(screenUVNode).r : aoOutput
      let contextNode: any = builtinAOContextFn(aoSample)
      let outputNode: any = scenePass
      if (tier === 0) {
        const ssgiFn: any = modules.ssgiModule?.ssgi
        const ssrFn: any = modules.ssrModule?.ssr
        if (
          typeof ssgiFn !== 'function' ||
          typeof ssrFn !== 'function' ||
          typeof builtinIndirectDiffuseContextFn !== 'function' ||
          typeof builtinIndirectSpecularContextFn !== 'function'
        ) {
          throw new Error('SSGI or SSR entry points unavailable')
        }
        const beautyNode: any = typeof scenePass.getTextureNode === 'function' ? scenePass.getTextureNode() : scenePass
        const ssgiPass: any = ssgiFn(beautyNode, prePassDepth, prePassNormal, camera)
        newNodes.push(ssgiPass)
        try {
          if (ssgiPass.sliceCount) ssgiPass.sliceCount.value = 1
          if (ssgiPass.stepCount) ssgiPass.stepCount.value = 12
        } catch {
          /* ignore */
        }
        /* reflectNonMetals stays gated to tier 0: wet asphalt, puddles and glass are dielectrics. */
        const ssrPass: any = ssrFn(beautyNode, prePassDepth, prePassNormal, {
          quality: 0.5,
          stochastic: false,
          reflectNonMetals: true,
          camera,
        })
        newNodes.push(ssrPass)
        try {
          if (ssrPass.quality) ssrPass.quality.value = 0.5
        } catch {
          /* ignore */
        }
        const giNode: any = typeof ssgiPass.getGINode === 'function' ? ssgiPass.getGINode() : ssgiPass
        const ssrNode: any = typeof ssrPass.getTextureNode === 'function' ? ssrPass.getTextureNode() : ssrPass
        contextNode = builtinAOContextFn(
          aoSample,
          builtinIndirectDiffuseContextFn(giNode, builtinIndirectSpecularContextFn(ssrNode)),
        )
      }
      scenePass.contextNode = contextNode
      if (tier <= 1) {
        const smaaFn: any = modules.smaaModule?.smaa
        if (typeof smaaFn === 'function') {
          const smaaPass: any = smaaFn(scenePass)
          newNodes.push(smaaPass)
          outputNode = smaaPass
        }
      }
      newPipeline.outputNode = outputNode
      try {
        newPipeline.needsUpdate = true
      } catch {
        /* ignore */
      }
      if (seq !== pipelineBuildSeq) {
        try {
          newPipeline.dispose?.()
        } catch {
          /* ignore */
        }
        for (const node of newNodes) {
          try {
            node?.dispose?.()
          } catch {
            /* ignore */
          }
        }
        return
      }
      renderPipeline = newPipeline
      pipelineNodes = newNodes
      builtTier = tier
      sizePipelinePasses()
    } catch (error) {
      try {
        newPipeline?.dispose?.()
      } catch {
        /* ignore */
      }
      for (const node of newNodes) {
        try {
          node?.dispose?.()
        } catch {
          /* ignore */
        }
      }
      if (seq === pipelineBuildSeq) disablePipeline(error)
    }
  }

  function resize(): void {
    try {
      const w = canvas.clientWidth || (typeof window !== 'undefined' ? window.innerWidth : 1)
      const h = canvas.clientHeight || (typeof window !== 'undefined' ? window.innerHeight : 1)
      if (w > 0 && h > 0) {
        renderer.setSize(w, h, false)
        camera.aspect = w / h
        camera.updateProjectionMatrix()
      }
      try {
        sizePipelinePasses()
      } catch {
        /* ignore */
      }
    } catch {
      /* ignore */
    }
  }

  function renderDirect(): void {
    const result = renderer.render(scene, camera)
    if (result && typeof result.then === 'function') {
      result.then(
        () => undefined,
        () => undefined,
      )
    }
  }

  function render(): void {
    try {
      if (graphicsMode !== 'low' && !pipelineFailed && renderPipeline) {
        try {
          const result = renderPipeline.render()
          if (result && typeof result.then === 'function') {
            result.then(
              () => undefined,
              (error: unknown) => {
                try {
                  disablePipeline(error)
                } catch {
                  /* ignore */
                }
              },
            )
          }
          return
        } catch (error) {
          disablePipeline(error)
        }
      }
      renderDirect()
    } catch {
      /* ignore */
    }
  }

  const handle: RendererHandle = {
    renderer,
    scene,
    camera,
    sun,
    backend,
    graphicsMode,
    setGraphicsMode(m: GraphicsMode): void {
      graphicsMode = m
      handle.graphicsMode = m
      const low = m === 'low'
      try {
        renderer.shadowMap.enabled = !low
        sun.castShadow = !low
      } catch {
        /* ignore */
      }
      try {
        if (scene.fog) scene.fog.density = FOG_DENSITY[m]
      } catch {
        /* ignore */
      }
      try {
        camera.far = CAMERA_FAR[m]
        camera.updateProjectionMatrix()
      } catch {
        /* ignore */
      }
      try {
        renderer.setPixelRatio(dprForMode(m))
      } catch {
        /* ignore */
      }
      if (low) {
        pipelineBuildSeq += 1
        try {
          disposePipeline()
        } catch {
          /* ignore */
        }
      } else if (!pipelineFailed) {
        void buildPipeline(qualityTier)
      }
      resize()
    },
    applyAutoQuality(tierValue: number): void {
      const rawTier = typeof tierValue === 'number' && Number.isFinite(tierValue) ? Math.floor(tierValue) : 0
      const clampedTier = rawTier < 0 ? 0 : rawTier > 2 ? 2 : rawTier
      qualityTier = clampedTier
      if (pipelineFailed) return
      if (graphicsMode === 'low') return
      if (renderPipeline && builtTier === clampedTier) return
      void buildPipeline(clampedTier)
    },
    resize,
    render,
    async warmup(objects: any[]): Promise<void> {
      const added: any[] = []
      try {
        for (const obj of objects || []) {
          if (!obj || !obj.isObject3D) continue
          try {
            if (obj.parent !== scene) {
              scene.add(obj)
              added.push(obj)
            }
          } catch {
            /* ignore */
          }
        }
        try {
          scene.updateMatrixWorld(true)
        } catch {
          /* ignore */
        }
        try {
          if (typeof renderer.compileAsync === 'function') {
            await renderer.compileAsync(scene, camera)
          } else if (typeof renderer.compile === 'function') {
            renderer.compile(scene, camera)
          }
        } catch {
          /* ignore */
        }
        /* Render once through the active pipeline while warm-up objects are in the scene. */
        render()
      } catch {
        /* ignore */
      }
      for (const obj of added) {
        try {
          scene.remove(obj)
        } catch {
          /* ignore */
        }
      }
    },
    onContextLost(cb: () => void): void {
      lostCallbacks.push(cb)
    },
    envSet(tex: any): void {
      if (!tex) return
      try {
        const isEquirect =
          tex.mapping === THREE.EquirectangularReflectionMapping ||
          tex.mapping === (THREE as any).EquirectangularReflectionMapping
        if (isEquirect && typeof THREE.PMREMGenerator === 'function') {
          const pmrem: any = new THREE.PMREMGenerator(renderer)
          try {
            const env = pmrem.fromEquirectangular(tex)
            scene.environment = env?.texture ?? tex
          } finally {
            try {
              pmrem.dispose()
            } catch {
              /* ignore */
            }
          }
        } else {
          scene.environment = tex
        }
      } catch {
        try {
          scene.environment = tex
        } catch {
          /* ignore */
        }
      }
    },
    dispose(): void {
      try {
        canvas.removeEventListener('webglcontextlost', onLost)
        canvas.removeEventListener('webglcontextrestored', onRestored)
      } catch {
        /* ignore */
      }
      lostCallbacks.length = 0
      pipelineBuildSeq += 1
      try {
        disposePipeline()
      } catch {
        /* ignore */
      }
      try {
        renderer.dispose?.()
      } catch {
        /* ignore */
      }
      try {
        renderer.forceContextLoss?.()
      } catch {
        /* ignore */
      }
    },
  }

  resize()
  if (graphicsMode !== 'low') {
    await buildPipeline(qualityTier)
  }
  return handle
}
