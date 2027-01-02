declare module 'three'
declare module 'three/webgpu'
declare module 'three/tsl'
declare module 'three/addons/utils/SkeletonUtils.js'
declare module 'three/addons/loaders/HDRLoader.js'
declare module 'three/addons/loaders/KTX2Loader.js'
declare module 'three/addons/libs/meshopt_decoder.module.js'

declare module 'three/addons/loaders/GLTFLoader.js' {
  export interface GLTFSceneNode {
    visible: boolean
    readonly geometry?: unknown
    readonly material?: unknown
    traverse(callback: (node: GLTFSceneNode) => void): void
  }

  export interface GLTFDocument {
    readonly scene?: GLTFSceneNode
    readonly scenes?: readonly GLTFSceneNode[]
  }

  export class GLTFLoader {
    parseAsync(data: ArrayBuffer, path: string): Promise<GLTFDocument>
  }
}
