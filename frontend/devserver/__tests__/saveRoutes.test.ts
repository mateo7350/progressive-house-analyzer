// Effect of the actions that save something from Descubrir, Biblioteca, Ajustes and the old section editor: what is on
// disk afterwards. Everything lives in a temp folder (library, config, Track Registry, Python stand-ins).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { Readable } from 'node:stream'
import type { IncomingMessage, ServerResponse } from 'node:http'
import type { Middleware } from '../middleware'
import { readRegistry } from '../trackRegistryStore'

const REPO_ROOT = resolve(process.cwd(), '..')

interface Answer { status: number; body: Record<string, unknown> }

function call(handle: Middleware, method: string, url: string, headers: Record<string, string> = {}, payload: Buffer | string = ''): Promise<Answer> {
  const req = Object.assign(Readable.from(payload.length ? [Buffer.from(payload)] : []), { method, url, headers }) as unknown as IncomingMessage
  return new Promise((done, fail) => {
    const res = { statusCode: 200, setHeader: () => {}, end: (text: string) => done({ status: res.statusCode, body: JSON.parse(text) as Record<string, unknown> }) }
    void handle(req, res as unknown as ServerResponse, () => fail(new Error(`no route for ${method} ${url}`)))
  })
}

function wav(): Buffer {
  const data = Buffer.alloc(400)
  const head = Buffer.alloc(44)
  head.write('RIFF', 0); head.writeUInt32LE(36 + data.length, 4); head.write('WAVEfmt ', 8); head.writeUInt32LE(16, 16)
  head.writeUInt16LE(1, 20); head.writeUInt16LE(1, 22); head.writeUInt32LE(8000, 24); head.writeUInt32LE(16000, 28)
  head.writeUInt16LE(2, 32); head.writeUInt16LE(16, 34); head.write('data', 36); head.writeUInt32LE(data.length, 40)
  return Buffer.concat([head, data])
}

void test('Ajustes, Agregar archivos, the Bandcamp import, the section editor and the library backfill save what they say', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'pha-save-routes-'))
  const before = process.cwd()
  process.chdir(dir) // the config folder is <cwd>/.local, read when localConfig is loaded
  try {
    const { createBandcampProxyApi } = await import('../bandcampProxyPlugin')
    const { createLocalFileImportApi } = await import('../localFileImportPlugin')
    const { createAnalysisProxyApi } = await import('../analysisProxyPlugin')
    const { createLibraryBackfillApi } = await import('../libraryBackfillPlugin')
    const registry = { repoRoot: REPO_ROOT, registryPath: join(dir, 'track_registry.json') }
    const bandcamp = createBandcampProxyApi(undefined, registry)
    const local = createLocalFileImportApi(registry)
    const library = join(dir, 'library')
    const entries = () => Object.values(readRegistry(registry.registryPath).tracks)
    const json = (doc: unknown) => JSON.stringify(doc)
    const upload = (name: string, extra: Record<string, string> = {}) => ({ 'x-pha-filename': name, 'x-pha-title': 'Uno', 'x-pha-artist': 'Ana', 'x-pha-rating': '4', 'x-pha-color': 'Pink', ...extra })

    // without a library folder nothing is accepted
    assert.equal((await call(local, 'POST', '/api/library/add-local-files', upload('a.wav'), wav())).status, 400)

    // Ajustes: what is saved is what is read back, and a second save keeps the rest
    await call(bandcamp, 'POST', '/api/bandcamp-proxy/config', {}, json({ newOfficialLibraryPath: library }))
    await call(bandcamp, 'POST', '/api/bandcamp-proxy/config', {}, json({ rekordboxTargetPlaylistName: 'Nuevos', rekordboxTargetFolderName: 'PHA' }))
    const config = (await call(bandcamp, 'GET', '/api/bandcamp-proxy/config')).body
    assert.deepEqual([config.newOfficialLibraryPath, config.rekordboxTargetPlaylistName, config.rekordboxTargetFolderName], [library, 'Nuevos', 'PHA'])

    // Agregar archivos
    const added = await call(local, 'POST', '/api/library/add-local-files', upload('a.wav'), wav())
    assert.equal(added.status, 200)
    assert.equal(added.body.audioPath, join(library, 'Ana - Uno.wav'))
    assert.ok(existsSync(join(library, 'Ana - Uno.wav.pha.json')))
    assert.equal(entries().length, 1)
    assert.deepEqual([entries()[0]!.discover_classification?.rating, entries()[0]!.discover_classification?.color, entries()[0]!.discover_classification?.playlist_name], [4, 'Pink', 'Nuevos'])

    // a second file of the same name never overwrites the first; a wrong type or a missing rating saves nothing
    const again = await call(local, 'POST', '/api/library/add-local-files', upload('a.wav'), wav())
    assert.equal(again.body.audioPath, join(library, 'Ana - Uno (2).wav'))
    const files = readdirSync(library).length
    assert.equal((await call(local, 'POST', '/api/library/add-local-files', upload('a.mp3'), wav())).status, 400)
    assert.equal((await call(local, 'POST', '/api/library/add-local-files', upload('a.wav', { 'x-pha-rating': '' }), wav())).status, 400)
    assert.equal((await call(local, 'POST', '/api/library/add-local-files', upload('a.wav'), '')).status, 400)
    assert.equal(readdirSync(library).length, files)

    // Descubrir: the Bandcamp import
    const url = 'https://ana.bandcamp.com/track/dos'
    const imported = await call(bandcamp, 'POST', '/api/bandcamp-proxy/import', upload('b.wav', { 'x-pha-title': 'Ana - Dos', 'x-pha-source-url': url }), wav())
    assert.equal(imported.status, 200)
    assert.ok(existsSync(join(library, 'Ana - Dos.wav')), 'the artist is not repeated in the name')
    const dos = entries().find((e) => e.metadata.title === 'Dos')!
    assert.deepEqual([dos.source.source_url, dos.source.source_platform, dos.discover_classification?.playlist_name], [url, 'bandcamp', 'Nuevos'])

    // the section editor: saved, read back, the previous version kept; an invalid one changes nothing
    const analysisDir = join(dir, 'analysis')
    const sections = createAnalysisProxyApi(undefined, analysisDir).handle
    const marks = (indexes: number[]) => json({ trackId: 't1', boundaries: indexes.map((i, n) => ({ id: String(n), halfQuadratureIndex: i })), gridSnapshot: { beatsPerStep: 8, positionCount: 40 } })
    const route = '/api/pha-analysis/section-ground-truth'
    assert.equal((await call(sections, 'POST', route, {}, marks([0, 4]))).status, 200)
    assert.equal((await call(sections, 'POST', route, {}, marks([0, 8]))).status, 200)
    assert.equal((await call(sections, 'POST', route, {}, marks([0, 3]))).status, 400)
    const saved = (await call(sections, 'GET', `${route}?trackId=t1`)).body.groundTruth as { boundaries: Array<{ halfQuadratureIndex: number }> }
    assert.deepEqual(saved.boundaries.map((b) => b.halfQuadratureIndex), [0, 8])
    assert.ok(readFileSync(join(analysisDir, 't1', 'section_ground_truth.json.bak'), 'utf-8').includes('"halfQuadratureIndex": 4'))

    // Ajustes: library backfill start, pause, resume, reset. Node stands in for both Pythons.
    const fake = join(dir, 'fake')
    mkdirSync(join(fake, 'scripts', 'rekordbox_readers'), { recursive: true })
    mkdirSync(join(fake, 'scripts', 'product'), { recursive: true })
    const row = (id: string) => `{status:'ENTRY_OK',content_id:'${id}',folder_path:'x',title:'t',artist:'a',path_exists:true}`
    writeFileSync(join(fake, 'scripts', 'rekordbox_readers', 'list_playlists_v1.py'), `console.log(JSON.stringify({status:'PLAYLIST_OK',entries:[${row('1')},${row('2')},${row('1')}]}))`)
    writeFileSync(join(fake, 'scripts', 'product', 'register_rekordbox_track_v1.py'), `setTimeout(() => console.log(JSON.stringify({rekordboxSync:{imported_status:'NOT_IMPORTED'}})), 1500)`)
    const backfill = createLibraryBackfillApi({ repoRoot: fake, pythonMain: process.execPath, pythonRekordbox: process.execPath })
    const job = async () => (await call(backfill, 'GET', '/api/library-backfill/status')).body as { status: string; queue: Array<{ status: string }> }
    const until = async (status: string) => {
      const limit = Date.now() + 30_000
      while ((await job()).status !== status) {
        if (Date.now() > limit) throw new Error(`never ${status}`)
        await new Promise((r) => setTimeout(r, 100))
      }
    }
    assert.equal((await call(backfill, 'POST', '/api/library-backfill/start', {}, json({ playlistNames: ['X'] }))).status, 202)
    assert.equal((await job()).queue.length, 2, 'a track listed twice is queued once')
    assert.equal((await call(backfill, 'POST', '/api/library-backfill/reset')).status, 409, 'a running job is not erased')
    await call(backfill, 'POST', '/api/library-backfill/pause')
    await until('paused')
    assert.deepEqual((await job()).queue.map((q) => q.status), ['not_eligible', 'pending'], 'pause stops between tracks')
    await call(backfill, 'POST', '/api/library-backfill/resume')
    await until('done')
    assert.deepEqual((await job()).queue.map((q) => q.status), ['not_eligible', 'not_eligible'])
    await call(backfill, 'POST', '/api/library-backfill/reset')
    assert.deepEqual([(await job()).status, (await job()).queue.length], ['idle', 0])
  } finally {
    process.chdir(before)
    rmSync(dir, { recursive: true, force: true })
  }
})
