// Tests for src/prepare/reviewLogic.ts (pure logic of the "Para revisar" UI:
// flag labels, timeline geometry, the clip URL, energy-section marking).
// Same manual runner convention as the other devserver tests:
//
//   npx tsc devserver/__tests__/reviewLogic.test.ts --outDir <tmpdir> --module commonjs \
//     --target es2020 --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/devserver/__tests__/reviewLogic.test.js
import assert from 'node:assert/strict'
import { REASON_ORDER, audibleMarker, barBeatInBar, cdjDetailDragMs, cdjDetailMsAtX, cueClipDuration, cueClipStartSeconds, cueClipUrl, cueMarkers, firstCueMs, gridMarkers, jumpByPulses, mmSs, overviewMsAtFrac, triggerMarker, SECTION_TRANSITIONS, barAtMs, closeMarkWarning, emptySectionDraft, sectionBands, sectionDraftFromSaved, sectionLandedMessage, sectionOrderErrors, sectionsComplete, sectionsHaveOrderError, snapMark, type SectionDraft } from '../../src/prepare/reviewLogic'
import { SECTION_GREY } from '../../src/app/theme'
import { oldCuesStayWarning } from '../../src/prepare/reviewLogic'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed++
  console.log(`ok - ${name}`)
}

test('mmSs: matches review_flags.py\'s own _mm_ss exactly (truncated whole seconds, not rounded)', () => {
  assert.equal(mmSs(78.7), '1:18')
  assert.equal(mmSs(409.99), '6:49')
  assert.equal(mmSs(59.9), '0:59')
  assert.equal(mmSs(60), '1:00')
  assert.equal(mmSs(5), '0:05')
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
