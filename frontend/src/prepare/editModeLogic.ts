// Pure logic for Review's "Editar cuadraturas" mode: where each quadrature sits on the Rekordbox grid, moving the
// whole grid by exact pulses (a local draft of the same decision fields the buttons already edit), and turning a
// picked colour into answers of the "Preguntas" mechanism. No React, no fetch, no DOM - tested with plain node
// (devserver/__tests__/editModeLogic.test.ts) and against the real backend (tests/test_edit_mode_v1.py).
import type { DecisionData, PreviewCue } from './reviewLogic'
import type { QuestionKind, VocalResponse } from './vocalLogic'

export type Grid = Array<[number, number]>

/** One quadrature as the `preview` command sends it when asked (scripts/rekordbox_writers/quadrature_view.py). */
export interface PreviewQuadrature {
  quadrature: number
  startMs: number
  endMs: number
  /** 1-indexed pulse of the start, counted from the first pulse of the grid (same numbering as a cue's). */
  absolutePulse: number
  endPulse: number
  stateBits: string
  colorLabel: string | null
  analyzerStartMs: number
  analyzerEndMs: number
}

export interface QuadratureInfo {
  /** The track's key in the answers mechanism (vocal_questions.context_key). */
  contentId: string
  scheme: 'HVR' | 'MVR'
  palette: Array<{ bits: string; colorLabel: string }>
  /** Which kind of answer sets each of the three bits; null = that bit cannot be set by hand (Harmony). */
  kinds: Array<QuestionKind | null>
}

// ---------------------------------------------------------------- grid helpers
/** Index of the grid pulse nearest to ``ms`` (a tie goes to the earlier one) - bar_positions.Locator.nearest_index. */
export function gridIndexAtMs(grid: Grid, ms: number): number {
  let lo = 0
  let hi = grid.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (grid[mid][0] < ms) lo = mid + 1
    else hi = mid
  }
  if (lo === 0) return 0
  if (lo >= grid.length) return grid.length - 1
  return Math.abs(grid[lo - 1][0] - ms) <= Math.abs(grid[lo][0] - ms) ? lo - 1 : lo
}

/** Bar (counted from the first pulse with beat_in_bar 1; 0 before it) and pulse of a grid index - Locator's numbering. */
export function barPulseAt(grid: Grid, index: number): { bar: number; pulse: number } | null {
  if (index < 0 || index >= grid.length) return null
  let bar = 0
  for (let i = 0; i <= index; i++) if (grid[i][1] === 1) bar++
  return { bar, pulse: grid[index][1] }
}

// ---------------------------------------------------------------- the backend's placement rule, mirrored
export interface PhasedCue {
  index: number
  /** Grid index of the pulse nearest to where the analysis put the cue (the backend's "simple" snap). */
  simpleIdx: number
}

type Corrections = Pick<DecisionData, 'phase_offset_beats' | 'global_shift' | 'cue_overrides'>

/** Where rekordbox_sync._decide_with_decision puts every non-pinned cue under ``d``: the pulse nearest to the analysis
 * plus the shift in pulses, moved to the nearest bar start of the phase (a tie goes to the earlier one), plus the bars.
 * Null when the backend would refuse it (no bar start with that phase, a cue out of the grid, two cues on one pulse).
 * ``fixed`` = grid indexes already taken by pinned cues. */
export function placeWithDecision(grid: Grid, cues: PhasedCue[], d: Corrections, fixed: number[] = []): Map<number, number> | null {
  const phase = d.phase_offset_beats
  const downs: number[] = []
  for (let q = 0; q < grid.length; q++) if ((((grid[q][1] - 1) % 4) + 4) % 4 === phase) downs.push(q)
  if (cues.length && downs.length === 0) return null
  const out = new Map<number, number>()
  const taken = new Set<number>(fixed)
  for (const c of cues) {
    const p = c.simpleIdx + d.global_shift.beats
    if (p < 0 || p >= grid.length) return null
    const t = grid[p][0]
    let j = 0
    let hi = downs.length
    while (j < hi) {
      const mid = (j + hi) >> 1
      if (grid[downs[mid]][0] < t) j = mid + 1
      else hi = mid
    }
    let k = -1
    for (const cand of [j - 1, j]) {
      if (cand < 0 || cand >= downs.length) continue
      if (k === -1 || Math.abs(grid[downs[cand]][0] - t) < Math.abs(grid[downs[k]][0] - t)) k = cand
    }
    const ov = d.cue_overrides[String(c.index)]
    k += d.global_shift.bars + (ov && ov.action === 'move' ? ov.bars : 0)
    if (k < 0 || k >= downs.length) return null
    if (taken.has(downs[k])) return null
    taken.add(downs[k])
    out.set(c.index, downs[k])
  }
  return out
}

// ---------------------------------------------------------------- move the whole grid by N pulses
export interface GridShift {
  draft: DecisionData
  /** Every movable cue lands exactly N pulses from where it is now. */
  exact: boolean
  /** cue index -> grid index after the shift (what the backend will answer for this draft). */
  positions: Map<number, number>
  /** Cues that do not move with the grid (fixed by hand, "Marcar acento aquí"). */
  pinned: number[]
}

function isPinned(d: DecisionData, index: number): boolean {
  return (d.cue_overrides[String(index)] as { action?: string } | undefined)?.action === 'pin'
}

function hasEdits(d: Corrections): boolean {
  return d.phase_offset_beats !== 0 || d.global_shift.bars !== 0 || d.global_shift.beats !== 0 || Object.keys(d.cue_overrides).length > 0
}

/** The cues of a preview that follow the grid (not removed, not pinned), with their two grid positions. */
export function movableCues(draft: DecisionData, preview: { after: PreviewCue[]; grid: Grid }): { cues: Array<PhasedCue & { nowIdx: number }>; pinned: Array<{ index: number; idx: number }> } {
  const cues: Array<PhasedCue & { nowIdx: number }> = []
  const pinned: Array<{ index: number; idx: number }> = []
  for (const c of preview.after) {
    if (c.index === null || c.ms === null) continue
    const nowIdx = c.absolutePulse != null ? c.absolutePulse - 1 : gridIndexAtMs(preview.grid, c.ms)
    if (isPinned(draft, c.index)) pinned.push({ index: c.index, idx: nowIdx })
    else if (c.simple_ms !== null) cues.push({ index: c.index, simpleIdx: gridIndexAtMs(preview.grid, c.simple_ms), nowIdx })
  }
  return { cues, pinned }
}

/**
 * "Correr toda la grilla N pulsos": the draft whose result puts every movable cue exactly ``n`` pulses from where the
 * current preview has it. Only the three fields the buttons already edit change (phase, shift in pulses, shift in
 * bars); cues fixed by hand and per-cue corrections are left as they are.
 *
 * First choice is the plain composition - phase (phase + N) mod 4, N added to the shift in pulses, multiples of 4
 * passed to bars - checked with placeWithDecision (the backend's own rule). It is not always exact: before any
 * correction the cues come from the automatic rule, not from these fields, and a cue exactly 2 pulses from two bar
 * starts is decided by the grid's millisecond rounding. In those cases the nearest equivalent combination that IS exact
 * is used instead; when none exists the closest one is returned with ``exact: false``. Null: nothing to move, or no
 * combination the backend would accept (out of the grid, two cues on one pulse, over the ±64 limit).
 */
export function shiftGridDraft(draft: DecisionData, preview: { after: PreviewCue[]; grid: Grid }, n: number): GridShift | null {
  const { cues, pinned } = movableCues(draft, preview)
  if (cues.length === 0 || preview.grid.length === 0) return null
  const pinnedIdx = pinned.map((p) => p.index)
  if (n === 0) return { draft, exact: true, positions: new Map(cues.map((c) => [c.index, c.nowIdx])), pinned: pinnedIdx }
  if (cues.some((c) => c.nowIdx + n < 0 || c.nowIdx + n >= preview.grid.length)) return null // a cue would leave the grid
  const fixed = pinned.map((p) => p.idx)
  const withFields = (phase: number, beats: number, bars: number): DecisionData => ({ ...draft, phase_offset_beats: phase, global_shift: { bars, beats } })
  const within = (d: DecisionData) => Math.abs(d.global_shift.bars) <= 64 && Math.abs(d.global_shift.beats) <= 64
  const matches = (pos: Map<number, number>) => cues.filter((c) => pos.get(c.index) === c.nowIdx + n).length

  const total = draft.global_shift.beats + n
  const carry = Math.trunc(total / 4)
  const plain = withFields((((draft.phase_offset_beats + n) % 4) + 4) % 4, total - 4 * carry, draft.global_shift.bars + carry)
  const candidates: DecisionData[] = [plain]
  // every other combination: any phase, a shift of -4..4 pulses, and the bars that make the first cue land on target
  for (let phase = 0; phase < 4; phase++) {
    for (const beats of [0, 1, -1, 2, -2, 3, -3, 4, -4]) {
      const base = placeWithDecision(preview.grid, [cues[0]], withFields(phase, beats, 0))
      const at = base?.get(cues[0].index)
      if (at === undefined) continue
      const diff = cues[0].nowIdx + n - at
      if (diff % 4 === 0) candidates.push(withFields(phase, beats, diff / 4))
    }
  }
  let best: { d: DecisionData; pos: Map<number, number>; hits: number } | null = null
  const placed: Array<{ d: DecisionData; pos: Map<number, number> }> = []
  for (const d of candidates) {
    if (!within(d) || !hasEdits(d)) continue // without edits the backend uses the automatic rule, not these fields
    const pos = placeWithDecision(preview.grid, cues, d, fixed)
    if (!pos) continue
    const hits = matches(pos)
    if (hits === cues.length) return { draft: d, exact: true, positions: pos, pinned: pinnedIdx }
    placed.push({ d, pos })
    if (!best || hits > best.hits) best = { d, pos, hits }
  }
  // No track-wide combination is exact: the cues are not all the same distance from the analysis (a tie at 2 pulses
  // decided one way for some cues and the other way for the rest, or cues already moved one by one). The cues left a
  // whole number of bars off are then corrected one by one with the existing "mover este cue N compases" field.
  let fixedUp: { d: DecisionData; pos: Map<number, number>; cost: number } | null = null
  for (const { d, pos } of placed) {
    const overrides = { ...d.cue_overrides }
    let cost = 0
    let ok = true
    for (const c of cues) {
      const diff = c.nowIdx + n - (pos.get(c.index) as number)
      if (diff === 0) continue
      const cur = overrides[String(c.index)]
      const bars = (cur && cur.action === 'move' ? cur.bars : 0) + diff / 4
      if (diff % 4 !== 0 || Math.abs(bars) > 64) { ok = false; break }
      if (bars === 0) delete overrides[String(c.index)]
      else overrides[String(c.index)] = { action: 'move', bars }
      cost++
    }
    if (!ok || (fixedUp && cost >= fixedUp.cost)) continue
    const d2 = { ...d, cue_overrides: overrides }
    const pos2 = hasEdits(d2) ? placeWithDecision(preview.grid, cues, d2, fixed) : null
    if (pos2 && matches(pos2) === cues.length) fixedUp = { d: d2, pos: pos2, cost }
  }
  if (fixedUp) return { draft: fixedUp.d, exact: true, positions: fixedUp.pos, pinned: pinnedIdx }
  return best ? { draft: best.d, exact: false, positions: best.pos, pinned: pinnedIdx } : null
}

/** "+3 pulsos" / "−1 pulso" / "sin mover". */
export function pulsesLabel(n: number): string {
  if (n === 0) return 'sin mover'
  return `${n > 0 ? '+' : '−'}${Math.abs(n)} ${Math.abs(n) === 1 ? 'pulso' : 'pulsos'}`
}

/** "compás 33 · pulso 1 → compás 33 · pulso 4" for a pulse moved by ``n`` (clamped to the grid). */
export function moveLabel(grid: Grid, fromIndex: number, n: number): string {
  const txt = (i: number) => {
    const p = barPulseAt(grid, Math.max(0, Math.min(grid.length - 1, i)))
    return p ? (p.bar >= 1 ? `compás ${p.bar} · pulso ${p.pulse}` : `antes del compás 1 · pulso ${p.pulse}`) : '—'
  }
  return `${txt(fromIndex)} → ${txt(fromIndex + n)}`
}

/** How many pulses a drag of ``deltaSeconds`` along the time axis is, at the tempo around ``atMs``. */
export function pulsesForDrag(grid: Grid, atMs: number, deltaSeconds: number): number {
  if (grid.length < 2) return 0
  const i = Math.min(grid.length - 2, gridIndexAtMs(grid, atMs))
  const beatMs = grid[i + 1][0] - grid[i][0]
  if (!(beatMs > 0)) return 0
  const n = Math.round((deltaSeconds * 1000) / beatMs)
  return n === 0 ? 0 : n // never -0
}

/** ms of the pulse ``n`` pulses after grid index ``index`` (clamped to the grid). */
export function msAtIndex(grid: Grid, index: number): number {
  return grid[Math.max(0, Math.min(grid.length - 1, index))][0]
}

// ---------------------------------------------------------------- quadratures on screen
export function quadratureAtMs(quadratures: PreviewQuadrature[], ms: number): PreviewQuadrature | null {
  return quadratures.find((q) => ms >= q.startMs && ms < q.endMs) ?? null
}

export interface EditSpan {
  startSeconds: number
  endSeconds: number
  color: string
  opacity: number
}

/** One block per quadrature, ``n`` pulses from where the preview has it (0 = where it is). */
export function quadratureSpans(quadratures: PreviewQuadrature[], grid: Grid, colorOf: (q: PreviewQuadrature) => string, opacity: number, n = 0): EditSpan[] {
  return quadratures
    .map((q) => ({
      startSeconds: (n === 0 ? q.startMs : msAtIndex(grid, q.absolutePulse - 1 + n)) / 1000,
      endSeconds: (n === 0 ? q.endMs : msAtIndex(grid, q.endPulse - 1 + n)) / 1000,
      color: colorOf(q),
      opacity,
    }))
    .filter((s) => s.endSeconds > s.startSeconds)
}

/** "Foco" view (2026-10-08): one bright span over the current doubt's own window, the rest of the track dimmed -
 * entirely via spans/opacity (CDJWaveform/CDJOverview already draw spans BEHIND every marker and the position
 * line, so this can never compete with either - no dj-ui change needed). Up to 3 spans: dim-before, the focus
 * itself, dim-after - either dim span is omitted when the focus already touches that edge of the track. */
export function focusSpans(focusStartMs: number, focusEndMs: number, durationMs: number, focusColor: string, dimColor: string, focusOpacity = 0.4, dimOpacity = 0.45): EditSpan[] {
  const start = Math.max(0, Math.min(focusStartMs, durationMs)) / 1000
  const end = Math.max(start * 1000, Math.min(focusEndMs, durationMs)) / 1000
  const spans: EditSpan[] = []
  if (start > 0) spans.push({ startSeconds: 0, endSeconds: start, color: dimColor, opacity: dimOpacity })
  if (end > start) spans.push({ startSeconds: start, endSeconds: end, color: focusColor, opacity: focusOpacity })
  if (end * 1000 < durationMs) spans.push({ startSeconds: end, endSeconds: durationMs / 1000, color: dimColor, opacity: dimOpacity })
  return spans
}

// ---------------------------------------------------------------- colour -> bits -> answers
/** Id of a staged answer - the same id the question of that quadrature has in "Preguntas" (when there is one), so a
 * colour picked here and an answer marked there are one and the same draft. */
export function stagedId(kind: QuestionKind, contentId: string, quadrature: number): string {
  return kind === 'vocal' ? `${contentId}:${quadrature}` : `${contentId}:${kind}:${quadrature}`
}

/** The quadrature's bits with the answers still marked (not applied) on top: si -> 1, no -> 0, anything else keeps it. */
export function bitsWithStaged(q: PreviewQuadrature, info: QuadratureInfo, stagedOf: (kind: QuestionKind, id: string) => VocalResponse | undefined): string {
  return info.kinds
    .map((kind, i) => {
      const r = kind ? stagedOf(kind, stagedId(kind, info.contentId, q.quadrature)) : undefined
      return r === 'si' ? '1' : r === 'no' ? '0' : q.stateBits[i]
    })
    .join('')
}

/** Whether ``bits`` can be reached from this quadrature: a bit with no answer kind (Harmony) must stay as it is. */
export function canPickBits(q: PreviewQuadrature, info: QuadratureInfo, bits: string): boolean {
  return info.kinds.every((kind, i) => kind !== null || bits[i] === q.stateBits[i])
}

export interface StageStep {
  kind: QuestionKind
  id: string
  /** null = take the mark off (the bit is back to what the analysis already says). */
  respuesta: 'si' | 'no' | null
  /** 2026-10-12: always true - picking ANY colour is the user looking at and deciding this bit, even when the
   * picked value happens to already match the automatic guess (`respuesta: null` above). Product decision: that
   * still counts as a resolved doubt - the goal is "the user reviewed it by ear", not "the user changed something".
   * Kept as its own field (rather than inferred from `respuesta !== null` downstream) so the one place that knows
   * "a colour was picked for this bit" says so explicitly, instead of every caller re-deriving it. */
  confirmed: true
}

/** What picking ``bits`` for a quadrature marks: one answer per bit that differs from the current state, and no mark
 * on the ones that already match. On a Melody track, when voice or rhythm change the melody bit is marked too (the
 * melody rule looks at voice and rhythm, so it is pinned to the picked colour). Null when the colour is not reachable. */
export function colorPickSteps(q: PreviewQuadrature, info: QuadratureInfo, bits: string): StageStep[] | null {
  if (!canPickBits(q, info, bits)) return null
  const steps: StageStep[] = []
  info.kinds.forEach((kind, i) => {
    if (!kind) return
    steps.push({ kind, id: stagedId(kind, info.contentId, q.quadrature), respuesta: bits[i] === q.stateBits[i] ? null : bits[i] === '1' ? 'si' : 'no', confirmed: true })
  })
  const melody = steps.find((s) => s.kind === 'melody')
  if (melody && melody.respuesta === null && steps.some((s) => s.kind !== 'melody' && s.respuesta !== null)) melody.respuesta = bits[0] === '1' ? 'si' : 'no'
  return steps
}

const BIT_NAME: Record<'HVR' | 'MVR', [string, string, string]> = { HVR: ['Armonía', 'Voz', 'Ritmo'], MVR: ['Melodía', 'Voz', 'Ritmo'] }

/** "Melodía + Ritmo" / "Sin melodía, voz ni ritmo". */
export function bitsText(bits: string, scheme: 'HVR' | 'MVR'): string {
  const names = BIT_NAME[scheme]
  const on = names.filter((_, i) => bits[i] === '1')
  return on.length ? on.join(' + ') : `Sin ${names[0].toLowerCase()}, voz ni ritmo`
}

export const COLOR_ES: Record<string, string> = { GREEN: 'Verde', AQUAMARINE: 'Aguamarina', YELLOW: 'Amarillo', BLUE: 'Azul', PINK: 'Rosa', PURPLE: 'Morado', ORANGE: 'Naranja', RED: 'Rojo' }
