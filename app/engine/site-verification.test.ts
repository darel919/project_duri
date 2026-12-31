import { resolveCandidateVerificationStatus } from './site-verification.ts'
import type { CandidateVerificationInput } from './site-verification.ts'
import type { SpatialWorldSnapshot } from './spatial-world.ts'

function assert(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message)
}

function createRuntime(overrides: Partial<SpatialWorldSnapshot> = {}): SpatialWorldSnapshot {
  return {
    manifestState: 'ready',
    hasActivePosition: true,
    activeChunkId: 'cafe',
    activeOwnerId: 'cafe',
    loadingChunkId: null,
    residentChunkIds: ['cafe'],
    failedChunkIds: [],
    chunkErrors: [],
    manifestError: null,
    ...overrides,
  }
}

function createInput(overrides: Partial<CandidateVerificationInput> = {}): CandidateVerificationInput {
  return {
    candidateError: null,
    siteHash: 'a'.repeat(64),
    ledgerState: 'ready',
    ledgerError: null,
    runtime: createRuntime(),
    ...overrides,
  }
}

function verifyFailedBaseGlbBlocksVerification(): void {
  const status = resolveCandidateVerificationStatus(createInput({
    candidateError: 'Candidate base GLB load failed (/assets/site-candidate/block1.glb): 404',
  }))
  assert(status.state === 'blocked', 'failed candidate base GLB blocks site verification')
  assert(status.details[0]?.includes('Candidate base GLB load failed'), 'base GLB failure detail remains visible')
}

function verifyMissingChunkBlocksVerification(): void {
  const status = resolveCandidateVerificationStatus(createInput({
    runtime: createRuntime({
      activeOwnerId: 'block1',
      failedChunkIds: ['district-camp-02'],
      chunkErrors: [{ id: 'district-camp-02', message: 'Spatial chunk request failed: 404' }],
    }),
  }))
  assert(status.state === 'blocked', 'failed candidate chunk blocks site verification')
  assert(status.details.some((detail) => detail.includes('district-camp-02')), 'missing chunk id is reported')
}

function verifyUnresolvedPositionStaysPending(): void {
  const status = resolveCandidateVerificationStatus(createInput({
    runtime: createRuntime({ hasActivePosition: false, activeOwnerId: null }),
  }))
  assert(status.state === 'pending', 'verification waits until the player position is known')
}

function verifyUncoveredPositionBlocksVerification(): void {
  const status = resolveCandidateVerificationStatus(createInput({
    runtime: createRuntime({ activeOwnerId: null }),
  }))
  assert(status.state === 'blocked', 'uncovered active position blocks site verification')
}

function verifyActiveChunkLoadStaysPending(): void {
  const status = resolveCandidateVerificationStatus(createInput({
    runtime: createRuntime({ residentChunkIds: [], loadingChunkId: 'cafe' }),
  }))
  assert(status.state === 'pending', 'active candidate chunk remains pending until resident')
}

function verifyRuntimeReadinessDoesNotPassSiteAcceptance(): void {
  const status = resolveCandidateVerificationStatus(createInput())
  assert(status.state === 'runtime-ready', 'loaded candidate runtime is reported separately')
  assert(status.message.includes('site acceptance remains pending'), 'runtime readiness does not claim site acceptance')
}

verifyFailedBaseGlbBlocksVerification()
verifyMissingChunkBlocksVerification()
verifyUnresolvedPositionStaysPending()
verifyUncoveredPositionBlocksVerification()
verifyActiveChunkLoadStaysPending()
verifyRuntimeReadinessDoesNotPassSiteAcceptance()
console.log('site verification checks passed')
