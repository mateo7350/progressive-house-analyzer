// Tests for downloadPlaylists.ts (Download Playlist / "tandas"). Same manual
// runner convention as the other devserver tests (plain node + assert, no
// framework):
//
//   npx tsc devserver/downloadPlaylists.ts devserver/__tests__/downloadPlaylists.test.ts \
//     --outDir <tmpdir> --module commonjs --target es2020 --esModuleInterop --skipLibCheck
//   node <tmpdir>/__tests__/downloadPlaylists.test.js
//
// Every test works in its own temp dir - nothing here touches frontend/.local.
import assert from 'node:assert/strict'
import { mkdtempSync, mkdirSync, readFileSync, existsSync, rmSync, writeFileSync, readdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import {
  createPlaylist,
  listPlaylists,
  getActivePlaylist,
  setActivePlaylist,
  addToActivePlaylist,
  recordDownload,
  readPlaylistEntries,
  playlistsDir,
  PlaylistError,
} from '../downloadPlaylists'
import { readLocalConfig, writeLocalConfig } from '../localConfig'

const SEP = 'PHA — Septiembre 2026'
const OCT = 'PHA — Octubre 2026'

let failures = 0
function test(name: string, fn: (dir: string) => void) {
  const dir = mkdtempSync(join(tmpdir(), 'pha-playlists-'))
  try {
    fn(dir)
    console.log(`ok   ${name}`)
  } catch (err) {
    failures += 1
    console.error(`FAIL ${name}\n     ${(err as Error).stack}`)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
}

function playlistFile(dir: string, id: string): string {
  return join(playlistsDir(dir), `${id}.m3u8`)
}

// A fake "downloaded" file on disk (the playlist only stores its path).
function track(dir: string, name: string): string {
  const audioDir = join(dir, 'library')
  mkdirSync(audioDir, { recursive: true })
  const p = join(audioDir, name)
  writeFileSync(p, 'audio')
  return p
}

// 1. crear playlist
test('1. creating a playlist writes an empty .m3u8 and makes it active', (dir) => {
  const created = createPlaylist(dir, SEP)
  assert.equal(created.name, SEP)
  assert.equal(created.trackCount, 0)
  assert.ok(existsSync(playlistFile(dir, SEP)))
  assert.equal(readFileSync(playlistFile(dir, SEP), 'utf-8').split('\n')[0], '#EXTM3U')
  assert.equal(getActivePlaylist(dir)?.id, SEP)
  assert.equal(readLocalConfig(dir).activeDownloadPlaylist, SEP)
  assert.deepEqual(listPlaylists(dir).map((p) => p.id), [SEP])
})

test('1b. invalid / duplicate names are rejected and change nothing', (dir) => {
  createPlaylist(dir, SEP)
  assert.throws(() => createPlaylist(dir, '   '), (e) => e instanceof PlaylistError && e.code === 'invalid_name')
  assert.throws(() => createPlaylist(dir, '???'), (e) => e instanceof PlaylistError && e.code === 'invalid_name')
  assert.throws(() => createPlaylist(dir, 'CON'), (e) => e instanceof PlaylistError && e.code === 'invalid_name')
  assert.throws(() => createPlaylist(dir, SEP.toLowerCase()), (e) => e instanceof PlaylistError && e.code === 'already_exists')
  assert.equal(listPlaylists(dir).length, 1)
  // path characters can't escape the playlists folder
  const weird = createPlaylist(dir, '../evil/name')
  assert.equal(weird.id, '..evilname')
  assert.ok(existsSync(playlistFile(dir, '..evilname')))
})

// 2. seleccionar playlist existente
test('2. selecting an existing playlist makes it active (and unknown ids are refused)', (dir) => {
  createPlaylist(dir, SEP)
  createPlaylist(dir, OCT)
  assert.equal(getActivePlaylist(dir)?.id, OCT)
  const selected = setActivePlaylist(dir, SEP)
  assert.equal(selected?.id, SEP)
  assert.equal(getActivePlaylist(dir)?.id, SEP)
  assert.throws(() => setActivePlaylist(dir, 'does not exist'), (e) => e instanceof PlaylistError && e.code === 'not_found')
  assert.throws(() => setActivePlaylist(dir, '../../etc/passwd'), (e) => e instanceof PlaylistError && e.code === 'not_found')
  assert.equal(getActivePlaylist(dir)?.id, SEP)
})

// 3. cambiar playlist activa (incl. "sin playlist activa")
test('3. changing the active playlist, and clearing it, is persisted in the config', (dir) => {
  createPlaylist(dir, SEP)
  createPlaylist(dir, OCT)
  setActivePlaylist(dir, SEP)
  assert.equal(readLocalConfig(dir).activeDownloadPlaylist, SEP)
  setActivePlaylist(dir, OCT)
  assert.equal(readLocalConfig(dir).activeDownloadPlaylist, OCT)
  assert.equal(setActivePlaylist(dir, null), null)
  assert.equal(getActivePlaylist(dir), null)
  assert.equal(readLocalConfig(dir).activeDownloadPlaylist, '')
  // clearing the active playlist deletes nothing
  assert.equal(listPlaylists(dir).length, 2)
})

test('3b. an active id whose file was deleted reads as "no active playlist" and is not recreated', (dir) => {
  createPlaylist(dir, SEP)
  rmSync(playlistFile(dir, SEP))
  assert.equal(getActivePlaylist(dir), null)
  const audio = track(dir, 'a.mp3')
  assert.equal(addToActivePlaylist(dir, audio).status, 'no_active_playlist')
  assert.ok(!existsSync(playlistFile(dir, SEP)))
})

test('3c. changing the config from elsewhere keeps the other config fields', (dir) => {
  writeLocalConfig({ newOfficialLibraryPath: 'D:\\DJ Library' }, dir)
  createPlaylist(dir, SEP)
  assert.equal(readLocalConfig(dir).newOfficialLibraryPath, 'D:\\DJ Library')
  writeLocalConfig({ newOfficialLibraryPath: 'E:\\Other' }, dir)
  assert.equal(readLocalConfig(dir).activeDownloadPlaylist, SEP)
})

// 4. download con playlist activa -> agrega el archivo
test('4. a download with an active playlist is appended with its real path', (dir) => {
  createPlaylist(dir, SEP)
  const a = track(dir, 'Artist A - Track A.mp3')
  const b = track(dir, 'Artist B - Track B.mp3')
  const c = track(dir, 'Artist C - Track C.mp3')
  assert.equal(recordDownload(dir, a, 'Artist A - Track A').status, 'added')
  assert.equal(recordDownload(dir, b, 'Artist B - Track B').status, 'added')
  assert.equal(recordDownload(dir, c, 'Artist C - Track C').status, 'added')
  assert.deepEqual(readPlaylistEntries(playlistFile(dir, SEP)), [resolve(a), resolve(b), resolve(c)])
  const text = readFileSync(playlistFile(dir, SEP), 'utf-8')
  assert.ok(text.startsWith('#EXTM3U\n'))
  assert.ok(text.includes('#EXTINF:-1,Artist B - Track B\n'))
  assert.equal(listPlaylists(dir)[0]!.trackCount, 3)
  // no temp file left behind
  assert.deepEqual(readdirSync(playlistsDir(dir)).filter((f) => !f.endsWith('.m3u8')), [])
})

// 5. download sin playlist activa -> no agrega nada
test('5. a download with no active playlist adds nothing anywhere', (dir) => {
  const a = track(dir, 'a.mp3')
  assert.equal(recordDownload(dir, a, 'A').status, 'no_active_playlist')
  assert.ok(!existsSync(playlistsDir(dir)))

  createPlaylist(dir, SEP)
  setActivePlaylist(dir, null)
  const b = track(dir, 'b.mp3')
  assert.equal(recordDownload(dir, b, 'B').status, 'no_active_playlist')
  assert.deepEqual(readPlaylistEntries(playlistFile(dir, SEP)), [])
})

// 6. cambiar de playlist -> nuevos downloads van a la nueva
test('6. after switching playlist, new downloads go only to the new one', (dir) => {
  createPlaylist(dir, SEP)
  const a = track(dir, 'a.mp3')
  const b = track(dir, 'b.mp3')
  recordDownload(dir, a, 'A')
  recordDownload(dir, b, 'B')
  const septBefore = readFileSync(playlistFile(dir, SEP), 'utf-8')

  createPlaylist(dir, OCT) // creating also selects it
  const c = track(dir, 'c.mp3')
  const d = track(dir, 'd.mp3')
  recordDownload(dir, c, 'C')
  recordDownload(dir, d, 'D')

  assert.deepEqual(readPlaylistEntries(playlistFile(dir, OCT)), [resolve(c), resolve(d)])
  // September is byte-for-byte untouched
  assert.equal(readFileSync(playlistFile(dir, SEP), 'utf-8'), septBefore)
  assert.deepEqual(readPlaylistEntries(playlistFile(dir, SEP)), [resolve(a), resolve(b)])

  // and switching back to an existing one appends there, not to October
  setActivePlaylist(dir, SEP)
  const e = track(dir, 'e.mp3')
  recordDownload(dir, e, 'E')
  assert.deepEqual(readPlaylistEntries(playlistFile(dir, SEP)), [resolve(a), resolve(b), resolve(e)])
  assert.deepEqual(readPlaylistEntries(playlistFile(dir, OCT)), [resolve(c), resolve(d)])
})

// 7. evitar duplicados
test('7. the same file is never added twice to a playlist', (dir) => {
  createPlaylist(dir, SEP)
  const a = track(dir, 'a.mp3')
  assert.equal(recordDownload(dir, a, 'A').status, 'added')
  assert.equal(recordDownload(dir, a, 'A').status, 'duplicate')
  // same file spelled differently (forward slashes / redundant segments)
  assert.equal(recordDownload(dir, join(dir, 'library', '..', 'library', 'a.mp3').replace(/\\/g, '/'), 'A').status, 'duplicate')
  assert.deepEqual(readPlaylistEntries(playlistFile(dir, SEP)), [resolve(a)])
  assert.equal(readFileSync(playlistFile(dir, SEP), 'utf-8').split('#EXTINF').length - 1, 1)
})

test('7b. a re-download saved under a "(2)" name is a different file, so it is added', (dir) => {
  // The downloader never overwrites: a second download of the same track is a
  // different file ("... (2).mp3"), which is a genuinely different path.
  createPlaylist(dir, SEP)
  const first = track(dir, 'A - T.mp3')
  const second = track(dir, 'A - T (2).mp3')
  assert.equal(recordDownload(dir, first, 'A - T').status, 'added')
  assert.equal(recordDownload(dir, second, 'A - T').status, 'added')
  assert.equal(readPlaylistEntries(playlistFile(dir, SEP)).length, 2)
})

test('8. a playlist write failure is reported, never thrown', (dir) => {
  createPlaylist(dir, SEP)
  // Make the playlist path unwritable by replacing the file with a directory.
  rmSync(playlistFile(dir, SEP))
  mkdirSync(playlistFile(dir, SEP))
  const a = track(dir, 'a.mp3')
  const r = recordDownload(dir, a, 'A')
  // A directory named *.m3u8 is not a readable playlist: reported as an error,
  // never an exception.
  assert.equal(r.status, 'error')
})

if (failures > 0) {
  console.error(`\n${failures} test(s) failed`)
  process.exit(1)
}
console.log('\nall downloadPlaylists tests passed')
