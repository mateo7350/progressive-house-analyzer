// End-to-end product circuit validation (fixture-based, Node side):
// IMPORT -> REGISTRY -> ANALYZE -> PREPARE resolution -> GROUND TRUTH
// refresh -> TRAINER ELIGIBILITY, chaining the REAL functions
// bandcampProxyPlugin.ts/analysisProxyPlugin.ts/trackRegistryProxyPlugin.ts
// actually call (writes go through registryWriter.ts -> the Python
// track_registry_cli.py), against one temp registry file. Never touches the
// real data/track_registry.json. Rekordbox facts are set directly via
// update-style calls here (the Node side has no Rekordbox reader of its
// own - R5's real sync is Python-only, validated separately) rather than
// simulated, since this file's job is the Registry/Prepare/Trainer wiring,
// not re-proving R5.
//
// Run (same no-framework method as every other devserver test file):
//   npx tsc devserver/__tests__/productEndToEnd.test.ts --outDir <tmpdir> --module commonjs --target es2020 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   PHA_REPO_ROOT=<repo> node <tmpdir>/devserver/__tests__/productEndToEnd.test.js  (defaults to ../ from cwd)
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, writeFileSync, mkdirSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { tmpdir } from 'node:os'
import { readRegistry, getTrack, resolvePrepareInfo, getTrainerEligibleTracks } from '../trackRegistryStore'
import { registerImportedTrack, attachAnalysisRun, syncGroundTruth, type ImportFacts, type RegistryWriterOptions } from '../registryWriter'

let passed = 0
async function test(name: string, fn: () => Promise<void>) {
  await fn()
  passed += 1
  console.log(`ok - ${name}`)
}

const dir = mkdtempSync(join(tmpdir(), 'product-e2e-'))
const registryPath = join(dir, 'track_registry.json')
const writer: RegistryWriterOptions = {
  repoRoot: process.env.PHA_REPO_ROOT ?? resolve(process.cwd(), '..'),
  registryPath,
  newLibraryDir: join(dir, 'new_library_analysis'),
}

const circuit = test('full circuit: import -> registry -> analyze -> prepare -> ground truth -> eligibility', async () => {
  // 1. IMPORT -> REGISTRY (same function bandcampProxyPlugin.ts calls after writeSidecar())
  const facts: ImportFacts = {
    sourcePlatform: 'bandcamp',
    ingestMethod: 'bandcamp_import',
    sourceUrl: 'https://fixture-label.bandcamp.com/track/fixture-track-node',
    currentAudioPath: join(dir, 'Fixture Artist - Fixture Track.wav'),
    title: 'Fixture Track',
    artist: 'Fixture Artist',
  }
  const { entry: imported, created } = await registerImportedTrack(facts, writer)
  assert.equal(created, true)
  assert.match(imported.registry_track_id, /^[0-9a-f-]{36}$/i)
  const rid = imported.registry_track_id

  // Retry: same sourceUrl, same path -> idempotent, no duplicate.
  const { entry: retried, created: createdAgain } = await registerImportedTrack(facts, writer)
  assert.equal(createdAgain, false)
  assert.equal(retried.registry_track_id, rid)
  assert.equal(Object.keys(readRegistry(registryPath).tracks).length, 1)

  // 2. ANALYZE: NOT_ANALYZED -> RUNNING -> READY, same entry (same
  // functions analysisProxyPlugin.ts's /run and /status routes call)
  assert.equal(imported.analysis.status, 'NOT_ANALYZED')

  const running = await attachAnalysisRun(facts.currentAudioPath, { status: 'RUNNING' }, writer)
  assert.ok(running)
  assert.equal(running!.registry_track_id, rid)
  assert.equal(running!.analysis.status, 'RUNNING')

  const analysisTrackId = 'fixture_hash_node_abc123'
  const ready = await attachAnalysisRun(facts.currentAudioPath, {
    status: 'READY',
    trackId: analysisTrackId,
    artifactDir: `data/new_library_analysis/${analysisTrackId}`,
    analyzedAt: '2026-09-18T03:10:00.000Z',
  }, writer)
  assert.ok(ready)
  assert.equal(ready!.registry_track_id, rid, 'registryTrackId must never change across analysis transitions')
  assert.equal(ready!.analysis.track_id, analysisTrackId)
  assert.equal(ready!.analysis.artifact_dir, `data/new_library_analysis/${analysisTrackId}`)

  // 3. PREPARE resolution (same function GET /api/tracks/:id/prepare calls)
  const doc = readRegistry(registryPath)
  const entryForPrepare = getTrack(doc, rid)
  assert.ok(entryForPrepare)
  const prepareInfo = resolvePrepareInfo(entryForPrepare!)
  assert.equal(prepareInfo.ready, true)
  if (prepareInfo.ready) {
    assert.equal(prepareInfo.analysisTrackId, analysisTrackId)
    assert.notEqual(prepareInfo.analysisTrackId, prepareInfo.registryTrackId)
    assert.equal(prepareInfo.artifactDir, `data/new_library_analysis/${analysisTrackId}`)
  }

  // 4. GROUND TRUTH: fixture GT file (never a real one), Registry refresh
  const gtDir = join(dir, 'new_library_analysis', analysisTrackId)
  mkdirSync(gtDir, { recursive: true })
  const gtPath = join(gtDir, 'section_ground_truth.json')
  const gtContent = {
    trackId: analysisTrackId,
    version: 1,
    gridSnapshot: { beatsPerStep: 16, positionCount: 30 },
    boundaries: [
      { id: 'b1', halfQuadratureIndex: 2 },
      { id: 'b2', halfQuadratureIndex: 10 },
    ],
    annotatedAt: '2026-09-18T03:12:00.000Z',
  }
  writeFileSync(gtPath, JSON.stringify(gtContent), 'utf-8')

  // The same call the ground-truth-sync route makes: the Python writer re-reads (never writes) the GT file and
  // stores its presence + boundary count - persisted, then read back from the registry file.
  const gtSync = await syncGroundTruth(rid, writer)
  assert.equal(gtSync.status, 'ok')
  const storedGt = getTrack(readRegistry(registryPath), rid)!.ground_truth
  assert.equal(storedGt.status, 'PRESENT')
  assert.equal(storedGt.boundary_count, 2)
  assert.equal(storedGt.path, `data/new_library_analysis/${analysisTrackId}/section_ground_truth.json`)
  assert.equal('boundaries' in storedGt, false)  // only the count is stored, never the boundaries themselves

  // 5. TRAINER ELIGIBILITY: derived, never persisted - not eligible yet
  // (no Rekordbox facts set).
  const docBeforeRekordbox = readRegistry(registryPath)
  assert.equal(getTrainerEligibleTracks(docBeforeRekordbox).length, 0)

  // Simulate the R5 Rekordbox sync outcome landing on this same entry
  // (Node has no Rekordbox reader itself - this is the Registry-side
  // effect a real R5 sync run would have, validated for real on the
  // Python side separately).
  const entryForRekordbox = getTrack(docBeforeRekordbox, rid)!
  entryForRekordbox.rekordbox = {
    imported_status: 'IMPORTED',
    content_id: 'fixture-content-id-node-1',
    folder_path_at_verification: facts.currentAudioPath,
    anlz_available: true,
    waveform_usable: true,
    last_verified_at: '2026-09-18T03:14:00.000Z',
  }
  docBeforeRekordbox.tracks[rid] = entryForRekordbox

  const eligible = getTrainerEligibleTracks(docBeforeRekordbox)
  assert.equal(eligible.length, 1)
  assert.equal(eligible[0]!.registryTrackId, rid)
  assert.equal(eligible[0]!.analysisTrackId, analysisTrackId)

  // Flip back to NOT_IMPORTED -> excluded again, live.
  entryForRekordbox.rekordbox.imported_status = 'NOT_IMPORTED'
  docBeforeRekordbox.tracks[rid] = entryForRekordbox
  assert.equal(getTrainerEligibleTracks(docBeforeRekordbox).length, 0)

  // Final: exactly one entry existed through the whole circuit.
  assert.equal(Object.keys(readRegistry(registryPath).tracks).length, 1)
})

circuit
  .then(() => console.log(`\n${passed} passed, 0 failed`))
  .catch((err) => {
    console.error(err)
    process.exitCode = 1
  })
  .finally(() => rmSync(dir, { recursive: true, force: true }))
