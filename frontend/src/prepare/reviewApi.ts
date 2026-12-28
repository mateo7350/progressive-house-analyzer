// Thin client for /api/rekordbox-review/* (frontend/devserver/rekordboxReviewPlugin.ts).
// Every failure is turned into a plain-Spanish message; nothing here decides
// anything about cues or Rekordbox - the backend is the only authority.
import { normalizeTrackName } from '../app/trackLabel'
import { z } from 'zod'
import { apiFetchJson, ApiError, describeZodError, noteApiError } from '../api/client'
import {
  AnswerOkSchema, FixGridResponseSchema, BatchDeleteSchema, BatchDeletePreviewSchema, BatchForgetSchema, PlaylistEditSchema, PlaylistCreateSchema, PlaylistAddSchema, PlaylistFoldersSchema, LoopPlaylistsStateSchema, LoopDecisionSchema, LoopWriteSchema, DudasListSchema, HealthSchema, PlaylistViewSchema, LastWriteSchema, UndoWriteSchema, ReviewListSchema,
  ReviewPreviewSchema, CueEditSchema, ThreeBandWaveformSchema, WriteResponseSchema, RecalcStatusSchema,
  WriteScreenSchema, RekordboxOpenSchema, WriteProgressSchema, SectionDraftResponseSchema,
} from '../api/reviewSchemas'
import type { DecisionData, SectionDraft } from './reviewLogic'
import { writingRekordbox } from '../app/rekordboxWrites'
import { T } from '../texts'

export type { HealthReport, LastWrite, WriteResponse } from '../api/reviewSchemas'

const BASE = '/api/rekordbox-review'
const NO_SERVER = T.prepare.reviewApi.noPudeComunicarmeConPha

/** `unchanged`: only on a failed write - whether Rekordbox was checked to hold what it held before. */
export type ApiResult<T> = { ok: true; data: T } | { ok: false; error: string; message: string; unchanged?: boolean }

const ErrorEnvelope = z.looseObject({ ok: z.boolean().optional(), error: z.string().nullish(), message: z.string().nullish() })

// While developing, React runs every mount effect twice: the same read asked twice in one burst is sent once. The
// window is far too short for anything to have changed in between.
const BURST_MS = 100
const reads = new Map<string, { at: number; answer: Promise<unknown> }>()

// The waveform only depends on the audio: the last few are kept, so the next track's is ready before it is opened.
const WAVEFORMS_KEPT = 8
const waveforms = new Map<string, Promise<ApiResult<z.infer<typeof ThreeBandWaveformSchema>>>>()
function waveformOf(key: string): Promise<ApiResult<z.infer<typeof ThreeBandWaveformSchema>>> {
  const known = waveforms.get(key)
  if (known) return known
  const asked = call('GET', `waveform-3band?key=${encodeURIComponent(key)}`, ThreeBandWaveformSchema)
  waveforms.set(key, asked)
  if (waveforms.size > WAVEFORMS_KEPT) waveforms.delete(waveforms.keys().next().value!)
  void asked.then((res) => { if (!res.ok) waveforms.delete(key) }) // a failed read is asked again
  return asked
}

export type FolderChange =
  | { op: 'create_folder'; name: string }
  | { op: 'rename'; id: string; name: string }
  | { op: 'move'; id: string; parentId: string | null }
  | { op: 'delete_folder'; id: string; expected: string[] }
  | { op: 'delete_playlist'; id: string; expected: string[] }

function call<S extends z.ZodType>(method: 'GET' | 'POST', path: string, schema: S, body?: unknown): Promise<ApiResult<z.infer<S>>> {
  if (method !== 'GET') return send(method, path, schema, body)
  const asked = reads.get(path)
  if (asked && Date.now() - asked.at < BURST_MS) return asked.answer as Promise<ApiResult<z.infer<S>>>
  const answer = send(method, path, schema)
  reads.set(path, { at: Date.now(), answer })
  return answer
}

/** Every call is validated against `schema` (src/api/reviewSchemas.ts); a body that does not match is reported as
 * a CONTRACT error naming the exact field, never handed to the UI half-shaped. */
async function send<S extends z.ZodType>(method: 'GET' | 'POST', path: string, schema: S, body?: unknown): Promise<ApiResult<z.infer<S>>> {
  const url = `${BASE}/${path}`
  let status = 0
  let json: unknown
  let httpOk = false
  try {
    // a browser driven by a program (a test) says so on every answer: the server keeps those out of the real store
    const sent = path === 'decision' && navigator.webdriver ? { ...(body as Record<string, unknown>), automated: true } : body
    ;({ status, ok: httpOk, json } = await apiFetchJson(url, { method, body: sent }))
  } catch (err) {
    const kind = err instanceof ApiError ? err.kind : 'network'
    return { ok: false, error: kind === 'network' ? 'NETWORK' : `HTTP_${status}`, message: NO_SERVER }
  }
  const env = ErrorEnvelope.safeParse(json)
  if (!httpOk || !env.success || env.data.ok === false) {
    const unchanged = (json as { unchanged?: unknown } | undefined)?.unchanged
    return { ok: false, error: (env.success ? env.data.error : null) ?? `HTTP_${status}`, message: (env.success ? env.data.message : null) ?? NO_SERVER, ...(typeof unchanged === 'boolean' ? { unchanged } : {}) }
  }
  const parsed = schema.safeParse(json)
  if (!parsed.success) {
    const detail = describeZodError(parsed.error)
    noteApiError(new ApiError('schema', url, T.prepare.reviewApi.laRespuestaNoTieneEl(detail), { status }))
    return { ok: false, error: 'CONTRACT', message: T.prepare.reviewApi.laRespuestaDeNoTiene(path, detail) }
  }
  return { ok: true, data: parsed.data as z.infer<S> }
}

export type DecisionPayload = Omit<DecisionData, 'decided_at'>

export const reviewApi = {
  // never answered from a moment ago: every press of «Revisar» looks again
  health: () => send('GET', 'health', HealthSchema),
  // a track whose artist is missing (or the text "undefined") is always shown as «Sin artista — Título»
  list: async () => {
    const res = await call('GET', 'review-list', ReviewListSchema)
    return res.ok ? { ...res, data: { ...res.data, tracks: res.data.tracks.map((t) => ({ ...t, name: normalizeTrackName(t.name) })) } } : res
  },
  playlistView: () => call('GET', 'playlist-view', PlaylistViewSchema),
  /** The section marks not saved yet: what comes back if the tab is closed or dies half way. */
  sectionDraft: (contentId: string) => call('GET', `section-draft?contentId=${encodeURIComponent(contentId)}`, SectionDraftResponseSchema),
  keepSectionDraft: (contentId: string, draft: SectionDraft | null) => call('POST', 'section-draft', SectionDraftResponseSchema, { contentId, draft }),
  preview: (key: string, decision?: DecisionPayload) => call('POST', 'preview', ReviewPreviewSchema, { key, decision }),
  /** "Quitar": the cue's position in seconds (never its number in a list). The track is recalculated at once. */
  deleteCue: (key: string, seconds: number) => call('POST', 'decision', CueEditSchema, { kind: 'cue_delete', key, seconds }),
  undeleteCue: (contentId: string, decisionId: string) => call('POST', 'decision', CueEditSchema, { kind: 'cue_undelete', contentId, decisionId }),
  /** The real write. `previewHashes` are the plan fingerprints (stateHash) of what the screen showed and `shownCues`
   * the cues themselves: the backend refuses if either changed since. */
  write: (keys: string[], previewHashes: Record<string, string>, shownCues: Record<string, string>) => writingRekordbox(call('POST', 'write', WriteResponseSchema, { keys, previewHashes, confirm: true, shownCues })),
  /** What "Deshacer la última escritura" would undo (read-only). */
  lastWrite: () => call('GET', 'last-write', LastWriteSchema),
  /** Writes Rekordbox: puts back what the last write replaced. `writtenAt` = the one the person was shown. */
  undoWrite: (writtenAt: string) => writingRekordbox(call('POST', 'undo-write', UndoWriteSchema, { confirm: true, writtenAt })),
  /** 2026-11-13 (contrato único): "Dudas" nuevo - compás/frase/voz/conflictos de cues, mezclados por
   * tiempo real. Sin kind: todas; con un kind viejo ('vocal'/'melody'/'rhythm') el backend lo rechaza con
   * un error claro (RETIRED_KIND), nunca en silencio. */
  dudasList: () => call('GET', 'question-list', DudasListSchema),
  /** El escritor ÚNICO para compás/frase/voz - mismo endpoint 'decision', con el kind correspondiente. */
  answerCompas: (contentId: string, barResidue: number) => call('POST', 'decision', AnswerOkSchema, { kind: 'compas', contentId, barResidue }),
  fixGrid: (contentId: string) => writingRekordbox(call('POST', 'fix-grid', FixGridResponseSchema, { contentId })),
  answerCompasUnknown: (contentId: string) => call('POST', 'decision', AnswerOkSchema, { kind: 'compas', contentId, answer: 'no_se_puede' }),
  answerFraseUnknown: (contentId: string) => call('POST', 'decision', AnswerOkSchema, { kind: 'frase', contentId, answer: 'no_se_puede' }),
  answerFrase: (contentId: string, phraseResidue: number) => call('POST', 'decision', AnswerOkSchema, { kind: 'frase', contentId, phraseResidue }),
  /** "Dejarla así": the cues go on the grid as it is. */
  leaveGrid: (contentId: string) => call('POST', 'decision', AnswerOkSchema, { kind: 'grilla', contentId, answer: 'dejar_asi' }),
  /** One section mark moved by answering a question (so «Deshacer» can take it back). */
  moveSectionMark: (contentId: string, tipo: string, seconds: number) =>
    call('POST', 'decision', AnswerOkSchema, { kind: 'seccion', contentId, tipo, answer: 'marcado', seconds, fromQuestion: true }),
  /** An opened track's out-of-date (or missing) plan goes first in line. Writes nothing to Rekordbox. */
  recalculate: (contentId: string, again = false) => call('POST', 'recalculate', RecalcStatusSchema, { contentId, again }),
  recalcStatus: () => call('GET', 'recalc-status', RecalcStatusSchema),
  /** The 4 transitions of one track, saved together; the track is recalculated once, in the same call. */
  saveSections: (contentId: string, items: Array<{ tipo: string; answer: 'marcado' | 'no_existe'; seconds?: number }>) =>
    call('POST', 'decision', AnswerOkSchema, { kind: 'secciones', contentId, items }),
  /** A section hot cue moved in Rekordbox becomes that section's mark (nothing is written to Rekordbox). */
  takeHotCue: (contentId: string) => call('POST', 'decision', AnswerOkSchema, { kind: 'tomar_hotcue', contentId }),
  /** Several adjacent voice stretches answered the same way - recorded one by one, the track recalculated once. */
  answerVozGroup: (contentId: string, spans: Array<{ startSeconds: number; endSeconds: number }>, answer: 'si' | 'no' | 'no_se_puede') =>
    call('POST', 'decision', AnswerOkSchema, { kind: 'voz_grupo', contentId, spans, answer }),
  /** "Deshacer": revokes these answers (the last ones given on this track) and says what they were. */
  undoAnswer: (contentId: string, decisionIds: string[]) =>
    call('POST', 'decision', AnswerOkSchema, { kind: 'deshacer', contentId, ...(decisionIds.length ? { decisionIds } : {}) }),
  answerVoz: (contentId: string, startSeconds: number, endSeconds: number, answer: 'si' | 'no' | 'no_se_puede') =>
    call('POST', 'decision', AnswerOkSchema, { kind: 'voz', contentId, startSeconds, endSeconds, answer }),
  /** Real Rekordbox 3-band waveform (PWV6/PWV7 from ANLZ, via pyrekordbox) - the one "Para revisar" actually draws.
   * `available: false` responses omit resolutionHz/durationSeconds/detail/preview entirely (nothing to send). */
  waveform3Band: (key: string) => waveformOf(key),
  // ---- batch delete/forget (point 2: multi-select) - same underlying per-track operations, one call for many keys.
  deletePreviewBatch: (keys: string[]) => call('POST', 'delete-preview-batch', BatchDeletePreviewSchema, { keys }),
  /** Deletes from Rekordbox - NEVER call without the user having confirmed in RemoveTrackDialog. */
  deleteBatch: (keys: string[]) => writingRekordbox(call('POST', 'delete-batch', BatchDeleteSchema, { keys, confirm: true })),
  /** Writes master.db: new order (and which tracks stay) of ONE Rekordbox playlist. NEVER call without the person having confirmed
   * in the order editor. `expectedBefore` is the order the screen showed: a different playlist now means nothing is written. */
  playlistEdit: (playlistId: string, order: string[], expectedBefore: string[]) => writingRekordbox(call('POST', 'playlist-edit', PlaylistEditSchema, { playlistId, order, expectedBefore, confirm: true })),
  /** Writes master.db: these tracks at the END of an existing normal playlist; nothing there moves. `expectedBefore` is the order the
   * screen showed. NEVER call without the person having confirmed in the «Agregar a una playlist» panel. */
  playlistAdd: (playlistId: string, add: string[], expectedBefore: string[]) => writingRekordbox(call('POST', 'playlist-add', PlaylistAddSchema, { playlistId, add, expectedBefore, confirm: true })),
  /** Writes master.db: a NEW playlist (empty or with these tracks, in this order) at the root (`parentId` null) or in a folder.
   * NEVER call without the person having confirmed in the «Nueva playlist» panel. */
  playlistCreate: (name: string, parentId: string | null, order: string[]) => writingRekordbox(call('POST', 'playlist-create', PlaylistCreateSchema, { name, parentId, order, confirm: true })),
  /** Writes master.db: one change to folders, or a playlist deleted (never a track). NEVER call without the person having pressed it. */
  playlistFolders: (change: FolderChange) => writingRekordbox(call('POST', 'playlist-folders', PlaylistFoldersSchema, { ...change, confirm: true })),
  /** The seven loop playlists as the rule gives them now, who stays out of each and why, and whether Rekordbox is behind (read-only). */
  loopPlaylistsState: () => call('GET', 'loop-playlists-state', LoopPlaylistsStateSchema),
  /** Pin / exclude / take back one track in one loop playlist. PHA's own store: Rekordbox is not touched. */
  loopPlaylistsDecide: (loop: number | 'sin_armonia', contentId: string, action: 'pin' | 'exclude' | 'clear') =>
    call('POST', 'loop-playlists-decide', LoopDecisionSchema, { loop, contentId, action }),
  /** `dryRun`: what a write WOULD do (nothing is written, no confirmation needed). Without it: writes master.db - NEVER call without
   * the person having confirmed in the panel. `expected` = the lists the screen showed: different now means nothing is written.
   * `frozen`: ready tracks left unmarked (they stay as they are). `listed`: the rows on screen (dry run). */
  loopPlaylistsWrite: (expected: Record<string, string[]> | null, dryRun: boolean, more?: { frozen?: string[]; listed?: string[] }) => {
    const asked = call('POST', 'loop-playlists-write', LoopWriteSchema, { ...(expected ? { expected } : {}), ...more, ...(dryRun ? { dryRun: true } : { confirm: true }) })
    return dryRun ? asked : writingRekordbox(asked)
  },
  /** Today and after the write, per track (read-only). */
  writeScreen: (keys: string[]) => call('POST', 'write-screen', WriteScreenSchema, { keys }),
  rekordboxOpen: () => call('GET', 'rekordbox-open', RekordboxOpenSchema),
  /** The steps of the write that is running, as the writer reports them. */
  writeProgress: () => call('GET', 'write-progress', WriteProgressSchema),
  /** Stops showing the tracks; nothing is deleted. `evenInRekordbox` for the ones that stay there. */
  forgetBatch: (keys: string[], evenInRekordbox = false) => call('POST', 'forget-batch', BatchForgetSchema, { keys, ...(evenInRekordbox ? { confirmStillInRekordbox: true } : {}) }),
}
