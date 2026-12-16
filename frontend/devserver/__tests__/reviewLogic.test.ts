// Tests for src/prepare/reviewLogic.ts (pure logic of the "Para revisar" UI:
// chips/filters, draft editing, the write-button rule, timeline geometry).
// Same manual runner convention as the other devserver tests:
//
//   npx tsc devserver/__tests__/reviewLogic.test.ts --outDir <tmpdir> --module commonjs \
//     --target es2020 --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/devserver/__tests__/reviewLogic.test.js
import assert from 'node:assert/strict'
import { REASON_ORDER, categoryOf, openKinds, questionIndex, audibleMarker, barBeatInBar, cdjDetailDragMs, cdjDetailMsAtX, changeSummary, phraseLabel, reasonLabel, batchWritable, chipsFor, cueClipDuration, cueClipStartSeconds, cueClipUrl, cueMarkers, defaultDraft, draftFromEntry, draftToPayload, firstCueMs, gridMarkers, isDirty, jumpByPulses, mmSs, overviewMsAtFrac, triggerMarker, writeState, SECTION_GREY, SECTION_TRANSITIONS, barAtMs, closeMarkWarning, emptySectionDraft, sectionBands, sectionDraftFromSaved, sectionLandedMessage, sectionOrderErrors, sectionsComplete, sectionsHaveOrderError, snapMark, type SectionDraft, type PreviewCue, type ReviewEntry, type ReviewFlag, type ReviewPreview } from '../../src/prepare/reviewLogic'
import { AVISO_CODES, AVISO_META, PLAN_MISSING_WHY, QUEUE_KINDS, avisoOf, avisoWhy, isReadyToWrite, zoneCounts, type DudaQuestion } from '../../src/prepare/reviewLogic'
import { oldCuesStayWarning } from '../../src/prepare/reviewLogic'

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


test('oldCuesStayWarning: only when 0 cues are proposed AND Rekordbox still has PHA cues from before', () => {
  const cur = [{ ms: 1000, color: 1, comment: 'PHA 100' }, { ms: 9000, color: 2, comment: 'PHA 110' }]
  assert.match(oldCuesStayWarning({ after: [], currentInRekordbox: cur as never }) ?? '', /todavía tiene 2 memory cues de PHA .* NO se van a actualizar ni borrar/)
  assert.equal(oldCuesStayWarning({ after: [], currentInRekordbox: [] }), null, 'never written: nothing to warn about')
  assert.equal(oldCuesStayWarning({ after: [{ ms: 0 }] as never, currentInRekordbox: cur as never }), null, 'it still has cues: they will be written')
  assert.equal(oldCuesStayWarning(null), null)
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

test('payload: no corrections is pending (Aprobar retired) vs corrected; dirty only when corrections differ from the saved decision', () => {
  const saved = defaultDraft()
  assert.equal(draftToPayload(saved).status, 'pending')
  const edited = { ...saved, phase_offset_beats: 3 }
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

test('batch buttons: only eligible tracks that differ from Rekordbox', () => {
  const a = entry({ key: 'a', eligible: true, wouldWrite: true })
  const b = entry({ key: 'b', eligible: true, wouldWrite: false })
  const c = entry({ key: 'c', eligible: false })
  assert.deepEqual(batchWritable([a, b, c]).map((x) => x.key), ['a'])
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

// Redesign: the "Compás · pulso de cada cue según la fase" table was removed from the UI (redundant with the
// phase selector + timeline preview), but the phase-selection logic it read from - setPhase composed with
// cueComparison's byPhase column - is untouched. Pinning it here proves hiding the table didn't break phase
// selection itself, only where its result is displayed (now just the timeline).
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

test('avisoOf: analyzed but without a plan is a system error said as such; a missing audio file is its own aviso', () => {
  assert.equal(avisoOf(entry({ status: 'pendiente_de_reanalisis', hasGrid: true, planMissing: true }), {}), 'error')
  assert.equal(avisoWhy(entry({ planMissing: true }), 'error'), PLAN_MISSING_WHY)
  assert.equal(avisoWhy(entry({}), 'error'), AVISO_META.error.why)
  assert.equal(avisoOf(entry({ status: 'pendiente_de_reanalisis', hasGrid: true, audioMissing: true }), {}), 'sin_audio')
  assert.equal(avisoOf(entry({ status: 'no_importado_a_rekordbox', audioMissing: true }), {}), 'sin_importar')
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
  assert.deepEqual(z.avisos.byCode, { error: 1, cambio_manual: 0, sin_audio: 0, sin_grilla: 1, sin_importar: 1, sin_analizar: 0 })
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
