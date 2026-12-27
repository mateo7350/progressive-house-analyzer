// Tests for src/prepare/wholeAudio.ts: the audio of a track is asked for once and played from memory.
import assert from 'node:assert/strict'
import test from 'node:test'
import { fetchWholeAudio } from '../../src/prepare/wholeAudio'

void test('each track is asked for once, the last three are kept and a failure is not', async (t) => {
  const asked: string[] = []
  let fail = false
  const real = globalThis.fetch
  t.after(() => { globalThis.fetch = real })
  globalThis.fetch = (async (url: string) => {
    asked.push(url)
    return fail ? new Response('no', { status: 500 }) : new Response(new Blob([url]))
  }) as typeof fetch

  const first = await fetchWholeAudio('a')
  assert.match(first, /^blob:/)
  assert.equal(await fetchWholeAudio('a'), first)
  assert.deepEqual(asked, ['a'], 'asked once')

  await fetchWholeAudio('b'); await fetchWholeAudio('c'); await fetchWholeAudio('a') // «a» is the most recent again
  await fetchWholeAudio('d') // drops «b»
  await fetchWholeAudio('a')
  assert.deepEqual(asked, ['a', 'b', 'c', 'd'])
  await fetchWholeAudio('b')
  assert.deepEqual(asked, ['a', 'b', 'c', 'd', 'b'], 'the dropped one is asked again')

  fail = true
  await assert.rejects(fetchWholeAudio('e'))
  fail = false
  assert.match(await fetchWholeAudio('e'), /^blob:/, 'a failure is not kept')
})
