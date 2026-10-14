// Tests for libraryUnanalyzedLogic.ts (Library "sin analizar todavía" fix, 2026-10-07). Same manual runner
// convention as the other devserver tests (plain node + assert):
//
//   npx tsc devserver/__tests__/libraryUnanalyzedLogic.test.ts --ignoreConfig --outDir <tmpdir> --module commonjs \
//     --target es2022 --lib es2022 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/devserver/__tests__/libraryUnanalyzedLogic.test.js
import assert from 'node:assert/strict'
import { registryKey, unanalyzedImportsFrom, unanalyzedImportsWhileReady, resolveEligibleRegistryIds, unanalyzedLegend } from '../../src/library/libraryUnanalyzedLogic'

let passed = 0
async function test(name: string, fn: () => void | Promise<void>) {
  await fn()
  passed++
  console.log(`ok - ${name}`)
}

const normalizePath = (p: string) => p.replace(/\\/g, '/').toLowerCase()

async function main() {
  await test('registryKey never collides with a bare uuid and survives SAFE_KEY (no colon)', () => {
    const key = registryKey('0dd3ba26-0226-476b-959e-e76742c1a5bd')
    assert.equal(key, 'registry_0dd3ba26-0226-476b-959e-e76742c1a5bd')
    assert.doesNotMatch(key, /:/)
    assert.match(key, /^[A-Za-z0-9_.-]{1,80}$/) // track_libraries.py's SAFE_KEY, mirrored here
  })

  await test('unanalyzedImportsFrom keeps imported/sent_pending_analysis tracks with no review.entries path match', () => {
    const summaries = [
      { registryTrackId: 'a', audioPath: 'C:/Lib/Secret Love.wav', rekordboxStatus: 'imported' },
      { registryTrackId: 'b', audioPath: 'C:/Lib/Joggen.wav', rekordboxStatus: 'sent_pending_analysis' },
    ]
    const analyzedPaths = new Set<string>() // nothing analyzed yet
    const out = unanalyzedImportsFrom(summaries, analyzedPaths, normalizePath)
    assert.deepEqual(out.map((t) => t.registryTrackId), ['a', 'b'])
  })

  await test('unanalyzedImportsFrom drops a track whose path IS already in review.entries', () => {
    const summaries = [{ registryTrackId: 'a', audioPath: 'C:/Lib/Analyzed.wav', rekordboxStatus: 'imported' }]
    const analyzedPaths = new Set([normalizePath('C:/Lib/Analyzed.wav')])
    assert.deepEqual(unanalyzedImportsFrom(summaries, analyzedPaths, normalizePath), [])
  })

  await test('unanalyzedImportsFrom includes an "analyzed" track with no review.entries row (Joggen\'s real case, 2026-10-07)', () => {
    const summaries = [{ registryTrackId: 'joggen-id', audioPath: 'C:/Lib/Joggen.wav', rekordboxStatus: 'analyzed' }]
    const out = unanalyzedImportsFrom(summaries, new Set(), normalizePath)
    assert.deepEqual(out.map((t) => t.registryTrackId), ['joggen-id'])
  })

  await test('unanalyzedImportsFrom drops an "analyzed" track whose path IS already in review.entries', () => {
    const summaries = [{ registryTrackId: 'a', audioPath: 'C:/Lib/Analyzed.wav', rekordboxStatus: 'analyzed' }]
    const analyzedPaths = new Set([normalizePath('C:/Lib/Analyzed.wav')])
    assert.deepEqual(unanalyzedImportsFrom(summaries, analyzedPaths, normalizePath), [])
  })

  await test('unanalyzedImportsFrom ignores a track with no discover_classification at all (rekordboxStatus null)', () => {
    const summaries = [{ registryTrackId: 'a', audioPath: 'C:/Lib/NeverImported.wav', rekordboxStatus: null }]
    assert.deepEqual(unanalyzedImportsFrom(summaries, new Set(), normalizePath), [])
  })

  // 2026-10-14 (real case: Secret Love/Joggen, "Olvidar" ran for both on 2026-10-12): an analyzed track with no
  // review.entries row is normally resurrected as "Falta análisis de PHA" (the test right above this one) -
  // UNLESS it was deliberately forgotten, in which case it must stay gone from Library too.
  await test('unanalyzedImportsFrom drops an "analyzed" track that was forgotten (Secret Love/Joggen, 2026-10-14)', () => {
    const summaries = [{ registryTrackId: 'joggen-id', audioPath: 'C:/Lib/Joggen.wav', rekordboxStatus: 'analyzed', isForgotten: true }]
    assert.deepEqual(unanalyzedImportsFrom(summaries, new Set(), normalizePath), [])
  })

  await test('unanalyzedImportsFrom keeps an "analyzed" track when isForgotten is explicitly false', () => {
    const summaries = [{ registryTrackId: 'joggen-id', audioPath: 'C:/Lib/Joggen.wav', rekordboxStatus: 'analyzed', isForgotten: false }]
    const out = unanalyzedImportsFrom(summaries, new Set(), normalizePath)
    assert.deepEqual(out.map((t) => t.registryTrackId), ['joggen-id'])
  })

  await test('resolveEligibleRegistryIds: real review.entries selection is unchanged (req. 2)', () => {
    const resolveReal = (key: string) => (key === 'real-key' ? 'registry-id-for-real' : null)
    const ids = resolveEligibleRegistryIds(['real-key'], resolveReal, [])
    assert.deepEqual(ids, ['registry-id-for-real'])
  })

  await test('resolveEligibleRegistryIds: a virtual "sin analizar todavía" row can be selected and sent', () => {
    const resolveReal = () => null // nothing matches a real review.entries row
    const unanalyzed = [{ registryTrackId: 'secret-love-id', audioPath: 'x', rekordboxStatus: 'imported' }]
    const ids = resolveEligibleRegistryIds([registryKey('secret-love-id')], resolveReal, unanalyzed)
    assert.deepEqual(ids, ['secret-love-id'])
  })

  await test('resolveEligibleRegistryIds: a virtual row already "sent_pending_analysis" is never re-sendable', () => {
    const resolveReal = () => null
    const unanalyzed = [{ registryTrackId: 'joggen-id', audioPath: 'x', rekordboxStatus: 'sent_pending_analysis' }]
    const ids = resolveEligibleRegistryIds([registryKey('joggen-id')], resolveReal, unanalyzed)
    assert.deepEqual(ids, [])
  })

  await test('resolveEligibleRegistryIds: an "analyzed" virtual row is never sendable - it is already in Rekordbox', () => {
    const resolveReal = () => null
    const unanalyzed = [{ registryTrackId: 'joggen-id', audioPath: 'x', rekordboxStatus: 'analyzed' }]
    const ids = resolveEligibleRegistryIds([registryKey('joggen-id')], resolveReal, unanalyzed)
    assert.deepEqual(ids, [])
  })

  await test('resolveEligibleRegistryIds: mixes real and virtual selections in the same batch', () => {
    const resolveReal = (key: string) => (key === 'real-key' ? 'real-id' : null)
    const unanalyzed = [{ registryTrackId: 'virtual-id', audioPath: 'x', rekordboxStatus: 'imported' }]
    const ids = resolveEligibleRegistryIds(['real-key', registryKey('virtual-id')], resolveReal, unanalyzed)
    assert.deepEqual(ids.sort(), ['real-id', 'virtual-id'])
  })

  await test('unanalyzedImportsWhileReady: real bug, confirmed on screen (2026-10-07) - returns [] while review is still loading, even with real classified tracks and an empty analyzedPaths that would otherwise make every one of them look unanalyzed', () => {
    const summaries = [
      { registryTrackId: 'a', audioPath: 'C:/Lib/One.wav', rekordboxStatus: 'imported' },
      { registryTrackId: 'b', audioPath: 'C:/Lib/Two.wav', rekordboxStatus: 'analyzed' },
    ]
    // analyzedPaths empty on purpose - this is exactly the state review.entries is in before review-list resolves;
    // without the reviewLoading gate, both of these would wrongly show up as virtual rows.
    assert.deepEqual(unanalyzedImportsWhileReady(summaries, new Set(), normalizePath, true), [])
  })

  await test('unanalyzedImportsWhileReady: once review is done loading, behaves exactly like unanalyzedImportsFrom', () => {
    const summaries = [
      { registryTrackId: 'a', audioPath: 'C:/Lib/One.wav', rekordboxStatus: 'imported' },
      { registryTrackId: 'b', audioPath: 'C:/Lib/Analyzed.wav', rekordboxStatus: 'analyzed' },
    ]
    const analyzedPaths = new Set([normalizePath('C:/Lib/Analyzed.wav')])
    const out = unanalyzedImportsWhileReady(summaries, analyzedPaths, normalizePath, false)
    assert.deepEqual(out.map((t) => t.registryTrackId), ['a']) // 'b' is excluded - its path IS in review.entries
  })

  await test('unanalyzedLegend: exact wording per rekordboxStatus (2026-10-07)', () => {
    assert.equal(unanalyzedLegend('imported'), 'No enviado a Rekordbox')
    assert.equal(unanalyzedLegend('sent_pending_analysis'), 'Esperando análisis de Rekordbox')
    assert.equal(unanalyzedLegend('analyzed'), 'Falta análisis de PHA')
  })

  await test('unanalyzedLegend: falls back to a generic label for an unexpected/null status', () => {
    assert.equal(unanalyzedLegend(null), 'Sin analizar')
    assert.equal(unanalyzedLegend('something_else'), 'Sin analizar')
  })

  console.log(`\n${passed} tests passed`)
}

void main()
