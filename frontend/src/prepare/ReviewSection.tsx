// "Para revisar" - the section of Prepare where the user approves or corrects
// the Memory Cues the app is not sure about, and (only after that) writes them
// to Rekordbox. All decisions and writes go through /api/rekordbox-review/*;
// this file only renders state and forwards the user's intent. Approvals are
// persisted server-side (data/review_decisions), never only in React state.
import { forwardRef, useCallback, useContext, useEffect, useImperativeHandle, useMemo, useRef, useState, type PointerEvent, type ReactNode } from 'react'
import { AlertTriangle, Check, ChevronDown, ChevronRight, LoaderCircle, RefreshCw } from 'lucide-react'
import { colors, REKORDBOX_COLOR_HEX, buttonPrimary, buttonDisabled, buttonSmall } from '../app/theme'
import WriteMarkPill from './WriteMarkPill'
import { useAvailableListHeight } from '../app/useAvailableListHeight'
import { SkeletonRows } from '../app/LoadingSkeleton'
import { reviewApi, type ThreeBandWaveformResponse, type WriteResponse } from './reviewApi'
import { ALL_GROUP, filterByGroup, groupLabel, loadPersistedPlaylistFilter, resolveInitialGroup, savePersistedPlaylistFilter } from './playlistLogic'
import ScrubbablePlayer, { type ScrubbablePlayerHandle } from './ScrubbablePlayer'
import { AudioExclusivityContext } from './audioExclusivity'
import CDJWaveform from '../dj-ui/CDJWaveform'
import CDJOverview from '../dj-ui/CDJOverview'
import DeleteTrackDialog from './DeleteTrackDialog'
import BatchDeleteDialog from './BatchDeleteDialog'
import { silentWaveformSource, toRealTrackWaveform } from './reviewWaveformAdapter'
import QuadratureEditor from './QuadratureEditor'
import {
  moveLabel, pulsesLabel, quadratureAtMs, quadratureSpans,
  type EditSpan, type GridShift, type PreviewQuadrature, type QuadratureInfo,
} from './editModeLogic'
import {
  NO_CHANGE_MESSAGE, REVIEW_CLIP_PAD_SECONDS, REVIEW_SECTION_ANCHOR_ID, audibleMarker, barPulseLabel, batchWritable, canApproveEntry, cdjDetailDragMs, cdjDetailMsAtX, changeSummary, changeText, chipLabel, chipsFor, hasCueDoubts,
  cueClipDuration, cueClipStartSeconds, cueClipUrl, cueComparison, cueMarkersWithTrimDimming, cueOverrideLabel, cueSectionSpans, decisionLabel, defaultDraft, draftFromEntry, initialDraftFor, staleDecisionSummary,
  draftToPayload, filterEntries, firstCueMs, formatMs, gridMarkers, hasCorrections, isDirty, jumpByPulses, categoryOf, questionIndex, staleApprovalNote, overviewMsAtFrac, withPendingApprovals, phraseLabel, reasonLabel, resetCue, triggerMarker,
  shiftText, oldCuesStayWarning, replacedCuesWarning, saveBlockReason, vocalChangeDiff, type PreviewCue, type VocalChangeKind, toggleDeleteCue, toggleKeySelection, toThreeBandWaveform, writeState,
  type DecisionData, type DudaQuestion, DUDA_KIND_LABEL, type PendingSave, type PlaylistGroup, type ReviewEntry, type ReviewFilter, type ReviewPreview, type ThreeBandWaveform, type WaveformMarker, type WaveformPeaks,
  ALL_LIBRARIES, UNASSIGNED_LIBRARY, filterByLibrary, libraryCounts, unassignedCount,
  flagQuestionKind, flagWindows, openKinds,
  type Severity,
} from './reviewLogic'
import type { LibraryState } from '../library/libraryState'

// ------------------------------------------------------------------ shared state
export interface ReviewState {
  entries: ReviewEntry[]
  groups: PlaylistGroup[]
  playlistsAvailable: boolean
  rekordboxOpen: boolean
  /** docs/PENDIENTES.md: tracks whose analysis could not be read (shown with frozen/old cues) - 0 once backfilled/fixed. */
  unreadableContextsCount: number
  /** 2026-10-05: tracks whose own chained Melody / other-bands auto-analysis stage failed - 0 once re-analyzed. */
  melodyPendingCount: number
  rhythmBandsPendingCount: number
  loading: boolean
  error: string | null
  notice: string | null
  selectedKey: string | null
  select: (key: string | null) => void
  refresh: () => Promise<void>
  previews: Record<string, ReviewPreview>
  /** key -> the exact server error the last loadPreview(key) call failed with (e.g. a stale decision referencing
   * a cue that no longer exists) - 2026-10-09: `notice` alone said this at the top of the whole page, easy to
   * miss while looking at one track's own audio player, which otherwise just sits on "Todavía no hay un cue
   * propuesto" forever with no visible reason (found via Keep On Coming - a `cue_overrides` entry pointing at
   * a cue index that a later vocal-answer recompute had already dropped). Cleared the moment that key's preview
   * loads successfully. */
  previewErrors: Record<string, string>
  loadPreview: (key: string, draft?: DecisionData) => Promise<ReviewPreview | null>
  /** "Editar cuadraturas" on/off for one track: while on, every preview of that track also brings its quadratures. */
  setQuadratureMode: (key: string, on: boolean) => void
  save: (key: string, draft: DecisionData, note?: string) => Promise<boolean>
  /** "Sí, está bien" / "Guardar corrección y aprobar": saves in the background (the screen is never blocked);
   * progress and failures live in ``saves``, a success briefly in ``justSaved``. */
  approve: (key: string, name: string, draft: DecisionData, note?: string) => Promise<boolean>
  saves: Record<string, PendingSave>
  /** Closes a failed-save notice on purpose; the track is reloaded so it shows what the server really has. */
  dismissSave: (key: string) => void
  /** key -> name of approvals confirmed by the server in the last few seconds (brief "✓ Guardado"). */
  justSaved: Record<string, string>
  restore: (key: string) => Promise<boolean>
  writeKeys: (keys: string[]) => Promise<void>
  writing: boolean
  lastWrite: (WriteResponse & { keys: string[] }) | null
  /** key -> state hash of the preview for which the user confirmed "save anyway, nothing moves". */
  noChangeOk: Record<string, string>
  confirmNoChange: (key: string, hash: string | null) => void
  /** "Eliminar track": drops it from the local list immediately (it's already gone, verified) - no refresh(). */
  removeEntry: (key: string) => void
  /** Batch delete/forget (point 2): same as removeEntry, for a whole set of keys in one state update. */
  removeEntries: (keys: string[]) => void
}

export function useReviewState(): ReviewState {
  const [entries, setEntries] = useState<ReviewEntry[]>([])
  const [groups, setGroups] = useState<PlaylistGroup[]>([])
  const [playlistsAvailable, setPlaylistsAvailable] = useState(true)
  const [rekordboxOpen, setRekordboxOpen] = useState(false)
  const [unreadableContextsCount, setUnreadableContextsCount] = useState(0)
  const [melodyPendingCount, setMelodyPendingCount] = useState(0)
  const [rhythmBandsPendingCount, setRhythmBandsPendingCount] = useState(0)
  // 2026-10-07: starts true (never false) - the real fetch only starts inside the mount effect below, which runs
  // AFTER the first paint. Starting at false left exactly one render (entries=[], loading=false) where Library and
  // Prepare's own "nothing matches" branch (entries.length === 0 && !loading) rendered as a false "confirmed
  // empty" message before any real data had even been asked for - not real data, but read as if it were.
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [selectedKey, setSelectedKey] = useState<string | null>(null)
  const [previews, setPreviews] = useState<Record<string, ReviewPreview>>({})
  const [previewErrors, setPreviewErrors] = useState<Record<string, string>>({})
  const [writing, setWriting] = useState(false)
  const [lastWrite, setLastWrite] = useState<ReviewState['lastWrite']>(null)
  const [noChangeOk, setNoChangeOk] = useState<Record<string, string>>({})
  const confirmNoChange = useCallback((key: string, hash: string | null) => {
    setNoChangeOk((prev) => {
      const next = { ...prev }
      if (hash) next[key] = hash
      else delete next[key]
      return next
    })
  }, [])

  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    const res = await reviewApi.list()
    if (res.ok) {
      setEntries(res.data.tracks)
      setGroups(res.data.groups)
      setPlaylistsAvailable(res.data.playlistsAvailable)
      setRekordboxOpen(res.data.rekordboxOpen)
      setUnreadableContextsCount(res.data.unreadableContextsCount)
      setMelodyPendingCount(res.data.melodyPendingCount)
      setRhythmBandsPendingCount(res.data.rhythmBandsPendingCount)
    } else setError(res.message)
    setLoading(false)
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const quadratureKeys = useRef(new Set<string>())
  const setQuadratureMode = useCallback((key: string, on: boolean) => {
    if (on) quadratureKeys.current.add(key)
    else quadratureKeys.current.delete(key)
  }, [])

  const loadPreview = useCallback(async (key: string, draft?: DecisionData) => {
    const res = await reviewApi.preview(key, draft ? draftToPayload(draft) : undefined, quadratureKeys.current.has(key))
    if (!res.ok) {
      setNotice(res.message)
      setPreviewErrors((p) => ({ ...p, [key]: res.message }))
      return null
    }
    setPreviews((p) => ({ ...p, [key]: res.data }))
    setPreviewErrors((p) => { if (!(key in p)) return p; const n = { ...p }; delete n[key]; return n })
    setRekordboxOpen(res.data.rekordboxOpen)
    return res.data
  }, [])

  const save = useCallback(async (key: string, draft: DecisionData, note?: string) => {
    const res = await reviewApi.saveDecision(key, draftToPayload(draft))
    setNotice(res.ok ? (note ? `Decisión guardada: ${note}.` : 'Decisión guardada.') : res.message)
    if (res.ok) {
      await refresh()
      await loadPreview(key, draft)
    }
    return res.ok
  }, [refresh, loadPreview])

  const [saves, setSaves] = useState<Record<string, PendingSave>>({})
  const savesRef = useRef(saves)
  savesRef.current = saves
  const [justSaved, setJustSaved] = useState<Record<string, string>>({})
  const approve = useCallback(async (key: string, name: string, draft: DecisionData, note?: string) => {
    const optimisticStatus = hasCorrections(draft) ? 'corrected' as const : 'approved' as const
    setSaves((s) => ({ ...s, [key]: { name, status: 'saving', optimisticStatus, draft } }))
    setJustSaved((j) => { const n = { ...j }; delete n[key]; return n })
    const res = await reviewApi.saveDecision(key, draftToPayload(draft))
    if (!res.ok) {
      setSaves((s) => ({ ...s, [key]: { name, status: 'failed', optimisticStatus, message: res.message, draft } }))
      return false
    }
    setSaves((s) => { const n = { ...s }; delete n[key]; return n })
    setJustSaved((j) => ({ ...j, [key]: name }))
    setTimeout(() => setJustSaved((j) => { const n = { ...j }; delete n[key]; return n }), 4000)
    setNotice(note ? `Decisión guardada (${name}): ${note}.` : `Decisión guardada (${name}).`)
    await refresh()
    await loadPreview(key, draft)
    return true
  }, [refresh, loadPreview])

  const dismissSave = useCallback((key: string) => {
    setSaves((s) => { const n = { ...s }; delete n[key]; return n })
    void refresh()
  }, [refresh])

  const restore = useCallback(async (key: string) => {
    const res = await reviewApi.restore(key)
    setNotice(res.ok ? 'Volviste a la propuesta original.' : res.message)
    if (res.ok) {
      await refresh()
      await loadPreview(key)
    }
    return res.ok
  }, [refresh, loadPreview])

  const writeKeys = useCallback(async (keys: string[]) => {
    // Last line of defence, whatever button called this: never write while an approval is saving or failed to save.
    const blocked = saveBlockReason(savesRef.current)
    if (blocked) return setNotice(blocked)
    setWriting(true)
    setNotice(null)
    try {
      let hashes: Record<string, string> = {}
      const onlyKey = keys.length === 1 ? keys[0] : undefined
      const onlyHash = onlyKey !== undefined ? previews[onlyKey]?.stateHash : undefined
      if (onlyKey !== undefined && onlyHash) hashes[onlyKey] = onlyHash
      else {
        const batch = await reviewApi.previewBatch(keys)
        if (!batch.ok) return setNotice(batch.message)
        const bad = batch.data.tracks.find((t) => !t.eligible || !t.stateHash)
        if (bad) return setNotice(`No se escribió nada: ${bad.name}: ${bad.eligibilityReason || 'no se puede escribir'}`)
        hashes = Object.fromEntries(batch.data.tracks.map((t) => [t.key, t.stateHash as string]))
      }
      // Phase 1: the plan summary (nothing written). Refuses if a plan changed since the preview the user saw.
      const plan = await reviewApi.writePlan(keys, hashes)
      if (!plan.ok) return setNotice(plan.message)
      if (plan.data.firstRealWriteEver) return setNotice('Esta sería la primera escritura real: confirmala primero desde la terminal (confirm-write-reviewed) y volvé a intentar.')
      if (plan.data.wouldWriteCount === 0) {
        const why = plan.data.summary.flatMap((r) => r.reasons).filter(Boolean).join('; ')
        return setNotice(why ? `No se escribió nada: ${why}` : 'No se escribió nada: ningún track tiene cambios para escribir (ya está al día).')
      }
      // Phase 2: the real write (harm_write_v1.real_run), with the same fingerprints.
      const res = await reviewApi.write(keys, hashes)
      if (!res.ok) return setNotice(res.message)
      setLastWrite({ ...res.data, keys })
      setNotice(res.data.message)
      await refresh()
      await Promise.all(keys.map((k) => loadPreview(k)))
    } finally {
      setWriting(false)
    }
  }, [previews, refresh, loadPreview])

  // "Eliminar track": the track is already gone (verified) by the time this runs - just drop it from the local
  // list, like every other mutation here, instead of a full refresh() (spawns Python, re-reads everything).
  const removeEntry = useCallback((key: string) => {
    setEntries((es) => es.filter((e) => e.key !== key))
    setSelectedKey((k) => (k === key ? null : k))
  }, [])

  // Batch delete/forget (point 2): same idea as removeEntry, for however many keys a batch actually succeeded on.
  const removeEntries = useCallback((keys: string[]) => {
    if (keys.length === 0) return
    const gone = new Set(keys)
    setEntries((es) => es.filter((e) => !gone.has(e.key)))
    setSelectedKey((k) => (k !== null && gone.has(k) ? null : k))
  }, [])

  return { entries, groups, playlistsAvailable, rekordboxOpen, unreadableContextsCount, melodyPendingCount, rhythmBandsPendingCount, loading, error, notice, selectedKey, select: setSelectedKey, refresh, previews, previewErrors, loadPreview, setQuadratureMode, save, approve, saves, dismissSave, justSaved, restore, writeKeys, writing, lastWrite, noChangeOk, confirmNoChange, removeEntry, removeEntries }
}

// ------------------------------------------------------------------ "Dudas" (2026-11-13, contrato único)
// ONE instance, created once at AppShell.tsx (same lifetime rule as `review`/`vocal` above - PrepareView
// fully unmounts/remounts, this does not). Fetches compás/frase/voz/conflictos de cues from the ONE new
// endpoint (reviewApi.dudasList() -> review_questions_v1.open_dudas_questions(), schema-validated
// server-side before it is ever sent) - never melody/rhythm, which the backend now rejects outright.
export interface DudasState {
  questions: DudaQuestion[]
  loading: boolean
  error: string | null
  answering: string | null
  refresh: () => Promise<void>
  answerCompas: (q: DudaQuestion, c: { bar_residue: number }) => Promise<void>
  answerFrase: (q: DudaQuestion, c: { phrase_residue: number }) => Promise<void>
  answerVoz: (q: DudaQuestion, answer: 'si' | 'no') => Promise<void>
  /** "No se puede saber": closes the question with the conservative default (compás / frase / voz). */
  answerUnknown: (q: DudaQuestion) => Promise<void>
  /** "Corregí la grilla": re-reads the real grid + recomputes the plan; the result line lands in `notices`. */
  fixGrid: (q: DudaQuestion) => Promise<void>
  /** What a person can do with each kind of question - declared by the backend, the screen draws its buttons from it. */
  optionsByKind: Record<string, string[]>
  /** Last result line per track (contentId): shown outside the question card, because answering closes the card. */
  notices: Record<string, string>
}

/** `onChanged`: called after an answer / grid fix recalculated a track, so the Review list refreshes by itself. */
export function useDudasState(onChanged?: () => void): DudasState {
  const [questions, setQuestions] = useState<DudaQuestion[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [answering, setAnswering] = useState<string | null>(null)
  const [optionsByKind, setOptionsByKind] = useState<Record<string, string[]>>({})
  const [notices, setNotices] = useState<Record<string, string>>({})

  const refresh = useCallback(async (silent = false) => {
    if (!silent) setLoading(true)
    setError(null)
    const res = await reviewApi.dudasList()
    if (res.ok) { setQuestions(res.data.questions); setOptionsByKind(res.data.optionsByKind) }
    else setError(res.message)
    setLoading(false)
  }, [])

  useEffect(() => { void refresh() }, [refresh])

  // Every answer is recorded AND the track is recalculated in the same call (the server does both): the result line
  // says what the track is now, the question leaves the list, the other questions of that track are re-read (an answer
  // can open or close others) and the Review list refreshes by itself - nobody has to press "Actualizar".
  const settle = async (q: DudaQuestion, call: Promise<{ ok: true; data: { message?: string | undefined } } | { ok: false; message: string }>) => {
    setAnswering(q.id)
    const res = await call
    setAnswering(null)
    if (!res.ok) { setError(res.message); return }
    setNotices((n) => ({ ...n, [q.contentId]: res.data.message ?? 'Guardado.' }))
    setQuestions((qs) => qs.filter((x) => x.id !== q.id))
    void refresh(true)
    onChanged?.()
  }

  const answerCompas = useCallback(async (q: DudaQuestion, c: { bar_residue: number }) =>
    settle(q, reviewApi.answerCompas(q.contentId, c.bar_residue)), [onChanged])
  const answerFrase = useCallback(async (q: DudaQuestion, c: { phrase_residue: number }) =>
    settle(q, reviewApi.answerFrase(q.contentId, c.phrase_residue)), [onChanged])
  const answerVoz = useCallback(async (q: DudaQuestion, answer: 'si' | 'no') =>
    settle(q, reviewApi.answerVoz(q.contentId, q.seconds ?? 0, q.endSeconds ?? (q.seconds ?? 0) + 16, answer)), [onChanged])
  const answerUnknown = useCallback(async (q: DudaQuestion) => {
    if (q.kind === 'compas') return settle(q, reviewApi.answerCompasUnknown(q.contentId))
    if (q.kind === 'frase') return settle(q, reviewApi.answerFraseUnknown(q.contentId))
    if (q.kind === 'voz') return settle(q, reviewApi.answerVoz(q.contentId, q.seconds ?? 0, q.endSeconds ?? (q.seconds ?? 0) + 16, 'no_se_puede'))
  }, [onChanged])

  const fixGrid = useCallback(async (q: DudaQuestion): Promise<void> => {
    setAnswering(q.id)
    const res = await reviewApi.fixGrid(q.contentId)
    setAnswering(null)
    setNotices((n) => ({ ...n, [q.contentId]: res.ok ? `${res.data.message} ${res.data.warning}` : `No se pudo corregir la grilla: ${res.message}` }))
    if (!res.ok) return
    void refresh(true) // the question closes by itself when the recomputed plan is no longer blocked
    onChanged?.()
  }, [refresh, onChanged])

  return { questions, loading, error, answering, refresh, answerCompas, answerFrase, answerVoz, answerUnknown, fixGrid, optionsByKind, notices }
}

// ------------------------------------------------------------------ small pieces
const chipColors = {
  blocker: { bg: colors.dangerWash, fg: colors.danger },
  review: { bg: colors.warnWash, fg: colors.warn },
  info: { bg: colors.neutralWash, fg: colors.textDim },
  // 2026-10-26: distinct from 'blocker' - an internal error the user cannot act on, not something asking for
  // their decision. Same neutral/dim family as 'info' (nothing to click, nothing to fix here) but visually its
  // own tone so "Retenido" doesn't read as just another informational note.
  retained: { bg: colors.neutralWash, fg: colors.textDim },
}

function Chip({ code, severity, title, label }: { code: string; severity: Severity; title: string; label?: string }) {
  const c = chipColors[severity]
  return (
    <span title={title} style={{ fontSize: 10, fontWeight: 700, padding: '2px 7px', borderRadius: 999, background: c.bg, color: c.fg, whiteSpace: 'nowrap' }}>
      {label ?? reasonLabel(code)}
    </span>
  )
}

// A plain "(?)" that shows explanatory text only when touched (click to open, click outside or again to close) -
// 2026-10-11 redesign of "Corregir cues": keeps help text (how to read the waveform, what the dashed lines mean,
// why a cue is suggested for trimming) out of the screen by default instead of fixed boilerplate taking up room.
function HelpIcon({ label, children, align = 'right' }: { label: string; children: ReactNode; align?: 'left' | 'right' }) {
  const [open, setOpen] = useState(false)
  const boxRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => { if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [open])
  return (
    <div ref={boxRef} style={{ position: 'relative', display: 'inline-block' }}>
      <button
        type="button"
        aria-label={label}
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        style={{ width: 17, height: 17, borderRadius: '50%', border: `1px solid ${colors.inputBorder}`, background: 'transparent', color: colors.textFaint, fontSize: 10.5, lineHeight: '15px', cursor: 'pointer', padding: 0 }}
      >
        ?
      </button>
      {open && (
        <div
          role="tooltip"
          style={{
            position: 'absolute', zIndex: 20, top: 22, [align]: 0, width: 260, padding: '8px 10px', borderRadius: 8,
            background: colors.card, border: `1px solid ${colors.cardBorder}`, boxShadow: '0 4px 16px rgba(0,0,0,0.35)',
            fontSize: 11, lineHeight: 1.6, color: colors.textDim,
          }}
        >
          {children}
        </div>
      )}
    </div>
  )
}

function swatch(label: string | null) {
  const key = (label ?? '').toLowerCase().replace('aquamarine', 'aqua')
  return REKORDBOX_COLOR_HEX[key] ?? colors.inputBorder
}

const smallBtn = buttonSmall
// buttonDisabled (theme.ts) carries buttonBase's own padding/fontSize (bigger than smallBtn's), so a button that
// switches between smallBtn and buttonDisabled visibly changes width and pushes its neighbors - e.g. the CUE button
// above going smallBtn -> buttonDisabled the moment playback starts. Same disabled look, smallBtn's own sizing kept.
const smallBtnDisabled = { ...smallBtn, background: buttonDisabled.background, border: buttonDisabled.border, color: buttonDisabled.color, cursor: buttonDisabled.cursor } as const
// A tab with nothing to correct (see hasCueDoubts / vocalPendingCount) stays fully clickable - unlike
// smallBtnDisabled, this is never actually disabled, just visually muted so it doesn't read as "needs attention".
const mutedTabBtn = { ...smallBtn, color: colors.textFaint, opacity: 0.55 } as const
const activeTabBtn = { ...smallBtn, background: colors.accent, color: colors.accentText } as const
// "Corregir cues" is the tab that's active by default whenever a track is opened - a style ternary that checked
// `active` before `hasContent` (as this used to) meant the default-active tab ALWAYS showed the plain "active"
// style, muted or not, since being active won that check first; the muted state was never visible in practice for
// whichever tab happened to be selected. This keeps the active tab visually distinct either way (still accent-
// colored so it's clear which one you're on) but dims it too when there's nothing in it.
const activeMutedTabBtn = { ...activeTabBtn, opacity: 0.55 } as const
function tabBtnStyle(active: boolean, hasContent: boolean) {
  if (active) return hasContent ? activeTabBtn : activeMutedTabBtn
  return hasContent ? smallBtn : mutedTabBtn
}

/** "Nothing moves" flags for the write rule: the option equals what Rekordbox has, and whether the user confirmed it anyway. */
function noChangeFlags(state: ReviewState, key: string, preview: ReviewPreview | null) {
  const s = changeSummary(preview)
  return { noChange: !!s?.noChange, noChangeConfirmed: !!preview && state.noChangeOk[key] === preview.stateHash }
}

// ------------------------------------------------------------------ approve button + its save status
/** "Sí, está bien" / "Guardar corrección y aprobar": disabled with a spinner the moment it is pressed, until the server answers. */
function ApproveButton({ label, canApprove, blockedByNoChange, saving, onApprove }: { label: string; canApprove: boolean; blockedByNoChange: boolean; saving: boolean; onApprove: () => void }) {
  if (saving) {
    return (
      <button disabled style={buttonDisabled} data-approve-state="saving">
        <LoaderCircle size={12} className="pha-spin" style={{ marginRight: 4, verticalAlign: -1 }} />Guardando…
      </button>
    )
  }
  return (
    <button disabled={!canApprove} title={blockedByNoChange ? NO_CHANGE_MESSAGE : undefined} style={canApprove ? buttonPrimary : buttonDisabled} onClick={onApprove}>
      <Check size={12} style={{ marginRight: 4, verticalAlign: -1 }} />{label}
    </button>
  )
}

/** Under the approve button: a brief green confirmation, or a failure that stays until it is retried (or closed in
 * the notice at the top of «Para revisar»). */
function ApproveStatus({ pending, saved, onRetry }: { pending: PendingSave | undefined; saved: boolean; onRetry: () => void }) {
  if (pending?.status === 'failed') {
    return (
      <div role="alert" data-approve-state="failed" style={{ fontSize: 12, color: colors.danger, background: colors.dangerWash, borderRadius: 8, padding: '8px 10px', marginBottom: 8, lineHeight: 1.5 }}>
        <b>No se guardó la aprobación.</b> {pending.message} Nada se escribió en Rekordbox.{' '}
        <button style={smallBtn} onClick={onRetry}>Reintentar</button>
      </div>
    )
  }
  if (saved) return <div data-approve-state="saved" style={{ fontSize: 12, color: colors.good, fontWeight: 600, marginBottom: 8 }}><Check size={12} style={{ verticalAlign: -1 }} /> Guardado (todavía no escrito en Rekordbox).</div>
  return null
}

// ------------------------------------------------------------------ "Escribir todos": confirm with the names
/** Lists, by name, every track "Escribir todos" is about to write - nothing is written until "Escribir" here. */
function WriteConfirmDialog({ tracks, scope, onCancel, onConfirm }: { tracks: ReviewEntry[]; scope: string; onCancel: () => void; onConfirm: () => void }) {
  const withForeign = tracks.filter((e) => (e.manualCues ?? 0) > 0)
  const nForeign = withForeign.reduce((s, e) => s + (e.manualCues ?? 0), 0)
  return (
    <div role="dialog" aria-modal="true" style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.55)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}>
      <div style={{ background: colors.card, border: `1px solid ${colors.inputBorder}`, borderRadius: 10, padding: 18, width: 'min(560px, 92vw)', maxHeight: '80vh', display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div style={{ fontWeight: 700, fontSize: 14 }}>Se van a escribir {tracks.length} {tracks.length === 1 ? 'track' : 'tracks'} de {scope} en Rekordbox</div>
        <div style={{ fontSize: 12, color: colors.textDim }}>Es todo o nada y antes se hace una copia de seguridad de la base de Rekordbox. Revisá la lista:</div>
        {nForeign > 0 && (
          <div style={{ fontSize: 12, color: colors.warn, fontWeight: 600, lineHeight: 1.5 }}>
            Se van a reemplazar {nForeign} {nForeign === 1 ? 'memory cue que no es' : 'memory cues que no son'} de PHA en {withForeign.length} {withForeign.length === 1 ? 'track' : 'tracks'} (marcados abajo). Quedan registrados en output/ antes de escribir. Los hot cues no se tocan.
          </div>
        )}
        <ol style={{ margin: 0, paddingLeft: 22, overflowY: 'auto', fontSize: 12, lineHeight: 1.6, border: `1px solid ${colors.rowDivider}`, borderRadius: 6, padding: '6px 6px 6px 28px' }}>
          {tracks.map((e) => (
            <li key={e.key}>
              {e.name || e.key}
              {(e.manualCues ?? 0) > 0 && <span style={{ color: colors.warn, fontWeight: 600 }}> — reemplaza {e.manualCues} {e.manualCues === 1 ? 'cue que no es' : 'cues que no son'} de PHA</span>}
            </li>
          ))}
        </ol>
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button style={smallBtn} onClick={onCancel}>Cancelar</button>
          <button style={{ ...buttonPrimary, background: colors.dangerSolid }} onClick={onConfirm}>Escribir estos {tracks.length} en Rekordbox</button>
        </div>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ write box (shared by Review detail and Prepare)
export function WriteBox({ entry, state, dirty }: { entry: ReviewEntry | undefined; state: ReviewState; dirty: boolean }) {
  const preview = entry ? state.previews[entry.key] ?? null : null
  const ws = writeState({ entry, rekordboxOpen: state.rekordboxOpen, dirty, preview, writing: state.writing, saveBlock: saveBlockReason(state.saves), ...(entry ? noChangeFlags(state, entry.key, preview) : {}) })
  const result = entry && state.lastWrite?.keys.includes(entry.key) ? state.lastWrite : null
  return (
    <div>
      <button
        disabled={!ws.enabled}
        onClick={() => entry && state.writeKeys([entry.key])}
        style={ws.enabled ? { ...buttonPrimary, background: colors.dangerSolid } : buttonDisabled}
      >
        Escribir en Rekordbox
      </button>
      {ws.reason && <div style={{ fontSize: 11, color: colors.textFaint, marginTop: 6, lineHeight: 1.5 }}>{ws.reason}</div>}
      {replacedCuesWarning(preview?.manualCues ?? entry?.manualCues) && <div style={{ fontSize: 11.5, color: colors.warn, fontWeight: 600, marginTop: 6, lineHeight: 1.5 }}>{replacedCuesWarning(preview?.manualCues ?? entry?.manualCues)}</div>}
      {oldCuesStayWarning(preview) && <div style={{ fontSize: 11.5, color: colors.warn, fontWeight: 600, marginTop: 6, lineHeight: 1.5 }}>{oldCuesStayWarning(preview)}</div>}
      {result && <WriteResult result={result} />}
    </div>
  )
}

function WriteResult({ result }: { result: NonNullable<ReviewState['lastWrite']> }) {
  const rows = Object.entries(result.results)
  const allOk = result.writtenCount > 0 && result.pendingCount === 0
  return (
    <div style={{ marginTop: 8, padding: '8px 10px', borderRadius: 8, background: allOk ? colors.goodWash : colors.dangerWash, fontSize: 11, lineHeight: 1.6, color: colors.text }}>
      <div style={{ fontWeight: 700, color: allOk ? colors.good : colors.warn }}>{allOk ? 'Escrito en Rekordbox' : 'Revisá el resultado'}</div>
      <div>{result.writtenCount} escritos · {result.pendingCount} sin escribir</div>
      <div>{result.message}</div>
      {rows.filter(([, r]) => r.status !== 'WRITTEN').map(([id, r]) => (
        <div key={id} style={{ color: colors.textFaint }}>{id}: {r.status}{r.reasons && r.reasons.length ? ` - ${r.reasons.join('; ')}` : ''}</div>
      ))}
    </div>
  )
}

// ------------------------------------------------------------------ timeline: real Rekordbox-style waveform
// Reuses dj-ui/CDJWaveform.tsx (zoomed detail rail, on top) + dj-ui/CDJOverview.tsx (full-track rail, below) -
// the SAME renderer Mix Trainer already uses, never rewritten here. "Para revisar"'s own data (cached peaks, the
// PQTZ grid, the cues) is only ever turned into the plain shapes those two components already know how to draw -
// see reviewWaveformAdapter.ts (RealTrackWaveform) and reviewLogic.ts (Marker points, mode='threeBand' for both).
const grey = { color: colors.textFaint, fontSize: 10.5 } as const
const CDJ_PX_PER_SECOND = 55
const CDJ_PLAYHEAD_RATIO = 0.27
const EMPTY_TRIM_SET: Set<number> = new Set()

/** "Editar cuadraturas": what the two rails need while that mode is on. Absent = the rails behave as always. */
interface TimelineEdit {
  quadratures: PreviewQuadrature[]
  info: QuadratureInfo
  /** A quadrature's bits with the colours picked and not applied yet on top. */
  bitsOf: (q: PreviewQuadrature) => string
  /** The grid being dragged (``dropped`` false) or just dropped and waiting for the real preview; null = at rest. */
  shift: { n: number; quadrature: number; result: GridShift | null; dropped: boolean } | null
  onPick: (q: PreviewQuadrature) => void
}
// Block opacity per rail: at rest, the originals while dragging (dim), and the blocks at their new place.
const EDIT_OPACITY = { detail: { rest: 0.26, dim: 0.07, ghost: 0.36 }, overview: { rest: 0.6, dim: 0.18, ghost: 0.8 } } as const
const EDIT_CLICK_SLOP_PX = 4

function Timeline({ entryKey, trackName, preview, draft, selectedIndex, waveform, threeBand, currentTimeSeconds, triggerCenterMs, onSeek, onJumpPulses, edit, focusSpans, trimCandidates, trimFlickerBright }: {
  entryKey: string
  trackName: string
  preview: ReviewPreview
  draft: DecisionData
  selectedIndex: number | null
  /** Cached mono peaks (frontend/devserver/waveformCache.ts); feeds blueDetail/overviewPreview, unused since this
   * draws mode='threeBand' - kept only so reviewWaveformAdapter.ts's RealTrackWaveform stays fully populated. */
  waveform: WaveformPeaks | null
  /** REAL Rekordbox 3-band waveform (PWV6/PWV7 via pyrekordbox) - what this actually draws. Null while still
   * loading; once loaded, `available: false` means Rekordbox hasn't generated that analysis for this track yet -
   * shown as a plain note below, never a fabricated band. */
  threeBand: ThreeBandWaveform | null
  /** CueAudioPlayer's current position in absolute track seconds - both rails follow this as their live playhead. */
  currentTimeSeconds: number
  /** The first proposed cue's ms - CueAudioPlayer's default reference point - ONLY while listening to the whole
   * track ("Escuchar completo"); null in clip mode, where the player is already centered there so the marker
   * would be redundant. Not "the cue that caused the doubt" - see triggerMarker(). */
  triggerCenterMs: number | null
  /** Clicking either rail calls this with the clicked ms - wired to CueAudioPlayer.seekTo in ReviewDetail. */
  onSeek?: (ms: number) => void
  /** "-32/-16/+16/+32 pulsos" - moves the player by that many PQTZ grid pulses from wherever it is now. */
  onJumpPulses: (deltaPulses: number) => void
  /** "Editar cuadraturas" is on: the rails stop seeking, show one block per quadrature, a click opens its colour
   * popup and a drag moves the whole grid by pulses. Undefined = everything below is exactly as it always was. */
  edit?: TimelineEdit
  /** "Foco" tab (2026-10-08): one bright span over the current doubt, the rest dimmed - takes over BOTH rails'
   * spans in place of the plain cue-section display, but never together with `edit` (editSpans always wins). */
  focusSpans?: EditSpan[]
  /** 2026-10-09 (paso 6 del rediseño): cue indices the "+10 cues" suggestion wants to drop - shown dimmed
   * (dashed/low glow) directly on both rails' cue markers instead of a separate list. Empty = nothing dimmed. */
  trimCandidates?: Set<number>
  /** Briefly true right when a track first goes over the cue limit (a few alternating frames, driven by
   * ReviewDetail) - forces the trim-candidate markers back to their normal bright look for an instant, so the
   * dimming reads as a deliberate flicker/flash rather than just quietly appearing. */
  trimFlickerBright?: boolean
}) {
  const real = useMemo(() => toRealTrackWaveform(entryKey, trackName, threeBand, waveform), [entryKey, trackName, threeBand, waveform])
  const source = useMemo(() => silentWaveformSource(real.meta.durationSeconds || 1), [real])
  const durationMs = real.meta.durationSeconds * 1000

  // 2026-10-09 (rediseño de Review, paso 4): while actually dragging the grid from the OVERVIEW rail, the DETAIL
  // rail's own zoomed window follows the drag position live instead of staying on the real playback position -
  // so the user sees, pulse-accurate, exactly where they are about to drop, on the same rail that already draws
  // real grid pulses. Purely a DISPLAY value (which window the detail rail/its markers show); it never touches
  // the actual shift math (editDragTo/pulsesForDrag/shiftGridDraft, all unchanged) - only set once real movement
  // starts (a plain tap/click on overview never makes the detail rail jump, same "click vs drag" rule as before),
  // cleared on release, at which point the real playback-position window (and its white marker, hidden while this
  // is set - see `positionMks` below) takes back over.
  const [dragPreviewMs, setDragPreviewMs] = useState<number | null>(null)
  const detailTimeSeconds = dragPreviewMs !== null ? dragPreviewMs / 1000 : currentTimeSeconds

  // while the grid is being dragged, the bar accents follow the phase the drop would leave
  const shownPhase = edit?.shift?.result ? edit.shift.result.draft.phase_offset_beats : draft.phase_offset_beats
  const gridMks = useMemo(() => gridMarkers(preview.grid, shownPhase, detailTimeSeconds), [preview.grid, shownPhase, detailTimeSeconds])
  const cueMks = useMemo(
    () => cueMarkersWithTrimDimming(preview.after, swatch, selectedIndex, trimCandidates ?? EMPTY_TRIM_SET, trimFlickerBright ?? false),
    [preview.after, selectedIndex, trimCandidates, trimFlickerBright],
  )
  // Each cue's section as a translucent block over the waveform (display only - no click/drag on it yet).
  const sectionSpans = useMemo(() => cueSectionSpans(preview.after, swatch, durationMs > 0 ? durationMs : null), [preview.after, durationMs])
  const audibleMks = useMemo(() => audibleMarker(preview.firstAudibleMs, colors.warn), [preview.firstAudibleMs])
  const triggerMks = useMemo(() => triggerMarker(triggerCenterMs, colors.accent), [triggerCenterMs])
  // CDJWaveform draws its own white playhead BEFORE the markers, so a bar accent (or cue) at the same x covered it
  // completely. The same white line again as the LAST marker keeps "where the audio is now" on top of everything.
  // Hidden entirely while dragPreviewMs is set (point 4's "la línea de posición real desaparece mientras se
  // arrastra, y vuelve a aparecer al soltar") - it would otherwise point at a position the rail isn't even showing.
  const positionMks = useMemo(() => dragPreviewMs !== null ? [] : [{ timeSeconds: currentTimeSeconds, label: '', color: '#ffffff', style: 'solid' as const, glow: 4 }], [currentTimeSeconds, dragPreviewMs])

  // Drag-to-scrub (point 1): a continuous gesture, not just a click. The tap itself (pointerdown) still jumps to
  // the clicked point, same as before (cdjDetailMsAtX, playhead-relative). Once dragging, though, every further
  // move is purely cumulative distance from THAT tap point (cdjDetailDragMs) - NOT re-anchored to the fixed
  // playhead pixel on every move like the tap is. Anchoring every move to the playhead produced a "pivot point"
  // right where the cursor crossed it mid-drag (direction/rate visibly changed there) - a real jog-wheel drag has
  // no such anchor, only how far you've moved since you grabbed it. dragStartRef captures the computed tap target
  // (not the live currentTimeSeconds prop) so the drag's baseline is correct even before React re-renders.
  const dragStartRef = useRef<{ x: number; ms: number } | null>(null)
  const handleDetailPointerDown = onSeek ? (e: PointerEvent<HTMLDivElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId)
    const rect = e.currentTarget.getBoundingClientRect()
    const targetMs = cdjDetailMsAtX(e.clientX - rect.left, rect.width, currentTimeSeconds, CDJ_PX_PER_SECOND, CDJ_PLAYHEAD_RATIO)
    dragStartRef.current = { x: e.clientX, ms: targetMs }
    onSeek(targetMs)
  } : undefined
  const handleDetailPointerMove = onSeek ? (e: PointerEvent<HTMLDivElement>) => {
    if (e.buttons !== 1) return // only while actually dragging (mirrors CDJOverview's own onPointerMove gate)
    if (!dragStartRef.current) return
    onSeek(cdjDetailDragMs(dragStartRef.current.ms, e.clientX - dragStartRef.current.x, CDJ_PX_PER_SECOND))
  } : undefined
  const handleDetailPointerUp = onSeek ? (e: PointerEvent<HTMLDivElement>) => {
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId)
    dragStartRef.current = null
  } : undefined
  // CDJOverview already reports 'down'/'move'/'up' with its own pointer-capture drag handling (gated on the
  // primary button, same as above) - acting on every phase here (not just 'up') is what turns its existing click
  // support into the same continuous drag-to-scrub.
  const handleOverviewPointer = onSeek && durationMs > 0 ? (frac: number) => {
    onSeek(overviewMsAtFrac(frac, durationMs))
  } : undefined

  // ---- "Editar cuadraturas" (everything from here to `focus` only does something when `edit` is given)
  const editShift = edit?.shift ?? null
  const editSpans = useMemo(() => {
    if (!edit) return null
    const colorOf = (q: PreviewQuadrature) => swatch(edit.info.palette.find((x) => x.bits === edit.bitsOf(q))?.colorLabel ?? q.colorLabel)
    const lane = (o: { rest: number; dim: number; ghost: number }) => {
      const sh = edit.shift
      if (!sh || sh.n === 0 || !sh.result) return quadratureSpans(edit.quadratures, preview.grid, colorOf, o.rest)
      if (sh.dropped) return quadratureSpans(edit.quadratures, preview.grid, colorOf, o.rest, sh.n)
      return [...quadratureSpans(edit.quadratures, preview.grid, colorOf, o.dim), ...quadratureSpans(edit.quadratures, preview.grid, colorOf, o.ghost, sh.n)]
    }
    return { detail: lane(EDIT_OPACITY.detail), overview: lane(EDIT_OPACITY.overview) }
  }, [edit, preview.grid])
  // The cues while the grid moves: where they are (dim, dashed) and where they would land (solid). Cues fixed by hand
  // are not in ``positions`` and stay as they are.
  const shiftedCueMks = useMemo(() => {
    const r = editShift?.result
    if (!editShift || !r || editShift.n === 0) return null
    const out: WaveformMarker[] = []
    for (const c of preview.after) {
      if (c.ms === null) continue
      const color = swatch(c.color_label)
      const to = c.index === null ? undefined : r.positions.get(c.index)
      if (to === undefined || !preview.grid[to]) {
        out.push({ timeSeconds: c.ms / 1000, label: '', color, style: 'solid', glow: 6 })
        continue
      }
      if (!editShift.dropped) out.push({ timeSeconds: c.ms / 1000, label: '', color, style: 'dashed', glow: 1 })
      out.push({ timeSeconds: preview.grid[to][0] / 1000, label: '', color, style: 'solid', glow: 10 })
    }
    return out
  }, [editShift, preview.after, preview.grid])
  const shownCueMks = shiftedCueMks ?? cueMks

  const editDragRef = useRef<{ at: number; ms: number; quad: PreviewQuadrature; moved: boolean; n: number } | null>(null)
  const editDragTo = (deltaSeconds: number) => {
    const d = editDragRef.current
    if (!d || !edit) return
    d.moved = true
    void deltaSeconds // dragging a quadrature no longer moves anything: a drag is simply not a click
  }
  const editRelease = () => {
    const d = editDragRef.current
    editDragRef.current = null
    if (!d || !edit) return
    if (!d.moved) edit.onPick(d.quad)
  }
  const handleEditDetailDown = (e: PointerEvent<HTMLDivElement>) => {
    if (!edit) return
    e.currentTarget.setPointerCapture(e.pointerId)
    const rect = e.currentTarget.getBoundingClientRect()
    // the time under the pointer (CDJWaveform's own x <-> time mapping), not the mirrored "tape" one used to seek
    const ms = (currentTimeSeconds + (e.clientX - rect.left - rect.width * CDJ_PLAYHEAD_RATIO) / CDJ_PX_PER_SECOND) * 1000
    const quad = quadratureAtMs(edit.quadratures, ms)
    editDragRef.current = quad ? { at: e.clientX, ms, quad, moved: false, n: 0 } : null
  }
  const handleEditDetailMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = editDragRef.current
    if (e.buttons !== 1 || !d) return
    const dx = e.clientX - d.at
    if (!d.moved && Math.abs(dx) < EDIT_CLICK_SLOP_PX) return
    editDragTo(dx / CDJ_PX_PER_SECOND)
  }
  const handleEditDetailUp = (e: PointerEvent<HTMLDivElement>) => {
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId)
    editRelease()
  }
  // The full-track rail reports a 0..1 fraction; a pixel there is several pulses, so the same "it is a click until it
  // moves a little" rule is measured as a fraction of the rail (about 4 px on a rail ~800 px wide).
  const handleEditOverviewPointer = edit && durationMs > 0 ? (frac: number, phase: 'down' | 'move' | 'up') => {
    if (phase === 'down') {
      const ms = frac * durationMs
      const quad = quadratureAtMs(edit.quadratures, ms)
      editDragRef.current = quad ? { at: frac, ms, quad, moved: false, n: 0 } : null
      return
    }
    const d = editDragRef.current
    if (!d) return
    if (phase === 'move') {
      if (!d.moved && Math.abs(frac - d.at) < 0.005) return
      editDragTo(((frac - d.at) * durationMs) / 1000)
      setDragPreviewMs(frac * durationMs)
    } else {
      setDragPreviewMs(null)
      editRelease()
    }
  } : undefined
  const editLabel = (() => {
    if (!edit || !editShift || editShift.dropped) return null
    const q = edit.quadratures.find((x) => x.quadrature === editShift.quadrature)
    if (!editShift.result) return { text: `${pulsesLabel(editShift.n)}: no se puede mover ahí (algún cue quedaría fuera de la grilla o encima de otro)`, bad: true }
    const pinned = editShift.result.pinned.length
    return {
      text: `${pulsesLabel(editShift.n)}${q ? ` · ${moveLabel(preview.grid, q.absolutePulse - 1, editShift.n)}` : ''}`
        + (editShift.result.exact ? '' : ' · aproximado: los cues no están todos en el mismo pulso del compás')
        + (pinned ? ` · ${pinned} ${pinned === 1 ? 'cue fijado a mano no se mueve' : 'cues fijados a mano no se mueven'}` : ''),
      bad: !editShift.result.exact,
    }
  })()

  const focus = selectedIndex !== null ? preview.after.find((c) => c.index === selectedIndex) ?? preview.proposal.find((c) => c.index === selectedIndex) : undefined

  return (
    <div style={{ marginBottom: 12 }}>
      {edit ? (
        <div data-edit-help style={{ ...grey, marginBottom: 4, color: colors.text }}>
          <b>Editando cuadraturas.</b> Cada bloque es una cuadratura con su color. Tocá un bloque para ver su color y escucharlo. Para moverte por el audio usá la barra del reproductor.
        </div>
      ) : (
      <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 4 }}>
        <HelpIcon label="Cómo leer el waveform">
          Arriba: zoom con la grilla de compás/pulso (acento = línea brillante y sólida, pulso normal = tenue y punteada). Abajo: el track completo. Los cues muestran su color de Rekordbox. Tocá cualquiera de los dos carriles para saltar el reproductor ahí.
          <br /><br />
          Línea punteada naranja: primer sonido audible. Línea punteada de acento: el primer cue propuesto (tu punto de referencia).
        </HelpIcon>
      </div>
      )}
      {edit && (
        // always there while editing (a fixed line), so the rails do not jump under the pointer when a drag starts
        <div style={{ minHeight: 26, marginBottom: 4 }}>
          {editLabel ? (
            <div data-edit-shift-label style={{ fontSize: 12.5, fontWeight: 700, padding: '4px 8px', borderRadius: 6, display: 'inline-block', background: editLabel.bad ? colors.warnWash : colors.accentWash, color: editLabel.bad ? colors.warn : colors.text }}>
              {editLabel.text}
            </div>
          ) : (
            <div style={{ ...grey, padding: '5px 0' }}>Tocá un bloque para ver su color y escucharlo.</div>
          )}
        </div>
      )}
      {threeBand !== null && !threeBand.available && (
        <div style={{ fontSize: 10.5, color: colors.warn, marginBottom: 4 }}>
          Rekordbox todavía no generó el análisis de forma de onda a color para este track: se ve la grilla y los cues, sin el relleno de la onda.
        </div>
      )}
      <div
        data-rail="detail"
        onPointerDown={edit ? handleEditDetailDown : handleDetailPointerDown}
        onPointerMove={edit ? handleEditDetailMove : handleDetailPointerMove}
        onPointerUp={edit ? handleEditDetailUp : handleDetailPointerUp}
        style={{ height: 110, cursor: edit ? 'pointer' : onSeek ? 'grab' : 'default', touchAction: 'none', border: `1px solid ${colors.cardBorder}`, borderRadius: 8, overflow: 'hidden' }}
      >
        <CDJWaveform
          source={source}
          real={real}
          currentTimeSeconds={detailTimeSeconds}
          beatTimes={preview.grid.map(([ms]) => ms / 1000)}
          phraseSegments={[]}
          mode="threeBand"
          pxPerSecond={CDJ_PX_PER_SECOND}
          playheadRatio={CDJ_PLAYHEAD_RATIO}
          markers={[...gridMks, ...shownCueMks, ...audibleMks, ...triggerMks, ...positionMks]}
          spans={editSpans ? editSpans.detail : focusSpans ?? sectionSpans}
        />
      </div>
      <div style={{ display: 'flex', gap: 6, margin: '6px 0', flexWrap: 'wrap' }}>
        <button style={smallBtn} onClick={() => onJumpPulses(-32)}>◀◀ −32 pulsos</button>
        <button style={smallBtn} onClick={() => onJumpPulses(-16)}>◀ −16 pulsos</button>
        <button style={smallBtn} onClick={() => onJumpPulses(16)}>+16 pulsos ▶</button>
        <button style={smallBtn} onClick={() => onJumpPulses(32)}>+32 pulsos ▶▶</button>
      </div>
      <div data-rail="overview" style={{ height: 50, cursor: edit ? 'pointer' : undefined, border: `1px solid ${colors.cardBorder}`, borderRadius: 8, overflow: 'hidden' }}>
        <CDJOverview
          source={source}
          real={real}
          currentTimeSeconds={currentTimeSeconds}
          mode="threeBand"
          pxPerSecond={CDJ_PX_PER_SECOND}
          playheadRatio={CDJ_PLAYHEAD_RATIO}
          markers={[...shownCueMks, ...audibleMks, ...triggerMks]}
          onOverviewPointer={edit ? handleEditOverviewPointer : handleOverviewPointer}
          spans={editSpans ? editSpans.overview : focusSpans}
        />
      </div>
      {focus && (
        <div style={{ ...grey, marginTop: 3 }}>
          <span style={{ color: colors.text }}>Cue {(focus.index ?? 0) + 1}: {barPulseLabel((preview.after.find((c) => c.index === selectedIndex) ?? focus).bar, (preview.after.find((c) => c.index === selectedIndex) ?? focus).pulse)} <span style={grey}>({formatMs(focus.ms ?? focus.simple_ms)})</span></span>
        </div>
      )}
    </div>
  )
}

// ------------------------------------------------------------------ listen without leaving the app (redesign point 0)
/** Audio around the FIRST proposed cue, over the timeline - reuses ScrubbablePlayer (same seek bar as "Vocales")
 * and the same cross-section AudioExclusivityContext, so only one clip in the whole Prepare page ever plays.
 * ``src`` is keyed on the cue's ms, so a phase/shift edit that moves it swaps in a new clip automatically -
 * ScrubbablePlayer already resets itself on a new ``src`` (see its own `src` effect), which IS the "jump to the
 * new proposed point" the redesign asks for: no separate button/API needed. Exposes seekTo/pause upward (via
 * ``ref``) so the waveform above it can seek this same player when clicked. */
const CueAudioPlayer = forwardRef<ScrubbablePlayerHandle, {
  entryKey: string
  preview: ReviewPreview | null
  onTimeUpdate?: (seconds: number) => void
  onPlayingChange?: (playing: boolean) => void
  /** 'clip' (the small fragment around the first proposed cue, as before) or 'full' (the whole track - "Escuchar
   * completo"). Lifted up to ReviewDetail because its seek math (the waveform above this player, and the "jump N
   * pulsos" buttons) needs to know which one is active too, not just this component. */
  mode: 'clip' | 'full'
  onModeChange: (mode: 'clip' | 'full') => void
  /** "Editar cuadraturas" on/off - the mode itself lives in ReviewDetail (the rails above need it). */
  editMode: boolean
  onEditModeChange: (on: boolean) => void
  /** Hides the "Editar cuadraturas" toggle - the "Foco" tab (2026-10-08) has its own inline colour picker for the
   * one doubt in focus and never enters this mode; showing the toggle there would silently affect the OTHER
   * (unmounted) "Corregir cues" tab's own shared `editMode` state with no visible effect in this tab. Defaults to
   * true (shown) - "Corregir cues" is unaffected. */
  showEditToggle?: boolean
}>(
  function CueAudioPlayer({ entryKey, preview, onTimeUpdate, onPlayingChange, mode, onModeChange, editMode, onEditModeChange, showEditToggle = true }, handleRef) {
    const playerRef = useRef<ScrubbablePlayerHandle>(null)
    const exclusivity = useContext(AudioExclusivityContext)
    const centerMs = preview ? firstCueMs(preview) : null
    const full = mode === 'full'
    const id = `review:${entryKey}`
    // The clip URL is keyed on the first cue's ms (a phase/shift edit swaps in the new clip - see above), also when it
    // is the whole track, where that ms changes nothing in the audio. In "Editar cuadraturas" a drag moves that cue,
    // and the reload sent the player back to 0:00 in the middle of the edit. So while the whole track plays and the
    // edit mode has been on, the URL keeps the ms it had; leaving "Escuchar completo" releases it. Never used otherwise.
    const fullCenterRef = useRef<number | null>(null)
    if (!full) fullCenterRef.current = null
    else if (editMode && fullCenterRef.current === null) fullCenterRef.current = centerMs
    const urlCenterMs = full && fullCenterRef.current !== null ? fullCenterRef.current : centerMs
    // CUE (point 2): paused -> snap to the nearest grid pulse, in place; playing -> do nothing. Deliberately not
    // the full Rekordbox CUE behavior (hold-to-preview-then-return-on-release) - just this one simplified rule,
    // as asked. Tracks its own `playing` (rather than trusting the parent's, which drives the smoothing rAF loop
    // and could lag a frame) so the no-op-while-playing check is always current at the moment of the click.
    const [playing, setPlaying] = useState(false)
    useEffect(() => {
      if (!exclusivity) return
      exclusivity.register(id, () => playerRef.current?.pause())
      return () => exclusivity.unregister(id)
    }, [exclusivity, id])
    useImperativeHandle(handleRef, () => ({
      seekTo: (seconds: number) => playerRef.current?.seekTo(seconds),
      seekToSilent: (seconds: number) => playerRef.current?.seekToSilent(seconds),
      pause: () => playerRef.current?.pause(),
      getCurrentTime: () => playerRef.current?.getCurrentTime() ?? 0,
    }), [])
    if (centerMs === null) {
      return <div style={{ fontSize: 11, color: colors.textFaint, marginBottom: 10 }}>Todavía no hay un cue propuesto para escuchar.</div>
    }
    const handleCue = () => {
      if (playing || !preview) return
      const clipStart = full ? 0 : cueClipStartSeconds(centerMs, REVIEW_CLIP_PAD_SECONDS)
      const nowMs = (clipStart + (playerRef.current?.getCurrentTime() ?? 0)) * 1000
      const target = jumpByPulses(preview.grid, nowMs, 0) // delta 0 = the nearest pulse, not a jump
      if (target === null) return
      playerRef.current?.seekToSilent(full ? target / 1000 : target / 1000 - clipStart)
    }
    return (
      <div style={{ marginBottom: 12 }}>
        <ScrubbablePlayer
          key={mode /* a different mode is a different clip URL/duration - remount instead of reusing stale <audio> state */}
          ref={playerRef}
          src={cueClipUrl(entryKey, urlCenterMs ?? centerMs, REVIEW_CLIP_PAD_SECONDS, full)}
          duration={cueClipDuration(centerMs, REVIEW_CLIP_PAD_SECONDS, full)}
          onPlayingChange={(p) => { if (p) exclusivity?.notifyPlaying(id); setPlaying(p); onPlayingChange?.(p) }}
          onTimeUpdate={onTimeUpdate}
        />
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 4, flexWrap: 'wrap' }}>
          <button
            disabled={playing}
            title={playing ? 'CUE no hace nada mientras reproduce' : 'Ajusta la posición al pulso más cercano de la grilla, sin reproducir'}
            style={playing ? smallBtnDisabled : smallBtn}
            onClick={handleCue}
          >
            CUE
          </button>
          <span style={{ fontSize: 10.5, color: colors.textFaint }}>
            {full ? 'Reproduciendo el track completo.' : 'Fragmento alrededor del primer cue propuesto, con contexto antes y después. Se actualiza solo si cambiás la fase o el corrimiento.'}
          </span>
          <button
            title={full ? 'Volver al fragmento acotado alrededor del primer cue propuesto' : 'Escuchar el track completo, para moverte libremente por él (tocando el carril de abajo, por ejemplo)'}
            style={full ? { ...smallBtn, background: colors.accent, color: colors.accentText } : smallBtn}
            onClick={() => onModeChange(full ? 'clip' : 'full')}
          >
            {full ? 'Volver al fragmento' : 'Escuchar completo'}
          </button>
          {showEditToggle && (
          <button
            data-edit-toggle
            title={editMode ? 'Salir del modo edición: los carriles vuelven a mover el reproductor' : 'Ver cada cuadratura con su color y escucharla'}
            style={editMode ? { ...smallBtn, background: colors.accent, color: colors.accentText } : smallBtn}
            onClick={() => onEditModeChange(!editMode)}
          >
            {editMode ? 'Salir de editar cuadraturas' : 'Editar cuadraturas'}
          </button>
          )}
        </div>
      </div>
    )
  },
)

// ------------------------------------------------------------------ "this changes nothing" guard (shared by both the default prompt and the adjust section)
function NoChangeGuard({ entry, noChangeConfirmed, onConfirm }: { entry: ReviewEntry; noChangeConfirmed: boolean; onConfirm: (checked: boolean) => void }) {
  return (
    <div style={{ display: 'flex', gap: 8, padding: '8px 10px', borderRadius: 8, background: colors.warnWash, color: colors.warn, fontSize: 12, marginBottom: 10 }}>
      <AlertTriangle size={14} style={{ flex: 'none', marginTop: 2 }} />
      <div>
        <b>{NO_CHANGE_MESSAGE}</b> Cambiá la fase, el corrimiento o algún cue, o confirmá que querés guardar igual.
        <label style={{ display: 'block', marginTop: 4, color: colors.text, cursor: 'pointer' }}>
          <input type="checkbox" checked={noChangeConfirmed} onChange={(e) => onConfirm(e.target.checked)} /> Guardar igual, aunque no cambie nada
        </label>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ detail panel
function ReviewDetail({ entry, state, dudas, onNext, view }: { entry: ReviewEntry; state: ReviewState; dudas: DudasState; onNext?: () => void; view: ReviewView }) {
  // Two tabs: this track's cue corrections (unchanged, everything below), and its "Preguntas" (voice, melody and
  // rhythm doubts - VocalTab) - previously a whole separate, standalone, cross-track section; now scoped to this track.
  const [tab, setTab] = useState<'cues' | 'foco'>('cues')
  // "Dudas" nuevo (2026-11-13): compás/frase/voz/conflictos de cues de ESTE track, por su contentId real
  // (nunca qcid - esas preguntas solo existen para un plan HARM vigente/bloqueado, que ya está en
  // Rekordbox con un contentId real).
  const trackDudas = useMemo(() => dudas.questions.filter((q) => q.contentId === entry.contentId), [dudas.questions, entry.contentId])
  const questionsPendingCount = trackDudas.length
  const cueHasDoubts = hasCueDoubts(entry)
  // The track is genuinely done - nothing left in either tab - only once it's actually been approved/written, not
  // merely "no flags right now": a track with 0 open questions and 0 cue flags but still decision.status==='pending'
  // still has one real action left (approve it), so "Corregir cues" stays the right place to be, not a dead end.
  const taskComplete = !cueHasDoubts && questionsPendingCount === 0 && !entry.stale && entry.decision.status !== 'pending'
  const [draft, setDraft] = useState<DecisionData>(() => initialDraftFor(entry))
  const [selected, setSelected] = useState<number | null>(null)
  // 2026-10-09 (rediseño de Review, paso 3): "¿Está bien así?"/Aprobar now ALWAYS shows (no more two mutually
  // exclusive blocks) - `adjustPanelOpen` only opens a side panel ("⋯") with the rarely-needed raw controls
  // (fase/corrimiento/tabla de cues), entirely outside the main view, never replacing the primary approve flow.
  const [adjustPanelOpen, setAdjustPanelOpen] = useState(false)
  const [cueTableOpen, setCueTableOpen] = useState(false)
  // "Cambios por tus respuestas de voz" (2026-10-11 minimalismo): collapsed by default - a "Ver cambios (N)" line
  // expands it, same spirit as cueTableOpen above. Reset to closed whenever the track changes, below.
  const [vocalChangesOpen, setVocalChangesOpen] = useState(false)
  // The +10-cues trim suggestions list: same pattern - the warning + count always show (it explains why writing is
  // blocked), only the per-cue rows collapse behind "Ver sugerencias (N)".
  const preview = state.previews[entry.key] ?? null
  const previewError = state.previewErrors[entry.key] ?? null
  const saved = useMemo(() => initialDraftFor(entry), [entry])
  const dirty = isDirty(draft, saved)
  const { loadPreview } = state

  // Real waveform: fetched once per track and cached server-side, not per zoom/phase change (the timeline just
  // resamples/redraws for whatever window it's showing). `threeBand` (real Rekordbox PWV6/PWV7 via pyrekordbox,
  // frontend/devserver's /waveform-3band route) is what the timeline actually draws - both CDJWaveform and
  // CDJOverview below are hardcoded to mode="threeBand". `waveform` (the mono envelope, feeding
  // blueDetail/overviewPreview) used to also be fetched here "to keep RealTrackWaveform fully populated", but
  // nothing ever reads those fields in this mode: that was a whole extra Python process spawn (~1s) wasted on
  // every track selection (point 3's investigation) - toRealTrackWaveform() already gives valid placeholders when
  // no mono envelope is passed at all, so it's simply never requested any more. reviewApi.waveform() itself is
  // left in place (unused here now) in case a future mode needs it.
  const [threeBand, setThreeBand] = useState<ThreeBandWaveform | null>(null)
  const cuePlayerRef = useRef<ScrubbablePlayerHandle>(null)
  const [playheadSeconds, setPlayheadSeconds] = useState(0)
  // The waveform's playhead/scroll looked jumpy during playback: <audio>'s own `timeupdate` (driving
  // onTimeUpdate/setPlayheadSeconds below) only fires a few times a second, but CDJWaveform.tsx (never edited -
  // shared with Mix Trainer) redraws on every `currentTimeSeconds` change, so it visibly stepped between updates.
  // While playing, a requestAnimationFrame loop samples the <audio> element's real currentTime every frame instead
  // (ScrubbablePlayer.getCurrentTime(), bypassing the throttled event) for a properly smooth ~60fps redraw.
  // onTimeUpdate above stays wired too, so pausing/scrubbing/seeking still update the playhead when the loop isn't running.
  const [cuePlaying, setCuePlaying] = useState(false)
  // 'clip' (small fragment around the first proposed cue) or 'full' (the whole track) - "Escuchar completo" in
  // CueAudioPlayer below. Affects the seek math here too: in 'full' mode the clip's own start is 0 (it IS the
  // track), so clicking the waveform/overview or "jump N pulsos" seeks to the absolute position directly.
  const [audioMode, setAudioMode] = useState<'clip' | 'full'>('clip')
  // "Editar cuadraturas": the rails stop seeking and show one block per quadrature (the preview brings them only while
  // this is on). Everything it changes is a local draft: a colour marks answers (applied with the global "Aplicar"),
  // a drag edits `draft` like the phase/shift buttons do.
  const [editMode, setEditMode] = useState(false)
  const [editing, setEditing] = useState<number | null>(null) // quadrature whose colour popup is open
  const [gridShift, setGridShift] = useState<{ n: number; quadrature: number; result: GridShift | null; dropped: boolean } | null>(null)
  const { setQuadratureMode } = state
  const changeEditMode = (on: boolean) => {
    setQuadratureMode(entry.key, on)
    setEditMode(on)
    setEditing(null)
    setGridShift(null)
    if (on && entry.inRekordbox) void loadPreview(entry.key, draft)
  }
  useEffect(() => () => setQuadratureMode(entry.key, false), [entry.key, setQuadratureMode])
  // "Foco" (2026-10-08) needs the same per-quadrature palette "Editar cuadraturas" does, but never flips `editMode`
  // itself (its own waveform never enters drag/colour-popup mode) - so this turns quadratureMode on independently
  // whenever that tab is open, and back off on leaving it (unless "Editar cuadraturas" is ALSO on, in which case
  // the other tab still needs it). Loads once on entering, same as changeEditMode(true) does - the existing
  // debounced draft-change effect below keeps it fresh afterwards (loadPreview always re-checks quadratureKeys).
  useEffect(() => {
    if (tab !== 'foco' || !entry.inRekordbox) return
    setQuadratureMode(entry.key, true)
    void loadPreview(entry.key, draft)
    return () => { if (!editMode) setQuadratureMode(entry.key, false) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, entry.key])
  useEffect(() => {
    if (!cuePlaying) return
    let raf = 0
    const tick = () => {
      setPlayheadSeconds(cuePlayerRef.current?.getCurrentTime() ?? 0)
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [cuePlaying])

  useEffect(() => {
    // NOT setTab here: this runs again when the decision/stale flag changes, which is exactly what happens right after
    // answering a question (the plan was recalculated) - it used to throw the person out of "Dudas" back to "Corregir
    // cues" and hide the result line. The tab is chosen once per track, by the effect below.
    setDraft(initialDraftFor(entry))
    setAdjustPanelOpen(false)
    setCueTableOpen(false)
    setVocalChangesOpen(false)
    setPlayheadSeconds(0)
    setCuePlaying(false)
    setAudioMode('clip')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [entry.key, entry.decision.decided_at, entry.stale])

  // Picks whichever tab actually has something to do, but ONLY ONCE per track - not a live recomputation.
  // Answering the track's last question used to yank the view straight to "Corregir cues" the instant the count
  // hit 0, mid-answer, before the user asked for it; this only runs again when entry.key changes (a different track).
  useEffect(() => {
    setTab(view === 'revisar' && questionsPendingCount > 0 ? 'foco' : 'cues')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [entry.key])

  // Cleared only when the TRACK changes (same deps as this fetch): clearing it in the reset effect above, which also
  // runs when the decision changes, emptied the waveform on every approval with nothing to fetch it again.
  useEffect(() => {
    setThreeBand(null)
    if (!entry.inRekordbox) return
    let cancelled = false
    void reviewApi.waveform3Band(entry.key).then((res) => {
      if (!cancelled && res.ok) setThreeBand(toThreeBandWaveform(res.data))
    })
    return () => { cancelled = true }
  }, [entry.key, entry.inRekordbox])

  useEffect(() => {
    if (!entry.inRekordbox) return
    const t = setTimeout(() => void loadPreview(entry.key, draft), 350)
    return () => clearTimeout(t)
  }, [entry.key, entry.inRekordbox, draft, loadPreview])

  // A dropped drag keeps the blocks at their new place until the real preview of the new draft arrives (or 6 s pass).
  useEffect(() => { setGridShift((g) => (g && g.dropped ? null : g)) }, [preview])
  useEffect(() => {
    if (!gridShift?.dropped) return
    const t = setTimeout(() => setGridShift(null), 6000)
    return () => clearTimeout(t)
  }, [gridShift])
  const quadInfo = preview?.quadratureInfo ?? null
  const quadratures = preview?.quadratures ?? []
  const timelineEdit = editMode && preview && quadInfo ? {
    quadratures,
    info: quadInfo,
    bitsOf: (q: PreviewQuadrature) => q.stateBits,
    shift: gridShift,
    onPick: (q: PreviewQuadrature) => setEditing(q.quadrature),
  } : undefined
  const editingQuad = editMode && quadInfo && editing !== null ? quadratures.find((q) => q.quadrature === editing) ?? null : null

  // ---- "Dudas" (2026-11-13, contrato único - reemplaza por completo la versión mixedDoubts/melody/rhythm,
  // que dependía de endpoints ya retirados server-side). Lista simple de compás/frase/voz/conflictos de
  // cues de ESTE track (trackDudas, calculado más arriba), ordenada por tiempo real - sin color-picking,
  // sin índice de cuadratura: cada ítem ya trae su segundos + "Compás N · pulso M" reales
  // (review_questions_v1.open_dudas_questions()), y "Escuchar" salta ahí de verdad (seekToFlagTime, abajo).
  const dudasAnswering = dudas.answering

  const centerMs = preview ? firstCueMs(preview) : null
  const playheadMs = centerMs !== null ? cueClipStartSeconds(centerMs, REVIEW_CLIP_PAD_SECONDS, audioMode === 'full') * 1000 + playheadSeconds * 1000 : null
  const currentTimeSeconds = playheadMs !== null ? playheadMs / 1000 : centerMs !== null ? centerMs / 1000 : 0

  // Repositioning (drag/click on either waveform rail, "jump N pulsos") must never itself start playback - only
  // an explicit tap on Play should. seekTo always calls play(), which was fine back when the only way to reach it
  // was a single click meant as "jump there and listen", but dragging while paused (to just look around) started
  // audio the moment you released the drag. Keeps play() only when playback was already running (seek-while-
  // playing still tracks continuously, same as before); otherwise moves the position without touching play state.
  const seekPreservingPlayState = (seconds: number) => {
    if (cuePlaying) cuePlayerRef.current?.seekTo(seconds)
    else cuePlayerRef.current?.seekToSilent(seconds)
  }

  const handleJumpPulses = (delta: number) => {
    if (!preview || centerMs === null) return
    const target = jumpByPulses(preview.grid, playheadMs ?? centerMs, delta)
    if (target !== null) seekPreservingPlayState(audioMode === 'full' ? target / 1000 : target / 1000 - cueClipStartSeconds(centerMs))
  }

  // A cue flag's clickable time (e.g. "Posible confusión de melodía en 1:18") gives an ABSOLUTE position in the
  // whole track - almost always well outside the small "clip" fragment CueAudioPlayer plays by default (that one
  // only covers a few seconds around the first proposed cue). So this always switches to "full" first (same mode
  // "Escuchar completo" already offers by hand) and seeks once that mode has actually taken effect, rather than
  // assuming the switch is synchronous. Unlike seekPreservingPlayState, this ALWAYS plays - the whole point of a
  // "jump here" button is to listen, not just to reposition silently.
  const [pendingFlagSeek, setPendingFlagSeek] = useState<number | null>(null)
  useEffect(() => {
    if (pendingFlagSeek === null || audioMode !== 'full') return
    cuePlayerRef.current?.seekTo(pendingFlagSeek)
    setCuePlaying(true)
    setPendingFlagSeek(null)
  }, [pendingFlagSeek, audioMode])
  const seekToFlagTime = (absoluteSeconds: number) => {
    setAudioMode('full')
    setPendingFlagSeek(absoluteSeconds)
  }

  const rows = preview ? cueComparison(preview) : []
  // 2026-11-13 (contrato único, point 4): "Aprobar" ya no existe como concepto separado - este es el
  // ÚNICO botón de guardar, y lo que guarda siempre son los cue_overrides reales (hoy solo "Quitar").
  const approveLabel = 'Guardar cambios'
  const summary = changeSummary(preview)
  const noChangeConfirmed = !!preview && state.noChangeOk[entry.key] === preview.stateHash
  const blockedByNoChange = !!summary?.noChange && !noChangeConfirmed
  const pendingSave = state.saves[entry.key]
  const canApprove = canApproveEntry({ entry, writing: state.writing, blockedByNoChange })
  const confirmNoChange = (checked: boolean) => state.confirmNoChange(entry.key, checked && preview ? preview.stateHash : null)
  const th = { textAlign: 'left', fontWeight: 600, padding: '2px 6px', color: colors.textFaint } as const
  const td = { padding: '4px 6px', verticalAlign: 'top' } as const

  // Saved in the background: the button shows it at once, and nothing else on screen waits for the server.
  const handleApprove = () => {
    const note = summary ? changeText(summary) : ''
    void state.approve(entry.key, entry.name, draft, note)
  }
  const approveButton = (label: string) => (
    <>
      <ApproveButton label={label} canApprove={canApprove} blockedByNoChange={blockedByNoChange} saving={pendingSave?.status === 'saving'} onApprove={handleApprove} />
      {/* Never waits for the save: the result (or a failure) follows the track, and a failure shows at the top. */}
      {onNext && <button style={smallBtn} onClick={onNext} title="Pasar al track siguiente de la lista (no espera a que termine de guardar)">Siguiente track ▶</button>}
    </>
  )
  const approveStatus = (
    <ApproveStatus pending={pendingSave} saved={!!state.justSaved[entry.key]} onRetry={() => pendingSave && void state.approve(entry.key, entry.name, pendingSave.draft)} />
  )

  return (
    <div style={{ border: `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: 16, background: colors.card }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 10 }}>
        <div>
          <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 2 }}>{entry.name}</div>
          <div style={{ fontSize: 11, color: colors.textFaint, marginBottom: 10 }}>
            {entry.source === 'old' ? 'Biblioteca vieja' : entry.source === 'new' ? 'Biblioteca nueva' : 'Track de desarrollo'} · {decisionLabel(entry)} · {entry.proposedCues} cues propuestos
          </div>
        </div>
        <DeleteTrackDialog
          entryKey={entry.key}
          onDeleted={(key) => {
            state.removeEntry(key)
          }}
        />
      </div>

      <div style={{ display: 'flex', gap: 6, marginBottom: 12 }}>
        <button
          disabled={taskComplete}
          title={taskComplete ? 'Este track no tiene correcciones pendientes' : cueHasDoubts ? undefined : 'Sin dudas de cues para este track'}
          style={taskComplete ? smallBtnDisabled : tabBtnStyle(tab === 'cues', cueHasDoubts)}
          onClick={() => setTab('cues')}
        >
          Corregir cues
        </button>
        <button
          disabled={taskComplete}
          title={taskComplete ? 'Este track no tiene correcciones pendientes' : 'Recorré las dudas de voz, melodía y ritmo mezcladas, con el waveform enfocado en cada una'}
          style={taskComplete ? smallBtnDisabled : tabBtnStyle(tab === 'foco', questionsPendingCount > 0)}
          onClick={() => setTab('foco')}
        >
          Dudas{questionsPendingCount > 0 ? ` (${questionsPendingCount})` : ''}
        </button>
      </div>

      {taskComplete && (
        <div style={{ display: 'flex', gap: 8, padding: '10px 12px', borderRadius: 8, background: colors.goodWash, color: colors.good, fontSize: 12.5, marginBottom: 12, fontWeight: 600 }}>
          <Check size={14} style={{ flex: 'none', marginTop: 1 }} />
          Este track no tiene correcciones pendientes: ya está aprobado, sin dudas de cues ni de voz/melodía/ritmo.
        </div>
      )}

      {taskComplete ? null : (
      <div key={tab} className="pha-enter">
      {tab === 'foco' ? (
        <>
          {!entry.inRekordbox || !entry.hasGrid ? (
            <div style={{ fontSize: 12, color: colors.textDim }}>{entry.flags.find((f) => f.severity === 'blocker')?.reason_es}</div>
          ) : (
            <>
              {!preview && previewError && (
                <div style={{ display: 'flex', gap: 8, padding: '8px 10px', borderRadius: 8, background: colors.dangerWash, color: colors.danger, fontSize: 12, marginBottom: 10 }}>
                  <AlertTriangle size={14} style={{ flex: 'none', marginTop: 1 }} />
                  <span>No se pudo cargar el reproductor: {previewError}</span>
                </div>
              )}
              <CueAudioPlayer ref={cuePlayerRef} entryKey={entry.key} preview={preview} onTimeUpdate={setPlayheadSeconds} onPlayingChange={setCuePlaying} mode={audioMode} onModeChange={setAudioMode} editMode={false} onEditModeChange={() => {}} showEditToggle={false} />

              {/* 2026-11-13 (contrato único): "Dudas" nuevo - compás/frase/voz/conflictos de cues, en
                  lista simple ordenada por tiempo real (nunca índice de cuadratura). "Escuchar" salta el
                  reproductor de arriba a la posición real de cada una. Reemplaza por completo la versión
                  anterior (voz/melodía/ritmo mezclados con selector de color) - esos dos endpoints están
                  retirados server-side. */}
              {/* outside the question card on purpose: a successful "Corregí la grilla" closes its question (the card goes away) */}
              {entry.contentId && dudas.notices[entry.contentId] && (
                <div data-testid="dudas-result" style={{ fontSize: 12, color: colors.textDim, padding: '8px 10px', marginBottom: 10, borderRadius: 8, background: colors.accentWash }}>{dudas.notices[entry.contentId]}</div>
              )}
              {dudas.error ? (
                <div style={{ display: 'flex', gap: 8, padding: '8px 10px', borderRadius: 8, background: colors.dangerWash, color: colors.danger, fontSize: 12, marginBottom: 10 }}>
                  <AlertTriangle size={14} style={{ flex: 'none', marginTop: 1 }} />
                  <span>No se pudieron leer las preguntas: {dudas.error}</span>
                </div>
              ) : dudas.loading ? (
                <div style={{ fontSize: 12, color: colors.textFaint, padding: 14 }}>Cargando preguntas…</div>
              ) : trackDudas.length === 0 ? (
                <div style={{ fontSize: 12, color: colors.textFaint, padding: 14 }}>Este track no tiene dudas de compás, frase, voz ni conflictos de cues.</div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  {trackDudas.map((q) => {
                    const busy = dudasAnswering === q.id
                    return (
                      <div key={q.id} style={{ border: `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: 14, background: colors.card }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6, flexWrap: 'wrap' }}>
                          <span style={{ ...smallBtn, cursor: 'default', background: colors.accentWash, color: colors.text, pointerEvents: 'none' }}>{DUDA_KIND_LABEL[q.kind]}</span>
                          <span style={{ fontSize: 11, color: colors.textFaint }}>{q.barLabel}</span>
                          {q.seconds !== null && (
                            <button style={smallBtn} onClick={() => seekToFlagTime(q.seconds as number)}>Escuchar</button>
                          )}
                        </div>
                        <div style={{ fontSize: 12.5, color: colors.textDim, marginBottom: 10 }}>{q.message}</div>
                        {q.context && <div style={{ fontSize: 12, color: colors.textFaint, marginBottom: 10 }}>{q.context}</div>}
                        {q.kind === 'compas' && q.fixGridOption && (
                          <div style={{ marginBottom: 10 }}>
                            <div style={{ fontSize: 11.5, color: colors.textFaint, marginBottom: 6 }}>{q.fixGridOption.explanation}</div>
                            <button disabled={busy} style={busy ? buttonDisabled : smallBtn} onClick={() => void dudas.fixGrid(q)}>{q.fixGridOption.label}</button>
                          </div>
                        )}
                        {(q.kind === 'compas' || q.kind === 'frase') && (
                          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                            {(q.candidates ?? []).map((c, i) => (
                              <button
                                key={i}
                                disabled={busy}
                                style={busy ? buttonDisabled : smallBtn}
                                onClick={() => void (q.kind === 'compas'
                                  ? dudas.answerCompas(q, { bar_residue: c.bar_residue as number })
                                  : dudas.answerFrase(q, { phrase_residue: c.phrase_residue as number }))}
                              >
                                {c.label}
                              </button>
                            ))}
                          </div>
                        )}
                        {q.kind === 'voz' && (
                          <div style={{ display: 'flex', gap: 6 }}>
                            <button disabled={busy} style={busy ? buttonDisabled : smallBtn} onClick={() => void dudas.answerVoz(q, 'si')}>Sí hay voz</button>
                            <button disabled={busy} style={busy ? buttonDisabled : smallBtn} onClick={() => void dudas.answerVoz(q, 'no')}>No hay voz</button>
                          </div>
                        )}
                        {(dudas.optionsByKind[q.kind] ?? []).includes('no_se_puede') && (
                          <div style={{ marginTop: 8 }}>
                            <button disabled={busy} style={busy ? buttonDisabled : smallBtn} title="Cierra la pregunta y se queda con el valor conservador por defecto" onClick={() => void dudas.answerUnknown(q)}>No se puede saber</button>
                          </div>
                        )}
                        {busy && <div data-testid="dudas-busy" style={{ fontSize: 11.5, color: colors.textFaint, marginTop: 8 }}>Guardando y recalculando el tema… (la primera vez que se calcula un tema puede tardar un par de minutos)</div>}
                        {q.kind === 'cue_conflict' && (
                          <div style={{ fontSize: 11, color: colors.textFaint }}>Sin acción acá - escuchá y, si no estás de acuerdo con el plan nuevo, corregí el cue directamente en Rekordbox.</div>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </>
          )}
        </>
      ) : (
        <>
      {entry.stale && (
        <div style={{ display: 'flex', gap: 8, padding: '8px 10px', borderRadius: 8, background: colors.warnWash, color: colors.warn, fontSize: 12, marginBottom: 10 }}>
          <AlertTriangle size={14} style={{ flex: 'none', marginTop: 2 }} />
          <div>
            <div>Tu decisión quedó vieja porque cambió el análisis o la grilla de Rekordbox. No se aplica sola: decidí de nuevo contra los cues actuales.</div>
            {staleDecisionSummary(draftFromEntry(entry)) && (
              <div style={{ marginTop: 2, color: colors.textDim }}>Tu decisión anterior (solo de referencia, ya no vigente): {staleDecisionSummary(draftFromEntry(entry))}</div>
            )}
          </div>
        </div>
      )}

      {/* 2026-10-11 (minimalismo de "Corregir cues"): banderas de melodía/ritmo ya están en "Dudas" con su propio
          "Responder" - repetirlas acá con el mismo texto y el mismo botón era pura duplicación. Solo quedan las
          banderas que "Dudas" no cubre (fase, track viejo, sin cues, etc.), en una línea corta, sin viñetas ni
          párrafos - el motivo completo de cada una sigue en su `title` (tooltip), no fijo en pantalla. */}
      {chipsFor(entry).filter((c) => flagQuestionKind(c.code) === null).length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 10 }}>
          {chipsFor(entry).filter((c) => flagQuestionKind(c.code) === null).map((c) => (
            <Chip key={c.code} code={c.code} severity={c.severity} title={c.title} label={chipLabel(c, undefined)} />
          ))}
        </div>
      )}

      {!entry.inRekordbox || !entry.hasGrid ? (
        <div style={{ fontSize: 12, color: colors.textDim }}>{entry.flags.find((f) => f.severity === 'blocker')?.reason_es}</div>
      ) : (
        <>
          {!preview && previewError && (
            <div style={{ display: 'flex', gap: 8, padding: '8px 10px', borderRadius: 8, background: colors.dangerWash, color: colors.danger, fontSize: 12, marginBottom: 10 }}>
              <AlertTriangle size={14} style={{ flex: 'none', marginTop: 1 }} />
              <span>No se pudo cargar el reproductor: {previewError}</span>
            </div>
          )}
          <CueAudioPlayer ref={cuePlayerRef} entryKey={entry.key} preview={preview} onTimeUpdate={setPlayheadSeconds} onPlayingChange={setCuePlaying} mode={audioMode} onModeChange={setAudioMode} editMode={editMode} onEditModeChange={changeEditMode} />
          {editMode && preview && !quadInfo && (
            <div data-edit-unavailable style={{ fontSize: 11.5, color: colors.warn, marginBottom: 8 }}>
              {preview.quadratures === undefined ? 'Cargando las cuadraturas…' : 'Este tema no tiene guardado el análisis por cuadratura: no hay cuadraturas para editar.'}
            </div>
          )}
          <Timeline
            entryKey={entry.key}
            trackName={entry.name}
            preview={preview ?? ({ ...entry, after: [], proposal: [], grid: [], firstAudibleMs: null } as unknown as ReviewPreview)}
            draft={draft}
            selectedIndex={selected}
            waveform={null}
            threeBand={threeBand}
            currentTimeSeconds={currentTimeSeconds}
            triggerCenterMs={audioMode === 'full' ? centerMs : null}
            onSeek={centerMs !== null ? (ms) => seekPreservingPlayState(audioMode === 'full' ? ms / 1000 : ms / 1000 - cueClipStartSeconds(centerMs)) : undefined}
            onJumpPulses={handleJumpPulses}
            edit={timelineEdit}
          />
          {editingQuad && quadInfo && preview && (
            <QuadratureEditor
              inline
              quadrature={editingQuad}
              info={quadInfo}
              positionLabel={moveLabel(preview.grid, editingQuad.absolutePulse - 1, editingQuad.endPulse - editingQuad.absolutePulse)}
              colorHex={swatch}
              onClose={() => setEditing(null)}
            />
          )}

          {preview && preview.afterStatus !== 'OK' && <div style={{ fontSize: 11.5, color: colors.danger, marginBottom: 8 }}>Con estos cambios no se puede escribir: {preview.afterReasons.join('; ')}</div>}
          {preview && replacedCuesWarning(preview.manualCues) && <div style={{ fontSize: 11.5, color: colors.warn, fontWeight: 600, marginBottom: 8 }}>{replacedCuesWarning(preview.manualCues)}</div>}

          {preview && preview.vocalBefore && (() => {
            // "Cambió por tu respuesta de voz": what the vocal answers changed, cue by cue (before the answers -> now).
            const changes = vocalChangeDiff(preview.vocalBefore, preview.after)
            const neverWritten = preview.currentInRekordbox.length === 0
            const KIND: Record<VocalChangeKind, string> = { appeared: 'apareció', disappeared: 'desapareció', recolored: 'cambió de color', moved: 'se movió' }
            const pos = (c: PreviewCue) => [c.bar != null ? `Compás ${c.bar}` : null, c.absolutePulse != null ? `pulso ${c.absolutePulse}` : null].filter(Boolean).join(' · ') || formatMs(c.ms ?? c.simple_ms)
            const dot = (c: PreviewCue | null) => c && <span style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: swatch(c.color_label), margin: '0 4px', verticalAlign: -1 }} title={c.color_label ?? ''} />
            // Nothing to show when the vocal answers changed nothing - no reassurance text needed, just quiet.
            if (changes.length === 0 && preview.after.length > 0) return null
            return (
              <div style={{ marginBottom: 10 }}>
                <button style={{ ...smallBtn, display: 'flex', alignItems: 'center', gap: 4 }} onClick={() => setVocalChangesOpen((v) => !v)}>
                  {vocalChangesOpen ? <ChevronDown size={11} style={{ verticalAlign: -1 }} /> : <ChevronRight size={11} style={{ verticalAlign: -1 }} />}
                  Ver cambios ({changes.length}) — por tus respuestas de voz
                </button>
                {preview.after.length === 0 && <div style={{ marginTop: 6, color: colors.warn, fontWeight: 600, fontSize: 12 }}>Con tus respuestas este track se queda sin ningún cue propuesto.</div>}
                {vocalChangesOpen && (
                  <div style={{ marginTop: 6, padding: '10px 12px', background: colors.accentWash, border: `1px solid ${colors.accent}`, borderRadius: 8, fontSize: 12 }}>
                    <div style={{ ...grey, marginBottom: 6 }}>
                      {neverWritten
                        ? 'Este track todavía no tiene cues de PHA escritos en Rekordbox: acá se compara la propuesta de antes de tus respuestas con la de ahora.'
                        : 'Se compara la propuesta de antes de tus respuestas con la de ahora (lo que ya está escrito en Rekordbox se compara aparte).'}
                    </div>
                    {changes.map((ch, i) => (
                      <div key={i} style={{ marginBottom: 2 }}>
                        {ch.kind === 'moved' ? `${pos(ch.before as PreviewCue)} → ${pos(ch.after as PreviewCue)}` : pos((ch.after ?? ch.before) as PreviewCue)}: <b>{KIND[ch.kind]}</b>
                        {dot(ch.before)}{ch.before && ch.after ? '→' : ''}{dot(ch.after)}
                        {ch.kind === 'recolored' && <span style={grey}> ({ch.before?.color_label} → {ch.after?.color_label})</span>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )
          })()}

          <div style={{ marginBottom: 4 }}>
            {summary && summary.noChange && <NoChangeGuard entry={entry} noChangeConfirmed={noChangeConfirmed} onConfirm={confirmNoChange} />}
            {summary && !summary.noChange && <div style={{ ...grey, marginBottom: 8 }}>Con esta opción: {changeText(summary)}.</div>}
            <div style={{ fontSize: 15, fontWeight: 700, marginBottom: 8 }}>¿Está bien así?</div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
              {approveButton(approveLabel)}
              <button style={smallBtn} onClick={() => setAdjustPanelOpen(true)} title="Ver y quitar cues de este track, o volver a la propuesta">⋯ Cues</button>
            </div>
            {approveStatus}
          </div>

          {adjustPanelOpen && (
            <div
              role="complementary"
              aria-label="Cues del track"
              onClick={() => setAdjustPanelOpen(false)}
              style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.35)', zIndex: 900, display: 'flex', justifyContent: 'flex-end' }}
            >
              <div
                onClick={(e) => e.stopPropagation()}
                style={{ width: 'min(440px, 94vw)', height: '100%', background: colors.card, borderLeft: `1px solid ${colors.cardBorder}`, overflowY: 'auto', padding: 16, display: 'flex', flexDirection: 'column', gap: 4 }}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
                  <div style={{ fontSize: 14, fontWeight: 700 }}>Cues del track</div>
                  <button style={smallBtn} onClick={() => setAdjustPanelOpen(false)}>✕ Cerrar</button>
                </div>

                {preview && (
                  // 2026-10-11 (minimalismo de "Corregir cues"): este detalle técnico vivía fijo en la pantalla
                  // principal; movido acá porque es justo el dato que explica POR QUÉ elegir un pulso distinto
                  // arriba (compás 1 real vs. lo que cuenta el análisis), no algo que haga falta ver siempre.
                  <div style={{ fontSize: 11.5, color: colors.textDim, lineHeight: 1.7, marginBottom: 12, padding: '8px 10px', background: colors.inputBg, borderRadius: 8 }}>
                    <div>En la grilla de Rekordbox, el <b>compás 1</b> empieza en {formatMs(preview.bar1Ms)}.</div>
                    {phraseLabel(preview) && <div style={{ color: preview.phrase?.status === 'ALIGNED' ? colors.good : colors.warn, fontWeight: 600 }}>{phraseLabel(preview)}</div>}
                    {preview.firstAudible && <div>Primer sonido: <b>{barPulseLabel(preview.firstAudible.bar, preview.firstAudible.pulse)}</b> <span style={grey}>({formatMs(preview.firstAudible.ms)})</span></div>}
                  </div>
                )}

                <button style={{ ...smallBtn, marginBottom: 8 }} onClick={() => setCueTableOpen((v) => !v)}>
                  {cueTableOpen ? <ChevronDown size={11} style={{ verticalAlign: -1 }} /> : <ChevronRight size={11} style={{ verticalAlign: -1 }} />} Ajustar un cue en particular
                </button>
                {cueTableOpen && (
                  <table style={{ width: '100%', fontSize: 11.5, borderCollapse: 'collapse', marginBottom: 12 }}>
                    <thead>
                      <tr>
                        <th style={th}>#</th><th style={th}>Estado</th><th style={th}>Hoy en Rekordbox</th><th style={th}>Propuesta del análisis</th><th style={th}>Con tu elección</th><th style={th}>Corrimiento</th><th />
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((r) => {
                        const removed = r.after === null
                        return (
                          <tr key={r.index} onClick={() => setSelected(r.index)} style={{ cursor: 'pointer', background: selected === r.index ? colors.raised : 'transparent', opacity: removed ? 0.5 : 1, borderTop: `1px solid ${colors.rowDivider}` }}>
                            <td style={td}>{r.index + 1}</td>
                            <td style={td}><span style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: swatch(r.colorLabel), marginRight: 6 }} />{r.state}</td>
                            <td style={td}>{r.current}{r.currentMs !== null && <div style={grey}>{formatMs(r.currentMs)}</div>}</td>
                            <td style={td}>{r.analyzer}</td>
                            <td style={{ ...td, textDecoration: removed ? 'line-through' : 'none' }}>
                              {removed ? 'Quitado' : r.after}
                              {!removed && <div style={grey}>{formatMs(r.afterMs)} <span style={{ color: colors.warn }}>{cueOverrideLabel(draft, r.index)}</span></div>}
                            </td>
                            <td style={td}>{removed ? '' : shiftText(r.shift)}</td>
                            <td style={{ ...td, whiteSpace: 'nowrap' }}>
                              <button style={smallBtn} onClick={(e) => { e.stopPropagation(); setDraft(removed ? resetCue(draft, r.index) : toggleDeleteCue(draft, r.index)) }}>{removed ? 'Devolver' : 'Quitar'}</button>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                )}

                <button disabled={!entry.inRekordbox} style={entry.inRekordbox ? smallBtn : buttonDisabled} onClick={() => { setDraft(defaultDraft()); void state.restore(entry.key) }}>
                  Restaurar propuesta
                </button>
              </div>
            </div>
          )}
        </>
      )}

      <WriteBox entry={entry} state={state} dirty={dirty} />
        </>
      )}
      </div>
      )}
    </div>
  )
}

// ------------------------------------------------------------------ the section
/** The same list component serves two screens: "revisar" (only things the person has to answer) and "escribir" (what can be
 * written to Rekordbox: pending / approved). Splitting them is what keeps the review list to REAL doubts. */
export type ReviewView = 'revisar' | 'escribir'

export default function ReviewSection({ state, dudas, libraries, view = 'revisar' }: { state: ReviewState; dudas: DudasState; libraries?: LibraryState; view?: ReviewView }) {
  const sectionRef = useRef<HTMLDivElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const listMaxHeight = useAvailableListHeight(sectionRef, listRef)
  const [filter, setFilter] = useState<ReviewFilter>(view === 'revisar' ? 'TODOS' : 'PENDIENTES_ESCRIBIR')
  const [query, setQuery] = useState('')
  // 2026-10-11 (minimalismo): the library/playlist/reason chip rows below used to always sit between the header
  // and the list, pushing a selected track's own detail panel well past the fold on anything but a tall monitor -
  // collapsed by default now; the active picks stay visible on the toggle itself (see filterSummary below) so
  // closing it never hides WHAT you're looking at, only the picker.
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [playlist, setPlaylist] = useState<string>(ALL_GROUP)
  // PHA library (data/track_libraries.json, same data as the Library view). Applied BEFORE the playlist tab, so every
  // count and batch action below ("Escribir los N pendientes", reasons, writable) is scoped to the chosen library too.
  const [library, setLibrary] = useState<string>(ALL_LIBRARIES)
  // Multi-select "Eliminar/olvidar seleccionados": OFF by default, the list behaves exactly as always (a row's
  // own click opens it, no checkbox visible anywhere). "Seleccionar" turns select mode ON: a row's click now
  // toggles it into/out of the marked set instead of opening it (the touch itself IS the mark - no checkbox), and
  // the row is highlighted while marked. Independent of state.selectedKey (which track's detail panel is open),
  // so picking a batch never disturbs whatever you're currently reviewing. Turning select mode back off always
  // clears the selection - there's no way to see who's marked once the highlight goes away.
  const [selectMode, setSelectMode] = useState(false)
  const [selectedKeys, setSelectedKeys] = useState<Set<string>>(new Set())
  const [batchDialogOpen, setBatchDialogOpen] = useState(false)
  // "Escribir todos": the exact tracks about to be written, shown by name before anything is written (null = closed).
  const [writeConfirm, setWriteConfirm] = useState<ReviewEntry[] | null>(null)
  const toggleSelectMode = () => {
    setSelectMode((v) => !v)
    setSelectedKeys(new Set())
  }
  const { entries, groups } = state
  useEffect(() => setPlaylist(resolveInitialGroup(groups, loadPersistedPlaylistFilter())), [groups])
  const choosePlaylist = (id: string) => {
    setPlaylist(id)
    savePersistedPlaylistFilter(id === ALL_GROUP ? null : id)
  }
  const assignments = libraries?.assignments ?? {}
  const libraryList = libraries?.libraries ?? []
  const byLibrary = useMemo(() => filterByLibrary(entries, assignments, library), [entries, assignments, library])
  const libCounts = useMemo(() => libraryCounts(entries, assignments), [entries, assignments])
  const noLibrary = useMemo(() => unassignedCount(entries, assignments), [entries, assignments])
  const byPlaylist = useMemo(() => filterByGroup(byLibrary, playlist), [byLibrary, playlist])
  useEffect(() => {  // the chosen library was deleted in the Library view: back to every track, never an empty list
    if (library !== ALL_LIBRARIES && library !== UNASSIGNED_LIBRARY && !libraryList.some((l) => l.id === library)) setLibrary(ALL_LIBRARIES)
  }, [library, libraryList])
  // What the list SHOWS: approvals still being saved already count as approved (they leave «Con dudas» at once);
  // what gets WRITTEN (writable, below) keeps following the server's own eligibility only.
  const listed = useMemo(() => withPendingApprovals(byPlaylist, state.saves), [byPlaylist, state.saves])
  // ONE classification for the whole screen: what each track IS comes from its status and its open questions, never from
  // "whatever the other filters did not catch".
  const qi = useMemo(() => questionIndex(dudas.questions), [dudas.questions])
  const inCategory = (c: ReturnType<typeof categoryOf>) => listed.filter((e) => categoryOf(e, qi) === c).length
  // Until Dudas has loaded, a track that HAS questions would be counted as "al día": show "…" instead of a wrong number.
  const questionsReady = !dudas.loading && (Object.keys(dudas.optionsByKind).length > 0 || dudas.error !== null)
  const reviewCount = inCategory('duda')
  const kindCount = (k: string) => listed.filter((e) => openKinds(e, qi).some((x) => x === k)).length
  const visible = useMemo(() => filterEntries(listed, filter, query, qi), [listed, filter, query, qi])
  const selected = entries.find((e) => e.key === state.selectedKey) ?? null
  const selectedIndex = selected ? visible.findIndex((e) => e.key === selected.key) : -1
  // An approved track can leave the current filter: "next" is then whichever track slid into its place.
  const lastIndexRef = useRef(0)
  if (selectedIndex >= 0) lastIndexRef.current = selectedIndex
  const nextKey = (selectedIndex >= 0 ? visible[selectedIndex + 1] : visible[Math.min(lastIndexRef.current, visible.length - 1)])?.key ?? null
  const saveBlock = saveBlockReason(state.saves)
  const failedSaves = Object.entries(state.saves).filter(([, sv]) => sv.status === 'failed')
  const writable = batchWritable(byPlaylist)
  // Which tab the batch buttons act on: every count and action below is for the chosen playlist only.
  const scopeGroup = playlist === ALL_GROUP ? null : groups.find((g) => g.id === playlist) ?? null
  const scopeLibrary = library === UNASSIGNED_LIBRARY ? 'sin librería' : libraryList.find((l) => l.id === library)?.name ?? null
  const scopeLabel = (scopeGroup ? `«${groupLabel(scopeGroup)}»` : 'todas las playlists') + (scopeLibrary ? ` · librería «${scopeLibrary}»` : '')
  const FILTER_LABELS: Partial<Record<ReviewFilter, string>> = {
    TODOS: 'Con dudas', Q_compas: 'Compás', Q_frase: 'Frase', Q_voz: 'Voz', Q_cue_conflict: 'Conflicto de cue', PROCESO: 'Para procesar', ERRORES: 'Errores del sistema', AL_DIA: 'Al día',
    PENDIENTES_ESCRIBIR: 'Pendientes de escribir', APROBADOS: 'Aprobados', ESCRIBIBLES: 'Todos los escribibles',
  }
  // What shows next to "Filtros ▾" while the picker itself is collapsed - library and playlist only when not
  // "todas", the reason filter always (its own default, 'TODOS'/"Con dudas", is itself a real, non-trivial pick).
  const filterSummary = [
    scopeLibrary ? (library === UNASSIGNED_LIBRARY ? 'Sin librería' : scopeLibrary) : null,
    scopeGroup ? groupLabel(scopeGroup) : null,
    FILTER_LABELS[filter] ?? reasonLabel(filter),
  ].filter(Boolean).join(' · ')
  const filterBtn = (id: ReviewFilter, label: string, n: number, waitsForQuestions = false) => (
    <button key={id} onClick={() => setFilter(id)} style={{ ...smallBtn, ...(filter === id ? { background: colors.accent, color: colors.accentText } : {}) }}>
      {label} ({waitsForQuestions && !questionsReady ? '…' : n})
    </button>
  )

  return (
    <div ref={sectionRef} id={REVIEW_SECTION_ANCHOR_ID} style={{ marginBottom: 24, border: `1px solid ${colors.cardBorder}`, borderRadius: 12, padding: 16, background: colors.bg }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10, flexWrap: 'wrap' }}>
        <div style={{ fontWeight: 700, fontSize: 14 }}>
          {view === 'revisar' ? <>Para revisar <span style={{ color: colors.warn }}>({questionsReady ? reviewCount : '…'})</span></> : <>Escribir en Rekordbox <span style={{ color: colors.textFaint }}>({writable.length} pendientes)</span></>}
        </div>
        <span style={{ fontSize: 11, color: state.rekordboxOpen ? colors.warn : colors.textFaint }}>{state.rekordboxOpen ? 'Rekordbox está abierto: cerralo para escribir.' : 'Rekordbox cerrado'}</span>
        <button style={{ ...smallBtn, marginLeft: 'auto' }} onClick={() => void state.refresh()} disabled={state.loading}>
          <RefreshCw size={11} style={{ marginRight: 4, verticalAlign: -1 }} />{state.loading ? 'Actualizando…' : 'Actualizar'}
        </button>
        {view === 'escribir' && <button
          style={writable.length && !state.rekordboxOpen && !saveBlock ? { ...smallBtn, background: colors.dangerSolid, color: colors.accentText } : buttonDisabled}
          disabled={!writable.length || state.rekordboxOpen || state.writing || !!saveBlock}
          title={state.rekordboxOpen ? 'Cerrá Rekordbox para escribir.' : undefined}
          onClick={() => setWriteConfirm(writable)}
        >
          Escribir los {writable.length} pendientes de {scopeLabel}
        </button>}
        <button style={selectMode ? { ...smallBtn, background: colors.accent, color: colors.accentText } : smallBtn} onClick={toggleSelectMode}>
          {selectMode ? 'Cancelar selección' : 'Seleccionar'}
        </button>
        {selectMode && selectedKeys.size > 0 && (
          <button style={{ ...smallBtn, background: colors.dangerSolid, color: colors.accentText }} onClick={() => setBatchDialogOpen(true)}>
            Eliminar/olvidar seleccionados ({selectedKeys.size})
          </button>
        )}
      </div>
      {view === 'escribir' && (state.writing || state.rekordboxOpen || !writable.length || saveBlock) && (
        // Why "Escribir los N pendientes" can't be used right now - always visible, not only on hover.
        <div style={{ fontSize: 11.5, color: state.rekordboxOpen ? colors.warn : colors.textFaint, fontWeight: state.rekordboxOpen ? 600 : 400, marginBottom: 8 }}>
          {state.writing
            ? 'Escribiendo en Rekordbox…'
            : saveBlock
              ? saveBlock
            : state.rekordboxOpen
              ? 'Para escribir, cerrá Rekordbox (y su Agent, el ícono junto al reloj).'
              : `No hay tracks pendientes de escribir en ${scopeLabel}.`}
        </div>
      )}
      {failedSaves.map(([key, sv]) => (
        // Persistent on purpose: stays (whatever track is open) until retried successfully or closed by the user.
        <div key={key} role="alert" data-save-failed={key} style={{ display: 'flex', gap: 8, alignItems: 'flex-start', padding: '10px 12px', borderRadius: 8, background: colors.dangerWash, color: colors.danger, fontSize: 12.5, marginBottom: 8, lineHeight: 1.5 }}>
          <AlertTriangle size={15} style={{ flex: 'none', marginTop: 2 }} />
          <div style={{ flex: 1 }}>
            <b>No se guardó la aprobación de «{sv.name}».</b> {sv.message} Nada se escribió en Rekordbox. Mientras este aviso siga abierto, no se puede escribir en Rekordbox. Si lo cerrás, ese track queda como estaba antes de aprobarlo.
          </div>
          <button style={smallBtn} onClick={() => void state.approve(key, sv.name, sv.draft)}>Reintentar</button>
          <button style={smallBtn} onClick={() => state.dismissSave(key)}>Cerrar aviso</button>
        </div>
      ))}
      {/* 2026-10-11 (minimalismo): la elección de librería/playlist/filtro queda siempre visible acá (filterSummary),
          pero el picker en sí (tres filas de chips) solo se abre a pedido - antes estaba siempre desplegado,
          empujando el panel de detalle del track elegido bien debajo del borde visible en cualquier monitor que no
          fuera grande. */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8, flexWrap: 'wrap' }}>
        <button style={smallBtn} onClick={() => setFiltersOpen((v) => !v)} aria-expanded={filtersOpen}>
          {filtersOpen ? <ChevronDown size={11} style={{ verticalAlign: -1 }} /> : <ChevronRight size={11} style={{ verticalAlign: -1 }} />}
          {' '}Filtros{filterSummary ? ` (${filterSummary})` : ''}
        </button>
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Buscar…" style={{ marginLeft: 'auto', background: colors.inputBg, border: `1px solid ${colors.inputBorder}`, color: colors.text, borderRadius: 6, padding: '3px 8px', fontSize: 11 }} />
      </div>
      {filtersOpen && (
      <>
      {libraryList.length > 0 && (
        // PHA libraries (read-only here; created/assigned in the Library view). Same look as the playlist tabs below.
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginBottom: 8 }}>
          <span style={{ fontSize: 11, color: colors.textFaint }}>Librería PHA:</span>
          {[
            { id: ALL_LIBRARIES, label: 'Todas', n: null as number | null },
            ...libraryList.map((l) => ({ id: l.id, label: l.name, n: libCounts.get(l.id) ?? 0 })),
            ...(noLibrary > 0 ? [{ id: UNASSIGNED_LIBRARY, label: 'Sin librería', n: noLibrary }] : []),
          ].map((o) => (
            <button key={o.id} onClick={() => setLibrary(o.id)} style={{ ...smallBtn, ...(library === o.id ? { background: colors.accent, color: colors.accentText } : {}) }}>
              {o.label}{o.n === null ? '' : ` (${o.n})`}
            </button>
          ))}
        </div>
      )}
      {!state.playlistsAvailable && <div style={{ fontSize: 11, color: colors.textFaint, marginBottom: 8 }}>Cerrá Rekordbox para ver las playlists de Rekordbox (por ahora solo se agrupa por descargas sin importar).</div>}
      {state.unreadableContextsCount > 0 && (
        // docs/PENDIENTES.md: never a silent fallback - a global count on top of each affected track's own
        // "No se pudo leer el análisis" chip, so the problem is visible even before opening any one track.
        <div data-unreadable-contexts-banner style={{ display: 'flex', gap: 8, padding: '8px 10px', borderRadius: 8, background: colors.warnWash, color: colors.warn, fontSize: 12, fontWeight: 600, marginBottom: 8 }}>
          <AlertTriangle size={14} style={{ flex: 'none', marginTop: 1 }} />
          <span>
            No se pudo leer el análisis de {state.unreadableContextsCount} {state.unreadableContextsCount === 1 ? 'tema' : 'temas'}: {state.unreadableContextsCount === 1 ? 'muestra' : 'muestran'} cues guardadas, sin tus respuestas ni la regla actual.
            Filtrá por «{reasonLabel('CONTEXT_UNREADABLE')}» para verlos.
          </span>
        </div>
      )}
      {(state.melodyPendingCount > 0 || state.rhythmBandsPendingCount > 0) && (
        // 2026-10-05: the chained Melody/other-bands auto-analysis stages are not guaranteed to succeed (torch/CFP
        // worker, HPSS over three bands) - this banner makes a failed attempt visible, never confused with "sin
        // melodía" (which has no flag at all, by design).
        <div data-evidence-pending-banner style={{ display: 'flex', gap: 8, padding: '8px 10px', borderRadius: 8, background: colors.warnWash, color: colors.warn, fontSize: 12, fontWeight: 600, marginBottom: 8 }}>
          <AlertTriangle size={14} style={{ flex: 'none', marginTop: 1 }} />
          <span>
            {state.melodyPendingCount > 0 && (
              <>Falló el análisis automático de Melodía en {state.melodyPendingCount} {state.melodyPendingCount === 1 ? 'tema' : 'temas'} (filtrá por «{reasonLabel('MELODY_PENDING')}»). </>
            )}
            {state.rhythmBandsPendingCount > 0 && (
              <>Falló el análisis automático de bandas de percusión en {state.rhythmBandsPendingCount} {state.rhythmBandsPendingCount === 1 ? 'tema' : 'temas'} (filtrá por «{reasonLabel('RHYTHM_BANDS_PENDING')}»). </>
            )}
            Podés reintentar re-analizando esos temas.
          </span>
        </div>
      )}
      {groups.length > 0 && (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 }}>
          <button onClick={() => choosePlaylist(ALL_GROUP)} style={{ ...smallBtn, ...(playlist === ALL_GROUP ? { background: colors.accent, color: colors.accentText } : {}) }}>Todas</button>
          {groups.map((g) => (
            <button key={g.id} onClick={() => choosePlaylist(g.id)} title={groupLabel(g)} style={{ ...smallBtn, ...(playlist === g.id ? { background: colors.accent, color: colors.accentText } : {}) }}>
              {groupLabel(g)} ({g.total})
            </button>
          ))}
        </div>
      )}
      </>
      )}
      {state.error && <div style={{ color: colors.danger, fontSize: 12, marginBottom: 8 }}>{state.error}</div>}
      {state.notice && <div style={{ color: colors.textDim, fontSize: 12, marginBottom: 8 }}>{state.notice}</div>}
      {state.lastWrite && state.lastWrite.keys.length > 1 && <WriteResult result={state.lastWrite} />}

      {filtersOpen && (
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', margin: '8px 0' }}>
        {view === 'revisar' ? (
          <>
            {filterBtn('TODOS', 'Con dudas', reviewCount, true)}
            {(['compas', 'frase', 'voz', 'cue_conflict'] as const).map((k) => filterBtn(`Q_${k}`, DUDA_KIND_LABEL[k], kindCount(k), true))}
            {filterBtn('PROCESO', 'Para procesar', inCategory('proceso'), true)}
            {filterBtn('ERRORES', 'Errores del sistema', inCategory('error'))}
            {filterBtn('AL_DIA', 'Al día', inCategory('al_dia'), true)}
          </>
        ) : (
          <>
            {filterBtn('PENDIENTES_ESCRIBIR', 'Pendientes de escribir', writable.length)}
            {filterBtn('APROBADOS', 'Aprobados', filterEntries(listed, 'APROBADOS', '', qi).length)}
            {filterBtn('ESCRIBIBLES', 'Todos los escribibles', filterEntries(listed, 'ESCRIBIBLES', '', qi).length)}
          </>
        )}
      </div>
      )}

      {/* The list was capped at a hardcoded maxHeight:520 regardless of how much real screen space was actually
          available below it - left a visibly empty gap under the list's own border on a taller window (per a
          screenshot with the empty area marked). listMaxHeight (useAvailableListHeight) measures the real gap to
          the bottom of the window instead of guessing a fixed number, while keeping a fixed height (not stretched
          to match the detail pane - the list keeps its own scrollbar/overflowY:auto and doesn't resize just
          because a different track's detail happens to be taller or shorter). */}
      <div style={{ display: 'flex', gap: 16, alignItems: 'flex-start' }}>
        <div ref={listRef} style={{ width: 380, flex: 'none', maxHeight: listMaxHeight, overflowY: 'auto', border: `1px solid ${colors.cardBorder}`, borderRadius: 8 }}>
          {visible.length === 0 && state.loading && (
            <div style={{ padding: 12 }}>
              <SkeletonRows rows={7} height={44} gap={6} />
            </div>
          )}
          {visible.length === 0 && !state.loading && <div style={{ padding: 14, fontSize: 12, color: colors.textFaint }}>No hay tracks en este filtro.</div>}
          {visible.map((e) => {
            const marked = selectMode && selectedKeys.has(e.key)
            const openHere = !selectMode && e.key === state.selectedKey
            return (
              <button
                key={e.key}
                onClick={() => (selectMode ? setSelectedKeys((s) => toggleKeySelection(s, e.key)) : state.select(e.key))}
                style={{
                  display: 'block', width: '100%', textAlign: 'left', padding: '9px 12px', border: 'none',
                  borderBottom: `1px solid ${colors.rowDivider}`, borderLeft: `2px solid ${marked || openHere ? colors.accent : 'transparent'}`,
                  background: marked ? colors.accentWash : openHere ? colors.card : 'transparent',
                  color: colors.text, fontFamily: 'inherit', cursor: 'pointer',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                  <div style={{ fontSize: 12, fontWeight: 700, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{e.name}</div>
                </div>
                <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginTop: 4, alignItems: 'center' }}>
                  {chipsFor(e).map((c) => <Chip key={c.code} code={c.code} severity={c.severity} title={c.title} label={chipLabel(c, undefined)} />)}
                  <span style={{ fontSize: 10, color: colors.textFaint, marginLeft: 'auto' }} title={staleApprovalNote(e) ?? undefined}>
                    {view === 'escribir' ? `${decisionLabel(e)}${staleApprovalNote(e) ? ` (${staleApprovalNote(e)})` : ''} · ` : ''}{e.proposedCues} cues
                  </span>
                  {view === 'escribir' && <WriteMarkPill entry={e} />}
                  {view === 'revisar' && categoryOf(e, qi) === 'proceso' && (
                    <span
                      role="button" tabIndex={0} title="Sacar este track de PHA (si no lo querés acá)"
                      style={{ ...smallBtn, fontSize: 10, padding: '1px 6px' }}
                      onClick={(ev) => { ev.stopPropagation(); setSelectedKeys(new Set([e.key])); setBatchDialogOpen(true) }}
                      onKeyDown={(ev) => { if (ev.key === 'Enter') { ev.stopPropagation(); setSelectedKeys(new Set([e.key])); setBatchDialogOpen(true) } }}
                    >Olvidar</span>
                  )}
                </div>
              </button>
            )
          })}
        </div>
        {/* 2026-10-11 (minimalismo): same listMaxHeight the list itself uses (real space to the bottom of the
            window, from this row's own top) - a track with many flags/suggestions no longer stretches the whole
            PAGE taller; only this panel scrolls, same as the list beside it already did. */}
        <div style={{ flex: 1, minWidth: 0, maxHeight: listMaxHeight, overflowY: 'auto' }}>
          {selected ? <ReviewDetail key={selected.key} entry={selected} state={state} dudas={dudas} view={view} onNext={nextKey ? () => state.select(nextKey) : undefined} /> : <div style={{ fontSize: 12, color: colors.textFaint, padding: 14 }}>Elegí un track de la lista para ver sus cues, corregirlos y aprobarlos.</div>}
        </div>
      </div>

      {batchDialogOpen && (
        <BatchDeleteDialog
          keys={[...selectedKeys]}
          entries={entries}
          rekordboxOpen={state.rekordboxOpen}
          onClose={() => setBatchDialogOpen(false)}
          onDone={(removed) => {
            state.removeEntries(removed)
            setSelectedKeys((s) => {
              const next = new Set(s)
              for (const k of removed) next.delete(k)
              return next
            })
          }}
        />
      )}
      {writeConfirm && (
        <WriteConfirmDialog
          tracks={writeConfirm}
          scope={scopeLabel}
          onCancel={() => setWriteConfirm(null)}
          onConfirm={() => { const keys = writeConfirm.map((e) => e.key); setWriteConfirm(null); void state.writeKeys(keys) }}
        />
      )}
    </div>
  )
}

// ------------------------------------------------------------------ selected-track actions inside Prepare's pipeline panel
export function TrackReviewActions({ entry, state }: { entry: ReviewEntry | undefined; state: ReviewState }) {
  if (!entry) {
    return <div style={{ fontSize: 10.5, color: colors.textFaint, lineHeight: 1.5 }}>Este track no está conectado a Rekordbox (solo datos de ejemplo), así que no se puede aprobar ni escribir.</div>
  }
  const quick = entry.summary.auto_eligible && entry.decision.status === 'pending' && entry.inRekordbox
  const ws = writeState({ entry, rekordboxOpen: state.rekordboxOpen, dirty: false, preview: state.previews[entry.key] ?? null, writing: state.writing, saveBlock: saveBlockReason(state.saves), ...noChangeFlags(state, entry.key, state.previews[entry.key] ?? null) })
  return (
    <>
      <button
        disabled={!quick}
        style={quick ? buttonPrimary : buttonDisabled}
        onClick={() => void state.save(entry.key, defaultDraft())}
      >
        Aprobar
      </button>
      {!quick && <div style={{ fontSize: 10.5, color: colors.textFaint }}>{entry.decision.status !== 'pending' ? `${decisionLabel(entry)}.` : entry.flags.length ? 'Tiene dudas: revisalo en «Para revisar».' : ''}</div>}
      <button onClick={() => state.select(entry.key)} style={smallBtn}>Abrir en «Para revisar»</button>
      <button disabled={!ws.enabled} style={ws.enabled ? { ...buttonPrimary, background: colors.dangerSolid } : buttonDisabled} onClick={() => void state.writeKeys([entry.key])}>
        Escribir en Rekordbox
      </button>
      {ws.reason && <div style={{ fontSize: 10.5, color: colors.textFaint, lineHeight: 1.5 }}>{ws.reason}</div>}
      {replacedCuesWarning(state.previews[entry.key]?.manualCues ?? entry.manualCues) && <div style={{ fontSize: 10.5, color: colors.warn, fontWeight: 600, lineHeight: 1.5 }}>{replacedCuesWarning(state.previews[entry.key]?.manualCues ?? entry.manualCues)}</div>}
      {oldCuesStayWarning(state.previews[entry.key] ?? null) && <div style={{ fontSize: 10.5, color: colors.warn, fontWeight: 600, lineHeight: 1.5 }}>{oldCuesStayWarning(state.previews[entry.key] ?? null)}</div>}
    </>
  )
}
