// Pure logic for the "Para revisar" section of Prepare: types of the review
// endpoints, chips/filters, draft-decision editing, the write-button rule and
// the mini-timeline geometry. No React, no fetch, no DOM - so it can be
// tested with plain node (devserver/__tests__/reviewLogic.test.ts).
//
// Principle mirrored from the backend: Rekordbox decides where the beats are,
// the user decides where the bar starts when there is doubt, and the app
// never overwrites a user correction (stale decisions are shown, not erased).

import type { PreviewQuadrature, QuadratureInfo } from './editModeLogic'
import type { PLAN_STATUSES } from '../api/reviewSchemas'

export type Severity = 'blocker' | 'review' | 'info' | 'retained'
export type DecisionStatus = 'pending' | 'approved' | 'corrected'

export interface ReviewFlag {
  code: string
  severity: Severity
  reason_es: string
  data: Record<string, unknown>
}

// 2026-11-13 (contrato único, point 4 - CORRECTION after a real build error): 'move' looked removable at
// first (human_cue_decision_conflicts() always reports an unconditional conflict for it, never actually
// repositioning a cue in a NEW HARM plan - exactly like 'delete's own real but limited consumer) - but
// editModeLogic.ts's own grid-drag interaction (shiftGridDraft, the richer feature behind dragging a block
// in the Timeline) computes and stores REAL 'move' cue_overrides under the hood; removing the type broke
// that real, working feature at compile time (tsc -b caught it before this ever shipped). Only the two
// narrow, redundant "mover un cue 1 compás" buttons that duplicated the SAME override by hand - never the
// drag feature itself, not touched - were removed, per the user's own "sacá el botón roto" wording.
export type CueOverride = { action: 'move'; bars: number } | { action: 'delete' }

/** "Dudas" (2026-11-13, contrato único): the new, unified schema - compás/frase/voz/conflictos de cues,
 * mixed by real (contentId, seconds) position - never a cuadratura index. melody/rhythm (H/V/R) are GONE;
 * see review_questions_v1.open_dudas_questions()'s own docstring (the backend's one source of truth for
 * this shape) for why. */
export type DudaKind = 'compas' | 'frase' | 'voz' | 'cue_conflict'

export interface DudaCandidate {
  bar_residue?: number
  phrase_residue?: number
  origin_beat: number
  label: string
  seconds?: number
  mmss?: string
}

export interface DudaQuestion {
  id: string
  kind: DudaKind
  contentId: string
  seconds: number | null
  bar: number | null
  pulse: number | null
  barLabel: string
  /** THE question, in the backend's own words (review_questions_v1.QUESTION_PROMPT) - the screen never retypes it. */
  message: string
  /** What the button that closes the question without choosing does, said as its consequence; null = the kind has no such button. */
  closeLabel: string | null
  /** compás/frase: the technical reason PHA asks (collapsed on screen, never the question itself). */
  detail?: string | null
  // compás/frase only
  candidates?: DudaCandidate[]
  barStatus?: string
  fixGridOption?: { label: string; explanation: string } | null
  // voz only
  endSeconds?: number
  quadrature?: number
  currentVocal?: number | null
  realCoverage?: number | null
  /** an old-era answer this question is about, e.g. "el 28/9 dijiste «hay voz» en 2:10–2:26" */
  context?: string
  // cue_conflict only
  conflictKind?: string
  /** when you deleted a cue here (seconds), and where the new plan wants one */
  humanTime?: number
  newCueSeconds?: number
}

export const DUDA_KIND_LABEL: Record<DudaKind, string> = {
  compas: 'Compás', frase: 'Frase', voz: 'Voz', cue_conflict: 'Conflicto de cue',
}

/** Every kind of question the person can be asked: the backend's four, plus the one the compression could not solve
 * (a track that still has more cues than Rekordbox admits - it is answered by choosing which cue to remove). */
export type QueueKind = DudaKind | 'over_limit'
export const QUEUE_KINDS: readonly QueueKind[] = ['compas', 'frase', 'voz', 'cue_conflict', 'over_limit']
export const QUEUE_KIND_LABEL: Record<QueueKind, string> = { ...DUDA_KIND_LABEL, over_limit: 'Demasiados cues' }

export interface DecisionData {
  status: DecisionStatus
  phase_offset_beats: number
  global_shift: { bars: number; beats: number }
  cue_overrides: Record<string, CueOverride>
  decided_at?: string | null
}

/** Phrase rule: cues aligned to phrase starts (bar = anchor bar + multiples of 8), anchored at the first audible sound. */
export interface PhraseInfo {
  status: 'ALIGNED' | 'UNCERTAIN' | 'NO_ANCHOR' | 'NO_DATA'
  reason: string
  anchorBar: number | null
  shiftBeats: number | null
  confidence: string | null
}

/** Every status a plan can have - single source: the zod enum in api/reviewSchemas (PLAN_STATUSES). */
export type PlanStatus = (typeof PLAN_STATUSES)[number]

/** The four things a plan status can MEAN for the person looking at the list. Exactly one per status, no default. */
export type StatusClass =
  | 'duda'          // something the person can resolve (bloqueado: a compás question is open)
  | 'aviso_proceso' // something has to be DONE, but it is not a question (import / analyze / wait for the recalculation)
  | 'error'         // the system failed: shown as an error, never as "all good"
  | 'al_dia'        // vigente

/** The ONE classification of a plan status. The `never` in the default branch makes this fail to COMPILE when a new
 * status is added to PLAN_STATUSES without being classified here - the bug it replaces (a blocked track falling into
 * "Sin dudas") came from deciding by elimination: whatever was not recognised silently counted as fine. */
export function classifyStatus(status: PlanStatus): StatusClass {
  switch (status) {
    case 'bloqueado': return 'duda'
    case 'pendiente_de_reanalisis': return 'aviso_proceso' // "importá o analizá en Rekordbox"
    case 'no_importado_a_rekordbox': return 'aviso_proceso'
    case 'desactualizado': return 'aviso_proceso' // transitory: "recalculando" (answers recalculate the track at once)
    case 'fallo': return 'error'
    case 'vigente': return 'al_dia'
    default: {
      const unclassified: never = status
      return unclassified
    }
  }
}

export interface ReviewEntry {
  /** Energy sections (the 4 transitions): nothing marked / some / all four decided. Only for tracks with a plan. */
  sectionsState?: 'sin_marcar' | 'parciales' | 'completas'
  /** Writing this track WOULD change Rekordbox (dry_run's WOULD_WRITE); false = Rekordbox already has these cues; null = unknown. */
  wouldWrite?: boolean | null
  key: string
  contentId: string | null
  trackId: string | null
  source: 'old' | 'new' | 'dev'
  name: string
  path: string
  proposedCues: number
  /** Plan status from the backend: vigente / bloqueado (compás sin resolver) / desactualizado / pendiente_de_reanalisis / ... */
  status: PlanStatus
  flags: ReviewFlag[]
  summary: { blockers: string[]; reviews: string[]; auto_eligible: boolean; doubt_score: number }
  decision: DecisionData
  stale: boolean
  eligible: boolean
  eligibilityReason: string | null
  inRekordbox: boolean
  hasGrid: boolean
  dbMatchesDecision: boolean | null
  stateHash: string | null
  phrase?: PhraseInfo | null
  /** True when the cues were recomputed from a "Vocales" answer - the track must be re-approved, never auto-written. */
  vocalChanged?: boolean
  /** Memory cues in Rekordbox PHA does not recognise (no "PHA xxx" comment): writing REPLACES them. */
  manualCues?: number
  /** Section hot cues the next write puts on pads A–E, and the pads it leaves alone and why. */
  sectionPads?: number
  padNotes?: string[]
  /** Section hot cues mate moved or edited in Rekordbox that PHA can take as the new mark. */
  /** Something PHA wrote was changed by hand in Rekordbox: the track is not written. */
  manualEdit?: boolean
  takeableHotCues?: number
  /** Playlist group ids this track belongs to (see playlistLogic.ts); ["none"] = "Sin playlist". */
  groups?: string[]
}

/** One playlist/folder group, as returned by review-list / vocal-list (scripts/rekordbox_writers/playlists_readonly.py). */
export interface PlaylistGroup {
  id: string
  name: string
  kind: 'rekordbox' | 'm3u8' | 'registry' | 'none'
  label: string
  active: boolean
  total: number
  questions?: number | null
  pending?: number | null
}

// ---------------------------------------------------------------- user-defined libraries
// Purely organizational grouping the user creates/names/assigns tracks to (Library view) - NOT the old/new/dev
// `source` above, which is a technical pipeline-provenance tag untouched by this. A track belongs to at most one
// library at a time; `assignments` maps a track's key (same scheme as everywhere else in this file) to a library id,
// with no entry meaning "unassigned" (never a track disappearing - see track_libraries.py's own docstring).
export interface TrackLibrary {
  id: string
  name: string
  createdAt: string
}

// 2026-10-14 (Library tab-badge bug): generic over `{key}`, same convention as filterByLibrary below, so a caller
// can pass REAL review.entries AND Library's own "sin analizar todavía" virtual rows (registryKey(...)-keyed, see
// libraryUnanalyzedLogic.ts) in ONE combined list - these badges must count the exact same universe LibraryView.tsx
// actually renders, or they silently drift the moment anything virtual gets assigned a library (confirmed: the
// Unassigned tab already read "(12)" while rendering 16 rows, because only review.entries was ever counted here).
export function libraryCounts<T extends { key: string }>(entries: T[], assignments: Record<string, string>): Map<string, number> {
  const counts = new Map<string, number>()
  for (const e of entries) {
    const id = assignments[e.key]
    if (id) counts.set(id, (counts.get(id) ?? 0) + 1)
  }
  return counts
}

export function unassignedCount<T extends { key: string }>(entries: T[], assignments: Record<string, string>): number {
  return entries.filter((e) => !assignments[e.key]).length
}

/** PHA library filter for "Para revisar": ALL_LIBRARIES = every track, UNASSIGNED_LIBRARY = tracks in no library,
 * otherwise a library id. Read-only over data/track_libraries.json (the same assignments the Library view uses). */
export const ALL_LIBRARIES = '__all_libraries__'
export const UNASSIGNED_LIBRARY = '__unassigned__'

export function filterByLibrary<T extends { key: string }>(items: T[], assignments: Record<string, string>, libraryId: string): T[] {
  if (libraryId === ALL_LIBRARIES) return items
  if (libraryId === UNASSIGNED_LIBRARY) return items.filter((i) => !assignments[i.key])
  return items.filter((i) => assignments[i.key] === libraryId)
}

export interface PreviewCue {
  index: number | null
  cue: string
  state_bits: string
  color_label: string | null
  color: number | null
  analyzer_ms: number
  ms: number | null
  simple_ms: number | null
  beat_in_bar: number | null
  shift_beats: number | null
  offset_ms: number | null
  /** Bar N (counted from the first beat_in_bar==1 of the Rekordbox grid) and pulse M (= beat_in_bar, cycles 1..4)
   * the cue sits on. */
  bar: number | null
  pulse: number | null
  /** The cue's pulse counted from the very first pulse of the track (1-indexed), never resetting per bar - unlike
   * `pulse` above. Only meaningful together with `bar`; not used by the existing bar/pulse comparison table. */
  absolutePulse?: number | null
  /** The projected state run's own start_quadrature (src/memory_cue_projection.py) - same numbering "Vocales"
   * already shows as "Cuadratura N". Not every source populates it (old plans built before this field existed),
   * so it's nullable even though it's a stable value once present, not a runtime measurement. */
  quadrature?: number | null
  /** 'MVR' on a Melody V1 track (first bit = Melody instead of Harmony); absent = the usual H/V/R. */
  state_scheme?: string
  /** Where the ANALYZER itself put the cue (proposal rows only). */
  analyzer_bar?: number | null
  analyzer_pulse?: number | null
}

export interface BarPos {
  ms: number
  bar: number
  pulse: number
  offset_ms: number
}

export interface PhaseCue {
  index: number | null
  ms: number | null
  bar: number | null
  pulse: number | null
  shift_beats: number | null
}

/** What every cue would read if the real bar started on the given pulse (same corrections, only the phase changes). */
export interface PhaseOption {
  pulse: number
  sentence: string
  status: string
  reasons: string[]
  cues: PhaseCue[]
}

export interface CurrentCue {
  ms: number
  color: number
  comment: string
  bar: number | null
  pulse: number | null
}

export interface ReviewPreview extends Omit<ReviewEntry, 'groups'> {
  after: PreviewCue[]
  proposal: PreviewCue[]
  afterStatus: string
  afterReasons: string[]
  afterWarnings: string[]
  currentInRekordbox: CurrentCue[]
  /** Only when the cues changed because of vocal answers ("Cambió por tu respuesta de voz"): the cues as they were
   * BEFORE those answers, snapped exactly like ``after`` - see vocalChangeDiff(). */
  vocalBefore?: PreviewCue[] | null
  phases: Record<string, PhaseOption>
  firstAudible: BarPos | null
  analyzerBeat1: BarPos | null
  bar1Ms: number | null
  grid: Array<[number, number]>
  firstAudibleMs: number | null
  manualCues: number
  rekordboxOpen: boolean
  /** Only when the preview was asked for them ("Editar cuadraturas"): every quadrature on the grid, and what the
   * editor needs to turn a colour into answers. ``quadratureInfo`` null = the track has no stored analysis context. */
  quadratures?: PreviewQuadrature[] | null
  quadratureInfo?: QuadratureInfo | null
  /** The 4 energy-section transitions as last answered, with where the plan snapped each (see SectionsPanelData). */
  sections?: SectionsPanelData
  /** "Qué decidió PHA": informational notes (replaced answers, hidden cues, ties left Neutral...). Never questions, never a counter. */
  phaDecided?: PhaDecidedNote[]
}

// ---------------------------------------------------------------- labels / chips
// Every code here is one the backend can REALLY produce through the HARM pipeline (harm_review_v1.track_entry ->
// review_flags.compute_flags). The two-way contract test (tests/test_review_flag_labels_contract.py writes
// devserver/__tests__/fixtures/producible_flag_codes.json; reviewLogic.test.ts compares it with these two lists) fails if a
// label exists for a code nobody produces, or a produced code has no label.
export const REASON_LABEL: Record<string, string> = {
  NO_GRID: 'Sin grilla',
  OVER_LIMIT: 'Más de 10 cues',
  UNIFIED_PHASE: 'Compás/frase',
  ARC_LOW_BAND_FALLBACK: 'Color por banda grave',
}

export const REASON_ORDER = ['NO_GRID', 'OVER_LIMIT', 'UNIFIED_PHASE', 'ARC_LOW_BAND_FALLBACK']

export function reasonLabel(code: string): string {
  return REASON_LABEL[code] ?? code
}

export interface Chip {
  code: string
  label: string
  severity: Severity
  title: string
}

export function chipsFor(entry: ReviewEntry): Chip[] {
  const chips = [...entry.flags]
    .sort((a, b) => REASON_ORDER.indexOf(a.code) - REASON_ORDER.indexOf(b.code))
    .map((f) => ({ code: f.code, label: reasonLabel(f.code), severity: f.severity, title: f.reason_es }))
  // a status that is not "al día" gets its own chip (a blocked / failed track used to show none at all)
  const statusChip = STATUS_CHIP[classifyStatus(entry.status)]
  return statusChip ? [{ code: `STATUS_${entry.status.toUpperCase()}`, label: STATUS_LABEL[entry.status], severity: statusChip, title: STATUS_LABEL[entry.status] }, ...chips] : chips
}

const STATUS_CHIP: Record<StatusClass, 'blocker' | 'review' | 'info' | null> = { duda: 'review', aviso_proceso: 'info', error: 'blocker', al_dia: null }
const STATUS_LABEL: Record<PlanStatus, string> = {
  vigente: 'Al día', bloqueado: 'Compás sin resolver', desactualizado: 'Recalculando…',
  pendiente_de_reanalisis: 'Importá o analizá en Rekordbox', fallo: 'Error del sistema', no_importado_a_rekordbox: 'No está en Rekordbox',
}

/** "Alineado a la frase, compás N" (high confidence, applied automatically) or why the rule could not decide; null when not relevant. */
export function phraseLabel(entry: Pick<ReviewEntry, 'phrase'>): string | null {
  const p = entry.phrase
  if (!p) return null
  if (p.status === 'ALIGNED') {
    const moved = p.shiftBeats ? ` · cues corridos ${p.shiftBeats > 0 ? '+' : '−'}${Math.abs(p.shiftBeats)} ${Math.abs(p.shiftBeats) === 1 ? 'pulso' : 'pulsos'}` : ''
    return `Alineado a la frase, compás ${p.anchorBar}${moved}`
  }
  if (p.status === 'UNCERTAIN') return `Frase incierta: ${p.reason}`
  if (p.status === 'NO_ANCHOR') return `Regla de frase no aplicada: ${p.reason}`
  return null
}

/** Splits a ReviewEntry.name (e.g. "Guy Didden — Orange Clouds") into {artist, title} on the em-dash separator
 * already used throughout this file's own row labels - falls back to an empty artist with the whole name in
 * `title` when there's no separator (an irregular file name, not worth guessing further). Shared by Pipeline
 * (PrepareView.tsx, for the Section Ground Truth editor's header) and Library (LibraryView.tsx, for its Track
 * column) - the only two places that need to show a real ReviewEntry as "artist / title" instead of one string. */
export function splitArtistTitle(name: string): { artist: string; title: string } {
  const idx = name.indexOf(' — ')
  if (idx === -1) return { artist: '', title: name }
  return { artist: name.slice(0, idx), title: name.slice(idx + 3) }
}

export function decisionLabel(entry: ReviewEntry): string {
  if (entry.stale) return 'Decisión vieja'
  return { pending: 'Sin aprobar', approved: 'Aprobado', corrected: 'Corregido' }[entry.decision.status]
}

// ---------------------------------------------------------------- list / filters
export function normalizePath(p: string | null | undefined): string {
  return (p ?? '').replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase()
}

export function findEntryByPath(entries: ReviewEntry[], audioPath: string | undefined | null): ReviewEntry | undefined {
  const want = normalizePath(audioPath)
  return want ? entries.find((e) => normalizePath(e.path) === want) : undefined
}

/** Looks up a "Para revisar" entry by contentId - used by "Vocales" ("Ver este track en «Para revisar»") to jump
 * straight to the track a vocal answer just recomputed cues for, without the user having to search for it. */
export function findEntryByContentId(entries: ReviewEntry[], contentId: string | undefined | null): ReviewEntry | undefined {
  return contentId ? entries.find((e) => e.contentId === contentId) : undefined
}

/** The key vocal/melody/rhythm questions actually use for this entry - mirrors the Python pipeline's own
 * vocal_questions.context_key() (ctx["content_id"] or f"pha_{track_id}"): a New Official Library track's questions
 * are always keyed by its pipeline trackId (pha_<trackId>), even after the track gets imported into Rekordbox -
 * unlike entry.contentId itself, which DOES switch from null to the real Rekordbox content_id once imported (see
 * review_api.py's entry()). Matching vocal/melody/rhythm questions against entry.contentId directly silently found
 * nothing for any already-imported "new" track (2026-10-08 bug: "Preguntas" looked empty/muted even with real
 * unanswered questions - e.g. 3 real melody questions on an imported track, invisible because of this). 'old' and
 * 'dev' tracks are unaffected either way: their own context_id already equals entry.contentId from the start. */
export function questionContentId(entry: Pick<ReviewEntry, 'source' | 'trackId' | 'contentId'>): string | null {
  if (entry.source === 'new') return entry.trackId ? `pha_${entry.trackId}` : null
  return entry.contentId
}

/** m:ss, truncated to whole seconds - mirrors review_flags.py's own `_mm_ss` exactly, so a clickable time button
 * reads the same as the flag's own Spanish text ("en 1:18, 6:49, 7:04"). */
export function mmSs(seconds: number): string {
  const s = Math.floor(seconds)
  const m = Math.floor(s / 60)
  return `${m}:${String(s % 60).padStart(2, '0')}`
}

/** DOM id of ReviewSection's root - "Vocales" scrolls to it after selecting a track, since both sections share the same Prepare page. */
export const REVIEW_SECTION_ANCHOR_ID = 'prepare-review-section'

/** A flag severity that actually counts as a doubt - 'info' (e.g. UNIFIED_PHASE for a visible but non-blocking
 * autocorrection) is shown as a chip like any other but never makes a track "con dudas" on its own. */
function isDoubtfulFlag(f: Pick<ReviewFlag, 'severity'>): boolean {
  return f.severity !== 'info'
}

/** Which kinds of question are open on this track: the ones Dudas lists for it, plus the compás question a BLOQUEADO plan
 * always has (so a blocked track is a doubt even before the Dudas list has loaded). */
export type QuestionIndex = Readonly<Record<string, readonly DudaKind[]>>

export function questionIndex(questions: ReadonlyArray<Pick<DudaQuestion, 'contentId' | 'kind'>>): QuestionIndex {
  const out: Record<string, DudaKind[]> = {}
  for (const q of questions) {
    const kinds = (out[q.contentId] ??= [])
    if (!kinds.includes(q.kind)) kinds.push(q.kind)
  }
  return out
}

export function openKinds(e: Pick<ReviewEntry, 'contentId' | 'status'> & { flags?: ReviewFlag[] }, qi: QuestionIndex): QueueKind[] {
  const kinds: QueueKind[] = [...((e.contentId ? qi[e.contentId] : undefined) ?? [])]
  if (classifyStatus(e.status) === 'duda' && !kinds.includes('compas')) kinds.push('compas')
  // OVER_LIMIT is only ever raised when compression found no fit: that IS a question (which cue to remove), not a notice
  if (e.status === 'vigente' && (e.flags ?? []).some((f) => f.code === 'OVER_LIMIT')) kinds.push('over_limit')
  return kinds
}

/** The four things a track in the list can be, exactly one each (the status classification, applied to the whole screen):
 *  - duda: something only the person can answer - an open compás / frase / voz / conflict-of-cues question.
 *  - proceso: something has to be DONE (import / analyze in Rekordbox, or wait for a recalculation) - not a question.
 *  - error: the system failed on this track.
 *  - al_dia: nothing is waiting on the person. */
export type ReviewCategory = 'duda' | 'proceso' | 'error' | 'al_dia'

export function categoryOf(e: Pick<ReviewEntry, 'contentId' | 'status'> & { flags?: ReviewFlag[] }, qi: QuestionIndex): ReviewCategory {
  const asked = openKinds(e, qi).length > 0
  const cls = classifyStatus(e.status)
  switch (cls) {
    case 'error': return 'error'
    case 'duda': return 'duda'
    case 'aviso_proceso': return asked ? 'duda' : 'proceso'
    case 'al_dia': return asked ? 'duda' : 'al_dia'
    default: {
      const unclassified: never = cls
      return unclassified
    }
  }
}

/** The recalculation to HARM (2026-11-02) replaced every plan; an approval made before it was made on a plan that no longer
 * exists. Information about the track, never a flag. */
export const HARM_CUTOVER_DATE = '2026-11-02'
export function staleApprovalNote(e: Pick<ReviewEntry, 'stale' | 'decision'>): string | null {
  if (!e.stale) return null
  const day = (e.decision.decided_at ?? '').slice(0, 10)
  return day && day < HARM_CUTOVER_DATE ? 'aprobación anterior al cambio a HARM' : 'aprobación de un plan que cambió'
}

/** The list as it will be once the approvals being saved land: shown right away (the list does not wait for the
 * server). A failed save is NOT applied, so its track goes back into «Con dudas». Never used for what gets written
 * (that follows the server's own eligibility). */
export function withPendingApprovals(entries: ReviewEntry[], saves: Record<string, PendingSave>): ReviewEntry[] {
  if (!Object.values(saves).some((s) => s.status === 'saving')) return entries
  return entries.map((e) => {
    const s = saves[e.key]
    return s?.status === 'saving' ? { ...e, stale: false, decision: { ...e.decision, status: s.optimisticStatus } } : e
  })
}


/** Whether the "Corregir cues" tab has anything to actually correct - the tab always renders (never removed), but
 * a track whose only flag is "preguntas de voz sin responder" has nothing wrong with its cues specifically; used to
 * show that tab in a muted style instead of hiding it. */
export function hasCueDoubts(e: Pick<ReviewEntry, 'flags' | 'stale'>): boolean {
  return e.stale || e.flags.length > 0
}

/** "Para revisar": TODOS (con dudas) + Q_<kind> (one kind of question) + PROCESO + ERRORES + AL_DIA.
 * "Escribir": PENDIENTES_ESCRIBIR + APROBADOS + ESCRIBIBLES. Any other value is a flag code (a chip). */
export type ReviewFilter = `SECC_${'sin_marcar' | 'parciales' | 'completas'}` | 'TODOS' | 'PROCESO' | 'ERRORES' | 'AL_DIA' | 'PENDIENTES_ESCRIBIR' | 'APROBADOS' | 'ESCRIBIBLES' | `Q_${DudaKind}` | string

export function filterEntries(entries: ReviewEntry[], filter: ReviewFilter, query = '', qi: QuestionIndex = {}): ReviewEntry[] {
  const q = query.trim().toLowerCase()
  return entries.filter((e) => {
    if (q && !e.name.toLowerCase().includes(q)) return false
    const cat = categoryOf(e, qi)
    if (filter === 'TODOS') return cat === 'duda'
    if (filter.startsWith('Q_')) return openKinds(e, qi).some((k) => `Q_${k}` === filter)
    if (filter.startsWith('SECC_')) return e.status === 'vigente' && e.sectionsState === filter.slice(5)
    if (filter === 'PROCESO') return cat === 'proceso'
    if (filter === 'ERRORES') return cat === 'error'
    if (filter === 'AL_DIA') return cat === 'al_dia'
    if (filter === 'ESCRIBIBLES') return cat === 'duda' || cat === 'al_dia' // nothing to process, nothing failed
    if (filter === 'APROBADOS') return e.decision.status !== 'pending' && !e.stale && (cat === 'duda' || cat === 'al_dia')
    if (filter === 'PENDIENTES_ESCRIBIR') return e.eligible && e.dbMatchesDecision !== true // exactly batchWritable()
    return e.flags.some((f) => f.code === filter)
  })
}

export function countByReason(entries: ReviewEntry[]): Array<{ code: string; count: number }> {
  const counts = new Map<string, number>()
  for (const e of entries) for (const f of e.flags) counts.set(f.code, (counts.get(f.code) ?? 0) + 1)
  return [...counts.entries()].map(([code, count]) => ({ code, count })).sort((a, b) => REASON_ORDER.indexOf(a.code) - REASON_ORDER.indexOf(b.code))
}

/** Tracks the batch button would write: approved, current, no blocker, and different from what Rekordbox has. */
export function batchWritable(entries: ReviewEntry[]): ReviewEntry[] {
  return entries.filter((e) => e.eligible && e.dbMatchesDecision !== true)
}

/** Row mark "Escrito ✓" / "Pendiente" for an approved track: 'pending' is exactly the «Pendientes de escribir»
 * filter (= batchWritable), 'written' is a current approval Rekordbox already holds. Null otherwise (not approved,
 * or approved but blocked/stale - its own reason is shown elsewhere). */
export function writeMark(e: Pick<ReviewEntry, 'eligible' | 'dbMatchesDecision' | 'decision' | 'stale'>): 'written' | 'pending' | null {
  if (e.eligible && e.dbMatchesDecision !== true) return 'pending'
  if (e.decision.status !== 'pending' && !e.stale && e.dbMatchesDecision === true) return 'written'
  return null
}

export function cleanPending(entries: ReviewEntry[]): ReviewEntry[] {
  return entries.filter((e) => e.inRekordbox && e.summary.auto_eligible && e.decision.status === 'pending')
}

// ---------------------------------------------------------------- draft editing
export function defaultDraft(): DecisionData {
  return { status: 'pending', phase_offset_beats: 0, global_shift: { bars: 0, beats: 0 }, cue_overrides: {} }
}

export function draftFromEntry(e: Pick<ReviewEntry, 'decision'>): DecisionData {
  const d = e.decision
  return {
    status: d.status,
    phase_offset_beats: d.phase_offset_beats ?? 0,
    global_shift: { bars: d.global_shift?.bars ?? 0, beats: d.global_shift?.beats ?? 0 },
    cue_overrides: JSON.parse(JSON.stringify(d.cue_overrides ?? {})) as DecisionData['cue_overrides'],
  }
}

/** The draft the editor should actually start from (2026-10-21 fix). A `stale` decision was taken against cues
 * that no longer exist (the analysis or grid changed since) - its phase/corrimiento/cue_overrides are index-based
 * and can point at entirely different cues now (confirmed real cases: a "move -8 compases" valid for an old,
 * longer cue list lands out of the grid entirely against today's shorter one, SNAP_GUARD; or the same override
 * count now exceeds CUE_LIMIT). Pre-loading it as the live draft made the editor fail with a confusing technical
 * error the instant it opened, before the user touched anything. A stale decision is still shown (never erased -
 * see decisionLabel/staleDecisionSummary), just not reused as if it still applied: the draft starts clean so the
 * user decides again against the CURRENT cues. A non-stale decision is unaffected - still pre-loaded as always. */
export function initialDraftFor(e: Pick<ReviewEntry, 'decision' | 'stale'>): DecisionData {
  return e.stale ? defaultDraft() : draftFromEntry(e)
}

/** Short reference text for a stale decision's old corrections, so the user can see what they had decided before
 * without it being silently discarded or reapplied. Empty string when the old decision had no corrections at all
 * (a plain approval - nothing to show beyond "Decisión vieja" itself). */
export function staleDecisionSummary(d: DecisionData): string {
  const parts: string[] = []
  if (d.phase_offset_beats) parts.push(`fase ${barBeatInBar(d.phase_offset_beats)}`)
  if (d.global_shift.bars || d.global_shift.beats) parts.push(`corrimiento global ${globalShiftText(d.global_shift)}`)
  const overrides = Object.values(d.cue_overrides)
  if (overrides.length) {
    const moved = overrides.filter((o) => o.action === 'move').length
    const deleted = overrides.filter((o) => o.action === 'delete').length
    const bits = []
    if (moved) bits.push(`${moved} ${moved === 1 ? 'cue movido' : 'cues movidos'}`)
    if (deleted) bits.push(`${deleted} ${deleted === 1 ? 'cue quitado' : 'cues quitados'}`)
    parts.push(bits.join(', '))
  }
  return parts.join(' · ')
}

export function hasCorrections(d: DecisionData): boolean {
  return d.phase_offset_beats !== 0 || d.global_shift.bars !== 0 || d.global_shift.beats !== 0 || Object.keys(d.cue_overrides).length > 0
}

/** 2026-11-13 (contrato único, point 4): "Aprobar" is retired - it saved a status the real write path
 * never reads (confirmed: harm_write_v1/cmd_write never consult review_decisions.usable() at all). What
 * "Guardar" actually saves now is just the real cue edits ("Quitar"/"Devolver"); status is a pure,
 * automatic consequence of whether there are any - 'approved' is never set by this app going forward
 * (a track whose OLD decision still has it keeps displaying correctly, just unreachable from here on). */
export function draftToPayload(d: DecisionData): Omit<DecisionData, 'decided_at'> {
  return {
    status: hasCorrections(d) ? 'corrected' : 'pending',
    phase_offset_beats: d.phase_offset_beats,
    global_shift: { ...d.global_shift },
    cue_overrides: JSON.parse(JSON.stringify(d.cue_overrides)) as DecisionData['cue_overrides'],
  }
}

function core(d: DecisionData) {
  return JSON.stringify({ p: d.phase_offset_beats, g: d.global_shift, o: d.cue_overrides })
}

/** Same corrections (status ignored): is there anything unsaved? */
export function sameCorrections(a: DecisionData, b: DecisionData): boolean {
  return core(a) === core(b)
}

/** Unsaved changes vs the stored decision. A pending track is never "dirty" until the user changes something. */
export function isDirty(draft: DecisionData, saved: DecisionData): boolean {
  return !sameCorrections(draft, saved)
}

export function setPhase(d: DecisionData, phase: number): DecisionData {
  if (!Number.isInteger(phase) || phase < 0 || phase > 3) return d
  return { ...d, phase_offset_beats: phase }
}

const clamp64 = (n: number) => Math.max(-64, Math.min(64, n))

export function shiftAll(d: DecisionData, unit: 'bars' | 'beats', delta: number): DecisionData {
  return { ...d, global_shift: { ...d.global_shift, [unit]: clamp64(d.global_shift[unit] + delta) } }
}

/** "Empieza acá": how many whole bars to add to "correr todos los cues" so that the 8-bar phrase grid the current
 * cues sit on (preview.after, which already reflects ``d``) starts at the bar nearest to ``startMs`` (where the
 * player is). The nearest equivalent is chosen (-3..+4 bars). Returns exactly what pressing "±1 compás" that many
 * times gives - the same decision field, nothing new is written - or null when there is no grid/cue to measure from. */
export function startHereDraft(d: DecisionData, preview: { after: PreviewCue[]; grid: Array<[number, number]> }, startMs: number): { draft: DecisionData; deltaBars: number } | null {
  const ref = preview.after.find((c) => c.absolutePulse != null)
  if (!ref || preview.grid.length === 0) return null
  let nearest = 0
  for (let i = 1; i < preview.grid.length; i++) if (Math.abs((preview.grid[i]?.[0] ?? 0) - startMs) < Math.abs((preview.grid[nearest]?.[0] ?? 0) - startMs)) nearest = i
  const bars = Math.round((nearest + 1 - (ref.absolutePulse as number)) / 4)
  let delta = ((bars % 8) + 8) % 8
  if (delta > 4) delta -= 8
  return { draft: shiftAll(d, 'bars', delta), deltaBars: delta }
}

export function moveCue(d: DecisionData, index: number, deltaBars: number): DecisionData {
  const cur = d.cue_overrides[String(index)]
  if (cur && cur.action === 'delete') return d
  const bars = clamp64((cur && cur.action === 'move' ? cur.bars : 0) + deltaBars)
  const next = { ...d.cue_overrides }
  if (bars === 0) delete next[String(index)]
  else next[String(index)] = { action: 'move', bars }
  return { ...d, cue_overrides: next }
}

export function toggleDeleteCue(d: DecisionData, index: number): DecisionData {
  const next = { ...d.cue_overrides }
  if (next[String(index)]?.action === 'delete') delete next[String(index)]
  else next[String(index)] = { action: 'delete' }
  return { ...d, cue_overrides: next }
}

export function resetCue(d: DecisionData, index: number): DecisionData {
  const next = { ...d.cue_overrides }
  delete next[String(index)]
  return { ...d, cue_overrides: next }
}

export function cueOverrideLabel(d: DecisionData, index: number | null): string {
  if (index === null) return ''
  const o = d.cue_overrides[String(index)]
  if (!o) return ''
  return o.action === 'delete' ? 'Quitado' : `${o.bars > 0 ? '+' : ''}${o.bars} ${Math.abs(o.bars) === 1 ? 'compás' : 'compases'}`
}

// ---------------------------------------------------------------- write button rule
export interface WriteInput {
  entry: ReviewEntry | undefined
  rekordboxOpen: boolean
  dirty: boolean
  preview: ReviewPreview | null
  writing: boolean
  /** The chosen option leaves every cue exactly where Rekordbox already has it (see changeSummary). */
  noChange?: boolean
  /** The user explicitly confirmed saving/writing even though nothing moves. */
  noChangeConfirmed?: boolean
  /** saveBlockReason(state.saves): an approval still saving or not saved blocks EVERY write. */
  saveBlock?: string | null
}

/** One rule for every "Write to Rekordbox" button: disabled with a visible reason until all conditions hold. */
export function writeState(i: WriteInput): { enabled: boolean; reason: string | null } {
  const no = (reason: string) => ({ enabled: false, reason })
  const e = i.entry
  if (!e) return no('Este track no está conectado a Rekordbox (solo datos de ejemplo).')
  if (i.writing) return no('Escribiendo…')
  if (i.saveBlock) return no(i.saveBlock)
  if (i.rekordboxOpen) return no('Cerrá Rekordbox para escribir.')
  const blocker = e.flags.find((f) => f.severity === 'blocker')
  if (blocker) return no(blocker.reason_es)
  // 2026-11-13 (contrato único, point 4): "Aprobar" is retired - the real gate going forward is e.eligible
  // (summary.auto_eligible && !manualEdit, the same check harm_review_v1.track_entry() already computes),
  // checked below. A 'pending' decision.status no longer blocks writing by itself - it never had a real
  // consumer at write time (confirmed: harm_write_v1 never reads review_decisions.usable()).
  if (i.dirty) return no('Tenés cambios sin guardar: guardalos y mirá la vista previa de nuevo.')
  // a `stale` decision (made on an older plan) never blocks: the write does not read it, and the screen has no way to
  // renew it - it left 145 of 170 writable tracks stuck (2026-12-10). The preview-hash check below is what protects
  // "what you see is what gets written".
  if (!i.preview) return no('Abrí la vista previa antes de escribir.')
  if (i.preview.stateHash !== e.stateHash) return no('La vista previa quedó vieja: volvé a abrirla antes de escribir.')
  if (i.preview.afterStatus === 'NOOP') return no('Ya está al día: Rekordbox ya tiene exactamente estos cues.')
  if (i.preview.afterStatus !== 'OK') return no('No se puede escribir: ' + (i.preview.afterReasons.join('; ') || i.preview.afterStatus))
  if (i.noChange && !i.noChangeConfirmed) return no(`${NO_CHANGE_MESSAGE} Cambiá algo o confirmá que querés guardar igual.`)
  if (!e.eligible) return no(e.eligibilityReason || 'Este track todavía no se puede escribir.')
  return { enabled: true, reason: null }
}

/** One approval being saved in the background ('saving') or whose save failed ('failed', kept until the user retries
 * it or closes the notice on purpose). Keyed by track key in ReviewState.saves. */
export interface PendingSave {
  name: string
  status: 'saving' | 'failed'
  /** What the approval will set once saved (the list shows it right away). */
  optimisticStatus: 'approved' | 'corrected'
  message?: string
  draft: DecisionData
}

/** Writing to Rekordbox is refused while any approval is still being saved or failed to save (and the user has not
 * closed that notice): the server could still hold an older approval of that track, and writing it would put cues in
 * Rekordbox that the user never approved. Null when nothing blocks. */
export function saveBlockReason(saves: Record<string, PendingSave>): string | null {
  const all = Object.values(saves)
  const failed = all.filter((s) => s.status === 'failed')
  if (failed.length) {
    return `No se puede escribir: ${failed.length === 1 ? `la aprobación de «${failed[0]?.name ?? '?'}» no se guardó` : `${failed.length} aprobaciones no se guardaron`}. Reintentala o cerrá el aviso rojo de arriba.`
  }
  const saving = all.filter((s) => s.status === 'saving').length
  if (saving) return `Esperá: ${saving === 1 ? 'hay una aprobación guardándose' : `hay ${saving} aprobaciones guardándose`}.`
  return null
}

export interface ApproveInput {
  entry: ReviewEntry
  writing: boolean
  blockedByNoChange: boolean
}

/** Whether "Aprobar" / "Sí, está bien" can be pressed right now - the SAME rule for both buttons of the redesigned
 * detail panel (the default "¿Está bien así?" prompt and the "Aprobar" button inside the adjust section), so
 * collapsing/expanding the adjust section never changes what counts as approvable. */
export function canApproveEntry(i: ApproveInput): boolean {
  return i.entry.inRekordbox && i.entry.hasGrid && !i.entry.flags.some((f) => f.severity === 'blocker') && !i.writing && !i.blockedByNoChange
}

// ---------------------------------------------------------------- "this changes nothing" guard
export const NO_CHANGE_MESSAGE = 'Esta opción no mueve ningún cue: ya están ahí.'

export interface ChangeSummary {
  /** Cues of the chosen option that are NOT already in Rekordbox exactly like this (other position, colour or state). */
  moved: number
  /** Cues already in Rekordbox exactly like this (same time, colour and state). */
  unchanged: number
  /** Cues already in place and colour whose comment would change. */
  relabelled?: number
  /** Rekordbox PHA cues that would disappear (the option has fewer cues than Rekordbox has today). */
  removed: number
  total: number
  /** Every cue is already where the option puts it and none would disappear. */
  noChange: boolean
}

/** A track left with 0 proposed cues that still has PHA memory cues in Rekordbox from an earlier write: nothing
 * will update or remove those (a plan with no cues is never written). Null when that is not the case. */
export function oldCuesStayWarning(preview: Pick<ReviewPreview, 'after' | 'currentInRekordbox'> | null): string | null {
  if (!preview || preview.after.length > 0 || preview.currentInRekordbox.length === 0) return null
  const n = preview.currentInRekordbox.length
  return `Este track quedó sin cues propuestos, pero Rekordbox todavía tiene ${n} ${n === 1 ? 'memory cue' : 'memory cues'} de PHA de una escritura anterior: esos cues viejos NO se van a actualizar ni borrar.`
}

/** Writing replaces EVERY memory cue of the track: the ones PHA does not recognise are deleted too (they are recorded
 * first in output/.../replaced_memory_cues.json). Null when the track has none. */
export function replacedCuesWarning(n: number | null | undefined): string | null {
  if (!n || n <= 0) return null
  return `Rekordbox tiene ${n} ${n === 1 ? 'memory cue que no es' : 'memory cues que no son'} de PHA en este track: al escribir se ${n === 1 ? 'conserva' : 'conservan'} (PHA nunca los borra) y ${n === 1 ? 'ocupa' : 'ocupan'} lugar de los 10 memory cues que admite Rekordbox. Los hot cues no se tocan.`
}

/** What the write-confirm list says about the section hot cues of one track. */
export function sectionPadsSummary(pads: number | null | undefined, notes: string[] | null | undefined): string {
  const parts = pads ? [`${pads} ${pads === 1 ? 'hot cue de sección' : 'hot cues de sección'}`] : []
  if (notes?.length) parts.push(...notes)
  return parts.join(' · ')
}

export type VocalChangeKind ='appeared' | 'disappeared' | 'recolored' | 'moved'
export interface VocalChangeItem {
  kind: VocalChangeKind
  before: PreviewCue | null
  after: PreviewCue | null
}

/** What the vocal answers changed: cues present BEFORE the answers (preview.vocalBefore) vs now (preview.after).
 * Same position (within 50 ms) -> unchanged or "recolored" (other color/state); then, among the rest, the same state
 * within 8 s -> "moved"; anything left -> "disappeared" (before only) / "appeared" (now only). In time order. */
export function vocalChangeDiff(before: PreviewCue[], after: PreviewCue[]): VocalChangeItem[] {
  const at = (c: PreviewCue) => c.ms ?? c.simple_ms ?? c.analyzer_ms
  const leftB = [...before].sort((x, y) => at(x) - at(y))
  const leftA = [...after].sort((x, y) => at(x) - at(y))
  const out: VocalChangeItem[] = []
  const take = (match: (b: PreviewCue, a: PreviewCue) => boolean, kindOf: (b: PreviewCue, a: PreviewCue) => VocalChangeKind | null) => {
    for (const b of [...leftB]) {
      const a = leftA.find((x) => match(b, x))
      if (!a) continue
      leftB.splice(leftB.indexOf(b), 1)
      leftA.splice(leftA.indexOf(a), 1)
      const kind = kindOf(b, a)
      if (kind) out.push({ kind, before: b, after: a })
    }
  }
  take((b, a) => Math.abs(at(b) - at(a)) <= 50, (b, a) => (b.state_bits !== a.state_bits || b.color_label !== a.color_label ? 'recolored' : null))
  take((b, a) => b.state_bits === a.state_bits && Math.abs(at(b) - at(a)) <= 8000, () => 'moved')
  for (const b of leftB) out.push({ kind: 'disappeared', before: b, after: null })
  for (const a of leftA) out.push({ kind: 'appeared', before: null, after: a })
  return out.sort((x, y) => at((x.after ?? x.before) as PreviewCue) - at((y.after ?? y.before) as PreviewCue))
}

/** Compares the result of the current decision (preview.after) with what Rekordbox holds today (preview.currentInRekordbox). */
export function changeSummary(p: ReviewPreview | null | undefined): ChangeSummary | null {
  if (!p || !p.inRekordbox || p.afterStatus !== 'OK') return null
  const pool = p.currentInRekordbox.map((c) => ({ ...c, used: false }))
  let unchanged = 0
  for (const a of p.after) {
    const hit = pool.find((c) => !c.used && c.ms === a.ms && c.comment === a.cue && c.color === a.color)
    if (hit) {
      hit.used = true
      unchanged++
    }
  }
  let relabelled = 0
  for (const a of p.after) {
    const hit = pool.find((c) => !c.used && c.ms === a.ms && c.color === a.color && c.comment !== a.cue)
    if (hit) {
      hit.used = true
      relabelled++
    }
  }
  const moved = p.after.length - unchanged - relabelled
  const removed = Math.max(0, p.currentInRekordbox.length - p.after.length)
  return { moved, unchanged, ...(relabelled ? { relabelled } : {}), removed, total: p.after.length, noChange: moved === 0 && relabelled === 0 && p.currentInRekordbox.length === p.after.length }
}

/** "3 cues movidos, 7 sin cambios" (+ ", 1 quitado" when Rekordbox has more cues than the option). */
export function changeText(s: ChangeSummary): string {
  const parts = [`${s.moved} ${s.moved === 1 ? 'cue movido' : 'cues movidos'}`, `${s.unchanged} sin cambios`]
  if (s.relabelled) parts.push(`${s.relabelled} con comentario nuevo`)
  if (s.removed > 0) parts.push(`${s.removed} ${s.removed === 1 ? 'quitado' : 'quitados'}`)
  return parts.join(', ')
}

export type CueStatus = 'proposed' | 'approved' | 'written' | null

/** Memory-cue stage derived from persisted state (not React state) for the selected Prepare track. */
export function overlayMemoryCueStatus(e: ReviewEntry | undefined): CueStatus {
  if (!e || !e.inRekordbox) return null
  const usable = e.decision.status !== 'pending' && !e.stale
  if (usable && e.dbMatchesDecision === true) return 'written'
  if (usable) return 'approved'
  return 'proposed'
}

// ---------------------------------------------------------------- CDJ-style waveform (dj-ui/CDJWaveform + CDJOverview)
// "Para revisar"'s waveform is the SAME Rekordbox-style renderer Mix Trainer already uses
// (frontend/src/dj-ui/CDJWaveform.tsx: zoomed detail rail, + CDJOverview.tsx: full-track rail below it) - never
// rewritten here. This section only produces the plain data those two components already know how to take: a
// RealTrackWaveform-shaped object (see reviewWaveformAdapter.ts) and Marker[] points (dj-ui/markers.ts) for the
// beat/bar grid and the cues - no pixel/SVG geometry of our own anymore.
export function barBeatInBar(phase: number): number {
  return 1 + (((phase % 4) + 4) % 4)
}

/** A pixel-y `Marker` with no badge/label - just a colored, dashed-or-solid vertical guide line, exactly the
 * vocabulary dj-ui's own drawMarker() already uses to set one marker apart from another (glow amount, dashed vs
 * solid, color) - see markers.ts. Kept local so callers don't need to import dj-ui's Marker type themselves. */
export interface WaveformMarker {
  timeSeconds: number
  label: string
  color: string
  style?: 'dashed' | 'solid'
  glow?: number
}

// A near-white ACCENT_COLOR used to sit right next to CDJWaveform's own opaque-white playhead (#ffffff) - at only
// ~7px apart in practice, both read as "a plain white line" and were impossible to tell apart at a glance
// (confirmed by pixel-sampling the rendered canvas: playhead x≈175 vs a bar-start marker at x≈182, both >220
// brightness, neutral color). A cool teal keeps the "bar start" identity clearly distinct from the white playhead,
// from every cue's own saturated Rekordbox color (REKORDBOX_COLOR_HEX - pink/red/orange/yellow/green/aqua/blue/
// purple), from the audible-sound marker's amber (colors.warn), and from the reference-cue marker's violet
// (colors.accent) - while staying visually secondary (dim pulses, moderate glow) to all of those, per its role as
// a background structural guide rather than a doubt/decision marker.
const ACCENT_COLOR = 'rgba(110,210,225,0.92)'
const PULSE_COLOR = 'rgba(110,210,225,0.32)'

/**
 * Every PQTZ grid pulse within ``centerSeconds`` ± ``windowSeconds`` as a WaveformMarker - the accent pulse
 * (beat_in_bar === the chosen phase's bar-start beat) drawn solid/bright/more glow, every other pulse dashed/dim,
 * so "inicio de compás" reads clearly apart from a normal pulse without inventing a new visual language (CDJWaveform
 * already differentiates ITS OWN markers this same way - see its drawMarker). Capped at ``maxMarkers`` (default
 * generous enough for any on-screen zoom level); markers outside the actual visible canvas are cheap no-ops for
 * CDJWaveform/CDJOverview to skip, so a slightly wide window is safe, not just a tight one.
 */
export function gridMarkers(grid: Array<[number, number]>, phase: number, centerSeconds: number, windowSeconds = 30, maxMarkers = 400): WaveformMarker[] {
  const barBib = barBeatInBar(phase)
  const lo = centerSeconds - windowSeconds
  const hi = centerSeconds + windowSeconds
  const out: WaveformMarker[] = []
  for (const [ms, bib] of grid) {
    const t = ms / 1000
    if (t < lo || t > hi) continue
    const accent = bib === barBib
    out.push({ timeSeconds: t, label: '', color: accent ? ACCENT_COLOR : PULSE_COLOR, style: accent ? 'solid' : 'dashed', glow: accent ? 9 : 2 })
    if (out.length >= maxMarkers) break
  }
  return out
}

/** One marker per cue with its OWN canonical Rekordbox color (``colorForCue`` - the same lookup the cue-comparison
 * table/timeline already used, e.g. ReviewSection's swatch()), for both the zoomed and the full-track rail - real
 * Rekordbox shows cue markers on both. ``selectedIndex`` gets extra glow so the still-available per-cue table's
 * selection is visible on the waveform too. Cues without a resolved ms (can't happen for `after`, defensive) are skipped. */
export function cueMarkers(cues: Array<{ ms: number | null; index: number | null; color_label: string | null }>, colorForCue: (label: string | null) => string, selectedIndex: number | null = null): WaveformMarker[] {
  return cues
    .filter((c) => c.ms !== null)
    .map((c) => ({ timeSeconds: (c.ms as number) / 1000, label: '', color: colorForCue(c.color_label), style: 'solid' as const, glow: c.index === selectedIndex ? 12 : 6 }))
}

/** Same as cueMarkers, but a cue whose index is in `trimCandidates` (the "+10 cues" suggestion, point 6 of the
 * 2026-10-09 redesign) gets this app's own existing "less emphasis" convention - dashed, low glow, exactly how
 * gridMarkers already dims an off-beat pulse - instead of its normal solid/bright marker, so the suggestion
 * shows directly on the waveform without a separate list/box. `flickerBright` briefly forces the normal bright
 * look back on for a candidate cue (the few alternating frames right when a track first goes over the limit);
 * ReviewSection.tsx drives that timing - this function only ever renders whichever single state it's told. */
export function cueMarkersWithTrimDimming(
  cues: Array<{ ms: number | null; index: number | null; color_label: string | null }>,
  colorForCue: (label: string | null) => string,
  selectedIndex: number | null,
  trimCandidates: Set<number>,
  flickerBright: boolean,
): WaveformMarker[] {
  return cues
    .filter((c) => c.ms !== null)
    .map((c) => {
      const dim = c.index !== null && trimCandidates.has(c.index) && !flickerBright
      return {
        timeSeconds: (c.ms as number) / 1000, label: '', color: colorForCue(c.color_label),
        style: dim ? ('dashed' as const) : ('solid' as const),
        glow: dim ? 2 : (c.index === selectedIndex ? 12 : 6),
      }
    })
}

/** One translucent block per proposed cue's section - from the cue to the next cue (the last one to the end of the
 * track, when the duration is known) - in that cue's Rekordbox colour, for CDJWaveform's `spans`. Before the first
 * cue there is no section of its own (the first state is implicit), so nothing is painted there. Display only. */
export function cueSectionSpans(cues: Array<{ ms: number | null; color_label: string | null }>, colorForCue: (label: string | null) => string,
  durationMs: number | null): Array<{ startSeconds: number; endSeconds: number; color: string }> {
  const placed = cues.filter((c): c is { ms: number; color_label: string | null } => c.ms !== null).sort((a, b) => a.ms - b.ms)
  const out: Array<{ startSeconds: number; endSeconds: number; color: string }> = []
  placed.forEach((c, i) => {
    const end = placed[i + 1] ? placed[i + 1]!.ms : durationMs
    if (end === null || !(end > c.ms)) return
    out.push({ startSeconds: c.ms / 1000, endSeconds: end / 1000, color: colorForCue(c.color_label) })
  })
  return out
}

/** The first audible sound as its own dashed marker (kept the same warn color across the old and new visuals). */
export function audibleMarker(firstAudibleMs: number | null, color: string): WaveformMarker[] {
  return firstAudibleMs === null ? [] : [{ timeSeconds: firstAudibleMs / 1000, label: '', color, style: 'dashed', glow: 5 }]
}

/** The first proposed cue (the player's own default reference point, "centerMs") as a distinct marker - shown only
 * while listening to the WHOLE track ("Escuchar completo"), where that reference is otherwise lost as the playhead
 * moves through the rest of the track; redundant in clip mode, where the player is already centered there. Not
 * "the cue that caused the doubt" - several review flags (e.g. UNIFIED_PHASE) aren't tied to any one cue, so
 * this only ever claims to be the reference point, never a cause. */
export function triggerMarker(centerMs: number | null, color: string): WaveformMarker[] {
  return centerMs === null ? [] : [{ timeSeconds: centerMs / 1000, label: '', color, style: 'dashed', glow: 16 }]
}

/** Turns a click/drag position on the detail rail into a seek target - since CDJWaveform.tsx takes no click handler
 * of its own, "Para revisar" wraps it in a plain div and does this math itself, without touching CDJWaveform.tsx.
 * Deliberately the MIRROR of CDJWaveform.tsx's own internal x<->time mapping (`t = currentTimeSeconds + (x -
 * playheadX) / pxPerSec`, see its render effect), not its inverse: dragging is meant to feel like moving the tape
 * under a fixed jog/playhead (Rekordbox-style), not like a plain seek bar - so moving the cursor LEFT of the
 * playhead (where a seek bar would go backward) instead advances, and moving it RIGHT rewinds. The overview rail
 * below (CDJOverview.tsx via overviewMsAtFrac) is a plain seek bar on purpose and stays that way - only this rail
 * uses the tape-drag convention. */
export function cdjDetailMsAtX(x: number, widthPx: number, currentTimeSeconds: number, pxPerSecond: number, playheadRatio: number): number {
  const playheadX = widthPx * playheadRatio
  return (currentTimeSeconds - (x - playheadX) / pxPerSecond) * 1000
}

/** Continuous drag on the detail rail, once a drag has started: purely a function of how far the pointer has moved
 * SINCE the drag began (``deltaXPixels`` = current clientX - the clientX at pointerdown), with no reference to the
 * fixed playhead pixel at all - unlike cdjDetailMsAtX, which anchors every computation to that fixed pixel and so
 * produces a "pivot point" right where the cursor crosses it (confirmed: felt like the drag direction/rate changed
 * exactly at the playhead line). A real jog-wheel drag has no such anchor - only cumulative distance travelled
 * matters. ``dragStartMs`` is the absolute ms position the drag started from (the pointerdown target, not a live
 * prop - captured once so this stays correct regardless of React's render timing during the drag). */
export function cdjDetailDragMs(dragStartMs: number, deltaXPixels: number, pxPerSecond: number): number {
  return dragStartMs - (deltaXPixels / pxPerSecond) * 1000
}

/** CDJOverview.tsx already reports a click as a 0..1 fraction of the full-track canvas (`onOverviewPointer`) -
 * this just turns that fraction into a real ms position, clamped to the track's own duration. */
export function overviewMsAtFrac(frac: number, durationMs: number): number {
  return Math.max(0, Math.min(durationMs, frac * durationMs))
}

/**
 * ms of the PQTZ grid pulse ``deltaPulses`` away from whichever grid entry is closest to ``currentMs`` - the
 * "beat jump" buttons (±16/±32 pulsos). Clamped to the grid's own bounds (jumping past either end lands on the
 * first/last pulse instead of doing nothing). ``null`` only when the grid itself is empty.
 */
export function jumpByPulses(grid: Array<[number, number]>, currentMs: number, deltaPulses: number): number | null {
  if (grid.length === 0) return null
  let idx = 0
  let bestDiff = Infinity
  for (let i = 0; i < grid.length; i++) {
    const diff = Math.abs((grid[i]?.[0] ?? 0) - currentMs)
    if (diff < bestDiff) {
      bestDiff = diff
      idx = i
    }
  }
  const target = Math.max(0, Math.min(grid.length - 1, idx + deltaPulses))
  return grid[target]?.[0] ?? null
}

// ---------------------------------------------------------------- real waveform peaks (cached server-side, mono)
// Mono [min, max] envelope from a plain ffmpeg decode of the audio file, cached server-side (see
// frontend/devserver/waveformCache.ts). Feeds RealTrackWaveform's blueDetail/overviewPreview (mode='blue') in
// reviewWaveformAdapter.ts - kept valid but currently UNUSED, since "Para revisar" draws mode='threeBand' with
// REAL Rekordbox data instead (see ThreeBandWaveform below). Nothing here is a substitute for real per-band data;
// an earlier attempt to approximate low/mid/high with 3 extra ffmpeg band-pass decodes of this same audio was
// reverted - it was never real Rekordbox data and looked visibly wrong next to Mix Trainer's real PWV6/PWV7.
export interface WaveformPeaks {
  peaksPerSecond: number
  durationMs: number
  /** [min, max] pairs, each in -1..1, covering the WHOLE track at ``peaksPerSecond`` buckets/second. */
  peaks: Array<[number, number]>
}

// ---------------------------------------------------------------- real 3-band waveform (ANLZ, cached server-side)
// The REAL Rekordbox 3-band waveform - PWV6 (preview, 1200 fixed buckets) + PWV7 (detail, ~150 Hz), read straight
// from the track's own ANLZ .2EX file via pyrekordbox (frontend/devserver's /waveform-3band route ->
// scripts/rekordbox_writers/review_api.py's `waveform-3band` command, which reuses
// scripts/rekordbox_readers/export_rekordbox_waveform_for_trainer_v1.py's own PWV6/PWV7 extraction - the exact
// same data and code path Mix Trainer's games already use, not a re-derived approximation). Low/mid/high are
// already 0..255 raw (real Rekordbox scale) - reviewWaveformAdapter.ts copies them as-is into
// RealTrackWaveform.threeBandDetail/threeBandPreview, no scaling or fabrication.
export interface ThreeBandWaveform {
  /** False when Rekordbox has not generated a color/3-band analysis for this track yet (its .2EX file doesn't
   * exist) - the track still has a normal PQTZ grid and works everywhere else in "Para revisar". This is the ONLY
   * fallback: no band is ever invented to fill the gap, so the frontend must show this plainly instead of
   * drawing something. Empirically, every "Para revisar" track sampled so far (entry.inRekordbox, real library)
   * had this available - but it is not guaranteed for every future track, so the check stays real. */
  available: boolean
  resolutionHz: number
  durationSeconds: number
  detail: { low: number[]; mid: number[]; high: number[] }
  preview: { low: number[]; mid: number[]; high: number[] }
}

const EMPTY_BAND = { low: [] as number[], mid: [] as number[], high: [] as number[] }

/** Normalizes the /waveform-3band wire response (which omits every field but `available` when false - Python
 * never sends fields it has no real data for) into the always-complete shape reviewWaveformAdapter.ts expects. */
export function toThreeBandWaveform(res: { available: boolean; resolutionHz?: number; durationSeconds?: number; detail?: ThreeBandWaveform['detail']; preview?: ThreeBandWaveform['preview'] }): ThreeBandWaveform {
  if (!res.available) return { available: false, resolutionHz: 0, durationSeconds: 0, detail: EMPTY_BAND, preview: EMPTY_BAND }
  return {
    available: true,
    resolutionHz: res.resolutionHz ?? 0,
    durationSeconds: res.durationSeconds ?? 0,
    detail: res.detail ?? EMPTY_BAND,
    preview: res.preview ?? EMPTY_BAND,
  }
}

export function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return '—'
  const s = ms / 1000
  const m = Math.floor(s / 60)
  return `${m}:${(s - m * 60).toFixed(2).padStart(5, '0')}`
}

/** A movement in pulses spoken like a DJ: "+2 pulsos", "−1 compás", "+1 compás y 2 pulsos". */
export function shiftText(beats: number | null | undefined): string {
  if (beats === null || beats === undefined || beats === 0) return 'sin corrimiento'
  const a = Math.abs(beats)
  const bars = Math.floor(a / 4)
  const pulses = a % 4
  const parts = [bars ? `${bars} ${bars === 1 ? 'compás' : 'compases'}` : '', pulses ? `${pulses} ${pulses === 1 ? 'pulso' : 'pulsos'}` : ''].filter(Boolean)
  return `${beats < 0 ? '−' : '+'}${parts.join(' y ')}`
}

export const shiftLabel = shiftText

/** The user's corrections to ALL cues, in bars and pulses. */
export function globalShiftText(shift: { bars: number; beats: number }): string {
  if (!shift.bars && !shift.beats) return 'ninguno'
  return [shift.bars ? shiftText(shift.bars * 4) : '', shift.beats ? shiftText(shift.beats) : ''].filter(Boolean).join(' · ')
}

// ---------------------------------------------------------------- bars and pulses
export function barPulseLabel(bar: number | null | undefined, pulse: number | null | undefined): string {
  if (bar === null || bar === undefined || pulse === null || pulse === undefined) return '—'
  return bar >= 1 ? `Compás ${bar} · pulso ${pulse}` : `Antes del compás 1 · pulso ${pulse}`
}

export function barPulseShort(bar: number | null | undefined, pulse: number | null | undefined): string {
  if (bar === null || bar === undefined || pulse === null || pulse === undefined) return '—'
  return bar >= 1 ? `${bar} · ${pulse}` : `0 · ${pulse}`
}

/** "phase k" in one sentence: the real bar starts on the Rekordbox pulses whose beat_in_bar == k + 1. */
export function phaseSentence(phase: number): string {
  return `El compás real empieza en el pulso ${barBeatInBar(phase)} de la grilla de Rekordbox.`
}

export interface CueComparisonRow {
  index: number
  state: string
  colorLabel: string | null
  current: string
  currentMs: number | null
  analyzer: string
  after: string | null
  afterMs: number | null
  shift: number | null
  byPhase: string[]
}

/** One row per proposed cue: today in Rekordbox, where the analysis put it, the result of the chosen decision, and each phase 0..3. */
export function cueComparison(p: ReviewPreview): CueComparisonRow[] {
  const used = new Set<number>()
  const afterByIndex = new Map(p.after.map((c) => [c.index, c]))
  return p.proposal
    .filter((c) => c.index !== null)
    .map((c) => {
      const ref = c.analyzer_ms
      let best: CurrentCue | null = null
      p.currentInRekordbox.forEach((cur, i) => {
        // by colour (one per state): the comment is free text (harmonic arc, "Voz", or nothing)
        if (used.has(i) || (c.color === null ? cur.comment !== c.cue : cur.color !== c.color)) return
        if (best === null || Math.abs(cur.ms - ref) < Math.abs(best.ms - ref)) best = cur
      })
      if (best) used.add(p.currentInRekordbox.indexOf(best))
      const cur = best as CurrentCue | null
      const after = afterByIndex.get(c.index)
      return {
        index: c.index as number,
        state: c.state_bits ?? c.cue.replace('PHA ', ''),
        colorLabel: c.color_label,
        current: cur ? barPulseLabel(cur.bar, cur.pulse) : 'No está en Rekordbox',
        currentMs: cur ? cur.ms : null,
        analyzer: barPulseLabel(c.analyzer_bar ?? null, c.analyzer_pulse ?? null),
        after: after ? barPulseLabel(after.bar, after.pulse) : null,
        afterMs: after ? after.ms : null,
        shift: after ? after.shift_beats : null,
        byPhase: [0, 1, 2, 3].map((k) => {
          const pc = p.phases[String(k)]?.cues.find((x) => x.index === c.index)
          return pc ? barPulseShort(pc.bar, pc.pulse) : '—'
        }),
      }
    })
}

// ---------------------------------------------------------------- "listen without leaving the app" (redesign point 0)
/** ms of the FIRST proposed cue (same "ms ?? simple_ms ?? analyzer_ms" fallback the Timeline uses for its own
 * focus point) - what the detail panel's audio player centers on; null when there is nothing proposed yet. */
export function firstCueMs(preview: Pick<ReviewPreview, 'after'>): number | null {
  const first = preview.after[0]
  if (!first) return null
  const ms = first.ms ?? first.simple_ms ?? first.analyzer_ms
  return ms === null || ms === undefined ? null : ms
}

// ---------------------------------------------------------------- OVER_LIMIT trim suggestion
/** 1 = the cue enters a section WITH voice (pink/purple/orange/red) - cut only as a last resort.
 * 2 = no voice but has harmony (yellow/blue) - cut second.
 * 3 = no voice and no harmony (green/aquamarine) - cut first.
 * Matches src/rekordbox_memorycue_colors.py's real bits->color table exactly: state_bits is "HVR"
 * (Harmonic, Vocal, Rhythm), and the color is decided by the state the cue ENTERS, not the one it leaves.
 * Melody V1 tracks (state_scheme 'MVR') use the same tiers with Melody in Harmony's place: tier 2 = melody without
 * voice, tier 3 = neither voice nor melody.
 * Harmonic Compatibility tracks (state_scheme 'HARM', 2026-10-16) have no separate harmony/melody axis - only Voz
 * and an arc color with its own confidence: tier 3 = Neutro, tier 2 = a colored section ARC_LOW_CONFIDENCE already
 * flagged as shaky, tier 1 = voice OR a confidently-colored section (last resort either way). */
export type CueTrimTier = 1 | 2 | 3

export const CUE_TRIM_REASON: Record<CueTrimTier, string> = {
  3: 'Se sugiere sacar este cue: da entrada a una sección sin voz ni armonía.',
  2: 'Se sugiere sacar este cue: da entrada a una sección con armonía pero sin voz.',
  1: 'Se sugiere sacar este cue como último recurso: da entrada a una sección con voz.',
}

export const CUE_TRIM_REASON_MELODY: Record<CueTrimTier, string> = {
  3: 'Se sugiere sacar este cue: da entrada a una sección sin voz ni melodía.',
  2: 'Se sugiere sacar este cue: da entrada a una sección con melodía pero sin voz.',
  1: 'Se sugiere sacar este cue como último recurso: da entrada a una sección con voz.',
}

/** Harmonic Compatibility (2026-10-16): there is no separate "harmony/melody" concept here, only Voz and an arc
 * color with its own confidence - tier 2 is "colored but ARC_LOW_CONFIDENCE already flagged it", not "has harmony". */
export const CUE_TRIM_REASON_HARM: Record<CueTrimTier, string> = {
  3: 'Se sugiere sacar este cue: da entrada a una sección Neutra (sin color).',
  2: 'Se sugiere sacar este cue: da entrada a una sección con confianza baja en el color.',
  1: 'Se sugiere sacar este cue como último recurso: da entrada a una sección con voz o con color de confianza alta.',
}

function trimReason(tier: CueTrimTier, scheme: string | undefined): string {
  if (scheme === 'HARM') return CUE_TRIM_REASON_HARM[tier]
  return (scheme === 'MVR' ? CUE_TRIM_REASON_MELODY : CUE_TRIM_REASON)[tier]
}

export interface CueTrimSuggestion {
  index: number
  tier: CueTrimTier
  reasonEs: string
}

function cueTier(stateBits: string, scheme: string | undefined, quadrature: number | null | undefined, lowConfidenceQuadratures: ReadonlySet<number>): CueTrimTier {
  const vocal = stateBits[1] === '1'
  if (vocal) return 1
  if (scheme === 'HARM') {
    // digit '0' = Neutro (cut first); otherwise a colored arc - ARC_LOW_CONFIDENCE already marks which quadratures
    // had a shaky fit, so THAT (not "has harmony/melody", which doesn't exist in this scheme) decides tier 2 vs 1.
    if (stateBits[0] === '0') return 3
    if (quadrature != null && lowConfidenceQuadratures.has(quadrature)) return 2
    return 1
  }
  const harmonic = stateBits[0] === '1'
  if (harmonic) return 2
  return 3
}

function cueEffectiveMs(c: PreviewCue): number | null {
  const ms = c.ms ?? c.simple_ms ?? c.analyzer_ms
  return ms === null || ms === undefined ? null : ms
}

/** Which of the currently-active cues (preview.after - already excludes whatever the user removed by hand) to
 * suggest removing to get down to `limit` (10, Rekordbox's real hot-cue max). Cut order: tier 3 first, then 2,
 * then 1 only if still needed; within a tier, the SHORTEST section is suggested first (the longest is kept
 * longest). A cue with no known next cue (the last one in time order) has no way to know its own section length
 * without a track-duration field this data doesn't carry - treated as `Infinity` (never cut first within its
 * tier) rather than guessed. Pure and read-only: the caller decides whether to actually apply each suggestion via
 * toggleDeleteCue - this never mutates a draft or writes anything. */
export function suggestedCueTrim(cues: PreviewCue[], limit = 10, lowConfidenceQuadratures: ReadonlySet<number> = new Set()): CueTrimSuggestion[] {
  if (cues.length <= limit) return []
  const byTime = [...cues]
    .map((c) => ({ cue: c, ms: cueEffectiveMs(c) }))
    .filter((x): x is { cue: PreviewCue; ms: number } => x.ms !== null)
    .sort((a, b) => a.ms - b.ms)

  const withLength = byTime.map((x, i) => ({
    index: x.cue.index,
    tier: cueTier(x.cue.state_bits, x.cue.state_scheme, x.cue.quadrature, lowConfidenceQuadratures),
    scheme: x.cue.state_scheme,
    lengthMs: (byTime[i + 1] ? byTime[i + 1]!.ms - x.ms : Infinity),
  }))

  const excess = cues.length - limit
  const candidates: Array<{ index: number | null; tier: CueTrimTier; scheme: string | undefined }> = []
  for (const tier of [3, 2, 1] as const) {
    withLength
      .filter((c) => c.tier === tier)
      .sort((a, b) => a.lengthMs - b.lengthMs)
      .forEach((c) => candidates.push({ index: c.index, tier: c.tier, scheme: c.scheme }))
  }

  return candidates
    .filter((c): c is { index: number; tier: CueTrimTier; scheme: string | undefined } => c.index !== null)
    .slice(0, excess)
    .map((c) => ({ index: c.index, tier: c.tier, reasonEs: trimReason(c.tier, c.scheme) }))
}

/** Seconds of context played before/after the cue by default - mirrors vocalLogic.CLIP_CONTEXT_PAD_SECONDS's role. */
export const REVIEW_CLIP_PAD_SECONDS = 4

/** URL of the audio fragment around ``centerMs`` - the server re-resolves the real file path itself (from the
 * `preview` command, by ``key``) and never trusts a path from this request; see rekordboxReviewPlugin.ts.
 * `full: true` streams the WHOLE track instead (the "Escuchar completo" toggle - this player used to have no way
 * to hear more than the small clip around the first proposed cue; `pad` is ignored server-side in that case). */
export function cueClipUrl(key: string, centerMs: number, pad = REVIEW_CLIP_PAD_SECONDS, full = false): string {
  const params = new URLSearchParams({ key, centerMs: String(Math.round(centerMs)), pad: String(pad) })
  if (full) params.set('full', '1')
  return `/api/rekordbox-review/cue-audio?${params.toString()}`
}

/** Seconds into the track where the clip starts - never negative even when the cue is near the very start. In
 * `full` mode the "clip" IS the track, so it starts at 0. */
export function cueClipStartSeconds(centerMs: number, pad = REVIEW_CLIP_PAD_SECONDS, full = false): number {
  if (full) return 0
  return Math.max(0, centerMs / 1000 - pad)
}

/** Exact clip duration cueClipUrl serves, computed the same way the server does - so ScrubbablePlayer never has to
 * trust a streamed clip's own (often missing/Infinity) container duration. Reproducing a new proposed cue's
 * position after a phase/shift edit is just a new ``centerMs`` -> a new URL -> ScrubbablePlayer resets itself.
 * Undefined for `full` (the real track length isn't known here either) - callers should pass no duration override
 * to ScrubbablePlayer in that mode and let the browser's own loadedmetadata resolve it, same as vocalLogic's
 * "escuchar el track completo" in Vocales. */
export function cueClipDuration(centerMs: number, pad = REVIEW_CLIP_PAD_SECONDS, full = false): number | undefined {
  if (full) return undefined
  const start = cueClipStartSeconds(centerMs, pad)
  return Math.max(0, centerMs / 1000 + pad - start)
}

// ---------------------------------------------------------------- "Eliminar track" (never runs without two confirmations)
// Matches scripts/rekordbox_writers/delete_track_v1.py's preview_delete()/delete_track() response shapes exactly
// (field names already camelCase from review_api.py) - see DeleteTrackDialog.tsx for the UI, used from both
// "Para revisar" and "Vocales".
export interface DeletePreview {
  key: string
  contentId: string
  title: string
  path: string
  playlists: string[]
  cueCount: number
  cascadeCounts: Record<string, number>
  hasDecision: boolean
  hasVocalAnswers: boolean
  inTrackRegistry: boolean
  rekordboxOpen: boolean
}

export interface DeleteResult {
  key: string
  db: { ok: boolean; contentId: string; title: string; path: string; backup: string; integrity: string; othersUnchanged: boolean }
  audio: { movedFrom: string; movedTo: string | null; error: string | null }
  sidecars: { reviewDecisions: string[]; vocalAnswers: string[]; trackRegistry: string | null; waveformCache: string | null }
}

export interface DeleteDialogState {
  /** The single confirmation: an explicit "entiendo lo que esto hace" checkbox - not pre-checked, never inferred. */
  acknowledged: boolean
}

export const DEFAULT_DELETE_DIALOG_STATE: DeleteDialogState = { acknowledged: false }

/**
 * Whether the final "Eliminar definitivamente" button may be pressed - requires a loaded preview, Rekordbox
 * closed, and the acknowledgement checkbox. No typed title retype (removed per explicit user request - the
 * checkbox plus the confirm button is enough friction; the preview above it already shows exactly what would be
 * deleted before this can be pressed).
 */
export function canConfirmDelete(preview: DeletePreview | null, state: DeleteDialogState): boolean {
  return !!preview && !preview.rekordboxOpen && state.acknowledged
}

// ---------------------------------------------------------------- "Olvidar" (a ghost track: deleted by hand in
// Rekordbox, and its audio file, but still shown here - see forgotten_tracks.py). Deliberately NOT the same
// confirmation weight as "Eliminar": there is nothing left in Rekordbox to lose, so one checkbox is enough.
export interface ForgetDialogState {
  acknowledged: boolean
}

export const DEFAULT_FORGET_DIALOG_STATE: ForgetDialogState = { acknowledged: false }

export function canConfirmForget(state: ForgetDialogState): boolean {
  return state.acknowledged
}

/** One line per non-empty consequence the preview reports - "esto borra..." bullets shown before the checkbox. */
export function deleteConsequences(preview: DeletePreview): string[] {
  const out: string[] = []
  out.push(preview.cueCount > 0 ? `${preview.cueCount} ${preview.cueCount === 1 ? 'cue' : 'cues'} en Rekordbox` : 'Sin cues en Rekordbox')
  if (preview.playlists.length > 0) out.push(`Está en ${preview.playlists.length} ${preview.playlists.length === 1 ? 'playlist' : 'playlists'}: ${preview.playlists.join(', ')}`)
  if (preview.hasDecision) out.push('Se pierde la decisión guardada en «Para revisar»')
  if (preview.hasVocalAnswers) out.push('Se pierden las respuestas guardadas en «Vocales»')
  if (preview.inTrackRegistry) out.push('Se quita del registro interno de tracks')
  return out
}

// ---------------------------------------------------------------- batch delete/forget (point 2: multi-select)
// One row per selected track - `ok: true` mirrors DeletePreview/DeleteResult/the single "Olvidar" result exactly
// (review_api.py's cmd_delete_preview_batch/cmd_delete_batch/cmd_forget_batch spread the same per-track dict a
// single call would return, plus `key`); `ok: false` means that one track's own operation failed or didn't apply
// (e.g. it's on the wrong side - NOT_IN_REKORDBOX in a delete batch, STILL_IN_REKORDBOX in a forget batch) -
// never hides whether the OTHER rows in the same batch succeeded.
export type BatchDeletePreviewRow = ({ ok: true } & DeletePreview) | { ok: false; key: string; error: string; message?: string }
export type BatchDeleteResultRow = ({ ok: true } & DeleteResult) | { ok: false; key: string; error: string; message?: string }
export type BatchForgetResultRow = { ok: true; key: string; forgottenAt: string } | { ok: false; key: string; error: string; message?: string }

export function toggleKeySelection(selected: ReadonlySet<string>, key: string): Set<string> {
  const next = new Set(selected)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  return next
}

/** Splits a selection into keys whose entry IS in Rekordbox (go through delete-batch, "Eliminar") vs NOT (go
 * through forget-batch, "Olvidar") - mirrors how a single track's DeleteTrackDialog picks between the two flows
 * (NOT_IN_REKORDBOX -> ghost -> "Olvidar" instead). A key with no matching entry (stale selection, e.g. the list
 * refreshed) is silently dropped rather than guessed at. */
export function splitBatchTargets(entries: ReviewEntry[], keys: ReadonlySet<string>): { toDelete: string[]; toForget: string[] } {
  const byKey = new Map(entries.map((e) => [e.key, e]))
  const toDelete: string[] = []
  const toForget: string[] = []
  for (const key of keys) {
    const e = byKey.get(key)
    if (!e) continue
    if (e.inRekordbox) toDelete.push(key)
    else toForget.push(key)
  }
  return { toDelete, toForget }
}

export interface BatchDeleteDialogState {
  acknowledged: boolean
  typedConfirmation: string
}

export const DEFAULT_BATCH_DELETE_DIALOG_STATE: BatchDeleteDialogState = { acknowledged: false, typedConfirmation: '' }

/** The phrase a batch delete requires typed back - bound to the exact count (not each individual title: retyping
 * N titles is the "tedious" thing point 2 explicitly asked to avoid), so a stray extra/missing selection still
 * gets caught before anything is deleted. */
export function batchDeleteConfirmPhrase(count: number): string {
  return `BORRAR ${count}`
}

/** Same rigor as canConfirmDelete (a checkbox AND a typed, exact confirmation, only while Rekordbox is closed),
 * generalized to a batch: the typed phrase is batchDeleteConfirmPhrase(count) instead of the track's own title. */
export function canConfirmBatchDelete(count: number, rekordboxOpen: boolean, state: BatchDeleteDialogState): boolean {
  if (count === 0 || rekordboxOpen) return false
  if (!state.acknowledged) return false
  return state.typedConfirmation.trim() === batchDeleteConfirmPhrase(count)
}

export interface BatchForgetDialogState {
  acknowledged: boolean
}

export const DEFAULT_BATCH_FORGET_DIALOG_STATE: BatchForgetDialogState = { acknowledged: false }

/** Same rigor as canConfirmForget (one checkbox, nothing else) - a batch of ghost tracks is still nothing lost
 * on Rekordbox's side, so it stays lighter than canConfirmBatchDelete. */
export function canConfirmBatchForget(count: number, state: BatchForgetDialogState): boolean {
  return count > 0 && state.acknowledged
}

/** Keys whose row actually succeeded (ok: true) - what the caller should drop from the local list afterward. */
export function succeededKeys(rows: Array<{ ok: boolean; key: string }>): string[] {
  return rows.filter((r) => r.ok).map((r) => r.key)
}

/** One line per failed row, for a plain-Spanish summary after a batch runs partway - never silently swallowed. */
export function failureLines(rows: Array<{ ok: boolean; key: string; message?: string }>, nameByKey: Map<string, string>): string[] {
  return rows.filter((r) => !r.ok).map((r) => `${nameByKey.get(r.key) ?? r.key}: ${r.message ?? 'no se pudo completar'}`)
}

// ---------------------------------------------------------------- "Secciones": the 5 energy sections (Intro → Build Up → Main → Build Down → Outro)
/** The 4 transitions between the 5 sections, in their FIXED order (the same one the backend validates - human_decisions_v1.SECCION_TIPOS). */
export const SECTION_TRANSITIONS = [
  { tipo: 'intro_buildup', label: 'Intro → Build Up' },
  { tipo: 'buildup_main', label: 'Build Up → Main' },
  { tipo: 'main_builddown', label: 'Main → Build Down' },
  { tipo: 'builddown_outro', label: 'Build Down → Outro' },
] as const
export type SectionTipo = (typeof SECTION_TRANSITIONS)[number]['tipo']
export const SECTION_NAMES = ['Intro', 'Build Up', 'Main', 'Build Down', 'Outro'] as const
/** Neutral greys, NEVER the harmonic palette: colour on this waveform means harmony. Light = quiet (Intro/Outro), mid = Build Up/Down, dark = Main. */
export const SECTION_GREY = ['#c9c9c9', '#8e8e8e', '#555555', '#8e8e8e', '#c9c9c9'] as const

/** One slot of the 4: not marked yet, "this track does not have it", or a mark already carried to its 8-bar block. */
export type SectionSlot = { status: 'sin_marcar' } | { status: 'no_existe' } | { status: 'marcado'; ms: number }
export type SectionDraft = Record<SectionTipo, SectionSlot>

export const emptySectionDraft = (): SectionDraft =>
  ({ intro_buildup: { status: 'sin_marcar' }, buildup_main: { status: 'sin_marcar' }, main_builddown: { status: 'sin_marcar' }, builddown_outro: { status: 'sin_marcar' } })

/** Live order check: the marked transitions must go strictly forward in time. Returns a message per slot that breaks it (null = fine). */
export function sectionOrderErrors(draft: SectionDraft): Record<SectionTipo, string | null> {
  const out = { intro_buildup: null, buildup_main: null, main_builddown: null, builddown_outro: null } as Record<SectionTipo, string | null>
  const marked = SECTION_TRANSITIONS.map((t, i) => ({ t, i, s: draft[t.tipo] })).filter((x): x is { t: (typeof SECTION_TRANSITIONS)[number]; i: number; s: Extract<SectionSlot, { status: 'marcado' }> } => x.s.status === 'marcado')
  for (let a = 0; a < marked.length; a++) {
    for (let b = a + 1; b < marked.length; b++) {
      if (marked[b]!.s.ms <= marked[a]!.s.ms) {
        out[marked[b]!.t.tipo] ??= `Tiene que ir después de «${marked[a]!.t.label}» (${mmSs(marked[a]!.s.ms / 1000)})`
        out[marked[a]!.t.tipo] ??= `Tiene que ir antes de «${marked[b]!.t.label}» (${mmSs(marked[b]!.s.ms / 1000)})`
      }
    }
  }
  return out
}

export const sectionsHaveOrderError = (draft: SectionDraft): boolean => Object.values(sectionOrderErrors(draft)).some((e) => e !== null)
/** All four decided (marked or "no la tiene"): only then can they be saved together. */
export const sectionsComplete = (draft: SectionDraft): boolean => SECTION_TRANSITIONS.every((t) => draft[t.tipo].status !== 'sin_marcar')

/** A mark is kept on the nearest bar-1 pulse of where it was put - never on the 8-bar grid the system already assumes (that would
 * make the marks' vote on the phrase confirm itself). */
export function snapMark(ms: number, grid: Array<[number, number]>): { ms: number } | null {
  let at: number | null = null
  for (const [t, beat] of grid) if (beat === 1 && (at === null || Math.abs(t - ms) < Math.abs(at - ms))) at = t
  return at === null ? null : { ms: at }
}

export const MIN_SECTION_GAP_BARS = 4

/** The "are you sure?" shown the moment a mark lands closer than 4 bars to another one (a slipped click or key); null
 * when it is far enough. Never a Review question or a lasting warning: the person can keep it. */
export function closeMarkWarning(draft: SectionDraft, tipo: SectionTipo, ms: number, grid: Array<[number, number]>): string | null {
  const bar = barAtMs(grid, ms)
  if (bar === null) return null
  for (const other of SECTION_TRANSITIONS) {
    const s = draft[other.tipo]
    if (other.tipo === tipo || s.status !== 'marcado') continue
    const gap = Math.abs((barAtMs(grid, s.ms) ?? bar) - bar)
    if (gap < MIN_SECTION_GAP_BARS) {
      return `¿Seguro? Quedan muy juntas: ${gap === 0 ? 'en el mismo compás que' : `a ${gap} ${gap === 1 ? 'compás' : 'compases'} de`} «${other.label}».`
    }
  }
  return null
}

/** The bands the marks draw: each marked transition ends the section before it. A band is only NAMED when it is certain which section it is
 * (the transition right before it was marked, or the one right after it, and nothing in between is undecided). */
export function sectionBands(draft: SectionDraft, durationMs: number): Array<{ name: string | null; startMs: number; endMs: number; grey: string | null }> {
  const marks = SECTION_TRANSITIONS.map((t, i) => ({ i, s: draft[t.tipo] })).filter((x): x is { i: number; s: Extract<SectionSlot, { status: 'marcado' }> } => x.s.status === 'marcado' && !sectionsHaveOrderErrorFor(draft, x.i))
    .sort((a, b) => a.s.ms - b.s.ms)
  if (marks.length === 0 || durationMs <= 0) return []
  const out: Array<{ name: string | null; startMs: number; endMs: number; grey: string | null }> = []
  const nameFor = (afterIdx: number | null, beforeIdx: number | null): number | null => {
    // section k lies between transition k-1 (before it) and transition k (after it)
    if (afterIdx !== null && beforeIdx !== null) return afterIdx + 1 === beforeIdx ? beforeIdx : null
    if (afterIdx !== null) return afterIdx + 1
    if (beforeIdx !== null) return beforeIdx
    return null
  }
  let start = 0
  let prev: number | null = null
  for (const m of marks) {
    const k = nameFor(prev, m.i)
    out.push({ name: k === null ? null : SECTION_NAMES[k]!, startMs: start, endMs: m.s.ms, grey: k === null ? null : SECTION_GREY[k]! })
    start = m.s.ms
    prev = m.i
  }
  const kLast = prev === null ? null : prev + 1
  out.push({ name: kLast === null ? null : SECTION_NAMES[kLast]!, startMs: start, endMs: durationMs, grey: kLast === null ? null : SECTION_GREY[kLast]! })
  return out.filter((b) => b.endMs > b.startMs)
}
const sectionsHaveOrderErrorFor = (draft: SectionDraft, i: number): boolean => sectionOrderErrors(draft)[SECTION_TRANSITIONS[i]!.tipo] !== null

/** "Marcado: quedó en 3:12 (compás 97)" - shown the instant a mark is taken, so the person sees WHERE it landed. */
export function sectionLandedMessage(tipoLabel: string, ms: number, bar: number | null): string {
  return `${tipoLabel}: quedó en ${mmSs(ms / 1000)}${bar !== null ? ` (compás ${bar})` : ''}, el compás más cercano.`
}

/** The saved state the backend reports (preview.sections.slots) turned into a draft, each mark where it was saved. */
export function sectionDraftFromSaved(slots: SectionSavedSlot[], grid: Array<[number, number]>): SectionDraft {
  const d = emptySectionDraft()
  for (const s of slots) {
    if (s.status === 'no_existe') d[s.tipo as SectionTipo] = { status: 'no_existe' }
    else if (s.status === 'marcado') {
      const snapped = snapMark(s.ms ?? s.snappedMs ?? 0, grid)
      if (snapped) d[s.tipo as SectionTipo] = { status: 'marcado', ms: snapped.ms }
    }
  }
  return d
}
export interface SectionSavedSlot { tipo: string; label: string; status: 'sin_marcar' | 'marcado' | 'no_existe'; ms: number | null; bar: number | null; snappedMs: number | null; snappedBar: number | null }
export interface SectionsPanelData { slots: SectionSavedSlot[]; names: string[]; orderConflict: boolean; complete: boolean }
export interface PhaDecidedNote { kind: string; text: string }

/** The bar number (1 = the first downbeat of the grid) a time falls in - the same count the backend's bar_positions.Locator uses. */
export function barAtMs(grid: Array<[number, number]>, ms: number): number | null {
  if (grid.length === 0) return null
  let idx = 0
  let best = Infinity
  for (let i = 0; i < grid.length; i++) {
    const d = Math.abs(grid[i]![0] - ms)
    if (d < best) { best = d; idx = i }
  }
  let bar = 0
  for (let i = 0; i <= idx; i++) if (grid[i]![1] === 1) bar++
  return bar > 0 ? bar : null
}

// ---------------------------------------------------------------- the three zones: Para revisar / Listos para escribir / Avisos
/** What a track in "Avisos" needs: something OUTSIDE PHA (import / analyze in Rekordbox) or a real system error - never a question.
 * What the compression resolved is NOT an aviso (it is told in «Qué decidió PHA»), and what it could not resolve is a question. */
export type AvisoCode = 'error' | 'cambio_manual' | 'sin_grilla' | 'sin_importar' | 'sin_analizar'
export const AVISO_CODES: readonly AvisoCode[] = ['error', 'cambio_manual', 'sin_grilla', 'sin_importar', 'sin_analizar']
/** tone: red is ONLY for a real system error; "sin grilla" is orange (warn); the rest is grey. */
export const AVISO_META: Record<AvisoCode, { label: string; tone: 'danger' | 'warn' | 'neutral'; why: string }> = {
  error: { label: 'Error del sistema', tone: 'danger', why: 'PHA falló al calcular este tema. Si se repite, avisá: no hay nada que responder acá.' },
  cambio_manual: { label: 'Cambiado en Rekordbox', tone: 'warn', why: 'Cambiaste en Rekordbox algo que PHA había escrito: PHA conserva tu cambio y no escribe este tema.' },
  sin_grilla: { label: 'Sin grilla', tone: 'warn', why: 'Rekordbox no tiene la grilla de este tema: analizalo en Rekordbox y volvé.' },
  sin_importar: { label: 'Sin importar', tone: 'neutral', why: 'Todavía no está en Rekordbox: importalo y analizalo ahí.' },
  sin_analizar: { label: 'Sin analizar', tone: 'neutral', why: 'El tema ya está en Rekordbox, pero PHA todavía no tiene su plan calculado. El análisis de PHA se lanza desde Prepare ▸ Pipeline.' },
}

/** The aviso a track carries, or null. A track with an open question is never an aviso (the question comes first). */
export function avisoOf(e: Pick<ReviewEntry, 'contentId' | 'status' | 'flags' | 'hasGrid' | 'manualEdit'>, qi: QuestionIndex): AvisoCode | null {
  if (categoryOf(e, qi) === 'duda') return null
  switch (e.status) {
    case 'fallo': return 'error'
    case 'no_importado_a_rekordbox': return 'sin_importar'
    case 'pendiente_de_reanalisis': return e.hasGrid ? 'sin_analizar' : 'sin_grilla'
    case 'vigente': return e.flags.some((f) => f.code === 'NO_GRID') ? 'sin_grilla' : e.manualEdit ? 'cambio_manual' : null
    default: return null // bloqueado is a question; desactualizado is a transitory recalculation
  }
}

/** "Listos para escribir": tracks whose writing WOULD change Rekordbox (dry_run's WOULD_WRITE) - never merely "has no questions":
 * a track already written and up to date is not ready to write. */
export function isReadyToWrite(e: Pick<ReviewEntry, 'contentId' | 'status' | 'flags' | 'eligible' | 'wouldWrite'>, qi: QuestionIndex): boolean {
  return categoryOf(e, qi) === 'al_dia' && e.eligible && e.wouldWrite === true
}

export interface ZoneCounts {
  revisar: { questions: number; tracks: number; byKind: Record<QueueKind, number> }
  escribir: number
  avisos: { tracks: number; byCode: Record<AvisoCode, number> }
}

/** The numbers on the three zone cards - the same classification the lists use, so a card and its list can never disagree. */
export function zoneCounts(entries: ReviewEntry[], questions: ReadonlyArray<Pick<DudaQuestion, 'contentId' | 'kind'>>): ZoneCounts {
  const qi = questionIndex(questions)
  const known = new Set(entries.map((e) => e.contentId).filter((c): c is string => c !== null))
  const byKind: Record<QueueKind, number> = { compas: 0, frase: 0, voz: 0, cue_conflict: 0, over_limit: 0 }
  for (const q of questions) if (known.has(q.contentId)) byKind[q.kind]++
  let tracks = 0
  const byCode: Record<AvisoCode, number> = { error: 0, cambio_manual: 0, sin_grilla: 0, sin_importar: 0, sin_analizar: 0 }
  let escribir = 0
  for (const e of entries) {
    const cat = categoryOf(e, qi)
    if (cat === 'duda') tracks++
    if (e.status === 'vigente' && e.flags.some((f) => f.code === 'OVER_LIMIT')) byKind.over_limit++
    const aviso = avisoOf(e, qi)
    if (aviso) byCode[aviso]++
    if (isReadyToWrite(e, qi)) escribir++
  }
  return { revisar: { questions: Object.values(byKind).reduce((a, b) => a + b, 0), tracks, byKind }, escribir, avisos: { tracks: Object.values(byCode).reduce((a, b) => a + b, 0), byCode } }
}


/** What the line under a track says after an answer, in words a person reads (never the internal state names): how many questions are
 * left, or that the track is done and where it went. A failed recalculation keeps the server's own message (it says what to do). */
export function resultNotice(i: { serverMessage: string; remaining: number; status: string; wouldWrite: boolean | null | undefined }): string {
  if (/no se pudo/i.test(i.serverMessage)) return i.serverMessage
  const undone = i.serverMessage.startsWith('Deshecho') ? 'Deshecho. ' : ''
  if (i.remaining > 0) return `${undone}Quedan ${i.remaining} ${i.remaining === 1 ? 'pregunta' : 'preguntas'} en este tema.`
  if (i.status !== 'vigente') return i.serverMessage
  if (i.wouldWrite === true) return `${undone}Listo. No quedan preguntas en este tema: pasó a Listos para escribir.`
  if (i.wouldWrite === false) return `${undone}Listo. No quedan preguntas en este tema; Rekordbox ya tiene estos cues.`
  return `${undone}Listo. No quedan preguntas en este tema.`
}
