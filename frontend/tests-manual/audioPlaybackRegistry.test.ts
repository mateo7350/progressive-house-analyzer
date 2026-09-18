// Single-playback coordination tests (src/discover/audioPlaybackRegistry.ts).
// Pure - fake stop callbacks stand in for <audio> elements. Run via:
//   npx tsc ../src/discover/audioPlaybackRegistry.ts audioPlaybackRegistry.test.ts --outDir <tmp> \
//     --module commonjs --target es2020 --esModuleInterop --skipLibCheck --ignoreConfig --types node --typeRoots <frontend>/node_modules/@types
import assert from 'node:assert/strict'
import { claimPlayback, releasePlayback, hasActivePlayback } from '../src/discover/audioPlaybackRegistry'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

test('claiming playback stops the previously playing card', () => {
  let aStopped = 0
  const a = () => { aStopped += 1 }
  const b = () => {}
  claimPlayback(a)
  claimPlayback(b)
  assert.equal(aStopped, 1)
  releasePlayback(b)
})

test('re-claiming by the same card does not stop itself', () => {
  let stopped = 0
  const a = () => { stopped += 1 }
  claimPlayback(a)
  claimPlayback(a)
  assert.equal(stopped, 0)
  releasePlayback(a)
})

test('one card stopping/releasing never affects another card\'s playback', () => {
  let bStopped = 0
  const a = () => {}
  const b = () => { bStopped += 1 }
  claimPlayback(a)
  releasePlayback(a) // a leaves (e.g. unmount) - nothing playing now
  claimPlayback(b)
  releasePlayback(a) // stale release from a must not clear b's claim
  assert.equal(hasActivePlayback(), true)
  assert.equal(bStopped, 0)
  releasePlayback(b)
})

test('unmount (release) leaves no zombie playback registered', () => {
  const a = () => {}
  claimPlayback(a)
  releasePlayback(a)
  assert.equal(hasActivePlayback(), false)
})

console.log(`\n${passed} passed, 0 failed`)
