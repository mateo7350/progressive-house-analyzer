// Tests for src/prepare/reviewLogic.ts (pure logic of the "Para revisar" UI:
// chips/filters, draft editing, the write-button rule, timeline geometry).
// Same manual runner convention as the other devserver tests:
//
//   npx tsc devserver/__tests__/reviewLogic.test.ts --outDir <tmpdir> --module commonjs \
//     --target es2020 --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/devserver/__tests__/reviewLogic.test.js
import assert from 'node:assert/strict'
import {
  NO_CHANGE_MESSAGE, REASON_ORDER, categoryOf, openKinds, questionIndex, staleApprovalNote, type QuestionIndex, type DudaKind, audibleMarker, barBeatInBar, barPulseLabel, barPulseShort, batchDeleteConfirmPhrase, canApproveEntry, canConfirmBatchDelete, canConfirmBatchForget, canConfirmDelete, canConfirmForget, cdjDetailDragMs, cdjDetailMsAtX, changeSummary, changeText, hasCueDoubts, phraseLabel, reasonLabel, batchWritable, chipsFor, cleanPending, countByReason,
  failureLines, libraryCounts, splitBatchTargets, ALL_LIBRARIES, UNASSIGNED_LIBRARY, filterByLibrary, cueSectionSpans, succeededKeys, toggleKeySelection, unassignedCount,
  cueClipDuration, cueClipStartSeconds, cueClipUrl, cueComparison, cueMarkers, cueMarkersWithTrimDimming, cueOverrideLabel, DEFAULT_BATCH_DELETE_DIALOG_STATE, DEFAULT_BATCH_FORGET_DIALOG_STATE, DEFAULT_DELETE_DIALOG_STATE, DEFAULT_FORGET_DIALOG_STATE, defaultDraft, deleteConsequences, draftFromEntry, initialDraftFor, staleDecisionSummary,
  draftToPayload, filterEntries, findEntryByContentId, findEntryByPath, firstCueMs, globalShiftText, gridMarkers, hasCorrections, isDirty, jumpByPulses, mmSs, moveCue, overlayMemoryCueStatus, overviewMsAtFrac, phaseSentence, questionContentId, resetCue,
  setPhase, shiftAll, shiftText, suggestedCueTrim, toggleDeleteCue, toThreeBandWaveform, triggerMarker, writeState,
  SECTION_GREY, SECTION_TRANSITIONS, barAtMs, closeMarkWarning, emptySectionDraft, sectionBands, sectionDraftFromSaved, sectionLandedMessage, sectionOrderErrors, sectionsComplete, sectionsHaveOrderError, snapMark, type SectionDraft,
  type DeletePreview, type PreviewCue, type ReviewEntry, type ReviewFlag, type ReviewPreview, type WaveformPeaks,
} from '../../src/prepare/reviewLogic'
import { AVISO_CODES, AVISO_META, QUEUE_KINDS, avisoOf, isReadyToWrite, zoneCounts, type DudaQuestion } from '../../src/prepare/reviewLogic'
import { oldCuesStayWarning, saveBlockReason, withPendingApprovals, startHereDraft, vocalChangeDiff, writeMark, writeState as writeStateFn } from '../../src/prepare/reviewLogic'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed++
  console.log(`ok - ${name}`)
}

const flag = (code: string, severity: 'blocker' | 'review' = 'review'): ReviewFlag => ({ code, severity, reason_es: `motivo ${code}`, data: {} })

function entry(over: Partial<ReviewEntry> = {}): ReviewEntry {
  const flags = over.flags ?? []
  return {
    key: '1', contentId: '1', trackId: null, source: 'old', name: 'Track A', path: 'C:/Music/A.wav', proposedCues: 5, status: 'vigente', flags,
    summary: { blockers: flags.filter((f) => f.severity === 'blocker').map((f) => f.code), reviews: flags.filter((f) => f.severity === 'review').map((f) => f.code), auto_eligible: flags.length === 0, doubt_score: 0 },
    decision: { status: 'pending', phase_offset_beats: 0, global_shift: { bars: 0, beats: 0 }, cue_overrides: {} },
    stale: false, eligible: false, eligibilityReason: '', inRekordbox: true, hasGrid: true, dbMatchesDecision: null, stateHash: 'h1', ...over,
  }
}

function preview(e: ReviewEntry, over: Partial<ReviewPreview> = {}): ReviewPreview {
  return { ...e, after: [], proposal: [], afterStatus: 'OK', afterReasons: [], afterWarnings: [], currentInRekordbox: [], phases: {}, firstAudible: null, analyzerBeat1: null, bar1Ms: null, grid: [], firstAudibleMs: null, manualCues: 0, rekordboxOpen: false, ...over }
}

const approved = { status: 'approved' as const, phase_offset_beats: 0, global_shift: { bars: 0, beats: 0 }, cue_overrides: {} }

test('questionContentId: a "new" track always uses pha_<trackId>, even once entry.contentId becomes the real Rekordbox id after import (2026-10-08 bug fix - vocal/melody/rhythm questions never migrate off their pipeline key)', () => {
  assert.equal(questionContentId(entry({ source: 'new', trackId: 'abc123', contentId: null })), 'pha_abc123') // not yet imported
  assert.equal(questionContentId(entry({ source: 'new', trackId: 'abc123', contentId: '248938279' })), 'pha_abc123') // imported: contentId switched, questions did not
  assert.equal(questionContentId(entry({ source: 'new', trackId: null, contentId: null })), null)
  assert.equal(questionContentId(entry({ source: 'old', trackId: null, contentId: '58573656' })), '58573656') // old tracks: always the real id, unaffected
  assert.equal(questionContentId(entry({ source: 'dev', trackId: null, contentId: 'dev1' })), 'dev1')
})

test('mmSs: matches review_flags.py\'s own _mm_ss exactly (truncated whole seconds, not rounded)', () => {
  assert.equal(mmSs(78.7), '1:18')
  assert.equal(mmSs(409.99), '6:49')
  assert.equal(mmSs(59.9), '0:59')
  assert.equal(mmSs(60), '1:00')
  assert.equal(mmSs(5), '0:05')
})

test('chips are plain-language, blockers and doubts keep their severity, ordered by relevance', () => {
  const e = entry({ flags: [flag('ARC_LOW_BAND_FALLBACK'), flag('NO_GRID', 'blocker'), flag('UNIFIED_PHASE')] })
  const chips = chipsFor(e)
  assert.deepEqual(chips.map((c) => c.label), ['Sin grilla', 'Compás/frase', 'Color por banda grave'])
  assert.equal(chips[0]!.severity, 'blocker')
  assert.match(chips[1]!.title, /motivo/)
})

test('hasCueDoubts: a flag or a stale decision means the cues need a look; nothing flagged means nothing to do', () => {
  assert.equal(hasCueDoubts(entry({ flags: [] })), false)
  assert.equal(hasCueDoubts(entry({ flags: [flag('OVER_LIMIT')] })), true)
  assert.equal(hasCueDoubts(entry({ flags: [], stale: true })), true)
})

const NONE: QuestionIndex = {}
const withQuestions = (contentId: string, ...kinds: DudaKind[]): QuestionIndex => questionIndex(kinds.map((kind) => ({ contentId, kind })))

test('every track is in exactly ONE category, decided by status + open questions (never by what the other filters missed)', () => {
  const statuses = ['vigente', 'bloqueado', 'desactualizado', 'pendiente_de_reanalisis', 'fallo', 'no_importado_a_rekordbox'] as const
  const all = statuses.map((status) => entry({ key: status, contentId: status, name: status, status, flags: [] }))
  const cats = Object.fromEntries(all.map((e) => [e.key, categoryOf(e, NONE)]))
  assert.deepEqual(cats, { vigente: 'al_dia', bloqueado: 'duda', desactualizado: 'proceso', pendiente_de_reanalisis: 'proceso', fallo: 'error', no_importado_a_rekordbox: 'proceso' })
  // the four review filters partition the list: every track appears in exactly one of them
  const parts = (['TODOS', 'PROCESO', 'ERRORES', 'AL_DIA'] as const).map((f) => filterEntries(all, f, '', NONE).map((e) => e.key))
  assert.deepEqual(parts, [['bloqueado'], ['desactualizado', 'pendiente_de_reanalisis', 'no_importado_a_rekordbox'], ['fallo'], ['vigente']])
  assert.equal(parts.flat().length, all.length)
  // a blocked track has its compás question even before the Dudas list has loaded
  assert.deepEqual(openKinds(all[1] as ReviewEntry, NONE), ['compas'])
})

test('"Con dudas" is ONLY real questions: compás, frase, voz, conflicto de cue - not flags, not old approvals, not stale decisions', () => {
  const asked = entry({ key: 'q', contentId: 'q', name: 'Asked' })
  const flagged = entry({ key: 'f', contentId: 'f', name: 'Flagged', flags: [flag('UNIFIED_PHASE')] })                 // a chip, not a question
  const staleApproval = entry({ key: 's', contentId: 's', name: 'Old approval', stale: true, decision: { ...approved } })    // information, not a doubt
  const qi = withQuestions('q', 'voz', 'cue_conflict')
  assert.deepEqual(filterEntries([asked, flagged, staleApproval], 'TODOS', '', qi).map((e) => e.key), ['q'])
  assert.deepEqual(filterEntries([asked, flagged, staleApproval], 'AL_DIA', '', qi).map((e) => e.key), ['f', 's'])
  // the per-kind filters count tracks that have that kind of question
  assert.deepEqual(filterEntries([asked, flagged], 'Q_voz', '', qi).map((e) => e.key), ['q'])
  assert.deepEqual(filterEntries([asked, flagged], 'Q_compas', '', qi).map((e) => e.key), [])
  // a question answered (gone from the Dudas list) takes the track out of "Con dudas" at once
  assert.deepEqual(filterEntries([asked], 'TODOS', '', NONE).map((e) => e.key), [])
  // the search box narrows any filter
  assert.deepEqual(filterEntries([asked], 'TODOS', 'ask', qi).length, 1)
  assert.deepEqual(filterEntries([asked], 'TODOS', 'zzz', qi).length, 0)
})

test('the writing screen: pending / approved / all writable - and a stale approval is a note on the track, not a filter', () => {
  const approvedNow = entry({ key: 'a', contentId: 'a', name: 'A', decision: { ...approved }, eligible: true })
  const staleOne = entry({ key: 's', contentId: 's', name: 'S', stale: true, decision: { ...approved, decided_at: '2026-09-30T17:12:30+00:00' }, eligible: true })
  const staleNew = entry({ key: 'n', contentId: 'n', name: 'N', stale: true, decision: { ...approved, decided_at: '2026-11-20T10:00:00+00:00' }, eligible: true })
  const unprocessed = entry({ key: 'u', contentId: 'u', name: 'U', status: 'no_importado_a_rekordbox', eligible: false })
  const failed = entry({ key: 'f', contentId: 'f', name: 'F', status: 'fallo', eligible: false })
  const all = [approvedNow, staleOne, staleNew, unprocessed, failed]
  assert.deepEqual(filterEntries(all, 'ESCRIBIBLES', '', NONE).map((e) => e.key), ['a', 's', 'n'], 'nothing to process and nothing failed')
  assert.deepEqual(filterEntries(all, 'APROBADOS', '', NONE).map((e) => e.key), ['a'], 'a stale approval is not a valid approval')
  assert.deepEqual(filterEntries(all, 'PENDIENTES_ESCRIBIR', '', NONE).map((e) => e.key), batchWritable(all).map((e) => e.key))
  assert.equal(staleApprovalNote(approvedNow), null)
  assert.equal(staleApprovalNote(staleOne), 'aprobación anterior al cambio a HARM')
  assert.equal(staleApprovalNote(staleNew), 'aprobación de un plan que cambió')
})

test('«Con dudas» drops a track the moment its question is answered; a pending approval does not change the writable set', () => {
  const d = entry({ key: 'd', contentId: 'd', flags: [flag('OVER_LIMIT')] })
  const saving = withPendingApprovals([d], { d: { name: 'D', status: 'saving', optimisticStatus: 'approved' as const, draft: { ...approved } } })
  assert.equal(saving.find((e) => e.key === 'd')?.eligible, d.eligible, 'never made writable by the optimistic view')
  assert.equal(withPendingApprovals([d], {}).length, 1)
})

test('oldCuesStayWarning: only when 0 cues are proposed AND Rekordbox still has PHA cues from before', () => {
  const cur = [{ ms: 1000, color: 1, comment: 'PHA 100' }, { ms: 9000, color: 2, comment: 'PHA 110' }]
  assert.match(oldCuesStayWarning({ after: [], currentInRekordbox: cur as never }) ?? '', /todavía tiene 2 memory cues de PHA .* NO se van a actualizar ni borrar/)
  assert.equal(oldCuesStayWarning({ after: [], currentInRekordbox: [] }), null, 'never written: nothing to warn about')
  assert.equal(oldCuesStayWarning({ after: [{ ms: 0 }] as never, currentInRekordbox: cur as never }), null, 'it still has cues: they will be written')
  assert.equal(oldCuesStayWarning(null), null)
})

test('an approval still saving or not saved blocks EVERY write to Rekordbox, with a visible reason', () => {
  const pending = (status: 'saving' | 'failed', name = 'Tema A') => ({ name, status, optimisticStatus: 'approved' as const, draft: { ...approved }, message: 'No pude comunicarme con el servidor local.' })
  assert.equal(saveBlockReason({}), null)
  assert.match(saveBlockReason({ a: pending('saving') }) ?? '', /^Esperá: hay una aprobación guardándose/)
  assert.match(saveBlockReason({ a: pending('saving'), b: pending('failed', 'Tema B') }) ?? '', /«Tema B» no se guardó/, 'a failure wins over "still saving"')
  assert.match(saveBlockReason({ a: pending('failed'), b: pending('failed') }) ?? '', /2 aprobaciones no se guardaron/)
  // the same reason disables the single-track write button, even for a track that is otherwise ready to write
  const e = entry({ decision: { ...approved }, eligible: true, stateHash: 'h' })
  const p = preview(e, { stateHash: 'h' })
  assert.equal(writeStateFn({ entry: e, rekordboxOpen: false, dirty: false, preview: p, writing: false }).enabled, true)
  const blocked = writeStateFn({ entry: e, rekordboxOpen: false, dirty: false, preview: p, writing: false, saveBlock: saveBlockReason({ x: pending('failed') }) })
  assert.equal(blocked.enabled, false)
  assert.match(blocked.reason ?? '', /no se guardó/)
})

test('"Pendientes de escribir" lists exactly what "Escribir los N pendientes" writes (approved AND eligible AND not yet in Rekordbox)', () => {
  const written = entry({ key: 'w', decision: { ...approved }, eligible: true, dbMatchesDecision: true })
  const pending = entry({ key: 'p', decision: { ...approved }, eligible: true, dbMatchesDecision: false })
  const notEligible = entry({ key: 'n', decision: { ...approved }, eligible: false, dbMatchesDecision: false })
  const all = [written, pending, notEligible]
  assert.deepEqual(filterEntries(all, 'PENDIENTES_ESCRIBIR').map((e) => e.key), ['p'])
  assert.deepEqual(filterEntries(all, 'PENDIENTES_ESCRIBIR').map((e) => e.key), batchWritable(all).map((e) => e.key))
  assert.deepEqual(filterEntries(all, 'APROBADOS').map((e) => e.key), ['w', 'p', 'n'], '"Aprobados" keeps written ones too')
  // the row mark uses the same data: "Pendiente" rows are exactly the filter, "Escrito ✓" the approved ones Rekordbox already holds
  assert.deepEqual(all.map(writeMark), ['written', 'pending', null])
  assert.deepEqual(all.filter((e) => writeMark(e) === 'pending').map((e) => e.key), batchWritable(all).map((e) => e.key))
  assert.equal(writeMark(entry({ decision: { ...approved }, stale: true, dbMatchesDecision: true })), null, 'a stale approval is not "written"')
  assert.equal(writeMark(entry({ dbMatchesDecision: true })), null, 'not approved: no mark')
})

// ---- two-way label contract (2026-12-09): every label on screen is a code the backend can produce, and vice versa ----------
// producible_flag_codes.json is written by tests/test_review_flag_labels_contract.py (Python: what compute_flags can really emit
// through harm_review_v1.track_entry). Labels with no producer ("ghost" labels) or producers with no label both fail here.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { REASON_LABEL } from '../../src/prepare/reviewLogic'
test('REASON_LABEL and REASON_ORDER match exactly the flag codes the backend can produce', () => {
  const producible = (JSON.parse(readFileSync(join(process.cwd(), 'devserver', '__tests__', 'fixtures', 'producible_flag_codes.json'), 'utf8')) as { codes: string[] }).codes
  assert.deepEqual(Object.keys(REASON_LABEL).sort(), [...producible].sort(), 'a label exists for a code nobody produces, or a produced code has no label')
  assert.deepEqual([...REASON_ORDER].sort(), [...producible].sort())
  for (const c of producible) assert.ok(REASON_LABEL[c]!.length > 0)
})

test('countByReason counts each flag once per track', () => {
  const list = [entry({ flags: [flag('ARC_LOW_BAND_FALLBACK'), flag('UNIFIED_PHASE')] }), entry({ flags: [flag('ARC_LOW_BAND_FALLBACK')] })]
  assert.deepEqual(countByReason(list), [{ code: 'UNIFIED_PHASE', count: 1 }, { code: 'ARC_LOW_BAND_FALLBACK', count: 2 }])
})

test('findEntryByPath ignores slash direction and case', () => {
  const list = [entry({ path: 'C:/DJ Library/BandCamp/Villa.wav' })]
  assert.ok(findEntryByPath(list, 'c:\\dj library\\bandcamp\\VILLA.wav'))
  assert.equal(findEntryByPath(list, 'C:/other.wav'), undefined)
  assert.equal(findEntryByPath(list, undefined), undefined)
})

// "Vocales" -> "Ver este track en «Para revisar»" looks a track up by contentId, not path (a vocal question only
// carries the contentId, never the audio path).
test('findEntryByContentId finds the review entry a vocal question belongs to', () => {
  const list = [entry({ key: 'a', contentId: '113804395' }), entry({ key: 'b', contentId: '164847509' })]
  assert.equal(findEntryByContentId(list, '164847509'), list[1])
  assert.equal(findEntryByContentId(list, '999'), undefined)
  assert.equal(findEntryByContentId(list, null), undefined)
  assert.equal(findEntryByContentId(list, undefined), undefined)
})

test('findEntryByContentId is undefined for an entry with no Rekordbox contentId (mock/dev tracks)', () => {
  const list = [entry({ key: 'a', contentId: null })]
  assert.equal(findEntryByContentId(list, null), undefined)
})

test('draft editing: phase, global shift, per-cue move/delete/reset', () => {
  let d = defaultDraft()
  assert.equal(hasCorrections(d), false)
  d = setPhase(d, 2)
  assert.equal(d.phase_offset_beats, 2)
  assert.equal(setPhase(d, 4), d)
  d = shiftAll(d, 'bars', -1)
  d = shiftAll(d, 'beats', 2)
  assert.deepEqual(d.global_shift, { bars: -1, beats: 2 })
  d = moveCue(d, 3, 1)
  d = moveCue(d, 3, 1)
  assert.equal(cueOverrideLabel(d, 3), '+2 compases')
  d = moveCue(d, 3, -2)
  assert.equal(d.cue_overrides['3'], undefined)
  d = toggleDeleteCue(d, 1)
  assert.equal(cueOverrideLabel(d, 1), 'Quitado')
  assert.equal(moveCue(d, 1, 1), d)
  d = resetCue(d, 1)
  assert.equal(d.cue_overrides['1'], undefined)
  assert.equal(shiftAll(defaultDraft(), 'bars', 500).global_shift.bars, 64)
})

test('payload: no corrections is pending (Aprobar retired) vs corrected; dirty only when corrections differ from the saved decision', () => {
  const saved = defaultDraft()
  assert.equal(draftToPayload(saved).status, 'pending')
  const edited = setPhase(saved, 3)
  assert.equal(draftToPayload(edited).status, 'corrected')
  assert.equal(isDirty(saved, saved), false)
  assert.equal(isDirty(edited, saved), true)
  const e = entry({ decision: { status: 'corrected', phase_offset_beats: 3, global_shift: { bars: 0, beats: 0 }, cue_overrides: {} } })
  assert.equal(isDirty(edited, draftFromEntry(e)), false)
  const copy = draftFromEntry(e)
  copy.cue_overrides['0'] = { action: 'delete' }
  assert.equal(e.decision.cue_overrides['0'], undefined) // deep copy
})

test('writeState: every condition disables the button with a visible Spanish reason, in priority order', () => {
  const base = entry({ decision: { ...approved }, eligible: true, flags: [] })
  const ok = { entry: base, rekordboxOpen: false, dirty: false, preview: preview(base), writing: false }
  assert.deepEqual(writeState(ok), { enabled: true, reason: null })
  assert.match(writeState({ ...ok, entry: undefined }).reason!, /datos de ejemplo/)
  assert.match(writeState({ ...ok, writing: true }).reason!, /Escribiendo/)
  assert.equal(writeState({ ...ok, rekordboxOpen: true }).reason, 'Cerrá Rekordbox para escribir.')
  const blocked = entry({ decision: { ...approved }, flags: [flag('NO_GRID', 'blocker')] })
  assert.equal(writeState({ ...ok, entry: blocked, preview: preview(blocked) }).reason, 'motivo NO_GRID')
  assert.match(writeState({ ...ok, dirty: true }).reason!, /cambios sin guardar/)
  const pending = entry({ eligible: false })
  assert.match(writeState({ ...ok, entry: pending, preview: preview(pending) }).reason!, /todavía no se puede escribir/)
  const pendingDoubt = entry({ flags: [flag('OVER_LIMIT')] })
  assert.match(writeState({ ...ok, entry: pendingDoubt, preview: preview(pendingDoubt) }).reason!, /todavía no se puede escribir/)
  const stale = entry({ decision: { ...approved }, stale: true, eligible: true })
  assert.equal(writeState({ ...ok, entry: stale, preview: preview(stale) }).enabled, true, 'a decision on an older plan never blocks the write')
  assert.match(writeState({ ...ok, preview: null }).reason!, /vista previa/)
  assert.match(writeState({ ...ok, preview: preview({ ...base, stateHash: 'OTHER' }) }).reason!, /vista previa quedó vieja/)
  assert.match(writeState({ ...ok, preview: preview(base, { afterStatus: 'BLOCKED', afterReasons: ['dos cues en el mismo compás'] }) }).reason!, /mismo compás/)
  const notEligible = entry({ decision: { ...approved }, eligible: false, eligibilityReason: 'Falta algo.' })
  assert.equal(writeState({ ...ok, entry: notEligible, preview: preview(notEligible) }).reason, 'Falta algo.')
})

test('overlayMemoryCueStatus is derived from persisted state', () => {
  assert.equal(overlayMemoryCueStatus(undefined), null)
  assert.equal(overlayMemoryCueStatus(entry({ inRekordbox: false })), null)
  assert.equal(overlayMemoryCueStatus(entry()), 'proposed')
  assert.equal(overlayMemoryCueStatus(entry({ decision: { ...approved } })), 'approved')
  assert.equal(overlayMemoryCueStatus(entry({ decision: { ...approved }, dbMatchesDecision: true })), 'written')
  assert.equal(overlayMemoryCueStatus(entry({ decision: { ...approved }, dbMatchesDecision: true, stale: true })), 'proposed')
})

test('batch buttons: only approved+eligible tracks that differ from Rekordbox; clean pending ones are approvable', () => {
  const a = entry({ key: 'a', eligible: true, dbMatchesDecision: false })
  const b = entry({ key: 'b', eligible: true, dbMatchesDecision: true })
  const c = entry({ key: 'c', eligible: false })
  const d = entry({ key: 'd', flags: [flag('OVER_LIMIT')] })
  const e = entry({ key: 'e', inRekordbox: false })
  assert.deepEqual(batchWritable([a, b, c]).map((x) => x.key), ['a'])
  assert.deepEqual(cleanPending([a, c, d, e]).map((x) => x.key), ['a', 'c'])
})

// ---- CDJ-style waveform: markers for the PQTZ grid/cues, click-to-seek math, beat jump (redesign, real waveform) ---
test('barBeatInBar: phase k means the real bar starts on Rekordbox pulse k+1, wrapping 0..3', () => {
  assert.equal(barBeatInBar(0), 1)
  assert.equal(barBeatInBar(2), 3)
  assert.equal(barBeatInBar(4), 1) // wraps
  assert.equal(barBeatInBar(-1), 4) // negative phases wrap too
})

test('gridMarkers: the accent pulse (bar start under the chosen phase) is solid/bright, every other pulse is dashed/dim', () => {
  const grid: Array<[number, number]> = [[1000, 1], [1500, 2], [2000, 3], [2500, 4], [3000, 1]]
  const marks = gridMarkers(grid, 0, 2, 5) // phase 0 -> beat_in_bar 1 is the accent
  assert.equal(marks.length, 5)
  const accents = marks.filter((m) => m.style === 'solid')
  assert.deepEqual(accents.map((m) => m.timeSeconds), [1, 3])
  assert.ok(accents.every((m) => (m.glow ?? 0) > (marks.find((x) => x.style === 'dashed')?.glow ?? 99)))
})

test('gridMarkers: the accent pulse is NOT white - it must be distinguishable from CDJWaveform\'s own opaque-white playhead (pixel-sampling the rendered canvas confirmed both read as "a plain white line" ~7px apart)', () => {
  const grid: Array<[number, number]> = [[1000, 1], [1500, 2]]
  const marks = gridMarkers(grid, 0, 1, 5)
  const accent = marks.find((m) => m.style === 'solid')!
  assert.ok(accent, 'expected an accent marker')
  assert.doesNotMatch(accent.color, /^(#fff|#ffffff|white|rgba?\(255,\s*255,\s*255)/i)
})

test('gridMarkers: the accent follows the chosen phase, not always beat_in_bar===1', () => {
  const grid: Array<[number, number]> = [[1000, 1], [1500, 2], [2000, 3], [2500, 4]]
  const marks = gridMarkers(grid, 2, 2, 5) // phase 2 -> beat_in_bar 3 is the accent
  assert.deepEqual(marks.filter((m) => m.style === 'solid').map((m) => m.timeSeconds), [2])
})

test('gridMarkers only includes pulses within the given window, and never exceeds maxMarkers', () => {
  const grid: Array<[number, number]> = Array.from({ length: 200 }, (_, i) => [i * 500, (i % 4) + 1] as [number, number]) // spans 0..99.5s
  const windowed = gridMarkers(grid, 0, 500, 5) // centerSeconds well past the grid's own times (max ~99.5s)
  assert.equal(windowed.length, 0)
  const capped = gridMarkers(grid, 0, 25, 100, 10)
  assert.equal(capped.length, 10)
})

test('cueMarkers: one marker per cue, using its own canonical color; the selected cue gets extra glow', () => {
  const cues = [{ ms: 1000, index: 0, color_label: 'BLUE' }, { ms: 2000, index: 1, color_label: 'ORANGE' }]
  const colorFor = (label: string | null) => (label === 'BLUE' ? '#0000ff' : '#ff8c00')
  const marks = cueMarkers(cues, colorFor, 1)
  assert.deepEqual(marks.map((m) => [m.timeSeconds, m.color]), [[1, '#0000ff'], [2, '#ff8c00']])
  assert.ok((marks[1]!.glow ?? 0) > (marks[0]!.glow ?? 0)) // index 1 is selected
})

test('cueMarkers skips a cue with no resolved ms instead of drawing a marker at a fake time', () => {
  const marks = cueMarkers([{ ms: null, index: 0, color_label: 'BLUE' }], () => '#000')
  assert.deepEqual(marks, [])
})

test('cueMarkersWithTrimDimming: a trim-candidate cue is dashed/low-glow instead of solid/bright; a non-candidate is unaffected', () => {
  const cues = [{ ms: 1000, index: 0, color_label: 'BLUE' }, { ms: 2000, index: 1, color_label: 'ORANGE' }]
  const marks = cueMarkersWithTrimDimming(cues, () => '#000', null, new Set([1]), false)
  assert.equal(marks[0]!.style, 'solid')
  assert.equal(marks[1]!.style, 'dashed')
  assert.ok((marks[1]!.glow ?? 0) < (marks[0]!.glow ?? 0))
})

test('cueMarkersWithTrimDimming: flickerBright=true forces even a trim candidate back to the normal bright/solid look', () => {
  const cues = [{ ms: 1000, index: 0, color_label: 'BLUE' }]
  const marks = cueMarkersWithTrimDimming(cues, () => '#000', null, new Set([0]), true)
  assert.equal(marks[0]!.style, 'solid')
  assert.equal(marks[0]!.glow, 6)
})

test('cueMarkersWithTrimDimming: selectedIndex still gets extra glow when it is NOT a trim candidate', () => {
  const cues = [{ ms: 1000, index: 0, color_label: 'BLUE' }, { ms: 2000, index: 1, color_label: 'ORANGE' }]
  const marks = cueMarkersWithTrimDimming(cues, () => '#000', 1, new Set([0]), false)
  assert.equal(marks[1]!.glow, 12)
  assert.equal(marks[0]!.style, 'dashed') // index 0 is the trim candidate, dimmed regardless of selection
})

test('cueMarkersWithTrimDimming: an empty trimCandidates set behaves exactly like plain cueMarkers', () => {
  const cues = [{ ms: 1000, index: 0, color_label: 'BLUE' }]
  const a = cueMarkers(cues, () => '#000', null)
  const b = cueMarkersWithTrimDimming(cues, () => '#000', null, new Set(), false)
  assert.deepEqual(a, b)
})

test('audibleMarker: a dashed marker at the first audible sound, or none when there is no audible-sound data', () => {
  assert.deepEqual(audibleMarker(2000, '#ffb020'), [{ timeSeconds: 2, label: '', color: '#ffb020', style: 'dashed', glow: 5 }])
  assert.deepEqual(audibleMarker(null, '#ffb020'), [])
})

test('triggerMarker: a dashed, taller-glow marker at the reference cue - or none when not applicable (clip mode, or no proposed cue yet)', () => {
  assert.deepEqual(triggerMarker(61925, '#7c5cff'), [{ timeSeconds: 61.925, label: '', color: '#7c5cff', style: 'dashed', glow: 16 }])
  assert.deepEqual(triggerMarker(null, '#7c5cff'), [])
  // taller glow than any cue marker (6/12) or the audible-sound marker (5), so it visually outranks both
  const [trigger] = triggerMarker(0, '#7c5cff')
  assert.ok(trigger!.glow! > 12)
})

test('cdjDetailMsAtX is the MIRROR of CDJWaveform.tsx\'s own x<->time mapping - tape-under-a-fixed-playhead, not a plain seek bar: left of the playhead advances, right rewinds', () => {
  // width=1000, playheadRatio=0.27 -> playheadX=270; clicking exactly there is "now"
  assert.equal(cdjDetailMsAtX(270, 1000, 10, 55, 0.27), 10000)
  // 55px to the RIGHT of the playhead is 1 second EARLIER (Rekordbox-style tape drag, not a plain seek bar)
  assert.equal(cdjDetailMsAtX(325, 1000, 10, 55, 0.27), 9000)
  // 55px to the LEFT of the playhead is 1 second LATER
  assert.equal(cdjDetailMsAtX(215, 1000, 10, 55, 0.27), 11000)
})

test('cdjDetailDragMs has no fixed pivot point - only the cumulative distance from where the drag started matters, unlike cdjDetailMsAtX which anchors every point to the playhead pixel', () => {
  // dragStartMs=10000, pxPerSec=55: moving 55px LEFT of the drag start (negative delta) is 1s LATER (advances)
  assert.equal(cdjDetailDragMs(10000, -55, 55), 11000)
  // moving 55px RIGHT of the drag start is 1s EARLIER (rewinds)
  assert.equal(cdjDetailDragMs(10000, 55, 55), 9000)
  // no movement at all is a no-op, regardless of where the drag started relative to any playhead
  assert.equal(cdjDetailDragMs(10000, 0, 55), 10000)
  // the function takes no playheadX/playheadRatio at all - the same cumulative pixel delta always advances/rewinds
  // by the same amount of time regardless of the drag's starting point, so there is nowhere for a discontinuity
  // ("pivot point") to come from when the cursor crosses the fixed playhead pixel mid-drag
  assert.equal(cdjDetailDragMs(3000, -220, 55) - 3000, cdjDetailDragMs(30000, -220, 55) - 30000)
})

test('overviewMsAtFrac turns CDJOverview.tsx\'s own 0..1 click fraction into a real ms, clamped to the track duration', () => {
  assert.equal(overviewMsAtFrac(0, 180000), 0)
  assert.equal(overviewMsAtFrac(1, 180000), 180000)
  assert.equal(overviewMsAtFrac(0.5, 180000), 90000)
  assert.equal(overviewMsAtFrac(-0.2, 180000), 0) // clamped
  assert.equal(overviewMsAtFrac(1.5, 180000), 180000) // clamped
})

test('jumpByPulses ("+16/-32 pulsos"): moves N grid entries from whichever pulse is closest to the current ms', () => {
  const grid: Array<[number, number]> = Array.from({ length: 40 }, (_, i) => [i * 500, (i % 4) + 1] as [number, number]) // 500ms/pulse
  assert.equal(jumpByPulses(grid, 5100, 1), 5500) // closest pulse to 5100 is index 10 (5000ms); +1 -> index 11 (5500ms)
  assert.equal(jumpByPulses(grid, 5100, -1), 4500)
  assert.equal(jumpByPulses(grid, 5000, 16), 13000) // +16 pulses = +8000ms at 500ms/pulse
  assert.equal(jumpByPulses(grid, 5000, -32), 0) // clamped at the grid's own start
})

test('jumpByPulses clamps past the grid\'s own end instead of returning an out-of-range time', () => {
  const grid: Array<[number, number]> = [[0, 1], [500, 2], [1000, 3]]
  assert.equal(jumpByPulses(grid, 1000, 32), 1000) // clamped to the last pulse
})

test('jumpByPulses is null only for an empty grid - never crashes on a track with no PQTZ grid yet', () => {
  assert.equal(jumpByPulses([], 1000, 16), null)
})

test('bars and pulses are spoken in Spanish; bar 0 is "before bar 1"', () => {
  assert.equal(barPulseLabel(24, 3), 'Compás 24 · pulso 3')
  assert.equal(barPulseLabel(0, 3), 'Antes del compás 1 · pulso 3')
  assert.equal(barPulseLabel(null, 1), '—')
  assert.equal(barPulseShort(25, 1), '25 · 1')
  assert.equal(barPulseShort(0, 4), '0 · 4')
})

test('phase semantics: phase k = the real bar starts on Rekordbox pulse k+1', () => {
  assert.equal(phaseSentence(0), 'El compás real empieza en el pulso 1 de la grilla de Rekordbox.')
  assert.equal(phaseSentence(2), 'El compás real empieza en el pulso 3 de la grilla de Rekordbox.')
  assert.equal(phaseSentence(3), 'El compás real empieza en el pulso 4 de la grilla de Rekordbox.')
  for (let k = 0; k < 4; k++) {
    const d = setPhase(defaultDraft(), k)
    const payload = draftToPayload(d)
    assert.equal(payload.phase_offset_beats, k) // what the control saves is exactly k
    assert.equal(payload.status, k === 0 ? 'pending' : 'corrected')
    assert.equal(draftFromEntry({ decision: { ...payload } }).phase_offset_beats, k) // and what is loaded back
  }
  assert.equal(setPhase(defaultDraft(), 4).phase_offset_beats, 0) // invalid values are ignored
})

test('shifts are expressed in pulses and bars', () => {
  assert.equal(shiftText(0), 'sin corrimiento')
  assert.equal(shiftText(null), 'sin corrimiento')
  assert.equal(shiftText(2), '+2 pulsos')
  assert.equal(shiftText(-1), '−1 pulso')
  assert.equal(shiftText(-4), '−1 compás')
  assert.equal(shiftText(8), '+2 compases')
  assert.equal(shiftText(6), '+1 compás y 2 pulsos')
  assert.equal(globalShiftText({ bars: 0, beats: 0 }), 'ninguno')
  assert.equal(globalShiftText({ bars: -1, beats: 2 }), '−1 compás · +2 pulsos')
})

test('cueComparison: today in Rekordbox, analyzer position, decision result and every phase, as bar/pulse', () => {
  const e = entry()
  const prop = (index: number, ms: number, bar: number): PreviewCue => ({
    index, cue: 'PHA 101', state_bits: '101', color_label: 'BLUE', color: 6, analyzer_ms: ms, ms, simple_ms: ms, beat_in_bar: 3, shift_beats: 0, offset_ms: 0,
    bar, pulse: 3, analyzer_bar: bar, analyzer_pulse: 3,
  })
  const after = (index: number, ms: number, bar: number, pulse: number, shift: number): PreviewCue => ({ ...prop(index, ms, bar), beat_in_bar: pulse, bar, pulse, shift_beats: shift })
  const phaseCue = (index: number, bar: number, pulse: number) => ({ index, ms: 0, bar, pulse, shift_beats: 0 })
  const p = preview(e, {
    proposal: [prop(0, 43684, 24), prop(1, 72775, 40)],
    after: [after(0, 43684, 24, 3, 0)], // cue 1 was removed by the user
    currentInRekordbox: [{ ms: 72790, color: 6, comment: 'PHA 101', bar: 40, pulse: 3 }, { ms: 43690, color: 6, comment: 'PHA 101', bar: 24, pulse: 3 }],
    phases: Object.fromEntries([0, 1, 2, 3].map((k) => [String(k), { pulse: k + 1, sentence: phaseSentence(k), status: 'OK', reasons: [], cues: [phaseCue(0, 24, k + 1), phaseCue(1, 40, k + 1)] }])),
  })
  const rows = cueComparison(p)
  assert.equal(rows.length, 2)
  assert.equal(rows[0]!.current, 'Compás 24 · pulso 3') // matched by nearest ms, not by order
  assert.equal(rows[1]!.current, 'Compás 40 · pulso 3')
  assert.equal(rows[0]!.analyzer, 'Compás 24 · pulso 3')
  assert.equal(rows[0]!.after, 'Compás 24 · pulso 3')
  assert.equal(rows[1]!.after, null) // removed
  assert.deepEqual(rows[0]!.byPhase, ['24 · 1', '24 · 2', '24 · 3', '24 · 4'])
  assert.equal(cueComparison(preview(e, { proposal: [prop(0, 1000, 1)] }))[0]!.current, 'No está en Rekordbox')
})

// Redesign: the "Compás · pulso de cada cue según la fase" table was removed from the UI (redundant with the
// phase selector + timeline preview), but the phase-selection logic it read from - setPhase composed with
// cueComparison's byPhase column - is untouched. Pinning it here proves hiding the table didn't break phase
// selection itself, only where its result is displayed (now just the timeline).
test('removing the phase table from the UI does not touch setPhase / cueComparison.byPhase - still correct for every phase', () => {
  const e = entry()
  const prop = (index: number, ms: number, bar: number): PreviewCue => ({
    index, cue: 'PHA 101', state_bits: '101', color_label: 'BLUE', color: 6, analyzer_ms: ms, ms, simple_ms: ms, beat_in_bar: 3, shift_beats: 0, offset_ms: 0,
    bar, pulse: 3, analyzer_bar: bar, analyzer_pulse: 3,
  })
  const phaseCue = (index: number, bar: number, pulse: number) => ({ index, ms: 0, bar, pulse, shift_beats: 0 })
  const p = preview(e, {
    proposal: [prop(0, 43684, 24)],
    after: [prop(0, 43684, 24)],
    phases: Object.fromEntries([0, 1, 2, 3].map((k) => [String(k), { pulse: k + 1, sentence: phaseSentence(k), status: 'OK', reasons: [], cues: [phaseCue(0, 24, k + 1)] }])),
  })
  let draft = defaultDraft()
  for (const k of [0, 1, 2, 3]) {
    draft = setPhase(draft, k)
    assert.equal(draft.phase_offset_beats, k)
    assert.equal(cueComparison(p)[0]!.byPhase[k], `24 · ${k + 1}`)
  }
})

test('canApproveEntry: needs Rekordbox+grid, no blocker flag, not writing, and not blocked by the "nothing moves" guard', () => {
  const clean = entry({ inRekordbox: true, hasGrid: true, flags: [] })
  assert.equal(canApproveEntry({ entry: clean, writing: false, blockedByNoChange: false }), true)
  assert.equal(canApproveEntry({ entry: clean, writing: true, blockedByNoChange: false }), false)
  assert.equal(canApproveEntry({ entry: clean, writing: false, blockedByNoChange: true }), false)
  assert.equal(canApproveEntry({ entry: { ...clean, inRekordbox: false }, writing: false, blockedByNoChange: false }), false)
  assert.equal(canApproveEntry({ entry: { ...clean, hasGrid: false }, writing: false, blockedByNoChange: false }), false)
  assert.equal(canApproveEntry({ entry: entry({ flags: [flag('NO_GRID', 'blocker')] }), writing: false, blockedByNoChange: false }), false)
})

test('canApproveEntry ignores non-blocker (review) flags - a doubt alone never disables approving', () => {
  const e = entry({ inRekordbox: true, hasGrid: true, flags: [flag('OVER_LIMIT')] })
  assert.equal(canApproveEntry({ entry: e, writing: false, blockedByNoChange: false }), true)
})

// ---- "listen without leaving the app" (redesign point 0) --------------------------------------------------------
test('firstCueMs uses the same ms ?? simple_ms ?? analyzer_ms fallback the Timeline focus point already uses', () => {
  const cue = { index: 0, cue: 'PHA 101', state_bits: '101', color_label: null, color: null, analyzer_ms: 5000, ms: 4321, simple_ms: null, beat_in_bar: null, shift_beats: null, offset_ms: null, bar: null, pulse: null }
  assert.equal(firstCueMs({ after: [cue] }), 4321)
  assert.equal(firstCueMs({ after: [{ ...cue, ms: null, simple_ms: 4500 }] }), 4500)
  assert.equal(firstCueMs({ after: [{ ...cue, ms: null, simple_ms: null }] }), 5000)
})

test('firstCueMs is null when there are no proposed cues yet - the player has nothing to center on', () => {
  assert.equal(firstCueMs({ after: [] }), null)
})

test('cueClipUrl/cueClipStartSeconds/cueClipDuration: a safe key + centerMs query, never a filesystem path', () => {
  const url = cueClipUrl('1', 43684)
  assert.equal(url, '/api/rekordbox-review/cue-audio?key=1&centerMs=43684&pad=4')
  assert.ok(Math.abs(cueClipStartSeconds(43684) - 39.684) < 1e-9)
  assert.ok(Math.abs(cueClipDuration(43684)! - 8) < 1e-9) // 4s before + 4s after
})

test('cueClipStartSeconds never goes negative for a cue near the very start of the track', () => {
  assert.equal(cueClipStartSeconds(1000, 4), 0)
  assert.ok(Math.abs(cueClipDuration(1000, 4)! - 5) < 1e-9) // clamped start -> duration is centerSeconds + pad, not 2*pad
})

test('cueClipUrl/cueClipDuration agree on a custom pad', () => {
  assert.match(cueClipUrl('1', 5000, 2), /pad=2$/)
  assert.equal(cueClipStartSeconds(5000, 2), 3) // 5s - 2s pad
  assert.equal(cueClipDuration(5000, 2), 4) // 2s before + 2s after
})

test('cueClipUrl/cueClipStartSeconds/cueClipDuration with full:true - "Escuchar completo" streams the whole track, not the pad-bounded clip', () => {
  assert.match(cueClipUrl('1', 43684, 4, true), /full=1$/)
  assert.equal(cueClipUrl('1', 43684, 4, false).includes('full='), false)
  assert.equal(cueClipStartSeconds(43684, 4, true), 0) // the clip IS the track - always starts at 0
  assert.equal(cueClipDuration(43684, 4, true), undefined) // real length unknown here - ScrubbablePlayer falls back to the browser's own duration
})

test('phrase rule is visible in plain Spanish', () => {
  const aligned = { phrase: { status: 'ALIGNED' as const, reason: '', anchorBar: 1, shiftBeats: 2, confidence: 'high' } }
  assert.equal(phraseLabel(aligned), 'Alineado a la frase, compás 1 · cues corridos +2 pulsos')
  assert.equal(phraseLabel({ phrase: { ...aligned.phrase, shiftBeats: 0 } }), 'Alineado a la frase, compás 1')
  assert.equal(phraseLabel({ phrase: { ...aligned.phrase, shiftBeats: -1 } }), 'Alineado a la frase, compás 1 · cues corridos −1 pulso')
  assert.match(phraseLabel({ phrase: { status: 'UNCERTAIN', reason: 'Ningún corrimiento único.', anchorBar: 1, shiftBeats: null, confidence: null } })!, /^Frase incierta/)
  assert.match(phraseLabel({ phrase: { status: 'NO_ANCHOR', reason: 'No pude leer el audio.', anchorBar: null, shiftBeats: null, confidence: null } })!, /no aplicada/)
  assert.equal(phraseLabel({ phrase: { status: 'NO_DATA', reason: '', anchorBar: null, shiftBeats: null, confidence: null } }), null)
  assert.equal(phraseLabel({}), null)
  assert.equal(reasonLabel('UNIFIED_PHASE'), 'Compás/frase')
})

// ---- "this option changes nothing" guard (dreams: content 340282166) ------------------------------------------
const DREAMS_STATES = ['101', '111', '101', '100', '110', '101', '100', '101', '100', '101']
const STATE_COLOR: Record<string, number> = { '101': 6, '111': 1, '100': 3, '110': 7 }
// what Rekordbox holds today for dreams (phase 2 + cue 5 moved one bar)
const DREAMS_IN_REKORDBOX = [43684, 72775, 87321, 101866, 118230, 130957, 145503, 174594, 261866, 290957]
// phase 2 WITHOUT the saved "cue 5 +1 bar" correction: the 5th cue would sit one bar earlier
const DREAMS_PHASE2_ONLY = DREAMS_IN_REKORDBOX.map((ms, i) => (i === 4 ? 116412 : ms))

function dreamsCue(i: number, ms: number): PreviewCue {
  const bits = DREAMS_STATES[i]!
  return { index: i, cue: `PHA ${bits}`, state_bits: bits, color_label: null, color: STATE_COLOR[bits!] ?? null, analyzer_ms: DREAMS_IN_REKORDBOX[i]!, ms, simple_ms: ms, beat_in_bar: 3, shift_beats: 0, offset_ms: 0, bar: 24, pulse: 3 }
}

function dreamsPreview(afterMs: number[], over: Partial<ReviewPreview> = {}): ReviewPreview {
  return preview(entry({ name: 'dreams', decision: { ...approved } }), {
    after: afterMs.map((ms, i) => dreamsCue(i, ms)),
    currentInRekordbox: DREAMS_IN_REKORDBOX.map((ms, i) => ({ ms, color: STATE_COLOR[DREAMS_STATES[i]!] ?? 0, comment: `PHA ${DREAMS_STATES[i]}`, bar: 24, pulse: 3 })),
    ...over,
  })
}

test('no-change guard: phase 2 with the saved corrections on dreams leaves every cue where Rekordbox already has it', () => {
  const s = changeSummary(dreamsPreview(DREAMS_IN_REKORDBOX))!
  assert.deepEqual(s, { moved: 0, unchanged: 10, removed: 0, total: 10, noChange: true })
  assert.equal(NO_CHANGE_MESSAGE, 'Esta opción no mueve ningún cue: ya están ahí.')
  assert.equal(changeText(s), '0 cues movidos, 10 sin cambios')
})

test('no-change guard: a real change is not flagged and is counted as "N cues movidos, M sin cambios"', () => {
  const s = changeSummary(dreamsPreview(DREAMS_PHASE2_ONLY))!
  assert.equal(s.noChange, false)
  assert.deepEqual([s.moved, s.unchanged, s.removed], [1, 9, 0])
  assert.equal(changeText(s), '1 cue movido, 9 sin cambios')
  const all = changeSummary(dreamsPreview(DREAMS_IN_REKORDBOX.map((ms) => ms + 909)))!
  assert.equal(changeText(all), '10 cues movidos, 0 sin cambios')
})

test('no-change guard: a different colour or state is a change; fewer cues means some would disappear', () => {
  const recolored = dreamsPreview(DREAMS_IN_REKORDBOX)
  recolored.after[0] = { ...recolored.after[0]!, color: 0 } // Rekordbox has BLUE, the option would write PINK
  assert.equal(changeSummary(recolored)!.moved, 1)
  const fewer = changeSummary(dreamsPreview(DREAMS_IN_REKORDBOX.slice(0, 8)))! // user removed 2 cues
  assert.equal(fewer.noChange, false)
  assert.deepEqual([fewer.moved, fewer.unchanged, fewer.removed], [0, 8, 2])
  assert.equal(changeText(fewer), '0 cues movidos, 8 sin cambios, 2 quitados')
  assert.equal(changeText({ moved: 1, unchanged: 0, removed: 1, total: 1, noChange: false }), '1 cue movido, 0 sin cambios, 1 quitado')
})

test('no-change guard: nothing in Rekordbox yet means everything is new; unusable previews give no verdict', () => {
  const fresh = changeSummary(dreamsPreview(DREAMS_IN_REKORDBOX, { currentInRekordbox: [] }))!
  assert.equal(fresh.noChange, false)
  assert.equal(fresh.moved, 10)
  assert.equal(changeSummary(null), null)
  assert.equal(changeSummary(dreamsPreview(DREAMS_IN_REKORDBOX, { afterStatus: 'BLOCKED' })), null)
  assert.equal(changeSummary(dreamsPreview(DREAMS_IN_REKORDBOX, { inRekordbox: false })), null)
})

test('no-change guard: Write is disabled with the notice until something changes or the user confirms', () => {
  const e = entry({ decision: { ...approved }, eligible: true, key: '340282166' })
  const p = dreamsPreview(DREAMS_IN_REKORDBOX, { ...e, stateHash: e.stateHash })
  const base = { entry: e, rekordboxOpen: false, dirty: false, preview: p, writing: false }
  assert.deepEqual(writeState({ ...base, noChange: false }), { enabled: true, reason: null })
  const blocked = writeState({ ...base, noChange: true })
  assert.equal(blocked.enabled, false)
  assert.match(blocked.reason!, /^Esta opción no mueve ningún cue: ya están ahí\./)
  assert.match(blocked.reason!, /confirmá que querés guardar igual/)
  assert.deepEqual(writeState({ ...base, noChange: true, noChangeConfirmed: true }), { enabled: true, reason: null })
  // the earlier conditions still win: Rekordbox open is reported first
  assert.equal(writeState({ ...base, noChange: true, rekordboxOpen: true }).reason, 'Cerrá Rekordbox para escribir.')
})

// ---- WaveformPeaks (mono envelope, feeds blueDetail/overviewPreview - kept working, currently unused) -----------
test('a WaveformPeaks value carries peaksPerSecond, durationMs and the [min, max] pairs the cache returns', () => {
  const w: WaveformPeaks = { peaksPerSecond: 20, durationMs: 180000, peaks: [[-0.5, 0.5], [-1, 1]] }
  assert.equal(w.peaksPerSecond, 20)
  assert.equal(w.durationMs, 180000)
  assert.equal(w.peaks.length, 2)
})

// ---- real 3-band waveform response normalization (ANLZ, via /waveform-3band) -------------------------------------
test('toThreeBandWaveform: available:true passes real data through, defaulting any missing optional field', () => {
  const tb = toThreeBandWaveform({ available: true, resolutionHz: 150, durationSeconds: 200, detail: { low: [1], mid: [2], high: [3] }, preview: { low: [4], mid: [5], high: [6] } })
  assert.deepEqual(tb, { available: true, resolutionHz: 150, durationSeconds: 200, detail: { low: [1], mid: [2], high: [3] }, preview: { low: [4], mid: [5], high: [6] } })
})

test('toThreeBandWaveform: available:false gives a complete, empty-but-valid shape - Python sends no other fields for this case', () => {
  const tb = toThreeBandWaveform({ available: false })
  assert.equal(tb.available, false)
  assert.deepEqual(tb.detail, { low: [], mid: [], high: [] })
  assert.deepEqual(tb.preview, { low: [], mid: [], high: [] })
})

// ---- "Eliminar track" - never runs without two independent confirmations ----------------------------------------
function deletePreview(over: Partial<DeletePreview> = {}): DeletePreview {
  return {
    key: '1', contentId: '1', title: 'Some Track', path: 'C:/Music/Some Track.mp3', playlists: [], cueCount: 3,
    cascadeCounts: { DjmdCue: 3 }, hasDecision: false, hasVocalAnswers: false, inTrackRegistry: false, rekordboxOpen: false,
    ...over,
  }
}

test('canConfirmDelete needs just the checkbox (no title retype) plus a loaded preview with Rekordbox closed', () => {
  const p = deletePreview({ title: 'Azzecca - Dreams' })
  assert.equal(canConfirmDelete(p, DEFAULT_DELETE_DIALOG_STATE), false) // nothing confirmed yet
  assert.equal(canConfirmDelete(p, { acknowledged: true }), true)
})

test('canConfirmDelete is false without a loaded preview, or while Rekordbox is open - no way around either', () => {
  const p = deletePreview({ title: 'X', rekordboxOpen: true })
  assert.equal(canConfirmDelete(null, { acknowledged: true }), false)
  assert.equal(canConfirmDelete(p, { acknowledged: true }), false)
})

test('canConfirmForget needs just the one checkbox - no title retype, unlike canConfirmDelete (nothing left in Rekordbox to lose)', () => {
  assert.equal(canConfirmForget(DEFAULT_FORGET_DIALOG_STATE), false)
  assert.equal(canConfirmForget({ acknowledged: false }), false)
  assert.equal(canConfirmForget({ acknowledged: true }), true)
})

// ---------------------------------------------------------------- batch delete/forget (point 2: multi-select)
test('toggleKeySelection adds/removes exactly the given key, leaving others untouched', () => {
  const s0 = new Set(['a', 'b'])
  const s1 = toggleKeySelection(s0, 'c')
  assert.deepEqual([...s1].sort(), ['a', 'b', 'c'])
  assert.deepEqual([...s0].sort(), ['a', 'b']) // original set never mutated
  const s2 = toggleKeySelection(s1, 'b')
  assert.deepEqual([...s2].sort(), ['a', 'c'])
})

test('splitBatchTargets routes each key by its OWN entry.inRekordbox - in-Rekordbox tracks to delete, ghosts to forget', () => {
  const entries = [entry({ key: 'a', inRekordbox: true }), entry({ key: 'b', inRekordbox: false }), entry({ key: 'c', inRekordbox: true })]
  const { toDelete, toForget } = splitBatchTargets(entries, new Set(['a', 'b', 'c']))
  assert.deepEqual(toDelete.sort(), ['a', 'c'])
  assert.deepEqual(toForget, ['b'])
})

test('splitBatchTargets silently drops a key with no matching entry (a stale selection) instead of guessing', () => {
  const entries = [entry({ key: 'a', inRekordbox: true })]
  const { toDelete, toForget } = splitBatchTargets(entries, new Set(['a', 'ghost-key']))
  assert.deepEqual(toDelete, ['a'])
  assert.deepEqual(toForget, [])
})

test('batchDeleteConfirmPhrase binds the typed confirmation to the exact count - not each individual title', () => {
  assert.equal(batchDeleteConfirmPhrase(1), 'BORRAR 1')
  assert.equal(batchDeleteConfirmPhrase(7), 'BORRAR 7')
})

test('canConfirmBatchDelete needs the checkbox, the count-bound phrase exactly, Rekordbox closed, and a non-empty batch', () => {
  assert.equal(canConfirmBatchDelete(0, false, DEFAULT_BATCH_DELETE_DIALOG_STATE), false) // nothing to delete
  assert.equal(canConfirmBatchDelete(3, false, DEFAULT_BATCH_DELETE_DIALOG_STATE), false) // nothing confirmed yet
  assert.equal(canConfirmBatchDelete(3, false, { acknowledged: true, typedConfirmation: 'BORRAR 3' }), true)
  assert.equal(canConfirmBatchDelete(3, true, { acknowledged: true, typedConfirmation: 'BORRAR 3' }), false) // Rekordbox open
  assert.equal(canConfirmBatchDelete(3, false, { acknowledged: false, typedConfirmation: 'BORRAR 3' }), false) // checkbox only
  assert.equal(canConfirmBatchDelete(3, false, { acknowledged: true, typedConfirmation: 'BORRAR 4' }), false) // wrong count catches a stray selection
  assert.equal(canConfirmBatchDelete(3, false, { acknowledged: true, typedConfirmation: '  BORRAR 3  ' }), true) // surrounding whitespace tolerated
})

test('canConfirmBatchForget needs just the one checkbox and a non-empty batch, same lighter rigor as the single-track version', () => {
  assert.equal(canConfirmBatchForget(0, { acknowledged: true }), false)
  assert.equal(canConfirmBatchForget(2, DEFAULT_BATCH_FORGET_DIALOG_STATE), false)
  assert.equal(canConfirmBatchForget(2, { acknowledged: true }), true)
})

test('succeededKeys returns only the ok:true rows\' keys - a partial batch never drags failed keys along', () => {
  const rows = [{ ok: true, key: 'a' }, { ok: false, key: 'b' }, { ok: true, key: 'c' }]
  assert.deepEqual(succeededKeys(rows), ['a', 'c'])
})

test('failureLines summarizes each failed row in plain Spanish, by track name when known', () => {
  const rows = [{ ok: true, key: 'a' }, { ok: false, key: 'b', message: 'Cerrá Rekordbox para borrar.' }, { ok: false, key: 'c' }]
  const names = new Map([['b', 'Track B']])
  assert.deepEqual(failureLines(rows, names), ['Track B: Cerrá Rekordbox para borrar.', 'c: no se pudo completar'])
})

test('deleteConsequences lists cue count, playlists, and which saved app data would be lost', () => {
  const lines = deleteConsequences(deletePreview({
    cueCount: 5, playlists: ['Peak Time', 'Openers'], hasDecision: true, hasVocalAnswers: true, inTrackRegistry: true,
  }))
  assert.ok(lines.some((l) => l.includes('5 cues')))
  assert.ok(lines.some((l) => l.includes('Peak Time') && l.includes('Openers')))
  assert.ok(lines.some((l) => l.includes('Para revisar')))
  assert.ok(lines.some((l) => l.includes('Vocales')))
  assert.ok(lines.some((l) => l.includes('registro')))
})

test('deleteConsequences omits lines for whatever the track does NOT have (no fabricated bullets)', () => {
  const lines = deleteConsequences(deletePreview({ cueCount: 0, playlists: [], hasDecision: false, hasVocalAnswers: false, inTrackRegistry: false }))
  assert.equal(lines.length, 1) // only the "sin cues" line
  assert.match(lines[0]!, /Sin cues/)
})

// ---------------------------------------------------------------- cueSectionSpans (translucent blocks on the waveform)
test('cueSectionSpans: one block per cue up to the next cue, the last one to the end, in the cue colour; unplaced cues skipped', () => {
  const colour = (l: string | null) => `c-${l}`
  const spans = cueSectionSpans([
    { ms: 30000, color_label: 'BLUE' }, { ms: null, color_label: 'RED' }, { ms: 10000, color_label: 'GREEN' }, { ms: 60000, color_label: 'YELLOW' },
  ], colour, 90000)
  assert.deepEqual(spans, [
    { startSeconds: 10, endSeconds: 30, color: 'c-GREEN' },
    { startSeconds: 30, endSeconds: 60, color: 'c-BLUE' },
    { startSeconds: 60, endSeconds: 90, color: 'c-YELLOW' },
  ])
  assert.equal(cueSectionSpans([{ ms: 60000, color_label: 'RED' }], colour, null).length, 0) // unknown end: no open-ended block
  assert.deepEqual(cueSectionSpans([], colour, 90000), [])
})

// ---------------------------------------------------------------- filterByLibrary (PHA library filter in "Para revisar")
test('filterByLibrary: all, one library, and tracks in no library', () => {
  const items = [{ key: 'a' }, { key: 'b' }, { key: 'c' }]
  const assignments = { a: 'lib1', b: 'lib2' }
  assert.deepEqual(filterByLibrary(items, assignments, ALL_LIBRARIES).map((i) => i.key), ['a', 'b', 'c'])
  assert.deepEqual(filterByLibrary(items, assignments, 'lib1').map((i) => i.key), ['a'])
  assert.deepEqual(filterByLibrary(items, assignments, UNASSIGNED_LIBRARY).map((i) => i.key), ['c'])
  assert.deepEqual(filterByLibrary(items, assignments, 'gone'), [])
})

// ---------------------------------------------------------------- suggestedCueTrim (OVER_LIMIT recorte)
function mkCue(index: number, stateBits: string, ms: number | null): PreviewCue {
  return {
    index, cue: 'PHA', state_bits: stateBits, color_label: null, color: null, analyzer_ms: ms ?? 0, ms, simple_ms: ms,
    beat_in_bar: null, shift_beats: null, offset_ms: null, bar: null, pulse: null,
  }
}

test('suggestedCueTrim: nothing suggested at or under the limit', () => {
  const cues = Array.from({ length: 10 }, (_, i) => mkCue(i, '000', i * 1000))
  assert.deepEqual(suggestedCueTrim(cues, 10), [])
  assert.deepEqual(suggestedCueTrim(cues.slice(0, 3), 10), [])
})

test('suggestedCueTrim: cuts tier-3 (no voice, no harmony) cues first, shortest section first', () => {
  const cues = [
    mkCue(0, '010', 0), // tier1 (voice), section 1000ms
    mkCue(1, '000', 1000), // tier3, section 500ms - shortest tier3, cut first
    mkCue(2, '110', 1500), // tier1
    mkCue(3, '001', 2000), // tier3, section 2000ms - second tier3
    mkCue(4, '011', 4000), // tier1
    mkCue(5, '111', 4500),
    mkCue(6, '010', 5000),
    mkCue(7, '110', 5500),
    mkCue(8, '011', 6000),
    mkCue(9, '111', 6500),
    mkCue(10, '010', 7000), // 11 cues total, last in time
  ]
  const one = suggestedCueTrim(cues, 10)
  assert.deepEqual(one.map((s) => s.index), [1])
  assert.equal(one[0]!.tier, 3)
  assert.match(one[0]!.reasonEs, /sin voz ni armonía/)

  const twelve = [...cues, mkCue(11, '100', 7500)] // add a tier-2 cue -> 12 total, excess 2
  const two = suggestedCueTrim(twelve, 10)
  assert.deepEqual(two.map((s) => s.index), [1, 3]) // both tier-3, shortest first - tier2 not touched yet
})

test('suggestedCueTrim: Melody V1 cues (MVR) use the same tiers but name melody instead of harmony', () => {
  const mvr = (index: number, bits: string, ms: number): PreviewCue => ({ ...mkCue(index, bits, ms), state_scheme: 'MVR' })
  const cues = [mvr(0, '000', 0), mvr(1, '100', 500), ...Array.from({ length: 10 }, (_, i) => mvr(i + 2, '010', 1000 + i * 1000))]
  const result = suggestedCueTrim(cues, 10)
  assert.deepEqual(result.map((s) => s.index), [0, 1])
  assert.match(result[0]!.reasonEs, /sin voz ni melodía/)
  assert.match(result[1]!.reasonEs, /con melodía pero sin voz/)
  assert.match(suggestedCueTrim([mkCue(0, '000', 0), ...cues.slice(2), mvr(12, '010', 20000)], 10)[0]!.reasonEs, /sin voz ni armonía/)
})

test('suggestedCueTrim: falls through to tier 2, then tier 1 only once tier 3 is exhausted', () => {
  const cues = [
    mkCue(0, '000', 0), // tier3, only one - 1000ms
    mkCue(1, '100', 1000), // tier2, 800ms - shorter tier2, cut before the other tier2
    mkCue(2, '101', 1800), // tier2, 1500ms
    mkCue(3, '010', 3300), // tier1
    mkCue(4, '110', 4300), // tier1, 700ms - shortest tier1
    mkCue(5, '011', 5000), // tier1, 1000ms
    mkCue(6, '111', 6000),
    mkCue(7, '010', 6500),
    mkCue(8, '110', 7000),
    mkCue(9, '011', 7500),
    mkCue(10, '111', 8000),
    mkCue(11, '010', 8500), // 12 cues, excess 2 - should NOT need tier 1
  ]
  const result = suggestedCueTrim(cues, 10)
  assert.deepEqual(result.map((s) => s.index), [0, 1]) // the tier-3 cue, then the shorter tier-2 cue
  assert.equal(result[1]!.tier, 2)

  // Force tier 1 as a last resort: everything is voice (tier 1) except nothing to cut from 2/3.
  const allVoice = Array.from({ length: 11 }, (_, i) => mkCue(i, i % 2 === 0 ? '010' : '110', i * 1000))
  const forced = suggestedCueTrim(allVoice, 10)
  assert.equal(forced.length, 1)
  assert.equal(forced[0]!.tier, 1)
  assert.match(forced[0]!.reasonEs, /último recurso/)
})

test('suggestedCueTrim: the last cue in time order (no known section length) is never cut first within its tier', () => {
  const cues = [
    mkCue(0, '010', 0),
    mkCue(1, '000', 1000), // tier3, 4000ms section - long, known
    mkCue(2, '110', 5000),
    mkCue(3, '011', 6000),
    mkCue(4, '111', 6500),
    mkCue(5, '010', 7000),
    mkCue(6, '110', 7500),
    mkCue(7, '011', 8000),
    mkCue(8, '111', 8500),
    mkCue(9, '010', 9000),
    mkCue(10, '001', 9500), // tier3, LAST cue - unknown/Infinity length, should be kept over index 1
  ]
  const result = suggestedCueTrim(cues, 10)
  assert.deepEqual(result.map((s) => s.index), [1])
})

test('suggestedCueTrim: Harmonic Compatibility (HARM) cues cut Neutro first, then low-confidence color, voice/confident color as last resort', () => {
  const harm = (index: number, bits: string, ms: number, quadrature: number): PreviewCue => ({ ...mkCue(index, bits, ms), state_scheme: 'HARM', quadrature })
  const lowConf = new Set([2, 3]) // ARC_LOW_CONFIDENCE flagged quadratures 2 and 3
  // Mirrors the proven HVR "falls through to tier 2, then tier 1" test's exact shape/lengths below, swapping bits
  // for HARM equivalents: '000' stays Neutro (tier3); a colored cue is tier2 only when its OWN quadrature is in
  // lowConf, tier1 (confident) otherwise; '010' stays voice (tier1) - the literal bit string is the same one HVR
  // uses for "Vocal only", by construction (digit forced to 0 when Voice=1).
  const cues = [
    harm(0, '000', 0, 1), // tier3, only one - 1000ms
    harm(1, '300', 1000, 2), // tier2 (q2 flagged low-confidence), 800ms - shorter tier2, cut before the other tier2
    harm(2, '400', 1800, 3), // tier2 (q3 flagged low-confidence), 1500ms
    harm(3, '010', 3300, 4), // tier1 (voice)
    harm(4, '600', 4300, 5), // tier1 (q5 NOT flagged - confident), 700ms - shortest tier1
    harm(5, '010', 5000, 6), // tier1
    harm(6, '600', 6000, 7), // tier1 (confident)
    harm(7, '010', 6500, 8),
    harm(8, '600', 7000, 9), // tier1 (confident)
    harm(9, '010', 7500, 10),
    harm(10, '600', 8000, 11), // tier1 (confident)
    harm(11, '010', 8500, 12), // 12 cues, excess 2 - should NOT need the shortest tier-1
  ]
  const result = suggestedCueTrim(cues, 10, lowConf)
  assert.deepEqual(result.map((s) => s.index), [0, 1]) // the Neutro cue, then the shorter low-confidence color
  assert.equal(result[0]!.tier, 3)
  assert.equal(result[1]!.tier, 2)
  assert.match(result[0]!.reasonEs, /sección Neutra/)
  assert.match(result[1]!.reasonEs, /confianza baja en el color/)
  assert.doesNotMatch(result[0]!.reasonEs + result[1]!.reasonEs, /armonía|melodía/)

  // Force tier 1 as a true last resort: everything is voice or a confidently-colored section.
  const allLastResort = Array.from({ length: 11 }, (_, i) => harm(i, i % 2 === 0 ? '010' : '600', i * 1000, i + 100))
  const forced = suggestedCueTrim(allLastResort, 10, lowConf)
  assert.equal(forced.length, 1)
  assert.equal(forced[0]!.tier, 1)
  assert.match(forced[0]!.reasonEs, /último recurso/)
})

test('suggestedCueTrim: falls back to analyzer_ms when ms/simple_ms are both null (same fallback firstCueMs uses)', () => {
  const withNullMs: PreviewCue = { ...mkCue(0, '000', null), analyzer_ms: 0 } // ms/simple_ms null, only analyzer_ms resolvable
  const cues = [withNullMs, ...Array.from({ length: 10 }, (_, i) => mkCue(i + 1, '010', (i + 1) * 1000))]
  const result = suggestedCueTrim(cues, 10)
  // Still classified/ordered normally via the analyzer_ms fallback - it's the shortest tier-3 section (the only
  // one), so it's exactly what gets suggested, not silently skipped.
  assert.deepEqual(result.map((s) => s.index), [0])
})

// ---- user-defined libraries (Library view) - purely organizational, unrelated to `source` ---------------------
test('libraryCounts: counts only entries with a current assignment, grouped by library id', () => {
  const es = [entry({ key: 'a' }), entry({ key: 'b' }), entry({ key: 'c' })]
  const counts = libraryCounts(es, { a: 'lib1', b: 'lib1', c: 'lib2' })
  assert.deepEqual([...counts.entries()].sort(), [['lib1', 2], ['lib2', 1]])
})

test('libraryCounts is empty when nothing is assigned', () => {
  const es = [entry({ key: 'a' }), entry({ key: 'b' })]
  assert.equal(libraryCounts(es, {}).size, 0)
})

test('libraryCounts ignores an assignment for a track not in the given entries', () => {
  const es = [entry({ key: 'a' })]
  const counts = libraryCounts(es, { a: 'lib1', ghost: 'lib1' })
  assert.equal(counts.get('lib1'), 1) // "ghost" ​isn't one of `es`, never counted
})

test('unassignedCount: only entries with no assignment key at all', () => {
  const es = [entry({ key: 'a' }), entry({ key: 'b' }), entry({ key: 'c' })]
  assert.equal(unassignedCount(es, { a: 'lib1' }), 2)
  assert.equal(unassignedCount(es, {}), 3)
  assert.equal(unassignedCount(es, { a: 'lib1', b: 'lib1', c: 'lib2' }), 0)
})

// 2026-10-14 (Library tab-badge bug, real case: "Unassigned (12)" vs 16 rendered rows): both functions are generic
// over `{key}` precisely so a caller (LibraryView.tsx) can pass a list that MIXES real review.entries with
// Library's own "sin analizar todavía" virtual rows (registryKey(...)-keyed plain objects, never a ReviewEntry) -
// the bug was that only review.entries was ever counted, while the table rendered both. These tests use plain
// {key} objects (no `entry()` helper) to prove the generic bound actually accepts a non-ReviewEntry shape, not
// just ReviewEntry coincidentally satisfying it.
test('libraryCounts counts a mixed list of real AND virtual {key} rows together', () => {
  const mixed = [{ key: 'real-1' }, { key: 'real-2' }, { key: 'registry_virtual-1' }, { key: 'registry_virtual-2' }]
  const counts = libraryCounts(mixed, { 'real-1': 'lib1', 'registry_virtual-1': 'lib1', 'real-2': 'lib2' })
  assert.deepEqual([...counts.entries()].sort(), [['lib1', 2], ['lib2', 1]])
})

test('libraryCounts: a virtual row assigned to a NAMED library is counted in that library\'s badge, not just Unassigned', () => {
  // The exact scenario asked for: assign one virtual ("sin analizar todavía") track to a named library and
  // confirm the badge for THAT library includes it - not only the Unassigned tab's own count.
  const mixed = [{ key: 'real-1' }, { key: 'registry_virtual-1' }, { key: 'registry_virtual-2' }]
  const counts = libraryCounts(mixed, { 'registry_virtual-1': 'musica-actual' })
  assert.equal(counts.get('musica-actual'), 1)
  assert.equal(unassignedCount(mixed, { 'registry_virtual-1': 'musica-actual' }), 2) // real-1 + registry_virtual-2
})

test('unassignedCount on a mixed list matches the real Unassigned-tab bug (12 real + 4 virtual = 16, none assigned)', () => {
  const real = Array.from({ length: 12 }, (_, i) => ({ key: `real-${i}` }))
  const virtual = Array.from({ length: 4 }, (_, i) => ({ key: `registry_virtual-${i}` }))
  assert.equal(unassignedCount([...real, ...virtual], {}), 16) // not 12 - the bug's own old, wrong answer
})

const vc = (ms: number, bits: string, color: string): PreviewCue => ({ index: null, cue: 'PHA ' + bits, state_bits: bits, color_label: color, color: null,
  analyzer_ms: ms, ms, simple_ms: ms, beat_in_bar: 1, shift_beats: 0, offset_ms: 0, bar: Math.round(ms / 2000) + 1, pulse: 1, absolutePulse: Math.round(ms / 500) + 1 })

test('vocalChangeDiff: what the vocal answers changed, cue by cue, in time order', () => {
  const before = [vc(0, '100', 'YELLOW'), vc(16000, '110', 'PURPLE'), vc(32000, '100', 'YELLOW'), vc(64000, '001', 'GREEN')]
  const after = [vc(0, '100', 'YELLOW'), vc(16000, '100', 'YELLOW'), vc(36000, '100', 'YELLOW'), vc(80000, '110', 'PURPLE')]
  const d = vocalChangeDiff(before, after)
  assert.deepEqual(d.map((x) => [x.kind, x.before?.ms ?? null, x.after?.ms ?? null]), [
    ['recolored', 16000, 16000], // same position, now without voice
    ['moved', 32000, 36000], // same state, 4 s later
    ['disappeared', 64000, null],
    ['appeared', null, 80000],
  ])
  assert.deepEqual(vocalChangeDiff(before, before), [], 'nothing changed -> nothing listed')
  assert.deepEqual(vocalChangeDiff(before.slice(0, 2), []).map((x) => x.kind), ['disappeared', 'disappeared'], 'the answers can leave a track with no cue at all')
})

test('startHereDraft ("Empieza acá"): the same decision as pressing ±1 compás, nearest equivalent of the 8-bar grid', () => {
  const grid: Array<[number, number]> = Array.from({ length: 400 }, (_, i) => [i * 500, (i % 4) + 1])
  const cue = { ...vc(8000, '100', 'YELLOW'), absolutePulse: 17 } // pulse 17 = bar 5
  const base = { status: 'approved', phase_offset_beats: 0, global_shift: { bars: 0, beats: 1 }, cue_overrides: {} } as unknown as Parameters<typeof startHereDraft>[0]
  for (let k = -3; k <= 4; k++) {
    const r = startHereDraft(base, { after: [cue], grid }, grid[16 + 4 * k]![0] + 120) // a bit off the pulse: still that bar
    assert.equal(r?.deltaBars, k)
    assert.deepEqual(r?.draft, shiftAll(base, 'bars', k))
  }
  assert.equal(startHereDraft(base, { after: [cue], grid }, grid[16 + 4 * 8]![0])?.deltaBars, 0, 'a whole phrase away = already aligned')
  assert.equal(startHereDraft(base, { after: [cue], grid }, grid[16 + 4 * 5]![0])?.deltaBars, -3, 'the nearest equivalent (-3, not +5)')
  assert.equal(startHereDraft(base, { after: [], grid }, 1000), null)
})

test('initialDraftFor: a stale decision is never pre-loaded as the live draft (2026-10-21 fix - a real SNAP_GUARD/CUE_LIMIT bug: an old decision\'s index-based cue_overrides/phase/shift pointed at cues that no longer exist after a scheme/analysis change, e.g. Iovino\'s saved "move cue 0 by -8 compases" against a 4-cue HARM list landed out of the grid the instant the track opened, before any edit)', () => {
  const oldDecision = { status: 'corrected' as const, phase_offset_beats: 2, global_shift: { bars: 1, beats: 0 }, cue_overrides: { '0': { action: 'move' as const, bars: -8 } } }
  const stale = entry({ decision: oldDecision, stale: true })
  assert.deepEqual(initialDraftFor(stale), defaultDraft(), 'stale: starts clean, never reapplies the old overrides/phase/shift')
  const fresh = entry({ decision: oldDecision, stale: false })
  assert.deepEqual(initialDraftFor(fresh), draftFromEntry(fresh), 'not stale: unaffected, pre-loaded exactly as before')
})

test('staleDecisionSummary: a short reference line for the old (no-longer-applied) decision, empty when it had no corrections', () => {
  assert.equal(staleDecisionSummary(draftFromEntry(entry({ decision: { status: 'approved', phase_offset_beats: 0, global_shift: { bars: 0, beats: 0 }, cue_overrides: {} } }))), '', 'a plain approval has nothing to show beyond "Decisión vieja" itself')
  const withOverrides = draftFromEntry(entry({ decision: { status: 'corrected', phase_offset_beats: 2, global_shift: { bars: 1, beats: 0 }, cue_overrides: { '0': { action: 'move', bars: -8 }, '1': { action: 'delete' } } } }))
  const summary = staleDecisionSummary(withOverrides)
  assert.match(summary, /fase/)
  assert.match(summary, /corrimiento global/)
  assert.match(summary, /1 cue movido/)
  assert.match(summary, /1 cue quitado/)
})

console.log(`\n${passed} tests passed`)

// ---- "Secciones" (the 4 energy-section transitions) ---------------------------------------------------------------
const BLOCKS = [0, 32000, 64000, 96000, 128000, 160000, 192000] // block starts (ms), 8 bars each

test('the 4 slots keep their FIXED order and the SECTION_GREY colours are neutral greys (never the harmonic palette)', () => {
  assert.deepEqual(SECTION_TRANSITIONS.map((t) => t.tipo), ['intro_buildup', 'buildup_main', 'main_builddown', 'builddown_outro'])
  for (const g of SECTION_GREY) { const [r, gg, b] = [1, 3, 5].map((i) => parseInt(g.slice(i, i + 2), 16)); assert.ok(Math.max(r!, gg!, b!) - Math.min(r!, gg!, b!) <= 12, `${g} is not neutral`) }
  // intensity by energy: Main is the darkest, Intro/Outro the lightest
  const lum = (g: string) => parseInt(g.slice(1, 3), 16)
  assert.ok(lum(SECTION_GREY[2]) < lum(SECTION_GREY[1]) && lum(SECTION_GREY[1]) < lum(SECTION_GREY[0]))
})

const marked = (over: Partial<Record<string, number>>): SectionDraft => {
  const d = emptySectionDraft()
  for (const [tipo, block] of Object.entries(over)) (d as Record<string, unknown>)[tipo] = { status: 'marcado', ms: BLOCKS[block as number]! }
  return d
}

test('order validation is live: a mark that breaks the order names its neighbour, and saving is not possible', () => {
  const ok = marked({ intro_buildup: 1, buildup_main: 2, main_builddown: 4, builddown_outro: 5 })
  assert.equal(sectionsHaveOrderError(ok), false)
  assert.equal(sectionsComplete(ok), true)
  const bad = marked({ intro_buildup: 1, buildup_main: 4, main_builddown: 3, builddown_outro: 5 })
  const errs = sectionOrderErrors(bad)
  assert.match(errs.main_builddown!, /después de «Build Up → Main»/)
  assert.match(errs.buildup_main!, /antes de «Main → Build Down»/)
  assert.equal(errs.intro_buildup, null)
  assert.equal(sectionsHaveOrderError(bad), true)
  // two transitions on the SAME bar are also out of order (a section cannot be 0 bars long)
  assert.equal(sectionsHaveOrderError(marked({ intro_buildup: 2, buildup_main: 2 })), true)
})

test('"no la tiene" counts as decided; nothing is saveable until all 4 are decided', () => {
  const d = marked({ intro_buildup: 1, buildup_main: 2 })
  assert.equal(sectionsComplete(d), false)
  d.main_builddown = { status: 'no_existe' }
  d.builddown_outro = { status: 'no_existe' }
  assert.equal(sectionsComplete(d), true)
  assert.equal(sectionsHaveOrderError(d), false)
})

test('sectionBands names a band only when it is certain which section it is', () => {
  const full = marked({ intro_buildup: 1, buildup_main: 2, main_builddown: 4, builddown_outro: 5 })
  assert.deepEqual(sectionBands(full, 224000).map((b) => b.name), ['Intro', 'Build Up', 'Main', 'Build Down', 'Outro'])
  assert.deepEqual(sectionBands(full, 224000).map((b) => [b.startMs, b.endMs]), [[0, 32000], [32000, 64000], [64000, 128000], [128000, 160000], [160000, 224000]])
  // only Build Up -> Main marked: the band before it is Build Up, the one after it is Main
  assert.deepEqual(sectionBands(marked({ buildup_main: 3 }), 224000).map((b) => b.name), ['Build Up', 'Main'])
  // a gap (Build Up -> Main undecided between two marked ones) leaves the middle band without a name instead of guessing
  assert.deepEqual(sectionBands(marked({ intro_buildup: 1, main_builddown: 4 }), 224000).map((b) => b.name), ['Intro', null, 'Build Down'])
  assert.deepEqual(sectionBands(emptySectionDraft(), 224000), [])
  // greys come from the section, never a harmonic colour
  assert.deepEqual(sectionBands(full, 224000).map((b) => b.grey), [...SECTION_GREY])
})

// one beat every 500 ms from 0: a bar-1 every 2 s
const MARK_GRID: Array<[number, number]> = Array.from({ length: 448 }, (_, i) => [i * 500, (i % 4) + 1])

test('a mark closer than 4 bars to another one asks first; 4 bars or more, and re-marking the same slot, do not', () => {
  const grid: Array<[number, number]> = Array.from({ length: 64 }, (_, i) => [i * 500, (i % 4) + 1]) // one bar = 2 s
  const draft: SectionDraft = { ...emptySectionDraft(), intro_buildup: { status: 'marcado', ms: 8000 } }
  assert.match(closeMarkWarning(draft, 'buildup_main', 12000, grid)!, /a 2 compases de «Intro → Build Up»/)
  assert.match(closeMarkWarning(draft, 'buildup_main', 8000, grid)!, /en el mismo compás que/)
  assert.match(closeMarkWarning(draft, 'buildup_main', 2000, grid)!, /a 3 compases/)
  assert.equal(closeMarkWarning(draft, 'buildup_main', 16000, grid), null)
  assert.equal(closeMarkWarning(draft, 'intro_buildup', 10000, grid), null)
})

test('a mark stays on the nearest bar-1 where it was put, not on an 8-bar block', () => {
  assert.deepEqual(snapMark(34400, MARK_GRID), { ms: 34000 })
  assert.deepEqual(snapMark(81000, MARK_GRID), { ms: 80000 })
  assert.equal(snapMark(5, []), null)
})

test('a draft built from what was saved keeps each mark where it was saved', () => {
  const d = sectionDraftFromSaved([
    { tipo: 'intro_buildup', label: 'x', status: 'marcado', ms: 34000, bar: 18, snappedMs: 32000, snappedBar: 17 },
    { tipo: 'buildup_main', label: 'x', status: 'no_existe', ms: null, bar: null, snappedMs: null, snappedBar: null },
    { tipo: 'main_builddown', label: 'x', status: 'sin_marcar', ms: null, bar: null, snappedMs: null, snappedBar: null },
    { tipo: 'builddown_outro', label: 'x', status: 'sin_marcar', ms: null, bar: null, snappedMs: null, snappedBar: null },
  ], MARK_GRID)
  assert.deepEqual(d.intro_buildup, { status: 'marcado', ms: 34000 })
  assert.deepEqual(d.buildup_main, { status: 'no_existe' })
  assert.deepEqual(d.main_builddown, { status: 'sin_marcar' })
})

test('the landing message says where the mark ended up', () => {
  assert.equal(sectionLandedMessage('Build Up → Main', 192000, 97), 'Build Up → Main: quedó en 3:12 (compás 97), el compás más cercano.')
})

test('barAtMs counts downbeats on the real grid', () => {
  const grid: Array<[number, number]> = Array.from({ length: 16 }, (_, i) => [1000 + i * 500, (i % 4) + 1])
  assert.equal(barAtMs(grid, 1000), 1)
  assert.equal(barAtMs(grid, 3000), 2) // pulse index 4 = first beat of bar 2
  assert.equal(barAtMs(grid, 7000), 4)
  assert.equal(barAtMs([], 1000), null)
})

// ---------------------------------------------------------------- the three zones
const dq = (contentId: string, kind: DudaQuestion['kind'], id = `${kind}:${contentId}`): DudaQuestion => ({ id, kind, contentId, seconds: 10, bar: 1, pulse: 1, barLabel: 'Compás 1', message: 'm', closeLabel: null })
const overLimit = flag('OVER_LIMIT')

test('openKinds: a vigente track with the OVER_LIMIT flag has the "demasiados cues" question; a track without it does not', () => {
  assert.deepEqual(openKinds(entry({ flags: [overLimit] }), {}), ['over_limit'])
  assert.deepEqual(openKinds(entry({ flags: [] }), {}), [])
  assert.deepEqual(openKinds(entry({ status: 'fallo', flags: [overLimit] }), {}), [])
  assert.equal(categoryOf(entry({ flags: [overLimit] }), {}), 'duda')
})

test('avisoOf: only what needs something OUTSIDE PHA; red is only the system error; a track with a question is never an aviso', () => {
  const qi = questionIndex([dq('9', 'voz')])
  assert.equal(avisoOf(entry({ status: 'fallo' }), {}), 'error')
  assert.equal(avisoOf(entry({ status: 'no_importado_a_rekordbox' }), {}), 'sin_importar')
  assert.equal(avisoOf(entry({ status: 'pendiente_de_reanalisis', hasGrid: true }), {}), 'sin_analizar')
  assert.equal(avisoOf(entry({ status: 'pendiente_de_reanalisis', hasGrid: false }), {}), 'sin_grilla')
  assert.equal(avisoOf(entry({ flags: [flag('NO_GRID', 'blocker')] }), {}), 'sin_grilla')
  assert.equal(avisoOf(entry({ contentId: '9' }), qi), null)                         // it has a question: the question comes first
  assert.equal(avisoOf(entry({ status: 'desactualizado' }), {}), null)               // a transitory recalculation is not an aviso
  assert.equal(avisoOf(entry({ flags: [flag('UNIFIED_PHASE')] }), {}), null)
  assert.equal(avisoOf(entry({ flags: [overLimit] }), {}), null)                     // what compression could not solve is a QUESTION, never an aviso
  assert.deepEqual(AVISO_CODES.filter((c) => AVISO_META[c].tone === 'danger'), ['error']) // red only for a real system error
  assert.equal(AVISO_META.sin_grilla.tone, 'warn')
})

test('avisoOf: a hand change in Rekordbox is listed (never in no zone at all), after an open question', () => {
  assert.equal(avisoOf(entry({ manualEdit: true }), {}), 'cambio_manual')
  assert.equal(avisoOf(entry({ manualEdit: true, contentId: '9' }), questionIndex([dq('9', 'voz')])), null)
  assert.equal(zoneCounts([entry({ manualEdit: true })], []).avisos.tracks, 1)
})

test('isReadyToWrite: only a track whose writing WOULD change Rekordbox - not merely "has no questions"', () => {
  const base = { eligible: true, wouldWrite: true as boolean | null }
  assert.equal(isReadyToWrite(entry(base), {}), true)
  assert.equal(isReadyToWrite(entry({ ...base, wouldWrite: false }), {}), false)   // already written and up to date
  assert.equal(isReadyToWrite(entry({ ...base, wouldWrite: null }), {}), false)    // unknown is never "ready"
  assert.equal(isReadyToWrite(entry({ ...base, eligible: false }), {}), false)
  assert.equal(isReadyToWrite(entry({ ...base, contentId: '9' }), questionIndex([dq('9', 'frase')])), false) // a question is still open
})

test('zoneCounts: the numbers of the three cards, by the same classification the lists use', () => {
  const entries = [
    entry({ key: 'a', contentId: 'a', eligible: true, wouldWrite: true }),
    entry({ key: 'b', contentId: 'b', eligible: true, wouldWrite: false }),
    entry({ key: 'c', contentId: 'c' }),
    entry({ key: 'd', contentId: 'd', flags: [overLimit] }),
    entry({ key: 'e', contentId: 'e', status: 'fallo' }),
    entry({ key: 'f', contentId: 'f', status: 'no_importado_a_rekordbox' }),
    entry({ key: 'g', contentId: 'g', flags: [flag('NO_GRID', 'blocker')] }),
  ]
  const z = zoneCounts(entries, [dq('c', 'voz', 'v1'), dq('c', 'voz', 'v2'), dq('c', 'frase'), dq('zzz', 'compas')])
  assert.equal(z.revisar.byKind.voz, 2)
  assert.equal(z.revisar.byKind.frase, 1)
  assert.equal(z.revisar.byKind.compas, 0)            // that question belongs to a track that is not in the list
  assert.equal(z.revisar.byKind.over_limit, 1)
  assert.equal(z.revisar.questions, 4)
  assert.equal(z.revisar.tracks, 2)                   // c (questions) + d (over limit)
  assert.equal(z.escribir, 1)                         // only a: b is already written, c/d have questions
  assert.deepEqual(z.avisos.byCode, { error: 1, cambio_manual: 0, sin_grilla: 1, sin_importar: 1, sin_analizar: 0 })
  assert.equal(z.avisos.tracks, 3)
  assert.deepEqual(Object.keys(z.revisar.byKind).sort(), [...QUEUE_KINDS].sort())
})

// resultNotice: plain-language result line after answering (no "vigente" jargon).
{
  const { resultNotice } = require('../../src/prepare/reviewLogic') as typeof import('../../src/prepare/reviewLogic')
  const base = { serverMessage: 'Guardado y recalculado: el tema está al día.', status: 'vigente' }
  assert.equal(resultNotice({ ...base, remaining: 2, wouldWrite: true }), 'Quedan 2 preguntas en este tema.')
  assert.equal(resultNotice({ ...base, remaining: 1, wouldWrite: true }), 'Quedan 1 pregunta en este tema.')
  assert.equal(resultNotice({ ...base, remaining: 0, wouldWrite: true }), 'Listo. No quedan preguntas en este tema: pasó a Listos para escribir.')
  assert.ok(!/vigente/.test(resultNotice({ ...base, remaining: 0, wouldWrite: undefined })))
  assert.equal(resultNotice({ ...base, remaining: 0, wouldWrite: true, serverMessage: 'No se pudo recalcular' }), 'No se pudo recalcular')
  assert.ok(resultNotice({ ...base, remaining: 0, wouldWrite: true, serverMessage: 'Deshecho y recalculado' }).startsWith('Deshecho. '))
}
