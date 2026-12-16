// Effect of the actions that save something from Descubrir, Biblioteca, Ajustes and the old section editor: what is on
// disk afterwards. Everything lives in a temp folder (library, config, Track Registry, Python stand-ins).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { Readable } from 'node:stream'
import type { IncomingMessage, ServerResponse } from 'node:http'
import type { Middleware } from '../middleware'
import { readRegistry } from '../trackRegistryStore'
import { LibraryScanSchema } from '../../src/api/phaSchemas'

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

void test('Ajustes, Agregar archivos, the Bandcamp import, and the section editor save what they say', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'pha-save-routes-'))
  const before = process.cwd()
  process.chdir(dir) // the config folder is <cwd>/.local, read when localConfig is loaded
  try {
    const { createBandcampProxyApi } = await import('../bandcampProxyPlugin')
    const { createLocalFileImportApi } = await import('../localFileImportPlugin')
    const { createAnalysisProxyApi } = await import('../analysisProxyPlugin')
    const registry = { repoRoot: REPO_ROOT, registryPath: join(dir, 'track_registry.json') }
    const bandcamp = createBandcampProxyApi(undefined, registry)
    const local = createLocalFileImportApi(registry)
    const library = join(dir, 'library')
    const entries = () => Object.values(readRegistry(registry.registryPath).tracks)
    const json = (doc: unknown) => JSON.stringify(doc)
    const upload = (name: string, extra: Record<string, string> = {}) => ({ 'x-pha-filename': name, 'x-pha-title': 'Uno', 'x-pha-artist': 'Ana', 'x-pha-rating': '4', 'x-pha-color': 'Pink', 'x-pha-destination': encodeURIComponent('playlist:Todo > Warm'), ...extra })

    // without a library folder nothing is accepted
    assert.equal((await call(local, 'POST', '/api/library/add-local-files', upload('a.wav'), wav())).status, 400)

    // Ajustes: what is saved is what is read back, and a second save keeps the rest
    await call(bandcamp, 'POST', '/api/bandcamp-proxy/config', {}, json({ newOfficialLibraryPath: library }))
    await call(bandcamp, 'POST', '/api/bandcamp-proxy/config', {}, json({ rekordboxTargetPlaylistName: 'Nuevos' })) // a setting that no longer exists
    const config = (await call(bandcamp, 'GET', '/api/bandcamp-proxy/config')).body
    assert.deepEqual(config, { newOfficialLibraryPath: library })

    // Agregar archivos
    const added = await call(local, 'POST', '/api/library/add-local-files', upload('a.wav'), wav())
    assert.equal(added.status, 200)
    assert.equal(added.body.audioPath, join(library, 'Ana - Uno.wav'))
    assert.ok(existsSync(join(library, 'Ana - Uno.wav.pha.json')))
    // what «Sin analizar» reads afterwards, also from a file written with numeric stars
    const scan = async () => LibraryScanSchema.parse((await call(bandcamp, 'GET', '/api/bandcamp-proxy/library-scan')).body).tracks.map((t) => t.sidecar.rating)
    assert.deepEqual(await scan(), ['4'])
    const sidecar = join(library, 'Ana - Uno.wav.pha.json')
    const written = readFileSync(sidecar, 'utf-8')
    writeFileSync(sidecar, written.replace('"rating": "4"', '"rating": 4'))
    assert.deepEqual(await scan(), ['4'])
    assert.equal(entries().length, 1)
    assert.deepEqual([entries()[0]!.discover_classification?.rating, entries()[0]!.discover_classification?.color, entries()[0]!.discover_classification?.playlist_name], [4, 'Pink', 'Todo > Warm'])

    // the destination is never assigned on its own: without one nothing is saved, «Decidir después» stores none
    for (const route of [[local, '/api/library/add-local-files'], [bandcamp, '/api/bandcamp-proxy/import']] as const) {
      const refused = await call(route[0], 'POST', route[1], upload('c.wav', { 'x-pha-destination': '' }), wav())
      assert.deepEqual([refused.status, refused.body.error], [400, 'destination_required'])
    }
    assert.equal(entries().length, 1)
    await call(local, 'POST', '/api/library/add-local-files', upload('c.wav', { 'x-pha-title': 'Luego', 'x-pha-destination': 'later' }), wav())
    assert.equal(entries().find((e) => e.metadata.title === 'Luego')?.discover_classification?.playlist_name ?? null, null)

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
    assert.deepEqual([dos.source.source_url, dos.source.source_platform, dos.discover_classification?.playlist_name], [url, 'bandcamp', 'Todo > Warm'])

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

  } finally {
    process.chdir(before)
    rmSync(dir, { recursive: true, force: true })
  }
})
