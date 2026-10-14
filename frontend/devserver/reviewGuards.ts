// Pure logic for the Rekordbox review endpoints (no fs, no child processes, no vite):
// input validation, the "preview must be recent and match the current state"
// rule, error -> plain-Spanish messages, and the request router. The Vite
// plugin (rekordboxReviewPlugin.ts) only wires `runPython` and HTTP to this.
//
// Every real decision (flags, snap, eligibility, backup, transaction, readback)
// lives in scripts/rekordbox_writers/review_api.py; these guards are the
// first line of defence so a bad request never reaches the write path.

export const REVIEW_BASE = '/api/rekordbox-review'
export const SAFE_KEY = /^[A-Za-z0-9_.-]{1,80}$/
export const PREVIEW_TTL_MS = 10 * 60 * 1000
export const MAX_WRITE_KEYS = 300

export interface ReviewResponse {
  status: number
  body: Record<string, unknown>
}

export type RunPython = (command: string, payload: Record<string, unknown>) => Promise<Record<string, unknown>>

export const MESSAGES_ES = {
  invalidJson: 'La solicitud no es válida.',
  unknownRoute: 'Ruta desconocida.',
  badKey: 'Identificador de track inválido.',
  needPreview: 'Abrí la vista previa de este track antes de escribir.',
  stalePreview: 'La vista previa quedó vieja: volvé a abrirla antes de escribir.',
  nothingToWrite: 'No hay tracks para escribir.',
  tooMany: 'Demasiados tracks en un solo lote.',
  rekordboxOpen: 'Cerrá Rekordbox para escribir.',
  pythonFailed: 'No pude consultar Rekordbox. Revisá que el entorno de Python esté disponible.',
} as const

const ERROR_STATUS: Record<string, number> = {
  REKORDBOX_OPEN: 409,
  BLOCKED: 409,
  NOT_IN_REKORDBOX: 409,
  UNKNOWN_TRACK: 404,
  BAD_DECISION: 400,
  BAD_ACTION: 400,
  BAD_ANSWER: 400,
  BAD_QUADRATURE: 400,
  BAD_POLICY: 400,
  BAD_MS: 400,
  NO_CUES: 400,
  STILL_IN_REKORDBOX: 409,
  NO_AUDIO: 404,
  NOTHING_TO_WRITE: 400,
  NOTHING_SELECTED: 400,
  DELETE_FAILED: 500,
  NO_DB: 500,
  CONFIRM_REQUIRED: 400,
  PERSISTENCE_UNCONFIRMED: 500,
}

export const VOCAL_RESPONSES = ['si', 'no', 'no_se'] as const

/** Remembers which state hash each track's preview showed, and when. */
export class PreviewRegistry {
  private map = new Map<string, { hash: string; at: number }>()
  constructor(private ttlMs = PREVIEW_TTL_MS, private now: () => number = () => Date.now()) {}
  record(key: string, hash: string | null | undefined) {
    if (hash) this.map.set(key, { hash, at: this.now() })
  }
  /** 'fresh' | 'missing' | 'stale' (too old or a different state than the one previewed). */
  check(key: string, hash: string | undefined): 'fresh' | 'missing' | 'stale' {
    const hit = this.map.get(key)
    if (!hit || !hash) return 'missing'
    if (hit.hash !== hash || this.now() - hit.at > this.ttlMs) return 'stale'
    return 'fresh'
  }
}

const isInt = (v: unknown, lo: number, hi: number) => typeof v === 'number' && Number.isInteger(v) && v >= lo && v <= hi

/** Validates the shape of a decision payload; returns a Spanish error or null. */
export function validateDecisionBody(d: unknown): string | null {
  if (d === null || typeof d !== 'object') return 'La decisión es inválida.'
  const x = d as Record<string, unknown>
  if (x.status !== undefined && !['pending', 'approved', 'corrected'].includes(String(x.status))) return 'Estado de decisión inválido.'
  if (x.phase_offset_beats !== undefined && !isInt(x.phase_offset_beats, 0, 3)) return 'La fase del compás debe ser 0, 1, 2 o 3 pulsos.'
  if (x.global_shift !== undefined) {
    const g = x.global_shift as Record<string, unknown>
    if (g === null || typeof g !== 'object') return 'El corrimiento global es inválido.'
    for (const k of ['bars', 'beats']) if (g[k] !== undefined && !isInt(g[k], -64, 64)) return 'El corrimiento global debe ser un entero entre -64 y 64.'
  }
  if (x.cue_overrides !== undefined) {
    const o = x.cue_overrides as Record<string, unknown>
    if (o === null || typeof o !== 'object') return 'Las correcciones de cues son inválidas.'
    for (const [idx, raw] of Object.entries(o)) {
      const ov = raw as Record<string, unknown>
      if (!/^\d{1,3}$/.test(idx) || ov === null || typeof ov !== 'object') return 'Corrección de cue inválida.'
      if (ov.action === 'move') {
        if (ov.bars !== undefined && !isInt(ov.bars, -64, 64)) return 'Mover un cue requiere un número entero de compases.'
      } else if (ov.action === 'pin') {
        if (typeof ov.ms !== 'number' || !Number.isFinite(ov.ms) || ov.ms < 0) return 'Fijar un cue requiere una posición válida en milisegundos.'
      } else if (ov.action !== 'delete') return 'Acción de cue inválida (mover, quitar o fijar).'
    }
  }
  return null
}

export interface WriteBody {
  keys?: unknown
  previewHashes?: unknown
}

export interface AudioClipRequest {
  contentId: string
  quadrature: number
  pad: number
  /** Stream the whole track instead of a pad-bounded clip around the quadrature (point 2's "reproducción
   * extendida real") - `pad` is ignored server-side when this is set. */
  full: boolean
}

/** GET .../vocal-audio?contentId=&quadrature=&pad=&full= - the only place a client-given path could sneak in, so
 * it is validated here (contentId/quadrature only; the actual filesystem path is always resolved server-side, in
 * scripts/rekordbox_writers/vocal_questions.py, from a registered library context - never from this request). */
export function parseAudioClipQuery(query: URLSearchParams): { ok: true; value: AudioClipRequest } | { ok: false; message: string } {
  const contentId = query.get('contentId') ?? ''
  if (!SAFE_KEY.test(contentId)) return { ok: false, message: MESSAGES_ES.badKey }
  const quadrature = Number(query.get('quadrature'))
  if (!Number.isInteger(quadrature) || quadrature < 1 || quadrature > 999) return { ok: false, message: 'Cuadratura inválida.' }
  let pad = 3
  const padRaw = query.get('pad')
  if (padRaw !== null) {
    pad = Number(padRaw)
    if (!Number.isFinite(pad) || pad < 0 || pad > 10) return { ok: false, message: 'El contexto debe ser de 0 a 10 segundos.' }
  }
  const full = query.get('full') === '1'
  return { ok: true, value: { contentId, quadrature, pad, full } }
}

export interface CueAudioRequest {
  key: string
  centerMs: number
  pad: number
  /** Stream the whole track instead of a pad-bounded clip around centerMs (mirrors vocal-audio's `full`) -
   * "Para revisar"'s own player had no way to hear more than the small clip around the first proposed cue. */
  full: boolean
}

/** Parses a `Range: bytes=<start>-<end>` request header against a known total length - used by
 * rekordboxReviewPlugin.ts's bufferAndServeWithRange (the full-track "Escuchar completo" streams). Real HTTP Range
 * support is what actually fixed "Escuchar completo" getting stuck: investigated by driving a real browser against
 * the endpoint - Chrome's <audio> element issues a Range request while resolving metadata for anything beyond a
 * very small file, and reports MEDIA_ERR_SRC_NOT_SUPPORTED if the server can't honor it (confirmed by reproducing
 * the exact same failure with a plain Node static file server that also ignored Range, and confirming it went away
 * the moment 206 support was added - see the ScrubbablePlayer.tsx history for the full investigation notes).
 * 'none' = no Range header (serve the whole thing, 200). 'unsatisfiable' = a Range header that doesn't fit
 * totalLength (416, per RFC 7233). An open end (`bytes=500-`) is clamped to the last byte, not rejected. */
export type RangeResult = { start: number; end: number } | 'none' | 'unsatisfiable'

export function parseRangeHeader(rangeHeader: string | undefined, totalLength: number): RangeResult {
  const m = /^bytes=(\d+)-(\d*)$/.exec(rangeHeader ?? '')
  if (!m) return 'none'
  const start = Number(m[1])
  const end = m[2] ? Math.min(Number(m[2]), totalLength - 1) : totalLength - 1
  if (totalLength <= 0 || start >= totalLength || end < start) return 'unsatisfiable'
  return { start, end }
}

const MAX_CUE_MS = 6 * 60 * 60 * 1000 // 6h - generous upper bound, no track runs that long

/** GET .../cue-audio?key=&centerMs=&pad=&full= - "Para revisar"'s audio player (redesign point 0). Mirrors
 * parseAudioClipQuery: the client only ever sends the review entry's key (validated the same way as every other
 * review route) and the cue's ms position it already has from the preview it loaded - never a filesystem path.
 * The path is re-resolved server-side (rekordboxReviewPlugin.ts asks review_api.py's existing `preview` command
 * for this key fresh), exactly like vocal-audio does through vocal_questions.py. */
export function parseCueAudioQuery(query: URLSearchParams): { ok: true; value: CueAudioRequest } | { ok: false; message: string } {
  const key = query.get('key') ?? ''
  if (!SAFE_KEY.test(key)) return { ok: false, message: MESSAGES_ES.badKey }
  const centerMsRaw = query.get('centerMs')
  if (centerMsRaw === null) return { ok: false, message: 'Posición de cue inválida.' }
  const centerMs = Number(centerMsRaw)
  if (!Number.isFinite(centerMs) || centerMs < 0 || centerMs > MAX_CUE_MS) return { ok: false, message: 'Posición de cue inválida.' }
  let pad = 4
  const padRaw = query.get('pad')
  if (padRaw !== null) {
    pad = Number(padRaw)
    if (!Number.isFinite(pad) || pad < 0 || pad > 10) return { ok: false, message: 'El contexto debe ser de 0 a 10 segundos.' }
  }
  const full = query.get('full') === '1'
  return { ok: true, value: { key, centerMs, pad, full } }
}

export interface WaveformRequest {
  key: string
}

/** GET .../waveform?key= - the real waveform behind "Para revisar"'s timeline. Only a key, same validation and
 * the same "path is always re-resolved server-side, never trusted from the request" rule as cue-audio. */
export function parseWaveformQuery(query: URLSearchParams): { ok: true; value: WaveformRequest } | { ok: false; message: string } {
  const key = query.get('key') ?? ''
  if (!SAFE_KEY.test(key)) return { ok: false, message: MESSAGES_ES.badKey }
  return { ok: true, value: { key } }
}

export interface VocalAnswerBody {
  contentId?: unknown
  quadrature?: unknown
  respuesta?: unknown
}

/** POST .../vocal-answer body. */
/** "Preguntas" kind of a question: which bit it answers. Absent = 'vocal' (every pre-existing caller). */
export const QUESTION_KINDS = ['vocal', 'melody', 'rhythm'] as const
export type QuestionKind = (typeof QUESTION_KINDS)[number]

export function parseQuestionKind(raw: unknown): { ok: true; kind: QuestionKind } | { ok: false; message: string } {
  if (raw === undefined || raw === null || raw === '') return { ok: true, kind: 'vocal' }
  if (typeof raw === 'string' && (QUESTION_KINDS as readonly string[]).includes(raw)) return { ok: true, kind: raw as QuestionKind }
  return { ok: false, message: 'Tipo de pregunta inválido.' }
}

export function validateVocalAnswerBody(body: VocalAnswerBody): { ok: true; contentId: string; quadrature: number; respuesta: string } | { ok: false; message: string } {
  if (typeof body.contentId !== 'string' || !SAFE_KEY.test(body.contentId)) return { ok: false, message: MESSAGES_ES.badKey }
  if (typeof body.quadrature !== 'number' || !Number.isInteger(body.quadrature)) return { ok: false, message: 'Cuadratura inválida.' }
  if (typeof body.respuesta !== 'string' || !(VOCAL_RESPONSES as readonly string[]).includes(body.respuesta)) return { ok: false, message: 'Respuesta inválida (sí, no o no sé).' }
  return { ok: true, contentId: body.contentId, quadrature: body.quadrature, respuesta: body.respuesta }
}

const MAX_BATCH_QUADRATURES = 200

/** A non-empty list of distinct positive integer quadratures - the EXACT set the user confirmed, never grown here. */
function validateQuadratureList(value: unknown): { ok: true; quadratures: number[] } | { ok: false; message: string } {
  if (!Array.isArray(value) || value.length === 0 || value.length > MAX_BATCH_QUADRATURES) return { ok: false, message: 'Lista de cuadraturas inválida.' }
  if (!value.every((x) => typeof x === 'number' && Number.isInteger(x) && x >= 1)) return { ok: false, message: 'Cuadratura inválida.' }
  return { ok: true, quadratures: Array.from(new Set(value)) }
}

export interface VocalBatchAnswerBody {
  contentId?: unknown
  quadratures?: unknown
  respuesta?: unknown
}

/** POST .../vocal-batch-answer body. */
export function validateVocalBatchAnswerBody(body: VocalBatchAnswerBody): { ok: true; contentId: string; quadratures: number[]; respuesta: string } | { ok: false; message: string } {
  if (typeof body.contentId !== 'string' || !SAFE_KEY.test(body.contentId)) return { ok: false, message: MESSAGES_ES.badKey }
  const list = validateQuadratureList(body.quadratures)
  if (!list.ok) return list
  if (typeof body.respuesta !== 'string' || !(VOCAL_RESPONSES as readonly string[]).includes(body.respuesta)) return { ok: false, message: 'Respuesta inválida (sí, no o no sé).' }
  return { ok: true, contentId: body.contentId, quadratures: list.quadratures, respuesta: body.respuesta }
}

/** A non-empty, bounded list of safe keys - shared by the batch delete/forget routes (point 2's multi-select). */
export function validateKeyList(keys: unknown): { ok: true; keys: string[] } | { ok: false; error: string; message: string } {
  if (!Array.isArray(keys) || keys.length === 0) return { ok: false, error: 'NOTHING_SELECTED', message: 'No hay tracks seleccionados.' }
  if (keys.length > MAX_WRITE_KEYS) return { ok: false, error: 'TOO_MANY', message: MESSAGES_ES.tooMany }
  if (!keys.every((k) => typeof k === 'string' && SAFE_KEY.test(k))) return { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey }
  return { ok: true, keys: keys as string[] }
}

/** Preconditions checked in Node before anything is sent to the Python writer. */
export function checkWriteRequest(body: WriteBody, registry: PreviewRegistry): { ok: true; keys: string[]; hashes: Record<string, string> } | { ok: false; status: number; error: string; message: string } {
  const keys = body.keys
  if (!Array.isArray(keys) || keys.length === 0) return { ok: false, status: 400, error: 'NOTHING_TO_WRITE', message: MESSAGES_ES.nothingToWrite }
  if (keys.length > MAX_WRITE_KEYS) return { ok: false, status: 400, error: 'TOO_MANY', message: MESSAGES_ES.tooMany }
  if (!keys.every((k) => typeof k === 'string' && SAFE_KEY.test(k))) return { ok: false, status: 400, error: 'BAD_KEY', message: MESSAGES_ES.badKey }
  const hashes = (body.previewHashes ?? {}) as Record<string, string>
  for (const key of keys as string[]) {
    const state = registry.check(key, hashes[key])
    if (state === 'missing') return { ok: false, status: 409, error: 'PREVIEW_REQUIRED', message: `${MESSAGES_ES.needPreview} (${key})` }
    if (state === 'stale') return { ok: false, status: 409, error: 'PREVIEW_STALE', message: `${MESSAGES_ES.stalePreview} (${key})` }
  }
  return { ok: true, keys: keys as string[], hashes: Object.fromEntries((keys as string[]).map((k) => [k, hashes[k]])) }
}

function relay(result: Record<string, unknown>): ReviewResponse {
  if (result.ok === false) {
    const code = String(result.error ?? 'INTERNAL')
    return { status: ERROR_STATUS[code] ?? 500, body: { ok: false, error: code, message: String(result.message ?? MESSAGES_ES.pythonFailed) } }
  }
  return { status: 200, body: result }
}

export function createReviewHandler(deps: { runPython: RunPython; registry?: PreviewRegistry }) {
  const registry = deps.registry ?? new PreviewRegistry()
  const safe = async (command: string, payload: Record<string, unknown>): Promise<ReviewResponse> => {
    try {
      return relay(await deps.runPython(command, payload))
    } catch (err) {
      return { status: 500, body: { ok: false, error: 'PYTHON_FAILED', message: MESSAGES_ES.pythonFailed, detail: String(err) } }
    }
  }
  return {
    registry,
    async handle(method: string, pathname: string, query: URLSearchParams, body: Record<string, unknown> | null): Promise<ReviewResponse | null> {
      if (!pathname.startsWith(REVIEW_BASE + '/')) return null
      const route = pathname.slice(REVIEW_BASE.length + 1)
      if (route === 'status' && method === 'GET') {
        const trackId = query.get('trackId') ?? ''
        if (trackId && !SAFE_KEY.test(trackId)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        return safe('status', { trackId })
      }
      if (route === 'review-list' && method === 'GET') return safe('review-list', {})
      if (route === 'library-list' && method === 'GET') return safe('library-list', {})
      if (route === 'unanalyzed-tracks' && method === 'GET') return safe('unanalyzed-tracks', {})
      if (route === 'playlist-folders' && method === 'GET') return safe('playlist-folders', {})
      if (route === 'playlists' && method === 'GET') return safe('playlists', {})
      if (route === 'health' && method === 'GET') return safe('health', {})
      if (route === 'vocal-list' && method === 'GET') return safe('vocal-list', { playlist: query.get('playlist') ?? '' })
      if (route === 'vocal-policy' && method === 'GET') return safe('vocal-policy', {})
      if (route === 'question-list' && method === 'GET') {
        const kind = parseQuestionKind(query.get('kind'))
        if (!kind.ok) return { status: 400, body: { ok: false, error: 'BAD_KIND', message: kind.message } }
        return safe('question-list', { kind: kind.kind, playlist: query.get('playlist') ?? '' })
      }
      if (route === 'vocal-siblings' && method === 'GET') {
        const contentId = query.get('contentId') ?? ''
        const quadratureRaw = query.get('quadrature') ?? ''
        const quadrature = Number(quadratureRaw)
        if (!SAFE_KEY.test(contentId)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        if (!Number.isInteger(quadrature) || quadrature < 1) return { status: 400, body: { ok: false, error: 'BAD_QUADRATURE', message: 'Cuadratura inválida.' } }
        return safe('vocal-siblings', { contentId, quadrature })
      }
      if (route === 'delete-preview' && method === 'GET') {
        const key = query.get('key') ?? ''
        if (!SAFE_KEY.test(key)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        return safe('delete-preview', { key })
      }
      if (route === 'waveform-3band' && method === 'GET') {
        // Real Rekordbox 3-band waveform (PWV6/PWV7 from the track's own ANLZ .2EX, via pyrekordbox) - read-only,
        // no audio decode. `available: false` in the response means Rekordbox hasn't generated that analysis for
        // this track yet; the frontend shows that plainly and never fabricates bands to fill the gap.
        const key = query.get('key') ?? ''
        if (!SAFE_KEY.test(key)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        return safe('waveform-3band', { key })
      }
      if (method !== 'POST') return { status: 405, body: { ok: false, error: 'METHOD', message: MESSAGES_ES.unknownRoute } }
      if (body === null) return { status: 400, body: { ok: false, error: 'BAD_JSON', message: MESSAGES_ES.invalidJson } }
      // "Preguntas": the four answer routes also serve Melody/Rhythm questions via an optional `kind`. A vocal answer
      // (no kind, or 'vocal') reaches Python with exactly the payload it always had.
      const answerKind = parseQuestionKind(body.kind)
      if (!answerKind.ok && ['vocal-answer', 'vocal-undo', 'vocal-batch-answer', 'vocal-batch-undo'].includes(route)) {
        return { status: 400, body: { ok: false, error: 'BAD_KIND', message: answerKind.message } }
      }
      const withKind = (payload: Record<string, unknown>) => (answerKind.ok && answerKind.kind !== 'vocal' ? { ...payload, kind: answerKind.kind } : payload)
      if (route === 'vocal-answer') {
        const v = validateVocalAnswerBody(body)
        if (!v.ok) return { status: 400, body: { ok: false, error: 'BAD_ANSWER', message: v.message } }
        return safe('vocal-answer', withKind({ contentId: v.contentId, quadrature: v.quadrature, respuesta: v.respuesta }))
      }
      if (route === 'vocal-undo') {
        if (typeof body.contentId !== 'string' || !SAFE_KEY.test(body.contentId)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        if (typeof body.quadrature !== 'number' || !Number.isInteger(body.quadrature)) return { status: 400, body: { ok: false, error: 'BAD_QUADRATURE', message: 'Cuadratura inválida.' } }
        return safe('vocal-undo', withKind({ contentId: body.contentId, quadrature: body.quadrature }))
      }
      if (route === 'vocal-batch-answer') {
        const v = validateVocalBatchAnswerBody(body)
        if (!v.ok) return { status: 400, body: { ok: false, error: 'BAD_ANSWER', message: v.message } }
        return safe('vocal-batch-answer', withKind({ contentId: v.contentId, quadratures: v.quadratures, respuesta: v.respuesta }))
      }
      if (route === 'vocal-batch-undo') {
        if (typeof body.contentId !== 'string' || !SAFE_KEY.test(body.contentId)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        const list = validateQuadratureList(body.quadratures)
        if (!list.ok) return { status: 400, body: { ok: false, error: 'BAD_QUADRATURE', message: list.message } }
        return safe('vocal-batch-undo', withKind({ contentId: body.contentId, quadratures: list.quadratures }))
      }
      if (route === 'vocal-policy') {
        if (body.rule !== 'v1' && body.rule !== 'v2') return { status: 400, body: { ok: false, error: 'BAD_POLICY', message: 'Regla inválida.' } }
        return safe('vocal-policy', { rule: body.rule })
      }
      if (route === 'preview') {
        const keys = body.keys
        if (Array.isArray(keys)) {
          if (!keys.every((k) => typeof k === 'string' && SAFE_KEY.test(k)) || keys.length > MAX_WRITE_KEYS) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
          const res = await safe('preview', { keys })
          if (res.status === 200) for (const t of (res.body.tracks as Array<{ key: string; stateHash?: string }>) ?? []) registry.record(t.key, t.stateHash)
          return res
        }
        if (typeof body.key !== 'string' || !SAFE_KEY.test(body.key)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        if (body.decision !== undefined) {
          const err = validateDecisionBody(body.decision)
          if (err) return { status: 400, body: { ok: false, error: 'BAD_DECISION', message: err } }
        }
        // `quadratures` ("Editar cuadraturas") is only forwarded when asked for: every other preview request reaches
        // Python with exactly the payload it always had.
        const res = await safe('preview', body.quadratures === true ? { key: body.key, decision: body.decision, quadratures: true } : { key: body.key, decision: body.decision })
        if (res.status === 200) registry.record(String(res.body.key), res.body.stateHash as string | undefined)
        return res
      }
      if (route === 'library-create') {
        if (typeof body.name !== 'string') return { status: 400, body: { ok: false, error: 'BAD_NAME', message: 'Nombre inválido.' } }
        return safe('library-create', { name: body.name })
      }
      if (route === 'library-rename') {
        if (typeof body.id !== 'string' || !SAFE_KEY.test(body.id)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        if (typeof body.name !== 'string') return { status: 400, body: { ok: false, error: 'BAD_NAME', message: 'Nombre inválido.' } }
        return safe('library-rename', { id: body.id, name: body.name })
      }
      if (route === 'library-delete') {
        if (typeof body.id !== 'string' || !SAFE_KEY.test(body.id)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        return safe('library-delete', { id: body.id })
      }
      if (route === 'library-assign') {
        const keys = validateKeyList(body.keys)
        if (!keys.ok) return { status: 400, body: { ok: false, error: keys.error, message: keys.message } }
        if (body.libraryId !== null && (typeof body.libraryId !== 'string' || !SAFE_KEY.test(body.libraryId))) {
          return { status: 400, body: { ok: false, error: 'BAD_LIBRARY', message: 'Identificador de librería inválido.' } }
        }
        return safe('library-assign', { keys: keys.keys, libraryId: body.libraryId })
      }
      if (route === 'forget-track') {
        if (typeof body.key !== 'string' || !SAFE_KEY.test(body.key)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        return safe('forget-track', { key: body.key })
      }
      if (route === 'vocal-mark-beat') {
        if (typeof body.key !== 'string' || !SAFE_KEY.test(body.key)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        if (typeof body.ms !== 'number' || !Number.isFinite(body.ms) || body.ms < 0) return { status: 400, body: { ok: false, error: 'BAD_MS', message: 'Posición inválida.' } }
        return safe('vocal-mark-beat', { key: body.key, ms: body.ms })
      }
      if (route === 'decision') {
        if (body.action === 'approve_clean') return safe('decision', { action: 'approve_clean' })
        if (typeof body.key !== 'string' || !SAFE_KEY.test(body.key)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        if (body.action !== 'save' && body.action !== 'restore') return { status: 400, body: { ok: false, error: 'BAD_ACTION', message: 'Acción desconocida.' } }
        if (body.action === 'save') {
          const err = validateDecisionBody(body.decision)
          if (err) return { status: 400, body: { ok: false, error: 'BAD_DECISION', message: err } }
        }
        return safe('decision', { action: body.action, key: body.key, decision: body.decision })
      }
      if (route === 'write') {
        const check = checkWriteRequest(body as WriteBody, registry)
        if (!check.ok) return { status: check.status, body: { ok: false, error: check.error, message: check.message } }
        return safe('write', { keys: check.keys, previewHashes: check.hashes })
      }
      if (route === 'delete-preview-batch') {
        const keys = validateKeyList(body.keys)
        if (!keys.ok) return { status: 400, body: { ok: false, error: keys.error, message: keys.message } }
        return safe('delete-preview-batch', { keys: keys.keys })
      }
      if (route === 'delete-batch') {
        const keys = validateKeyList(body.keys)
        if (!keys.ok) return { status: 400, body: { ok: false, error: keys.error, message: keys.message } }
        // Same rule as single delete: the explicit confirmation flag is REQUIRED here too, never just Python-side.
        if (body.confirm !== true) return { status: 400, body: { ok: false, error: 'CONFIRM_REQUIRED', message: 'Falta la confirmación explícita: no se borró nada.' } }
        return safe('delete-batch', { keys: keys.keys, confirm: true })
      }
      if (route === 'forget-batch') {
        const keys = validateKeyList(body.keys)
        if (!keys.ok) return { status: 400, body: { ok: false, error: keys.error, message: keys.message } }
        return safe('forget-batch', { keys: keys.keys })
      }
      if (route === 'delete') {
        if (typeof body.key !== 'string' || !SAFE_KEY.test(body.key)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        // The explicit confirmation flag is REQUIRED here too (not just validated Python-side) - a malformed or
        // missing flag never even reaches the delete script.
        if (body.confirm !== true) return { status: 400, body: { ok: false, error: 'CONFIRM_REQUIRED', message: 'Falta la confirmación explícita: no se borró nada.' } }
        return safe('delete', { key: body.key, confirm: true })
      }
      return { status: 404, body: { ok: false, error: 'UNKNOWN_ROUTE', message: MESSAGES_ES.unknownRoute } }
    },
  }
}
