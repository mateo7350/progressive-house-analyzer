// "Para revisar" - the section of Prepare where the user approves or corrects
// the Memory Cues the app is not sure about, and (only after that) writes them
// to Rekordbox. All decisions and writes go through /api/rekordbox-review/*;
// this file only renders state and forwards the user's intent. Approvals are
// persisted server-side (data/review_decisions), never only in React state.
import { forwardRef, useCallback, useContext, useEffect, useImperativeHandle, useMemo, useRef, useState, type PointerEvent } from 'react'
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
import VocalTab, { type VocalState } from './VocalSection'
import QuadratureEditor from './QuadratureEditor'
import {
  bitsWithStaged, colorPickSteps, moveLabel, pulsesForDrag, pulsesLabel, quadratureAtMs, quadratureSpans, shiftGridDraft,
  type GridShift, type PreviewQuadrature, type QuadratureInfo,
} from './editModeLogic'
import { pendingCountByContentId, type QuestionKind } from './vocalLogic'
import { runPhaAnalysis } from './phaAnalysis'
import {
  NO_CHANGE_MESSAGE, REVIEW_CLIP_PAD_SECONDS, REVIEW_SECTION_ANCHOR_ID, audibleMarker, barPulseLabel, batchWritable, canApproveEntry, cdjDetailDragMs, cdjDetailMsAtX, changeSummary, changeText, chipLabel, chipsFor, cleanPending, countByReason, hasCueDoubts,
  cueClipDuration, cueClipStartSeconds, cueClipUrl, cueComparison, cueMarkers, cueOverrideLabel, cueSectionSpans, decisionLabel, defaultDraft, draftFromEntry,
  draftToPayload, filterEntries, firstCueMs, formatMs, globalShiftText, gridMarkers, hasCorrections, isDirty, jumpByPulses, moveCue, hasDoubts, needsReview, overviewMsAtFrac, withPendingApprovals, phaseSentence, phraseLabel, reasonLabel, resetCue, triggerMarker,
  setPhase, shiftAll, shiftText, startHereDraft, oldCuesStayWarning, replacedCuesWarning, saveBlockReason, suggestedCueTrim, vocalChangeDiff, type PreviewCue, type VocalChangeKind, toggleDeleteCue, toggleKeySelection, toThreeBandWaveform, writeState,
  type DecisionData, type PendingSave, type PlaylistGroup, type ReviewEntry, type ReviewFilter, type ReviewPreview, type ThreeBandWaveform, type WaveformMarker, type WaveformPeaks,
  ALL_LIBRARIES, UNASSIGNED_LIBRARY, filterByLibrary, libraryCounts, unassignedCount,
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
  approveClean: () => Promise<void>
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
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [selectedKey, setSelectedKey] = useState<string | null>(null)
  const [previews, setPreviews] = useState<Record<string, ReviewPreview>>({})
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
      return null
    }
    setPreviews((p) => ({ ...p, [key]: res.data }))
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

  const approveClean = useCallback(async () => {
    const res = await reviewApi.approveClean()
    setNotice(res.ok ? `Aprobaste ${res.data.approved} tracks sin dudas.` : res.message)
    await refresh()
  }, [refresh])

  const writeKeys = useCallback(async (keys: string[]) => {
    // Last line of defence, whatever button called this: never write while an approval is saving or failed to save.
    const blocked = saveBlockReason(savesRef.current)
    if (blocked) return setNotice(blocked)
    setWriting(true)
    setNotice(null)
    try {
      let hashes: Record<string, string> = {}
      if (keys.length === 1 && previews[keys[0]]?.stateHash) hashes[keys[0]] = previews[keys[0]].stateHash as string
      else {
        const batch = await reviewApi.previewBatch(keys)
        if (!batch.ok) return setNotice(batch.message)
        const bad = batch.data.tracks.find((t) => !t.eligible || !t.stateHash)
        if (bad) return setNotice(`No se escribió nada: ${bad.name}: ${bad.eligibilityReason || 'no se puede escribir'}`)
        hashes = Object.fromEntries(batch.data.tracks.map((t) => [t.key, t.stateHash as string]))
      }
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

  return { entries, groups, playlistsAvailable, rekordboxOpen, unreadableContextsCount, melodyPendingCount, rhythmBandsPendingCount, loading, error, notice, selectedKey, select: setSelectedKey, refresh, previews, loadPreview, setQuadratureMode, save, approve, saves, dismissSave, justSaved, restore, approveClean, writeKeys, writing, lastWrite, noChangeOk, confirmNoChange, removeEntry, removeEntries }
}

// ------------------------------------------------------------------ small pieces
const chipColors = { blocker: { bg: colors.dangerWash, fg: colors.danger }, review: { bg: colors.warnWash, fg: colors.warn } }

function Chip({ code, severity, title, label }: { code: string; severity: 'blocker' | 'review'; title: string; label?: string }) {
  const c = chipColors[severity]
  return (
    <span title={title} style={{ fontSize: 10, fontWeight: 700, padding: '2px 7px', borderRadius: 999, background: c.bg, color: c.fg, whiteSpace: 'nowrap' }}>
      {label ?? reasonLabel(code)}
    </span>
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
  const allOk = result.readback.every((r) => r.ok) && result.integrity === 'ok' && result.othersUnchanged && result.persisted?.ok === true
  return (
    <div style={{ marginTop: 8, padding: '8px 10px', borderRadius: 8, background: allOk ? colors.goodWash : colors.dangerWash, fontSize: 11, lineHeight: 1.6, color: colors.text }}>
      <div style={{ fontWeight: 700, color: allOk ? colors.good : colors.danger }}>{allOk ? 'Escrito y verificado' : 'Verificación fallida'}</div>
      <div>
        {result.tracksWritten} escritos · {result.tracksUnchanged} sin cambios · {result.cuesVerified} cues verificados
      </div>
      <div>Lectura posterior: cada cue en un beat de Rekordbox y en el compás decidido · integridad de la base: {result.integrity} · el resto de la base: {result.othersUnchanged ? 'sin cambios' : 'CAMBIÓ'}</div>
      <div>Guardado en disco: {result.persisted?.ok ? `confirmado (leído desde un proceso nuevo, archivo ${result.persisted.file_changed ? 'modificado' : 'sin cambios: nada que reescribir'})` : 'NO confirmado'}</div>
      <div style={{ color: colors.textFaint, wordBreak: 'break-all' }}>Copia de seguridad: {result.backup}</div>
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

/** "Editar cuadraturas": what the two rails need while that mode is on. Absent = the rails behave as always. */
interface TimelineEdit {
  quadratures: PreviewQuadrature[]
  info: QuadratureInfo
  /** A quadrature's bits with the colours picked and not applied yet on top. */
  bitsOf: (q: PreviewQuadrature) => string
  /** The grid being dragged (``dropped`` false) or just dropped and waiting for the real preview; null = at rest. */
  shift: { n: number; quadrature: number; result: GridShift | null; dropped: boolean } | null
  onDrag: (n: number, q: PreviewQuadrature) => void
  onDrop: () => void
  onPick: (q: PreviewQuadrature) => void
}
// Block opacity per rail: at rest, the originals while dragging (dim), and the blocks at their new place.
const EDIT_OPACITY = { detail: { rest: 0.26, dim: 0.07, ghost: 0.36 }, overview: { rest: 0.6, dim: 0.18, ghost: 0.8 } } as const
const EDIT_CLICK_SLOP_PX = 4

function Timeline({ entryKey, trackName, preview, draft, selectedIndex, waveform, threeBand, currentTimeSeconds, triggerCenterMs, onSeek, onJumpPulses, edit }: {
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
}) {
  const real = useMemo(() => toRealTrackWaveform(entryKey, trackName, threeBand, waveform), [entryKey, trackName, threeBand, waveform])
  const source = useMemo(() => silentWaveformSource(real.meta.durationSeconds || 1), [real])
  const durationMs = real.meta.durationSeconds * 1000

  // while the grid is being dragged, the bar accents follow the phase the drop would leave
  const shownPhase = edit?.shift?.result ? edit.shift.result.draft.phase_offset_beats : draft.phase_offset_beats
  const gridMks = useMemo(() => gridMarkers(preview.grid, shownPhase, currentTimeSeconds), [preview.grid, shownPhase, currentTimeSeconds])
  const cueMks = useMemo(() => cueMarkers(preview.after, swatch, selectedIndex), [preview.after, selectedIndex])
  // Each cue's section as a translucent block over the waveform (display only - no click/drag on it yet).
  const sectionSpans = useMemo(() => cueSectionSpans(preview.after, swatch, durationMs > 0 ? durationMs : null), [preview.after, durationMs])
  const audibleMks = useMemo(() => audibleMarker(preview.firstAudibleMs, colors.warn), [preview.firstAudibleMs])
  const triggerMks = useMemo(() => triggerMarker(triggerCenterMs, colors.accent), [triggerCenterMs])
  // CDJWaveform draws its own white playhead BEFORE the markers, so a bar accent (or cue) at the same x covered it
  // completely. The same white line again as the LAST marker keeps "where the audio is now" on top of everything.
  const positionMks = useMemo(() => [{ timeSeconds: currentTimeSeconds, label: '', color: '#ffffff', style: 'solid' as const, glow: 4 }], [currentTimeSeconds])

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
    const n = pulsesForDrag(preview.grid, d.ms, deltaSeconds)
    if (n !== d.n) {
      d.n = n
      edit.onDrag(n, d.quad)
    }
  }
  const editRelease = () => {
    const d = editDragRef.current
    editDragRef.current = null
    if (!d || !edit) return
    if (d.moved) edit.onDrop()
    else edit.onPick(d.quad)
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
    } else editRelease()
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
          <b>Editando cuadraturas.</b> Cada bloque es una cuadratura con su color. Tocá un bloque para cambiarle el color; mantené apretado y arrastrá para correr TODA la grilla del tema, de a pulsos. Para moverte por el audio usá la barra del reproductor.
        </div>
      ) : (
      <div style={{ ...grey, marginBottom: 4 }}>
        Forma de onda real, estilo Rekordbox: arriba, zoom con la grilla de compás/pulso (acento = línea brillante y sólida, pulso normal = tenue y punteada); abajo, el track completo. Los cues muestran su color de Rekordbox. Tocá cualquiera de los dos carriles para saltar el reproductor ahí.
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
            <div style={{ ...grey, padding: '5px 0' }}>Al arrastrar, acá se ve cuántos pulsos se corre la grilla.</div>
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
          currentTimeSeconds={currentTimeSeconds}
          beatTimes={preview.grid.map(([ms]) => ms / 1000)}
          phraseSegments={[]}
          mode="threeBand"
          pxPerSecond={CDJ_PX_PER_SECOND}
          playheadRatio={CDJ_PLAYHEAD_RATIO}
          markers={[...gridMks, ...shownCueMks, ...audibleMks, ...triggerMks, ...positionMks]}
          spans={editSpans ? editSpans.detail : sectionSpans}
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
          spans={editSpans ? editSpans.overview : undefined}
        />
      </div>
      <div style={{ ...grey, marginTop: 3, display: 'flex', gap: 14, flexWrap: 'wrap' }}>
        {focus && <span style={{ color: colors.text }}>Cue {(focus.index ?? 0) + 1}: {barPulseLabel((preview.after.find((c) => c.index === selectedIndex) ?? focus).bar, (preview.after.find((c) => c.index === selectedIndex) ?? focus).pulse)} <span style={grey}>({formatMs(focus.ms ?? focus.simple_ms)})</span></span>}
        {preview.firstAudibleMs !== null && <span style={{ color: colors.warn }}>Línea punteada naranja: primer sonido audible</span>}
        {triggerCenterMs !== null && <span style={{ color: colors.accent }}>Línea punteada de acento: el primer cue propuesto (tu punto de referencia)</span>}
      </div>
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
}>(
  function CueAudioPlayer({ entryKey, preview, onTimeUpdate, onPlayingChange, mode, onModeChange, editMode, onEditModeChange }, handleRef) {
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
          <button
            data-edit-toggle
            title={editMode ? 'Salir del modo edición: los carriles vuelven a mover el reproductor' : 'Ver cada cuadratura con su color, cambiarle el color con un toque y correr toda la grilla arrastrando'}
            style={editMode ? { ...smallBtn, background: colors.accent, color: colors.accentText } : smallBtn}
            onClick={() => onEditModeChange(!editMode)}
          >
            {editMode ? 'Salir de editar cuadraturas' : 'Editar cuadraturas'}
          </button>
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
function ReviewDetail({ entry, state, vocal, melody, rhythm, onNext }: { entry: ReviewEntry; state: ReviewState; vocal: VocalState; melody?: VocalState; rhythm?: VocalState; onNext?: () => void }) {
  // Two tabs: this track's cue corrections (unchanged, everything below), and its "Preguntas" (voice, melody and
  // rhythm doubts - VocalTab) - previously a whole separate, standalone, cross-track section; now scoped to this track.
  const [tab, setTab] = useState<'cues' | 'vocals'>('cues')
  const vocalPendingCount = useMemo(() => (entry.contentId ? pendingCountByContentId(vocal.questions).get(entry.contentId) ?? 0 : 0), [vocal.questions, entry.contentId])
  const otherPendingCount = useMemo(() => {
    if (!entry.contentId) return 0
    return [melody, rhythm].reduce((n, s) => n + (s ? pendingCountByContentId(s.questions).get(entry.contentId as string) ?? 0 : 0), 0)
  }, [melody, rhythm, entry.contentId])
  const questionsPendingCount = vocalPendingCount + otherPendingCount
  const cueHasDoubts = hasCueDoubts(entry)
  // The track is genuinely done - nothing left in either tab - only once it's actually been approved/written, not
  // merely "no flags right now": a track with 0 open questions and 0 cue flags but still decision.status==='pending'
  // still has one real action left (approve it), so "Corregir cues" stays the right place to be, not a dead end.
  const taskComplete = !cueHasDoubts && questionsPendingCount === 0 && !entry.stale && entry.decision.status !== 'pending'
  // "Reanalizar" (NO_CUES): the real per-track pipeline, --force so it doesn't just replay the same cached (empty)
  // result. Re-fetches the whole review list on success so the new plan (source:'new', with real cues, per the
  // backend dedupe in review_api.py's _base_plans) replaces the stale old one instead of appearing alongside it.
  const [reanalyzing, setReanalyzing] = useState(false)
  const [reanalyzeStage, setReanalyzeStage] = useState<string | null>(null)
  const [reanalyzeError, setReanalyzeError] = useState<string | null>(null)
  const handleReanalyze = async () => {
    setReanalyzing(true)
    setReanalyzeStage('starting')
    setReanalyzeError(null)
    try {
      await runPhaAnalysis({ audioPath: entry.path, force: true, label: entry.name }, setReanalyzeStage)
      await state.refresh()
    } catch (err) {
      setReanalyzeError(err instanceof Error ? err.message : String(err))
    } finally {
      setReanalyzing(false)
      setReanalyzeStage(null)
    }
  }
  const [draft, setDraft] = useState<DecisionData>(() => draftFromEntry(entry))
  const [selected, setSelected] = useState<number | null>(null)
  // Redesign: collapsed by default (motivo + línea de tiempo + "¿Está bien así?"); "No, ajustar" expands the
  // single-phase-selector adjust section; the per-cue table stays hidden behind its own link even inside that.
  const [adjusting, setAdjusting] = useState(false)
  const [cueTableOpen, setCueTableOpen] = useState(false)
  const preview = state.previews[entry.key] ?? null
  const saved = useMemo(() => draftFromEntry(entry), [entry])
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
    setTab('cues') // instant default while the vocal fetch (below) is still deciding
    setDraft(draftFromEntry(entry))
    setAdjusting(false)
    setCueTableOpen(false)
    setPlayheadSeconds(0)
    setCuePlaying(false)
    setAudioMode('clip')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [entry.key, entry.decision.decided_at, entry.stale])

  // Picks whichever tab actually has something to do, but ONLY ONCE per track (when VocalState's fetch has
  // settled) - not a live recomputation. Answering the track's last vocal question used to yank the view straight
  // to "Corregir cues" the instant vocalPendingCount hit 0, mid-answer, before the user asked for it; this only
  // runs again when entry.key changes (a different track) or vocal.loading flips false->true->false (a fresh
  // fetch), never merely because the count changed underneath an already-open tab.
  useEffect(() => {
    if (vocal.loading) return
    setTab(!cueHasDoubts && questionsPendingCount > 0 ? 'vocals' : 'cues')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [entry.key, vocal.loading])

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
  // After the global "Aplicar" sends the marked colours, the cues of this track may have changed: fetch them again.
  const questionStates: Partial<Record<QuestionKind, VocalState>> = { vocal, melody, rhythm }
  const applyingAnswers = [vocal, melody, rhythm].some((s) => s?.applying)
  const wasApplying = useRef(false)
  useEffect(() => {
    if (wasApplying.current && !applyingAnswers && editMode) void state.refresh().then(() => loadPreview(entry.key, draft))
    wasApplying.current = applyingAnswers
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [applyingAnswers])
  const quadInfo = preview?.quadratureInfo ?? null
  const quadratures = preview?.quadratures ?? []
  const stagedOf = (kind: QuestionKind, id: string) => questionStates[kind]?.staged.get(id)
  const timelineEdit = editMode && preview && quadInfo ? {
    quadratures,
    info: quadInfo,
    bitsOf: (q: PreviewQuadrature) => bitsWithStaged(q, quadInfo, stagedOf),
    shift: gridShift,
    onDrag: (n: number, q: PreviewQuadrature) => setGridShift({ n, quadrature: q.quadrature, result: shiftGridDraft(draft, preview, n), dropped: false }),
    onDrop: () => {
      if (!gridShift || gridShift.n === 0 || !gridShift.result) return setGridShift(null)
      setDraft(gridShift.result.draft)
      setGridShift({ ...gridShift, dropped: true })
    },
    onPick: (q: PreviewQuadrature) => setEditing(q.quadrature),
  } : undefined
  const editingQuad = editMode && quadInfo && editing !== null ? quadratures.find((q) => q.quadrature === editing) ?? null : null
  const pickColor = (q: PreviewQuadrature, bits: string) => {
    if (!quadInfo) return
    for (const step of colorPickSteps(q, quadInfo, bits) ?? []) questionStates[step.kind]?.stageQuadrature(step.id, quadInfo.contentId, q.quadrature, step.respuesta)
  }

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

  const rows = preview ? cueComparison(preview) : []
  // OVER_LIMIT trim suggestion (never auto-applied) - recomputed from preview.after every render, so it shrinks
  // on its own as the user accepts a suggestion or removes a cue by hand, with no extra sync logic.
  const trimSuggestions = preview ? suggestedCueTrim(preview.after) : []
  const phase = draft.phase_offset_beats
  const approveLabel = hasCorrections(draft) ? 'Guardar corrección y aprobar' : 'Aprobar'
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
            if (entry.contentId) vocal.removeTrack(entry.contentId)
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
          title={taskComplete ? 'Este track no tiene correcciones pendientes' : questionsPendingCount > 0 ? undefined : 'Sin preguntas pendientes para este track'}
          style={taskComplete ? smallBtnDisabled : tabBtnStyle(tab === 'vocals', questionsPendingCount > 0)}
          onClick={() => setTab('vocals')}
        >
          Preguntas{questionsPendingCount > 0 ? ` (${questionsPendingCount})` : ''}
        </button>
      </div>

      {taskComplete && (
        <div style={{ display: 'flex', gap: 8, padding: '10px 12px', borderRadius: 8, background: colors.goodWash, color: colors.good, fontSize: 12.5, marginBottom: 12, fontWeight: 600 }}>
          <Check size={14} style={{ flex: 'none', marginTop: 1 }} />
          Este track no tiene correcciones pendientes: ya está aprobado, sin dudas de cues ni preguntas abiertas.
        </div>
      )}

      {taskComplete ? null : (
      <div key={tab} className="pha-enter">
      {tab === 'vocals' ? (
        <VocalTab vocal={vocal} melody={melody} rhythm={rhythm} review={state} entry={entry} />
      ) : (
        <>
      {entry.stale && (
        <div style={{ display: 'flex', gap: 8, padding: '8px 10px', borderRadius: 8, background: colors.warnWash, color: colors.warn, fontSize: 12, marginBottom: 10 }}>
          <AlertTriangle size={14} style={{ flex: 'none', marginTop: 2 }} />
          <span>Tu decisión quedó vieja porque cambió el análisis o la grilla de Rekordbox. No se borró: revisala y aprobala de nuevo para poder escribir.</span>
        </div>
      )}

      <ul style={{ margin: '0 0 12px', paddingLeft: 18, fontSize: 12, lineHeight: 1.6, color: colors.textDim }}>
        {entry.flags.length === 0 && <li>Sin dudas: el análisis y Rekordbox coinciden.</li>}
        {chipsFor(entry).map((c) => <li key={c.code}><b style={{ color: chipColors[c.severity].fg }}>{chipLabel(c, vocalPendingCount)}:</b> {c.title}</li>)}
      </ul>

      {entry.flags.some((f) => f.code === 'NO_CUES') && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12, flexWrap: 'wrap' }}>
          <button disabled={reanalyzing} style={reanalyzing ? buttonDisabled : { ...buttonPrimary, padding: '4px 12px', fontSize: 11.5 }} onClick={() => void handleReanalyze()}>
            {reanalyzing ? `Reanalizando… (${reanalyzeStage ?? 'starting'})` : 'Reanalizar este track'}
          </button>
          <span style={{ fontSize: 10.5, color: colors.textFaint }}>El análisis no encontró ninguna transición en todo el track - correr el análisis moderno de nuevo puede dar un resultado distinto.</span>
          {reanalyzeError && <div style={{ fontSize: 10.5, color: colors.danger, width: '100%' }}>{reanalyzeError}</div>}
        </div>
      )}

      {!entry.inRekordbox || !entry.hasGrid ? (
        <div style={{ fontSize: 12, color: colors.textDim }}>{entry.flags.find((f) => f.severity === 'blocker')?.reason_es}</div>
      ) : (
        <>
          {preview && (
            <div style={{ fontSize: 11.5, color: colors.textDim, lineHeight: 1.7, marginBottom: 10, padding: '8px 10px', background: colors.inputBg, borderRadius: 8 }}>
              <div>En la grilla de Rekordbox, el <b>compás 1</b> empieza en {formatMs(preview.bar1Ms)}.</div>
              {phraseLabel(preview) && <div style={{ color: preview.phrase?.status === 'ALIGNED' ? colors.good : colors.warn, fontWeight: 600 }}>{phraseLabel(preview)}</div>}
              {preview.firstAudible && <div>Primer sonido: <b>{barPulseLabel(preview.firstAudible.bar, preview.firstAudible.pulse)}</b> <span style={grey}>({formatMs(preview.firstAudible.ms)})</span></div>}
              {preview.analyzerBeat1 && <div>El análisis cuenta su primer pulso en: <b>{barPulseLabel(preview.analyzerBeat1.bar, preview.analyzerBeat1.pulse)}</b> <span style={grey}>({formatMs(preview.analyzerBeat1.ms)})</span></div>}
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
              quadrature={editingQuad}
              info={quadInfo}
              bits={bitsWithStaged(editingQuad, quadInfo, stagedOf)}
              positionLabel={moveLabel(preview.grid, editingQuad.absolutePulse - 1, editingQuad.endPulse - editingQuad.absolutePulse)}
              colorHex={swatch}
              locked={applyingAnswers}
              onPick={(bits) => pickColor(editingQuad, bits)}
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
            return (
              <div style={{ marginBottom: 10, padding: '10px 12px', background: colors.accentWash, border: `1px solid ${colors.accent}`, borderRadius: 8, fontSize: 12 }}>
                <div style={{ fontWeight: 700, marginBottom: 4 }}>Cambios por tus respuestas de voz: antes {preview.vocalBefore.length} cues → ahora {preview.after.length}</div>
                <div style={{ ...grey, marginBottom: 6 }}>
                  {neverWritten
                    ? 'Este track todavía no tiene cues de PHA escritos en Rekordbox: acá se compara la propuesta de antes de tus respuestas con la de ahora.'
                    : 'Se compara la propuesta de antes de tus respuestas con la de ahora (lo que ya está escrito en Rekordbox se compara aparte).'}
                </div>
                {changes.length === 0 && <div>Tus respuestas no cambiaron la posición ni el color de ningún cue.</div>}
                {changes.map((ch, i) => (
                  <div key={i} style={{ marginBottom: 2 }}>
                    {ch.kind === 'moved' ? `${pos(ch.before as PreviewCue)} → ${pos(ch.after as PreviewCue)}` : pos((ch.after ?? ch.before) as PreviewCue)}: <b>{KIND[ch.kind]}</b>
                    {dot(ch.before)}{ch.before && ch.after ? '→' : ''}{dot(ch.after)}
                    {ch.kind === 'recolored' && <span style={grey}> ({ch.before?.color_label} → {ch.after?.color_label})</span>}
                  </div>
                ))}
                {preview.after.length === 0 && <div style={{ marginTop: 6, color: colors.warn, fontWeight: 600 }}>Con tus respuestas este track se queda sin ningún cue propuesto.</div>}
              </div>
            )
          })()}

          {preview && trimSuggestions.length > 0 && (
            <div style={{ marginBottom: 10, padding: '10px 12px', background: colors.warnWash, border: `1px solid ${colors.warn}`, borderRadius: 8 }}>
              <div style={{ fontWeight: 700, fontSize: 12, marginBottom: 6, color: colors.warn }}>
                Se proponen {preview.after.length} cues y Rekordbox admite 10 — sugerencia para bajar a 10:
              </div>
              {trimSuggestions.map((s) => {
                const c = preview.after.find((x) => x.index === s.index)
                // "Compás N" is already counted from bar 1 of the track; pairing it with the cyclic 1..4 pulse
                // (barPulseLabel's usual meaning elsewhere) would print "pulso 1" for nearly every cue here, since
                // Memory Cues are always snapped to a downbeat - not useful for telling suggestions apart. Uses
                // absolutePulse instead: the pulse counted from the very first pulse of the track, never resetting.
                const cueLabel = [
                  c?.quadrature != null ? `Cuadratura ${c.quadrature}` : null,
                  c?.bar != null ? `Compás ${c.bar}` : null,
                  c?.absolutePulse != null ? `pulso ${c.absolutePulse}` : null,
                ]
                  .filter(Boolean)
                  .join(' · ')
                return (
                  <div key={s.index} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '3px 0', fontSize: 11.5 }}>
                    <span style={{ width: 9, height: 9, borderRadius: '50%', flex: 'none', background: swatch(c?.color_label ?? null) }} />
                    <span>
                      <b style={{ color: colors.text }}>{cueLabel || '—'}</b>
                      <span style={{ color: colors.textDim }}> — {s.reasonEs}</span>
                    </span>
                    <button style={{ ...smallBtn, marginLeft: 'auto' }} onClick={() => setDraft(toggleDeleteCue(draft, s.index))}>
                      Quitar este cue
                    </button>
                  </div>
                )
              })}
              <button
                style={{ ...smallBtn, marginTop: 6 }}
                onClick={() => setDraft(trimSuggestions.reduce((d, s) => toggleDeleteCue(d, s.index), draft))}
              >
                Aceptar todas las sugerencias ({trimSuggestions.length})
              </button>
            </div>
          )}

          {!adjusting && (
            <div style={{ marginBottom: 4 }}>
              {summary && summary.noChange && <NoChangeGuard entry={entry} noChangeConfirmed={noChangeConfirmed} onConfirm={confirmNoChange} />}
              {summary && !summary.noChange && <div style={{ ...grey, marginBottom: 8 }}>Con esta opción: {changeText(summary)}.</div>}
              <div style={{ fontSize: 15, fontWeight: 700, marginBottom: 8 }}>¿Está bien así?</div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
                {approveButton('Sí, está bien')}
                <button style={smallBtn} onClick={() => setAdjusting(true)}>No, ajustar</button>
              </div>
              {approveStatus}
            </div>
          )}

          {adjusting && (
            <div style={{ marginBottom: 4 }}>
              <button style={{ ...smallBtn, marginBottom: 10 }} onClick={() => setAdjusting(false)}>‹ Ocultar ajustes</button>

              <div style={{ marginBottom: 12 }}>
                <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 4 }}>¿Dónde empieza el compás de verdad?</div>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 4 }}>
                  {[0, 1, 2, 3].map((k) => (
                    <button key={k} title={phaseSentence(k)} style={{ ...smallBtn, ...(phase === k ? { background: colors.accent, color: colors.accentText } : {}) }} onClick={() => setDraft(setPhase(draft, k))}>
                      Pulso {k + 1}
                    </button>
                  ))}
                </div>
                <div style={{ fontSize: 11.5, color: colors.textDim }}>
                  {phaseSentence(phase)} Cada cue SE MUEVE al pulso {phase + 1} más cercano de la grilla de Rekordbox - esto es lo que resuelve "cuál pulso es el compás real" cuando el análisis y Rekordbox no coinciden. La línea de tiempo de arriba muestra la vista previa al toque.
                  {phase !== saved.phase_offset_beats && <span style={{ color: colors.warn }}> (Guardada: pulso {saved.phase_offset_beats + 1}. Tocá Aprobar para guardar el cambio.)</span>}
                </div>
              </div>

              <div style={{ marginBottom: 12 }}>
                <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 2 }}>Ajuste fino adicional: correr todos los cues <span style={{ fontWeight: 400, color: colors.textDim }}>({globalShiftText(draft.global_shift)})</span></div>
                <div style={{ ...grey, marginBottom: 4 }}>
                  Esto es DISTINTO del pulso de arriba: no elige cuál pulso es el compás real, sino que corre TODO el resultado ya resuelto por esa elección un poco más - por ejemplo, si el análisis cuenta los compases bien alineado en pulso pero desfasado un compás entero o medio compás de más. Usalo solo si, después de elegir el pulso correcto arriba, hace falta correr todo un poco más - no es otra forma de elegir la fase, es una corrección aparte que se suma encima.
                </div>
                <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                  <button
                    style={smallBtn}
                    disabled={!preview || playheadMs === null}
                    title="Llevá el reproductor a donde arranca de verdad la música y tocá acá: corre todos los cues los compases necesarios (lo mismo que ±1 compás, sin tantear)"
                    onClick={() => { const r = preview && playheadMs !== null ? startHereDraft(draft, preview, playheadMs) : null; if (r) setDraft(r.draft) }}
                  >Empieza acá (posición del reproductor)</button>
                  <button style={smallBtn} onClick={() => setDraft(shiftAll(draft, 'bars', -1))}>− 1 compás</button>
                  <button style={smallBtn} onClick={() => setDraft(shiftAll(draft, 'bars', 1))}>+ 1 compás</button>
                  <button style={smallBtn} onClick={() => setDraft(shiftAll(draft, 'beats', -2))}>− 2 pulsos</button>
                  <button style={smallBtn} onClick={() => setDraft(shiftAll(draft, 'beats', -1))}>− 1 pulso</button>
                  <button style={smallBtn} onClick={() => setDraft(shiftAll(draft, 'beats', 1))}>+ 1 pulso</button>
                  <button style={smallBtn} onClick={() => setDraft(shiftAll(draft, 'beats', 2))}>+ 2 pulsos</button>
                  <button style={smallBtn} disabled={!draft.global_shift.bars && !draft.global_shift.beats} onClick={() => setDraft({ ...draft, global_shift: { bars: 0, beats: 0 } })}>Sin corrimiento</button>
                </div>
              </div>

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
                            <button style={smallBtn} onClick={(e) => { e.stopPropagation(); setDraft(moveCue(draft, r.index, -1)) }}>◀ 1 compás</button>{' '}
                            <button style={smallBtn} onClick={(e) => { e.stopPropagation(); setDraft(moveCue(draft, r.index, 1)) }}>1 compás ▶</button>{' '}
                            <button style={smallBtn} onClick={(e) => { e.stopPropagation(); setDraft(removed ? resetCue(draft, r.index) : toggleDeleteCue(draft, r.index)) }}>{removed ? 'Devolver' : 'Quitar'}</button>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              )}

              {summary && summary.noChange && <NoChangeGuard entry={entry} noChangeConfirmed={noChangeConfirmed} onConfirm={confirmNoChange} />}
              {summary && !summary.noChange && <div style={{ ...grey, marginBottom: 8 }}>Con esta opción: {changeText(summary)}.</div>}
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
                {approveButton(approveLabel)}
                <button disabled={!entry.inRekordbox} style={entry.inRekordbox ? smallBtn : buttonDisabled} onClick={() => { setDraft(defaultDraft()); void state.restore(entry.key) }}>
                  Restaurar propuesta
                </button>
              </div>
              {approveStatus}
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
export default function ReviewSection({ state, vocal, melody, rhythm, libraries }: { state: ReviewState; vocal: VocalState; melody?: VocalState; rhythm?: VocalState; libraries?: LibraryState }) {
  const sectionRef = useRef<HTMLDivElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const listMaxHeight = useAvailableListHeight(sectionRef, listRef)
  const [filter, setFilter] = useState<ReviewFilter>('TODOS')
  const [query, setQuery] = useState('')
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
  const questionStates = [vocal, melody, rhythm].filter((s): s is VocalState => !!s)
  const stagedTotal = questionStates.reduce((n, s) => n + s.staged.size, 0)
  const applyingState = questionStates.find((s) => s.applying) ?? null
  const anyApplying = applyingState !== null
  const applyAllStaged = async () => {
    for (const s of questionStates) if (s.staged.size > 0) await s.applyStaged()
  }
  const vocalPendingByContentId = useMemo(() => pendingCountByContentId(vocal.questions), [vocal.questions])
  // How many of THIS track's vocal answers are marked (staged, not yet applied) - for the small "N marcadas"
  // badge on each row in the list below, so you can tell which tracks you already went through without opening
  // them, even after leaving and coming back. Purely additive to the existing row layout/chips.
  const vocalStagedByContentId = useMemo(() => {
    const map = new Map<string, number>()
    if (vocal.staged.size === 0) return map
    for (const q of vocal.questions) {
      if (!vocal.staged.has(q.id)) continue
      map.set(q.contentId, (map.get(q.contentId) ?? 0) + 1)
    }
    return map
  }, [vocal.questions, vocal.staged])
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
  const reviewCount = listed.filter(needsReview).length
  const visible = useMemo(() => filterEntries(listed, filter, query), [listed, filter, query])
  const selected = entries.find((e) => e.key === state.selectedKey) ?? null
  const selectedIndex = selected ? visible.findIndex((e) => e.key === selected.key) : -1
  // An approved track can leave the current filter: "next" is then whichever track slid into its place.
  const lastIndexRef = useRef(0)
  if (selectedIndex >= 0) lastIndexRef.current = selectedIndex
  const nextKey = (selectedIndex >= 0 ? visible[selectedIndex + 1] : visible[Math.min(lastIndexRef.current, visible.length - 1)])?.key ?? null
  const saveBlock = saveBlockReason(state.saves)
  const failedSaves = Object.entries(state.saves).filter(([, sv]) => sv.status === 'failed')
  const reasons = countByReason(byPlaylist)
  // The server's approve_clean approves every clean pending track of the WHOLE library (not only this tab): the
  // button and its warning count exactly that set.
  const clean = cleanPending(entries)
  const writable = batchWritable(byPlaylist)
  // Which tab the batch buttons act on: every count and action below is for the chosen playlist only.
  const scopeGroup = playlist === ALL_GROUP ? null : groups.find((g) => g.id === playlist) ?? null
  const scopeLibrary = library === UNASSIGNED_LIBRARY ? 'sin librería' : libraryList.find((l) => l.id === library)?.name ?? null
  const scopeLabel = (scopeGroup ? `«${groupLabel(scopeGroup)}»` : 'todas las playlists') + (scopeLibrary ? ` · librería «${scopeLibrary}»` : '')
  const filterBtn = (id: ReviewFilter, label: string, n: number) => (
    <button key={id} onClick={() => setFilter(id)} style={{ ...smallBtn, ...(filter === id ? { background: colors.accent, color: colors.accentText } : {}) }}>
      {label} ({n})
    </button>
  )

  return (
    <div ref={sectionRef} id={REVIEW_SECTION_ANCHOR_ID} style={{ marginBottom: 24, border: `1px solid ${colors.cardBorder}`, borderRadius: 12, padding: 16, background: colors.bg }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10, flexWrap: 'wrap' }}>
        <div style={{ fontWeight: 700, fontSize: 14 }}>Para revisar <span style={{ color: colors.warn }}>({reviewCount})</span></div>
        <span style={{ fontSize: 11, color: state.rekordboxOpen ? colors.warn : colors.textFaint }}>{state.rekordboxOpen ? 'Rekordbox está abierto: cerralo para escribir.' : 'Rekordbox cerrado'}</span>
        <button style={{ ...smallBtn, marginLeft: 'auto' }} onClick={() => void state.refresh()} disabled={state.loading}>
          <RefreshCw size={11} style={{ marginRight: 4, verticalAlign: -1 }} />{state.loading ? 'Actualizando…' : 'Actualizar'}
        </button>
        {/* GLOBAL across every track, not just the one currently open - respuestas de voz marcadas ("Guardar
            respuesta" en la pestaña Vocales) de cualquier track se acumulan en vocal.staged (useVocalState, una
            sola instancia para todo Prepare) hasta que se aplican todas juntas acá, de una sola vez. */}
        {stagedTotal > 0 && (
          // One global "Aplicar" for the answers marked in every kind (voice, melody, rhythm); voice-only keeps its
          // exact old label. Kinds are sent one after another, each with its own sequential applyStaged().
          <button style={anyApplying ? buttonDisabled : { ...smallBtn, background: colors.accent, color: colors.accentText }} disabled={anyApplying} onClick={() => void applyAllStaged()}>
            {anyApplying ? <LoaderCircle size={11} className="pha-spin" style={{ marginRight: 4, verticalAlign: -1 }} /> : null}
            {anyApplying && applyingState?.applyProgress
              ? `Aplicando… (${applyingState.applyProgress.done}/${applyingState.applyProgress.total})`
              : stagedTotal === vocal.staged.size
                ? `Aplicar ${vocal.staged.size} ${vocal.staged.size === 1 ? 'respuesta de voz' : 'respuestas de voz'}`
                : `Aplicar ${stagedTotal} ${stagedTotal === 1 ? 'respuesta' : 'respuestas'}`}
          </button>
        )}
        <button
          style={clean.length ? smallBtn : buttonDisabled}
          disabled={!clean.length}
          onClick={() => window.confirm(
            `Vas a aprobar ${clean.length} tracks sin dudas de TODA la biblioteca (no solo de esta playlist).\n\n` +
            'Esto puede incluir tracks que nunca abriste para revisar uno por uno. Aprobar no escribe nada en Rekordbox: ' +
            'después vas a ver la lista con los nombres antes de escribir.\n\n¿Aprobarlos?',
          ) && void state.approveClean()}
        >Aprobar los {clean.length} sin dudas de toda la biblioteca</button>
        <button
          style={writable.length && !state.rekordboxOpen && !saveBlock ? { ...smallBtn, background: colors.dangerSolid, color: colors.accentText } : buttonDisabled}
          disabled={!writable.length || state.rekordboxOpen || state.writing || !!saveBlock}
          title={state.rekordboxOpen ? 'Cerrá Rekordbox para escribir.' : undefined}
          onClick={() => setWriteConfirm(writable)}
        >
          Escribir los {writable.length} pendientes de {scopeLabel}
        </button>
        <button style={selectMode ? { ...smallBtn, background: colors.accent, color: colors.accentText } : smallBtn} onClick={toggleSelectMode}>
          {selectMode ? 'Cancelar selección' : 'Seleccionar'}
        </button>
        {selectMode && selectedKeys.size > 0 && (
          <button style={{ ...smallBtn, background: colors.dangerSolid, color: colors.accentText }} onClick={() => setBatchDialogOpen(true)}>
            Eliminar/olvidar seleccionados ({selectedKeys.size})
          </button>
        )}
      </div>
      {(state.writing || state.rekordboxOpen || !writable.length || saveBlock) && (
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
      {state.error && <div style={{ color: colors.danger, fontSize: 12, marginBottom: 8 }}>{state.error}</div>}
      {state.notice && <div style={{ color: colors.textDim, fontSize: 12, marginBottom: 8 }}>{state.notice}</div>}
      {state.lastWrite && state.lastWrite.keys.length > 1 && <WriteResult result={state.lastWrite} />}

      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', margin: '8px 0' }}>
        {filterBtn('TODOS', 'Con dudas', reviewCount)}
        {reasons.map((r) => filterBtn(r.code, reasonLabel(r.code), r.count))}
        {filterBtn('VIEJAS', 'Decisión vieja', entries.filter((e) => e.stale).length)}
        {filterBtn('APROBADOS', 'Aprobados (escritos o no)', listed.filter((e) => e.decision.status !== 'pending' && !e.stale).length)}
        {filterBtn('PENDIENTES_ESCRIBIR', 'Pendientes de escribir', writable.length)}
        {filterBtn('SIN_DUDAS', 'Sin dudas', entries.filter((e) => !hasDoubts(e)).length)}
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Buscar…" style={{ marginLeft: 'auto', background: colors.inputBg, border: `1px solid ${colors.inputBorder}`, color: colors.text, borderRadius: 6, padding: '3px 8px', fontSize: 11 }} />
      </div>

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
                  {e.contentId && (vocalStagedByContentId.get(e.contentId) ?? 0) > 0 && (
                    <span
                      title="Respuestas de voz marcadas en este track, todavía sin aplicar"
                      style={{ flex: 'none', fontSize: 9.5, fontWeight: 700, padding: '1px 6px', borderRadius: 999, background: colors.accent, color: colors.accentText }}
                    >
                      {vocalStagedByContentId.get(e.contentId)} marcada{(vocalStagedByContentId.get(e.contentId) ?? 0) === 1 ? '' : 's'}
                    </span>
                  )}
                </div>
                <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginTop: 4, alignItems: 'center' }}>
                  {chipsFor(e).map((c) => <Chip key={c.code} code={c.code} severity={c.severity} title={c.title} label={chipLabel(c, e.contentId ? vocalPendingByContentId.get(e.contentId) : undefined)} />)}
                  <span style={{ fontSize: 10, color: e.stale ? colors.warn : colors.textFaint, marginLeft: 'auto' }}>{decisionLabel(e)} · {e.proposedCues} cues</span>
                  <WriteMarkPill entry={e} />
                </div>
              </button>
            )
          })}
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          {selected ? <ReviewDetail key={selected.key} entry={selected} state={state} vocal={vocal} melody={melody} rhythm={rhythm} onNext={nextKey ? () => state.select(nextKey) : undefined} /> : <div style={{ fontSize: 12, color: colors.textFaint, padding: 14 }}>Elegí un track de la lista para ver sus cues, corregirlos y aprobarlos.</div>}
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
