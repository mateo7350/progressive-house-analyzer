// Thin client for /api/rekordbox-review/* (frontend/devserver/rekordboxReviewPlugin.ts).
// Every failure is turned into a plain-Spanish message; nothing here decides
// anything about cues or Rekordbox - the backend is the only authority.
import type { BatchDeletePreviewRow, BatchDeleteResultRow, BatchForgetResultRow, DecisionData, DeletePreview, DeleteResult, PlaylistGroup, ReviewEntry, ReviewPreview, TrackLibrary } from './reviewLogic'
import type { QuestionKind, VocalQuestion, VocalResponse } from './vocalLogic'

const BASE = '/api/rekordbox-review'

export type ApiResult<T> = { ok: true; data: T } | { ok: false; error: string; message: string }

async function call<T>(method: 'GET' | 'POST', path: string, body?: unknown): Promise<ApiResult<T>> {
  try {
    const res = await fetch(`${BASE}/${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    const json = await res.json().catch(() => null)
    if (!res.ok || !json || json.ok === false) {
      return { ok: false, error: json?.error ?? `HTTP_${res.status}`, message: json?.message ?? 'No pude comunicarme con el servidor local. ¿Está corriendo el dev server?' }
    }
    return { ok: true, data: json as T }
  } catch {
    return { ok: false, error: 'NETWORK', message: 'No pude comunicarme con el servidor local. ¿Está corriendo el dev server?' }
  }
}

export interface ReviewListResponse {
  rekordboxOpen: boolean
  generatedAt: string
  tracks: ReviewEntry[]
  groups: PlaylistGroup[]
  playlistsAvailable: boolean
  masterDbUnchanged: boolean
  /** docs/PENDIENTES.md: tracks whose analysis file could not be read (shown with frozen/old cues) - also present
   * per track as the CONTEXT_UNREADABLE flag; this is the same count, for a global banner. */
  unreadableContextsCount: number
  /** 2026-10-05: tracks whose own chained Melody / other-bands auto-analysis stage failed (MELODY_PENDING /
   * RHYTHM_BANDS_PENDING flags) - same counts, for a global banner, never confused with "sin melodía" (no flag). */
  melodyPendingCount: number
  rhythmBandsPendingCount: number
}

/** A vocal request carries no `kind` at all (exactly as before); melody/rhythm ones add it. */
function withKind<T extends Record<string, unknown>>(payload: T, kind: QuestionKind): T | (T & { kind: QuestionKind }) {
  return kind === 'vocal' ? payload : { ...payload, kind }
}

export interface VocalListResponse {
  questions: VocalQuestion[]
  groups: PlaylistGroup[]
  playlistsAvailable: boolean
  progress: { answered: number; total: number }
  policy: { old_library_auto_rule: 'v1' | 'v2' }
  doubtBand: [number, number]
  masterDbUnchanged: boolean
}

export interface BatchPreviewRow {
  key: string
  name: string
  stateHash: string | null
  eligible: boolean
  eligibilityReason: string
  dbMatchesDecision: boolean | null
  manualCues?: number
}

export interface WriteResponse {
  backup: string
  integrity: string
  tracksWritten: number
  tracksUnchanged: number
  cuesVerified: number
  readback: Array<{ content_id: string; ok: boolean; delta_zero_vs_pqtz: boolean; hot_cues_unchanged: boolean; foreign_memory_cues_removed: boolean; contentcue_consistent: boolean }>
  othersUnchanged: boolean
  /** Read back from a NEW process after closing the DB; without this the write is never reported as done. */
  persisted: { ok: boolean; file_changed: boolean; wal_bytes: number; new_process_readback_ok: boolean; tracks_checked: number }
  dbSha256Before: string
  dbSha256After: string
  message: string
}

export interface HealthCheckItem {
  id: string
  label: string
  status: 'ok' | 'warn' | 'fail'
  message: string
  fix: string
}

export interface HealthReport {
  ok: boolean
  ready_to_write: boolean
  generated_at: string
  summary: string
  checks: HealthCheckItem[]
  backups: { count: number; total_mb: number; files: Array<{ name: string; mb: number; modified: string }> }
}

export type DecisionPayload = Omit<DecisionData, 'decided_at'>

/** Wire shape of GET waveform-3band (scripts/rekordbox_writers/review_api.py's `waveform-3band` command) -
 * `available: false` omits every other field (Python never sends fields it doesn't have real data for). */
export interface ThreeBandWaveformResponse {
  available: boolean
  resolutionHz?: number
  durationSeconds?: number
  detail?: { low: number[]; mid: number[]; high: number[] }
  preview?: { low: number[]; mid: number[]; high: number[] }
}

export const reviewApi = {
  health: () => call<{ health: HealthReport }>('GET', 'health'),
  list: () => call<ReviewListResponse>('GET', 'review-list'),
  status: (trackId: string) => call<{ rekordboxOpen: boolean; inRekordbox: boolean | null; hasPqtz: boolean | null; contentId: string | null; message: string }>('GET', `status?trackId=${encodeURIComponent(trackId)}`),
  /** `quadratures` ("Editar cuadraturas") adds every quadrature on the grid to the answer; without it the request is
   * exactly the one it always was. */
  preview: (key: string, decision?: DecisionPayload, quadratures = false) =>
    call<ReviewPreview>('POST', 'preview', quadratures ? { key, decision, quadratures: true } : { key, decision }),
  previewBatch: (keys: string[]) => call<{ tracks: BatchPreviewRow[]; rekordboxOpen: boolean }>('POST', 'preview', { keys }),
  saveDecision: (key: string, decision: DecisionPayload) => call<{ decision: DecisionData; key: string }>('POST', 'decision', { action: 'save', key, decision }),
  restore: (key: string) => call<{ decision: DecisionData; key: string }>('POST', 'decision', { action: 'restore', key }),
  approveClean: () => call<{ approved: number }>('POST', 'decision', { action: 'approve_clean' }),
  write: (keys: string[], previewHashes: Record<string, string>) => call<WriteResponse>('POST', 'write', { keys, previewHashes }),
  vocalList: (playlist?: string) => call<VocalListResponse>('GET', `vocal-list${playlist ? `?playlist=${encodeURIComponent(playlist)}` : ''}`),
  /** "Preguntas" list of one kind; 'vocal' is the same data as vocalList. */
  questionList: (kind: QuestionKind, playlist?: string) =>
    call<VocalListResponse>('GET', `question-list?kind=${kind}${playlist ? `&playlist=${encodeURIComponent(playlist)}` : ''}`),
  vocalAnswer: (contentId: string, quadrature: number, respuesta: VocalResponse, kind: QuestionKind = 'vocal') =>
    call<{ answer: unknown; cuesChanged: boolean; message: string }>('POST', 'vocal-answer', withKind({ contentId, quadrature, respuesta }, kind)),
  vocalUndo: (contentId: string, quadrature: number, kind: QuestionKind = 'vocal') =>
    call<{ undone: boolean; cuesChanged: boolean; message: string }>('POST', 'vocal-undo', withKind({ contentId, quadrature }, kind)),
  vocalPolicy: (rule?: 'v1' | 'v2') => call<{ policy: { old_library_auto_rule: 'v1' | 'v2' } }>(rule ? 'POST' : 'GET', 'vocal-policy', rule ? { rule } : undefined),
  vocalBatchAnswer: (contentId: string, quadratures: number[], respuesta: VocalResponse, kind: QuestionKind = 'vocal') =>
    call<{ applied: unknown[]; quadratures: number[]; cuesChanged: boolean; message: string }>('POST', 'vocal-batch-answer', withKind({ contentId, quadratures, respuesta }, kind)),
  vocalBatchUndo: (contentId: string, quadratures: number[], kind: QuestionKind = 'vocal') =>
    call<{ undone: number[]; cuesChanged: boolean; message: string }>('POST', 'vocal-batch-undo', withKind({ contentId, quadratures }, kind)),
  /** Marks the exact beat heard while listening in "Vocales" as a real, persisted cue correction (a "pin" cue
   * override, immune to phase/global-shift) - independent of the si/no/no_se vocal answer for the same quadrature.
   * `key` is the track's "Para revisar" key (not contentId); `ms` is the absolute position in the track. */
  vocalMarkBeat: (key: string, ms: number) => call<{ decision: DecisionData; key: string; pinnedCueIndex: number }>('POST', 'vocal-mark-beat', { key, ms }),
  /** Mono envelope (blueDetail/overviewPreview) - kept working, currently unused: "Para revisar" draws mode='threeBand'. */
  waveform: (key: string) => call<{ peaksPerSecond: number; durationMs: number; peaks: Array<[number, number]> }>('GET', `waveform?key=${encodeURIComponent(key)}`),
  /** Real Rekordbox 3-band waveform (PWV6/PWV7 from ANLZ, via pyrekordbox) - the one "Para revisar" actually draws.
   * `available: false` responses omit resolutionHz/durationSeconds/detail/preview entirely (nothing to send). */
  waveform3Band: (key: string) => call<ThreeBandWaveformResponse>('GET', `waveform-3band?key=${encodeURIComponent(key)}`),
  deletePreview: (key: string) => call<DeletePreview>('GET', `delete-preview?key=${encodeURIComponent(key)}`),
  /** Real deletion - NEVER call without the user having confirmed twice in the UI's own dialog first. */
  deleteTrack: (key: string) => call<DeleteResult>('POST', 'delete', { key, confirm: true }),
  /** "Olvidar": removes a track from PHA's own review list that is NOT in Rekordbox any more (deleted by hand,
   * outside the app) - never touches Rekordbox nor the track's original analysis source (see forgotten_tracks.py).
   * Refused (STILL_IN_REKORDBOX) if the track IS still there - use deleteTrack for that instead. */
  forgetTrack: (key: string) => call<{ key: string; forgottenAt: string }>('POST', 'forget-track', { key }),
  // ---- batch delete/forget (point 2: multi-select) - same underlying per-track operations, one call for many keys.
  deletePreviewBatch: (keys: string[]) => call<{ tracks: BatchDeletePreviewRow[]; rekordboxOpen: boolean }>('POST', 'delete-preview-batch', { keys }),
  /** Real batch deletion - NEVER call without the user having confirmed via BatchDeleteDialog first. */
  deleteBatch: (keys: string[]) => call<{ tracks: BatchDeleteResultRow[] }>('POST', 'delete-batch', { keys, confirm: true }),
  forgetBatch: (keys: string[]) => call<{ tracks: BatchForgetResultRow[] }>('POST', 'forget-batch', { keys }),
  // ---- user-defined libraries (Library view) - see track_libraries.py; unrelated to the old/new/dev source tag.
  libraryList: () => call<{ libraries: TrackLibrary[]; assignments: Record<string, string> }>('GET', 'library-list'),
  libraryCreate: (name: string) => call<{ library: TrackLibrary }>('POST', 'library-create', { name }),
  libraryRename: (id: string, name: string) => call<{ library: TrackLibrary }>('POST', 'library-rename', { id, name }),
  libraryDelete: (id: string) => call<{ id: string }>('POST', 'library-delete', { id }),
  /** `libraryId: null` unassigns every given key. A single key and a bulk move are the same call. */
  libraryAssign: (keys: string[], libraryId: string | null) => call<{ moved: number; libraryId: string | null }>('POST', 'library-assign', { keys, libraryId }),
}
