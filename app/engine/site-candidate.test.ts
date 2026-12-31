import {
  loadCandidateBaseWorld,
  loadCandidateSiteLedger,
  readGltfRootSiteHash,
} from './site-candidate.ts'

function assert(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message)
}

async function verifyFailedBaseWorldLoad(): Promise<void> {
  const expectedHash = 'a'.repeat(64)
  let rejected = false
  try {
    await loadCandidateBaseWorld('/assets/site-candidate/block1.glb', expectedHash, async () => {
      throw new Error('404')
    })
  } catch (error) {
    rejected = error instanceof Error && error.message.includes('Candidate base GLB load failed')
  }
  assert(rejected, 'failed candidate base GLB load is surfaced as an error')
}

function verifyGlbRootSiteHash(): void {
  const expectedHash = 'a'.repeat(64)
  const document = { parser: { json: { extras: { site_hash: expectedHash } } } }
  assert(readGltfRootSiteHash(document) === expectedHash, 'GLB root extras expose site_hash')
}

async function verifyMismatchedBaseWorldHash(): Promise<void> {
  const expectedHash = 'a'.repeat(64)
  let rejected = false
  try {
    await loadCandidateBaseWorld(
      '/assets/site-candidate/block1.glb',
      expectedHash,
      async () => ({ parser: { json: { extras: { site_hash: 'b'.repeat(64) } } } }),
    )
  } catch (error) {
    rejected = error instanceof Error && error.message.includes('site_hash does not match')
  }
  assert(rejected, 'mismatched candidate base GLB site hash is rejected')
}

async function verifyLedgerReasonsAndEmptyLedger(): Promise<void> {
  const siteHash = 'a'.repeat(64)
  const originalFetch = globalThis.fetch
  try {
    globalThis.fetch = async () => new Response(JSON.stringify({
      site_hash: siteHash,
      features: [{ id: 'way-1', source_way: 1, state: 'visible' }],
    }))
    const ledger = await loadCandidateSiteLedger('/assets/site-candidate/ledger.json', siteHash)
    assert(
      ledger.entries[0]?.reason === 'Reason not provided by candidate bundle.',
      'ledger rows without a source reason remain explicitly marked',
    )

    globalThis.fetch = async () => new Response(JSON.stringify({ site_hash: siteHash, features: [] }))
    let rejected = false
    try {
      await loadCandidateSiteLedger('/assets/site-candidate/ledger.json', siteHash)
    } catch (error) {
      rejected = error instanceof Error && error.message.includes('no feature records')
    }
    assert(rejected, 'empty candidate ledger is rejected')
  } finally {
    globalThis.fetch = originalFetch
  }
}

async function run(): Promise<void> {
  verifyGlbRootSiteHash()
  await verifyFailedBaseWorldLoad()
  await verifyMismatchedBaseWorldHash()
  await verifyLedgerReasonsAndEmptyLedger()
  console.log('candidate site checks passed')
}

void run()
