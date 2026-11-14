// Import-linkage tests for Discover Recommendation Memory V1
// (docs/DISCOVER_RECOMMENDATION_MEMORY_V1.md §11): a successful Bandcamp
// import becomes a taste-memory candidate; a failed one never creates a
// Registry entry at all (so it's absent by construction, nothing extra to
// test there); one Registry entry per imported track gives one taste item
// (import idempotency itself is enforced and tested in Python:
// tests/test_track_registry_cli.py); a non-Bandcamp Registry entry is not a
// Discover taste signal. Pure, fixture-only Registry documents - no real
// file, no network. Run via:
//
//   npx tsc devserver/trackRegistryStore.ts devserver/__tests__/discoverTasteMemoryImport.test.ts \
//     --outDir <tmpdir> --module commonjs --target es2020 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/__tests__/discoverTasteMemoryImport.test.js
import assert from 'node:assert/strict'
import { listBandcampImportTasteEntries, type RegistryDocument, type RegistryEntry } from '../trackRegistryStore'
import type { ImportFacts } from '../registryWriter'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

function emptyDoc(): RegistryDocument {
  return { schemaVersion: 1, tracks: {} }
}

// Fixture: the entry shape track_registry_cli.py register-import writes for these facts.
function entryFor(facts: ImportFacts, registryTrackId: string): RegistryEntry {
  const now = '2026-09-18T00:00:00+00:00'
  return {
    registry_track_id: registryTrackId,
    entry_schema_version: 1,
    source: { source_platform: facts.sourcePlatform, ingest_method: facts.ingestMethod, source_url: facts.sourceUrl, original_audio_path: facts.currentAudioPath },
    content: { audio_signature: null },
    path: { current_audio_path: facts.currentAudioPath, status: 'OK', last_verified_at: now, file_signature: null },
    metadata: { title: facts.title, artist: facts.artist, duration_seconds: null, bpm: null, key: null },
    analysis: { status: 'NOT_ANALYZED', track_id: null, pipeline_version: null, artifact_dir: null, analyzed_at: null },
    ground_truth: { status: 'NONE', path: null, boundary_count: null, last_verified_at: null },
    rekordbox: { imported_status: 'NOT_IMPORTED', content_id: null, folder_path_at_verification: null, anlz_available: null, waveform_usable: null, last_verified_at: null },
    timestamps: { registered_at: now, updated_at: now },
    notes: null,
  }
}

function withEntry(doc: RegistryDocument, entry: RegistryEntry): RegistryDocument {
  return { ...doc, tracks: { ...doc.tracks, [entry.registry_track_id]: entry } }
}

const BANDCAMP_FACTS: ImportFacts = {
  sourcePlatform: 'bandcamp',
  ingestMethod: 'bandcamp_import',
  sourceUrl: 'https://barmelodia.bandcamp.com/track/villa-la-angostura-3',
  currentAudioPath: 'C:\\DJ Library\\BandCamp\\Ivo Franza - Villa La Angostura.wav',
  title: 'Villa La Angostura',
  artist: 'Ivo Franza',
}

const MANUAL_FACTS: ImportFacts = {
  sourcePlatform: 'manual',
  ingestMethod: 'manual_add',
  sourceUrl: 'file:///some/local/path.wav',
  currentAudioPath: 'C:\\DJ Library\\Manual\\Some Track.wav',
  title: 'Some Track',
  artist: 'Some Artist',
}

test('a successful Bandcamp import entry becomes a taste-memory item', () => {
  const entry = entryFor(BANDCAMP_FACTS, '11111111-1111-4111-8111-111111111111')
  const taste = listBandcampImportTasteEntries(withEntry(emptyDoc(), entry))
  assert.equal(taste.length, 1)
  assert.equal(taste[0]!.sourceUrl, BANDCAMP_FACTS.sourceUrl)
  assert.equal(taste[0]!.artist, 'Ivo Franza')
  assert.equal(taste[0]!.registryTrackId, entry.registry_track_id)
})

test('a failed import never creates a Registry entry, so it is absent from taste memory by construction', () => {
  // No registerImportedTrack call at all on failure (per R4's own design,
  // confirmed in bandcampProxyPlugin.ts - registerOne() only runs after
  // the audio file + sidecar are already written) - an empty doc models
  // "the import failed before any entry existed."
  const doc = emptyDoc()
  assert.equal(listBandcampImportTasteEntries(doc).length, 0)
})

test('a re-import reuses the same Registry entry, so taste memory still has one item for that sourceUrl', () => {
  // track_registry_cli.py register-import returns the existing entry (created=false) for a repeat import of the same
  // sourceUrl/file - tests/test_track_registry_cli.py - so the registry keeps exactly one entry for it.
  const entry = entryFor(BANDCAMP_FACTS, '11111111-1111-4111-8111-111111111111')
  const doc = withEntry(withEntry(emptyDoc(), entry), entry)
  const taste = listBandcampImportTasteEntries(doc)
  assert.equal(taste.length, 1, 'the same sourceUrl must only ever produce one taste-memory item')
})

test('a non-Bandcamp Registry entry (manual_add) is not treated as a Discover taste signal', () => {
  const doc = withEntry(emptyDoc(), entryFor(MANUAL_FACTS, '33333333-3333-4333-8333-333333333333'))
  assert.equal(listBandcampImportTasteEntries(doc).length, 0)
})

test('mixed Registry (Bandcamp + manual + rekordbox_scan) only surfaces the Bandcamp-imported entries', () => {
  const rekordboxFacts: ImportFacts = { ...MANUAL_FACTS, ingestMethod: 'rekordbox_scan', sourcePlatform: 'rekordbox_existing', sourceUrl: 'rekordbox://some-id' }
  let doc = withEntry(emptyDoc(), entryFor(BANDCAMP_FACTS, '44444444-4444-4444-8444-444444444444'))
  doc = withEntry(doc, entryFor(MANUAL_FACTS, '55555555-5555-4555-8555-555555555555'))
  doc = withEntry(doc, entryFor(rekordboxFacts, '66666666-6666-4666-8666-666666666666'))

  const taste = listBandcampImportTasteEntries(doc)
  assert.equal(taste.length, 1)
  assert.equal(taste[0]!.sourceUrl, BANDCAMP_FACTS.sourceUrl)
})

console.log(`\n${passed} passed, 0 failed`)
