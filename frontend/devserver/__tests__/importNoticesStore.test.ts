// Tests for importNoticesStore.ts (the bar for Discover imports that failed on another screen). Same manual runner
// convention as the other devserver tests (plain node + assert):
//
//   npx tsc devserver/importNoticesStore.test.ts --ignoreConfig --outDir <tmpdir> --module commonjs \
//     --target es2022 --lib es2022 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/importNoticesStore.test.js
import assert from 'node:assert/strict'
import { getNotices, addImportErrorNotice, dismissNotice, subscribe } from '../../src/app/importNoticesStore'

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
  await test('an error notice carries the real server message', () => {
    clearAll()
    addImportErrorNotice('Villa', 'One', 'Elegí un color')
    const notices = getNotices()
    assert.equal(notices.length, 1)
    assert.equal(notices[0]!.artist, 'Villa')
    assert.equal(notices[0]!.message, 'Elegí un color')
    clearAll()
  })

  await test('several failures stack - one notice per track, none overwritten - and each closes by itself', () => {
    clearAll()
    addImportErrorNotice('A', 'One', 'boom')
    addImportErrorNotice('B', 'Two', 'boom')
    const [first, second] = getNotices()
    assert.deepEqual(getNotices().map((n) => n.title), ['One', 'Two'])
    dismissNotice(first!.id)
    assert.deepEqual(getNotices().map((n) => n.id), [second!.id])
    clearAll()
  })

  await test('subscribers are notified on add and on dismiss', () => {
    clearAll()
    let calls = 0
    const unsubscribe = subscribe(() => {
      calls++
    })
    addImportErrorNotice('A', 'One', 'boom')
    assert.equal(calls, 1)
    dismissNotice(getNotices()[0]!.id)
    assert.equal(calls, 2)
    unsubscribe()
    clearAll()
  })

  console.log(`\n${passed} tests passed`)
}

void main()
