export type SiteGeometryView = 'legacy' | 'current' | 'candidate' | 'difference'

interface OriginalMaterials {
  readonly original: unknown
  readonly tinted: unknown
}

const materialCache = new WeakMap<object, OriginalMaterials>()

function tintMaterial(material: any, color: number, depthOffset: number): any {
  if (!material || typeof material.clone !== 'function') return material
  const tinted = material.clone()
  applyMaterialTint(tinted, color, depthOffset)
  return tinted
}

function applyMaterialTint(material: any, color: number, depthOffset: number): void {
  try {
    material.color?.setHex?.(color)
    material.transparent = true
    material.opacity = 0.58
    material.depthWrite = false
    material.polygonOffset = true
    material.polygonOffsetFactor = depthOffset
    material.polygonOffsetUnits = depthOffset
    material.needsUpdate = true
  } catch {
    return
  }
}

function sourceColor(node: any, colors: Readonly<Record<string, number>> | undefined): number | null {
  if (!colors) return null
  let current = node
  while (current) {
    const color = colors[current.name]
    if (color !== undefined) return color
    current = current.parent
  }
  return null
}

export function setComparisonTint(
  root: any,
  color: number | null,
  depthOffset = 0,
  sourceColors?: Readonly<Record<string, number>>,
): void {
  if (!root || typeof root.traverse !== 'function') return
  root.traverse((node: any) => {
    if (!node?.isMesh || !node.material) return
    let cached = materialCache.get(node)
    if (!cached && color === null) return
    if (!cached) {
      const original = node.material
      const tinted = Array.isArray(original)
        ? original.map((material: any) => tintMaterial(material, color ?? 0xffffff, depthOffset))
        : tintMaterial(original, color ?? 0xffffff, depthOffset)
      cached = { original, tinted }
      materialCache.set(node, cached)
    }
    const resolvedColor = color === null ? null : sourceColor(node, sourceColors) ?? color
    if (resolvedColor === null) {
      node.material = cached.original
      return
    }
    if (Array.isArray(cached.tinted)) {
      for (const material of cached.tinted) {
        if (material && material !== cached.original) applyMaterialTint(material, resolvedColor, depthOffset)
      }
    } else if (cached.tinted && cached.tinted !== cached.original) {
      applyMaterialTint(cached.tinted, resolvedColor, depthOffset)
    }
    node.material = cached.tinted
  })
}
