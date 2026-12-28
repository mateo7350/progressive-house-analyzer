// The state Preparar and Biblioteca share (one instance, created in AppShell, never unmounted): the track list, the previews,
// the writes, the questions with their answers, and the recalculation of out-of-date plans.
import { useCallback, useEffect, useRef, useState, useMemo } from 'react'
import { listGate } from './listGate'
import type { RecalcStatus } from '../api/reviewSchemas'
import { reviewApi, type ApiResult, type WriteResponse } from './reviewApi'
import type { DudaQuestion, PlaylistGroup, ReviewEntry, ReviewPreview, SectionTipo } from './reviewLogic'
import { T } from '../texts'

export interface ReviewState {
  entries: ReviewEntry[]
  groups: PlaylistGroup[]
  playlistsAvailable: boolean
  rekordboxOpen: boolean
  loading: boolean
  /** true once the list has arrived at least once */
  loaded: boolean
  error: string | null
  notice: string | null
  /** The track open in Preparar (Biblioteca's «Abrir en Preparar» sets it too). */
  selectedKey: string | null
  select: (key: string | null) => void
  refresh: () => Promise<void>
  previews: Record<string, ReviewPreview>
  /** key -> the server error of the last loadPreview(key) that failed; cleared when it loads. */
  previewErrors: Record<string, string>
  loadPreview: (key: string) => Promise<ReviewPreview | null>
  /** "Quitar" / "Volver a poner": saved and recalculated at once; ``cueBusy`` while that runs (nothing is written meanwhile). */
  deleteCue: (key: string, seconds: number) => Promise<boolean>
  undeleteCue: (key: string, contentId: string, decisionId: string) => Promise<boolean>
  cueBusy: boolean
  /** True only when something was written. */
  writeKeys: (keys: string[], shown?: ShownWrite) => Promise<WriteOutcome>
  writing: boolean
  /** «Sacar track»: drops the tracks from the local list at once (they are already gone, verified) - no refresh(). */
  removeEntries: (keys: string[]) => void
  /** Call when something starts being saved, and what it returns when the server has answered: a list read meanwhile is
   *  thrown away. */
  holdList: Hold
  /** contentId -> what is being saved for it, until the list shows the result. */
  work: Record<string, Work>
}

/** `unchanged`: Rekordbox is known to hold what it held before. */
/** What the write screen is showing, per key: the plan's stateHash and the cues themselves. */
interface ShownWrite { hashes: Record<string, string>; cues: Record<string, string> }

type WriteOutcome = { ok: true; response: WriteResponse } | { ok: false; message: string; unchanged: boolean }

export interface Work {
  what: 'secciones' | 'respuesta' | 'deshacer' | 'cambio'
  /** true once the server has it: what is left is reading the list again */
  saved: boolean
}
export type Hold = (contentId: string | null, what: Work['what']) => (ok: boolean) => void

/** Runs a save while the list is held. */
export async function holding<R extends { ok: boolean }>(done: ((ok: boolean) => void) | undefined, call: () => Promise<R>): Promise<R> {
  let ok = false
  try {
    const res = await call()
    ok = res.ok
    return res
  } finally {
    done?.(ok)
  }
}

export function useReviewState(openAtStart: string | null = null): ReviewState {
  const [entries, setEntries] = useState<ReviewEntry[]>([])
  const [groups, setGroups] = useState<PlaylistGroup[]>([])
  const [playlistsAvailable, setPlaylistsAvailable] = useState(true)
  const [rekordboxOpen, setRekordboxOpen] = useState(false)
  // starts true: the fetch only starts after the first paint, and a false here reads as "confirmed empty"
  const [loading, setLoading] = useState(true)
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [selectedKey, setSelectedKey] = useState<string | null>(openAtStart)
  const [previews, setPreviews] = useState<Record<string, ReviewPreview>>({})
  const [previewErrors, setPreviewErrors] = useState<Record<string, string>>({})
  const [writing, setWriting] = useState(false)
  const [gate] = useState(listGate)
  const [work, setWork] = useState<Record<string, Work>>({})
  const holdList = useCallback<Hold>((contentId, what) => {
    const done = gate.saving()
    if (contentId) setWork((w) => ({ ...w, [contentId]: { what, saved: false } }))
    return (ok) => {
      done()
      if (contentId) setWork((w) => (ok ? { ...w, [contentId]: { what, saved: true } } : Object.fromEntries(Object.entries(w).filter(([id]) => id !== contentId))))
    }
  }, [gate])
  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    const latest = gate.latest()
    const usable = gate.asking()
    const res = await reviewApi.list()
    if (!latest()) return // a newer read is on its way (two can overlap: after a write, then an undo)
    if (!usable()) { setLoading(false); return }
    if (res.ok) {
      setEntries(res.data.tracks)
      setGroups(res.data.groups)
      setPlaylistsAvailable(res.data.playlistsAvailable)
      setRekordboxOpen(res.data.rekordboxOpen)
      setLoaded(true)
      gate.shown()
      setWork((w) => Object.fromEntries(Object.entries(w).filter(([, x]) => !x.saved))) // this list already has them
    } else setError(res.message)
    setLoading(false)
  }, [gate])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const loadPreview = useCallback(async (key: string) => {
    const res = await reviewApi.preview(key)
    if (!res.ok) {
      setPreviewErrors((p) => ({ ...p, [key]: res.message }))
      return null
    }
    setPreviews((p) => ({ ...p, [key]: res.data }))
    setPreviewErrors((p) => { if (!(key in p)) return p; const n = { ...p }; delete n[key]; return n })
    setRekordboxOpen(res.data.rekordboxOpen)
    return res.data
  }, [])

  const [cueBusy, setCueBusy] = useState(false)
  const cueBusyRef = useRef(false)
  const cueEdit = useCallback(async (key: string, send: () => ReturnType<typeof reviewApi.deleteCue>) => {
    if (cueBusyRef.current) return false
    cueBusyRef.current = true
    setCueBusy(true)
    try {
      const res = await holding(holdList(null, 'cambio'), send) // the panel says it itself
      setNotice(res.ok ? res.data.message : res.message)
      await refresh()
      await loadPreview(key)
      return res.ok
    } finally {
      cueBusyRef.current = false
      setCueBusy(false)
    }
  }, [refresh, loadPreview, holdList])
  const deleteCue = useCallback((key: string, seconds: number) => cueEdit(key, () => reviewApi.deleteCue(key, seconds)), [cueEdit])
  const undeleteCue = useCallback((key: string, contentId: string, decisionId: string) => cueEdit(key, () => reviewApi.undeleteCue(contentId, decisionId)), [cueEdit])

  const writeKeys = useCallback(async (keys: string[], shown?: ShownWrite): Promise<WriteOutcome> => {
    // nothing was sent to the writer yet: Rekordbox is as it was
    const no = (message: string): WriteOutcome => ({ ok: false, message, unchanged: true })
    // Last line of defence, whatever button called this: never write while a cue change is still being saved.
    if (cueBusyRef.current) return no(T.prepare.reviewSection.esperaSeEstaGuardandoUn)
    setWriting(true)
    const written = (response: WriteResponse): WriteOutcome => {
      void refresh().then(() => Promise.all(keys.map((k) => loadPreview(k))))
      return { ok: true, response }
    }
    // not told = not checked (the server stopped answering): never claimed
    const failed = (res: { message: string; unchanged?: boolean }): WriteOutcome => ({ ok: false, message: res.message, unchanged: res.unchanged === true })
    try {
      if (shown) {
        // one request: the writer checks what was shown, and everything it used to be asked before, on its own read
        const res = await reviewApi.write(keys, shown.hashes, shown.cues)
        return res.ok ? written(res.data) : failed(res)
      }
      let hashes: Record<string, string> = {}
      const onlyKey = keys.length === 1 ? keys[0] : undefined
      const onlyHash = onlyKey !== undefined ? previews[onlyKey]?.stateHash : undefined
      if (onlyKey !== undefined && onlyHash) hashes[onlyKey] = onlyHash
      else {
        const batch = await reviewApi.previewBatch(keys)
        if (!batch.ok) return no(batch.message)
        const bad = batch.data.tracks.find((t) => !t.eligible || !t.stateHash)
        if (bad) return no(T.prepare.reviewSection.noSeEscribioNada2(bad.name, bad.eligibilityReason || T.prepare.reviewSection.noSePuedeEscribir))
        hashes = Object.fromEntries(batch.data.tracks.map((t) => [t.key, t.stateHash as string]))
      }
      // Phase 1: the plan summary (nothing written). Refuses if a plan changed since the preview the user saw.
      const plan = await reviewApi.writePlan(keys, hashes)
      if (!plan.ok) return no(plan.message)
      if (plan.data.firstRealWriteEver) return no(T.prepare.reviewSection.noSeEscribioNadaEn)
      if (plan.data.wouldWriteCount === 0) {
        const why = plan.data.summary.flatMap((r) => r.reasons).filter(Boolean).join('; ')
        return no(why ? T.prepare.reviewSection.noSeEscribioNada(why) : T.prepare.reviewSection.noSeEscribioNadaNingun)
      }
      // Phase 2: the real write (harm_write_v1.real_run), with the same fingerprints.
      const res = await reviewApi.write(keys, hashes)
      return res.ok ? written(res.data) : failed(res)
    } finally {
      setWriting(false)
    }
  }, [previews, refresh, loadPreview])

  // «Sacar track»: the tracks are already gone (verified) by the time this runs - just drop them from the local list,
  // like every other mutation here, instead of a full refresh() (spawns Python, re-reads everything).
  const removeEntries = useCallback((keys: string[]) => {
    if (keys.length === 0) return
    const gone = new Set(keys)
    setEntries((es) => es.filter((e) => !gone.has(e.key)))
    setSelectedKey((k) => (k !== null && gone.has(k) ? null : k))
  }, [])

  return { entries, groups, playlistsAvailable, rekordboxOpen, loading, loaded, error, notice, selectedKey, select: setSelectedKey, refresh, previews, previewErrors, loadPreview, deleteCue, undeleteCue, cueBusy, writeKeys, writing, removeEntries, holdList, work }
}

// ------------------------------------------------------------------ questions
export interface DudasState {
  questions: DudaQuestion[]
  loading: boolean
  /** true once the questions have arrived at least once */
  loaded: boolean
  error: string | null
  /** an answer that the server rejected: shown next to the question, never in place of it */
  answerError: string | null
  answering: string | null
  refresh: () => Promise<void>
  answerCompas: (q: DudaQuestion, c: { bar_residue: number }) => Promise<void>
  answerFrase: (q: DudaQuestion, c: { phrase_residue: number }) => Promise<void>
  /** "Moverlo N compases": the odd section mark goes where the others agree. */
  moveMark: (q: DudaQuestion, tipo: SectionTipo, seconds: number) => Promise<void>
  answerVoz: (q: DudaQuestion, answer: 'si' | 'no') => Promise<void>
  /** Adjacent voice stretches answered the same way: recorded one by one, the track recalculated ONCE. */
  answerVozGroup: (qs: DudaQuestion[], answer: 'si' | 'no' | 'no_se_puede') => Promise<void>
  /** "Que decida PHA": closes the question with the conservative default (compás / frase / voz). */
  answerUnknown: (q: DudaQuestion) => Promise<void>
  /** "Dejarla así": the cues go on the grid as it is. */
  leaveGrid: (q: DudaQuestion) => Promise<void>
  /** "Ya la corregí": re-reads the real grid + recomputes the plan; the result line lands in `notices`. */
  fixGrid: (q: DudaQuestion) => Promise<void>
  /** What a person can do with each kind of question - declared by the backend. */
  optionsByKind: Record<string, string[]>
  /** Last result line per track (contentId). */
  notices: Record<string, string>
  /** Tracks answered in this session, most recent last: what «Deshacer» (Ctrl+Z) will undo next. */
  undoStack: string[]
  /** Undoes the last answer: the server revokes it, recalculates, the question comes back. Resolves with the track it affected. */
  undoLast: () => Promise<string | null>
}

type Answer = Promise<ApiResult<{ message?: string | undefined; decisionId?: string | undefined; decisionIds?: string[] | undefined }>>

/** One thing the person did that «Deshacer» can take back. `kept`: it only confirmed what was already applied. */
interface Given { contentId: string; ids: string[]; kept: boolean; failed?: boolean }

/** `onChanged`: called after an answer / grid fix recalculated a track, so the list refreshes by itself. `holdList`: the
 *  list's, held while the server is saving. */
export function useDudasState(onChanged?: () => void, holdList?: Hold): DudasState {
  const [questions, setQuestions] = useState<DudaQuestion[]>([])
  const [loading, setLoading] = useState(true)
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [answerError, setAnswerError] = useState<string | null>(null)
  const [answering, setAnswering] = useState<string | null>(null)
  const [optionsByKind, setOptionsByKind] = useState<Record<string, string[]>>({})
  const [notices, setNotices] = useState<Record<string, string>>({})
  const [given, setGiven] = useState<Given[]>([])
  const undoStack = useMemo(() => given.map((g) => g.contentId), [given])
  // one save at a time: the next one can be given while the last is still on its way
  const tail = useRef<Promise<unknown>>(Promise.resolve())
  const inTurn = <T,>(save: () => Promise<T>): Promise<T> => {
    const next = tail.current.then(save)
    tail.current = next.catch(() => undefined)
    return next
  }
  const busy = useRef(false) // a second key press while one answer is being saved does nothing
  const [reads] = useState(listGate) // a list read before a later answer was saved never brings its question back

  const read = useCallback(async (silent: boolean) => {
    if (!silent) setLoading(true)
    setError(null)
    const current = reads.latest()
    const usable = reads.asking()
    const res = await reviewApi.dudasList()
    if (!current() || !usable()) return // whoever is saving reads again
    if (res.ok) { setQuestions(res.data.questions); setOptionsByKind(res.data.optionsByKind); setLoaded(true); reads.shown() }
    else setError(res.message)
    setLoading(false)
  }, [])
  const refresh = useCallback(() => read(true), [read])
  useEffect(() => { void read(false) }, [read])

  // An answer is recorded AND the track is recalculated in the same call (the server does both) - except one that only
  // confirms what is already applied (`answer` is among the question's `keeps`): nothing to wait for, saved behind.
  const settle = async (q: DudaQuestion | DudaQuestion[], call: () => Answer, answer?: string) => {
    if (busy.current) return
    const closed = Array.isArray(q) ? q : [q]
    const first = closed[0]!
    const drop = () => setQuestions((qs) => qs.filter((x) => !closed.some((c) => c.id === x.id)))
    const item: Given = { contentId: first.contentId, ids: [], kept: answer !== undefined && closed.every((c) => c.keeps?.includes(answer)) }
    const saved = (data: { decisionId?: string | undefined; decisionIds?: string[] | undefined; message?: string | undefined }) => {
      item.ids = data.decisionIds ?? (data.decisionId ? [data.decisionId] : [])
      setNotices((n) => ({ ...n, [first.contentId]: data.message ?? T.prepare.reviewSection.guardado }))
    }
    if (item.kept) {
      setAnswerError(null)
      setGiven((s) => [...s, item])
      drop()
      const done = reads.saving()
      const res = await inTurn(call)
      done()
      if (res.ok) saved(res.data)
      else {
        item.failed = true
        setGiven((s) => s.filter((x) => x !== item))
        setAnswerError(res.message)
      }
      await read(true) // a save that failed brings its question back
      onChanged?.()
      return
    }
    busy.current = true
    setAnswering(first.id)
    setAnswerError(null)
    const release = () => { setAnswering(null); busy.current = false }
    const res = await holding(holdList?.(first.contentId, 'respuesta'), () => inTurn(call))
    if (res.ok) {
      saved(res.data)
      setGiven((s) => [...s, item])
      drop()
      // a voice answer leaves the others as they are: the next one can be answered at once, while the list is read
      // again behind. A compás or a phrase can change what is asked next, so there the list is waited for.
      if (first.kind === 'voz') release()
      await read(true)
      onChanged?.()
    } else {
      setAnswerError(res.message)
      onChanged?.() // whatever was thrown away while it was being saved is read again
    }
    if (first.kind !== 'voz' || !res.ok) release()
  }

  const span = (q: DudaQuestion) => ({ startSeconds: q.seconds ?? 0, endSeconds: q.endSeconds ?? (q.seconds ?? 0) + 16 })
  const answerCompas = (q: DudaQuestion, c: { bar_residue: number }) => settle(q, () => reviewApi.answerCompas(q.contentId, c.bar_residue))
  const answerFrase = (q: DudaQuestion, c: { phrase_residue: number }) =>
    settle(q, () => reviewApi.answerFrase(q.contentId, c.phrase_residue), `candidate-${(q.candidates ?? []).findIndex((x) => x.phrase_residue === c.phrase_residue)}`)
  const moveMark = (q: DudaQuestion, tipo: SectionTipo, seconds: number) => settle(q, () => reviewApi.moveSectionMark(q.contentId, tipo, seconds))
  const answerVoz = (q: DudaQuestion, answer: 'si' | 'no') => settle(q, () => reviewApi.answerVoz(q.contentId, span(q).startSeconds, span(q).endSeconds, answer), answer)
  const answerVozGroup = (qs: DudaQuestion[], answer: 'si' | 'no' | 'no_se_puede') => settle(qs, () => reviewApi.answerVozGroup(qs[0]!.contentId, qs.map(span), answer), answer)
  const answerUnknown = async (q: DudaQuestion) => {
    if (q.kind === 'compas') return settle(q, () => reviewApi.answerCompasUnknown(q.contentId))
    if (q.kind === 'frase') return settle(q, () => reviewApi.answerFraseUnknown(q.contentId), 'no_se_puede')
    if (q.kind === 'voz') return settle(q, () => reviewApi.answerVoz(q.contentId, span(q).startSeconds, span(q).endSeconds, 'no_se_puede'), 'no_se_puede')
  }
  const leaveGrid = (q: DudaQuestion) => settle(q, () => reviewApi.leaveGrid(q.contentId))

  const fixGrid = async (q: DudaQuestion): Promise<void> => {
    if (busy.current) return
    busy.current = true
    setAnswering(q.id)
    const res = await holding(holdList?.(q.contentId, 'respuesta'), () => reviewApi.fixGrid(q.contentId))
    setNotices((n) => ({ ...n, [q.contentId]: res.ok ? `${res.data.gridOffsetMessage ? res.data.gridOffsetMessage + ' ' : ''}${res.data.message} ${res.data.warning}` : T.prepare.reviewSection.noSePudoCorregirLa(res.message) }))
    if (res.ok) {
      await read(true) // the question closes by itself when the recomputed plan is no longer blocked
    }
    onChanged?.()
    setAnswering(null)
    busy.current = false
  }

  const undoLast = async (): Promise<string | null> => {
    const item = given[given.length - 1]
    if (!item || busy.current) return null
    const { contentId } = item
    busy.current = true
    setAnswering(T.prepare.reviewSection.undo(contentId))
    // asked in turn: an answer still on its way has said which it was by then
    const undo = () => inTurn(async () => (item.failed ? null : reviewApi.undoAnswer(contentId, item.ids)))
    const res = await (item.kept ? undo() : holding(holdList?.(contentId, 'deshacer'), async () => (await undo())!))
    setGiven((s) => s.filter((x) => x !== item))
    if (!res) { setAnswering(null); busy.current = false; return null }
    if (res.ok) {
      setNotices((n) => ({ ...n, [contentId]: res.data.message ?? T.prepare.reviewSection.deshecho }))
      await read(true) // the undone question is asked again
      onChanged?.()
    } else {
      setAnswerError(res.message)
      onChanged?.()
    }
    setAnswering(null)
    busy.current = false
    return res.ok ? contentId : null
  }

  return { questions, loading, loaded, error, answerError, answering, refresh, answerCompas, answerFrase, moveMark, answerVoz, answerVozGroup, answerUnknown, leaveGrid, fixGrid, optionsByKind, notices, undoStack, undoLast }
}

// ------------------------------------------------------------------ out-of-date plans
export interface RecalcState {
  /** Puts this track first in line. ``again``: something the plan reads has just changed. Nothing is written to Rekordbox. */
  request: (contentId: string, again?: boolean) => Promise<void>
  running: string[]
  queued: string[]
  stages: RecalcStatus['stages']
  batch: RecalcStatus['batch']
  /** contentId -> why it did not get a plan */
  failed: Record<string, string>
}

const POLL_WAITING_MS = 2000
const POLL_BACKGROUND_MS = 15000

/** `waiting`: the open track is waiting for its plan. `preparing`: how many tracks of the list are being prepared. */
export function useRecalc(waiting: boolean, preparing: number, onFinished: () => void): RecalcState {
  const [failed, setFailed] = useState<Record<string, string>>({})
  const [queue, setQueue] = useState<Omit<RecalcStatus, 'finished' | 'failed'>>({ running: [], queued: [], stages: {}, batch: null })
  const seen = useRef<number | null>(null)
  const done = useRef(onFinished)
  done.current = onFinished
  const take = useCallback((s: RecalcStatus) => {
    if (seen.current !== null && s.finished !== seen.current) done.current()
    seen.current = s.finished
    setFailed(s.failed)
    setQueue({ running: s.running, queued: s.queued, stages: s.stages, batch: s.batch })
  }, [])
  const request = useCallback(async (contentId: string, again = false) => {
    const res = await reviewApi.recalculate(contentId, again)
    if (res.ok) take(res.data)
    else setFailed((f) => ({ ...f, [contentId]: res.message }))
  }, [take])
  // the count of finished runs as of when the screen opened: what finishes after this is news
  useEffect(() => { void reviewApi.recalcStatus().then((r) => { if (r.ok) take(r.data) }) }, [take])
  const every = waiting ? POLL_WAITING_MS : preparing > 0 || queue.batch ? POLL_BACKGROUND_MS : null
  useEffect(() => {
    if (every === null) return
    const id = setInterval(() => { void reviewApi.recalcStatus().then((r) => { if (r.ok) take(r.data) }) }, every)
    return () => clearInterval(id)
  }, [every, take])
  return { request, failed, ...queue }
}
