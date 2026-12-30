import { createDefaultSave, parseSaveState } from './save.ts'

function assert(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message)
}

function equal(actual: unknown, expected: unknown, message: string): void {
  if (actual !== expected) throw new Error(`${message}: expected ${String(expected)}, received ${String(actual)}`)
}

function verifyLegacySaveCompatibility(): void {
  const parsed = parseSaveState({
    schemaVersion: 1,
    coinsBanked: 24,
    coinsTotalBanked: 311,
    upgradesMask: 67,
    bountiesCleared: 2,
    bossDefeated: false,
    graphicsMode: 'low',
    audioEnabled: false,
  })
  assert(parsed !== null, 'legacy schema v1 save is accepted')
  equal(parsed.coinsBanked, 24, 'legacy banked coins are preserved')
  equal(parsed.coinsTotalBanked, 311, 'legacy lifetime coins are preserved')
  equal(parsed.upgradesMask, 3, 'upgrade mask is restricted to the existing six bits')
  equal(parsed.routeCursor.segmentIndex, 0, 'legacy route starts at its default segment')
  equal(parsed.routeCursor.fraction, 0, 'legacy route starts at its default fraction')
  equal(parsed.graphicsMode, 'low', 'legacy graphics mode is preserved')
  equal(parsed.audioEnabled, false, 'legacy audio setting is preserved')
}

function verifyValidCursorAndCompletion(): void {
  const parsed = parseSaveState({
    schemaVersion: 1,
    routeCursor: { segmentIndex: 95, fraction: 170 },
  })
  assert(parsed !== null, 'save with a valid route cursor is accepted')
  equal(parsed.routeCursor.segmentIndex, 95, 'valid segment index is preserved')
  equal(parsed.routeCursor.fraction, 170, 'valid fraction is preserved')

  const complete = parseSaveState({
    schemaVersion: 1,
    routeCursor: { segmentIndex: 181, fraction: 0 },
  })
  assert(complete !== null, 'complete route cursor is accepted')
  equal(complete.routeCursor.segmentIndex, 181, 'complete segment index is preserved')
  equal(complete.routeCursor.fraction, 0, 'complete cursor has no fractional segment progress')
}

function verifyInvalidCursorResetsWithoutLosingSave(): void {
  const invalidCursors: unknown[] = [
    null,
    [],
    { segmentIndex: 1.5, fraction: 0 },
    { segmentIndex: -1, fraction: 0 },
    { segmentIndex: 182, fraction: 0 },
    { segmentIndex: 10, fraction: -1 },
    { segmentIndex: 10, fraction: 256 },
    { segmentIndex: 10, fraction: 1.5 },
    { segmentIndex: 181, fraction: 1 },
  ]

  for (const routeCursor of invalidCursors) {
    const parsed = parseSaveState({
      schemaVersion: 1,
      coinsBanked: 24,
      coinsTotalBanked: 311,
      upgradesMask: 3,
      bountiesCleared: 2,
      bossDefeated: true,
      graphicsMode: 'low',
      audioEnabled: false,
      routeCursor,
    })
    assert(parsed !== null, 'save with an invalid route cursor remains accepted')
    equal(parsed.routeCursor.segmentIndex, 0, 'invalid segment cursor resets to the start')
    equal(parsed.routeCursor.fraction, 0, 'invalid fractional cursor resets to the start')
    equal(parsed.coinsBanked, 24, 'invalid cursor does not discard banked coins')
    equal(parsed.coinsTotalBanked, 311, 'invalid cursor does not discard lifetime coins')
    equal(parsed.bountiesCleared, 2, 'invalid cursor does not discard bounty progress')
    equal(parsed.bossDefeated, true, 'invalid cursor does not discard boss progress')
    equal(parsed.graphicsMode, 'low', 'invalid cursor does not discard graphics setting')
    equal(parsed.audioEnabled, false, 'invalid cursor does not discard audio setting')
  }
}

function verifyDefaultAndResetCursor(): void {
  const first = createDefaultSave()
  const second = createDefaultSave()
  equal(first.routeCursor.segmentIndex, 0, 'default cursor starts at segment zero')
  equal(first.routeCursor.fraction, 0, 'default cursor starts at fraction zero')
  first.routeCursor.segmentIndex = 12
  equal(second.routeCursor.segmentIndex, 0, 'default cursor state is not shared between saves')

  const parsedDefault = parseSaveState({ schemaVersion: 1 })
  assert(parsedDefault !== null, 'minimal v1 save is normalized')
  equal(parsedDefault.routeCursor.segmentIndex, 0, 'save reset default starts at segment zero')
  equal(parsedDefault.routeCursor.fraction, 0, 'save reset default starts at fraction zero')
}

verifyLegacySaveCompatibility()
verifyValidCursorAndCompletion()
verifyInvalidCursorResetsWithoutLosingSave()
verifyDefaultAndResetCursor()
