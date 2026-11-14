// Pure-logic tests for R6's getTrainerEligibleTracks (Track Registry ->
// Mix Trainer pool). Same no-new-framework discipline as R3/R4's test
// files - run via:
//
//   npx tsc devserver/trackRegistryStore.ts devserver/__tests__/trackRegistryTrainerEligible.test.ts \
//     --outDir <tmpdir> --module commonjs --target es2020 --esModuleInterop --skipLibCheck
//   node <tmpdir>/__tests__/trackRegistryTrainerEligible.test.js
import assert from 'node:assert/strict'
import { getTrainerEligibleTracks, type RegistryDocument, type RegistryEntry } from '../trackRegistryStore'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

function makeEntry(overrides: Partial<RegistryEntry> = {}, registryTrackId = '11111111-1111-4111-8111-111111111111'): RegistryEntry {
  const base: RegistryEntry = {
    registry_track_id: registryTrackId,
    entry_schema_version: 1,
    source: { source_platform: 'rekordbox_existing', ingest_method: 'rekordbox_scan', source_url: null, original_audio_path: null },
    content: { audio_signature: null },
    path: { current_audio_path: 'C:/x.wav', status: 'OK', last_verified_at: null, file_signature: null },
    metadata: { title: 'A Track', artist: 'Someone', duration_seconds: 300, bpm: 120, key: null },
    analysis: { status: 'READY', track_id: 'some_slug', pipeline_version: null, artifact_dir: null, analyzed_at: null },
    ground_truth: { status: 'NONE', path: null, boundary_count: null, last_verified_at: null },
    rekordbox: {
      imported_status: 'IMPORTED',
      content_id: '12345',
      folder_path_at_verification: null,
      anlz_available: true,
      waveform_usable: true,
      last_verified_at: null,
    },
    timestamps: { registered_at: '2026-09-18T00:00:00.000Z', updated_at: '2026-09-18T00:00:00.000Z' },
    notes: null,
  }
  return { ...base, ...overrides }
}

function docOf(...entries: RegistryEntry[]): RegistryDocument {
  const tracks: Record<string, RegistryEntry> = {}
  for (const e of entries) tracks[e.registry_track_id] = e
  return { schemaVersion: 1, tracks }
}

// 1. eligible track returned
test('a fully-eligible entry is returned with analysisTrackId, not registryTrackId, as its identity', () => {
  const entry = makeEntry()
  const result = getTrainerEligibleTracks(docOf(entry))
  assert.equal(result.length, 1)
  assert.equal(result[0]!.registryTrackId, entry.registry_track_id)
  assert.equal(result[0]!.analysisTrackId, 'some_slug')
})

// 2. NOT_IMPORTED excluded
test('NOT_IMPORTED is excluded', () => {
  const entry = makeEntry({ rekordbox: { ...makeEntry().rekordbox, imported_status: 'NOT_IMPORTED' } })
  assert.deepEqual(getTrainerEligibleTracks(docOf(entry)), [])
})

// 3. no ANLZ excluded
test('anlzAvailable=false is excluded', () => {
  const entry = makeEntry({ rekordbox: { ...makeEntry().rekordbox, anlz_available: false } })
  assert.deepEqual(getTrainerEligibleTracks(docOf(entry)), [])
})

test('waveformUsable=false is excluded even with anlzAvailable=true (R6 correction)', () => {
  const entry = makeEntry({ rekordbox: { ...makeEntry().rekordbox, waveform_usable: false } })
  assert.deepEqual(getTrainerEligibleTracks(docOf(entry)), [])
})

// 4. analysis not READY excluded
test('analysis.status != READY is excluded', () => {
  const entry = makeEntry({ analysis: { ...makeEntry().analysis, status: 'RUNNING' } })
  assert.deepEqual(getTrainerEligibleTracks(docOf(entry)), [])
})

// 5. registryTrackId resolves analysis alias
test('the returned analysisTrackId is never equal to registryTrackId', () => {
  const entry = makeEntry()
  const [result] = getTrainerEligibleTracks(docOf(entry))
  assert.notEqual(result!.analysisTrackId, result!.registryTrackId)
})

// 6. no hardcoded track-name dependency
test('an arbitrarily-named track (not running_in_circles/escape_velocity/Villa) is still returned when eligible', () => {
  const entry = makeEntry(
    { analysis: { ...makeEntry().analysis, track_id: 'some_future_track_slug_xyz' }, metadata: { ...makeEntry().metadata, title: 'Some Future Track', artist: 'Whoever' } },
    '99999999-9999-4999-8999-999999999999',
  )
  const result = getTrainerEligibleTracks(docOf(entry))
  assert.equal(result.length, 1)
  assert.equal(result[0]!.analysisTrackId, 'some_future_track_slug_xyz')
})

// 7. empty Registry eligibility returns empty list
test('an empty registry returns an empty list', () => {
  assert.deepEqual(getTrainerEligibleTracks({ schemaVersion: 1, tracks: {} }), [])
})

test('a track with no analysis.track_id is excluded even if otherwise eligible (nothing to resolve real loaders by)', () => {
  const entry = makeEntry({ analysis: { ...makeEntry().analysis, track_id: null } })
  assert.deepEqual(getTrainerEligibleTracks(docOf(entry)), [])
})

test('multiple eligible tracks are all returned, ineligible ones filtered out', () => {
  const eligible1 = makeEntry({}, '11111111-1111-4111-8111-111111111111')
  const eligible2 = makeEntry(
    { analysis: { ...makeEntry().analysis, track_id: 'other_slug' } },
    '22222222-2222-4222-8222-222222222222',
  )
  const notEligible = makeEntry(
    { rekordbox: { ...makeEntry().rekordbox, imported_status: 'NOT_IMPORTED' } },
    '33333333-3333-4333-8333-333333333333',
  )
  const result = getTrainerEligibleTracks(docOf(eligible1, eligible2, notEligible))
  assert.equal(result.length, 2)
  const ids = result.map((r) => r.registryTrackId).sort()
  assert.deepEqual(ids, ['11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222'])
})

console.log(`\n${passed} passed, 0 failed`)
