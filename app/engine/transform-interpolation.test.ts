import { createTransformInterpolator, type TransformSource } from './transform-interpolation.ts'

function near(actual: number, expected: number, message: string): void {
  if (Math.abs(actual - expected) > 1e-4) {
    throw new Error(`${message}: expected ${expected}, received ${actual}`)
  }
}

function snapshot(playerX: number, playerYaw: number, cameraX: number): Float32Array {
  const values = new Float32Array(33 * 8)
  values[0] = playerX
  values[3] = playerYaw
  values[8] = cameraX
  return values
}

function interpolatesAcrossTheShortestTurn(): void {
  const source: TransformSource = {
    previousTransforms: snapshot(0, 3.1, 0),
    transforms: snapshot(0.2, -3.1, 0.4),
    renderAlpha: () => 0.5,
  }
  const output = createTransformInterpolator().sample(source)
  near(output[0] ?? Number.NaN, 0.1, 'player position is halfway between ticks')
  near(output[8] ?? Number.NaN, 0.2, 'camera position is halfway between ticks')
  near(Math.abs(output[3] ?? 0), Math.PI, 'player yaw blends through the ±π seam')
}

function snapsToTheLatestPoseAfterATeleport(): void {
  const source: TransformSource = {
    previousTransforms: snapshot(0, 0, 0),
    transforms: snapshot(60, 0, 60),
    renderAlpha: () => 0.25,
  }
  const output = createTransformInterpolator().sample(source)
  near(output[0] ?? Number.NaN, 60, 'respawned player is not swept across the map')
  near(output[8] ?? Number.NaN, 60, 'camera follows a respawn without sweeping')
}

interpolatesAcrossTheShortestTurn()
snapsToTheLatestPoseAfterATeleport()
