// Captures REAL endpoint responses from a running SANDBOX server (see scripts/dev/make_gate_sandbox_v1.py - never the
// production server) into devserver/__tests__/fixtures/contract/, one file per (endpoint, state), plus manifest.json
// saying which state each file stands for. devserver/__tests__/apiContract.test.ts then validates every saved
// response against the frontend schemas, so a backend change that breaks the contract fails in `npm test`.
//
//   node tools/capture-contract.cjs http://localhost:5199
const fs = require('node:fs')
const path = require('node:path')

const BASE = (process.argv[2] || 'http://localhost:5199').replace(/\/$/, '')
const OUT = path.join(__dirname, '..', 'devserver', '__tests__', 'fixtures', 'contract')
const API = `${BASE}/api/rekordbox-review`
if (!/localhost:5199|127\.0\.0\.1:5199/.test(BASE) && !process.env.PHA_CONTRACT_ANY_HOST) {
  console.error('refusing to capture from', BASE, '- only the sandbox server on port 5199 (set PHA_CONTRACT_ANY_HOST=1 to override)')
  process.exit(2)
}
fs.mkdirSync(OUT, { recursive: true })
// start from a clean folder so a renamed/removed fixture never lingers (clearOldFixtures)
for (const n of fs.readdirSync(OUT)) if (n.endsWith('.json')) fs.unlinkSync(path.join(OUT, n))

const manifest = { capturedAt: new Date().toISOString(), source: 'sandbox copy of the real library (C:\\phc\\gate)', fixtures: [] }
const slug = (s) => s.replace(/[^a-zA-Z0-9]+/g, '_').replace(/^_|_$/g, '')

async function call(method, url, body) {
  const res = await fetch(url, { method, headers: body === undefined ? undefined : { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) })
  const text = await res.text()
  let json = null
  try { json = JSON.parse(text) } catch { /* recorded as null + parseError */ }
  return { status: res.status, ok: res.ok, json, parseError: json === null && text !== '' ? text.slice(0, 200) : null }
}

/** Save one response. `schema` names the schema in apiContract.test.ts that must accept it; `state` is the human label. */
function save({ name, state, method, url, request, schema, response, expectOk = true, note }) {
  const file = `${slug(name)}.json`
  fs.writeFileSync(path.join(OUT, file), JSON.stringify({ name, state, method, url: url.replace(BASE, ''), request: request ?? null, schema, httpStatus: response.status, body: response.json, note: note ?? null }, null, 1))
  manifest.fixtures.push({ file, name, state, schema, httpStatus: response.status, expectOk })
  const mark = response.json === null ? 'NOT JSON' : response.ok ? 'ok' : `HTTP ${response.status}`
  console.log(`${mark.padEnd(9)} ${name}  [${state}]`)
}

async function main() {
  // ---- review-list: the whole library, once ----
  const list = await call('GET', `${API}/review-list`)
  if (!list.json || !list.json.tracks) throw new Error('review-list failed: ' + JSON.stringify(list).slice(0, 300))
  save({ name: 'review-list', state: 'whole library (213 tracks: vigente + no importado, with/without decisions)', method: 'GET', url: `${API}/review-list`, schema: 'ReviewList', response: list })
  const tracks = list.json.tracks

  // ---- pick one real track per state from what the library actually has ----
  const pick = (pred, label) => { const t = tracks.find(pred); if (!t) console.log(`  (no real track for: ${label})`); return t }
  const picks = {
    vigente: pick((t) => t.status === 'vigente' && t.inRekordbox && (t.flags || []).length === 0 && t.decision.status === 'approved', 'vigente without doubts, decision approved'),
    vigenteBlocker: pick((t) => t.status === 'vigente' && (t.flags || []).some((f) => f.severity === 'blocker'), 'vigente with a blocker flag'),
    corrected: pick((t) => t.status === 'vigente' && t.decision.status === 'corrected' && Object.keys(t.decision.cue_overrides || {}).length > 0, 'vigente with the user\'s own cue edits'),
    pendingDecision: pick((t) => t.status === 'vigente' && t.decision.status === 'pending', 'vigente, no human decision yet'),
    unifiedPhase: pick((t) => (t.flags || []).some((f) => f.code === 'UNIFIED_PHASE'), 'vigente with a compás/frase doubt (UNIFIED_PHASE)'),
    notImported: pick((t) => t.status === 'no_importado_a_rekordbox', 'not imported into Rekordbox'),
    stale: pick((t) => t.stale === true, 'stale decision'),
  }
  for (const [label, t] of Object.entries(picks)) if (t) console.log(`  ${label}: ${t.key} ${t.name}`)

  const previewStates = [
    ['vigente', picks.vigente, 'vigente, no doubts, decision approved'],
    ['vigente-blocker', picks.vigenteBlocker, 'vigente with a blocker flag'],
    ['corrected', picks.corrected, 'vigente, user edited cues (decision corrected)'],
    ['pending-decision', picks.pendingDecision, 'vigente, no human decision yet'],
    ['unified-phase', picks.unifiedPhase, 'vigente with a compás/frase doubt'],
    ['stale', picks.stale, 'decision stale vs current analysis'],
  ]
  for (const [label, t, state] of previewStates) {
    if (!t) continue
    const r = await call('POST', `${API}/preview`, { key: t.key })
    save({ name: `preview--${label}`, state, method: 'POST', url: `${API}/preview`, request: { key: t.key }, schema: 'ReviewPreview', response: r })
    const q = await call('POST', `${API}/preview`, { key: t.key, quadratures: true })
    save({ name: `preview-quadratures--${label}`, state: `${state}, with "Editar cuadraturas" data`, method: 'POST', url: `${API}/preview`, request: { key: t.key, quadratures: true }, schema: 'ReviewPreview', response: q })
    const w = await call('GET', `${API}/waveform-3band?key=${encodeURIComponent(t.key)}`)
    save({ name: `waveform-3band--${label}`, state, method: 'GET', url: `${API}/waveform-3band?key=${encodeURIComponent(t.key)}`, schema: 'ThreeBandWaveform', response: w })
    const dp = await call('GET', `${API}/delete-preview?key=${encodeURIComponent(t.key)}`)
    save({ name: `delete-preview--${label}`, state, method: 'GET', url: `${API}/delete-preview?key=${encodeURIComponent(t.key)}`, schema: 'DeletePreview', response: dp, expectOk: dp.ok })
  }
  if (picks.notImported) {
    const t = picks.notImported
    const r = await call('POST', `${API}/preview`, { key: t.key })
    save({ name: 'preview--not-imported', state: 'not imported into Rekordbox', method: 'POST', url: `${API}/preview`, request: { key: t.key }, schema: 'ReviewPreview', response: r, expectOk: false })
    const w = await call('GET', `${API}/waveform-3band?key=${encodeURIComponent(t.key)}`)
    save({ name: 'waveform-3band--not-imported', state: 'not imported into Rekordbox', method: 'GET', url: `${API}/waveform-3band?key=${encodeURIComponent(t.key)}`, schema: 'ThreeBandWaveform', response: w, expectOk: false })
  }
  // batch preview
  const keys = tracks.filter((t) => t.status === 'vigente').slice(0, 3).map((t) => t.key)
  save({ name: 'preview-batch', state: '3 vigente tracks', method: 'POST', url: `${API}/preview`, request: { keys }, schema: 'BatchPreview', response: await call('POST', `${API}/preview`, { keys }) })
  save({ name: 'delete-preview-batch', state: '3 vigente tracks (read-only)', method: 'POST', url: `${API}/delete-preview-batch`, request: { keys }, schema: 'BatchDeletePreview', response: await call('POST', `${API}/delete-preview-batch`, { keys }) })

  // ---- the Dudas list: every kind, mixed ----
  save({ name: 'question-list', state: 'all open Dudas: voz + frase + compás + cue_conflict', method: 'GET', url: `${API}/question-list`, schema: 'DudasList', response: await call('GET', `${API}/question-list`) })

  // ---- reads ----
  for (const [name, p, schema, state] of [
    ['health', 'health', 'Health', 'sandbox health check'],
    ['status', 'status', 'Status', 'Rekordbox closed'],
    ['library-list', 'library-list', 'LibraryList', 'user libraries + assignments'],
    ['unanalyzed-tracks', 'unanalyzed-tracks', 'Unanalyzed', 'tracks in Rekordbox PHA has not analyzed'],
    ['playlist-folders', 'playlist-folders', 'PlaylistFolders', 'Rekordbox closed -> readable'],
    ['playlists', 'playlists', 'RealPlaylists', 'Rekordbox closed -> readable'],
    ['playlist-view', 'playlist-view', 'PlaylistView', 'Rekordbox tree and collection'],
  ]) save({ name, state, method: 'GET', url: `${API}/${p}`, schema, response: await call('GET', `${API}/${p}`) })

  // ---- Node-side endpoints ----
  const node = [
    ['tracks', '/api/tracks', 'TrackList', 'registry summaries'],
    ['trainer-eligible', '/api/tracks/trainer-eligible', 'TrainerEligible', 'Mix Trainer pool'],
    ['pha-analysis-queue', '/api/pha-analysis/queue', 'AnalysisQueue', 'analysis queue (idle)'],
    ['send-queue', '/api/tracks/send-queue', 'SendQueue', 'send-to-Rekordbox queue (idle)'],
    ['analyzed-poll-status', '/api/tracks/analyzed-poll-status', 'AnalyzedPoll', 'poller counter'],
    ['library-backfill-status', '/api/library-backfill/status', 'BackfillJob', 'backfill job (idle)'],
    ['bandcamp-config', '/api/bandcamp-proxy/config', 'LocalConfig', 'local config (sandbox, fresh)'],
    ['bandcamp-subsonic-status', '/api/bandcamp-proxy/subsonic/status', 'SubsonicStatus', 'Subsonic not configured in the sandbox'],
    ['bandcamp-playlists', '/api/bandcamp-proxy/playlists', 'DownloadPlaylistState', 'download playlists'],
    ['discover-discarded', '/api/discover/discarded', 'DiscardedList', 'discarded releases'],
    ['bandcamp-library-scan', '/api/bandcamp-proxy/library-scan', 'LibraryScan', 'New Official Library scan'],
  ]
  for (const [name, p, schema, state] of node) save({ name, state, method: 'GET', url: `${BASE}${p}`, schema, response: await call('GET', `${BASE}${p}`) })
  const tl = await call('GET', `${BASE}/api/tracks`)
  const reg = tl.json && tl.json.tracks ? tl.json.tracks : []
  const analyzed = reg.find((t) => t.analysisStatus === 'READY')
  const notAnalyzed = reg.find((t) => t.analysisStatus !== 'READY')
  const byStatus = {}
  for (const t of reg) byStatus[t.analysisStatus] = (byStatus[t.analysisStatus] || 0) + 1
  console.log('  registry analysisStatus distribution:', byStatus)
  for (const [label, t, state] of [['analyzed', analyzed, 'registry track, analysis READY'], ['not-analyzed', notAnalyzed, 'registry track not analyzed yet (pendiente de análisis)']]) {
    if (!t) { console.log(`  (no registry track for: ${state})`); continue }
    save({ name: `prepare--${label}`, state, method: 'GET', url: `${BASE}/api/tracks/${t.registryTrackId}/prepare`, schema: 'PrepareStatus', response: await call('GET', `${BASE}/api/tracks/${t.registryTrackId}/prepare`) })
    save({ name: `by-path--${label}`, state, method: 'GET', url: `${BASE}/api/tracks/by-path?path=${encodeURIComponent(t.audioPath)}`, schema: 'ByPath', response: await call('GET', `${BASE}/api/tracks/by-path?path=${encodeURIComponent(t.audioPath)}`) })
    save({ name: `remove-preview--${label}`, state, method: 'GET', url: `${BASE}/api/tracks/${t.registryTrackId}/remove-preview`, schema: 'RemovePreview', response: await call('GET', `${BASE}/api/tracks/${t.registryTrackId}/remove-preview`) })
  }
  const aid = analyzed && analyzed.analysisTrackId ? analyzed.analysisTrackId : null
  if (aid) {
    save({ name: 'section-ground-truth', state: 'analyzed track', method: 'GET', url: `${BASE}/api/pha-analysis/section-ground-truth?trackId=${aid}`, schema: 'SectionGroundTruthGet', response: await call('GET', `${BASE}/api/pha-analysis/section-ground-truth?trackId=${aid}`) })
    save({ name: 'memory-cues', state: 'analyzed track', method: 'GET', url: `${BASE}/api/pha-analysis/memory-cues?trackId=${aid}`, schema: 'MemoryCues', response: await call('GET', `${BASE}/api/pha-analysis/memory-cues?trackId=${aid}`) })
  }

  await statesSection(tracks)

  fs.writeFileSync(path.join(OUT, 'manifest.json'), JSON.stringify(manifest, null, 1))
  console.log(`\n${manifest.fixtures.length} fixtures written to ${path.relative(process.cwd(), OUT)}`)
}
// ----------------------------------------------------------------------------------------------- state coverage
// (spliced into tools/capture-contract.cjs by .qg/apply_capture_states.cjs)
const { spawnSync } = require('node:child_process')
const SANDBOX = 'C:\\phc\\gate'
const PY = path.join(__dirname, '..', '..', '.venv-rekordbox-audit', 'Scripts', 'python.exe')
const readJson = (p) => JSON.parse(fs.readFileSync(p, 'utf8'))
function fabricate(...args) {
  const r = spawnSync(PY, [path.join(SANDBOX, 'scripts', 'dev', 'fabricate_gate_states_v1.py'), ...args], { env: { ...process.env, APPDATA: path.join(SANDBOX, 'appdata') }, encoding: 'utf8' })
  const out = (r.stdout || '').trim().split('\n').pop() || ''
  let j = null
  try { j = JSON.parse(out) } catch { /* keep null */ }
  if (!j || j.ok === false) throw new Error('fabricate ' + args.join(' ') + ' failed: ' + (r.stdout || '') + (r.stderr || ''))
  return j
}
function saveEntry(name, state, entry) {
  const file = slug(name) + '.json'
  fs.writeFileSync(path.join(OUT, file), JSON.stringify({ name, state, method: 'GET', url: '/api/rekordbox-review/review-list (one entry)', request: null, schema: 'ReviewEntry', httpStatus: 200, body: entry, note: null }, null, 1))
  manifest.fixtures.push({ file, name, state, schema: 'ReviewEntry', httpStatus: 200, expectOk: true })
  console.log('ok        ' + name + '  [' + state + ']')
}
const stateTracks = {}

async function statesSection(tracks) {
  console.log('\n--- state coverage ---')
  const plans = path.join(SANDBOX, 'data', 'harm_plans')
  const planOf = (cid) => { try { return readJson(path.join(plans, cid + '.json')) } catch { return null } }
  const vigentes = tracks.filter((t) => t.status === 'vigente' && t.inRekordbox)
  const qs = (await call('GET', API + '/question-list')).json.questions
  const refresh = async () => (await call('GET', API + '/review-list')).json.tracks
  const entryOf = (all, cid) => all.find((t) => t.contentId === cid)

  // 1) with voice: a track that has an open voice question
  const vozQ = qs.find((q) => q.kind === 'voz')
  const vozTrack = vozQ && vigentes.find((t) => t.contentId === vozQ.contentId)
  // 2) compressed (cue_plan): a vigente track whose plan was compressed to fit the 10-cue limit
  const compressed = vigentes.find((t) => { const p = planOf(t.contentId); return p && p.plan && p.plan.harm_compressed })
  // 3) the user's own Rekordbox cues kept: scan previews for manualCues > 0
  // the real library has no track with the user's own memory cues, so one is fabricated on the sandbox master.db COPY
  let kept = vigentes.find((t) => !t.stale && t.decision.status === 'pending' && t.contentId !== (vozTrack && vozTrack.contentId))
  if (kept) fabricate('usercue', kept.contentId)
  // 4) human decisions: with / without
  const hdDir = path.join(SANDBOX, 'data', 'human_decisions')
  const withHd = new Set(fs.readdirSync(hdDir).filter((n) => n.endsWith('.json') && !n.includes('.bak')).map((n) => n.replace('.json', '')))
  const withDecision = vigentes.find((t) => withHd.has(t.contentId))
  const withoutDecision = vigentes.find((t) => !withHd.has(t.contentId))

  for (const [label, t, state] of [
    ['with-voice', vozTrack, 'vigente track with an open voice question (Dudas: voz)'],
    ['compressed', compressed, 'vigente, plan compressed by cue_plan to fit 10 cues'],
    ['kept-user-cues', kept, "vigente, Rekordbox holds the user's own memory cue (fabricated on the sandbox copy) that PHA keeps"],
    ['with-human-decisions', withDecision, 'vigente, has human decisions (human_decisions/)'],
    ['without-human-decisions', withoutDecision, 'vigente, no human decisions'],
  ]) {
    if (!t) { console.log('  (no real track for: ' + state + ')'); continue }
    stateTracks[label] = t.key
    saveEntry('entry--' + label, state, t)
    const r = await call('POST', API + '/preview', { key: t.key })
    save({ name: 'preview--' + label, state, method: 'POST', url: API + '/preview', request: { key: t.key }, schema: 'ReviewPreview', response: r })
  }

  // 5) fabricated on the sandbox COPY: blocked / pending analysis / no cues
  const donor = ['127128717', '95433704'].find((c) => { const p = planOf(c); return p && p.blocked_info })
  const free = vigentes.filter((t) => !Object.values(stateTracks).includes(t.key) && t.decision.status === 'pending')
  if (donor && free.length >= 3) {
    const [b, u, n] = free
    fabricate('block', b.contentId, donor)
    fabricate('unplan', u.contentId)
    fabricate('nocues', n.contentId)
    const all = await refresh()
    for (const [label, t, state] of [
      ['blocked', b, 'plan BLOQUEADO: compás sin resolver (fabricated on the sandbox copy from a real blocked plan)'],
      ['pending-analysis', u, 'pendiente de reanálisis: no HARM plan (fabricated on the sandbox copy)'],
      ['no-cues', n, 'vigente plan with 0 projected cues (fabricated on the sandbox copy)'],
    ]) {
      const e = entryOf(all, t.contentId)
      saveEntry('entry--' + label, state, e)
      const r = await call('POST', API + '/preview', { key: e.key })
      save({ name: 'preview--' + label, state, method: 'POST', url: API + '/preview', request: { key: e.key }, schema: 'ReviewPreview', response: r })
    }
    save({ name: 'question-list--with-blocked', state: 'Dudas after fabricating a blocked plan (adds a compás question)', method: 'GET', url: API + '/question-list', schema: 'DudasList', response: await call('GET', API + '/question-list') })
  } else console.log('  (could not fabricate blocked / pending / no-cues: donor=' + donor + ' free=' + free.length + ')')

  // 6) just written, then undone - on the sandbox master.db copy
  const fresh = await refresh()
  const writable = fresh.find((t) => t.status === 'vigente' && t.inRekordbox && t.eligible && t.proposedCues > 0)
  if (writable) {
    const pv = await call('POST', API + '/preview', { key: writable.key })
    const hashes = { [writable.key]: pv.json.stateHash }
    const plan = await call('POST', API + '/write', { keys: [writable.key], previewHashes: hashes })
    save({ name: 'write-plan', state: 'dry-run summary before writing (nothing written)', method: 'POST', url: API + '/write', request: { keys: [writable.key], previewHashes: hashes }, schema: 'WritePlan', response: plan })
    const done = await call('POST', API + '/write', { keys: [writable.key], previewHashes: hashes, confirm: true })
    save({ name: 'write-done', state: 'JUST WRITTEN to the sandbox master.db copy', method: 'POST', url: API + '/write', request: { keys: [writable.key], previewHashes: hashes, confirm: true }, schema: 'WriteDone', response: done, expectOk: !!(done.json && done.json.ok) })
    save({ name: 'last-write', state: 'right after a write: what "Deshacer la última escritura" would undo', method: 'GET', url: API + '/last-write', schema: 'LastWrite', response: await call('GET', API + '/last-write') })
    const after = await call('POST', API + '/preview', { key: writable.key })
    save({ name: 'preview--just-written', state: 'just written: Rekordbox now equals the plan (afterStatus NOOP)', method: 'POST', url: API + '/preview', request: { key: writable.key }, schema: 'ReviewPreview', response: after })
    fabricate('undo', writable.contentId)
    const undone = await call('POST', API + '/preview', { key: writable.key })
    save({ name: 'preview--undone', state: 'write UNDONE (Rekordbox restored from the backup)', method: 'POST', url: API + '/preview', request: { key: writable.key }, schema: 'ReviewPreview', response: undone })
    saveEntry('entry--undone', 'write undone', entryOf(await refresh(), writable.contentId))
  } else console.log('  (no eligible track to write in the sandbox)')
}

main().catch((e) => { console.error(e); process.exit(1) })
