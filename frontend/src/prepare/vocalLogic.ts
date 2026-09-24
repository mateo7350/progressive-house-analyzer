// Pure logic for the "Vocales" section of Prepare: one doubt question at a time (does this quadrature have vocals?),
// its impact in plain Spanish, progress, next-question selection and the mini score chart. No React, no fetch, no
// DOM - tested with plain node (devserver/__tests__/vocalLogic.test.ts). Real decisions (the doubt band, si/no/no_se,
// cue recomputation) live in scripts/rekordbox_writers/vocal_questions.py; this file only renders and navigates.
import type { PlaylistGroup } from './reviewLogic'

export type VocalResponse = 'si' | 'no' | 'no_se'

export interface VocalCueChange {
  kind: 'added' | 'removed' | 'recolored'
  quadrature: number
  timeMs: number
  timeLabel: string
  before: string | null
  after: string | null
}

export interface VocalImpact {
  cuesBefore: number
  cuesAfter: number
  sameAsCurrent: boolean
  changes: VocalCueChange[]
  text: string
}

export interface VocalProfile {
  t0: number
  step: number
  scores: number[]
  threshold: number
  quadStart: number
  quadEnd: number
}

export interface VocalQuestion {
  id: string
  contentId: string
  track: string
  source: 'old' | 'new'
  quadrature: number
  startMs: number
  endMs: number
  startLabel: string
  endLabel: string
  coverage: number
  meanScore: number
  maxScore: number
  v1: number
  v2: number
  inBand: boolean
  reasons: string[]
  autoBit: number | null
  answer: VocalResponse | null
  answerStale: boolean
  answeredAt: string | null
  impact: { si: VocalImpact; no: VocalImpact }
  profile: VocalProfile
  groups: string[]
}

export const HELP_TEXT = 'Voz cantada o hablada, incluidos coros. No cuentan sonidos que solo parecen voz (sintetizadores o fragmentos sin palabras).'

export function isPending(q: VocalQuestion): boolean {
  return q.answer === null || q.answerStale
}

export function progressOf(questions: VocalQuestion[]): { answered: number; total: number } {
  return { answered: questions.filter((q) => !isPending(q)).length, total: questions.length }
}

/** How many PENDING vocal questions each track (by contentId) has - the "Preguntas de voz sin responder" chip in
 * "Para revisar" used to show no number at all (the flag itself was already correct, just a static label with no
 * count attached). Keyed by contentId so a caller can look up a specific track's own count in O(1). */
export function pendingCountByContentId(questions: VocalQuestion[]): Map<string, number> {
  const counts = new Map<string, number>()
  for (const q of questions) {
    if (!isPending(q)) continue
    counts.set(q.contentId, (counts.get(q.contentId) ?? 0) + 1)
  }
  return counts
}

export function progressText(progress: { answered: number; total: number }): string {
  return `${progress.answered} de ${progress.total} respondidas`
}

export const ANSWER_LABEL: Record<VocalResponse, string> = { si: 'Sí', no: 'No', no_se: 'No sé' }

export function answerStatusLabel(q: VocalQuestion): string {
  if (q.answer === null) return 'Sin responder'
  if (q.answerStale) return `${ANSWER_LABEL[q.answer]} (vieja: cambió el análisis)`
  return ANSWER_LABEL[q.answer]
}

/** Index of the question to show next after answering ``fromIndex``: the next pending one, wrapping around; -1 if none is left. */
export function nextPendingIndex(questions: VocalQuestion[], fromIndex: number): number {
  const n = questions.length
  for (let step = 1; step <= n; step++) {
    const i = (fromIndex + step) % n
    if (isPending(questions[i])) return i
  }
  return -1
}

/** Context padding clipUrl() asks the server for, in seconds - shared with clipDuration() so both always agree. */
export const CLIP_CONTEXT_PAD_SECONDS = 3

/** URL of the audio fragment for one question (server resolves the real path; nothing here names a filesystem path).
 * `full: true` streams the WHOLE track instead of a pad-bounded clip (point 2's "reproducción extendida real") -
 * `pad` is ignored server-side in that case. */
export function clipUrl(question: Pick<VocalQuestion, 'contentId' | 'quadrature'>, pad = CLIP_CONTEXT_PAD_SECONDS, full = false): string {
  const params = new URLSearchParams({ contentId: question.contentId, quadrature: String(question.quadrature), pad: String(pad) })
  if (full) params.set('full', '1')
  return `/api/rekordbox-review/vocal-audio?${params.toString()}`
}

/**
 * Exact duration (seconds) of the clip clipUrl() serves - computed from data the backend already sent (the
 * question's profile), not from the browser parsing the streamed ffmpeg mp3. A piped/streamed mp3 has no reliable
 * duration in its container, so <audio>.duration from `loadedmetadata` is commonly 0, NaN or Infinity for it; the
 * backend (scripts/rekordbox_writers/review_api.py: cmd_vocal_audio_info) knows the real answer because it built
 * the clip itself: start = max(0, quadStart - pad), duration = quadEnd + pad - start. profile.t0 is that same
 * `start` (vocal_questions.build_questions uses the identical formula with the same pad), so this reproduces the
 * backend's number exactly without a second network round trip.
 */
export function clipDuration(profile: Pick<VocalProfile, 't0' | 'quadEnd'>, pad = CLIP_CONTEXT_PAD_SECONDS): number {
  return Math.max(0, profile.quadEnd + pad - profile.t0)
}

/** Widest context clipUrl()/vocal-audio-info accept ("escuchar más contexto" - point 2). */
export const EXTENDED_CLIP_CONTEXT_PAD_SECONDS = 10

/** Duration for an arbitrary pad (e.g. the widened context above), mirroring the backend's own formula
 * (review_api.py: cmd_vocal_audio_info) exactly: clipDuration() above only works for its own default pad, because
 * profile.t0 was computed by vocal_questions.build_questions() with THAT pad baked in - a different pad needs the
 * clip's own start recomputed from quadStart, not read back from t0. */
export function clipDurationForPad(profile: Pick<VocalProfile, 'quadStart' | 'quadEnd'>, pad: number): number {
  const start = Math.max(0, profile.quadStart - pad)
  return Math.max(0, profile.quadEnd + pad - start)
}

/** Absolute track position (ms) of ``clipSeconds`` into a clip served with the given pad - the inverse of the
 * backend's `start = max(0, quadStart - pad)` (cmd_vocal_audio_info) - used to turn "where the player's currentTime
 * is right now" into a real track position when marking the accent beat while listening. In `full` (whole-track)
 * mode the clip's own start is track position 0, so the player's currentTime already IS the track position. */
export function absoluteMsInClip(profile: Pick<VocalProfile, 'quadStart'>, pad: number, clipSeconds: number, full = false): number {
  if (full) return Math.round(clipSeconds * 1000)
  const start = Math.max(0, profile.quadStart - pad)
  return Math.round((start + clipSeconds) * 1000)
}

export interface ChartPoint {
  x: number
  y: number
  score: number
  aboveThreshold: boolean
}

export interface ChartModel {
  points: ChartPoint[]
  thresholdY: number
  quadStartX: number
  quadEndX: number
  width: number
  height: number
}

/** Geometry for the mini score chart: one point per profile sample, the threshold line, and the quadrature's own span. */
export function chartModel(profile: VocalProfile, opts: { width: number; height: number }): ChartModel {
  const totalDur = Math.max(1e-6, profile.step * profile.scores.length)
  const x = (t: number) => ((t - profile.t0) / totalDur) * opts.width
  const y = (s: number) => opts.height - Math.max(0, Math.min(1, s)) * opts.height
  return {
    width: opts.width,
    height: opts.height,
    points: profile.scores.map((s, i) => ({ x: x(profile.t0 + i * profile.step + profile.step / 2), y: y(s), score: s, aboveThreshold: s >= profile.threshold })),
    thresholdY: y(profile.threshold),
    quadStartX: x(profile.quadStart),
    quadEndX: x(profile.quadEnd),
  }
}

export function coveragePercentLabel(coverage: number): string {
  return `${Math.round(coverage * 100)}%`
}

// ---------------------------------------------------------------- Siguiente/Anterior skip already-answered
/** Index of the nearest still-PENDING question strictly before (-1) or after (+1) ``fromIndex``, with no
 * wrap-around, or -1 if there isn't one in that direction. Used by the manual Anterior/Siguiente buttons so an
 * already-answered quadrature - whether answered on its own or via "aplicar a las otras dudas del track" - is
 * skipped instead of shown again. */
export function adjacentPendingIndex(questions: VocalQuestion[], fromIndex: number, direction: 1 | -1): number {
  for (let i = fromIndex + direction; i >= 0 && i < questions.length; i += direction) {
    if (isPending(questions[i])) return i
  }
  return -1
}

// ---------------------------------------------------------------- one audio clip at a time
/** Ids of every registered "Vocales" audio player except ``playingId`` - the ones that must be paused so only one
 * clip (the question's own player, or any expanded batch-sibling's player) ever plays at once. */
export function othersToPause(registeredIds: string[], playingId: string): string[] {
  return registeredIds.filter((id) => id !== playingId)
}

// ---------------------------------------------------------------- batch apply within the same track
// After answering a question, the other still-pending doubtful quadratures of the SAME track can be answered the
// same way in one go - but ONLY after the user sees the exact list and confirms it (each item pre-selected but
// individually removable). Nothing here ever applies an answer by itself.
export interface VocalSibling {
  quadrature: number
  startLabel: string
  endLabel: string
  coverage: number
  correlation: number
  /** Score-curve correlation >= the server's documented threshold: shown first, flagged "muy parecida". */
  similar: boolean
}

/** Server already sorts similar-first; this only re-affirms that order for display (belt-and-braces, no re-ranking). */
export function sortSiblings(siblings: VocalSibling[]): VocalSibling[] {
  return [...siblings].sort((a, b) => (Number(b.similar) - Number(a.similar)) || b.correlation - a.correlation || a.quadrature - b.quadrature)
}

/** Every sibling starts checked (the common case: the user wants to apply to all of them); unchecking one excludes it. */
export function defaultBatchSelection(siblings: VocalSibling[]): Set<number> {
  return new Set(siblings.map((s) => s.quadrature))
}

export function toggleBatchSelection(selected: Set<number>, quadrature: number): Set<number> {
  const next = new Set(selected)
  if (next.has(quadrature)) next.delete(quadrature)
  else next.add(quadrature)
  return next
}

export function selectedQuadratures(siblings: VocalSibling[], selected: Set<number>): number[] {
  return siblings.filter((s) => selected.has(s.quadrature)).map((s) => s.quadrature)
}

export function batchButtonLabel(siblings: VocalSibling[]): string {
  return `Aplicar esta respuesta a las otras ${siblings.length} ${siblings.length === 1 ? 'duda' : 'dudas'} de este track`
}

export function batchConfirmLabel(count: number): string {
  return count === 0 ? 'Elegí al menos una cuadratura' : `Aplicar a ${count} ${count === 1 ? 'cuadratura' : 'cuadraturas'}`
}

// ---------------------------------------------------------------- optimistic local updates (no full re-fetch)
// Answering/undoing (single or batch) used to call the server's full question list again - reads the whole
// library, spawns Python, takes seconds, and a click made while that was in flight could land on stale data or
// get lost. The fix: apply the known result to local state immediately; only a playlist change re-fetches the
// whole list. This never invents data - it only sets the fields the app itself just told the server to set.

/** New ``questions`` array with the given track's ``quadratures`` marked with ``answer`` (null = undone). */
export function applyLocalAnswer(questions: VocalQuestion[], contentId: string, quadratures: number[], answer: VocalResponse | null, answeredAt: string | null): VocalQuestion[] {
  const set = new Set(quadratures)
  return questions.map((q) => (q.contentId === contentId && set.has(q.quadrature) ? { ...q, answer, answerStale: false, answeredAt } : q))
}

/** "Eliminar track": every question belonging to ``contentId`` disappears from the list (all its quadraturas at
 * once) - a deleted track is gone from Rekordbox, so none of its doubts are answerable anymore. */
export function removeTrackQuestions(questions: VocalQuestion[], contentId: string): VocalQuestion[] {
  return questions.filter((q) => q.contentId !== contentId)
}

/** New ``groups`` array with ``delta`` applied to the "pending" count of every group in ``groupIds`` (never below 0) -
 * keeps the playlist tab counters correct without re-fetching every group's count from the server. */
export function adjustGroupPending(groups: PlaylistGroup[], groupIds: string[], delta: number): PlaylistGroup[] {
  const ids = new Set(groupIds)
  return groups.map((g) => (ids.has(g.id) ? { ...g, pending: Math.max(0, (g.pending ?? 0) + delta) } : g))
}

/**
 * The full VocalQuestion for a batch sibling (a VocalSibling only carries the display summary the server built,
 * not its own audio/chart data). A sibling is, by construction, another doubtful quadrature of the SAME track -
 * exactly the criterion the already-loaded ``questions`` list was built with - so it is normally already present
 * there under id `${contentId}:${quadrature}`; this looks it up instead of asking the server again. `undefined`
 * only in the rare case the local list hasn't caught up yet (e.g. right after a playlist change).
 */
export function findQuestion(questions: VocalQuestion[], contentId: string, quadrature: number): VocalQuestion | undefined {
  return questions.find((q) => q.contentId === contentId && q.quadrature === quadrature)
}

// ---------------------------------------------------------------- "Ir a donde detectó voz"
/**
 * Seconds INTO THE CLIP (0 = profile.t0, the same origin <audio>.currentTime uses) of the first sample where the
 * score crosses the vocal threshold, restricted to the quadrature's OWN span (not the padding context) - lets the
 * user jump straight to it instead of listening to the whole fragment to decide. The memory cue still marks the
 * whole quadrature; this only speeds up the listening. `null` when nothing in the quadrature crosses the
 * threshold (there is nowhere useful to jump to).
 */
export function firstVocalHitOffsetSeconds(profile: VocalProfile): number | null {
  for (let i = 0; i < profile.scores.length; i++) {
    const center = profile.t0 + i * profile.step + profile.step / 2
    if (center < profile.quadStart || center > profile.quadEnd) continue
    if (profile.scores[i] >= profile.threshold) return Math.max(0, center - profile.t0)
  }
  return null
}
