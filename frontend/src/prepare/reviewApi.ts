// Thin client for /api/rekordbox-review/* (frontend/devserver/rekordboxReviewPlugin.ts).
// Every failure is turned into a plain-Spanish message; nothing here decides
// anything about cues or Rekordbox - the backend is the only authority.
import { normalizeTrackName } from '../app/trackLabel'
import { z } from 'zod'
import { apiFetchJson, ApiError, describeZodError, noteApiError } from '../api/client'
import {
  AnswerOkSchema, FixGridResponseSchema, BatchDeleteSchema, BatchDeletePreviewSchema, BatchForgetSchema, BatchPreviewSchema, DeletePreviewSchema, DeleteResultSchema,
  DudasListSchema, ForgetSchema, HealthSchema, LastWriteSchema, UndoWriteSchema, LibraryAssignSchema, LibraryDeleteSchema, LibraryListSchema, LibraryOneSchema, ReviewListSchema,
  ReviewPreviewSchema, SaveDecisionSchema, StatusSchema, ThreeBandWaveformSchema, WritePlanSchema, WriteResponseSchema,
} from '../api/reviewSchemas'
import type { DecisionData } from './reviewLogic'

export type { BatchPreviewRow, HealthCheckItem, HealthReport, LastWrite, ReviewListResponse, ThreeBandWaveformResponse, WritePlan, WriteResponse } from '../api/reviewSchemas'

const BASE = '/api/rekordbox-review'
const NO_SERVER = 'No pude comunicarme con el servidor local. ¿Está corriendo el dev server?'

export type ApiResult<T> = { ok: true; data: T } | { ok: false; error: string; message: string }

const ErrorEnvelope = z.looseObject({ ok: z.boolean().optional(), error: z.string().nullish(), message: z.string().nullish() })

/** Every call is validated against `schema` (src/api/reviewSchemas.ts); a body that does not match is reported as
 * a CONTRACT error naming the exact field, never handed to the UI half-shaped. */
async function call<S extends z.ZodType>(method: 'GET' | 'POST', path: string, schema: S, body?: unknown): Promise<ApiResult<z.infer<S>>> {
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
    return { ok: false, error: (env.success ? env.data.error : null) ?? `HTTP_${status}`, message: (env.success ? env.data.message : null) ?? NO_SERVER }
  }
  const parsed = schema.safeParse(json)
  if (!parsed.success) {
    const detail = describeZodError(parsed.error)
    noteApiError(new ApiError('schema', url, `la respuesta no cumple el contrato: ${detail}`, { status }))
    return { ok: false, error: 'CONTRACT', message: `La respuesta de ${path} no tiene el formato esperado (${detail}).` }
  }
  return { ok: true, data: parsed.data as z.infer<S> }
}

export type DecisionPayload = Omit<DecisionData, 'decided_at'>

export const reviewApi = {
  health: () => call('GET', 'health', HealthSchema),
  // a track whose artist is missing (or the text "undefined") is always shown as «Sin artista — Título»
  list: async () => {
    const res = await call('GET', 'review-list', ReviewListSchema)
    return res.ok ? { ...res, data: { ...res.data, tracks: res.data.tracks.map((t) => ({ ...t, name: normalizeTrackName(t.name) })) } } : res
  },
  status: (trackId: string) => call('GET', `status?trackId=${encodeURIComponent(trackId)}`, StatusSchema),
  /** `quadratures` ("Editar cuadraturas") adds every quadrature on the grid to the answer; without it the request is
   * exactly the one it always was. */
  preview: (key: string, decision?: DecisionPayload, quadratures = false) =>
    call('POST', 'preview', ReviewPreviewSchema, quadratures ? { key, decision, quadratures: true } : { key, decision }),
  previewBatch: (keys: string[]) => call('POST', 'preview', BatchPreviewSchema, { keys }),
  // 2026-11-13 (contrato único, point 4): kind: 'cue' - "Borrar un cue" keeps its real consumer
  // (review_decisions.py's cue_overrides). 'restore' is now 'cue_restore' (same mechanism, clears the
  // overrides). "Aprobar sin dudas" (approveClean) is retired - it saved a status the write path never
  // read; removed below alongside its button.
  saveDecision: (key: string, decision: DecisionPayload) => call('POST', 'decision', SaveDecisionSchema, { kind: 'cue', key, decision }),
  restore: (key: string) => call('POST', 'decision', SaveDecisionSchema, { kind: 'cue_restore', key }),
  /** Phase 1 of cmd_write: the summary of what WOULD be written - nothing is written. `previewHashes` are the plan
   * fingerprints (stateHash) of the previews the user saw; the backend refuses if any plan changed since. */
  writePlan: (keys: string[], previewHashes: Record<string, string>) => call('POST', 'write', WritePlanSchema, { keys, previewHashes }),
  /** Phase 2: the real write (harm_write_v1.real_run) - same fingerprints, plus confirm. */
  write: (keys: string[], previewHashes: Record<string, string>) => call('POST', 'write', WriteResponseSchema, { keys, previewHashes, confirm: true }),
  /** What "Deshacer la última escritura" would undo (read-only). */
  lastWrite: () => call('GET', 'last-write', LastWriteSchema),
  /** Writes Rekordbox: puts back what the last write replaced. `writtenAt` = the one the person was shown. */
  undoWrite: (writtenAt: string) => call('POST', 'undo-write', UndoWriteSchema, { confirm: true, writtenAt }),
  /** 2026-11-13 (contrato único): "Dudas" nuevo - compás/frase/voz/conflictos de cues, mezclados por
   * tiempo real. Sin kind: todas; con un kind viejo ('vocal'/'melody'/'rhythm') el backend lo rechaza con
   * un error claro (RETIRED_KIND), nunca en silencio. */
  dudasList: () => call('GET', 'question-list', DudasListSchema),
  /** El escritor ÚNICO para compás/frase/voz - mismo endpoint 'decision', con el kind correspondiente. */
  answerCompas: (contentId: string, barResidue: number) => call('POST', 'decision', AnswerOkSchema, { kind: 'compas', contentId, barResidue }),
  fixGrid: (contentId: string) => call('POST', 'fix-grid', FixGridResponseSchema, { contentId }),
  answerCompasUnknown: (contentId: string) => call('POST', 'decision', AnswerOkSchema, { kind: 'compas', contentId, answer: 'no_se_puede' }),
  answerFraseUnknown: (contentId: string) => call('POST', 'decision', AnswerOkSchema, { kind: 'frase', contentId, answer: 'no_se_puede' }),
  answerFrase: (contentId: string, phraseResidue: number) => call('POST', 'decision', AnswerOkSchema, { kind: 'frase', contentId, phraseResidue }),
  answerCueConflict: (contentId: string, humanTime: number, answer: 'mantener_borrado' | 'aceptar_nuevo') =>
    call('POST', 'decision', AnswerOkSchema, { kind: 'cue_conflict', contentId, humanTime, answer }),
  /** The 4 transitions of one track, saved together; the track is recalculated once, in the same call. */
  saveSections: (contentId: string, items: Array<{ tipo: string; answer: 'marcado' | 'no_existe'; seconds?: number }>) =>
    call('POST', 'decision', AnswerOkSchema, { kind: 'secciones', contentId, items }),
  /** A section hot cue moved in Rekordbox becomes that section's mark (nothing is written to Rekordbox). */
  takeHotCue: (contentId: string) => call('POST', 'decision', AnswerOkSchema, { kind: 'tomar_hotcue', contentId }),
  /** Several adjacent voice stretches answered the same way - recorded one by one, the track recalculated once. */
  answerVozGroup: (contentId: string, spans: Array<{ startSeconds: number; endSeconds: number }>, answer: 'si' | 'no' | 'no_se_puede') =>
    call('POST', 'decision', AnswerOkSchema, { kind: 'voz_grupo', contentId, spans, answer }),
  /** "Deshacer": revokes the person's last answer on this track, recalculates it, and says what it was. */
  undoAnswer: (contentId: string) =>
    call('POST', 'decision', AnswerOkSchema, { kind: 'deshacer', contentId }),
  answerVoz: (contentId: string, startSeconds: number, endSeconds: number, answer: 'si' | 'no' | 'no_se_puede') =>
    call('POST', 'decision', AnswerOkSchema, { kind: 'voz', contentId, startSeconds, endSeconds, answer }),
  /** Mono envelope (blueDetail/overviewPreview) - kept working, currently unused: "Para revisar" draws mode='threeBand'. */
  waveform: (key: string) => call('GET', `waveform?key=${encodeURIComponent(key)}`, z.object({ peaksPerSecond: z.number(), durationMs: z.number(), peaks: z.array(z.tuple([z.number(), z.number()])) })),
  /** Real Rekordbox 3-band waveform (PWV6/PWV7 from ANLZ, via pyrekordbox) - the one "Para revisar" actually draws.
   * `available: false` responses omit resolutionHz/durationSeconds/detail/preview entirely (nothing to send). */
  waveform3Band: (key: string) => call('GET', `waveform-3band?key=${encodeURIComponent(key)}`, ThreeBandWaveformSchema),
  deletePreview: (key: string) => call('GET', `delete-preview?key=${encodeURIComponent(key)}`, DeletePreviewSchema),
  /** Real deletion - NEVER call without the user having confirmed twice in the UI's own dialog first. */
  deleteTrack: (key: string) => call('POST', 'delete', DeleteResultSchema, { key, confirm: true }),
  /** "Olvidar": removes a track from PHA's own review list that is NOT in Rekordbox any more (deleted by hand,
   * outside the app) - never touches Rekordbox nor the track's original analysis source (see forgotten_tracks.py).
   * Refused (STILL_IN_REKORDBOX) if the track IS still there - use deleteTrack for that instead. */
  forgetTrack: (key: string) => call('POST', 'forget-track', ForgetSchema, { key }),
  // ---- batch delete/forget (point 2: multi-select) - same underlying per-track operations, one call for many keys.
  deletePreviewBatch: (keys: string[]) => call('POST', 'delete-preview-batch', BatchDeletePreviewSchema, { keys }),
  /** Real batch deletion - NEVER call without the user having confirmed via BatchDeleteDialog first. */
  deleteBatch: (keys: string[]) => call('POST', 'delete-batch', BatchDeleteSchema, { keys, confirm: true }),
  forgetBatch: (keys: string[]) => call('POST', 'forget-batch', BatchForgetSchema, { keys }),
  // ---- user-defined libraries (Library view) - see track_libraries.py; unrelated to the old/new/dev source tag.
  libraryList: () => call('GET', 'library-list', LibraryListSchema),
  libraryCreate: (name: string) => call('POST', 'library-create', LibraryOneSchema, { name }),
  libraryRename: (id: string, name: string) => call('POST', 'library-rename', LibraryOneSchema, { id, name }),
  libraryDelete: (id: string) => call('POST', 'library-delete', LibraryDeleteSchema, { id }),
  /** `libraryId: null` unassigns every given key. A single key and a bulk move are the same call. */
  libraryAssign: (keys: string[], libraryId: string | null) => call('POST', 'library-assign', LibraryAssignSchema, { keys, libraryId }),
}
