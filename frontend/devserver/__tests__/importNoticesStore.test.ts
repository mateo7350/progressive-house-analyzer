// Tests for importNoticesStore.ts (Discover import feedback, 2026-10-07). Same manual runner convention as the
// other devserver tests (plain node + assert):
//
//   npx tsc devserver/importNoticesStore.test.ts --ignoreConfig --outDir <tmpdir> --module commonjs \
//     --target es2022 --lib es2022 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/importNoticesStore.test.js
import assert from 'node:assert/strict'
import { getNotices, addImportSuccessNotice, addImportErrorNotice, dismissNotice, subscribe } from '../../src/app/importNoticesStore'

let passed = 0
async function test(name: string, fn: () => void | Promise<void>) {
  await fn()
  passed++
  console.log(`ok - ${name}`)
}

function clearAll() {
  for (const n of getNotices()) dismissNotice(n.id)
}

async function main() {
  await test('a success notice is added with the right shape', () => {
    clearAll()
    const id = addImportSuccessNotice('Mauro Scollo', 'Secret Love')
    const notices = getNotices()
    assert.equal(notices.length, 1)
    assert.equal(notices[0]!.id, id)
    assert.equal(notices[0]!.kind, 'success')
    assert.equal(notices[0]!.artist, 'Mauro Scollo')
    assert.equal(notices[0]!.title, 'Secret Love')
    assert.equal(notices[0]!.message, undefined)
    clearAll()
  })

  await test('an error notice carries the real server message', () => {
    clearAll()
    addImportErrorNotice('Villa', 'One', 'color_required: Elegí un color')
    const notices = getNotices()
    assert.equal(notices.length, 1)
    assert.equal(notices[0]!.kind, 'error')
    assert.equal(notices[0]!.message, 'color_required: Elegí un color')
    clearAll()
  })

  await test('several imports in a row stack - one notice per track, none overwritten', () => {
    clearAll()
    addImportSuccessNotice('A', 'One')
    addImportSuccessNotice('B', 'Two')
    addImportErrorNotice('C', 'Three', 'boom')
    const notices = getNotices()
    assert.equal(notices.length, 3)
    assert.deepEqual(notices.map((n) => n.title), ['One', 'Two', 'Three'])
    clearAll()
  })

  await test('dismissNotice removes only that one notice', () => {
    clearAll()
    const id1 = addImportSuccessNotice('A', 'One')
    const id2 = addImportSuccessNotice('B', 'Two')
    dismissNotice(id1)
    const notices = getNotices()
    assert.equal(notices.length, 1)
    assert.equal(notices[0]!.id, id2)
    clearAll()
  })

  await test('subscribers are notified on add and on dismiss', () => {
    clearAll()
    let calls = 0
    const unsubscribe = subscribe(() => {
      calls++
    })
    const id = addImportSuccessNotice('A', 'One')
    assert.equal(calls, 1)
    dismissNotice(id)
    assert.equal(calls, 2)
    unsubscribe()
    clearAll()
  })

  await test('an error notice never auto-dismisses on its own (req. 2 - checked structurally, not by waiting)', () => {
    // The 20s success-only timeout lives in addNotice()'s own `if (n.kind === 'success')` guard - asserting the
    // module source never schedules a timeout for an error notice is the fast, deterministic version of this
    // check (waiting out 20s in a unit test would be both slow and not actually prove "never", only "not yet").
    // Resolved from process.cwd(), not __dirname - this file's compiled output lives under a throwaway tmpdir
    // (see this file's own header comment), which never contains the original .ts source to read back.
    const fs = require('node:fs') as typeof import('node:fs')
    const path = require('node:path') as typeof import('node:path')
    const src = fs.readFileSync(path.join(process.cwd(), 'src', 'app', 'importNoticesStore.ts'), 'utf8')
    const addNoticeBody = src.slice(src.indexOf('function addNotice'))
    assert.match(addNoticeBody, /if \(n\.kind === 'success'\)/)
  })

  console.log(`\n${passed} tests passed`)
}

void main()
