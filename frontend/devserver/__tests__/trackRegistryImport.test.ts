// End-to-end tests for the devserver's registry WRITES (registryWriter.ts): register-on-import and
// attach-analysis-progress now run scripts/product/track_registry_cli.py (the only registry writer), so these tests
// drive the real path TypeScript -> Python -> file against a temp registry - never the real data/track_registry.json,
// never any network. The import/analysis rules themselves are also unit-tested in Python
// (tests/test_track_registry_cli.py). Run via:
//
//   npx tsc devserver/__tests__/trackRegistryImport.test.ts --outDir <tmpdir> --module commonjs --target es2020 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   PHA_REPO_ROOT=<repo> node <tmpdir>/devserver/__tests__/trackRegistryImport.test.js
// (PHA_REPO_ROOT defaults to the parent of the current directory, i.e. running from frontend/ just works.)
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, writeFileSync, readFileSync, unlinkSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { tmpdir } from 'node:os'
import { readRegistry } from '../trackRegistryStore'
import {
  registerImportedTrack,
  attachAnalysisRun,
  ImportRegistrationConflictError,
  type ImportFacts,
  type RegistryWriterOptions,
} from '../registryWriter'

const REPO_ROOT = process.env.PHA_REPO_ROOT ?? resolve(process.cwd(), '..')

let passed = 0
const tests: Array<[string, () => Promise<void>]> = []
function test(name: string, fn: () => Promise<void>) {
  tests.push([name, fn])
}

async function withTempRegistry(fn: (opts: RegistryWriterOptions, dir: string, audio: string) => Promise<void>) {
  const dir = mkdtempSync(join(tmpdir(), 'track-registry-import-test-'))
  const audio = join(dir, 'Ivo Franza - Villa La Angostura.wav')
  writeFileSync(audio, 'audio')
  try {
    await fn({ repoRoot: REPO_ROOT, registryPath: join(dir, 'track_registry.json') }, dir, audio)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
}

function facts(audio: string, overrides: Partial<ImportFacts> = {}): ImportFacts {
  return {
    sourcePlatform: 'bandcamp',
    ingestMethod: 'bandcamp_import',
    sourceUrl: 'https://barmelodia.bandcamp.com/track/villa-la-angostura-3',
    currentAudioPath: audio,
    title: 'Villa La Angostura',
    artist: 'Ivo Franza',
    ...overrides,
  }
}

const count = (opts: RegistryWriterOptions) => Object.keys(readRegistry(opts.registryPath!).tracks).length

// 1-3. successful import creates one entry, keeps the sourceUrl, gets a UUID4 id
test('an import creates exactly one entry with a UUID4 id and the real sourceUrl', () =>
  withTempRegistry(async (opts, _dir, audio) => {
    const { entry, created } = await registerImportedTrack(facts(audio), opts)
    assert.equal(created, true)
    assert.match(entry.registry_track_id, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
    assert.equal(entry.source.source_url, facts(audio).sourceUrl)
    assert.equal(entry.path.status, 'OK')
    assert.equal(entry.rekordbox.imported_status, 'NOT_IMPORTED')
    assert.equal(count(opts), 1)
  }))

// 4. a repeat import does not duplicate - also when the path is spelled with other slashes/case
test('a repeat import of the same source/file reuses the entry, whatever the slashes or case', () =>
  withTempRegistry(async (opts, _dir, audio) => {
    const first = await registerImportedTrack(facts(audio), opts)
    const again = await registerImportedTrack(facts(audio.replace(/\\/g, '/').toUpperCase()), opts)
    assert.equal(again.created, false)
    assert.equal(again.entry.registry_track_id, first.entry.registry_track_id)
    assert.equal(count(opts), 1)
  }))

// the one identity rule: a file already registered (any source) is never registered twice
test('importing a file already registered under another sourceUrl reuses that entry, never a duplicate', () =>
  withTempRegistry(async (opts, _dir, audio) => {
    const first = await registerImportedTrack(facts(audio), opts)
    const other = await registerImportedTrack(facts(audio.replace(/\\/g, '/'), { sourceUrl: 'https://x.bandcamp.com/album/y' }), opts)
    assert.equal(other.created, false)
    assert.equal(other.entry.registry_track_id, first.entry.registry_track_id)
    assert.equal(count(opts), 1)
  }))

// 10. conflicting sourceUrl/path state fails clearly and writes nothing
test('same sourceUrl, another file that still exists -> ImportRegistrationConflictError, nothing written', () =>
  withTempRegistry(async (opts, dir, audio) => {
    await registerImportedTrack(facts(audio), opts)
    const otherFile = join(dir, 'other.wav')
    writeFileSync(otherFile, 'x')
    const before = readFileSync(opts.registryPath!)
    await assert.rejects(registerImportedTrack(facts(otherFile), opts), ImportRegistrationConflictError)
    assert.deepEqual(readFileSync(opts.registryPath!), before)
  }))

test('same sourceUrl whose old file is gone -> the entry is repointed, same id', () =>
  withTempRegistry(async (opts, dir, audio) => {
    const first = await registerImportedTrack(facts(audio), opts)
    unlinkSync(audio)
    const moved = join(dir, 'moved.wav')
    writeFileSync(moved, 'audio')
    const again = await registerImportedTrack(facts(moved), opts)
    assert.equal(again.created, false)
    assert.equal(again.entry.registry_track_id, first.entry.registry_track_id)
    assert.equal(again.entry.path.current_audio_path, moved)
  }))

// 5-8. analysis progress attaches to the SAME entry; failure keeps it; retry reuses it
test('analysis RUNNING -> READY attaches analysisTrackId/artifactDir to the entry created at import', () =>
  withTempRegistry(async (opts, _dir, audio) => {
    const { entry } = await registerImportedTrack(facts(audio), opts)
    const running = await attachAnalysisRun(audio, { status: 'RUNNING' }, opts)
    assert.equal(running!.registry_track_id, entry.registry_track_id)
    assert.equal(running!.analysis.status, 'RUNNING')
    const ready = await attachAnalysisRun(audio.replace(/\\/g, '/'), {
      status: 'READY', trackId: '754bff2c192b1136', artifactDir: 'data/new_library_analysis/754bff2c192b1136', analyzedAt: '2026-09-18T03:00:00+00:00',
    }, opts)
    assert.equal(ready!.registry_track_id, entry.registry_track_id)
    assert.equal(ready!.analysis.track_id, '754bff2c192b1136')
    assert.equal(ready!.analysis.artifact_dir, 'data/new_library_analysis/754bff2c192b1136')
    assert.equal(count(opts), 1)
  }))

test('a FAILED analysis keeps the entry, and a retry reuses it (RUNNING, then READY)', () =>
  withTempRegistry(async (opts, _dir, audio) => {
    const { entry } = await registerImportedTrack(facts(audio), opts)
    await attachAnalysisRun(audio, { status: 'FAILED' }, opts)
    assert.equal(readRegistry(opts.registryPath!).tracks[entry.registry_track_id]!.analysis.status, 'FAILED')
    await attachAnalysisRun(audio, { status: 'RUNNING' }, opts)
    const ready = await attachAnalysisRun(audio, { status: 'READY', trackId: 'abc' }, opts)
    assert.equal(ready!.registry_track_id, entry.registry_track_id)
    assert.equal(count(opts), 1)
  }))

test('attachAnalysisRun for an unregistered file creates nothing and returns null', () =>
  withTempRegistry(async (opts, _dir, audio) => {
    await registerImportedTrack(facts(audio), opts)
    const before = readFileSync(opts.registryPath!)
    assert.equal(await attachAnalysisRun('C:/not/registered.wav', { status: 'RUNNING' }, opts), null)
    assert.deepEqual(readFileSync(opts.registryPath!), before)
  }))

// 12. every write leaves a loadable, valid file (Python validates it on the next load)
test('writes always leave the file in a loadable, valid state', () =>
  withTempRegistry(async (opts, _dir, audio) => {
    await registerImportedTrack(facts(audio), opts)
    await attachAnalysisRun(audio, { status: 'RUNNING' }, opts)
    const parsed = JSON.parse(readFileSync(opts.registryPath!, 'utf-8')) as Record<string, unknown>
    assert.equal(parsed.schemaVersion, 1)
    assert.equal(typeof parsed.tracks, 'object')
  }))

;(async () => {
  for (const [name, fn] of tests) {
    await fn()
    passed += 1
    console.log(`ok - ${name}`)
  }
  console.log(`\n${passed} passed, 0 failed`)
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
