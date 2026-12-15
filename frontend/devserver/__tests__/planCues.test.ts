// "Planificar una mezcla" must draw the cues of the current plan, never the old memory_cue_projection.json.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { currentPlanCues } from '../planCues'

void test('the cues come from the plan of the track in Rekordbox', () => {
  const data = mkdtempSync(join(tmpdir(), 'pha-plan-cues-'))
  try {
    const entry = (trackId: string, contentId: string | null) => ({ analysis: { track_id: trackId }, rekordbox: { content_id: contentId } })
    writeFileSync(join(data, 'track_registry.json'), JSON.stringify({ schemaVersion: 1, tracks: { a: entry('abc', '77'), b: entry('noplan', '88'), c: entry('outside', null) } }))
    mkdirSync(join(data, 'harm_plans'))
    mkdirSync(join(data, 'new_library_analysis', 'abc'), { recursive: true })
    writeFileSync(join(data, 'new_library_analysis', 'abc', 'memory_cue_projection.json'), JSON.stringify({ status: 'READY', cue_count: 1, cues: [{ start_seconds: 9, quadrature: 9, state_bits: '000', color: 'GREEN' }] }))
    const cue = { start_seconds: 1.5, quadrature: 1, state_bits: '400', color: 'AQUAMARINE', source_runs: [1] }
    writeFileSync(join(data, 'harm_plans', '77.json'), JSON.stringify({ content_id: '77', plan: { projected_cues: [cue] } }))

    assert.deepEqual(currentPlanCues(data, 'abc'), { status: 'READY', cue_count: 1, cues: [{ start_seconds: 1.5, quadrature: 1, state_bits: '400', color: 'AQUAMARINE' }] })
    for (const id of ['noplan', 'outside', 'unknown']) assert.equal(currentPlanCues(data, id), null)
  } finally {
    rmSync(data, { recursive: true, force: true })
  }
})
