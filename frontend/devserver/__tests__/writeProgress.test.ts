// The steps of a write, as the writer prints them on stderr, in whatever pieces they arrive.
import assert from 'node:assert/strict'
import { createWriteProgress } from '../writeProgress'

const progress = createWriteProgress()
const line = (phase: string, contentId: string | null = null): string => `PHA_PROGRESS ${JSON.stringify({ phase, contentId })}\n`

assert.deepEqual(progress.read(), { run: 0, phase: null, verified: [] })
progress.reset()
progress.feed('some warning of a library\n' + line('copy').slice(0, 10))
assert.equal(progress.read().phase, null, 'half a line says nothing yet')
progress.feed(line('copy').slice(10) + line('write'))
assert.equal(progress.read().phase, 'write')
progress.feed(line('review') + line('verified', '7') + 'PHA_PROGRESS not json\n' + line('verified', '8').replace('\n', '\r\n') + line('dance'))
assert.deepEqual(progress.read(), { run: 1, phase: 'review', verified: ['7', '8'] })
progress.reset()
assert.deepEqual(progress.read(), { run: 2, phase: null, verified: [] }, 'the next write starts clean, under another number')

console.log('ok - write progress')
