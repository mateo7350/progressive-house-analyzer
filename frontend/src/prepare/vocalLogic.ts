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
  /** 2026-10-12: session-local only (never sent by the server) - true once the user picked ANY colour touching
   * this bit this session, even one that left it at the automatic guess (editModeLogic.StageStep.confirmed). Lets
   * "I looked at this and the automatic guess was right" count as resolved, same as an explicit answer - see
   * isPending below and withLocalAnswer, which is how this field actually gets set on a question. */
  confirmed?: boolean
  impact: { si: VocalImpact; no: VocalImpact }
  profile: VocalProfile
  groups: string[]
  /** "Preguntas" (2026-10-02): which bit this question answers. Absent = 'vocal' (the vocal list never sends it). */
  kind?: QuestionKind
  /** Melody: per-bar share of melody frames (8 values), own melodic bars, median melody pitch (Hz). */
  bars?: number[]
  ownBars?: number
  f0?: number | null
  /** Rhythm: rhythm activity of this and the previous quadrature, and the track's threshold. */
  activity?: number
  previousActivity?: number | null
  threshold?: number
}

/** Which bit a "Preguntas" question answers. */
export type QuestionKind = 'vocal' | 'melody' | 'rhythm'
export const QUESTION_KINDS: QuestionKind[] = ['vocal', 'melody', 'rhythm']
export const KIND_LABEL: Record<QuestionKind, string> = { vocal: 'Voz', melody: 'Melodía', rhythm: 'Ritmo' }
export const QUESTION_TEXT: Record<QuestionKind, string> = {
  vocal: '¿Esta cuadratura contiene voz?',
  melody: '¿Esta cuadratura tiene melodía?',
  rhythm: '¿Esta cuadratura tiene ritmo?',
}

export const HELP_TEXT = 'Voz cantada o hablada, incluidos coros. No cuentan sonidos que solo parecen voz (sintetizadores o fragmentos sin palabras).'
export const HELP_TEXT_BY_KIND: Record<QuestionKind, string> = {
  vocal: HELP_TEXT,
  melody: 'Una línea melódica que se reconoce: lead, hook, arpegio protagonista o melodía vocal. No cuentan el bajo, un pad sostenido ni una sola nota repetida.',
  rhythm: 'El groove sigue sonando: kick y percusión llevando el pulso. No cuenta un break o un filtro donde el kick desaparece.',
}
export const CHART_CAPTION: Record<QuestionKind, string> = {
  vocal: 'Línea punteada: nivel a partir del cual el sistema considera que hay voz. Puntos verdes: donde lo detectó. Franja: esta cuadratura.',
  melody: 'Barras: proporción de melodía detectada en cada uno de los 8 compases. Línea punteada: 10 % (a partir de ahí el compás cuenta como melódico).',
  rhythm: 'Actividad rítmica de la cuadratura anterior, esta (franja) y la siguiente. Línea punteada: umbral del tema.',
}

/** The kind of a question (the vocal list never sends one). */
export function kindOf(q: Pick<VocalQuestion, 'kind'>): QuestionKind {
  return q.kind ?? 'vocal'
}

/** One-line facts under the track name: vocal keeps its exact wording; melody/rhythm show what the doubt rests on. */
export function questionFactsLine(q: VocalQuestion): string {
  const kind = kindOf(q)
  if (kind === 'melody') return `compases con melodía: ${q.ownBars ?? 0} de 8${q.f0 ? ` · nota mediana ${Math.round(q.f0)} Hz` : ''}`
  if (kind === 'rhythm') return `actividad rítmica ${q.activity?.toFixed(2) ?? '-'}${q.previousActivity != null ? ` (antes ${q.previousActivity.toFixed(2)})` : ''} · umbral ${q.threshold?.toFixed(2) ?? '-'}`
  return `cobertura real ${coveragePercentLabel(q.coverage)}`
}

export function isPending(q: VocalQuestion): boolean {
  return (q.answer === null && !q.confirmed) || q.answerStale
}

/** The one place that applies this session's local overlay (a staged answer, or a plain "confirmed" with no
 * staged value) on top of a question's own server fields - shared by every caller that needs "is this resolved
 * RIGHT NOW, without waiting for Aplicar" (mixedDisplay in ReviewSection.tsx, displayQuestions in VocalSection.tsx,
 * and the "virtual" projections both use right after a pick, before React has re-rendered the real staged/confirmed
 * state). A staged answer or a confirm both resolve the question AND clear `answerStale` - once the user has looked
 * at it this session, the "the analysis changed under your old answer" warning no longer applies to this question
 * (it still applies to every question neither staged nor confirmed yet, which is why isPending above still checks
 * `answerStale` on its own - see 2026-10-11 diagnosis). Returns `q` itself (no new object) when neither applies, so
 * a `.map()` over mostly-untouched questions doesn't needlessly break reference equality on every item. */
export function withLocalAnswer(q: VocalQuestion, staged: VocalResponse | undefined, confirmed: boolean): VocalQuestion {
  if (staged === undefined && !confirmed) return q
  return { ...q, answer: staged ?? q.answer, confirmed: true, answerStale: false }
}

/** The first question of this track (by contentId) whose quadrature is one of `quadratures` - used by a cue flag's
 * clickable time ("Responder") to find whether a real doubt question backs that window, regardless of answered
 * status (point: "si hay una pregunta para esa cuadratura" - not "si está sin responder"). `contentId` must already
 * be the question-matching key (reviewLogic.questionContentId(entry)), never entry.contentId directly for a "new"
 * track - see that function's own header for why those two differ once a track is imported into Rekordbox. */
export function findQuestionForQuadratures(questions: VocalQuestion[], contentId: string | null, quadratures: number[]): VocalQuestion | undefined {
  if (!contentId || quadratures.length === 0) return undefined
  return questions.find((q) => q.contentId === contentId && quadratures.includes(q.quadrature))
}

export function progressOf(questions: VocalQuestion[]): { answered: number; total: number } {
  return { answered: questions.filter((q) => !isPending(q)).length, total: questions.length }
}

/** Voice/Melody/Rhythm doubts of ONE track, mixed into a single sequence ordered by position in the track (not
 * grouped by kind) - the "Foco" view (2026-10-08) recorrs them all as one list, each question's own `kind`
 * (defaults to 'vocal' via kindOf) is its type label. Every existing per-kind helper (isPending, nextPendingIndex,
 * adjacentPendingIndex, progressOf, answerStatusLabel...) already operates on a plain VocalQuestion[], so this is
 * the only new function the merge needed - navigation, progress and "already answered" are all reused unchanged.
 * `contentId` must be reviewLogic.questionContentId(entry), never entry.contentId directly - same reasoning as
 * findQuestionForQuadratures above. A track with no melody (H-V-R scheme) simply never has melody-kind questions
 * to begin with (build_bit_questions returns [] when has_melody(ctx) is false) - no special-casing needed here. */
export function mixedDoubts(vocal: VocalQuestion[], melody: VocalQuestion[] | undefined, rhythm: VocalQuestion[] | undefined, contentId: string | null): VocalQuestion[] {
  if (!contentId) return []
  const of = (qs: VocalQuestion[] | undefined) => (qs ?? []).filter((q) => q.contentId === contentId)
  return [...of(vocal), ...of(melody), ...of(rhythm)].sort((a, b) => a.startMs - b.startMs)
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
    const q = questions[i]
    if (q && isPending(q)) return i
  }
  return -1
}

/** Context clipUrl() asks the server for by default, in seconds: 0 = exactly the quadrature (8 bars), nothing
 * before/after. "Escuchar más contexto" widens it to EXTENDED_CLIP_CONTEXT_PAD_SECONDS. */
export const CLIP_CONTEXT_PAD_SECONDS = 0

/** The context vocal_questions.build_questions() bakes into question.profile (t0 = quadStart - this): what the mini
 * chart spans. Independent of what is played. */
export const PROFILE_CONTEXT_PAD_SECONDS = 3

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
export function clipDuration(profile: Pick<VocalProfile, 't0' | 'quadEnd'>, pad = PROFILE_CONTEXT_PAD_SECONDS): number {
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
    const q = questions[i]
    if (q && isPending(q)) return i
  }
  return -1
}

// ---------------------------------------------------------------- one audio clip at a time
/** Ids of every registered "Vocales" audio player except ``playingId`` - the ones that must be paused so only one
 * clip (the question's own player, or any expanded batch-sibling's player) ever plays at once. */
export function othersToPause(registeredIds: string[], playingId: string): string[] {
  return registeredIds.filter((id) => id !== playingId)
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

// ---------------------------------------------------------------- "Ir a donde detectó voz"
/**
 * Seconds INTO THE CLIP (0 = profile.t0, the same origin <audio>.currentTime uses) of the first sample where the
 * score crosses the vocal threshold, restricted to the quadrature's OWN span (not the padding context) - lets the
 * user jump straight to it instead of listening to the whole fragment to decide. The memory cue still marks the
 * whole quadrature; this only speeds up the listening. `null` when nothing in the quadrature crosses the
 * threshold (there is nowhere useful to jump to).
 */
/** Where "Ir a donde detectó voz" must seek in the clip actually playing: the first vocal hit converted from the
 * profile's origin (t0) to the clip's own start - max(0, quadStart - pad), or 0 for the whole track. */
export function jumpTargetInClip(profile: VocalProfile, pad: number, full = false): number | null {
  const hit = firstVocalHitOffsetSeconds(profile)
  if (hit === null) return null
  const clipStart = full ? 0 : Math.max(0, profile.quadStart - pad)
  return Math.max(0, profile.t0 + hit - clipStart)
}

export function firstVocalHitOffsetSeconds(profile: VocalProfile): number | null {
  for (let i = 0; i < profile.scores.length; i++) {
    const center = profile.t0 + i * profile.step + profile.step / 2
    if (center < profile.quadStart || center > profile.quadEnd) continue
    if ((profile.scores[i] ?? 0) >= profile.threshold) return Math.max(0, center - profile.t0)
  }
  return null
}
