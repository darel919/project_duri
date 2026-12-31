/* @ts-ignore */
import * as THREE from 'three'
/* @ts-ignore */
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
/* @ts-ignore */
import { HDRLoader } from 'three/addons/loaders/HDRLoader.js'
/* @ts-ignore */
import { KTX2Loader } from 'three/addons/loaders/KTX2Loader.js'
/* @ts-ignore */
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'
import { loadCandidateBaseWorld } from './site-candidate'

export interface Block1Assets {
  world: any | null
  loadComparisonWorld(url: string, useReleaseLightmaps?: boolean): Promise<any>
  player: any
  monkey: any
  boss: any
  props: {
    snackCoin: any
    supplyCrate: any
    staminaMango: any
    courtCoconut: any
    coinDrop: any
    bananaDecoy: any
    twigCoconut: any
    trashBin: any
    skateboard: any
    waterBlaster: any
    megaphone: any
  }
  tex: {
    blob: any | null
    ring: any | null
    lane: any | null
    beacon: any | null
  }
  envTex: any | null
  makeFallbackWorld(): any
}

const BASE = '/assets/block1'

export interface Block1AssetOptions {
  readonly worldUrl?: string
  readonly worldSiteHash?: string
  readonly requireWorld?: boolean
}

type Ktx2WorkerState = 'pending' | 'disposed' | 'failed'

type Ktx2WorkerLease = {
  loader: any | null
  state: Ktx2WorkerState
}

type AssetLoadTask = () => Promise<void>

const MAX_CONCURRENT_ASSET_LOADS = 3

const ktx2WorkerLeases = new WeakMap<object, Ktx2WorkerLease>()

async function runBoundedAssetLoads(tasks: readonly AssetLoadTask[]): Promise<void> {
  let nextTask = 0
  const failures: unknown[] = []
  const workerCount = Math.min(MAX_CONCURRENT_ASSET_LOADS, tasks.length)
  const workers = Array.from({ length: workerCount }, async () => {
    while (nextTask < tasks.length) {
      const task = tasks[nextTask]
      nextTask += 1
      if (!task) return
      try {
        await task()
      } catch (error) {
        failures.push(error)
      }
    }
  })
  await Promise.all(workers)
  if (failures.length > 0) throw failures[0]
}

function setKtx2WorkerState(renderer: any, state: Ktx2WorkerState): void {
  try {
    renderer?.domElement?.setAttribute?.('data-pd-ktx2-workers', state)
  } catch {
    void 0
  }
}

function addTexture(value: any, textures: Set<any>): void {
  if (value?.isTexture === true) {
    textures.add(value)
    return
  }
  if (Array.isArray(value)) {
    for (const entry of value) addTexture(entry, textures)
  }
}

function collectTextures(root: any): Set<any> {
  const textures = new Set<any>()
  if (!root || typeof root.traverse !== 'function') return textures
  root.traverse((node: any) => {
    const rawMaterial = node?.material
    if (!rawMaterial) return
    const materials: any[] = Array.isArray(rawMaterial) ? rawMaterial : [rawMaterial]
    for (const material of materials) {
      if (!material) continue
      for (const value of Object.values(material)) addTexture(value, textures)
      const uniforms = material.uniforms
      if (uniforms && typeof uniforms === 'object') {
        for (const uniform of Object.values(uniforms)) {
          addTexture((uniform as any)?.value ?? uniform, textures)
        }
      }
    }
  })
  return textures
}

export function disposeKtx2Workers(renderer: any): Ktx2WorkerState | 'unavailable' {
  if (!renderer || (typeof renderer !== 'object' && typeof renderer !== 'function')) return 'unavailable'
  const lease = ktx2WorkerLeases.get(renderer)
  if (!lease) return 'unavailable'
  if (lease.state !== 'pending') return lease.state
  let failed = false
  try {
    lease.loader?.dispose?.()
  } catch {
    failed = true
  } finally {
    lease.loader = null
    lease.state = failed ? 'failed' : 'disposed'
    setKtx2WorkerState(renderer, lease.state)
  }
  return lease.state
}

export async function finishKtx2Uploads(renderer: any, root: any): Promise<void> {
  if (!renderer || (typeof renderer !== 'object' && typeof renderer !== 'function')) return
  const lease = ktx2WorkerLeases.get(renderer)
  if (!lease || lease.state !== 'pending') return
  try {
    if (typeof renderer.initTexture !== 'function') throw new Error('Renderer cannot initialize loaded textures')
    for (const texture of collectTextures(root)) {
      await renderer.initTexture(texture)
    }
    const queue = renderer.backend?.device?.queue
    if (queue && typeof queue.onSubmittedWorkDone === 'function') await queue.onSubmittedWorkDone()
    if (disposeKtx2Workers(renderer) !== 'disposed') throw new Error('KTX2 workers did not dispose cleanly')
  } catch (error) {
    disposeKtx2Workers(renderer)
    throw error
  }
}

function setShadows(root: any, cast: boolean, receive: boolean): void {
  if (!root || typeof root.traverse !== 'function') return
  root.traverse((node: any) => {
    if (node && node.isMesh) {
      node.castShadow = cast
      node.receiveShadow = receive
    }
  })
}

function tuneMaterial(mat: any, nameLower: string): void {
  if (!mat) return
  try {
    if (nameLower.includes('puddle')) {
      if ('roughness' in mat) mat.roughness = 0.06
      if ('metalness' in mat) mat.metalness = 0
      mat.envMapIntensity = 1.8
    } else if (nameLower.includes('glass')) {
      if ('roughness' in mat) mat.roughness = 0.08
      mat.envMapIntensity = 1.4
    } else if (nameLower.includes('asphalt') || nameLower.includes('court')) {
      if ('roughness' in mat && typeof mat.roughness === 'number') mat.roughness = Math.min(mat.roughness, 0.4)
      mat.envMapIntensity = 1.1
    } else {
      mat.envMapIntensity = 0.55
    }
  } catch {
    /* ignore */
  }
}

function tuneWorldMaterials(root: any): void {
  if (!root || typeof root.traverse !== 'function') return
  try {
    root.traverse((node: any) => {
      try {
        const nodeName = String(node?.name || '').toLowerCase()
        const rawMaterial: any = node?.material || null
        if (!rawMaterial) return
        const materials: any[] = Array.isArray(rawMaterial) ? rawMaterial : [rawMaterial]
        for (const mat of materials) {
          const matName = String(mat?.name || '').toLowerCase()
          tuneMaterial(mat, `${nodeName} ${matName}`)
        }
      } catch {
        /* ignore */
      }
    })
  } catch {
    /* ignore */
  }
}

function fallbackProp(color: number, w: number, h: number, d: number): any {
  const group: any = new THREE.Group()
  const mesh: any = new THREE.Mesh(
    new THREE.BoxGeometry(Math.max(w, 0.05), Math.max(h, 0.05), Math.max(d, 0.05)),
    new THREE.MeshStandardMaterial({ color, roughness: 0.8, metalness: 0.05 }),
  )
  mesh.position.y = Math.max(h, 0.05) / 2
  mesh.castShadow = true
  mesh.receiveShadow = true
  group.add(mesh)
  return group
}

function fallbackSphere(color: number, radius: number): any {
  const group: any = new THREE.Group()
  const mesh: any = new THREE.Mesh(
    new THREE.SphereGeometry(radius, 12, 10),
    new THREE.MeshStandardMaterial({ color, roughness: 0.85, metalness: 0.02 }),
  )
  mesh.position.y = radius
  mesh.castShadow = true
  group.add(mesh)
  return group
}

function fallbackCharacter(color: number, height: number): any {
  const group: any = new THREE.Group()
  const bodyH = Math.max(height * 0.62, 0.2)
  let body: any = null
  try {
    body = new THREE.Mesh(
      new THREE.CapsuleGeometry(height * 0.16, bodyH, 4, 10),
      new THREE.MeshStandardMaterial({ color, roughness: 0.85, metalness: 0.02 }),
    )
  } catch {
    body = new THREE.Mesh(
      new THREE.BoxGeometry(height * 0.34, bodyH, height * 0.24),
      new THREE.MeshStandardMaterial({ color, roughness: 0.85, metalness: 0.02 }),
    )
  }
  body.position.y = bodyH / 2 + height * 0.12
  body.castShadow = true
  group.add(body)
  const head: any = new THREE.Mesh(
    new THREE.SphereGeometry(height * 0.13, 12, 10),
    new THREE.MeshStandardMaterial({ color: 0xd9a066, roughness: 0.8, metalness: 0.02 }),
  )
  head.position.y = height * 0.92
  head.castShadow = true
  group.add(head)
  group.userData.animations = []
  group.animations = []
  return group
}

export function makeFallbackWorld(): any {
  const world: any = new THREE.Group()
  world.name = 'fallback-world-block1'

  const groundMat = new THREE.MeshStandardMaterial({ color: 0x7e8b6f, roughness: 1, metalness: 0 })
  const ground: any = new THREE.Mesh(new THREE.BoxGeometry(320, 0.2, 240), groundMat)
  ground.position.set(60, -0.11, -30)
  ground.receiveShadow = true
  world.add(ground)

  const roadMat = new THREE.MeshStandardMaterial({ color: 0x55585c, roughness: 0.95, metalness: 0 })
  roadMat.name = 'asphalt_road'
  const road: any = new THREE.Mesh(new THREE.BoxGeometry(340, 0.22, 7), roadMat)
  road.position.set(60, -0.08, 10)
  road.receiveShadow = true
  world.add(road)

  const cafeMat = new THREE.MeshStandardMaterial({ color: 0xb8a888, roughness: 0.9, metalness: 0 })
  const cafe: any = new THREE.Mesh(new THREE.BoxGeometry(10, 3.4, 5), cafeMat)
  cafe.position.set(0, 1.7, 8)
  cafe.castShadow = true
  cafe.receiveShadow = true
  world.add(cafe)

  const roofMat = new THREE.MeshStandardMaterial({ color: 0x7a4a38, roughness: 0.9, metalness: 0 })
  const roof: any = new THREE.Mesh(new THREE.BoxGeometry(11, 0.3, 6), roofMat)
  roof.position.set(0, 3.55, 8)
  roof.castShadow = true
  world.add(roof)

  const courtMat = new THREE.MeshStandardMaterial({ color: 0x4f7d5a, roughness: 0.95, metalness: 0 })
  courtMat.name = 'court_asphalt'
  const court: any = new THREE.Mesh(new THREE.BoxGeometry(16, 0.24, 12), courtMat)
  court.position.set(127.2, 0.02, -57.8)
  court.receiveShadow = true
  world.add(court)

  const wallMat = new THREE.MeshStandardMaterial({ color: 0x9a958a, roughness: 0.95, metalness: 0 })
  const wallSpecs: Array<[number, number, number, number, number, number]> = [
    [127.2, 0.7, -64.2, 17, 1.4, 0.4],
    [127.2, 0.7, -51.4, 17, 1.4, 0.4],
    [118.8, 0.7, -57.8, 0.4, 1.4, 13],
    [135.6, 0.7, -57.8, 0.4, 1.4, 13],
    [-6, 1.1, 6, 0.4, 2.2, 12],
    [6, 1.1, 6, 0.4, 2.2, 12],
  ]
  for (const [x, y, z, w, h, d] of wallSpecs) {
    const wall: any = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), wallMat)
    wall.position.set(x, y, z)
    wall.castShadow = true
    wall.receiveShadow = true
    world.add(wall)
  }

  const trunkMat = new THREE.MeshStandardMaterial({ color: 0x6b4a2f, roughness: 1, metalness: 0 })
  const leafMat = new THREE.MeshStandardMaterial({ color: 0x527a45, roughness: 1, metalness: 0 })
  const treeSpots: Array<[number, number]> = [
    [-8, -6],
    [14, -10],
    [30, 4],
    [55, -18],
    [90, -30],
    [115, -48],
    [140, -68],
    [20, -28],
    [-14, 18],
  ]
  for (const [x, z] of treeSpots) {
    const trunk: any = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.26, 2.4, 8), trunkMat)
    trunk.position.set(x, 1.2, z)
    trunk.castShadow = true
    world.add(trunk)
    const crown: any = new THREE.Mesh(new THREE.SphereGeometry(1.7, 10, 8), leafMat)
    crown.position.set(x, 3.1, z)
    crown.castShadow = true
    world.add(crown)
  }

  setShadows(world, true, true)
  ground.castShadow = false
  road.castShadow = false
  court.castShadow = false
  tuneWorldMaterials(world)
  return world
}

async function loadGltfScene(
  loader: any,
  url: string,
  cast: boolean,
  receive: boolean,
  expectedSiteHash?: string,
): Promise<any> {
  const gltf: any = expectedSiteHash === undefined
    ? await loader.loadAsync(url)
    : await loadCandidateBaseWorld(url, expectedSiteHash, () => loader.loadAsync(url))
  const scene: any = gltf?.scene ?? gltf?.scenes?.[0] ?? null
  if (!scene) throw new Error(`Empty GLTF: ${url}`)
  const animations: any[] = Array.isArray(gltf.animations) ? gltf.animations : []
  try {
    scene.userData = scene.userData || {}
    scene.userData.animations = animations
  } catch {
    /* ignore */
  }
  scene.animations = animations
  setShadows(scene, cast, receive)
  return scene
}

async function loadTexture(loader: any, ktx2Loader: any, url: string): Promise<any> {
  const useKtx2 = /\.ktx2(?:$|[?#])/i.test(url)
  const tex: any = useKtx2 && ktx2Loader ? await ktx2Loader.loadAsync(url) : await loader.loadAsync(url)
  if (!useKtx2) {
    try {
      tex.colorSpace = THREE.SRGBColorSpace
    } catch {
      void 0
    }
  }
  try {
    tex.anisotropy = 4
  } catch {
    void 0
  }
  return tex
}

async function loadLightmap(loader: any, ktx2Loader: any, url: string): Promise<any> {
  const texture: any = await loadTexture(loader, ktx2Loader, url)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.flipY = false
  texture.channel = 1
  texture.needsUpdate = true
  return texture
}

function attachLightmap(world: any, nodeName: string, texture: any): boolean {
  if (!world || !texture || typeof world.getObjectByName !== 'function') return false
  const target: any = world.getObjectByName(nodeName)
  if (!target || typeof target.traverse !== 'function') return false
  let attached = false
  const lightmapMaterials = new Map<any, any>()
  target.traverse((node: any) => {
    if (!node?.isMesh || !node.geometry?.attributes?.uv1 || !node.material) return
    const sourceMaterials: any[] = Array.isArray(node.material) ? node.material : [node.material]
    const materials = sourceMaterials.map((material: any) => {
      if (!material || typeof material.clone !== 'function') return material
      let lightmapMaterial = lightmapMaterials.get(material)
      if (!lightmapMaterial) {
        lightmapMaterial = material.clone()
        lightmapMaterial.lightMap = texture
        lightmapMaterial.lightMapIntensity = 1
        lightmapMaterial.needsUpdate = true
        lightmapMaterials.set(material, lightmapMaterial)
      }
      attached = true
      return lightmapMaterial
    })
    node.material = Array.isArray(node.material) ? materials : materials[0]
  })
  return attached
}

export async function loadBlock1Assets(
  onProgress?: (label: string, pct: number) => void,
  renderer?: any,
  options: Block1AssetOptions = {},
): Promise<Block1Assets> {
  const gltfLoader: any = new GLTFLoader()
  const texLoader: any = new THREE.TextureLoader()
  const hdrLoader: any = new HDRLoader()
  gltfLoader.setMeshoptDecoder(MeshoptDecoder)
  let ktx2Loader: any = null
  if (renderer) {
    try {
      ktx2Loader = new KTX2Loader()
      ktx2Loader.setWorkerLimit(2)
      ktx2Loader.detectSupport(renderer)
      gltfLoader.setKTX2Loader(ktx2Loader)
      ktx2WorkerLeases.set(renderer, { loader: ktx2Loader, state: 'pending' })
      setKtx2WorkerState(renderer, 'pending')
    } catch {
      try {
        ktx2Loader?.dispose?.()
      } catch {
        void 0
      }
      ktx2Loader = null
    }
  }

  const report = (label: string, pct: number): void => {
    try {
      onProgress?.(label, pct)
    } catch {
      /* ignore */
    }
  }

  let done = 0
  const total = 22
  const tick = (label: string): void => {
    done += 1
    report(label, Math.round((done / total) * 100))
  }

  const tasks: AssetLoadTask[] = []
  const schedule = <T>(
    label: string,
    load: () => Promise<T>,
    fallback: () => T,
    apply: (value: T) => void,
    taskOptions: { required?: boolean; onError?: (error: unknown) => void } = {},
  ): void => {
    tasks.push(async () => {
      let value: T
      try {
        value = await load()
      } catch (error) {
        taskOptions.onError?.(error)
        if (taskOptions.required) throw error
        value = fallback()
      }
      apply(value)
      tick(label)
    })
  }

  let playerValue: any = null
  schedule(
    'player.glb',
    () => loadGltfScene(gltfLoader, `${BASE}/player.glb`, true, false),
    () => fallbackCharacter(0x3f6fb5, 1.75),
    (value) => { playerValue = value },
  )

  let monkeyValue: any = null
  schedule(
    'monkey.glb',
    () => loadGltfScene(gltfLoader, `${BASE}/monkey.glb`, true, false),
    () => fallbackCharacter(0x8a6a48, 1.15),
    (value) => { monkeyValue = value },
  )

  let bossValue: any = null
  schedule(
    'boss_monkey.glb',
    () => loadGltfScene(gltfLoader, `${BASE}/boss_monkey.glb`, true, false),
    () => fallbackCharacter(0x6e3b32, 3.6),
    (value) => { bossValue = value },
  )

  const propSpecs: Array<{ key: string; file: string; fallback: () => any }> = [
    { key: 'snackCoin', file: 'snack_coin.glb', fallback: () => fallbackSphere(0xd9a62e, 0.24) },
    { key: 'supplyCrate', file: 'supply_crate.glb', fallback: () => fallbackProp(0x9a7a4f, 0.7, 0.52, 0.54) },
    { key: 'staminaMango', file: 'stamina_mango.glb', fallback: () => fallbackSphere(0xe08a2e, 0.18) },
    { key: 'courtCoconut', file: 'court_coconut.glb', fallback: () => fallbackSphere(0x6b4a2f, 0.17) },
    { key: 'coinDrop', file: 'coin_drop_cluster.glb', fallback: () => fallbackProp(0xd9a62e, 1.0, 0.45, 1.0) },
    { key: 'bananaDecoy', file: 'banana_decoy.glb', fallback: () => fallbackProp(0xe8d44d, 0.16, 0.36, 0.16) },
    { key: 'twigCoconut', file: 'twig_coconut_lob.glb', fallback: () => fallbackSphere(0x7a5b38, 0.22) },
    { key: 'trashBin', file: 'trash_bin.glb', fallback: () => fallbackProp(0x5c666d, 0.69, 0.97, 0.69) },
    { key: 'skateboard', file: 'skateboard.glb', fallback: () => fallbackProp(0x2e8b8b, 0.24, 0.1, 0.82) },
    { key: 'waterBlaster', file: 'water_blaster.glb', fallback: () => fallbackProp(0x3f7fd9, 0.2, 0.35, 0.6) },
    { key: 'megaphone', file: 'megaphone.glb', fallback: () => fallbackProp(0xd94f4f, 0.43, 0.4, 0.5) },
  ]

  const propsRecord: Record<string, any> = {}
  for (const spec of propSpecs) {
    schedule(
      spec.file,
      () => loadGltfScene(gltfLoader, `${BASE}/props/${spec.file}`, true, true),
      spec.fallback,
      (value) => { propsRecord[spec.key] = value },
    )
  }

  let blobTex: any = null
  schedule(
    'blob_shadow.png',
    () => loadTexture(texLoader, ktx2Loader, `${BASE}/tex/blob_shadow.png`),
    () => null,
    (value) => { blobTex = value },
  )

  let ringTex: any = null
  schedule(
    'telegraph_ring.png',
    () => loadTexture(texLoader, ktx2Loader, `${BASE}/tex/telegraph_ring.png`),
    () => null,
    (value) => { ringTex = value },
  )

  let laneTex: any = null
  schedule(
    'telegraph_lane.png',
    () => loadTexture(texLoader, ktx2Loader, `${BASE}/tex/telegraph_lane.png`),
    () => null,
    (value) => { laneTex = value },
  )

  let beaconTex: any = null
  schedule(
    'coin_beacon.png',
    () => loadTexture(texLoader, ktx2Loader, `${BASE}/tex/coin_beacon.png`),
    () => null,
    (value) => { beaconTex = value },
  )

  let envTex: any = null
  schedule(
    'env_afternoon.hdr',
    async () => {
      const texture = await hdrLoader.loadAsync(`${BASE}/env_afternoon.hdr`)
      try {
        texture.mapping = THREE.EquirectangularReflectionMapping
      } catch {
        void 0
      }
      return texture
    },
    () => null,
    (value) => { envTex = value },
  )

  let cafeLightmap: any = null
  schedule(
    'cafe_lightmap.ktx2',
    () => loadLightmap(texLoader, ktx2Loader, `${BASE}/cafe_lightmap.ktx2`),
    () => null,
    (value) => { cafeLightmap = value },
  )

  let courtLightmap: any = null
  schedule(
    'court_lightmap.ktx2',
    () => loadLightmap(texLoader, ktx2Loader, `${BASE}/court_lightmap.ktx2`),
    () => null,
    (value) => { courtLightmap = value },
  )

  let world: any = null
  schedule(
    'block1.glb',
    () => loadGltfScene(gltfLoader, options.worldUrl ?? `${BASE}/block1.glb`, false, true, options.worldSiteHash),
    () => null,
    (value) => { world = value },
    { required: options.requireWorld === true },
  )

  await runBoundedAssetLoads(tasks)

  if (world) {
    tuneWorldMaterials(world)
    if (options.worldSiteHash === undefined) {
      attachLightmap(world, 'cafe_shell', cafeLightmap)
      attachLightmap(world, 'basketball_court', courtLightmap)
    }
  }
  const loadComparisonWorld = async (url: string, useReleaseLightmaps = true): Promise<any> => {
    const comparisonWorld = await loadGltfScene(gltfLoader, url, false, true)
    tuneWorldMaterials(comparisonWorld)
    if (useReleaseLightmaps) {
      attachLightmap(comparisonWorld, 'cafe_shell', cafeLightmap)
      attachLightmap(comparisonWorld, 'basketball_court', courtLightmap)
    }
    return comparisonWorld
  }

  report('done', 100)

  return {
    world,
    loadComparisonWorld,
    player: playerValue,
    monkey: monkeyValue,
    boss: bossValue,
    props: {
      snackCoin: propsRecord.snackCoin,
      supplyCrate: propsRecord.supplyCrate,
      staminaMango: propsRecord.staminaMango,
      courtCoconut: propsRecord.courtCoconut,
      coinDrop: propsRecord.coinDrop,
      bananaDecoy: propsRecord.bananaDecoy,
      twigCoconut: propsRecord.twigCoconut,
      trashBin: propsRecord.trashBin,
      skateboard: propsRecord.skateboard,
      waterBlaster: propsRecord.waterBlaster,
      megaphone: propsRecord.megaphone,
    },
    tex: {
      blob: blobTex,
      ring: ringTex,
      lane: laneTex,
      beacon: beaconTex,
    },
    envTex,
    makeFallbackWorld,
  }
}
