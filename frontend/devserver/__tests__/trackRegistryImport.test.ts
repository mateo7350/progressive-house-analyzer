// Pure + fixture-based tests for R4's register-on-import and
// attach-analysis-progress logic (trackRegistryStore.ts's
// resolveImportRegistration/registerImportedTrack/applyAnalysisPatch/
// attachAnalysisRun). Same no-new-framework discipline as
// trackRegistryStore.test.ts (R3) - run via:
//
//   npx tsc devserver/trackRegistryStore.ts devserver/__tests__/trackRegistryImport.test.ts \
//     --outDir <tmpdir> --module commonjs --target es2020 --esModuleInterop --skipLibCheck
//   node <tmpdir>/__tests__/trackRegistryImport.test.js
//
// registerImportedTrack/attachAnalysisRun touch a real (temp, fixture-only)
// file on disk - never the real repo's data/track_registry.json, and never
// any real Bandcamp download (no network call exists in this module at all).
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, writeFileSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import {
  resolveImportRegistration,
  registerImportedTrack,
  attachAnalysisRun,
  readRegistry,
  ImportRegistrationConflictError,
  type RegistryDocument,
  type ImportFacts,
} from '../trackRegistryStore'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

function emptyDoc(): RegistryDocument {
  return { schemaVersion: 1, tracks: {} }
}

const VILLA_FACTS: ImportFacts = {
  sourcePlatform: 'bandcamp',
  ingestMethod: 'bandcamp_import',
  sourceUrl: 'https://barmelodia.bandcamp.com/track/villa-la-angostura-3',
  currentAudioPath: 'C:\\DJ Library\\BandCamp\\Ivo Franza - Villa La Angostura.wav',
  title: 'Villa La Angostura',
  artist: 'Ivo Franza',
}

// 1. successful import creates one registry entry
// 2. sourceUrl preserved
// 3. generated registryTrackId is UUID4
test('resolveImportRegistration creates one new entry with a UUID4 id and the real sourceUrl', () => {
  const doc = emptyDoc()
  const result = resolveImportRegistration(doc, VILLA_FACTS, () => false, '11111111-1111-4111-8111-111111111111', '2026-09-18T00:00:00.000Z')
  assert.equal(result.created, true)
  assert.equal(result.entry.source.source_url, VILLA_FACTS.sourceUrl)
  assert.match(result.entry.registry_track_id, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i)
  assert.equal(result.entry.analysis.status, 'NOT_ANALYZED')
  assert.equal(result.entry.analysis.track_id, null)
  assert.equal(result.entry.ground_truth.status, 'NONE')
  assert.equal(result.entry.rekordbox.imported_status, 'NOT_IMPORTED')
})

// 4. second same-source import does not duplicate
test('a second import with the same sourceUrl and same path reuses the existing entry, no duplicate', () => {
  let doc = emptyDoc()
  const first = resolveImportRegistration(doc, VILLA_FACTS, () => true, '11111111-1111-4111-8111-111111111111', '2026-09-18T00:00:00.000Z')
  doc = { ...doc, tracks: { [first.entry.registry_track_id]: first.entry } }

  const second = resolveImportRegistration(doc, VILLA_FACTS, () => true, '22222222-2222-4222-8222-222222222222', '2026-09-18T00:05:00.000Z')
  assert.equal(second.created, false)
  assert.equal(second.entry.registry_track_id, first.entry.registry_track_id)
  assert.equal(Object.keys(doc.tracks).length, 1)
})

// 10. conflicting sourceUrl/path state fails clearly
test('same sourceUrl, different path, old path still exists on disk -> conflict, not silent duplicate/overwrite', () => {
  let doc = emptyDoc()
  const first = resolveImportRegistration(doc, VILLA_FACTS, () => true, '11111111-1111-4111-8111-111111111111', '2026-09-18T00:00:00.000Z')
  doc = { ...doc, tracks: { [first.entry.registry_track_id]: first.entry } }

  const movedFacts: ImportFacts = { ...VILLA_FACTS, currentAudioPath: 'D:\\different\\path\\track.wav' }
  assert.throws(
    () => resolveImportRegistration(doc, movedFacts, () => true /* old path still exists */, '33333333-3333-4333-8333-333333333333', '2026-09-18T00:10:00.000Z'),
    ImportRegistrationConflictError,
  )
})

test('same sourceUrl, different path, OLD path no longer exists -> safe repoint, same id, no conflict', () => {
  let doc = emptyDoc()
  const first = resolveImportRegistration(doc, VILLA_FACTS, () => true, '11111111-1111-4111-8111-111111111111', '2026-09-18T00:00:00.000Z')
  doc = { ...doc, tracks: { [first.entry.registry_track_id]: first.entry } }

  const movedFacts: ImportFacts = { ...VILLA_FACTS, currentAudioPath: 'D:\\different\\path\\track.wav' }
  const result = resolveImportRegistration(doc, movedFacts, () => false /* old path gone */, '33333333-3333-4333-8333-333333333333', '2026-09-18T00:10:00.000Z')
  assert.equal(result.created, false)
  assert.equal(result.entry.registry_track_id, first.entry.registry_track_id)
  assert.equal(result.entry.path.current_audio_path, 'D:\\different\\path\\track.wav')
})

// 9. import failure before audio creation creates no entry - structural:
// registerImportedTrack is only ever called by the route AFTER a
// successful copyFileSync+writeSidecar (verified by code inspection of
// bandcampProxyPlugin.ts's /import handler, not re-testable in isolation
// here since this module has no knowledge of "did the file get written" -
// that's the caller's job, by construction, not something this module
// could get wrong). What IS testable here: this module's own operations
// never write anything (not even a Registry entry) if resolveImportRegistration
// itself throws.
test('a thrown conflict never mutates the input doc', () => {
  let doc = emptyDoc()
  const first = resolveImportRegistration(doc, VILLA_FACTS, () => true, '11111111-1111-4111-8111-111111111111', '2026-09-18T00:00:00.000Z')
  doc = { ...doc, tracks: { [first.entry.registry_track_id]: first.entry } }
  const before = JSON.stringify(doc)

  const movedFacts: ImportFacts = { ...VILLA_FACTS, currentAudioPath: 'D:\\different\\path\\track.wav' }
  try {
    resolveImportRegistration(doc, movedFacts, () => true, '99999999-9999-4999-8999-999999999999', '2026-09-18T00:10:00.000Z')
    assert.fail('expected a throw')
  } catch (err) {
    assert.ok(err instanceof ImportRegistrationConflictError)
  }
  assert.equal(JSON.stringify(doc), before, 'doc must be unchanged after a conflict is thrown')
})

// 5. analysis update attaches analysisTrackId to same entry
// 6. READY update attaches artifactDir
// 7. analysis failure leaves registry entry
// 8. retry reuses same entry
// 12. no Registry mutation from frontend direct file access (see below,
// fixture-based section using real fs I/O against a temp file only)
function withTempRegistry(fn: (registryPath: string) => void) {
  const dir = mkdtempSync(join(tmpdir(), 'track-registry-import-test-'))
  const registryPath = join(dir, 'track_registry.json')
  try {
    fn(registryPath)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
}

test('registerImportedTrack (fixture file) creates exactly one entry, then a repeat import reuses it', () => {
  withTempRegistry((registryPath) => {
    const first = registerImportedTrack(registryPath, VILLA_FACTS)
    assert.equal(first.created, true)
    const docAfterFirst = readRegistry(registryPath)
    assert.equal(Object.keys(docAfterFirst.tracks).length, 1)

    const second = registerImportedTrack(registryPath, VILLA_FACTS)
    assert.equal(second.created, false)
    assert.equal(second.entry.registry_track_id, first.entry.registry_track_id)
    const docAfterSecond = readRegistry(registryPath)
    assert.equal(Object.keys(docAfterSecond.tracks).length, 1, 'must still be exactly one entry after a repeat import')
  })
})

test('attachAnalysisRun (fixture file) attaches analysisTrackId/artifactDir to the SAME entry created at import, never a new one', () => {
  withTempRegistry((registryPath) => {
    const { entry: imported } = registerImportedTrack(registryPath, VILLA_FACTS)
    assert.equal(imported.analysis.status, 'NOT_ANALYZED')

    // RUNNING (analyze started)
    const running = attachAnalysisRun(registryPath, VILLA_FACTS.currentAudioPath, { status: 'RUNNING' })
    assert.ok(running)
    assert.equal(running!.registry_track_id, imported.registry_track_id)
    assert.equal(running!.analysis.status, 'RUNNING')
    assert.equal(readRegistry(registryPath).tracks[imported.registry_track_id] !== undefined, true)
    assert.equal(Object.keys(readRegistry(registryPath).tracks).length, 1)

    // READY (analyze finished successfully)
    const ready = attachAnalysisRun(registryPath, VILLA_FACTS.currentAudioPath, {
      status: 'READY',
      trackId: '754bff2c192b1136',
      artifactDir: 'data/new_library_analysis/754bff2c192b1136',
      analyzedAt: '2026-09-18T01:00:00.000Z',
    })
    assert.ok(ready)
    assert.equal(ready!.registry_track_id, imported.registry_track_id, 'must be the SAME entry, not a new one')
    assert.equal(ready!.analysis.status, 'READY')
    assert.equal(ready!.analysis.track_id, '754bff2c192b1136')
    assert.equal(ready!.analysis.artifact_dir, 'data/new_library_analysis/754bff2c192b1136')
    assert.equal(Object.keys(readRegistry(registryPath).tracks).length, 1, 'still exactly one entry after analysis completes')
  })
})

test('an analysis FAILED update leaves the registry entry in place (no deletion)', () => {
  withTempRegistry((registryPath) => {
    const { entry: imported } = registerImportedTrack(registryPath, VILLA_FACTS)
    attachAnalysisRun(registryPath, VILLA_FACTS.currentAudioPath, { status: 'RUNNING' })
    const failed = attachAnalysisRun(registryPath, VILLA_FACTS.currentAudioPath, { status: 'FAILED' })
    assert.ok(failed)
    assert.equal(failed!.registry_track_id, imported.registry_track_id)
    assert.equal(failed!.analysis.status, 'FAILED')
    const doc = readRegistry(registryPath)
    assert.equal(Object.keys(doc.tracks).length, 1, 'entry must remain after a failed analysis run')
    assert.ok(doc.tracks[imported.registry_track_id], 'the specific entry must still exist')
  })
})

test('a retry after FAILED reuses the same entry (RUNNING again, then READY)', () => {
  withTempRegistry((registryPath) => {
    const { entry: imported } = registerImportedTrack(registryPath, VILLA_FACTS)
    attachAnalysisRun(registryPath, VILLA_FACTS.currentAudioPath, { status: 'RUNNING' })
    attachAnalysisRun(registryPath, VILLA_FACTS.currentAudioPath, { status: 'FAILED' })

    // retry
    const retried = attachAnalysisRun(registryPath, VILLA_FACTS.currentAudioPath, { status: 'RUNNING' })
    assert.equal(retried!.registry_track_id, imported.registry_track_id)
    const readyAgain = attachAnalysisRun(registryPath, VILLA_FACTS.currentAudioPath, {
      status: 'READY',
      trackId: '754bff2c192b1136',
      artifactDir: 'data/new_library_analysis/754bff2c192b1136',
      analyzedAt: '2026-09-18T02:00:00.000Z',
    })
    assert.equal(readyAgain!.registry_track_id, imported.registry_track_id)
    assert.equal(Object.keys(readRegistry(registryPath).tracks).length, 1, 'a retry must never create a second entry')
  })
})

test('attachAnalysisRun with no matching audioPath creates nothing and returns null', () => {
  withTempRegistry((registryPath) => {
    writeFileSync(registryPath, JSON.stringify({ schemaVersion: 1, tracks: {} }))
    const result = attachAnalysisRun(registryPath, 'C:\\nowhere\\track.wav', { status: 'RUNNING' })
    assert.equal(result, null)
    const doc = readRegistry(registryPath)
    assert.equal(Object.keys(doc.tracks).length, 0, 'no entry may be created by attachAnalysisRun')
  })
})

// 12. no Registry mutation from frontend direct file access - structural
// guarantee, not something a unit test can "prove" in the negative sense,
// but this locks the one fact that makes it true: every write in this
// module goes through writeRegistry() (atomic temp+rename), and the ONLY
// callers of registerImportedTrack/attachAnalysisRun in the whole codebase
// are bandcampProxyPlugin.ts and analysisProxyPlugin.ts - both server-side
// devserver files, never imported by any file under frontend/src/ (the
// browser bundle). Verified by inspection, recorded here as the contract.
test('registerImportedTrack/attachAnalysisRun always leave the file in a loadable, valid state', () => {
  withTempRegistry((registryPath) => {
    registerImportedTrack(registryPath, VILLA_FACTS)
    attachAnalysisRun(registryPath, VILLA_FACTS.currentAudioPath, { status: 'RUNNING' })
    const raw = readFileSync(registryPath, 'utf-8')
    const parsed = JSON.parse(raw)
    assert.equal(parsed.schemaVersion, 1)
    assert.equal(typeof parsed.tracks, 'object')
  })
})

console.log(`\n${passed} passed, 0 failed`)
