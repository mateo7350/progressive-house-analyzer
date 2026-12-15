// What the ANALYZE queue worker does with each way a run can end. A node script stands in for the Python pipeline;
// the queue, the lock and the Track Registry are temp files (the registry is written by the real CLI).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { AnalysisQueueWorker } from '../analysisQueueWorker'
import { registerImportedTrack } from '../registryWriter'
import { readRegistry } from '../trackRegistryStore'

const REPO_ROOT = resolve(process.cwd(), '..')

// the behaviour is picked by the audio file's name
const FAKE = `
const fs = require('node:fs')
const arg = (name) => process.argv[process.argv.indexOf(name) + 1]
const audio = arg('--audio')
const summary = (doc) => fs.writeFileSync(arg('--summary-out'), JSON.stringify(doc))
if (audio.includes('good')) summary({ final_status: 'READY', track_id: 'abc', output_dir: 'x', finished_at: '2026-01-01T00:00:00Z' })
else if (audio.includes('broken')) summary({ final_status: 'FAILED', error: 'Melody failed' })
else if (audio.includes('slow')) setTimeout(() => {}, 60000)
`

async function until(what: string, ok: () => boolean) {
  const limit = Date.now() + 60_000
  while (!ok()) {
    if (Date.now() > limit) throw new Error(`timed out waiting for ${what}`)
    await new Promise((r) => setTimeout(r, 100))
  }
}

void test('a finished run is done, a failed one says why, a stopped one goes back to the queue', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'pha-analysis-worker-'))
  const script = join(dir, 'fake_analyze.cjs')
  writeFileSync(script, FAKE)
  const registryOptions = { repoRoot: REPO_ROOT, registryPath: join(dir, 'registry.json') }
  const audio = (name: string) => join(dir, `${name}.wav`)
  const worker = new AnalysisQueueWorker({ queuePath: join(dir, 'queue.json'), lockPath: join(dir, 'lock.json'), pythonPath: process.execPath, analyzeScript: script, registryOptions })
  try {
    writeFileSync(audio('good'), 'x')
    await registerImportedTrack({ sourcePlatform: 'manual', ingestMethod: 'manual_add', sourceUrl: '', currentAudioPath: audio('good'), title: 'Good', artist: 'A' }, registryOptions)

    assert.equal(worker.start().paused, true, 'a restart never resumes on its own')
    worker.enqueue([{ audioPath: audio('good'), label: 'good' }, { audioPath: audio('broken'), label: 'broken' }])
    const item = (label: string) => worker.status().items.find((i) => i.label === label)!
    const registered = () => Object.values(readRegistry(registryOptions.registryPath).tracks)[0]!.analysis

    await until('both runs', () => item('good').status === 'done' && item('broken').status === 'failed')
    assert.equal(item('good').trackId, 'abc')
    assert.equal(item('broken').error, 'Melody failed')
    await until('the registry', () => registered().status === 'READY')
    assert.equal(registered().track_id, 'abc')

    worker.retry(item('broken').id)
    await until('the retry', () => item('broken').status === 'failed')
    assert.equal(worker.remove(item('broken').id).removed, true)
    assert.equal(worker.status().items.length, 1)

    worker.enqueue([{ audioPath: audio('slow'), label: 'slow' }])
    await until('the slow run', () => existsSync(join(dir, 'lock.json')))
    assert.equal(worker.remove(item('slow').id).removed, false, 'the running one is not removed')
    const stopped = await worker.stop()
    assert.equal(stopped.ok, true, stopped.message)
    await until('the stop', () => !existsSync(join(dir, 'lock.json')) && item('slow').status === 'queued')
    assert.equal(worker.status().paused, true, 'it does not start again on its own')
  } finally {
    await worker.stop()
    worker.stopTicking()
    rmSync(dir, { recursive: true, force: true })
  }
})
