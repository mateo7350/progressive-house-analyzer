// Tests for src/prepare/editModeLogic.ts (Review's "Editar cuadraturas": moving the grid by pulses, quadrature
// blocks, colour -> answers) and src/app/playbackRate.ts (the shared x1 / x1.5 / x2 speed). The equivalence of
// shiftGridDraft with the REAL backend rule is tested in tests/test_edit_mode_v1.py; here, the pure pieces.
// Same manual runner convention as the other devserver tests:
//
//   npx tsc devserver/__tests__/editModeLogic.test.ts --outDir <tmpdir> --module commonjs \
//     --target es2020 --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/devserver/__tests__/editModeLogic.test.js
import assert from 'node:assert/strict'
import {
  barPulseAt, bitsText, bitsWithStaged, canPickBits, colorPickSteps, focusSpans, gridIndexAtMs, moveLabel, movableCues, placeWithDecision, pulsesForDrag, pulsesLabel,
  quadratureAtMs, quadratureSpans, shiftGridDraft, stagedId, type Grid, type PreviewQuadrature, type QuadratureInfo,
} from '../../src/prepare/editModeLogic'
import type { DecisionData, PreviewCue } from '../../src/prepare/reviewLogic'
import { PLAYBACK_RATES, applyPlaybackRate, cyclePlaybackRate, getPlaybackRate, nextPlaybackRate, playbackRateLabel, setPlaybackRate } from '../../src/app/playbackRate'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed++
  console.log(`ok - ${name}`)
}

// 125 BPM (480 ms a pulse), the first pulse of the grid is pulse 3 of a bar: bar 1 starts at index 2
const grid: Grid = Array.from({ length: 400 }, (_, i) => [100 + 480 * i, ((2 + i) % 4) + 1] as [number, number])
const draft = (phase = 0, bars = 0, beats = 0, cue_overrides: DecisionData['cue_overrides'] = {}): DecisionData => ({ status: 'pending', phase_offset_beats: phase, global_shift: { bars, beats }, cue_overrides })
const cue = (index: number, at: number, simple = at): PreviewCue => ({ index, ms: grid[at][0], simple_ms: grid[simple][0], absolutePulse: at + 1 } as PreviewCue)
const quad = (n: number, startIdx: number, bits: string): PreviewQuadrature => ({
  quadrature: n, startMs: grid[startIdx][0], endMs: grid[startIdx + 32][0], absolutePulse: startIdx + 1, endPulse: startIdx + 33, stateBits: bits, colorLabel: 'GREEN',
  analyzerStartMs: grid[startIdx][0] + 5, analyzerEndMs: grid[startIdx + 32][0] + 5,
})
const MVR: QuadratureInfo = { contentId: '123', scheme: 'MVR', palette: [], kinds: ['melody', 'vocal', 'rhythm'] }
const HVR: QuadratureInfo = { contentId: '123', scheme: 'HVR', palette: [], kinds: [null, 'vocal', 'rhythm'] }

test('gridIndexAtMs: nearest pulse, a tie goes to the earlier one, clamped at both ends', () => {
  assert.equal(gridIndexAtMs(grid, 100), 0)
  assert.equal(gridIndexAtMs(grid, 100 + 480 * 7 + 200), 7)
  assert.equal(gridIndexAtMs(grid, 100 + 480 * 7 + 241), 8)
  assert.equal(gridIndexAtMs(grid, 100 + 480 * 7 + 240), 7)
  assert.equal(gridIndexAtMs(grid, -5000), 0)
  assert.equal(gridIndexAtMs(grid, 1e9), 399)
})

test('barPulseAt: bar counted from the first pulse 1 of the grid (0 before it)', () => {
  assert.deepEqual(barPulseAt(grid, 0), { bar: 0, pulse: 3 })
  assert.deepEqual(barPulseAt(grid, 2), { bar: 1, pulse: 1 })
  assert.deepEqual(barPulseAt(grid, 9), { bar: 2, pulse: 4 })
  assert.equal(barPulseAt(grid, 400), null)
})

test('placeWithDecision: nearest bar start of the phase, plus shift and per-cue bars; refusals are null', () => {
  const cues = [{ index: 0, simpleIdx: 34 }, { index: 1, simpleIdx: 66 }]
  assert.deepEqual([...placeWithDecision(grid, cues, draft(0))!], [[0, 34], [1, 66]]) // already on pulse 1
  assert.deepEqual([...placeWithDecision(grid, cues, draft(1))!], [[0, 35], [1, 67]])
  assert.deepEqual([...placeWithDecision(grid, cues, draft(3))!], [[0, 33], [1, 65]])
  assert.deepEqual([...placeWithDecision(grid, cues, draft(0, 2, 1))!], [[0, 42], [1, 74]])
  assert.deepEqual([...placeWithDecision(grid, cues, draft(0, 0, 0, { 1: { action: 'move', bars: -1 } }))!], [[0, 34], [1, 62]])
  assert.equal(placeWithDecision(grid, cues, draft(0, -20, 0)), null) // out of the grid
  assert.equal(placeWithDecision(grid, cues, draft(0, 0, 0, { 1: { action: 'move', bars: -8 } })), null) // two cues on one pulse
  assert.equal(placeWithDecision(grid, cues, draft(0), [66]), null) // on top of a pinned cue
})

test('shiftGridDraft: the plain composition - phase + N, N to the shift in pulses, multiples of 4 to bars', () => {
  const preview = { grid, after: [cue(0, 35, 34), cue(1, 67, 66), cue(2, 131, 130)] } // result of phase 1
  const base = draft(1)
  for (const [n, phase, bars, beats] of [[1, 2, 0, 1], [2, 3, 0, 2], [3, 0, 0, 3], [4, 1, 1, 0], [5, 2, 1, 1], [-1, 0, 0, -1], [-4, 1, -1, 0], [-6, 3, -1, -2]]) {
    const r = shiftGridDraft(base, preview, n)!
    assert.equal(r.exact, true, `N=${n}`)
    assert.deepEqual([r.draft.phase_offset_beats, r.draft.global_shift.bars, r.draft.global_shift.beats], [phase, bars, beats], `N=${n}`)
    assert.deepEqual([...r.positions], [[0, 35 + n], [1, 67 + n], [2, 131 + n]], `N=${n}`)
    assert.deepEqual(r.draft.cue_overrides, {})
  }
  assert.equal(shiftGridDraft(base, preview, 0)!.draft, base) // nothing to do: the very same draft
})

test('shiftGridDraft: from the automatic proposal (no correction) the result is still exactly N pulses', () => {
  // the automatic rule left every cue 2 pulses after its nearest pulse; the draft says nothing about it
  const preview = { grid, after: [cue(0, 36, 34), cue(1, 68, 66)] }
  for (const n of [-7, -4, -1, 1, 2, 3, 4, 9]) {
    const r = shiftGridDraft(draft(), preview, n)!
    assert.equal(r.exact, true, `N=${n}`)
    assert.deepEqual([...r.positions], [[0, 36 + n], [1, 68 + n]], `N=${n}`)
    assert.deepEqual([...placeWithDecision(grid, [{ index: 0, simpleIdx: 34 }, { index: 1, simpleIdx: 66 }], r.draft)!], [...r.positions])
  }
  // N = -2 would be "phase 0, no shift": that is the automatic rule again, so an equivalent WITH an edit is used
  const back = shiftGridDraft(draft(), preview, -2)!
  assert.equal(back.exact, true)
  assert.ok(back.draft.phase_offset_beats !== 0 || back.draft.global_shift.bars !== 0 || back.draft.global_shift.beats !== 0)
})

test('shiftGridDraft: cues fixed by hand stay; removed cues are ignored; out of the grid is refused', () => {
  const pin = { action: 'pin', ms: grid[90][0] } as unknown as DecisionData['cue_overrides'][string]
  const base = draft(1, 0, 0, { 1: pin })
  const preview = { grid, after: [cue(0, 35, 34), cue(1, 90, 90), cue(2, 131, 130)] }
  assert.deepEqual(movableCues(base, preview).pinned, [{ index: 1, idx: 90 }])
  const r = shiftGridDraft(base, preview, 3)!
  assert.equal(r.exact, true)
  assert.deepEqual(r.pinned, [1])
  assert.deepEqual([...r.positions], [[0, 38], [2, 134]])
  assert.deepEqual(r.draft.cue_overrides, { 1: pin })
  assert.equal(shiftGridDraft(base, preview, -40), null) // the first cue would leave the grid
  assert.equal(shiftGridDraft(base, preview, 300), null)
  assert.equal(shiftGridDraft(draft(0, 0, 0, { 0: pin }), { grid, after: [cue(0, 90, 90)] }, 2), null) // nothing movable
  assert.equal(shiftGridDraft(base, { grid: [], after: [] }, 2), null)
})

test('shiftGridDraft: cues that are not all the same distance from the analysis are corrected one by one', () => {
  // a tie at 2 pulses decided up for cue 0 and down for cue 1: no track-wide combination moves both exactly 1 pulse
  const preview = { grid, after: [cue(0, 36, 34), cue(1, 64, 66)] }
  const r = shiftGridDraft(draft(2), preview, 1)!
  assert.equal(r.exact, true)
  assert.deepEqual([...r.positions].sort(), [[0, 37], [1, 65]])
  assert.equal(Object.values(r.draft.cue_overrides).filter((o) => o.action === 'move').length, 1)
})

test('labels: pulses and "compás · pulso → compás · pulso"', () => {
  assert.equal(pulsesLabel(3), '+3 pulsos')
  assert.equal(pulsesLabel(-1), '−1 pulso')
  assert.equal(pulsesLabel(0), 'sin mover')
  assert.equal(moveLabel(grid, 2, 3), 'compás 1 · pulso 1 → compás 1 · pulso 4')
  assert.equal(moveLabel(grid, 2, -2), 'compás 1 · pulso 1 → antes del compás 1 · pulso 3')
  assert.equal(moveLabel(grid, 130, 4), 'compás 33 · pulso 1 → compás 34 · pulso 1')
})

test('pulsesForDrag: a drag along the time axis in whole pulses, at the local tempo', () => {
  assert.equal(pulsesForDrag(grid, 20000, 0.48), 1)
  assert.equal(pulsesForDrag(grid, 20000, 0.2), 0)
  assert.equal(pulsesForDrag(grid, 20000, -1.5), -3)
  assert.equal(Object.is(pulsesForDrag(grid, 20000, -0.1), 0), true)
  assert.equal(pulsesForDrag([], 0, 3), 0)
})

test('quadratures: the one under a time, and one block each (moved N pulses while dragging)', () => {
  const qs = [quad(1, 2, '000'), quad(2, 34, '101')]
  assert.equal(quadratureAtMs(qs, grid[2][0])?.quadrature, 1)
  assert.equal(quadratureAtMs(qs, grid[34][0] - 1)?.quadrature, 1)
  assert.equal(quadratureAtMs(qs, grid[34][0])?.quadrature, 2)
  assert.equal(quadratureAtMs(qs, 0), null)
  assert.equal(quadratureAtMs(qs, grid[66][0]), null)
  const at = quadratureSpans(qs, grid, (q) => q.stateBits, 0.3)
  assert.deepEqual(at, [{ startSeconds: grid[2][0] / 1000, endSeconds: grid[34][0] / 1000, color: '000', opacity: 0.3 }, { startSeconds: grid[34][0] / 1000, endSeconds: grid[66][0] / 1000, color: '101', opacity: 0.3 }])
  const moved = quadratureSpans(qs, grid, (q) => q.stateBits, 0.3, 3)
  assert.deepEqual(moved.map((s) => [s.startSeconds, s.endSeconds]), [[grid[5][0] / 1000, grid[37][0] / 1000], [grid[37][0] / 1000, grid[69][0] / 1000]])
  assert.equal(quadratureSpans(qs, grid, (q) => q.stateBits, 0.3, -500).length, 0) // pushed off the grid: nothing to draw
})

test('focusSpans ("Foco", 2026-10-08): a bright focus span plus a dim span before and after it, never competing with markers/playhead (those are drawn on top, by CDJWaveform/CDJOverview itself)', () => {
  const s = focusSpans(10000, 20000, 60000, '#ff0000', '#000000', 0.4, 0.45)
  assert.deepEqual(s, [
    { startSeconds: 0, endSeconds: 10, color: '#000000', opacity: 0.45 },
    { startSeconds: 10, endSeconds: 20, color: '#ff0000', opacity: 0.4 },
    { startSeconds: 20, endSeconds: 60, color: '#000000', opacity: 0.45 },
  ])
})

test('focusSpans: the focus touching either edge of the track omits that side\'s dim span instead of a zero-width one', () => {
  assert.deepEqual(focusSpans(0, 10000, 60000, '#f00', '#000'), [
    { startSeconds: 0, endSeconds: 10, color: '#f00', opacity: 0.4 },
    { startSeconds: 10, endSeconds: 60, color: '#000', opacity: 0.45 },
  ])
  assert.deepEqual(focusSpans(50000, 60000, 60000, '#f00', '#000'), [
    { startSeconds: 0, endSeconds: 50, color: '#000', opacity: 0.45 },
    { startSeconds: 50, endSeconds: 60, color: '#f00', opacity: 0.4 },
  ])
})

test('focusSpans: clamps a focus window that runs past either end of the track instead of drawing outside it', () => {
  assert.deepEqual(focusSpans(-5000, 20000, 60000, '#f00', '#000'), [
    { startSeconds: 0, endSeconds: 20, color: '#f00', opacity: 0.4 },
    { startSeconds: 20, endSeconds: 60, color: '#000', opacity: 0.45 },
  ])
  assert.deepEqual(focusSpans(50000, 90000, 60000, '#f00', '#000'), [
    { startSeconds: 0, endSeconds: 50, color: '#000', opacity: 0.45 },
    { startSeconds: 50, endSeconds: 60, color: '#f00', opacity: 0.4 },
  ])
})

test('stagedId is the id the question of that quadrature has in "Preguntas"', () => {
  assert.equal(stagedId('vocal', '123', 7), '123:7')
  assert.equal(stagedId('melody', '123', 7), '123:melody:7')
  assert.equal(stagedId('rhythm', 'pha_ab', 12), 'pha_ab:rhythm:12')
})

test('a picked colour becomes one answer per bit that changes; matching bits lose their mark', () => {
  const q = quad(7, 34, '101')
  assert.deepEqual(colorPickSteps(q, MVR, '001'), [
    { kind: 'melody', id: '123:melody:7', respuesta: 'no', confirmed: true }, { kind: 'vocal', id: '123:7', respuesta: null, confirmed: true }, { kind: 'rhythm', id: '123:rhythm:7', respuesta: null, confirmed: true }])
  // the very colour it has: every mark comes off
  assert.deepEqual(colorPickSteps(q, MVR, '101')!.map((s) => s.respuesta), [null, null, null])
  // voice or rhythm change on a Melody track: the melody bit is pinned to the picked colour too
  assert.deepEqual(colorPickSteps(q, MVR, '111')!.map((s) => s.respuesta), ['si', 'si', null])
  assert.deepEqual(colorPickSteps(q, MVR, '100')!.map((s) => s.respuesta), ['si', null, 'no'])
  assert.deepEqual(colorPickSteps(q, MVR, '010')!.map((s) => s.respuesta), ['no', 'si', 'no'])
})

test('without melody the first bit (Harmony) cannot be changed by hand', () => {
  const q = quad(7, 34, '101')
  assert.equal(canPickBits(q, HVR, '111'), true)
  assert.equal(canPickBits(q, HVR, '011'), false)
  assert.equal(colorPickSteps(q, HVR, '011'), null)
  assert.deepEqual(colorPickSteps(q, HVR, '110'), [{ kind: 'vocal', id: '123:7', respuesta: 'si', confirmed: true }, { kind: 'rhythm', id: '123:rhythm:7', respuesta: 'no', confirmed: true }])
  assert.equal(canPickBits(q, MVR, '011'), true)
})

test('bitsWithStaged: the marked answers on top of the analysis (no sé keeps the analysis)', () => {
  const q = quad(7, 34, '101')
  const staged: Record<string, 'si' | 'no' | 'no_se'> = { '123:melody:7': 'no', '123:7': 'si', '123:rhythm:7': 'no_se' }
  assert.equal(bitsWithStaged(q, MVR, (_k, id) => staged[id]), '011')
  assert.equal(bitsWithStaged(q, HVR, (_k, id) => staged[id]), '111') // harmony has no answer kind
  assert.equal(bitsWithStaged(q, MVR, () => undefined), '101')
})

test('bitsText names the bits of each scheme', () => {
  assert.equal(bitsText('101', 'MVR'), 'Melodía + Ritmo')
  assert.equal(bitsText('110', 'HVR'), 'Armonía + Voz')
  assert.equal(bitsText('000', 'MVR'), 'Sin melodía, voz ni ritmo')
})

test('playback speed: x1 -> x1.5 -> x2 -> x1, kept outside any player', () => {
  assert.deepEqual([...PLAYBACK_RATES], [1, 1.5, 2])
  assert.equal(nextPlaybackRate(1), 1.5)
  assert.equal(nextPlaybackRate(1.5), 2)
  assert.equal(nextPlaybackRate(2), 1)
  assert.equal(nextPlaybackRate(0.75), 1)
  assert.equal(playbackRateLabel(1.5), 'x1.5')
  setPlaybackRate(1)
  assert.equal(cyclePlaybackRate(), 1.5)
  assert.equal(getPlaybackRate(), 1.5) // a player created now starts at the chosen speed
  const audio = { playbackRate: 1, defaultPlaybackRate: 1 } as HTMLAudioElement
  applyPlaybackRate(audio, getPlaybackRate())
  assert.deepEqual([audio.playbackRate, audio.defaultPlaybackRate], [1.5, 1.5]) // default too: a source load resets to it
  assert.equal(cyclePlaybackRate(), 2)
  assert.equal(cyclePlaybackRate(), 1)
  applyPlaybackRate(null, 2) // no element yet: nothing to do
})

console.log(`\n${passed} tests passed`)
