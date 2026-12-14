// Tests for reviewGuards.ts (Rekordbox review endpoints: validation, preview
// freshness, write preconditions, error messages). Same manual runner
// convention as the other devserver tests (plain node + assert):
//
//   npx tsc devserver/reviewGuards.ts devserver/__tests__/reviewGuards.test.ts \
//     --outDir <tmpdir> --module commonjs --target es2020 --esModuleInterop --skipLibCheck
//   node <tmpdir>/__tests__/reviewGuards.test.js
//
// No Python, no Rekordbox, no files: runPython is a fake.
import assert from 'node:assert/strict'
import { PreviewRegistry, checkWriteRequest, createReviewHandler, parseAudioClipQuery, parseCueAudioQuery, parseRangeHeader, parseWaveformQuery, validateDecisionBody, type RunPython } from '../reviewGuards'

let passed = 0
async function test(name: string, fn: () => void | Promise<void>) {
  await fn()
  passed++
  console.log(`ok - ${name}`)
}

function makeHandler(responses: Record<string, Record<string, unknown>> = {}) {
  const calls: Array<{ command: string; payload: Record<string, unknown> }> = []
  let clock = 1_000
  const registry = new PreviewRegistry(60_000, () => clock)
  const runPython: RunPython = async (command, payload) => {
    calls.push({ command, payload })
    return responses[command] ?? { ok: true }
  }
  return { handler: createReviewHandler({ runPython, registry }), calls, registry, tick: (ms: number) => (clock += ms) }
}
const q = (s = '') => new URLSearchParams(s)

async function main() {
  await test('registry: fresh / missing / stale hash / expired', () => {
    let t = 0
    const r = new PreviewRegistry(1000, () => t)
    assert.equal(r.check('a', 'h'), 'missing')
    r.record('a', 'h')
    assert.equal(r.check('a', 'h'), 'fresh')
    assert.equal(r.check('a', 'other'), 'stale')
    assert.equal(r.check('a', undefined), 'missing')
    t = 1001
    assert.equal(r.check('a', 'h'), 'stale')
  })

  await test('validateDecisionBody accepts valid and rejects bad decisions in Spanish', () => {
    assert.equal(validateDecisionBody({ status: 'corrected', phase_offset_beats: 3, global_shift: { bars: -2, beats: 0 }, cue_overrides: { '0': { action: 'delete' }, '2': { action: 'move', bars: 1 } } }), null)
    assert.match(validateDecisionBody({ status: 'x' })!, /Estado/)
    assert.match(validateDecisionBody({ phase_offset_beats: 4 })!, /fase/)
    assert.match(validateDecisionBody({ phase_offset_beats: 1.5 })!, /fase/)
    assert.match(validateDecisionBody({ global_shift: { bars: 999 } })!, /corrimiento/)
    assert.match(validateDecisionBody({ cue_overrides: { a: { action: 'delete' } } })!, /inválida/)
    assert.match(validateDecisionBody({ cue_overrides: { '0': { action: 'fly' } } })!, /Acción/)
    assert.match(validateDecisionBody(null)!, /inválida/)
  })

  await test('validateDecisionBody accepts a "pin" cue override (absolute ms, immune to phase/global_shift) and rejects a bad ms', () => {
    assert.equal(validateDecisionBody({ cue_overrides: { '0': { action: 'pin', ms: 4020.5 } } }), null)
    assert.match(validateDecisionBody({ cue_overrides: { '0': { action: 'pin' } } })!, /Fijar/)
    assert.match(validateDecisionBody({ cue_overrides: { '0': { action: 'pin', ms: -1 } } })!, /Fijar/)
    assert.match(validateDecisionBody({ cue_overrides: { '0': { action: 'pin', ms: '3000' } } })!, /Fijar/)
  })

  await test('checkWriteRequest: needs keys, safe keys, and a fresh matching preview', () => {
    const r = new PreviewRegistry(1000, () => 0)
    assert.equal((checkWriteRequest({}, r) as { error: string }).error, 'NOTHING_TO_WRITE')
    assert.equal((checkWriteRequest({ keys: ['../x'] }, r) as { error: string }).error, 'BAD_KEY')
    assert.equal((checkWriteRequest({ keys: ['1'], previewHashes: {} }, r) as { error: string }).error, 'PREVIEW_REQUIRED')
    r.record('1', 'h1')
    assert.equal((checkWriteRequest({ keys: ['1'], previewHashes: { '1': 'zzz' } }, r) as { error: string }).error, 'PREVIEW_STALE')
    const ok = checkWriteRequest({ keys: ['1'], previewHashes: { '1': 'h1' } }, r)
    assert.equal(ok.ok, true)
  })

  await test('write is refused (and Python never called) without a preview', async () => {
    const { handler, calls } = makeHandler()
    const res = await handler.handle('POST', '/api/rekordbox-review/write', q(), { keys: ['165172491'] })
    assert.equal(res!.status, 409)
    assert.match(String(res!.body.message), /vista previa/)
    assert.equal(calls.length, 0)
  })

  await test('preview records the state hash; write then passes the plan fingerprints to Python', async () => {
    const { handler, calls } = makeHandler({ preview: { ok: true, key: '7', stateHash: 'abc' }, write: { ok: true, tracksWritten: 1 } })
    const prev = await handler.handle('POST', '/api/rekordbox-review/preview', q(), { key: '7' })
    assert.equal(prev!.status, 200)
    const w = await handler.handle('POST', '/api/rekordbox-review/write', q(), { keys: ['7'], previewHashes: { '7': 'abc' } })
    assert.equal(w!.status, 200)
    const call = calls.find((c) => c.command === 'write')!
    assert.deepEqual(call.payload, { keys: ['7'], planFingerprints: { '7': 'abc' } })
  })

  await test('preview: `quadratures` reaches Python only when it is exactly true; otherwise the payload is the one it always was', async () => {
    const { handler, calls } = makeHandler({ preview: { ok: true, key: '7', stateHash: 'abc' } })
    const decision = { status: 'corrected', phase_offset_beats: 1, global_shift: { bars: 0, beats: 0 }, cue_overrides: {} }
    await handler.handle('POST', '/api/rekordbox-review/preview', q(), { key: '7', decision })
    await handler.handle('POST', '/api/rekordbox-review/preview', q(), { key: '7', decision, quadratures: false })
    await handler.handle('POST', '/api/rekordbox-review/preview', q(), { key: '7', decision, quadratures: 'yes' })
    await handler.handle('POST', '/api/rekordbox-review/preview', q(), { key: '7', decision, quadratures: true })
    const payloads = calls.filter((c) => c.command === 'preview').map((c) => c.payload)
    assert.deepEqual(payloads.slice(0, 3), [{ key: '7', decision }, { key: '7', decision }, { key: '7', decision }])
    assert.deepEqual(Object.keys(payloads[0]!), ['key', 'decision'])
    assert.deepEqual(payloads[3], { key: '7', decision, quadratures: true })
  })

  await test('a preview that no longer matches the state is stale (409)', async () => {
    const { handler, calls } = makeHandler({ preview: { ok: true, key: '7', stateHash: 'abc' } })
    await handler.handle('POST', '/api/rekordbox-review/preview', q(), { key: '7' })
    const w = await handler.handle('POST', '/api/rekordbox-review/write', q(), { keys: ['7'], previewHashes: { '7': 'DIFFERENT' } })
    assert.equal(w!.status, 409)
    assert.match(String(w!.body.message), /vieja/)
    assert.equal(calls.filter((c) => c.command === 'write').length, 0)
  })

  await test('preview expires after the TTL', async () => {
    const { handler, tick } = makeHandler({ preview: { ok: true, key: '7', stateHash: 'abc' } })
    await handler.handle('POST', '/api/rekordbox-review/preview', q(), { key: '7' })
    tick(61_000)
    const w = await handler.handle('POST', '/api/rekordbox-review/write', q(), { keys: ['7'], previewHashes: { '7': 'abc' } })
    assert.equal(w!.status, 409)
  })

  await test('batch preview records every track hash', async () => {
    const { handler, registry } = makeHandler({ preview: { ok: true, tracks: [{ key: '1', stateHash: 'a' }, { key: '2', stateHash: 'b' }] } })
    await handler.handle('POST', '/api/rekordbox-review/preview', q(), { keys: ['1', '2'] })
    assert.equal(registry.check('1', 'a'), 'fresh')
    assert.equal(registry.check('2', 'b'), 'fresh')
  })

  await test('Python errors become plain-Spanish messages with the right status', async () => {
    const { handler } = makeHandler({
      write: { ok: false, error: 'REKORDBOX_OPEN', message: 'Cerrá Rekordbox para escribir.' },
      decision: { ok: false, error: 'NOT_IN_REKORDBOX', message: 'Importá el track en Rekordbox y esperá a que analice antes de decidir.' },
      status: { ok: false, error: 'UNKNOWN_TRACK', message: 'No conozco ese track.' },
      'review-list': { ok: false, error: 'INTERNAL', message: 'Error interno: x' },
    })
    handler.registry.record('5', 'h')
    const w = await handler.handle('POST', '/api/rekordbox-review/write', q(), { keys: ['5'], previewHashes: { '5': 'h' } })
    assert.equal(w!.status, 409)
    assert.equal(w!.body.message, 'Cerrá Rekordbox para escribir.')
    const d = await handler.handle('POST', '/api/rekordbox-review/decision', q(), { kind: 'cue_delete', key: '5', seconds: 12 })
    assert.equal(d!.status, 409)
    assert.match(String(d!.body.message), /Importá el track/)
    assert.equal((await handler.handle('GET', '/api/rekordbox-review/status', q('trackId=zzz'), null))!.status, 404)
    assert.equal((await handler.handle('GET', '/api/rekordbox-review/review-list', q(), null))!.status, 500)
  })

  await test('blocked batch (all-or-nothing) is relayed as 409', async () => {
    const { handler } = makeHandler({ write: { ok: false, error: 'BLOCKED', message: 'No se escribió nada: Falta tu aprobación.' } })
    handler.registry.record('5', 'h')
    const w = await handler.handle('POST', '/api/rekordbox-review/write', q(), { keys: ['5'], previewHashes: { '5': 'h' } })
    assert.equal(w!.status, 409)
    assert.match(String(w!.body.message), /No se escribió nada/)
  })

  await test('unconfirmed persistence is never reported as success', async () => {
    const msg = 'No se pudo confirmar que quedó guardado en Rekordbox. Tenés una copia de seguridad en: X'
    const { handler } = makeHandler({ write: { ok: false, error: 'PERSISTENCE_UNCONFIRMED', message: msg } })
    handler.registry.record('5', 'h')
    const w = await handler.handle('POST', '/api/rekordbox-review/write', q(), { keys: ['5'], previewHashes: { '5': 'h' } })
    assert.equal(w!.body.ok, false)
    assert.notEqual(w!.status, 200)
    assert.match(String(w!.body.message), /No se pudo confirmar que quedó guardado en Rekordbox/)
  })

  await test('decision: every kind the frontend sends is validated, forwarded field by field, and unknown kinds are refused', async () => {
    const { handler, calls } = makeHandler({ decision: { ok: true } })
    const post = (body: Record<string, unknown>) => handler.handle('POST', '/api/rekordbox-review/decision', q(), body)
    assert.equal((await post({ kind: 'cue_delete', key: '1', seconds: 204.6 }))!.status, 200)
    assert.equal((await post({ kind: 'cue_undelete', contentId: '1', decisionId: 'abc123' }))!.status, 200)
    assert.equal((await post({ kind: 'compas', contentId: '123', barResidue: 1 }))!.status, 200)
    assert.equal((await post({ kind: 'frase', contentId: '123', phraseResidue: 2 }))!.status, 200)
    assert.equal((await post({ kind: 'voz', contentId: '123', startSeconds: 1.5, endSeconds: 9, answer: 'si' }))!.status, 200)
    assert.equal((await post({ kind: 'seccion', contentId: '123', tipo: 'intro_buildup', answer: 'marcado', seconds: 30 }))!.status, 200)
    assert.deepEqual(calls.map((c) => c.payload.kind), ['cue_delete', 'cue_undelete', 'compas', 'frase', 'voz', 'seccion'])
    // "Quitar" / "Devolver" send a position and an id, and recalculate at once
    assert.deepEqual(calls[0]!.payload, { kind: 'cue_delete', key: '1', seconds: 204.6, recompute: true })
    assert.deepEqual(calls[1]!.payload, { kind: 'cue_undelete', contentId: '1', decisionId: 'abc123', recompute: true })
    // answering a question recalculates that track right away: the server adds `recompute`, the client cannot
    assert.deepEqual(calls[2]!.payload, { kind: 'compas', contentId: '123', barResidue: 1, recompute: true })
    assert.deepEqual(calls[3]!.payload, { kind: 'frase', contentId: '123', phraseResidue: 2, recompute: true })
    assert.equal((await post({ kind: 'compas', contentId: '123', barResidue: 1, recompute: false }))!.status, 200)
    assert.equal(calls[calls.length - 1]!.payload.recompute, true)
    // "No se puede saber" - closes compás / frase / voz with the conservative default, no residue needed
    for (const k of ['compas', 'frase']) {
      assert.equal((await post({ kind: k, contentId: '123', answer: 'no_se_puede' }))!.status, 200)
      assert.deepEqual(calls[calls.length - 1]!.payload, { kind: k, contentId: '123', answer: 'no_se_puede', recompute: true })
    }
    assert.equal((await post({ kind: 'voz', contentId: '123', startSeconds: 1, endSeconds: 2, answer: 'no_se_puede' }))!.status, 200)
    const before = calls.length
    // bad inputs never reach Python
    assert.equal((await post({ kind: 'cue_delete', key: '1' }))!.status, 400)
    assert.equal((await post({ kind: 'cue_delete', key: '../x', seconds: 1 }))!.status, 400)
    assert.equal((await post({ kind: 'cue_undelete', contentId: '1' }))!.status, 400)
    assert.equal((await post({ kind: 'cue', key: '1', decision: {} }))!.status, 400) // the index-based cue edit is gone
    assert.equal((await post({ kind: 'compas', contentId: '../x', barResidue: 1 }))!.status, 400)
    assert.equal((await post({ kind: 'compas', contentId: '123', barResidue: 'a' }))!.status, 400)
    assert.equal((await post({ kind: 'voz', contentId: '123', startSeconds: 5, endSeconds: 2, answer: 'si' }))!.status, 400)
    assert.equal((await post({ kind: 'voz', contentId: '123', startSeconds: 1, endSeconds: 2, answer: 'no_se' }))!.status, 400)
    assert.equal((await post({ kind: 'seccion', contentId: '123', tipo: 'nope', answer: 'marcado' }))!.status, 400)
    assert.equal((await post({ action: 'save', key: '1', decision: {} }))!.status, 400) // the old action-style body is gone
    assert.equal((await post({ kind: 'nuke', key: '1' }))!.status, 400)
    assert.equal(calls.length, before)
  })

  await test('decision: the cue-conflict answer and the 4 energy sections saved together are validated and always recalculate at once', async () => {
    const { handler, calls } = makeHandler({ decision: { ok: true } })
    const post = (body: Record<string, unknown>) => handler.handle('POST', '/api/rekordbox-review/decision', q(), body)
    assert.equal((await post({ kind: 'cue_conflict', contentId: '123', humanTime: 247.8, answer: 'mantener_borrado' }))!.status, 200)
    assert.deepEqual(calls[0]!.payload, { kind: 'cue_conflict', contentId: '123', humanTime: 247.8, answer: 'mantener_borrado', recompute: true })
    assert.equal((await post({ kind: 'cue_conflict', contentId: '123', humanTime: 1, answer: 'aceptar_nuevo' }))!.status, 200)
    for (const bad of [{ humanTime: 'x', answer: 'aceptar_nuevo' }, { humanTime: 1, answer: 'quizas' }, { answer: 'aceptar_nuevo' }]) {
      assert.equal((await post({ kind: 'cue_conflict', contentId: '123', ...bad }))!.status, 400)
    }
    // adjacent voice stretches answered together: validated, and one request (= one recalculation) for the whole group
    const spans = [{ startSeconds: 10, endSeconds: 26 }, { startSeconds: 26, endSeconds: 42 }]
    assert.equal((await post({ kind: 'voz_grupo', contentId: '123', answer: 'si', spans, junk: 1 }))!.status, 200)
    assert.deepEqual(calls[calls.length - 1]!.payload, { kind: 'voz_grupo', contentId: '123', spans, answer: 'si', recompute: true })
    for (const bad of [{ spans: [], answer: 'si' }, { spans, answer: 'quizas' }, { spans: [{ startSeconds: 5, endSeconds: 5 }], answer: 'no' }, { answer: 'no' }]) {
      assert.equal((await post({ kind: 'voz_grupo', contentId: '123', ...bad }))!.status, 400)
    }
    // «Deshacer»: only the track; the client can never switch the recalculation off
    assert.equal((await post({ kind: 'deshacer', contentId: '123', recompute: false, junk: 1 }))!.status, 200)
    assert.deepEqual(calls[calls.length - 1]!.payload, { kind: 'deshacer', contentId: '123', recompute: true })
    assert.equal((await post({ kind: 'deshacer' }))!.status, 400)
    const items = [
      { tipo: 'intro_buildup', answer: 'marcado', seconds: 32 }, { tipo: 'buildup_main', answer: 'marcado', seconds: 96 },
      { tipo: 'main_builddown', answer: 'no_existe' }, { tipo: 'builddown_outro', answer: 'marcado', seconds: 300 },
    ]
    assert.equal((await post({ kind: 'secciones', contentId: '123', items }))!.status, 200)
    assert.deepEqual(calls[calls.length - 1]!.payload, { kind: 'secciones', contentId: '123', items, recompute: true })
    const before = calls.length
    assert.equal((await post({ kind: 'secciones', contentId: '123', items: items.slice(0, 3) }))!.status, 400) // all four, always
    assert.equal((await post({ kind: 'secciones', contentId: '123', items: [...items.slice(0, 3), items[0]] }))!.status, 400) // no repeated transition
    assert.equal((await post({ kind: 'secciones', contentId: '123', items: [{ ...items[0], seconds: undefined }, ...items.slice(1)] }))!.status, 400) // a mark needs its position
    assert.equal(calls.length, before)
  })

  await test('health check route is a read-only GET relayed to Python', async () => {
    const report = { ok: true, health: { ok: true, ready_to_write: true, checks: [] } }
    const { handler, calls } = makeHandler({ health: report })
    const res = await handler.handle('GET', '/api/rekordbox-review/health', q(), null)
    assert.equal(res!.status, 200)
    assert.deepEqual(res!.body, report)
    assert.deepEqual(calls, [{ command: 'health', payload: {} }])
    assert.equal((await handler.handle('POST', '/api/rekordbox-review/health', q(), {}))!.status, 404) // never a write route
  })

  await test('playlist-folders route is a read-only GET relayed to Python (2026-10-07, Discover "Fase 1" Settings picker)', async () => {
    const report = { ok: true, rekordboxOpen: false, available: true, folders: [{ id: '2435141683', name: 'Todo' }] }
    const { handler, calls } = makeHandler({ 'playlist-folders': report })
    const res = await handler.handle('GET', '/api/rekordbox-review/playlist-folders', q(), null)
    assert.equal(res!.status, 200)
    assert.deepEqual(res!.body, report)
    assert.deepEqual(calls, [{ command: 'playlist-folders', payload: {} }])
  })

  await test('playlists route is a read-only GET relayed to Python (2026-10-07, Discover "Fase 2" point 1 Settings picker)', async () => {
    const report = { ok: true, rekordboxOpen: false, available: true, playlists: [{ id: '1', name: 'Groove', folderId: '2435141683', folderName: 'Todo' }] }
    const { handler, calls } = makeHandler({ playlists: report })
    const res = await handler.handle('GET', '/api/rekordbox-review/playlists', q(), null)
    assert.equal(res!.status, 200)
    assert.deepEqual(res!.body, report)
    assert.deepEqual(calls, [{ command: 'playlists', payload: {} }])
  })

  await test('Python failing to run gives a friendly 500', async () => {
    const handler = createReviewHandler({ runPython: async () => { throw new Error('boom') } })
    const res = await handler.handle('GET', '/api/rekordbox-review/review-list', q(), null)
    assert.equal(res!.status, 500)
    assert.match(String(res!.body.message), /No pude consultar Rekordbox/)
  })

  await test('forget-track: validates the key before Python, and relays STILL_IN_REKORDBOX as 409', async () => {
    const { handler, calls } = makeHandler({ 'forget-track': { ok: false, error: 'STILL_IN_REKORDBOX', message: 'x' } })
    assert.equal((await handler.handle('POST', '/api/rekordbox-review/forget-track', q(), { key: '../evil' }))!.status, 400)
    assert.equal(calls.length, 0)
    const still = await handler.handle('POST', '/api/rekordbox-review/forget-track', q(), { key: '1' })
    assert.equal(still!.status, 409)
    assert.deepEqual(calls[0], { command: 'forget-track', payload: { key: '1' } })
  })

  await test('fix-grid ("Corregí la grilla"): validates contentId before Python and forwards only that', async () => {
    const { handler, calls } = makeHandler({ 'fix-grid': { ok: true, message: 'x' } })
    assert.equal((await handler.handle('POST', '/api/rekordbox-review/fix-grid', q(), {}))!.status, 400)
    assert.equal((await handler.handle('POST', '/api/rekordbox-review/fix-grid', q(), { contentId: '../evil' }))!.status, 400)
    assert.equal(calls.length, 0)
    const ok = await handler.handle('POST', '/api/rekordbox-review/fix-grid', q(), { contentId: '123', extra: 'ignored' })
    assert.equal(ok!.status, 200)
    assert.deepEqual(calls[0], { command: 'fix-grid', payload: { contentId: '123' } })
  })

  await test('delete-preview-batch: needs a non-empty key list, rejects unsafe keys, forwards a valid one', async () => {
    const { handler, calls } = makeHandler({ 'delete-preview-batch': { ok: true, tracks: [], rekordboxOpen: false } })
    assert.equal((await handler.handle('POST', '/api/rekordbox-review/delete-preview-batch', q(), { keys: [] }))!.status, 400)
    assert.equal((await handler.handle('POST', '/api/rekordbox-review/delete-preview-batch', q(), { keys: ['../evil'] }))!.status, 400)
    assert.equal(calls.length, 0)
    const ok = await handler.handle('POST', '/api/rekordbox-review/delete-preview-batch', q(), { keys: ['1', '2'] })
    assert.equal(ok!.status, 200)
    assert.deepEqual(calls[0], { command: 'delete-preview-batch', payload: { keys: ['1', '2'] } })
  })

  await test('delete-batch: needs a valid key list AND confirm:true (Node-side, never reaches Python without it)', async () => {
    const { handler, calls } = makeHandler({ 'delete-batch': { ok: true, tracks: [] } })
    assert.equal((await handler.handle('POST', '/api/rekordbox-review/delete-batch', q(), { keys: ['1'] }))!.status, 400)
    assert.equal((await handler.handle('POST', '/api/rekordbox-review/delete-batch', q(), { keys: [], confirm: true }))!.status, 400)
    assert.equal(calls.length, 0)
    const ok = await handler.handle('POST', '/api/rekordbox-review/delete-batch', q(), { keys: ['1', '2'], confirm: true })
    assert.equal(ok!.status, 200)
    assert.deepEqual(calls[0], { command: 'delete-batch', payload: { keys: ['1', '2'], confirm: true } })
  })

  await test('forget-batch: needs a non-empty valid key list, no confirm required (nothing to lose in Rekordbox)', async () => {
    const { handler, calls } = makeHandler({ 'forget-batch': { ok: true, tracks: [] } })
    assert.equal((await handler.handle('POST', '/api/rekordbox-review/forget-batch', q(), { keys: [] }))!.status, 400)
    const ok = await handler.handle('POST', '/api/rekordbox-review/forget-batch', q(), { keys: ['1', '2'] })
    assert.equal(ok!.status, 200)
    assert.deepEqual(calls[0], { command: 'forget-batch', payload: { keys: ['1', '2'] } })
  })

  await test('unsafe keys and unknown routes are rejected; other paths fall through', async () => {
    const { handler, calls } = makeHandler()
    assert.equal((await handler.handle('POST', '/api/rekordbox-review/preview', q(), { key: '../../etc' }))!.status, 400)
    assert.equal((await handler.handle('GET', '/api/rekordbox-review/status', q('trackId=a/b'), null))!.status, 400)
    assert.equal((await handler.handle('POST', '/api/rekordbox-review/nope', q(), {}))!.status, 404)
    assert.equal((await handler.handle('POST', '/api/rekordbox-review/write', q(), null))!.status, 400)
    assert.equal(await handler.handle('GET', '/api/tracks', q(), null), null)
    assert.equal(calls.length, 0)
  })

  await test('parseAudioClipQuery: valid contentId/quadrature, default and bounded pad', () => {
    const ok = parseAudioClipQuery(q('contentId=113804395&quadrature=18'))
    assert.deepEqual(ok, { ok: true, value: { contentId: '113804395', quadrature: 18, pad: 3, full: false } })
    const withPad = parseAudioClipQuery(q('contentId=113804395&quadrature=18&pad=5'))
    assert.equal((withPad as { value: { pad: number } }).value.pad, 5)
    assert.equal(parseAudioClipQuery(q('contentId=113804395&quadrature=18&pad=99')).ok, false)
    assert.equal(parseAudioClipQuery(q('contentId=113804395&quadrature=18&pad=-1')).ok, false)
  })

  await test('parseAudioClipQuery: full=1 streams the whole track (point 2) - pad is still parsed but the server ignores it in that mode', () => {
    const full = parseAudioClipQuery(q('contentId=113804395&quadrature=18&full=1'))
    assert.deepEqual(full, { ok: true, value: { contentId: '113804395', quadrature: 18, pad: 3, full: true } })
    assert.equal(parseAudioClipQuery(q('contentId=113804395&quadrature=18&full=0')).ok, true)
    assert.equal((parseAudioClipQuery(q('contentId=113804395&quadrature=18&full=0')) as { value: { full: boolean } }).value.full, false)
  })

  await test('parseAudioClipQuery rejects unsafe contentId (no path traversal) and bad quadrature', () => {
    assert.equal(parseAudioClipQuery(q('contentId=../../etc&quadrature=1')).ok, false)
    assert.equal(parseAudioClipQuery(q('contentId=1&quadrature=abc')).ok, false)
    assert.equal(parseAudioClipQuery(q('contentId=1&quadrature=1.5')).ok, false)
    assert.equal(parseAudioClipQuery(q('contentId=1&quadrature=0')).ok, false)
    assert.equal(parseAudioClipQuery(q('contentId=1')).ok, false)
  })

  await test('parseCueAudioQuery: valid key/centerMs, default and bounded pad ("Para revisar" audio player)', () => {
    const ok = parseCueAudioQuery(q('key=1&centerMs=43684'))
    assert.deepEqual(ok, { ok: true, value: { key: '1', centerMs: 43684, pad: 4, full: false } })
    const withPad = parseCueAudioQuery(q('key=1&centerMs=43684&pad=2'))
    assert.equal((withPad as { value: { pad: number } }).value.pad, 2)
    assert.equal(parseCueAudioQuery(q('key=1&centerMs=43684&pad=99')).ok, false)
    assert.equal(parseCueAudioQuery(q('key=1&centerMs=43684&pad=-1')).ok, false)
  })

  await test('parseCueAudioQuery: full=1 streams the whole track ("Escuchar completo" in "Para revisar")', () => {
    const full = parseCueAudioQuery(q('key=1&centerMs=43684&full=1'))
    assert.deepEqual(full, { ok: true, value: { key: '1', centerMs: 43684, pad: 4, full: true } })
    assert.equal((parseCueAudioQuery(q('key=1&centerMs=43684&full=0')) as { value: { full: boolean } }).value.full, false)
  })

  await test('parseRangeHeader: no header -> "none" (serve the whole buffer, 200)', () => {
    assert.equal(parseRangeHeader(undefined, 1000), 'none')
    assert.equal(parseRangeHeader('', 1000), 'none')
    assert.equal(parseRangeHeader('bogus', 1000), 'none')
  })

  await test('parseRangeHeader: a normal bytes=start-end range within bounds', () => {
    assert.deepEqual(parseRangeHeader('bytes=0-99', 1000), { start: 0, end: 99 })
    assert.deepEqual(parseRangeHeader('bytes=500-599', 1000), { start: 500, end: 599 })
  })

  await test('parseRangeHeader: an open-ended range (bytes=500-) clamps to the last byte, not rejected', () => {
    assert.deepEqual(parseRangeHeader('bytes=500-', 1000), { start: 500, end: 999 })
  })

  await test('parseRangeHeader: an end past the buffer clamps down instead of overflowing', () => {
    assert.deepEqual(parseRangeHeader('bytes=990-999999', 1000), { start: 990, end: 999 })
  })

  await test('parseRangeHeader: unsatisfiable when start is past the end of the buffer, or the buffer is empty', () => {
    assert.equal(parseRangeHeader('bytes=1000-1010', 1000), 'unsatisfiable')
    assert.equal(parseRangeHeader('bytes=0-99', 0), 'unsatisfiable')
  })

  await test('parseCueAudioQuery rejects unsafe key (no path traversal) and bad centerMs', () => {
    assert.equal(parseCueAudioQuery(q('key=../../etc&centerMs=0')).ok, false)
    assert.equal(parseCueAudioQuery(q('key=1&centerMs=abc')).ok, false)
    assert.equal(parseCueAudioQuery(q('key=1&centerMs=-5')).ok, false)
    assert.equal(parseCueAudioQuery(q('key=1&centerMs=999999999999')).ok, false)
    assert.equal(parseCueAudioQuery(q('key=1')).ok, false)
    assert.equal(parseCueAudioQuery(q('key=1&centerMs=0')).ok, true) // a cue right at the start of the track is valid
  })

  await test('parseWaveformQuery: valid key, safe-key validation only ("Para revisar" real waveform)', () => {
    assert.deepEqual(parseWaveformQuery(q('key=1')), { ok: true, value: { key: '1' } })
    assert.equal(parseWaveformQuery(q('key=../../etc')).ok, false)
    assert.equal(parseWaveformQuery(q('')).ok, false)
  })

  // ---- "Eliminar track" (delete-preview / delete) -----------------------------------------------------------
  await test('GET delete-preview validates the key and forwards it read-only, applying no changes', async () => {
    const { handler, calls } = makeHandler({ 'delete-preview': { ok: true, key: '1', contentId: '1', title: 'X', path: 'p', playlists: [], cueCount: 0, cascadeCounts: {}, hasDecision: false, hasVocalAnswers: false, inTrackRegistry: false, rekordboxOpen: false } })
    const bad = await handler.handle('GET', '/api/rekordbox-review/delete-preview', q('key=../../etc'), null)
    assert.equal(bad!.status, 400)
    const ok = await handler.handle('GET', '/api/rekordbox-review/delete-preview', q('key=1'), null)
    assert.equal(ok!.status, 200)
    assert.deepEqual(calls, [{ command: 'delete-preview', payload: { key: '1' } }])
  })

  await test('GET waveform-3band validates the key and forwards it read-only - real Rekordbox PWV6/PWV7, no audio decode', async () => {
    const { handler, calls } = makeHandler({ 'waveform-3band': { ok: true, available: true, resolutionHz: 150, durationSeconds: 200, detail: { low: [], mid: [], high: [] }, preview: { low: [], mid: [], high: [] } } })
    const bad = await handler.handle('GET', '/api/rekordbox-review/waveform-3band', q('key=../../etc'), null)
    assert.equal(bad!.status, 400)
    const ok = await handler.handle('GET', '/api/rekordbox-review/waveform-3band', q('key=1'), null)
    assert.equal(ok!.status, 200)
    assert.deepEqual(calls, [{ command: 'waveform-3band', payload: { key: '1' } }])
  })

  await test('GET waveform-3band relays available:false as an ordinary 200 (not an error) - no analysis yet is not a failure', async () => {
    const { handler } = makeHandler({ 'waveform-3band': { ok: true, available: false } })
    const res = await handler.handle('GET', '/api/rekordbox-review/waveform-3band', q('key=1'), null)
    assert.equal(res!.status, 200)
    assert.equal((res!.body as { available: boolean }).available, false)
  })

  await test('POST delete refuses without confirm:true - never even reaches Python without it', async () => {
    const { handler, calls } = makeHandler({ delete: { ok: true, key: '1' } })
    const missing = await handler.handle('POST', '/api/rekordbox-review/delete', q(), { key: '1' })
    assert.equal(missing!.status, 400)
    assert.equal((missing!.body as { error: string }).error, 'CONFIRM_REQUIRED')
    const falsy = await handler.handle('POST', '/api/rekordbox-review/delete', q(), { key: '1', confirm: false })
    assert.equal(falsy!.status, 400)
    assert.equal(calls.length, 0) // Python was never called for either
  })

  await test('POST delete validates the key and forwards confirm:true once both are present', async () => {
    const { handler, calls } = makeHandler({ delete: { ok: true, key: '1', db: {}, audio: {}, sidecars: {} } })
    const badKey = await handler.handle('POST', '/api/rekordbox-review/delete', q(), { key: '../x', confirm: true })
    assert.equal(badKey!.status, 400)
    assert.equal(calls.length, 0)
    const ok = await handler.handle('POST', '/api/rekordbox-review/delete', q(), { key: '1', confirm: true })
    assert.equal(ok!.status, 200)
    assert.deepEqual(calls, [{ command: 'delete', payload: { key: '1', confirm: true } }])
  })

  console.log(`\n${passed} tests passed`)
}

main().catch((e) => {
  console.error(e)
  process.exit(1)
})
