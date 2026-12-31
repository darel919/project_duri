import type { SpatialWorldSnapshot } from './spatial-world'

export type CandidateLedgerLoadState = 'loading' | 'ready' | 'failed'
export type CandidateVerificationState = 'pending' | 'blocked' | 'runtime-ready'

export interface CandidateVerificationStatus {
  readonly state: CandidateVerificationState
  readonly label: string
  readonly message: string
  readonly details: readonly string[]
}

export interface CandidateVerificationInput {
  readonly candidateError: string | null
  readonly siteHash: string
  readonly ledgerState: CandidateLedgerLoadState
  readonly ledgerError: string | null
  readonly runtime: SpatialWorldSnapshot
}

function pending(message: string): CandidateVerificationStatus {
  return {
    state: 'pending',
    label: 'Verification pending',
    message,
    details: [],
  }
}

function blocked(message: string, details: readonly string[]): CandidateVerificationStatus {
  return {
    state: 'blocked',
    label: 'Verification blocked',
    message,
    details,
  }
}

export function resolveCandidateVerificationStatus(
  input: CandidateVerificationInput,
): CandidateVerificationStatus {
  if (input.candidateError !== null) {
    return blocked('Candidate runtime did not load.', [input.candidateError || 'Unknown candidate load error.'])
  }
  if (input.ledgerState === 'failed') {
    return blocked('Candidate feature ledger did not load.', [input.ledgerError || 'Unknown ledger error.'])
  }
  if (input.runtime.manifestState === 'failed' || input.runtime.manifestError !== null) {
    return blocked('Candidate chunk manifest did not load.', [input.runtime.manifestError || 'Unknown manifest error.'])
  }

  const chunkErrors = new Map(input.runtime.chunkErrors.map((failure) => [failure.id, failure.message]))
  const failedChunkIds = [...new Set([
    ...input.runtime.failedChunkIds,
    ...input.runtime.chunkErrors.map((failure) => failure.id),
  ])]
  if (failedChunkIds.length > 0) {
    return blocked(
      'One or more candidate chunks did not load.',
      failedChunkIds.map((id) => `Chunk ${id}: ${chunkErrors.get(id) ?? 'load failed after retries.'}`),
    )
  }

  if (!input.siteHash || input.runtime.manifestState === 'loading') {
    return pending('Loading the candidate site bundle and chunk manifest.')
  }
  if (!input.runtime.hasActivePosition) {
    return pending('Waiting for the candidate player position.')
  }
  if (!input.runtime.activeOwnerId) {
    return blocked('No candidate chunk or Block 1 base covers the player position.', [])
  }
  if (
    input.runtime.activeChunkId &&
    !input.runtime.residentChunkIds.includes(input.runtime.activeChunkId)
  ) {
    return pending(`Loading active candidate chunk ${input.runtime.activeChunkId}.`)
  }
  if (input.ledgerState === 'loading') {
    return pending('Loading the candidate feature ledger.')
  }

  return {
    state: 'runtime-ready',
    label: 'Runtime checks clear',
    message: 'Candidate assets and active coverage are available; site acceptance remains pending.',
    details: [],
  }
}
