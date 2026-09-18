// Import-linkage tests for Discover Recommendation Memory V1
// (docs/DISCOVER_RECOMMENDATION_MEMORY_V1.md §11): a successful Bandcamp
// import becomes a taste-memory candidate; a failed one never creates a
// Registry entry at all (so it's absent by construction, nothing extra to
// test there); a duplicate import doesn't duplicate taste memory (Registry
// idempotency, R4, unchanged); a non-Bandcamp Registry entry is not a
// Discover taste signal. Pure, fixture-only Registry documents - no real
// file, no network. Run via:
//
//   npx tsc devserver/trackRegistryStore.ts devserver/__tests__/discoverTasteMemoryImport.test.ts \
//     --outDir <tmpdir> --module commonjs --target es2020 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/__tests__/discoverTasteMemoryImport.test.js
import assert from 'node:assert/strict'
import { resolveImportRegistration, listBandcampImportTasteEntries, type RegistryDocument, type ImportFacts } from '../trackRegistryStore'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

function emptyDoc(): RegistryDocument {
  return { schemaVersion: 1, tracks: {} }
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
  let doc = emptyDoc()
  const r = resolveImportRegistration(doc, BANDCAMP_FACTS, () => false, '11111111-1111-4111-8111-111111111111', '2026-09-18T00:00:00.000Z')
  doc = { ...doc, tracks: { ...doc.tracks, [r.entry.registry_track_id]: r.entry } }
  const taste = listBandcampImportTasteEntries(doc)
  assert.equal(taste.length, 1)
  assert.equal(taste[0].sourceUrl, BANDCAMP_FACTS.sourceUrl)
  assert.equal(taste[0].artist, 'Ivo Franza')
  assert.equal(taste[0].registryTrackId, r.entry.registry_track_id)
})

test('a failed import never creates a Registry entry, so it is absent from taste memory by construction', () => {
  // No registerImportedTrack call at all on failure (per R4's own design,
  // confirmed in bandcampProxyPlugin.ts - registerOne() only runs after
  // the audio file + sidecar are already written) - an empty doc models
  // "the import failed before any entry existed."
  const doc = emptyDoc()
  assert.equal(listBandcampImportTasteEntries(doc).length, 0)
})

test('a duplicate import of the same sourceUrl does not duplicate taste memory (Registry idempotency)', () => {
  let doc = emptyDoc()
  const first = resolveImportRegistration(doc, BANDCAMP_FACTS, () => false, '11111111-1111-4111-8111-111111111111', '2026-09-18T00:00:00.000Z')
  doc = { ...doc, tracks: { ...doc.tracks, [first.entry.registry_track_id]: first.entry } }
  const second = resolveImportRegistration(doc, BANDCAMP_FACTS, () => true, '22222222-2222-4222-8222-222222222222', '2026-09-18T01:00:00.000Z')
  assert.equal(second.created, false)
  doc = { ...doc, tracks: { ...doc.tracks, [second.entry.registry_track_id]: second.entry } }
  const taste = listBandcampImportTasteEntries(doc)
  assert.equal(taste.length, 1, 'the same sourceUrl must only ever produce one taste-memory item')
})

test('a non-Bandcamp Registry entry (manual_add) is not treated as a Discover taste signal', () => {
  let doc = emptyDoc()
  const r = resolveImportRegistration(doc, MANUAL_FACTS, () => false, '33333333-3333-4333-8333-333333333333', '2026-09-18T00:00:00.000Z')
  doc = { ...doc, tracks: { ...doc.tracks, [r.entry.registry_track_id]: r.entry } }
  assert.equal(listBandcampImportTasteEntries(doc).length, 0)
})

test('mixed Registry (Bandcamp + manual + rekordbox_scan) only surfaces the Bandcamp-imported entries', () => {
  let doc = emptyDoc()
  const bc = resolveImportRegistration(doc, BANDCAMP_FACTS, () => false, '44444444-4444-4444-8444-444444444444', '2026-09-18T00:00:00.000Z')
  doc = { ...doc, tracks: { ...doc.tracks, [bc.entry.registry_track_id]: bc.entry } }
  const manual = resolveImportRegistration(doc, MANUAL_FACTS, () => false, '55555555-5555-4555-8555-555555555555', '2026-09-18T00:00:00.000Z')
  doc = { ...doc, tracks: { ...doc.tracks, [manual.entry.registry_track_id]: manual.entry } }
  const rekordboxFacts: ImportFacts = { ...MANUAL_FACTS, ingestMethod: 'rekordbox_scan', sourcePlatform: 'rekordbox_existing', sourceUrl: 'rekordbox://some-id' }
  const rb = resolveImportRegistration(doc, rekordboxFacts, () => false, '66666666-6666-4666-8666-666666666666', '2026-09-18T00:00:00.000Z')
  doc = { ...doc, tracks: { ...doc.tracks, [rb.entry.registry_track_id]: rb.entry } }

  const taste = listBandcampImportTasteEntries(doc)
  assert.equal(taste.length, 1)
  assert.equal(taste[0].sourceUrl, BANDCAMP_FACTS.sourceUrl)
})

console.log(`\n${passed} passed, 0 failed`)
