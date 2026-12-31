/* @ts-ignore */
import * as THREE from 'three'
/* @ts-ignore */
import { clone as skeletonClone } from 'three/addons/utils/SkeletonUtils.js'
import { SHADOW_FRUSTUM_WIDTH, SHADOW_MAP_SIZE } from './renderer'
import type { RendererHandle } from './renderer'
import type { Block1Assets } from './assets'
import type { SimBridge } from './bridge'

type Rig = {
  root: any
  mixer: any | null
  actions: Map<string, any>
  current: string | null
  currentAction: any | null
}

type MonkeyRig = {
  root: any
  rig: Rig
}

type TreeShadowGroup = {
  mesh: any
  sourceIndices: Uint32Array
  centersXZ: Float32Array
  indexArray: Uint32Array
}

type FoliageLodRange = {
  batch: FoliageLodBatch
  start: number
  count: number
}

type FoliageLodBatch = {
  id: string
  tier: 'high' | 'billboard'
  mesh: any
  indexAttribute: any
  sourceIndices: Uint16Array | Uint32Array
  outputIndices: Uint16Array | Uint32Array
  selectedRanges: FoliageLodRange[]
}

type FoliageLodInstance = {
  x: number
  z: number
  high: FoliageLodRange[]
  billboard: FoliageLodRange[]
}

type ProjectileBatch = {
  kind: number
  mesh: any
  localMatrix: any
}

type PickupBatch = {
  kind: number
  region: number
  mesh: any
  localMatrix: any
}

const MONKEY_CLIPS: string[] = ['idle', 'idle', 'alert', 'chase', 'melee', 'halt', 'distracted', 'stunned', 'lob']
const PICKUP_BATCH_REGION_SIZE = 32
const PICKUP_BATCH_REGION_COUNT = 8
const PLAYER_CLIPS: string[] = ['idle', 'run', 'jump']
const LANE_COLORS: number[] = [0xe83a30, 0xe87a30, 0xd94fd9, 0xe83a30, 0x8a4fe8, 0xe8a62e]
const PROJECTILE_KINDS: number[] = [1, 4, 5, 6, 7]
const PARTICLE_CAPACITY = 1024
const KIND_R: number[] = [0.85, 0.55, 1.0, 0.4]
const KIND_G: number[] = [0.78, 0.8, 0.75, 0.6]
const KIND_B: number[] = [0.62, 1.0, 0.3, 0.35]
const KIND_GRAVITY: number[] = [1.5, 7, 2, 0.9]
const SHADOW_TEXEL_SIZE = SHADOW_FRUSTUM_WIDTH / SHADOW_MAP_SIZE
const TREE_SHADOW_RADIUS = SHADOW_FRUSTUM_WIDTH * 1.25
const TREE_SHADOW_MATERIAL_NAMES = new Set(['canopy_a', 'canopy_b', 'trunk', 'hedge'])

function snapShadowTarget(x: number, z: number, out: Float32Array): void {
  const sunLength = Math.hypot(30, 45, 20)
  const lightX = 30 / sunLength
  const lightY = 45 / sunLength
  const lightZ = 20 / sunLength
  const horizontalLength = Math.hypot(lightX, lightZ)
  const rightX = lightZ / horizontalLength
  const rightZ = -lightX / horizontalLength
  const upX = -lightY * lightX / horizontalLength
  const upZ = -lightY * lightZ / horizontalLength
  const determinant = rightX * upZ - rightZ * upX
  const projectedX = Math.round((rightX * x + rightZ * z) / SHADOW_TEXEL_SIZE) * SHADOW_TEXEL_SIZE
  const projectedY = Math.round((upX * x + upZ * z) / SHADOW_TEXEL_SIZE) * SHADOW_TEXEL_SIZE
  out[0] = (projectedX * upZ - rightZ * projectedY) / determinant
  out[1] = (rightX * projectedY - projectedX * upX) / determinant
}

function makeSoftCircleTexture(): any {
  try {
    if (typeof document === 'undefined') return null
    const canvas: any = document.createElement('canvas')
    canvas.width = 64
    canvas.height = 64
    const ctx: any = canvas.getContext('2d')
    if (!ctx) return null
    const gradient: any = ctx.createRadialGradient(32, 32, 0, 32, 32, 32)
    gradient.addColorStop(0, 'rgba(255,255,255,1)')
    gradient.addColorStop(0.45, 'rgba(255,255,255,0.85)')
    gradient.addColorStop(1, 'rgba(255,255,255,0)')
    ctx.fillStyle = gradient
    ctx.fillRect(0, 0, 64, 64)
    const tex: any = new THREE.CanvasTexture(canvas)
    tex.needsUpdate = true
    return tex
  } catch {
    return null
  }
}

class ParticlePool {
  readonly points: any
  private readonly capacity: number
  private alive = 0
  private overwrite = 0
  private positions: Float32Array
  private colors: Float32Array
  private kinds: Float32Array
  private vel: Float32Array
  private baseColors: Float32Array
  private life: Float32Array
  private maxLife: Float32Array
  private gravity: Float32Array
  private posAttr: any
  private colAttr: any
  private kindAttr: any
  private geometry: any
  private material: any

  constructor(capacity: number, size: number, additive: boolean, texture: any) {
    this.capacity = capacity
    this.positions = new Float32Array(capacity * 3)
    this.colors = new Float32Array(capacity * 3)
    this.kinds = new Float32Array(capacity)
    this.vel = new Float32Array(capacity * 3)
    this.baseColors = new Float32Array(capacity * 3)
    this.life = new Float32Array(capacity)
    this.maxLife = new Float32Array(capacity)
    this.gravity = new Float32Array(capacity)
    this.geometry = new THREE.BufferGeometry()
    this.posAttr = new THREE.BufferAttribute(this.positions, 3)
    this.posAttr.setUsage(THREE.DynamicDrawUsage)
    this.colAttr = new THREE.BufferAttribute(this.colors, 3)
    this.colAttr.setUsage(THREE.DynamicDrawUsage)
    this.kindAttr = new THREE.BufferAttribute(this.kinds, 1)
    this.kindAttr.setUsage(THREE.DynamicDrawUsage)
    this.geometry.setAttribute('position', this.posAttr)
    this.geometry.setAttribute('color', this.colAttr)
    this.geometry.setAttribute('aKind', this.kindAttr)
    this.geometry.setDrawRange(0, 0)
    try {
      this.geometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, 0, 0), 100000)
    } catch {
      /* ignore */
    }
    const materialParams: any = {
      size,
      transparent: true,
      depthWrite: false,
      vertexColors: true,
      sizeAttenuation: true,
      opacity: additive ? 1 : 0.9,
      blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
    }
    if (texture) materialParams.map = texture
    this.material = new THREE.PointsMaterial(materialParams)
    this.points = new THREE.Points(this.geometry, this.material)
    this.points.frustumCulled = false
    this.points.visible = false
  }

  spawn(x: number, y: number, z: number, vx: number, vy: number, vz: number, lifeSec: number, kind: number): void {
    const safeLife = Number.isFinite(lifeSec) && lifeSec > 0 ? lifeSec : 0.55
    const safeKind = Math.max(0, Math.min(3, Math.round(kind)))
    let index = 0
    if (this.alive < this.capacity) {
      index = this.alive
      this.alive += 1
    } else {
      index = this.overwrite
      this.overwrite = (this.overwrite + 1) % this.capacity
    }
    const i3 = index * 3
    const r = KIND_R[safeKind] as number
    const g = KIND_G[safeKind] as number
    const b = KIND_B[safeKind] as number
    this.positions[i3] = x
    this.positions[i3 + 1] = y
    this.positions[i3 + 2] = z
    this.vel[i3] = vx
    this.vel[i3 + 1] = vy
    this.vel[i3 + 2] = vz
    this.baseColors[i3] = r
    this.baseColors[i3 + 1] = g
    this.baseColors[i3 + 2] = b
    this.colors[i3] = r
    this.colors[i3 + 1] = g
    this.colors[i3 + 2] = b
    this.kinds[index] = safeKind
    this.life[index] = safeLife
    this.maxLife[index] = safeLife
    this.gravity[index] = KIND_GRAVITY[safeKind] as number
    this.points.visible = true
  }

  update(dt: number): void {
    if (this.alive <= 0) {
      this.points.visible = false
      return
    }
    const step = Number.isFinite(dt) && dt > 0 ? dt : 0
    let i = 0
    while (i < this.alive) {
      const remaining = (this.life[i] as number) - step
      if (remaining <= 0) {
        const last = this.alive - 1
        if (i !== last) this.copySlot(i, last)
        this.alive -= 1
        continue
      }
      this.life[i] = remaining
      const i3 = i * 3
      const nextVy = (this.vel[i3 + 1] as number) - (this.gravity[i] as number) * step
      this.vel[i3 + 1] = nextVy
      this.positions[i3] = (this.positions[i3] as number) + (this.vel[i3] as number) * step
      this.positions[i3 + 1] = (this.positions[i3 + 1] as number) + nextVy * step
      this.positions[i3 + 2] = (this.positions[i3 + 2] as number) + (this.vel[i3 + 2] as number) * step
      const maxLifeValue = this.maxLife[i] as number
      let frac = maxLifeValue > 0 ? remaining / maxLifeValue : 0
      if (frac < 0) frac = 0
      else if (frac > 1) frac = 1
      this.colors[i3] = (this.baseColors[i3] as number) * frac
      this.colors[i3 + 1] = (this.baseColors[i3 + 1] as number) * frac
      this.colors[i3 + 2] = (this.baseColors[i3 + 2] as number) * frac
      i += 1
    }
    try {
      this.geometry.setDrawRange(0, this.alive)
    } catch {
      /* ignore */
    }
    this.posAttr.needsUpdate = true
    this.colAttr.needsUpdate = true
    this.kindAttr.needsUpdate = true
    this.points.visible = this.alive > 0
  }

  clear(): void {
    this.alive = 0
    this.overwrite = 0
    this.geometry.setDrawRange(0, 0)
    this.points.visible = false
  }

  dispose(): void {
    try {
      if (this.points && this.points.parent && typeof this.points.parent.remove === 'function') this.points.parent.remove(this.points)
    } catch {
      /* ignore */
    }
    try {
      this.geometry?.dispose?.()
    } catch {
      /* ignore */
    }
    try {
      this.material?.dispose?.()
    } catch {
      /* ignore */
    }
  }

  private copySlot(dst: number, src: number): void {
    const d3 = dst * 3
    const s3 = src * 3
    for (let a = 0; a < 3; a += 1) {
      this.positions[d3 + a] = this.positions[s3 + a] as number
      this.vel[d3 + a] = this.vel[s3 + a] as number
      this.baseColors[d3 + a] = this.baseColors[s3 + a] as number
    }
    this.kinds[dst] = this.kinds[src] as number
    this.life[dst] = this.life[src] as number
    this.maxLife[dst] = this.maxLife[src] as number
    this.gravity[dst] = this.gravity[src] as number
  }
}

function cloneTemplate(template: any): any {
  if (!template) return new THREE.Group()
  try {
    return skeletonClone(template)
  } catch {
    try {
      return typeof template.clone === 'function' ? template.clone(true) : new THREE.Group()
    } catch {
      return new THREE.Group()
    }
  }
}

function templateAnimations(template: any): any[] {
  if (!template) return []
  if (Array.isArray(template.animations) && template.animations.length > 0) return template.animations
  if (Array.isArray(template.userData?.animations) && template.userData.animations.length > 0) return template.userData.animations
  if (Array.isArray(template.animations)) return template.animations
  if (Array.isArray(template.userData?.animations)) return template.userData.animations
  return []
}

function createRig(root: any, animations: any[]): Rig {
  const actions = new Map<string, any>()
  let mixer: any = null
  if (root && Array.isArray(animations) && animations.length > 0) {
    try {
      mixer = new THREE.AnimationMixer(root)
      for (const clip of animations) {
        if (!clip || !clip.name) continue
        try {
          const action = mixer.clipAction(clip)
          if (action) actions.set(String(clip.name), action)
        } catch {
          /* ignore */
        }
      }
      if (actions.size === 0) mixer = null
    } catch {
      mixer = null
      actions.clear()
    }
  }
  return { root, mixer, actions, current: null, currentAction: null }
}

function playClip(rig: Rig, name: string): void {
  if (!rig.mixer || rig.actions.size === 0) return
  let resolved = name
  if (!rig.actions.has(resolved)) {
    if (rig.actions.has('idle')) resolved = 'idle'
    else {
      const first = rig.actions.keys().next().value as string | undefined
      if (!first) return
      resolved = first
    }
  }
  if (rig.current === resolved && rig.currentAction) return
  const next = rig.actions.get(resolved)
  if (!next) return
  const prev = rig.currentAction
  try {
    if (prev && prev !== next && typeof prev.fadeOut === 'function') prev.fadeOut(0.15)
  } catch {
    /* ignore */
  }
  try {
    next.reset()
    if (typeof next.setEffectiveWeight === 'function') next.setEffectiveWeight(1)
    next.enabled = true
    if (typeof next.fadeIn === 'function') next.fadeIn(0.15)
    next.play()
  } catch {
    /* ignore */
  }
  rig.current = resolved
  rig.currentAction = next
}

function setCastReceive(root: any, cast: boolean, receive: boolean): void {
  if (!root || typeof root.traverse !== 'function') return
  root.traverse((node: any) => {
    if (node && node.isMesh) {
      node.castShadow = cast
      node.receiveShadow = receive
    }
  })
}

function expectedPickupKind(index: number): number {
  if (index <= 17) return 1
  if (index <= 23) return 2
  if (index <= 26) return 3
  if (index === 27) return 4
  return 0
}

export class WorldSync {
  private handle: RendererHandle
  private assets: Block1Assets
  private roots: any[] = []
  private worldRoot: any = null
  private worldShadowRoot: any = null
  private proceduralGeometries: any[] = []
  private proceduralMaterials: any[] = []
  private playerRig: Rig
  private bossRig: Rig
  private skateboard: any
  private toolBanana: any
  private toolBlaster: any
  private toolMegaphone: any
  private monkeyRigs: MonkeyRig[] = []
  private pickupBatches: PickupBatch[] = []
  private pickupBatchesByRegion: PickupBatch[][][] = Array.from({ length: 5 }, () => Array.from({ length: PICKUP_BATCH_REGION_COUNT }, () => []))
  private pickupCounts: Uint8Array[] = Array.from({ length: 5 }, () => new Uint8Array(PICKUP_BATCH_REGION_COUNT))
  private pickupTransform: any = new THREE.Object3D()
  private pickupMatrix: any = new THREE.Matrix4()
  private coinDropGroup: any
  private gateMesh: any
  private gateMaterial: any
  private ringMeshes: any[] = []
  private laneMesh: any
  private laneMaterial: any
  private projectileBatches: ProjectileBatch[] = []
  private projectileBatchesByKind: ProjectileBatch[][] = Array.from({ length: 8 }, () => [])
  private projectileCounts: Uint8Array = new Uint8Array(8)
  private projectileTransform: any = new THREE.Object3D()
  private projectileMatrix: any = new THREE.Matrix4()
  private blobInstances: any
  private blobTransform: any = new THREE.Object3D()
  private treeShadowGroups: TreeShadowGroup[] = []
  private foliageLodBatches: FoliageLodBatch[] = []
  private foliageLodInstances: FoliageLodInstance[] = []
  private foliageLodElapsed = 0
  private foliageLodMode: RendererHandle['graphicsMode'] | null = null
  private foliageAutoDistance = 35
  private foliageLowDistance = 22
  private lastTreeShadowX = Number.NaN
  private lastTreeShadowZ = Number.NaN
  private particlePoolA: ParticlePool | null = null
  private particlePoolB: ParticlePool | null = null
  private softParticleTex: any = null
  private nodeMaterials: any[] = []
  private shadowTarget: Float32Array = new Float32Array(2)
  private prevPickupKind: Uint8Array = new Uint8Array(32)
  private prevPickupX: Float32Array = new Float32Array(32)
  private prevPickupY: Float32Array = new Float32Array(32)
  private prevPickupZ: Float32Array = new Float32Array(32)
  private prevProjActive: Uint8Array = new Uint8Array(12)
  private prevProjKinds: Uint8Array = new Uint8Array(12)
  private prevProjMoved: Uint8Array = new Uint8Array(12)
  private prevProjX: Float32Array = new Float32Array(12)
  private prevProjY: Float32Array = new Float32Array(12)
  private prevProjZ: Float32Array = new Float32Array(12)
  private prevRingProgress: Float32Array = new Float32Array(3)
  private prevRingActive: Uint8Array = new Uint8Array(3)
  private prevRingX: Float32Array = new Float32Array(3)
  private prevRingY: Float32Array = new Float32Array(3)
  private prevRingZ: Float32Array = new Float32Array(3)
  private prevRingOuter: Float32Array = new Float32Array(3)
  private prevMonkeyState: Uint8Array = new Uint8Array(12)
  private footstepTimer = 0
  private coinBeaconTimer = 0
  private meleePuffCd = 0
  private prevToolCdRatio = -1
  private rngState = 22222
  private lastMs: number | null = null
  private disposed = false

  constructor(handle: RendererHandle, assets: Block1Assets) {
    this.handle = handle
    this.assets = assets
    const scene: any = handle.scene

    try {
      if (assets.envTex && !scene.environment && typeof handle.envSet === 'function') handle.envSet(assets.envTex)
    } catch {
      /* ignore */
    }

    let world: any = null
    try {
      world = assets.world ?? (typeof assets.makeFallbackWorld === 'function' ? assets.makeFallbackWorld() : null)
    } catch {
      world = null
    }
    if (world) {
      this.worldRoot = world
      setCastReceive(world, assets.world ? false : true, true)
      scene.add(world)
      this.roots.push(world)
      if (assets.world) {
        this.configureFoliageLod(world)
        const shadowCasters = this.makeWorldShadowCasters(world)
        if (shadowCasters) {
          this.worldShadowRoot = shadowCasters
          scene.add(shadowCasters)
          this.roots.push(shadowCasters)
        }
      }
    }

    const playerRoot: any = cloneTemplate(assets.player)
    setCastReceive(playerRoot, true, false)
    this.playerRig = createRig(playerRoot, templateAnimations(assets.player))
    scene.add(playerRoot)
    this.roots.push(playerRoot)

    this.skateboard = cloneTemplate(assets.props?.skateboard)
    setCastReceive(this.skateboard, true, false)
    this.skateboard.position.set(0, 0.06, 0)
    this.skateboard.visible = false
    playerRoot.add(this.skateboard)

    this.toolBanana = this.makeToolMesh(assets.props?.bananaDecoy, playerRoot)
    this.toolBlaster = this.makeToolMesh(assets.props?.waterBlaster, playerRoot)
    this.toolMegaphone = this.makeToolMesh(assets.props?.megaphone, playerRoot)

    const bossRoot: any = cloneTemplate(assets.boss)
    setCastReceive(bossRoot, true, false)
    this.bossRig = createRig(bossRoot, templateAnimations(assets.boss))
    scene.add(bossRoot)
    this.roots.push(bossRoot)

    const monkeyAnimations: any[] = templateAnimations(assets.monkey)
    for (let i = 0; i < 12; i += 1) {
      const root: any = cloneTemplate(assets.monkey)
      setCastReceive(root, true, false)
      const rig: Rig = createRig(root, monkeyAnimations)
      scene.add(root)
      this.roots.push(root)
      this.monkeyRigs.push({ root, rig })
    }

    const pickupTemplates: Record<number, any> = {
      1: assets.props?.snackCoin,
      2: assets.props?.supplyCrate,
      3: assets.props?.staminaMango,
      4: assets.props?.courtCoconut,
    }
    for (const kind of [1, 2, 3, 4]) {
      const template = pickupTemplates[kind]
      if (!template) continue
      template.updateMatrixWorld(true)
      const inverseRoot = new THREE.Matrix4().copy(template.matrixWorld).invert()
      const sources: Array<{ name: string; geometry: any; material: any; renderOrder: number; layerMask: number; localMatrix: any }> = []
      template.traverse((source: any) => {
        if (!source?.isMesh || !source.geometry || !source.material) return
        sources.push({
          name: source.name,
          geometry: source.geometry,
          material: source.material,
          renderOrder: source.renderOrder,
          layerMask: source.layers.mask,
          localMatrix: new THREE.Matrix4().multiplyMatrices(inverseRoot, source.matrixWorld),
        })
      })
      for (let region = 0; region < PICKUP_BATCH_REGION_COUNT; region += 1) {
        for (const source of sources) {
          const mesh: any = new THREE.InstancedMesh(source.geometry, source.material, 32)
          mesh.name = `pickup-${kind}-${region}-${source.name}`
          mesh.count = 0
          mesh.visible = false
          mesh.frustumCulled = true
          mesh.castShadow = true
          mesh.receiveShadow = true
          mesh.renderOrder = source.renderOrder
          mesh.layers.mask = source.layerMask
          mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage)
          scene.add(mesh)
          this.roots.push(mesh)
          const batch: PickupBatch = {
            kind,
            region,
            mesh,
            localMatrix: source.localMatrix,
          }
          this.pickupBatches.push(batch)
          this.pickupBatchesByRegion[kind]?.[region]?.push(batch)
        }
      }
    }

    this.coinDropGroup = new THREE.Group()
    const coinDropNode: any = cloneTemplate(assets.props?.coinDrop)
    setCastReceive(coinDropNode, true, true)
    this.coinDropGroup.add(coinDropNode)
    const beaconGeo: any = new THREE.CylinderGeometry(0.65, 0.65, 6, 20, 1, true)
    this.proceduralGeometries.push(beaconGeo)
    const beaconMat: any = new THREE.MeshBasicMaterial({
      color: 0xffd76a,
      map: assets.tex?.beacon || undefined,
      transparent: true,
      opacity: 0.35,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      side: THREE.DoubleSide,
    })
    beaconMat.name = 'coin_drop_beacon'
    this.proceduralMaterials.push(beaconMat)
    const beacon: any = new THREE.Mesh(beaconGeo, beaconMat)
    beacon.position.y = 3
    beacon.renderOrder = 5
    this.coinDropGroup.add(beacon)
    this.coinDropGroup.visible = false
    scene.add(this.coinDropGroup)
    this.roots.push(this.coinDropGroup)

    const gateGeo: any = new THREE.BoxGeometry(3.6, 3, 0.15)
    this.proceduralGeometries.push(gateGeo)
    this.gateMaterial = new THREE.MeshStandardMaterial({
      color: 0x8f9aa3,
      roughness: 0.6,
      metalness: 0.55,
      transparent: true,
      opacity: 0.6,
    })
    this.proceduralMaterials.push(this.gateMaterial)
    this.gateMesh = new THREE.Mesh(gateGeo, this.gateMaterial)
    this.gateMesh.castShadow = true
    this.gateMesh.receiveShadow = true
    scene.add(this.gateMesh)
    this.roots.push(this.gateMesh)

    const ringGeo: any = new THREE.RingGeometry(0.86, 1, 48)
    try {
      ringGeo.rotateX(-Math.PI / 2)
    } catch {
      /* ignore */
    }
    this.proceduralGeometries.push(ringGeo)
    for (let i = 0; i < 3; i += 1) {
      const mat: any = new THREE.MeshBasicMaterial({
        color: 0xe83a30,
        transparent: true,
        opacity: 0.6,
        depthWrite: false,
        side: THREE.DoubleSide,
      })
      mat.name = 'boss_slam_telegraph_ring'
      this.proceduralMaterials.push(mat)
      const mesh: any = new THREE.Mesh(ringGeo, mat)
      mesh.visible = false
      mesh.renderOrder = 4
      scene.add(mesh)
      this.roots.push(mesh)
      this.ringMeshes.push(mesh)
    }

    const laneGeo: any = new THREE.PlaneGeometry(1, 1)
    try {
      laneGeo.rotateX(-Math.PI / 2)
    } catch {
      /* ignore */
    }
    this.proceduralGeometries.push(laneGeo)
    this.laneMaterial = new THREE.MeshBasicMaterial({
      color: 0xe83a30,
      map: assets.tex?.lane || undefined,
      transparent: true,
      opacity: 0.45,
      depthWrite: false,
      side: THREE.DoubleSide,
    })
    this.laneMaterial.name = 'boss_telegraph_lane'
    this.proceduralMaterials.push(this.laneMaterial)
    this.laneMesh = new THREE.Mesh(laneGeo, this.laneMaterial)
    this.laneMesh.visible = false
    this.laneMesh.renderOrder = 3
    scene.add(this.laneMesh)
    this.roots.push(this.laneMesh)

    const projectileTemplates: Record<number, any> = {
      1: assets.props?.bananaDecoy,
      4: assets.props?.courtCoconut,
      5: assets.props?.twigCoconut,
      6: assets.props?.courtCoconut,
      7: assets.props?.trashBin,
    }
    for (const kind of PROJECTILE_KINDS) {
      const template = projectileTemplates[kind]
      if (!template) continue
      template.updateMatrixWorld(true)
      const inverseRoot = new THREE.Matrix4().copy(template.matrixWorld).invert()
      template.traverse((source: any) => {
        if (!source?.isMesh || !source.geometry || !source.material) return
        const mesh: any = new THREE.InstancedMesh(source.geometry, source.material, 12)
        mesh.name = `projectile-${kind}-${source.name}`
        mesh.count = 0
        mesh.visible = false
        mesh.frustumCulled = false
        mesh.castShadow = true
        mesh.receiveShadow = false
        mesh.renderOrder = source.renderOrder
        mesh.layers.mask = source.layers.mask
        mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage)
        scene.add(mesh)
        this.roots.push(mesh)
        const batch: ProjectileBatch = {
          kind,
          mesh,
          localMatrix: new THREE.Matrix4().multiplyMatrices(inverseRoot, source.matrixWorld),
        }
        this.projectileBatches.push(batch)
        this.projectileBatchesByKind[kind]?.push(batch)
      })
    }

    this.blobInstances = this.makeBlobInstances()
    scene.add(this.blobInstances)
    this.roots.push(this.blobInstances)

    try {
      this.softParticleTex = this.handle.renderer?.isWebGPURenderer === true ? null : makeSoftCircleTexture()
      const normalPool = new ParticlePool(PARTICLE_CAPACITY, 0.5, false, this.softParticleTex)
      this.particlePoolA = normalPool
      normalPool.points.renderOrder = 6
      scene.add(normalPool.points)
      this.roots.push(normalPool.points)
      const sparkPool = new ParticlePool(PARTICLE_CAPACITY, 0.22, true, this.softParticleTex)
      this.particlePoolB = sparkPool
      sparkPool.points.renderOrder = 7
      scene.add(sparkPool.points)
      this.roots.push(sparkPool.points)
    } catch {
      this.particlePoolA = null
      this.particlePoolB = null
    }
    const nodeMaterialsReady = this.applyTslMaterials(world)
    scene.userData = scene.userData || {}
    scene.userData.pdNodeMaterialsReady = nodeMaterialsReady
    scene.userData.pdWarmupVfx = { prepare: () => this.prepareWarmupVfx() }
  }

  private makeToolMesh(template: any, parent: any): any {
    const node: any = cloneTemplate(template)
    setCastReceive(node, true, false)
    node.position.set(0.35, 1.1, -0.45)
    node.visible = false
    if (parent) parent.add(node)
    return node
  }

  private configureFoliageLod(world: any): void {
    const trees = world?.getObjectByName?.('trees')
    const data = trees?.userData?.foliageLod
    if (!trees || !Array.isArray(data?.batches) || !Array.isArray(data?.instances)) return
    const autoDistance = Number(data.autoDistance)
    const lowDistance = Number(data.lowDistance)
    if (Number.isFinite(autoDistance) && autoDistance > 0) this.foliageAutoDistance = autoDistance
    if (Number.isFinite(lowDistance) && lowDistance > 0) this.foliageLowDistance = lowDistance
    const batches = new Map<string, FoliageLodBatch>()
    for (const definition of data.batches) {
      if (definition?.tier !== 'high' && definition?.tier !== 'billboard') continue
      const name = String(definition.node ?? '')
      const mesh = name.length > 0 ? trees.getObjectByName?.(name) : null
      const indexAttribute = mesh?.geometry?.getIndex?.()
      const originalIndices = indexAttribute?.array
      if (!(originalIndices instanceof Uint16Array) && !(originalIndices instanceof Uint32Array)) continue
      const sourceIndices = originalIndices.slice() as Uint16Array | Uint32Array
      const outputIndices = sourceIndices.slice() as Uint16Array | Uint32Array
      indexAttribute.array = outputIndices
      indexAttribute.setUsage(THREE.DynamicDrawUsage)
      indexAttribute.needsUpdate = true
      const batch: FoliageLodBatch = {
        id: String(definition.id ?? ''),
        tier: definition.tier,
        mesh,
        indexAttribute,
        sourceIndices,
        outputIndices,
        selectedRanges: [],
      }
      if (batch.id.length === 0) continue
      if (batch.tier === 'billboard') {
        mesh.geometry.setDrawRange(0, 0)
        mesh.visible = false
      }
      batches.set(batch.id, batch)
    }
    const instances: FoliageLodInstance[] = []
    for (const item of data.instances) {
      if (!Array.isArray(item?.position) || item.position.length !== 2 || !item.ranges) continue
      const x = Number(item.position[0])
      const z = Number(item.position[1])
      if (!Number.isFinite(x) || !Number.isFinite(z)) continue
      const instance: FoliageLodInstance = { x, z, high: [], billboard: [] }
      for (const [id, batch] of batches) {
        const value = item.ranges[id]
        if (!Array.isArray(value) || value.length !== 2) continue
        const start = Math.floor(Number(value[0]))
        const count = Math.floor(Number(value[1]))
        if (!Number.isFinite(start) || !Number.isFinite(count) || start < 0 || count < 0) continue
        if (start + count > batch.sourceIndices.length || count === 0) continue
        const range = { batch, start, count }
        if (batch.tier === 'high') instance.high.push(range)
        else instance.billboard.push(range)
      }
      if (instance.high.length > 0 && instance.billboard.length > 0) instances.push(instance)
    }
    this.foliageLodBatches = Array.from(batches.values())
    this.foliageLodInstances = instances
  }

  private updateFoliageLod(dt: number): void {
    this.foliageLodElapsed += dt
    const mode = this.handle.graphicsMode
    if (mode === this.foliageLodMode && this.foliageLodElapsed < 0.2) return
    this.foliageLodElapsed = 0
    this.foliageLodMode = mode
    const camera: any = this.handle.camera
    if (!camera || this.foliageLodInstances.length === 0 || this.foliageLodBatches.length === 0) return
    const distance = mode === 'low' ? this.foliageLowDistance : this.foliageAutoDistance
    const distanceSquared = distance * distance
    const x = camera.position.x as number
    const z = camera.position.z as number
    for (const batch of this.foliageLodBatches) batch.selectedRanges.length = 0
    for (const instance of this.foliageLodInstances) {
      const dx = instance.x - x
      const dz = instance.z - z
      const ranges = dx * dx + dz * dz <= distanceSquared ? instance.high : instance.billboard
      for (const range of ranges) range.batch.selectedRanges.push(range)
    }
    for (const batch of this.foliageLodBatches) {
      let outputOffset = 0
      for (const range of batch.selectedRanges) {
        for (let index = 0; index < range.count; index += 1) {
          batch.outputIndices[outputOffset + index] = batch.sourceIndices[range.start + index] as number
        }
        outputOffset += range.count
      }
      batch.indexAttribute.needsUpdate = true
      batch.mesh.geometry.setDrawRange(0, outputOffset)
      batch.mesh.visible = outputOffset > 0
    }
  }

  private makeWorldShadowCasters(world: any): any {
    if (!world || typeof world.traverse !== 'function') return null
    try {
      world.updateMatrixWorld(true)
    } catch {
      void 0
    }
    const trees: any = typeof world.getObjectByName === 'function' ? world.getObjectByName('trees') : null
    const treeMeshes = new Set<any>()
    const positionsBySide = new Map<number, number[]>()
    const indexPosition = new THREE.Vector3()
    if (trees && typeof trees.traverse === 'function') {
      const foliageData = trees.userData?.foliageLod
      if (Array.isArray(foliageData?.batches)) {
        for (const batch of foliageData.batches) {
          if (batch?.tier !== 'high') continue
          const node = trees.getObjectByName?.(String(batch.node ?? ''))
          if (!node || typeof node.traverse !== 'function') continue
          node.traverse((child: any) => {
            if (child?.isMesh) treeMeshes.add(child)
          })
        }
      } else {
        trees.traverse((node: any) => {
          if (node?.isMesh) treeMeshes.add(node)
        })
      }
    }
    world.traverse((node: any) => {
      if (!node?.isMesh) return
      const sourceMaterials: any[] = Array.isArray(node.material) ? node.material : [node.material]
      if (treeMeshes.has(node) || sourceMaterials.some((material: any) => TREE_SHADOW_MATERIAL_NAMES.has(String(material?.name || '').toLowerCase()))) {
        treeMeshes.add(node)
        return
      }
      const geometry = node.geometry
      const position = geometry?.attributes?.position
      if (!position) return
      const sourceIndex = typeof geometry.getIndex === 'function' ? geometry.getIndex() : geometry.index
      const indexCount = sourceIndex ? sourceIndex.count : position.count
      const groups = geometry.groups?.length
        ? geometry.groups
        : [{ start: 0, count: indexCount, materialIndex: 0 }]
      const materials = Array.isArray(node.material) ? node.material : [node.material]
      for (const group of groups) {
        const material = materials[group.materialIndex] ?? materials[0]
        const side = material?.shadowSide ?? material?.side ?? THREE.FrontSide
        let positions = positionsBySide.get(side)
        if (!positions) {
          positions = []
          positionsBySide.set(side, positions)
        }
        const start = Math.max(0, group.start ?? 0)
        const end = Math.min(indexCount, start + Math.max(0, group.count ?? indexCount))
        for (let offset = start; offset + 2 < end; offset += 3) {
          for (let vertex = 0; vertex < 3; vertex += 1) {
            const sourceVertex = sourceIndex ? sourceIndex.getX(offset + vertex) : offset + vertex
            indexPosition.fromBufferAttribute(position, sourceVertex).applyMatrix4(node.matrixWorld)
            positions.push(indexPosition.x, indexPosition.y, indexPosition.z)
          }
        }
      }
    })
    for (const tree of treeMeshes) this.addTreeShadowCasters(tree)
    if (positionsBySide.size === 0) return null
    const root: any = new THREE.Group()
    root.name = 'block1-shadow-casters'
    for (const [side, positions] of positionsBySide) {
      if (positions.length === 0) continue
      const geometry: any = new THREE.BufferGeometry()
      geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
      const material: any = new THREE.MeshBasicMaterial({ side })
      const mesh: any = new THREE.Mesh(geometry, material)
      mesh.castShadow = true
      mesh.receiveShadow = false
      mesh.frustumCulled = false
      mesh.layers.set(1)
      root.add(mesh)
      this.proceduralGeometries.push(geometry)
      this.proceduralMaterials.push(material)
    }
    return root.children.length > 0 ? root : null
  }

  private addTreeShadowCasters(trees: any): void {
    const sourceGeometry = trees?.geometry
    const position = sourceGeometry?.attributes?.position
    if (!sourceGeometry || !position || !trees.parent) return
    const sourceIndex = typeof sourceGeometry.getIndex === 'function' ? sourceGeometry.getIndex() : sourceGeometry.index
    const indexCount = sourceIndex ? sourceIndex.count : position.count
    const groups = sourceGeometry.groups?.length
      ? sourceGeometry.groups
      : [{ start: 0, count: indexCount, materialIndex: 0 }]
    const materials = Array.isArray(trees.material) ? trees.material : [trees.material]
    const a = new THREE.Vector3()
    const b = new THREE.Vector3()
    const c = new THREE.Vector3()
    for (const group of groups) {
      const start = Math.max(0, group.start ?? 0)
      const end = Math.min(indexCount, start + Math.max(0, group.count ?? indexCount))
      const triangleCount = Math.floor((end - start) / 3)
      if (triangleCount === 0) continue
      const sourceIndices = new Uint32Array(triangleCount * 3)
      const centersXZ = new Float32Array(triangleCount * 2)
      for (let triangle = 0; triangle < triangleCount; triangle += 1) {
        const offset = start + triangle * 3
        const first = sourceIndex ? sourceIndex.getX(offset) : offset
        const second = sourceIndex ? sourceIndex.getX(offset + 1) : offset + 1
        const third = sourceIndex ? sourceIndex.getX(offset + 2) : offset + 2
        const vertexOffset = triangle * 3
        sourceIndices[vertexOffset] = first
        sourceIndices[vertexOffset + 1] = second
        sourceIndices[vertexOffset + 2] = third
        a.fromBufferAttribute(position, first).applyMatrix4(trees.matrixWorld)
        b.fromBufferAttribute(position, second).applyMatrix4(trees.matrixWorld)
        c.fromBufferAttribute(position, third).applyMatrix4(trees.matrixWorld)
        centersXZ[triangle * 2] = (a.x + b.x + c.x) / 3
        centersXZ[triangle * 2 + 1] = (a.z + b.z + c.z) / 3
      }
      const proxyGeometry: any = new THREE.BufferGeometry()
      proxyGeometry.setAttribute('position', position)
      const normal = sourceGeometry.attributes.normal
      if (normal) proxyGeometry.setAttribute('normal', normal)
      const indexArray = new Uint32Array(sourceIndices.length)
      proxyGeometry.setIndex(new THREE.BufferAttribute(indexArray, 1))
      proxyGeometry.setDrawRange(0, 0)
      const material = materials[group.materialIndex] ?? materials[0]
      if (!material) continue
      const proxy: any = new THREE.Mesh(proxyGeometry, material)
      proxy.name = `block1-tree-shadow-${group.materialIndex}`
      proxy.position.copy(trees.position)
      proxy.quaternion.copy(trees.quaternion)
      proxy.scale.copy(trees.scale)
      proxy.castShadow = true
      proxy.receiveShadow = false
      proxy.frustumCulled = false
      proxy.layers.set(1)
      trees.parent.add(proxy)
      this.proceduralGeometries.push(proxyGeometry)
      this.treeShadowGroups.push({ mesh: proxy, sourceIndices, centersXZ, indexArray })
    }
    this.updateTreeShadowCasters(0, 0)
  }

  private updateTreeShadowCasters(x: number, z: number): void {
    if (this.treeShadowGroups.length === 0) return
    const movedX = x - this.lastTreeShadowX
    const movedZ = z - this.lastTreeShadowZ
    if (movedX * movedX + movedZ * movedZ < 36) return
    this.lastTreeShadowX = x
    this.lastTreeShadowZ = z
    const radiusSquared = TREE_SHADOW_RADIUS * TREE_SHADOW_RADIUS
    for (const group of this.treeShadowGroups) {
      let count = 0
      for (let triangle = 0; triangle < group.centersXZ.length / 2; triangle += 1) {
        const centerX = group.centersXZ[triangle * 2] as number
        const centerZ = group.centersXZ[triangle * 2 + 1] as number
        const dx = centerX - x
        const dz = centerZ - z
        if (dx * dx + dz * dz > radiusSquared) continue
        const sourceOffset = triangle * 3
        group.indexArray[count] = group.sourceIndices[sourceOffset] as number
        group.indexArray[count + 1] = group.sourceIndices[sourceOffset + 1] as number
        group.indexArray[count + 2] = group.sourceIndices[sourceOffset + 2] as number
        count += 3
      }
      group.mesh.geometry.setDrawRange(0, count)
      group.mesh.geometry.index.needsUpdate = true
      group.mesh.visible = count > 0
    }
  }

  private makeBlobInstances(): any {
    const geo: any = new THREE.CircleGeometry(0.5, 24)
    try {
      geo.rotateX(-Math.PI / 2)
    } catch {
      /* ignore */
    }
    this.proceduralGeometries.push(geo)
    const hasTex = Boolean(this.assets.tex?.blob)
    const mat: any = new THREE.MeshBasicMaterial({
      color: hasTex ? 0xffffff : 0x000000,
      map: hasTex ? this.assets.tex.blob : undefined,
      transparent: true,
      opacity: 0.35,
      depthWrite: false,
    })
    mat.name = 'blob_shadow'
    this.proceduralMaterials.push(mat)
    const mesh: any = new THREE.InstancedMesh(geo, mat, 14)
    mesh.count = 0
    mesh.frustumCulled = false
    mesh.renderOrder = 1
    return mesh
  }

  private setBlobInstance(index: number, x: number, z: number, scale: number): void {
    const transform = this.blobTransform
    transform.position.set(x, 0.02, z)
    transform.scale.set(scale, 1, scale)
    transform.updateMatrix()
    this.blobInstances.setMatrixAt(index, transform.matrix)
  }

  private rand(): number {
    this.rngState = (Math.imul(this.rngState, 1664525) + 1013904223) >>> 0
    return this.rngState / 4294967296
  }

  private randRange(min: number, max: number): number {
    return min + (max - min) * this.rand()
  }

  private spawnParticle(kind: number, x: number, y: number, z: number, vx: number, vy: number, vz: number, lifeSec: number): void {
    const pool = kind === 2 ? this.particlePoolB : this.particlePoolA
    if (!pool) return
    try {
      pool.spawn(x, y, z, vx, vy, vz, lifeSec, kind)
    } catch {
      /* ignore */
    }
  }

  private spawnBurst(kind: number, count: number, x: number, y: number, z: number, speedMin: number, speedMax: number, upMin: number, upMax: number, lifeMin: number, lifeMax: number): void {
    for (let k = 0; k < count; k += 1) {
      const angle = this.rand() * Math.PI * 2
      const speed = this.randRange(speedMin, speedMax)
      this.spawnParticle(
        kind,
        x,
        y,
        z,
        Math.cos(angle) * speed,
        this.randRange(upMin, upMax),
        Math.sin(angle) * speed,
        this.randRange(lifeMin, lifeMax),
      )
    }
  }

  private spawnRingDust(x: number, y: number, z: number, radius: number): void {
    const ringRadius = Math.max(radius, 0.5)
    for (let k = 0; k < 22; k += 1) {
      const angle = (k / 22) * Math.PI * 2 + this.randRange(-0.1, 0.1)
      const dist = ringRadius * this.randRange(0.8, 1.0)
      const outward = this.randRange(1.2, 3.2)
      this.spawnParticle(
        0,
        x + Math.cos(angle) * dist,
        y + this.randRange(0.02, 0.2),
        z + Math.sin(angle) * dist,
        Math.cos(angle) * outward,
        this.randRange(0.7, 2.0),
        Math.sin(angle) * outward,
        this.randRange(0.55, 1.05),
      )
    }
  }

  private applyTslMaterials(world: any): Promise<void> {
    const renderer: any = this.handle.renderer
    const scene: any = this.handle.scene
    if (!world || !renderer?.backend || typeof scene?.traverse !== 'function') return Promise.resolve()
    return (async (): Promise<void> => {
      try {
        const [wg, tsl]: any[] = await Promise.all([import('three/webgpu'), import('three/tsl')])
        if (this.disposed) return
        const BasicCtor: any = wg.MeshBasicNodeMaterial
        const StandardCtor: any = wg.MeshStandardNodeMaterial
        if (typeof BasicCtor !== 'function' || typeof StandardCtor !== 'function') return
        const materialCache = new Map<any, any>()
        const replacedMaterials = new Set<any>()
        const textureSlots = ['normalMap', 'roughnessMap', 'metalnessMap', 'aoMap', 'lightMap', 'emissiveMap', 'alphaMap']
        const copyCommon = (original: any, material: any, includeMap: boolean): void => {
          material.name = original.name || ''
          if (original.color && material.color?.copy) material.color.copy(original.color)
          if (includeMap && original.map) material.map = original.map
          for (const key of textureSlots) {
            if (original[key]) material[key] = original[key]
          }
          if (typeof original.opacity === 'number') material.opacity = original.opacity
          if (typeof original.roughness === 'number' && 'roughness' in material) material.roughness = original.roughness
          if (typeof original.metalness === 'number' && 'metalness' in material) material.metalness = original.metalness
          if (typeof original.side === 'number') material.side = original.side
          if (typeof original.transparent === 'boolean') material.transparent = original.transparent
          if (typeof original.depthWrite === 'boolean') material.depthWrite = original.depthWrite
          if (typeof original.alphaTest === 'number') material.alphaTest = original.alphaTest
          if (typeof original.envMapIntensity === 'number') material.envMapIntensity = original.envMapIntensity
          if (typeof original.lightMapIntensity === 'number') material.lightMapIntensity = original.lightMapIntensity
          if (typeof original.blending === 'number') material.blending = original.blending
          material.vertexColors = original.vertexColors
        }
        const effectFor = (name: string): string | null => {
          if (name === 'canopy_a' || name === 'canopy_b') return 'canopy'
          if (name === 'blob_shadow') return 'blob'
          if (name === 'coin_drop_beacon' || name === 'boss_slam_telegraph_ring' || name === 'boss_telegraph_lane') return 'pulse'
          if (name.includes('puddle') || name.includes('asphalt') || name.includes('court')) return 'wet'
          if (name.includes('glass')) return 'glass'
          return null
        }
        const createNodeMaterial = (original: any, effect: string): any => {
          const basic = effect === 'blob' || effect === 'pulse'
          const material: any = new (basic ? BasicCtor : StandardCtor)()
          copyCommon(original, material, effect !== 'glass')
          if (!original.map && original.color && typeof tsl.color === 'function') material.colorNode = tsl.color(original.color)
          if (effect === 'blob') {
            material.opacityNode = tsl.float(typeof original.opacity === 'number' ? original.opacity : 0.35)
          } else if (effect === 'pulse') {
            const opacity = typeof original.opacity === 'number' ? original.opacity : 0.45
            material.opacityNode = tsl.float(opacity).mul(tsl.sin(tsl.time.mul(2.8)).mul(0.12).add(0.88))
          } else if (effect === 'canopy') {
            const phaseBias = original.name === 'canopy_b' ? 1.7 : 0
            const positionLocal: any = tsl.positionLocal
            const normalLocal: any = tsl.normalLocal
            const phase = positionLocal.x.mul(0.35).add(positionLocal.z.mul(0.21)).add(tsl.float(phaseBias))
            const gate = tsl.smoothstep(1.5, 4.5, positionLocal.y)
            const wave = tsl.sin(tsl.time.mul(1.4).add(phase)).mul(0.06).mul(gate)
            material.positionNode = positionLocal.add(normalLocal.mul(wave))
          } else if (effect === 'wet') {
            const view = tsl.normalize(tsl.cameraPosition.sub(tsl.positionWorld))
            const facing = tsl.saturate(tsl.abs(tsl.dot(tsl.normalWorld, view)))
            const fresnel = tsl.pow(tsl.oneMinus(facing), 4)
            const roughness = typeof original.roughness === 'number' ? original.roughness : 0.4
            material.roughnessNode = tsl.mix(tsl.float(roughness), tsl.float(Math.max(0.1, roughness * 0.45)), fresnel.mul(0.35))
            material.envMapIntensity = Math.max(1.1, material.envMapIntensity || 0.8)
          } else if (effect === 'glass') {
            const view = tsl.normalize(tsl.cameraPosition.sub(tsl.positionWorld))
            const facing = tsl.saturate(tsl.abs(tsl.dot(tsl.normalWorld, view)))
            const fresnel = tsl.pow(tsl.oneMinus(facing), 3)
            const tint = tsl.color(0x8fbfc6)
            const base = original.map
              ? tsl.texture(original.map, tsl.uv()).rgb.mul(tsl.color(original.color || 0xffffff))
              : tsl.color(original.color || 0x6f9ca8)
            material.colorNode = tsl.mix(base, tint, fresnel.mul(0.55))
            const opacity = typeof original.opacity === 'number' ? original.opacity : 0.85
            material.opacityNode = tsl.float(opacity).mul(fresnel.mul(0.25).add(0.75))
            material.transparent = true
            material.roughness = typeof original.roughness === 'number' ? original.roughness : 0.2
          }
          material.needsUpdate = true
          this.nodeMaterials.push(material)
          return material
        }
        const materialFor = (original: any): any => {
          const name = String(original?.name || '').toLowerCase()
          const effect = effectFor(name)
          if (!effect) return original
          let material = materialCache.get(original)
          if (!material) {
            material = createNodeMaterial(original, effect)
            materialCache.set(original, material)
            replacedMaterials.add(original)
          }
          return material
        }
        scene.traverse((node: any) => {
          if (this.disposed || !node?.isMesh || !node.material) return
          if (Array.isArray(node.material)) {
            const nextMaterials = node.material.map((material: any) => materialFor(material))
            if (nextMaterials.some((material: any, index: number) => material !== node.material[index])) node.material = nextMaterials
            return
          }
          const nextMaterial = materialFor(node.material)
          if (nextMaterial !== node.material) node.material = nextMaterial
        })
        for (const material of replacedMaterials) {
          try {
            material.dispose?.()
          } catch {
            void 0
          }
        }
      } catch {
        void 0
      }
    })()
  }

  private prepareWarmupVfx(): () => void {
    const ring: any = this.ringMeshes[0]
    const objects: any[] = [ring, this.laneMesh, this.coinDropGroup, this.particlePoolA?.points, this.particlePoolB?.points].filter(Boolean)
    const snapshots = objects.map((object: any) => ({
      object,
      visible: object.visible,
      position: object.position.clone(),
      scale: object.scale.clone(),
      rotation: object.rotation.clone(),
      warmupVfx: object.userData?.pdWarmupVfx,
    }))
    if (ring) {
      ring.visible = true
      ring.position.set(0, 0.04, -2)
      ring.scale.setScalar(3.5)
    }
    if (this.laneMesh) {
      this.laneMesh.visible = true
      this.laneMesh.position.set(0, 0.05, -4)
      this.laneMesh.scale.set(5, 1, 2)
    }
    if (this.coinDropGroup) {
      this.coinDropGroup.visible = true
      this.coinDropGroup.position.set(2, 0, -2)
      this.coinDropGroup.scale.setScalar(1.4)
    }
    for (let index = 0; index < 8; index += 1) {
      const step = index / 7
      this.particlePoolA?.spawn(-1.6 + step * 1.2, 0.7 + step * 0.6, -3, 2.5, 0.25, -0.5, 0.8, 1)
    }
    for (let index = 0; index < 18; index += 1) {
      const angle = (index / 18) * Math.PI * 2
      this.particlePoolB?.spawn(Math.cos(angle) * 0.5, 0.5, -2.5 + Math.sin(angle) * 0.5, Math.cos(angle) * 1.3, 1.4, Math.sin(angle) * 1.3, 0.8, 2)
    }
    for (const object of objects) {
      object.userData = object.userData || {}
      object.userData.pdWarmupVfx = true
    }
    this.particlePoolA?.update(0)
    this.particlePoolB?.update(0)
    return (): void => {
      for (const snapshot of snapshots) {
        snapshot.object.visible = snapshot.visible
        snapshot.object.position.copy(snapshot.position)
        snapshot.object.scale.copy(snapshot.scale)
        snapshot.object.rotation.copy(snapshot.rotation)
        if (snapshot.warmupVfx === undefined) delete snapshot.object.userData.pdWarmupVfx
        else snapshot.object.userData.pdWarmupVfx = snapshot.warmupVfx
      }
      this.particlePoolA?.clear()
      this.particlePoolB?.clear()
    }
  }

  sync(bridge: SimBridge, nowMs: number): void {
    if (this.disposed) return
    let transforms: Float32Array
    let pickups: Float32Array
    try {
      bridge.ensureViews?.()
      transforms = bridge.transforms
      pickups = bridge.pickups
    } catch {
      return
    }
    if (!transforms || !pickups) return

    let dt = 0
    if (this.lastMs !== null) {
      dt = (nowMs - this.lastMs) / 1000
      if (!Number.isFinite(dt) || dt < 0) dt = 0
      if (dt > 0.05) dt = 0.05
    }
    this.lastMs = nowMs

    const slotAt = (slot: number): number => slot * 8

    const pBase = slotAt(0)
    const px = transforms[pBase] as number
    const py = transforms[pBase + 1] as number
    const pz = transforms[pBase + 2] as number
    const playerYaw = transforms[pBase + 3] as number
    const playerAnim = Math.round(transforms[pBase + 5] as number)
    const skating = (transforms[pBase + 7] as number) > 0.5
    this.updateTreeShadowCasters(px, pz)
    let blobCount = 0
    const playerRoot: any = this.playerRig.root
    if (playerRoot) {
      playerRoot.position.set(px, py, pz)
      playerRoot.rotation.set(0, playerYaw, 0)
      playerRoot.visible = true
    }
    if (this.skateboard) this.skateboard.visible = skating
    const playerClip = skating ? 'skate' : (PLAYER_CLIPS[playerAnim] || 'idle')
    playClip(this.playerRig, playerClip)
    this.setBlobInstance(blobCount++, px, pz, 0.9)

    let toolId = 0
    let toolCdRatio = 0
    let bossWindup = 0
    try {
      bridge.ensureViews?.()
      toolId = bridge.hud.getUint8(31)
      toolCdRatio = bridge.hud.getFloat32(32, true)
      bossWindup = bridge.meta.getFloat32(12, true)
    } catch {
      toolId = 0
      toolCdRatio = 0
      bossWindup = 0
    }
    if (this.toolBanana) this.toolBanana.visible = toolId === 1
    if (this.toolBlaster) this.toolBlaster.visible = toolId === 2
    if (this.toolMegaphone) this.toolMegaphone.visible = toolId === 3

    const bBase = slotAt(2)
    const bossRoot: any = this.bossRig.root
    const bossVisible = (transforms[bBase + 4] as number) > 0.5
    if (bossRoot) {
      bossRoot.position.set(transforms[bBase] as number, transforms[bBase + 1] as number, transforms[bBase + 2] as number)
      bossRoot.rotation.set(0, transforms[bBase + 3] as number, 0)
      bossRoot.visible = bossVisible
    }
    if (bossVisible) this.setBlobInstance(blobCount++, transforms[bBase] as number, transforms[bBase + 2] as number, 3)
    const bossPhase = Math.round(transforms[bBase + 5] as number)
    let bossClip = 'idle'
    if (bossPhase === 99) bossClip = 'defeat'
    else if (bossPhase === 11 || bossPhase === 12) bossClip = 'chest_beat'
    else if (bossPhase >= 1 && bossPhase <= 3) {
      bossClip = bossWindup > 0.02 ? 'leap_slam' : (bossPhase === 2 ? 'dash' : 'idle')
    }
    playClip(this.bossRig, bossClip)

    for (let i = 0; i < 12; i += 1) {
      const entry = this.monkeyRigs[i]
      if (!entry) continue
      const base = slotAt(3 + i)
      const visible = (transforms[base + 4] as number) > 0.5
      const mx = transforms[base] as number
      const mz = transforms[base + 2] as number
      if (entry.root) {
        entry.root.position.set(mx, transforms[base + 1] as number, mz)
        entry.root.rotation.set(0, transforms[base + 3] as number, 0)
        entry.root.visible = visible
      }
      if (visible) this.setBlobInstance(blobCount++, mx, mz, 0.8)
      const stateId = Math.round(transforms[base + 5] as number)
      const prevMonkeyState = this.prevMonkeyState[i] as number
      if (visible && stateId === 4 && prevMonkeyState !== 4 && this.meleePuffCd <= 0) {
        this.spawnBurst(0, 4, mx, (transforms[base + 1] as number) + 0.35, mz, 0.3, 1.0, 0.4, 1.0, 0.35, 0.65)
        this.meleePuffCd = 0.2
      }
      this.prevMonkeyState[i] = stateId
      const clip = MONKEY_CLIPS[stateId] || 'idle'
      playClip(entry.rig, clip)
    }
    this.blobInstances.count = blobCount
    this.blobInstances.instanceMatrix.needsUpdate = true

    for (const counts of this.pickupCounts) counts.fill(0)
    for (let i = 0; i < 32; i += 1) {
      const base = i * 4
      const kindActive = Math.round(pickups[base + 3] as number)
      const expected = expectedPickupKind(i)
      const visible = kindActive !== 0 && kindActive === expected
      const prevPickupKindValue = this.prevPickupKind[i] as number
      if (visible) {
        this.prevPickupX[i] = pickups[base] as number
        this.prevPickupY[i] = pickups[base + 1] as number
        this.prevPickupZ[i] = pickups[base + 2] as number
      } else if (prevPickupKindValue !== 0) {
        const sparkX = this.prevPickupX[i] as number
        const sparkY = this.prevPickupY[i] as number
        const sparkZ = this.prevPickupZ[i] as number
        const sparkDx = sparkX - px
        const sparkDy = sparkY - py
        const sparkDz = sparkZ - pz
        if (sparkDx * sparkDx + sparkDy * sparkDy + sparkDz * sparkDz <= 9) {
          this.spawnBurst(2, 10, sparkX, sparkY + 0.15, sparkZ, 0.5, 1.7, 1.4, 2.8, 0.45, 0.85)
        }
      }
      this.prevPickupKind[i] = visible ? kindActive : 0
      if (!visible) continue
      const region = Math.max(0, Math.min(PICKUP_BATCH_REGION_COUNT - 1, Math.floor((pickups[base] as number) / PICKUP_BATCH_REGION_SIZE)))
      const batches = this.pickupBatchesByRegion[expected]?.[region]
      const kindCounts = this.pickupCounts[expected]
      const instanceIndex = kindCounts?.[region]
      if (!batches || !kindCounts || instanceIndex === undefined || batches.length === 0) continue
      this.pickupTransform.position.set(pickups[base] as number, pickups[base + 1] as number, pickups[base + 2] as number)
      if (expected === 1) {
        this.pickupTransform.rotation.set(0, nowMs * 0.002 + i, 0)
        this.pickupTransform.position.y = (pickups[base + 1] as number) + Math.sin(nowMs * 0.003 + i) * 0.05
      } else {
        this.pickupTransform.rotation.set(0, 0, 0)
      }
      this.pickupTransform.updateMatrix()
      for (const batch of batches) {
        this.pickupMatrix.multiplyMatrices(this.pickupTransform.matrix, batch.localMatrix)
        batch.mesh.setMatrixAt(instanceIndex, this.pickupMatrix)
      }
      kindCounts[region] = instanceIndex + 1
    }
    for (const batch of this.pickupBatches) {
      const count = this.pickupCounts[batch.kind]?.[batch.region] ?? 0
      batch.mesh.count = count
      batch.mesh.visible = count > 0
      if (count > 0) {
        batch.mesh.instanceMatrix.needsUpdate = true
        batch.mesh.computeBoundingSphere()
      }
    }

    const dropBase = slotAt(15)
    const dropActive = (transforms[dropBase + 4] as number) > 0.5
    if (this.coinDropGroup) {
      this.coinDropGroup.position.set(
        transforms[dropBase] as number,
        transforms[dropBase + 1] as number,
        transforms[dropBase + 2] as number,
      )
      this.coinDropGroup.rotation.set(0, nowMs * 0.001, 0)
      this.coinDropGroup.visible = dropActive
    }

    const gateBase = slotAt(16)
    if (this.gateMesh) {
      const gx = transforms[gateBase] as number
      const gy = transforms[gateBase + 1] as number
      const gz = transforms[gateBase + 2] as number
      this.gateMesh.position.set(gx, gy + 1.5, gz)
      this.gateMesh.rotation.set(0, transforms[gateBase + 3] as number, 0)
      this.gateMesh.visible = true
    }
    if (this.gateMaterial) {
      const sealed = (transforms[gateBase + 7] as number) > 0.5
      this.gateMaterial.opacity = sealed ? 0.65 : 0.35
    }

    for (let i = 0; i < 3; i += 1) {
      const mesh = this.ringMeshes[i]
      if (!mesh) continue
      const base = slotAt(17 + i)
      const active = (transforms[base + 7] as number) > 0.5
      const ringOuterNow = transforms[base + 4] as number
      const ringProgressNow = transforms[base + 6] as number
      const prevRingWasActive = this.prevRingActive[i] === 1
      const prevRingProgressValue = this.prevRingProgress[i] as number
      if (active && prevRingWasActive && prevRingProgressValue > 0.9 && ringProgressNow < prevRingProgressValue) {
        this.spawnRingDust(transforms[base] as number, transforms[base + 1] as number, transforms[base + 2] as number, ringOuterNow)
      } else if (!active && prevRingWasActive && prevRingProgressValue > 0.5) {
        this.spawnRingDust(this.prevRingX[i] as number, this.prevRingY[i] as number, this.prevRingZ[i] as number, this.prevRingOuter[i] as number)
      }
      if (active) {
        this.prevRingProgress[i] = ringProgressNow
        this.prevRingX[i] = transforms[base] as number
        this.prevRingY[i] = transforms[base + 1] as number
        this.prevRingZ[i] = transforms[base + 2] as number
        this.prevRingOuter[i] = ringOuterNow
      } else {
        this.prevRingProgress[i] = 0
      }
      this.prevRingActive[i] = active ? 1 : 0
      mesh.visible = active
      if (!active) continue
      const outer = transforms[base + 4] as number
      const progress = transforms[base + 6] as number
      const pulse = 1 + Math.sin(nowMs * 0.01 + progress * 6) * 0.04
      const scaleValue = Math.max(outer * pulse, 0.01)
      mesh.position.set(transforms[base] as number, (transforms[base + 1] as number) + 0.03, transforms[base + 2] as number)
      mesh.scale.set(scaleValue, 1, scaleValue)
      if (mesh.material) {
        mesh.material.opacity = Math.min(0.35 + 0.45 * Math.max(0, Math.min(1, progress)) + Math.sin(nowMs * 0.012) * 0.08, 1)
      }
    }

    const laneBase = slotAt(20)
    const laneActive = (transforms[laneBase + 7] as number) > 0.5
    if (this.laneMesh) {
      this.laneMesh.visible = laneActive
      if (laneActive) {
        const laneWidth = Math.max(transforms[laneBase + 3] as number, 0.01)
        const extent = Math.max(transforms[laneBase + 4] as number, 0.01)
        const progress = transforms[laneBase + 6] as number
        const kindPlus1 = Math.round(transforms[laneBase + 5] as number)
        const kindIdx = Math.max(0, Math.min(LANE_COLORS.length - 1, kindPlus1 - 1))
        this.laneMesh.position.set(
          transforms[laneBase] as number,
          (transforms[laneBase + 1] as number) + 0.04,
          transforms[laneBase + 2] as number,
        )
        this.laneMesh.scale.set(laneWidth, 1, extent)
        if (this.laneMaterial) {
          this.laneMaterial.color.setHex(LANE_COLORS[kindIdx] as number)
          const clamped = Math.max(0, Math.min(1, progress))
          this.laneMaterial.opacity = 0.35 + 0.3 * clamped
        }
      }
    }

    this.projectileCounts.fill(0)
    for (let i = 0; i < 12; i += 1) {
      const base = slotAt(21 + i)
      const active = (transforms[base + 7] as number) > 0.5 || (transforms[base + 4] as number) > 0.5
      const kind = Math.round(transforms[base + 5] as number)
      const wasProjectileActive = this.prevProjActive[i] === 1
      if (!active && wasProjectileActive && this.prevProjKinds[i] === 1 && this.prevProjMoved[i] === 1) {
        this.spawnBurst(0, 8, this.prevProjX[i] as number, this.prevProjY[i] as number, this.prevProjZ[i] as number, 0.4, 1.4, 0.5, 1.4, 0.45, 0.85)
      }
      if (active) {
        const curProjX = transforms[base] as number
        const curProjY = transforms[base + 1] as number
        const curProjZ = transforms[base + 2] as number
        if (
          wasProjectileActive &&
          (Math.abs(curProjX - (this.prevProjX[i] as number)) > 0.001 ||
            Math.abs(curProjY - (this.prevProjY[i] as number)) > 0.001 ||
            Math.abs(curProjZ - (this.prevProjZ[i] as number)) > 0.001)
        ) {
          this.prevProjMoved[i] = 1
        }
        this.prevProjKinds[i] = kind
        this.prevProjX[i] = curProjX
        this.prevProjY[i] = curProjY
        this.prevProjZ[i] = curProjZ
      } else {
        this.prevProjMoved[i] = 0
      }
      this.prevProjActive[i] = active ? 1 : 0
      if (!active) continue
      const batches = this.projectileBatchesByKind[kind]
      const instanceIndex = this.projectileCounts[kind]
      if (!batches || instanceIndex === undefined || batches.length === 0) continue
      this.projectileTransform.position.set(transforms[base] as number, transforms[base + 1] as number, transforms[base + 2] as number)
      this.projectileTransform.rotation.set(nowMs * 0.004 + i, nowMs * 0.005 + i, 0)
      this.projectileTransform.updateMatrix()
      for (const batch of batches) {
        this.projectileMatrix.multiplyMatrices(this.projectileTransform.matrix, batch.localMatrix)
        batch.mesh.setMatrixAt(instanceIndex, this.projectileMatrix)
      }
      this.projectileCounts[kind] = instanceIndex + 1
    }
    for (const batch of this.projectileBatches) {
      const count = this.projectileCounts[batch.kind] ?? 0
      batch.mesh.count = count
      batch.mesh.visible = count > 0
      if (count > 0) batch.mesh.instanceMatrix.needsUpdate = true
    }

    if ((playerAnim === 1 || skating) && playerAnim !== 2) {
      this.footstepTimer += dt
      if (this.footstepTimer >= 0.28) {
        this.footstepTimer -= 0.28
        const backX = Math.sin(playerYaw)
        const backZ = Math.cos(playerYaw)
        for (let k = 0; k < 2; k += 1) {
          const backSpeed = this.randRange(0.3, 0.85)
          this.spawnParticle(
            0,
            px + this.randRange(-0.14, 0.14),
            py + 0.06,
            pz + this.randRange(-0.14, 0.14),
            backX * backSpeed + this.randRange(-0.18, 0.18),
            this.randRange(0.25, 0.65),
            backZ * backSpeed + this.randRange(-0.18, 0.18),
            this.randRange(0.4, 0.7),
          )
        }
      }
    } else {
      this.footstepTimer = 0
    }

    if (dropActive) {
      this.coinBeaconTimer += dt
      if (this.coinBeaconTimer >= 0.4) {
        this.coinBeaconTimer = 0
        this.spawnParticle(
          2,
          transforms[dropBase] as number,
          (transforms[dropBase + 1] as number) + 0.35,
          transforms[dropBase + 2] as number,
          this.randRange(-0.2, 0.2),
          this.randRange(0.8, 1.4),
          this.randRange(-0.2, 0.2),
          this.randRange(0.6, 1.0),
        )
      }
    } else {
      this.coinBeaconTimer = 0
    }

    if (toolId === 2 && dt > 0 && this.prevToolCdRatio >= 0 && Number.isFinite(toolCdRatio) && toolCdRatio < this.prevToolCdRatio - 0.001) {
      const particleCamBase = slotAt(1)
      const aimX = (transforms[particleCamBase + 3] as number) - (transforms[particleCamBase] as number)
      const aimY = (transforms[particleCamBase + 4] as number) - (transforms[particleCamBase + 1] as number)
      const aimZ = (transforms[particleCamBase + 5] as number) - (transforms[particleCamBase + 2] as number)
      const aimLenSq = aimX * aimX + aimY * aimY + aimZ * aimZ
      if (aimLenSq > 0.000001 && Number.isFinite(aimLenSq)) {
        const invLen = 1 / Math.sqrt(aimLenSq)
        const dirX = aimX * invLen
        const dirY = aimY * invLen
        const dirZ = aimZ * invLen
        for (let k = 0; k < 3; k += 1) {
          this.spawnParticle(
            1,
            px,
            py + 1.3,
            pz,
            (dirX + this.randRange(-0.12, 0.12)) * 9,
            (dirY + this.randRange(-0.12, 0.12)) * 9,
            (dirZ + this.randRange(-0.12, 0.12)) * 9,
            this.randRange(0.45, 0.75),
          )
        }
      }
    }
    if (Number.isFinite(toolCdRatio)) this.prevToolCdRatio = toolCdRatio
    if (this.meleePuffCd > 0) this.meleePuffCd = Math.max(0, this.meleePuffCd - dt)
    try {
      this.particlePoolA?.update(dt)
    } catch {
      /* ignore */
    }
    try {
      this.particlePoolB?.update(dt)
    } catch {
      /* ignore */
    }

    const camera: any = this.handle.camera
    const camBase = slotAt(1)
    if (camera) {
      const shake = transforms[camBase + 7] as number
      let cx = transforms[camBase] as number
      let cy = transforms[camBase + 1] as number
      let cz = transforms[camBase + 2] as number
      if (Number.isFinite(shake) && shake > 0.001) {
        const amp = shake * 0.12
        cx += Math.sin(nowMs * 0.11) * amp
        cy += Math.sin(nowMs * 0.13 + 1.7) * amp
        cz += Math.cos(nowMs * 0.09) * amp * 0.7
      }
      try {
        camera.position.set(cx, cy, cz)
      } catch {
        /* ignore */
      }
      try {
        camera.lookAt(transforms[camBase + 3] as number, transforms[camBase + 4] as number, transforms[camBase + 5] as number)
      } catch {
        /* ignore */
      }
      const fov = transforms[camBase + 6] as number
      if (Number.isFinite(fov) && fov >= 10 && fov <= 120 && Math.abs((camera.fov as number) - fov) > 0.01) {
        try {
          camera.fov = fov
          camera.updateProjectionMatrix()
        } catch {
          /* ignore */
        }
      }
    }

    this.updateFoliageLod(dt)

    const sun: any = this.handle.sun
    if (sun && Number.isFinite(px) && Number.isFinite(pz)) {
      snapShadowTarget(px, pz, this.shadowTarget)
      const snappedX = this.shadowTarget[0] as number
      const snappedZ = this.shadowTarget[1] as number
      try {
        if (sun.target) sun.target.position.set(snappedX, 0, snappedZ)
        sun.position.set(snappedX + 30, 45, snappedZ + 20)
        if (sun.target && typeof sun.target.updateMatrixWorld === 'function') sun.target.updateMatrixWorld()
      } catch {
        /* ignore */
      }
    }

    try {
      if (this.playerRig.mixer) this.playerRig.mixer.update(dt)
    } catch {
      /* ignore */
    }
    try {
      if (this.bossRig.mixer) this.bossRig.mixer.update(dt)
    } catch {
      /* ignore */
    }
    for (const monkey of this.monkeyRigs) {
      try {
        if (monkey.rig.mixer) monkey.rig.mixer.update(dt)
      } catch {
        /* ignore */
      }
    }
  }

  setWorldVisible(visible: boolean): void {
    if (this.worldRoot) this.worldRoot.visible = visible
    if (this.worldShadowRoot) this.worldShadowRoot.visible = visible
  }

  dispose(): void {
    if (this.disposed) return
    this.disposed = true
    const scene: any = this.handle?.scene
    if (scene?.userData?.pdWarmupVfx?.prepare) delete scene.userData.pdWarmupVfx
    if (scene?.userData?.pdNodeMaterialsReady) delete scene.userData.pdNodeMaterialsReady
    for (const root of this.roots) {
      try {
        if (root && root.parent && typeof root.parent.remove === 'function') root.parent.remove(root)
        else if (scene && typeof scene.remove === 'function') scene.remove(root)
      } catch {
        /* ignore */
      }
    }
    this.roots.length = 0
    this.worldRoot = null
    this.worldShadowRoot = null
    try {
      if (this.playerRig.mixer) this.playerRig.mixer.stopAllAction?.()
    } catch {
      /* ignore */
    }
    try {
      if (this.bossRig.mixer) this.bossRig.mixer.stopAllAction?.()
    } catch {
      /* ignore */
    }
    for (const monkey of this.monkeyRigs) {
      try {
        monkey.rig.mixer?.stopAllAction?.()
      } catch {
        /* ignore */
      }
    }
    this.monkeyRigs.length = 0
    this.pickupBatches.length = 0
    for (const regions of this.pickupBatchesByRegion) {
      for (const batches of regions) batches.length = 0
    }
    this.projectileBatches.length = 0
    for (const batches of this.projectileBatchesByKind) batches.length = 0
    this.ringMeshes.length = 0
    try {
      this.particlePoolA?.dispose()
    } catch {
      /* ignore */
    }
    try {
      this.particlePoolB?.dispose()
    } catch {
      /* ignore */
    }
    this.particlePoolA = null
    this.particlePoolB = null
    try {
      this.softParticleTex?.dispose?.()
    } catch {
      /* ignore */
    }
    this.softParticleTex = null
    for (const nodeMaterial of this.nodeMaterials) {
      try {
        nodeMaterial?.dispose?.()
      } catch {
        /* ignore */
      }
    }
    this.nodeMaterials.length = 0
    for (const geo of this.proceduralGeometries) {
      try {
        geo?.dispose?.()
      } catch {
        /* ignore */
      }
    }
    for (const mat of this.proceduralMaterials) {
      try {
        mat?.dispose?.()
      } catch {
        /* ignore */
      }
    }
    this.proceduralGeometries.length = 0
    this.proceduralMaterials.length = 0
    this.lastMs = null
  }
}
