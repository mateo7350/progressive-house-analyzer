// Pure-logic tests for trackRegistryStore.ts. No test framework is added
// this turn (R3 scope explicitly says "no montar un framework nuevo") -
// this repo has no JS/TS test runner at all yet. Run manually with only
// tools already present (typescript, node's built-in assert):
//
//   npx tsc devserver/trackRegistryStore.ts devserver/__tests__/trackRegistryStore.test.ts \
//     --outDir <tmpdir> --module commonjs --target es2020 --esModuleInterop --skipLibCheck
//   node <tmpdir>/__tests__/trackRegistryStore.test.js
//
// Every function under test here is pure (no fs, no HTTP) by design (see
// trackRegistryStore.ts's own header comment), so this needs nothing more
// than plain node + assert. If this repo ever adopts vitest/jest, this
// file's bodies can move into `it(...)` blocks unchanged.
import assert from 'node:assert/strict'
import {
  listTrackSummaries,
  getTrack,
  findByAudioPath,
  resolvePrepareInfo,
  type RegistryDocument,
  type RegistryEntry,
} from '../trackRegistryStore'

function makeEntry(overrides: Partial<RegistryEntry> = {}): RegistryEntry {
  const base: RegistryEntry = {
    registry_track_id: 'f149d12b-6094-48bc-aa8c-a0a851ce99d4',
    entry_schema_version: 1,
    source: {
      source_platform: 'bandcamp',
      ingest_method: 'bandcamp_import',
      source_url: 'https://barmelodia.bandcamp.com/track/villa-la-angostura-3',
      original_audio_path: 'C:\\DJ Library\\BandCamp\\Ivo Franza - Villa La Angostura.wav',
    },
    content: { audio_signature: null },
    path: {
      current_audio_path: 'C:\\DJ Library\\BandCamp\\Ivo Franza - Villa La Angostura.wav',
      status: 'OK',
      last_verified_at: null,
      file_signature: null,
    },
    metadata: { title: 'Villa La Angostura', artist: 'Ivo Franza', duration_seconds: null, bpm: 123.0, key: null },
    analysis: {
      status: 'READY',
      track_id: '754bff2c192b1136',
      pipeline_version: null,
      artifact_dir: 'data/new_library_analysis/754bff2c192b1136',
      analyzed_at: '2026-09-17T00:40:57.605403+00:00',
    },
    ground_truth: {
      status: 'PRESENT',
      path: 'data/new_library_analysis/754bff2c192b1136/section_ground_truth.json',
      boundary_count: 5,
      last_verified_at: '2026-09-18T00:37:19.088640+00:00',
    },
    rekordbox: {
      imported_status: 'NOT_IMPORTED',
      content_id: null,
      folder_path_at_verification: null,
      anlz_available: null,
      waveform_usable: null,
      last_verified_at: null,
    },
    timestamps: { registered_at: '2026-09-18T00:37:19.068603+00:00', updated_at: '2026-09-18T00:37:19.110993+00:00' },
    notes: null,
  }
  return { ...base, ...overrides }
}

function makeDoc(entries: RegistryEntry[]): RegistryDocument {
  const tracks: Record<string, RegistryEntry> = {}
  for (const e of entries) tracks[e.registry_track_id] = e
  return { schemaVersion: 1, tracks }
}

let passed = 0

function test(name: string, fn: () => void) {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

// 1. Registry list exposes Villa by registryTrackId.
test('listTrackSummaries exposes Villa by registryTrackId with minimal fields', () => {
  const villa = makeEntry()
  const doc = makeDoc([villa])
  const summaries = listTrackSummaries(doc)
  assert.equal(summaries.length, 1)
  assert.equal(summaries[0]!.registryTrackId, 'f149d12b-6094-48bc-aa8c-a0a851ce99d4')
  assert.equal(summaries[0]!.artist, 'Ivo Franza')
  assert.equal(summaries[0]!.title, 'Villa La Angostura')
  assert.equal(summaries[0]!.analysisStatus, 'READY')
  assert.equal(summaries[0]!.groundTruthStatus, 'PRESENT')
  assert.equal(summaries[0]!.rekordboxStatus, null) // no discover_classification at all - never confused with 'imported'
  assert.equal(summaries[0]!.rating, null)
  assert.equal(summaries[0]!.color, null)
})

// 2026-10-07 (Discover "Fase 1" point 4): rekordboxStatus is read straight from discover_classification.
test('listTrackSummaries exposes rekordboxStatus when discover_classification is present', () => {
  const villa = makeEntry({
    discover_classification: { rating: 4, color: 'green', playlist_name: 'PHA PRUEBA', rekordbox_status: 'imported' },
  })
  const summaries = listTrackSummaries(makeDoc([villa]))
  assert.equal(summaries[0]!.rekordboxStatus, 'imported')
})

// 2026-10-07 (Library "sin analizar todavía" fix): rating/color ride along with rekordboxStatus, for a Library
// row that has no review.entries match (no StatusPill/cues source) to show them instead.
test('listTrackSummaries exposes rating and color alongside rekordboxStatus', () => {
  const villa = makeEntry({
    discover_classification: { rating: 4, color: 'green', playlist_name: 'PHA PRUEBA', rekordbox_status: 'imported' },
  })
  const summaries = listTrackSummaries(makeDoc([villa]))
  assert.equal(summaries[0]!.rating, 4)
  assert.equal(summaries[0]!.color, 'green')
})

// 2026-10-14 (Secret Love/Joggen bug): isForgotten is derived from the caller-supplied forgotten-keys set, matched
// against EITHER decision_key form (Rekordbox ContentID, else pha_<analysis track_id>) - whichever the track
// actually has.
test('listTrackSummaries marks isForgotten true when the pha_<track_id> key is forgotten', () => {
  const villa = makeEntry() // analysis.track_id = '754bff2c192b1136', rekordbox.content_id = null
  const summaries = listTrackSummaries(makeDoc([villa]), new Set(['pha_754bff2c192b1136']))
  assert.equal(summaries[0]!.isForgotten, true)
})

test('listTrackSummaries marks isForgotten true when the real ContentID key is forgotten', () => {
  const villa = makeEntry({ rekordbox: { imported_status: 'IMPORTED', content_id: '998877', folder_path_at_verification: null, anlz_available: true, waveform_usable: true, last_verified_at: null } })
  const summaries = listTrackSummaries(makeDoc([villa]), new Set(['998877']))
  assert.equal(summaries[0]!.isForgotten, true)
})

test('listTrackSummaries defaults isForgotten to false with no forgotten-keys set at all', () => {
  const villa = makeEntry()
  const summaries = listTrackSummaries(makeDoc([villa]))
  assert.equal(summaries[0]!.isForgotten, false)
})

// 2 & 3. Prepare lookup by registryTrackId resolves correct analysisTrackId,
// and the artifact path is built from analysisTrackId, not registryTrackId.
test('resolvePrepareInfo resolves analysisTrackId and artifactDir from analysis.track_id, not registryTrackId', () => {
  const villa = makeEntry()
  const info = resolvePrepareInfo(villa)
  assert.equal(info.ready, true)
  if (info.ready) {
    assert.equal(info.analysisTrackId, '754bff2c192b1136')
    assert.equal(info.artifactDir, 'data/new_library_analysis/754bff2c192b1136')
    assert.notEqual(info.analysisTrackId, villa.registry_track_id)
    assert.ok(!info.artifactDir!.includes(villa.registry_track_id), 'artifactDir must never contain the registryTrackId')
  }
})

// 4. existing GT loads (represented here as ground_truth fields surviving
// resolvePrepareInfo unchanged - the frontend loads the actual boundaries
// from section_ground_truth.json itself, this only checks the pointer/status).
test('resolvePrepareInfo surfaces existing ground truth status/path/count', () => {
  const info = resolvePrepareInfo(makeEntry())
  assert.equal(info.ready, true)
  if (info.ready) {
    assert.equal(info.groundTruth.status, 'PRESENT')
    assert.equal(info.groundTruth.boundaryCount, 5)
    assert.equal(info.groundTruth.path, 'data/new_library_analysis/754bff2c192b1136/section_ground_truth.json')
  }
})

// 6 and 9 (ground-truth refresh: new boundary count, stale NONE corrected when the file exists) moved with the
// logic to Python: tests/test_track_registry_cli.py test_ground_truth_sync_counts_boundaries_read_only.

// 7. missing Registry track -> clear not-found signal (getTrack returns
// null; the plugin turns this into an HTTP 404 - see
// trackRegistryProxyPlugin.ts).
test('getTrack returns null for an unknown registryTrackId', () => {
  const doc = makeDoc([makeEntry()])
  assert.equal(getTrack(doc, 'does-not-exist'), null)
})

// 8. Registry track without analysisTrackId -> clear not-ready response.
test('resolvePrepareInfo reports not-ready when analysis.track_id is null', () => {
  const registeredNotAnalyzed = makeEntry({
    analysis: { status: 'NOT_ANALYZED', track_id: null, pipeline_version: null, artifact_dir: null, analyzed_at: null },
  })
  const info = resolvePrepareInfo(registeredNotAnalyzed)
  assert.equal(info.ready, false)
  if (!info.ready) assert.equal(info.reason, 'not_analyzed')
})

// 10. No accidental registryTrackId written into analysis artifacts: the
// artifactDir/analysisTrackId this module resolves must always trace back
// to analysis.track_id, and section_ground_truth.json's own trackId field
// is set by the frontend from `analysisTrackId` (verified in
// SectionGroundTruthEditor.tsx's handleSave, not here) - this test locks
// the contract this module is responsible for: never substitute
// registry_track_id anywhere an analysisTrackId belongs.
test('findByAudioPath resolves the same entry a path-based lookup expects, keyed by path not registryTrackId', () => {
  const villa = makeEntry()
  const doc = makeDoc([villa])
  const found = findByAudioPath(doc, 'C:\\DJ Library\\BandCamp\\Ivo Franza - Villa La Angostura.wav')
  assert.ok(found)
  assert.equal(found!.registry_track_id, villa.registry_track_id)
  assert.equal(found!.analysis.track_id, '754bff2c192b1136')
  assert.notEqual(found!.analysis.track_id, found!.registry_track_id)
})

// The one identity rule (normalizeAudioPath, mirrored from src/track_registry/schema.py): the same file is found
// whatever its slashes or letter case - the lookup the "Edit Sections" path resolution relies on.
test('findByAudioPath ignores slash direction and letter case', () => {
  const villa = makeEntry()
  const doc = makeDoc([villa])
  for (const spelling of ['C:/DJ Library/BandCamp/Ivo Franza - Villa La Angostura.wav', 'c:\\dj library/bandcamp\\IVO FRANZA - VILLA LA ANGOSTURA.WAV']) {
    assert.equal(findByAudioPath(doc, spelling)?.registry_track_id, villa.registry_track_id, spelling)
  }
  assert.equal(findByAudioPath(doc, 'C:/DJ Library/BandCamp/Other.wav'), null)
})

console.log(`\n${passed} passed, 0 failed`)
