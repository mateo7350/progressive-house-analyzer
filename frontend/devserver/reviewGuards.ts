import { parseDraft, type SectionDrafts } from './sectionDrafts'
import { T } from '../src/texts'
// Pure logic for the Rekordbox review endpoints (no fs, no child processes, no vite):
// input validation, the "preview must be recent and match the current state"
// rule, error -> plain-Spanish messages, and the request router. The Vite
// plugin (rekordboxReviewPlugin.ts) only wires `runPython` and HTTP to this.
//
// Every real decision (flags, snap, eligibility, backup, transaction, readback)
// lives in scripts/rekordbox_writers/review_api.py; these guards are the
// first line of defence so a bad request never reaches the write path.

export const REVIEW_BASE = '/api/rekordbox-review'
const SAFE_KEY = /^[A-Za-z0-9_.-]{1,80}$/
const PREVIEW_TTL_MS = 10 * 60 * 1000
const SHOWN_TTL_MS = 24 * 60 * 60 * 1000
const MAX_WRITE_KEYS = 300

export interface ReviewResponse {
  status: number
  body: Record<string, unknown>
}

export type RunPython = (command: string, payload: Record<string, unknown>) => Promise<Record<string, unknown>>

export const MESSAGES_ES = {
  invalidJson: T.server.reviewGuards.laSolicitudNoEsValida,
  unknownRoute: T.server.reviewGuards.rutaDesconocida,
  badKey: T.server.reviewGuards.identificadorDeTemaInvalido,
  needPreview: T.server.reviewGuards.abriLaVistaPreviaDe,
  stalePreview: T.server.reviewGuards.laVistaPreviaQuedoVieja,
  nothingToWrite: T.server.reviewGuards.noHayTracksParaEscribir,
  tooMany: T.server.reviewGuards.demasiadosTracksEnUnSolo,
  rekordboxOpen: T.server.reviewGuards.cerraRekordboxParaEscribir,
  pythonFailed: T.server.reviewGuards.noPudeConsultarRekordboxRevisa,
} as const

const ERROR_STATUS: Record<string, number> = {
  REKORDBOX_OPEN: 409,
  BUSY: 409,
  NO_COPY: 409,
  COPY_DAMAGED: 409,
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
  NOTHING_TO_UNDO: 409,
  PLAN_CHANGED: 409,
  PERSISTENCE_UNCONFIRMED: 500,
}


/** Remembers which state hash each track's preview showed, and when. */
export class PreviewRegistry {
  private map = new Map<string, { hash: string; at: number; ttlMs: number }>()
  constructor(private ttlMs = PREVIEW_TTL_MS, private now: () => number = () => Date.now()) {}
  record(key: string, hash: string | null | undefined, ttlMs = this.ttlMs) {
    if (hash) this.map.set(key, { hash, at: this.now(), ttlMs })
  }
  /** 'fresh' | 'missing' | 'stale' (too old or a different state than the one previewed). */
  check(key: string, hash: string | undefined): 'fresh' | 'missing' | 'stale' {
    const hit = this.map.get(key)
    if (!hit || !hash) return 'missing'
    if (hit.hash !== hash || this.now() - hit.at > hit.ttlMs) return 'stale'
    return 'fresh'
  }
}

const isInt = (v: unknown, lo: number, hi: number) => typeof v === 'number' && Number.isInteger(v) && v >= lo && v <= hi

/** Validates the shape of a decision payload; returns a Spanish error or null. */
export function validateDecisionBody(d: unknown): string | null {
  if (d === null || typeof d !== 'object') return T.server.reviewGuards.laDecisionEsInvalida
  const x = d as Record<string, unknown>
  if (x.status !== undefined && !['pending', 'approved', 'corrected'].includes(String(x.status))) return T.server.reviewGuards.estadoDeDecisionInvalido
  if (x.phase_offset_beats !== undefined && !isInt(x.phase_offset_beats, 0, 3)) return T.server.reviewGuards.laFaseDelCompasDebe
  if (x.global_shift !== undefined) {
    const g = x.global_shift as Record<string, unknown>
    if (g === null || typeof g !== 'object') return T.server.reviewGuards.elCorrimientoGlobalEsInvalido
    for (const k of ['bars', 'beats']) if (g[k] !== undefined && !isInt(g[k], -64, 64)) return T.server.reviewGuards.elCorrimientoGlobalDebeSer
  }
  if (x.cue_overrides !== undefined) {
    const o = x.cue_overrides as Record<string, unknown>
    if (o === null || typeof o !== 'object') return T.server.reviewGuards.lasCorreccionesDeCuesSon
    for (const [idx, raw] of Object.entries(o)) {
      const ov = raw as Record<string, unknown>
      if (!/^\d{1,3}$/.test(idx) || ov === null || typeof ov !== 'object') return T.server.reviewGuards.correccionDeCueInvalida
      if (ov.action === 'move') {
        if (ov.bars !== undefined && !isInt(ov.bars, -64, 64)) return T.server.reviewGuards.moverUnCueRequiereUn
      } else if (ov.action === 'pin') {
        if (typeof ov.ms !== 'number' || !Number.isFinite(ov.ms) || ov.ms < 0) return T.server.reviewGuards.fijarUnCueRequiereUna
      } else if (ov.action !== 'delete') return T.server.reviewGuards.accionDeCueInvalidaMover
    }
  }
  return null
}

export interface WriteBody {
  keys?: unknown
  previewHashes?: unknown
  /** the write happens only with true (cmd_write refuses anything else). */
  confirm?: unknown
  literalConfirmation?: unknown
  confirmedRekordboxBackup?: unknown
}

export interface CueAudioRequest {
  key: string
  centerMs: number
  pad: number
  /** Stream the whole track instead of a pad-bounded clip around centerMs -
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

/** GET .../cue-audio?key=&centerMs=&pad=&full= - "Para revisar"'s audio player (redesign point 0). The client only ever sends the review entry's key (validated the same way as every other
 * review route) and the cue's ms position it already has from the preview it loaded - never a filesystem path.
 * The path is re-resolved server-side (rekordboxReviewPlugin.ts asks review_api.py's existing `preview` command
 * for this key fresh). */
export function parseCueAudioQuery(query: URLSearchParams): { ok: true; value: CueAudioRequest } | { ok: false; message: string } {
  const key = query.get('key') ?? ''
  if (!SAFE_KEY.test(key)) return { ok: false, message: MESSAGES_ES.badKey }
  const centerMsRaw = query.get('centerMs')
  if (centerMsRaw === null) return { ok: false, message: T.server.reviewGuards.posicionDeCueInvalida }
  const centerMs = Number(centerMsRaw)
  if (!Number.isFinite(centerMs) || centerMs < 0 || centerMs > MAX_CUE_MS) return { ok: false, message: T.server.reviewGuards.posicionDeCueInvalida }
  let pad = 4
  const padRaw = query.get('pad')
  if (padRaw !== null) {
    pad = Number(padRaw)
    if (!Number.isFinite(pad) || pad < 0 || pad > 10) return { ok: false, message: T.server.reviewGuards.elContextoDebeSerDe }
  }
  const full = query.get('full') === '1'
  return { ok: true, value: { key, centerMs, pad, full } }
}

/** A non-empty, bounded list of safe keys - shared by the batch delete/forget routes (point 2's multi-select). */
const MAX_PLAYLIST_TRACKS = 2000

function validateKeyList(keys: unknown): { ok: true; keys: string[] } | { ok: false; error: string; message: string } {
  if (!Array.isArray(keys) || keys.length === 0) return { ok: false, error: 'NOTHING_SELECTED', message: T.server.reviewGuards.noHayTemasSeleccionados }
  if (keys.length > MAX_WRITE_KEYS) return { ok: false, error: 'TOO_MANY', message: MESSAGES_ES.tooMany }
  if (!keys.every((k) => typeof k === 'string' && SAFE_KEY.test(k))) return { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey }
  return { ok: true, keys: keys as string[] }
}

const SECCION_TIPOS = ['intro_buildup', 'buildup_main', 'main_builddown', 'builddown_outro'] as const
const SECCION_ANSWERS = ['marcado', 'no_existe'] as const
const isFiniteNumber = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)
const isNonNegInt = (v: unknown): v is number => typeof v === 'number' && Number.isInteger(v) && v >= 0

/** POST .../decision: ONE writer for every human decision (review_api.cmd_decision), selected by `kind`. Each kind's
 * fields are validated here before Python runs, and only those fields are forwarded (never the raw body). */
function validateDecisionRequest(body: Record<string, unknown>): { ok: true; payload: Record<string, unknown> } | { ok: false; error: string; message: string } {
  const bad = (error: string, message: string) => ({ ok: false as const, error, message })
  const kind = body.kind
  const contentId = body.contentId
  const needContentId = () => (typeof contentId === 'string' && SAFE_KEY.test(contentId) ? null : bad('BAD_KEY', MESSAGES_ES.badKey))
  if (kind === 'cue_delete') {
    // "Quitar": the cue's POSITION in seconds, never its number in a list
    if (typeof body.key !== 'string' || !SAFE_KEY.test(body.key)) return bad('BAD_KEY', MESSAGES_ES.badKey)
    if (!isFiniteNumber(body.seconds) || body.seconds < 0) return bad('BAD_REQUEST', T.server.reviewGuards.faltaSecondsPosicionDelCue)
    return { ok: true, payload: { kind, key: body.key, seconds: body.seconds, recompute: true } }
  }
  if (kind === 'cue_undelete') {
    const e = needContentId()
    if (e) return e
    if (typeof body.decisionId !== 'string' || !SAFE_KEY.test(body.decisionId)) return bad('BAD_REQUEST', T.server.reviewGuards.faltaDecisionid)
    return { ok: true, payload: { kind, contentId, decisionId: body.decisionId, recompute: true } }
  }
  if (kind === 'compas') {
    const e = needContentId()
    if (e) return e
    // `recompute: true` is added HERE, never taken from the client: answering recalculates the track right away
    if (body.answer === 'no_se_puede') return { ok: true, payload: { kind, contentId, answer: 'no_se_puede', recompute: true } }
    if (!isNonNegInt(body.barResidue)) return bad('BAD_REQUEST', T.server.reviewGuards.faltaBarresidueEntero)
    return { ok: true, payload: { kind, contentId, barResidue: body.barResidue, recompute: true } }
  }
  if (kind === 'frase') {
    const e = needContentId()
    if (e) return e
    if (body.answer === 'no_se_puede') return { ok: true, payload: { kind, contentId, answer: 'no_se_puede', recompute: true } }
    if (!isNonNegInt(body.phraseResidue)) return bad('BAD_REQUEST', T.server.reviewGuards.faltaPhraseresidueEntero)
    return { ok: true, payload: { kind, contentId, phraseResidue: body.phraseResidue, recompute: true } }
  }
  if (kind === 'voz') {
    const e = needContentId()
    if (e) return e
    if (!isFiniteNumber(body.startSeconds) || !isFiniteNumber(body.endSeconds) || body.startSeconds < 0 || body.endSeconds <= body.startSeconds) return bad('BAD_REQUEST', T.server.reviewGuards.tramoDeVozInvalido)
    if (body.answer !== 'si' && body.answer !== 'no' && body.answer !== 'no_se_puede') return bad('BAD_REQUEST', T.server.reviewGuards.answerDebeSerSiNo)
    return { ok: true, payload: { kind, contentId, startSeconds: body.startSeconds, endSeconds: body.endSeconds, answer: body.answer, recompute: true } }
  }
  if (kind === 'deshacer') {
    // undo the person's last answer on this track (the server revokes it, recalculates, says what it was)
    const e = needContentId()
    if (e) return e
    const ids = body.decisionIds
    if (ids === undefined) return { ok: true, payload: { kind, contentId, recompute: true } }
    if (!Array.isArray(ids) || ids.length === 0 || ids.length > 64 || !ids.every((i) => typeof i === 'string' && SAFE_KEY.test(i))) return bad('BAD_REQUEST', T.server.reviewGuards.faltaDecisionid)
    return { ok: true, payload: { kind, contentId, decisionIds: ids, recompute: true } }
  }
  if (kind === 'tomar_hotcue') {
    // "Tomar mi cambio como la nueva marca": a section hot cue moved in Rekordbox becomes the mark; recalculated right away
    const e = needContentId()
    if (e) return e
    return { ok: true, payload: { kind, contentId, recompute: true } }
  }
  if (kind === 'voz_grupo') {
    // adjacent voice stretches answered together: one request, one recalculation
    const e = needContentId()
    if (e) return e
    const spans = body.spans
    if (!Array.isArray(spans) || spans.length === 0 || spans.length > 64) return bad('BAD_REQUEST', T.server.reviewGuards.faltanLosTramosDeVoz)
    const clean: { startSeconds: number; endSeconds: number }[] = []
    for (const sp of spans as Record<string, unknown>[]) {
      if (!sp || !isFiniteNumber(sp.startSeconds) || !isFiniteNumber(sp.endSeconds) || sp.startSeconds < 0 || sp.endSeconds <= sp.startSeconds) return bad('BAD_REQUEST', T.server.reviewGuards.tramoDeVozInvalido)
      clean.push({ startSeconds: sp.startSeconds, endSeconds: sp.endSeconds })
    }
    if (body.answer !== 'si' && body.answer !== 'no' && body.answer !== 'no_se_puede') return bad('BAD_REQUEST', T.server.reviewGuards.answerDebeSerSiNo)
    return { ok: true, payload: { kind, contentId, spans: clean, answer: body.answer, recompute: true } }
  }
  if (kind === 'grilla') {
    // "Dejarla así": the cues go on the grid as it is (the other way out is fix-grid)
    const e = needContentId()
    if (e) return e
    if (body.answer !== 'dejar_asi') return bad('BAD_REQUEST', T.server.reviewGuards.tipoDeDecisionDesconocido)
    return { ok: true, payload: { kind, contentId, answer: 'dejar_asi', recompute: true } }
  }
  if (kind === 'secciones') {
    // the 4 transitions of one track saved TOGETHER: one request, one recalculation
    const e = needContentId()
    if (e) return e
    const items = body.items
    if (!Array.isArray(items) || items.length !== SECCION_TIPOS.length) return bad('BAD_REQUEST', T.server.reviewGuards.hayQueMandarLas4)
    const clean: { tipo: string; answer: string; seconds?: number }[] = []
    for (const it of items as Record<string, unknown>[]) {
      if (!it || !(SECCION_TIPOS as readonly unknown[]).includes(it.tipo)) return bad('BAD_REQUEST', T.server.reviewGuards.tipoDeSeccionInvalido)
      if (!(SECCION_ANSWERS as readonly unknown[]).includes(it.answer)) return bad('BAD_REQUEST', T.server.reviewGuards.answerDebeSerMarcadoO)
      if (it.answer === 'marcado' && !isFiniteNumber(it.seconds)) return bad('BAD_REQUEST', T.server.reviewGuards.unaTransicionMarcadaNecesitaSecond)
      clean.push({ tipo: it.tipo as string, answer: it.answer as string, ...(it.answer === 'marcado' ? { seconds: it.seconds as number } : {}) })
    }
    if (new Set(clean.map((c) => c.tipo)).size !== clean.length) return bad('BAD_REQUEST', T.server.reviewGuards.unaTransicionEstaRepetida)
    return { ok: true, payload: { kind, contentId, items: clean, recompute: true } }
  }
  if (kind === 'seccion') {
    const e = needContentId()
    if (e) return e
    if (!(SECCION_TIPOS as readonly unknown[]).includes(body.tipo)) return bad('BAD_REQUEST', T.server.reviewGuards.tipoDeSeccionInvalido)
    if (!(SECCION_ANSWERS as readonly unknown[]).includes(body.answer)) return bad('BAD_REQUEST', T.server.reviewGuards.answerDebeSerMarcadoO)
    if (body.seconds !== undefined && body.seconds !== null && !isFiniteNumber(body.seconds)) return bad('BAD_REQUEST', T.server.reviewGuards.secondsInvalido)
    // one mark moved from a frase question: the track is recalculated in the same call
    return { ok: true, payload: { kind, contentId, tipo: body.tipo, answer: body.answer, recompute: true, ...(body.seconds === undefined || body.seconds === null ? {} : { seconds: body.seconds }), ...(body.fromQuestion === true ? { fromQuestion: true } : {}) } }
  }
  return bad('BAD_KIND', T.server.reviewGuards.tipoDeDecisionDesconocido)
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
  return { ok: true, keys: keys as string[], hashes: Object.fromEntries((keys as string[]).map((k) => [k, hashes[k] ?? ''])) }
}

function relay(result: Record<string, unknown>): ReviewResponse {
  if (result.ok === false) {
    const code = String(result.error ?? 'INTERNAL')
    // a failed write says whether Rekordbox was CHECKED to be as before
    const checked = typeof result.unchanged === 'boolean' ? { unchanged: result.unchanged } : {}
    return { status: ERROR_STATUS[code] ?? 500, body: { ok: false, error: code, message: String(result.message ?? MESSAGES_ES.pythonFailed), ...checked } }
  }
  return { status: 200, body: result }
}

export function createReviewHandler(deps: { runPython: RunPython; registry?: PreviewRegistry; progress?: () => object; drafts?: SectionDrafts }) {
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
      if (route === 'review-list' && method === 'GET') return safe('review-list', {})
      if (route === 'unanalyzed-tracks' && method === 'GET') return safe('unanalyzed-tracks', {})
      if (route === 'playlists' && method === 'GET') return safe('playlists', {})
      if (route === 'playlist-view' && method === 'GET') return safe('playlist-view', {})
      if (route === 'health' && method === 'GET') return safe('health', {})
      // «Encastrar fragmentos»: where each track's four section marks are (read-only)
      if (route === 'loop-playlists-state' && method === 'GET') return safe('loop-playlists-state', {})
      if (route === 'start-over-state' && method === 'GET') return safe('start-over-state', {})
      if (route === 'last-write' && method === 'GET') return safe('last-write', {})
      if (route === 'rekordbox-open' && method === 'GET') return safe('rekordbox-open', {})
      // the steps of the write that is running (no Python: it is busy writing)
      if (route === 'write-progress' && method === 'GET') return { status: 200, body: { ok: true, run: 0, phase: null, verified: [], ...deps.progress?.() } }
      if (route === 'question-list' && method === 'GET') {
        // 2026-11-13 (contrato único, real bug found running the app for real after today's backend
        // rewrite): this used to default an ABSENT kind to 'vocal' via parseQuestionKind() - correct for
        // the OLD H/V/R "Preguntas" contract (every pre-existing caller omitted kind to mean "vocal"), but
        // "Dudas" nuevo (compás/frase/voz/conflictos de cues) omits kind to mean "sin filtro, mezclado" -
        // defaulting it to 'vocal' here made every real page load get RETIRED_KIND from the Python side,
        // which rejects 'vocal' outright. No kind -> no key forwarded at all (Python's own req.get("kind")
        // then reads None, exactly what open_dudas_questions(kind=None) expects); a kind IS forwarded
        // verbatim when the caller sends one, old or new - the Python side is the one source of truth for
        // which kinds are valid/retired (review_questions_v1.QUESTION_KINDS / _RETIRED_QUESTION_KINDS),
        // never duplicated here.
        const rawKind = query.get('kind')
        const payload: Record<string, unknown> = { playlist: query.get('playlist') ?? '' }
        if (rawKind) payload.kind = rawKind
        return safe('question-list', payload)
      }
      // the section marks not saved yet (sectionDrafts.ts): no Python, kept the moment each mark is made
      if (route === 'section-draft' && deps.drafts) {
        const contentId = method === 'GET' ? (query.get('contentId') ?? '') : String(body?.contentId ?? '')
        if (!SAFE_KEY.test(contentId)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        if (method === 'GET') return { status: 200, body: { ok: true, draft: deps.drafts.read(contentId) } }
        const draft = body?.draft === null ? null : parseDraft(body?.draft)
        if (method !== 'POST' || (draft === null && body?.draft !== null)) return { status: 400, body: { ok: false, error: 'BAD_REQUEST', message: MESSAGES_ES.invalidJson } }
        deps.drafts.write(contentId, draft)
        return { status: 200, body: { ok: true, draft } }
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
      if (route === 'preview') {
        if (typeof body.key !== 'string' || !SAFE_KEY.test(body.key)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        if (body.decision !== undefined) {
          const err = validateDecisionBody(body.decision)
          if (err) return { status: 400, body: { ok: false, error: 'BAD_DECISION', message: err } }
        }
        // `quadratures` ("Editar cuadraturas") is only forwarded when asked for: every other preview request reaches
        // Python with exactly the payload it always had.
        const res = await safe('preview', { key: body.key, decision: body.decision })
        if (res.status === 200) registry.record(String(res.body.key), res.body.stateHash as string | undefined)
        return res
      }
      if (route === 'fix-grid') {
        // "Corregí la grilla" (compás): re-reads the track's real grid from Rekordbox's analysis file and recomputes
        // the plan - it never writes Rekordbox. Not a worker command (it spawns the recompute subprocess).
        if (typeof body.contentId !== 'string' || !SAFE_KEY.test(body.contentId)) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
        return safe('fix-grid', { contentId: body.contentId })
      }
      if (route === 'decision') {
        const d = validateDecisionRequest(body)
        if (!d.ok) return { status: 400, body: { ok: false, error: d.error, message: d.message } }
        // an automated browser (a test driving the screen) is told apart so its answers never reach the real store
        const res = await safe('decision', body.automated === true ? { ...d.payload, automated: true } : d.payload)
        // saved sections are the truth from now on: their draft goes
        if (res.status === 200 && d.payload.kind === 'secciones') deps.drafts?.write(String(d.payload.contentId), null)
        return res
      }
      if (route === 'write-screen') {
        const keys = validateKeyList(body.keys)
        if (!keys.ok) return { status: 400, body: { ok: false, error: keys.error, message: keys.message } }
        const res = await safe('write-screen', { keys: keys.keys })
        // the writer compares the shown cues themselves (under its lock): these do not expire with the preview's time
        if (res.status === 200) for (const t of (res.body.tracks as Array<{ key: string; stateHash?: string }> | undefined) ?? []) registry.record(t.key, t.stateHash, SHOWN_TTL_MS)
        return res
      }
      if (route === 'write') {
        const check = checkWriteRequest(body as WriteBody, registry)
        if (!check.ok) return { status: check.status, body: { ok: false, error: check.error, message: check.message } }
        // previewHashes -> planFingerprints: Python re-computes each plan's stateHash and refuses on a mismatch
        const payload: Record<string, unknown> = { keys: check.keys, planFingerprints: check.hashes }
        if (body.confirm === true) payload.confirm = true
        const shown = body.shownCues
        if (shown !== undefined) {
          if (shown === null || typeof shown !== 'object' || !Object.entries(shown as Record<string, unknown>).every(([k, v]) => SAFE_KEY.test(k) && typeof v === 'string' && SAFE_KEY.test(v))) return { status: 400, body: { ok: false, error: 'BAD_KEY', message: MESSAGES_ES.badKey } }
          payload.shownCues = shown
        }
        if (typeof body.literalConfirmation === 'string') payload.literalConfirmation = body.literalConfirmation
        if (body.confirmedRekordboxBackup === true) payload.confirmedRekordboxBackup = true
        return safe('write', payload)
      }
      if (route === 'undo-write') {
        // Writes master.db: the explicit flag is REQUIRED here too, plus which write the person was shown
        if (body.confirm !== true || typeof body.writtenAt !== 'string') return { status: 400, body: { ok: false, error: 'CONFIRM_REQUIRED', message: T.server.reviewGuards.faltaLaConfirmacionExplicitaNo2 } }
        return safe('undo-write', { confirm: true, writtenAt: body.writtenAt })
      }
      if (route === 'delete-preview-batch') {
        const keys = validateKeyList(body.keys)
        if (!keys.ok) return { status: 400, body: { ok: false, error: keys.error, message: keys.message } }
        return safe('delete-preview-batch', { keys: keys.keys })
      }
      if (route === 'delete-batch') {
        const keys = validateKeyList(body.keys)
        if (!keys.ok) return { status: 400, body: { ok: false, error: keys.error, message: keys.message } }
        // The explicit confirmation flag is REQUIRED here too, never just Python-side.
        if (body.confirm !== true) return { status: 400, body: { ok: false, error: 'CONFIRM_REQUIRED', message: T.server.reviewGuards.faltaLaConfirmacionExplicitaNo } }
        return safe('delete-batch', { keys: keys.keys, confirm: true })
      }
      if (route === 'playlist-edit') {
        // Writes master.db: the explicit flag is REQUIRED here too. Only the four fields below are forwarded, never the raw body.
        const ids = (v: unknown): v is string[] => Array.isArray(v) && v.length <= MAX_PLAYLIST_TRACKS && v.every((x) => typeof x === 'string' && SAFE_KEY.test(x))
        if (typeof body.playlistId !== 'string' || !SAFE_KEY.test(body.playlistId) || !ids(body.order) || !ids(body.expectedBefore)) {
          return { status: 400, body: { ok: false, error: 'BAD_REQUEST', message: T.server.reviewGuards.pedidoDePlaylistInvalido } }
        }
        if (body.confirm !== true) return { status: 400, body: { ok: false, error: 'CONFIRM_REQUIRED', message: T.server.reviewGuards.faltaLaConfirmacionExplicitaNoSeCambioPlaylist } }
        return safe('playlist-edit', { playlistId: body.playlistId, order: body.order, expectedBefore: body.expectedBefore, confirm: true })
      }
      if (route === 'playlist-add') {
        // Writes master.db: the explicit flag is REQUIRED here too. Only the four fields below are forwarded, never the raw body.
        const ids = (v: unknown): v is string[] => Array.isArray(v) && v.length <= MAX_PLAYLIST_TRACKS && v.every((x) => typeof x === 'string' && SAFE_KEY.test(x))
        if (typeof body.playlistId !== 'string' || !SAFE_KEY.test(body.playlistId) || !ids(body.add) || body.add.length === 0 || !ids(body.expectedBefore)) {
          return { status: 400, body: { ok: false, error: 'BAD_REQUEST', message: T.server.reviewGuards.pedidoParaAgregarTracksInvalido } }
        }
        if (body.confirm !== true) return { status: 400, body: { ok: false, error: 'CONFIRM_REQUIRED', message: T.server.reviewGuards.faltaLaConfirmacionExplicitaNoSeAgregoTrack } }
        return safe('playlist-add', { playlistId: body.playlistId, add: body.add, expectedBefore: body.expectedBefore, confirm: true })
      }
      if (route === 'playlist-create') {
        // Writes master.db: the explicit flag is REQUIRED here too. Only the four fields below are forwarded, never the raw body.
        const ids = (v: unknown): v is string[] => Array.isArray(v) && v.length <= MAX_PLAYLIST_TRACKS && v.every((x) => typeof x === 'string' && SAFE_KEY.test(x))
        const parentOk = body.parentId === null || body.parentId === undefined || (typeof body.parentId === 'string' && SAFE_KEY.test(body.parentId))
        if (typeof body.name !== 'string' || body.name.length > 200 || !parentOk || !ids(body.order)) {
          return { status: 400, body: { ok: false, error: 'BAD_REQUEST', message: T.server.reviewGuards.pedidoParaCrearPlaylistInvalido } }
        }
        if (body.confirm !== true) return { status: 400, body: { ok: false, error: 'CONFIRM_REQUIRED', message: T.server.reviewGuards.faltaLaConfirmacionExplicitaNoSeCreoPlaylist } }
        return safe('playlist-create', { name: body.name, parentId: body.parentId ?? null, order: body.order, confirm: true })
      }
      if (route === 'playlist-folders') {
        // Writes master.db: the explicit flag is REQUIRED here too. Only the fields of one of the four changes are
        // forwarded, never the raw body.
        const id = (v: unknown): v is string => typeof v === 'string' && SAFE_KEY.test(v)
        const name = typeof body.name === 'string' && body.name.length <= 200 ? body.name : null
        const inside = Array.isArray(body.expected) && body.expected.length <= MAX_PLAYLIST_TRACKS && body.expected.every(id) ? body.expected : null
        const change = body.op === 'create_folder' ? (name !== null ? { name } : null)
          : body.op === 'rename' ? (id(body.id) && name !== null ? { id: body.id, name } : null)
          : body.op === 'move' ? (id(body.id) && (body.parentId === null || id(body.parentId)) ? { id: body.id, parentId: body.parentId } : null)
          : body.op === 'delete_folder' || body.op === 'delete_playlist' ? (id(body.id) && inside ? { id: body.id, expected: inside } : null)
          : null
        if (!change) return { status: 400, body: { ok: false, error: 'BAD_REQUEST', message: T.server.reviewGuards.pedidoDeCarpetasInvalido } }
        if (body.confirm !== true) return { status: 400, body: { ok: false, error: 'CONFIRM_REQUIRED', message: T.server.reviewGuards.faltaLaConfirmacionExplicitaNoSeCambioCarpeta } }
        return safe('playlist-folders', { op: body.op, ...change, confirm: true })
      }
      if (route === 'loop-playlists-decide') {
        // Changes PHA's own store of pins / exclusions (never Rekordbox). Only the three fields below are forwarded.
        const loopOk = typeof body.loop === 'number' ? Number.isInteger(body.loop) && body.loop >= 0 && body.loop <= 5 : body.loop === 'sin_armonia'
        if (!loopOk || typeof body.contentId !== 'string' || !SAFE_KEY.test(body.contentId) || !['pin', 'exclude', 'clear'].includes(String(body.action))) {
          return { status: 400, body: { ok: false, error: 'BAD_REQUEST', message: T.server.reviewGuards.pedidoDePlaylistsDeLoopsInvalido } }
        }
        return safe('loop-playlists-decide', { loop: body.loop, contentId: body.contentId, action: body.action })
      }
      if (route === 'loop-playlists-write') {
        // Writes master.db: the explicit flag is REQUIRED here too (a dry run, which writes nothing, does not need it).
        // `expected` is the list of tracks per playlist the person saw: Python refuses when they are different now.
        const ids = (v: unknown): v is string[] => Array.isArray(v) && v.length <= MAX_PLAYLIST_TRACKS && v.every((x) => typeof x === 'string' && SAFE_KEY.test(x))
        const exp = body.expected as Record<string, unknown> | null | undefined
        const expectedOk = typeof exp === 'object' && exp !== null && !Array.isArray(exp) && Object.keys(exp).length <= 7
          && Object.entries(exp).every(([k, v]) => /^([0-5]|sin_armonia)$/.test(k) && ids(v))
        const bad = { status: 400, body: { ok: false, error: 'BAD_REQUEST', message: T.server.reviewGuards.pedidoDePlaylistsDeLoopsInvalido } }
        // `frozen`: ready tracks left unmarked, which stay in the playlists as they are; `listed`: the rows on screen
        const frozen = body.frozen ?? []
        const listed = body.listed
        if (!ids(frozen) || (listed !== undefined && !ids(listed))) return bad
        const extra = { ...(frozen.length ? { frozen } : {}), ...(listed === undefined ? {} : { listed }) }
        if (body.dryRun === true) return safe('loop-playlists-write', { ...(expectedOk ? { expected: exp } : {}), ...extra, dryRun: true })
        if (!expectedOk) return bad
        if (body.confirm !== true) return { status: 400, body: { ok: false, error: 'CONFIRM_REQUIRED', message: T.server.reviewGuards.faltaLaConfirmacionExplicitaNoSeEscribieronLoops } }
        return safe('loop-playlists-write', { expected: exp, ...extra, confirm: true })
      }
      if (route === 'start-over') {
        // Empties PHA's own data (never Rekordbox). Only the typed word is forwarded; Python compares it.
        if (typeof body.confirm !== 'string' || body.confirm.length > 20) return { status: 400, body: { ok: false, error: 'CONFIRM_REQUIRED', message: T.server.reviewGuards.faltaLaConfirmacionNoSeVacio } }
        return safe('start-over', { confirm: body.confirm })
      }
      if (route === 'start-over-back') {
        if (body.confirm !== true) return { status: 400, body: { ok: false, error: 'CONFIRM_REQUIRED', message: T.server.reviewGuards.faltaLaConfirmacionNoSeVacio } }
        return safe('start-over-back', { confirm: true })
      }
      if (route === 'forget-batch') {
        const keys = validateKeyList(body.keys)
        if (!keys.ok) return { status: 400, body: { ok: false, error: keys.error, message: keys.message } }
        // still in Rekordbox: only hidden from PHA when the screen says so explicitly
        return safe('forget-batch', { keys: keys.keys, ...(body.confirmStillInRekordbox === true ? { confirmStillInRekordbox: true } : {}) })
      }
      return { status: 404, body: { ok: false, error: 'UNKNOWN_ROUTE', message: MESSAGES_ES.unknownRoute } }
    },
  }
}
