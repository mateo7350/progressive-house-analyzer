// Tests for localFileHelpers.ts (2026-10-14, shared by bandcampProxyPlugin.ts's /import and
// localFileImportPlugin.ts's /add-local-files). Same manual runner convention as the other devserver tests:
//
//   npx tsc devserver/__tests__/localFileHelpers.test.ts --ignoreConfig --outDir <tmpdir> --module commonjs \
//     --target es2022 --lib es2022 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/__tests__/localFileHelpers.test.js
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, writeFileSync, readFileSync, existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { safeFilename, resolveNonCollidingPath, writeSidecar } from '../localFileHelpers'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

test('safeFilename strips Windows-invalid characters and collapses whitespace', () => {
  const name = safeFilename('Artist <bad>', 'Title: "quoted"/weird\\path|chars?*', 'wav')
  assert.equal(name, 'Artist bad - Title quotedweirdpathchars.wav')
})

test('safeFilename caps each side at 120 characters', () => {
  const name = safeFilename('A'.repeat(200), 'B'.repeat(200), 'wav')
  const [artistPart, rest] = name.split(' - ')
  assert.equal(artistPart!.length, 120)
  assert.equal(rest!.replace('.wav', '').length, 120)
})

test('safeFilename falls back to "Untitled" when both artist and title are empty', () => {
  assert.equal(safeFilename('', '', 'wav'), 'Untitled.wav')
})

// 2026-10-14 (explicit ask): Windows reserves these names (case-insensitive) as device files for ANY extension.
test('safeFilename neutralizes an exact Windows-reserved device name', () => {
  for (const reserved of ['CON', 'con', 'PRN', 'AUX', 'NUL', 'COM1', 'com9', 'LPT1', 'lpt9']) {
    const name = safeFilename('', reserved, 'wav')
    const base = name.replace(/\.wav$/, '')
    assert.notEqual(base.toLowerCase(), reserved.toLowerCase(), `${reserved} must not survive as the exact base name`)
  }
})

test('safeFilename leaves an ordinary name containing a reserved word as a substring alone', () => {
  // "Console" must NOT be mistaken for "CON" - only an EXACT match of the whole base is reserved.
  const name = safeFilename('', 'Console Wars', 'wav')
  assert.equal(name, '- Console Wars.wav')
})

test('resolveNonCollidingPath returns the plain path when nothing exists yet', () => {
  const dir = mkdtempSync(join(tmpdir(), 'pha-local-file-helpers-'))
  try {
    assert.equal(resolveNonCollidingPath(dir, 'Track.wav'), join(dir, 'Track.wav'))
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('resolveNonCollidingPath appends " (2)", " (3)", ... until a free name is found', () => {
  const dir = mkdtempSync(join(tmpdir(), 'pha-local-file-helpers-'))
  try {
    writeFileSync(join(dir, 'Track.wav'), 'x')
    writeFileSync(join(dir, 'Track (2).wav'), 'x')
    assert.equal(resolveNonCollidingPath(dir, 'Track.wav'), join(dir, 'Track (3).wav'))
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('writeSidecar writes the given acquisition and merges the rest of meta verbatim', () => {
  const dir = mkdtempSync(join(tmpdir(), 'pha-local-file-helpers-'))
  try {
    const audioPath = join(dir, 'Track.wav')
    const sidecarPath = writeSidecar(audioPath, { title: 'Title', artist: 'Artist' }, 'MANUAL_LOCAL_FILE')
    assert.equal(sidecarPath, `${audioPath}.pha.json`)
    assert.ok(existsSync(sidecarPath))
    const parsed = JSON.parse(readFileSync(sidecarPath, 'utf-8')) as Record<string, unknown>
    assert.equal(parsed.acquisition, 'MANUAL_LOCAL_FILE')
    assert.equal(parsed.title, 'Title')
    assert.equal(parsed.artist, 'Artist')
    assert.equal(parsed.workflowStatus, 'READY_FOR_PREPARE')
    assert.ok(typeof parsed.importedAt === 'string')
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

console.log(`\n${passed} tests passed`)
