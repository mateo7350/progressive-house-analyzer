// Tests for discoverDiscarded.ts ("No me interesa", 2026-10-14). Same manual runner convention as the other
// devserver tests:
//
//   npx tsc devserver/__tests__/discoverDiscarded.test.ts --ignoreConfig --outDir <tmpdir> --module commonjs \
//     --target es2022 --lib es2022 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/__tests__/discoverDiscarded.test.js
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { load, loadDiscardedUrls, discard, undiscard } from '../discoverDiscarded'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

const fixedNow = () => '2026-10-14T00:00:00.000Z'

const tmp = mkdtempSync(join(tmpdir(), 'pha-discover-discarded-'))
const storePath = join(tmp, 'discover_discarded.json')

test('load returns an empty store without creating a file when nothing has been discarded', () => {
  assert.deepEqual(load(storePath), { schemaVersion: 1, discarded: {} })
})

test('discard adds one entry with the given title/artist/discardedAt', () => {
  const store = discard('https://x.bandcamp.com/track/one', 'One', 'Artist', storePath, fixedNow)
  assert.deepEqual(store.discarded['https://x.bandcamp.com/track/one'], { title: 'One', artist: 'Artist', discardedAt: fixedNow() })
})

test('discard falls back to placeholders for an empty title/artist, never invents real-looking data', () => {
  const store = discard('https://x.bandcamp.com/track/two', '', '', storePath, fixedNow)
  assert.deepEqual(store.discarded['https://x.bandcamp.com/track/two'], { title: '(untitled)', artist: 'Artista desconocido', discardedAt: fixedNow() })
})

test('loadDiscardedUrls returns just the url set', () => {
  const urls = loadDiscardedUrls(storePath)
  assert.ok(urls.has('https://x.bandcamp.com/track/one'))
  assert.ok(urls.has('https://x.bandcamp.com/track/two'))
  assert.equal(urls.size, 2)
})

test('undiscard ("Deshacer") removes exactly that url, leaves the rest untouched', () => {
  const store = undiscard('https://x.bandcamp.com/track/one', storePath)
  assert.ok(!('https://x.bandcamp.com/track/one' in store.discarded))
  assert.ok('https://x.bandcamp.com/track/two' in store.discarded)
})

test('undiscard on a url that was never discarded is a safe no-op, never throws', () => {
  const before = load(storePath)
  const after = undiscard('https://x.bandcamp.com/track/never-was-there', storePath)
  assert.deepEqual(after.discarded, before.discarded)
})

test('load treats a corrupt file as an empty store, never throws', () => {
  ;(require('node:fs') as typeof import('node:fs')).writeFileSync(storePath, '{not json')
  assert.deepEqual(load(storePath), { schemaVersion: 1, discarded: {} })
})

rmSync(tmp, { recursive: true, force: true })

console.log(`\n${passed} tests passed`)
