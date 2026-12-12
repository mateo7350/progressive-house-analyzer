// LIBRARY - the tracks PHA knows, organised by Rekordbox's own playlists (read-only, also with Rekordbox open), with a
// detail panel of its own. The same review.entries Preparar uses (one shared useReviewState(), from AppShell.tsx).
// PHA's old user-made libraries are not shown any more (mate, 2026-12-12); their data and commands stay in the backend.
import { artistLabel, isMissingArtist, trackLabel } from '../app/trackLabel'
import { useEffect, useMemo, useState, type ReactNode, type CSSProperties } from 'react'
import { SECTIONS_LABEL, sectionsOf, type SectionsState } from './librarySections'
import { Plus, X } from 'lucide-react'
import { colors, inputStyle, buttonPrimary, buttonSmall, buttonDisabled, cardStyle, pageContentStyle, segmentedItem, pillStyle, REKORDBOX_COLOR_HEX } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import { normalizePath, questionIndex, splitArtistTitle } from '../prepare/reviewLogic'
import type { DudasState, ReviewState } from '../prepare/ReviewSection'
import { libraryStatus, PENDING_SELECTION, railItems, tracksOf, unknownInPlaylist, type LibraryStatus, type PlaylistSelection } from './libraryPlaylists'
import PlaylistRail from './PlaylistRail'
import TrackDetail from './TrackDetail'
import { registryKey, unanalyzedImportsWhileReady, resolveEligibleRegistryIds, unanalyzedLegend } from './libraryUnanalyzedLogic'
import { readLocalAudioTags } from './localWavTags'
import LoadingIndicator, { LoadingErrorNotice } from '../app/LoadingIndicator'
import { SkeletonRows } from '../app/LoadingSkeleton'
import PreviewWaveform from '../discover/PreviewWaveform'
import { apiFetchJson, apiTry } from '../api/client'
import { AddLocalFilesSchema, CheckAnalyzedSchema, QueueAddSchema, RemovePreviewResponseSchema, RemoveResultSchema, SendPlanSchema, SendReportSchema, TrackListSchema, WaveformEnvelopeSchema, type SendAction, type TrackSummary } from '../api/phaSchemas'

const smallBtn = buttonSmall

const th: CSSProperties = { padding: '10px 12px', fontWeight: 700, letterSpacing: '0.04em', whiteSpace: 'nowrap' }
const td: CSSProperties = { padding: '10px 12px', verticalAlign: 'middle' }
const tdSecondary: CSSProperties = { ...td, color: colors.textFaint, fontSize: 12 }

// Hover highlight is a global CSS rule (motion.css's `tbody tr:hover`). A click opens the track's detail panel (or, in
// selection mode, toggles it); rows with nothing to open keep the default cursor and say why in a tooltip.
function LibraryRow({ children, onClick, clickable, title, selected }: { children: ReactNode; onClick?: () => void; clickable: boolean; title?: string; selected?: boolean }) {
  return (
    <tr onClick={onClick} title={title} aria-selected={selected} style={{ borderBottom: `1px solid ${colors.rowDivider}`, cursor: clickable ? 'pointer' : 'default', background: selected ? colors.accentWash : undefined }}>
      {children}
    </tr>
  )
}

const TONE: Record<LibraryStatus['tone'], { background: string; color: string }> = {
  danger: { background: colors.dangerWash, color: colors.danger },
  warn: { background: colors.warnWash, color: colors.warn },
  good: { background: colors.goodWash, color: colors.good },
  neutral: { background: colors.inputBg, color: colors.textDim },
}

function StatusPill({ status }: { status: LibraryStatus }) {
  if (status.label === '—') return <span style={{ color: colors.textFaint }}>—</span>
  return <span style={{ fontSize: 10.5, fontWeight: 700, padding: '2px 8px', borderRadius: 999, whiteSpace: 'nowrap', ...TONE[status.tone] }}>{status.label}</span>
}

// 2026-10-07 (Discover "Fase 1" point 4): where a Discover-imported track stands in the (future, not yet
// implemented) "Enviar a Rekordbox" flow - null (no chip at all) for any track that never went through Discover's
// import ("importado" must never be confused with "este track no tiene este dato"). Only 'imported' can occur
// today; the other two values exist in the Registry schema already for the phases this one doesn't build yet.
const REKORDBOX_STATUS_LABEL: Record<string, string> = { imported: 'Importado', sent_pending_analysis: 'Enviado', analyzed: 'Analizado' }

function RekordboxStatusChip({ status }: { status: string | null }) {
  if (!status) return null
  return <span style={{ fontSize: 10.5, fontWeight: 700, padding: '2px 8px', borderRadius: 999, background: colors.inputBg, color: colors.textDim }}>{REKORDBOX_STATUS_LABEL[status] ?? status}</span>
}

/** rating/color for a "sin analizar todavía" virtual row (req. 1) - these have no StatusPill/WriteMarkPill (no
 * cues/decision exist yet), so this is their only classification shown besides the status chip. */
function RatingColorBadge({ rating, color }: { rating: number | null; color: string | null }) {
  if (rating === null && !color) return null
  return (
    <span style={{ fontSize: 10.5, fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: 5, color: colors.textDim }}>
      {rating !== null && <span>{'★'.repeat(rating)}</span>}
      {color && <span style={{ width: 8, height: 8, borderRadius: '50%', background: REKORDBOX_COLOR_HEX[color] ?? colors.textFaint, flex: 'none' }} title={color} />}
    </span>
  )
}

export default function LibraryView({
  review,
  dudas,
  onOpenTrack,
  playlist,
  setPlaylist,
  sectionsFilter,
  setSectionsFilter,
  query,
  setQuery,
}: {
  review: ReviewState
  dudas: DudasState
  onOpenTrack?: (key: string) => void
  // The playlist, filter and search live in AppShell.tsx: this view unmounts on every section switch and what the user
  // was looking at must survive the round trip.
  playlist: PlaylistSelection
  setPlaylist: (p: PlaylistSelection) => void
  sectionsFilter: SectionsState | null
  setSectionsFilter: (f: SectionsState | null) => void
  query: string
  setQuery: (q: string) => void
}) {
  const [openKey, setOpenKey] = useState<string | null>(null)
  const qi = useMemo(() => questionIndex(dudas.questions), [dudas.questions])
  const [selectMode, setSelectMode] = useState(false)
  const [selectedKeys, setSelectedKeys] = useState<Set<string>>(new Set())
  // 2026-10-07 (Discover "Fase 1" point 4, Fase 2, and the "sin analizar todavía" fix): every Registry track
  // summary, fetched once from /api/tracks (same source PrepareView's "Edit Sections" lookup already uses, never
  // a second source of truth). Two things are derived from this single list below: `discoverInfoByPath` (the
  // chip on a REAL review.entries row) and `unanalyzedImports` (a Discover import PHA hasn't analyzed yet, so it
  // has no review.entries row of its own at all - see this file's own header comment on why).
  type TrackSummaryInfo = TrackSummary
  const [trackSummaries, setTrackSummaries] = useState<TrackSummaryInfo[]>([])
  const refreshDiscoverInfo = () => {
    // additive - Library still shows everything else without this chip (the failure is recorded by the client)
    void apiTry('/api/tracks', TrackListSchema).then((r) => { if (r.ok) setTrackSummaries(r.data.tracks) })
  }

  // "Actualizar estados" (2026-10-07): read-only on master.db, same safe-read convention every other bulk Rekordbox
  // send_to_rekordbox_v1.py's check-analyzed uses - if Rekordbox is open,
  // /api/tracks/check-analyzed reports that back instead of failing (never touches master.db in that case either).
  // Runs once automatically when Library mounts, and again any time the button below is pressed.
  type CheckAnalyzedState = 'idle' | 'checking' | 'done' | 'rekordbox_open' | 'error'
  const [checkState, setCheckState] = useState<CheckAnalyzedState>('idle')
  const [checkMessage, setCheckMessage] = useState('')
  const runCheckAnalyzed = async () => {
    setCheckState('checking')
    setCheckMessage('')
    try {
      const res = await apiFetchJson('/api/tracks/check-analyzed', { method: 'POST' })
      const body = CheckAnalyzedSchema.parse(res.json ?? {})
      if (!res.ok) {
        setCheckState('error')
        setCheckMessage(body.message || body.error || `HTTP ${res.status}`)
        return
      }
      if (body.rekordboxOpen) {
        setCheckState('rekordbox_open')
        return
      }
      setCheckState('done')
      refreshDiscoverInfo() // always, not only when something advanced - keeps the view current either way
    } catch (err) {
      setCheckState('error')
      setCheckMessage(err instanceof Error ? err.message : String(err))
    }
  }
  useEffect(() => {
    refreshDiscoverInfo()
    void runCheckAnalyzed()
  }, [])
  const discoverInfoByPath = new Map<string, TrackSummaryInfo>()
  for (const t of trackSummaries) if (t.rekordboxStatus) discoverInfoByPath.set(normalizePath(t.audioPath), t)

  // A Discover import whose status is 'imported'/'sent_pending_analysis' but whose path has no review.entries
  // match at all (PHA never ran its own analysis on it - see this file's header comment) - rendered as its own
  // row below, "sin analizar todavía", with no cues/decision/write-mark columns since none of that exists yet.
  // Logic lives in libraryUnanalyzedLogic.ts (unit-tested there, without rendering this component).
  //
  // 2026-10-07 (real bug, confirmed on screen): while review.loading is true, review.entries is still [] -
  // analyzedPaths would be empty, so EVERY classified registry entry (209 of 209 here) looked like it had no
  // review.entries match yet, and showed up as "sin analizar" even for tracks that review-list was about to
  // report as already analyzed a couple of seconds later (a cold worker's first review-list call measured
  // 8+ seconds - this was never just a one-frame flash). Gated on review.loading itself now: no virtual rows at
  // all until review has a real, complete analyzedPaths set to compare against.
  const analyzedPaths = new Set(review.entries.map((e) => normalizePath(e.path)))
  const unanalyzedImports = unanalyzedImportsWhileReady(trackSummaries, analyzedPaths, normalizePath, review.loading)

  // ---- "Enviar a Rekordbox" (Discover Fase 2) ----
  type SendPhase = 'idle' | 'dry_run' | 'applying' | 'done' | 'error'
  const [sendPhase, setSendPhase] = useState<SendPhase>('idle')
  const [sendPlan, setSendPlan] = useState<SendAction[]>([])
  const [sendError, setSendError] = useState('')
  const [sendReport, setSendReport] = useState<Record<string, unknown> | null>(null)

  const eligibleSelectedIds = () =>
    resolveEligibleRegistryIds(
      selectedKeys,
      (key) => {
        const e = review.entries.find((x) => x.key === key)
        if (!e) return null
        const info = discoverInfoByPath.get(normalizePath(e.path))
        return info && info.rekordboxStatus === 'imported' ? info.registryTrackId : null
      },
      unanalyzedImports,
    )

  const startSendDryRun = async () => {
    const ids = eligibleSelectedIds()
    if (ids.length === 0) return
    setSendPhase('dry_run')
    setSendError('')
    setSendReport(null)
    try {
      const res = await apiFetchJson('/api/tracks/send-to-rekordbox', { method: 'POST', body: { registryTrackIds: ids } })
      const body = SendPlanSchema.parse(res.json ?? {})
      if (!res.ok) {
        setSendError(body.message || body.error || `HTTP ${res.status}`)
        setSendPhase('error')
        return
      }
      setSendPlan(body.actions)
    } catch (err) {
      setSendError(err instanceof Error ? err.message : String(err))
      setSendPhase('error')
    }
  }

  const confirmSend = async () => {
    const ids = eligibleSelectedIds()
    setSendPhase('applying')
    try {
      const res = await apiFetchJson('/api/tracks/send-to-rekordbox', { method: 'POST', body: { registryTrackIds: ids, apply: true } })
      const body = SendReportSchema.parse(res.json ?? {})
      setSendReport(body)
      if (!res.ok && res.status !== 207) {
        setSendError(body.message || body.error || `HTTP ${res.status}`)
        setSendPhase('error')
        return
      }
      setSendPhase('done')
      refreshDiscoverInfo()
      setSelectedKeys(new Set())
      setSelectMode(false)
    } catch (err) {
      setSendError(err instanceof Error ? err.message : String(err))
      setSendPhase('error')
    }
  }

  const cancelSend = () => {
    setSendPhase('idle')
    setSendPlan([])
    setSendError('')
    setSendReport(null)
  }

  // ---- "Quitar de PHA" (2026-10-14) - PHA-only removal, never touches Rekordbox (see remove_from_pha_v1.py's own
  // module docstring). Distinct from "Enviar a Rekordbox" above: this is destructive (moves the audio file,
  // deletes PHA's own records) and needs the same confirmation weight Prepare's existing "Eliminar track" already
  // uses (a preview + one explicit "entiendo lo que esto hace" checkbox) - never silent, never one click. ----
  interface RemovePreviewRow {
    registryTrackId: string
    label: string
    ok: boolean
    title?: string | null
    stillInRekordbox?: boolean
    rekordboxStatus?: string | null
    message?: string
  }
  type RemovePhase = 'idle' | 'loading' | 'confirm' | 'removing' | 'done' | 'error'
  const [removePhase, setRemovePhase] = useState<RemovePhase>('idle')
  const [removePreviews, setRemovePreviews] = useState<RemovePreviewRow[]>([])
  const [removeAck, setRemoveAck] = useState(false)
  const [removeError, setRemoveError] = useState('')
  const [removeResults, setRemoveResults] = useState<Array<{ registryTrackId: string; label: string; ok: boolean; message?: string }>>([])

  // Library row key -> {registryTrackId, label}: the one lookup both the per-row trash icon and the batch
  // "Quitar N de PHA" button need, built from data already on hand (no extra fetch) - real rows resolve through
  // the same discoverInfoByPath the "Enviar a Rekordbox" eligibility check above already uses; virtual rows
  // already carry their own registryTrackId directly. A row with neither (a pre-Registry "old"/"dev" track) has
  // no entry here - the trash icon simply isn't offered for it (see LibraryPicker's own onRemove docstring).
  const registryInfoByKey = new Map<string, { registryTrackId: string; label: string }>()
  for (const e of review.entries) {
    const info = discoverInfoByPath.get(normalizePath(e.path))
    if (info) registryInfoByKey.set(e.key, { registryTrackId: info.registryTrackId, label: e.name })
  }
  for (const t of unanalyzedImports) {
    registryInfoByKey.set(registryKey(t.registryTrackId), { registryTrackId: t.registryTrackId, label: t.title || t.artist || 'Sin título' })
  }

  const startRemovePreview = async (keys: string[]) => {
    const targets = keys.map((k) => registryInfoByKey.get(k)).filter((x): x is { registryTrackId: string; label: string } => !!x)
    if (targets.length === 0) return
    setRemovePhase('loading')
    setRemoveError('')
    setRemovePreviews([])
    setRemoveResults([])
    try {
      const previews = await Promise.all(
        targets.map(async (t): Promise<RemovePreviewRow> => {
          const res = await apiFetchJson(`/api/tracks/${encodeURIComponent(t.registryTrackId)}/remove-preview`)
          const body = RemovePreviewResponseSchema.parse(res.json ?? {})
          return {
            registryTrackId: t.registryTrackId, label: t.label, ok: res.ok && body.ok !== false,
            title: body.title, stillInRekordbox: body.stillInRekordbox, rekordboxStatus: body.rekordboxStatus,
            message: body.message ?? undefined,
          }
        }),
      )
      setRemovePreviews(previews)
      setRemovePhase('confirm')
    } catch (err) {
      setRemoveError(err instanceof Error ? err.message : String(err))
      setRemovePhase('error')
    }
  }

  const confirmRemove = async () => {
    setRemovePhase('removing')
    const valid = removePreviews.filter((p) => p.ok)
    const results: Array<{ registryTrackId: string; label: string; ok: boolean; message?: string }> = []
    for (const p of valid) {
      try {
        const res = await apiFetchJson(`/api/tracks/${encodeURIComponent(p.registryTrackId)}/remove`, { method: 'POST', body: { confirm: true } })
        const body = RemoveResultSchema.parse(res.json ?? {})
        results.push({ registryTrackId: p.registryTrackId, label: p.label, ok: res.ok && body.ok !== false, message: body.message ?? undefined })
      } catch (err) {
        results.push({ registryTrackId: p.registryTrackId, label: p.label, ok: false, message: err instanceof Error ? err.message : String(err) })
      }
    }
    setRemoveResults(results)
    setRemovePhase('done')
    void review.refresh()
    refreshDiscoverInfo()
    setSelectedKeys(new Set())
    setSelectMode(false)
  }

  const cancelRemove = () => {
    setRemovePhase('idle')
    setRemovePreviews([])
    setRemoveAck(false)
    setRemoveError('')
    setRemoveResults([])
  }

  // ---- "Agregar archivos" (2026-10-14) - the user's own WAV/AIFF files, without going through Discover/Bandcamp
  // at all. One form per file, never a shared batch form (point B.2 of the approved design) - title/artist come
  // pre-filled from the WAV's own RIFF INFO tags when present (readLocalAudioTags, client-side, AIFF always comes
  // back empty - no reader exists for that format), rating/color are always asked, same as Discover. ----
  interface PendingLocalFile {
    file: File
    title: string
    artist: string
  }
  const [localQueue, setLocalQueue] = useState<PendingLocalFile[]>([])
  const [localIndex, setLocalIndex] = useState(0)
  const [localTitle, setLocalTitle] = useState('')
  const [localArtist, setLocalArtist] = useState('')
  const [localRating, setLocalRating] = useState<number | null>(null)
  const [localColor, setLocalColor] = useState<string | null>(null)
  const [localPhase, setLocalPhase] = useState<'idle' | 'editing' | 'uploading' | 'error'>('idle')
  const [localError, setLocalError] = useState('')
  // Waveform preview (2026-10-15): fetched automatically as soon as the edit form opens, not on a play press like
  // Discover's own preview - there is no streaming cost to protect here (the file is already local, decode is
  // under a couple of seconds), so showing it eagerly is strictly more useful before the user commits to
  // importing/analyzing. Best-effort only: a failed preview never blocks adding the file.
  const [localWaveform, setLocalWaveform] = useState<{ envelope: number[]; durationMs: number } | null>(null)
  const [localWaveformLoading, setLocalWaveformLoading] = useState(false)

  const loadLocalWaveformPreview = async (file: File) => {
    setLocalWaveformLoading(true)
    try {
      const res = await apiTry('/api/library/preview-waveform', WaveformEnvelopeSchema, {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream', 'X-PHA-Filename': encodeURIComponent(file.name) },
        rawBody: file,
      })
      const data = res.ok ? res.data : null
      if (data?.ok && data.envelope && typeof data.durationMs === 'number') {
        setLocalWaveform({ envelope: data.envelope, durationMs: data.durationMs })
      }
      // best-effort only - see the comment on localWaveform above (a failure is recorded by the API client)
    } finally {
      setLocalWaveformLoading(false)
    }
  }

  const openLocalFileAt = (queue: PendingLocalFile[], index: number) => {
    const target = queue[index]
    if (!target) return
    setLocalIndex(index)
    setLocalTitle(target.title)
    setLocalArtist(target.artist)
    setLocalRating(null)
    setLocalColor(null)
    setLocalPhase('editing')
    setLocalError('')
    setLocalWaveform(null)
    void loadLocalWaveformPreview(target.file)
  }

  const pickLocalFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return
    const files = Array.from(fileList)
    const withTags = await Promise.all(
      files.map(async (file) => {
        const tags = await readLocalAudioTags(file)
        return { file, title: tags.title ?? '', artist: tags.artist ?? '' }
      }),
    )
    setLocalQueue(withTags)
    openLocalFileAt(withTags, 0)
  }

  const cancelLocalQueue = () => {
    setLocalQueue([])
    setLocalIndex(0)
    setLocalPhase('idle')
    setLocalError('')
    setLocalWaveform(null)
  }

  const confirmLocalFile = async () => {
    if (localRating === null || !localColor) return
    const current = localQueue[localIndex]
    if (!current) return
    setLocalPhase('uploading')
    setLocalError('')
    try {
      const res = await apiFetchJson('/api/library/add-local-files', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-PHA-Filename': encodeURIComponent(current.file.name),
          'X-PHA-Title': encodeURIComponent(localTitle),
          'X-PHA-Artist': encodeURIComponent(isMissingArtist(localArtist) ? '' : localArtist),
          'X-PHA-Rating': encodeURIComponent(String(localRating)),
          'X-PHA-Color': encodeURIComponent(localColor),
        },
        rawBody: current.file,
      })
      const body = AddLocalFilesSchema.parse(res.json ?? {})
      if (!res.ok) throw new Error(body.message || body.error || `HTTP ${res.status}`)
      // Same auto-enqueue "Enviar a Rekordbox" a Discover import already gets (AppShell.tsx's handleImported) -
      // "Agregar archivos" is just another way a track enters PHA, point B.5 of the approved design.
      const registryTrackId = body.registry?.registryTrackId ?? null
      if (registryTrackId) {
        const label = trackLabel(localArtist, localTitle)
        void apiTry('/api/tracks/send-queue/add', QueueAddSchema, { method: 'POST', body: { items: [{ registryTrackId, label }] } })
      }
      void review.refresh()
      refreshDiscoverInfo()
      const next = localIndex + 1
      if (next >= localQueue.length) cancelLocalQueue()
      else openLocalFileAt(localQueue, next)
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : String(err))
      setLocalPhase('error')
    }
  }

  // A selection that no longer exists (a playlist deleted in Rekordbox, nothing pending any more) falls back to all.
  const rail = railItems(review.groups)
  const known = playlist === null || (playlist === PENDING_SELECTION ? unanalyzedImports.length > 0 : rail.some((r) => r.id === playlist))
  const selection = known || review.loading ? playlist : null
  const inPlaylist = selection === PENDING_SELECTION ? [] : tracksOf(review.entries, review.groups, selection)
  const ordered = review.groups.find((g) => g.id === selection)?.keys !== undefined
  const matches = (name: string) => !query || name.toLowerCase().includes(query.toLowerCase())
  const entries = inPlaylist
    .map((e, i) => ({ e, position: i + 1 }))
    .filter(({ e }) => matches(e.name) && (!sectionsFilter || sectionsOf(e) === sectionsFilter))
  // Imports PHA has not analyzed have no playlist yet and no sections.
  const filteredUnanalyzedImports = (selection === null || selection === PENDING_SELECTION) && !sectionsFilter
    ? unanalyzedImports.filter((t) => matches(`${t.artist ?? ''} ${t.title ?? ''}`))
    : []
  const unknown = unknownInPlaylist(review.groups, selection)
  const opened = review.entries.find((e) => e.key === openKey)
  const playlistsOf = (keys: string[] | undefined) => rail.filter((r) => keys?.includes(r.id) && r.id !== 'none').map((r) => r.label)

  const toggleSelectMode = () => {
    setSelectMode((v) => !v)
    setSelectedKeys(new Set())
  }
  const toggleSelected = (key: string) => {
    setSelectedKeys((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  return (
    <div style={pageContentStyle}>
      <SectionHeader
        title="Biblioteca"
        subtitle={
          review.loading && review.entries.length === 0
            ? 'Cargando biblioteca…' // first load: no real count exists yet - never show one, not even "0 de 0"
            : `${entries.length + filteredUnanalyzedImports.length} de ${review.entries.length + unanalyzedImports.length} temas`
        }
        right={review.loading && review.entries.length > 0 ? <LoadingIndicator label="Actualizando biblioteca…" /> : undefined}
      />

      <div data-sections-filter style={{ display: 'flex', gap: 6, marginBottom: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        <span style={{ fontSize: 11, color: colors.textFaint }}>Secciones:</span>
        {(Object.keys(SECTIONS_LABEL) as SectionsState[]).map((k) => (
          <button key={k} onClick={() => setSectionsFilter(sectionsFilter === k ? null : k)} style={segmentedItem(sectionsFilter === k)}>
            {SECTIONS_LABEL[k]} ({inPlaylist.filter((e) => sectionsOf(e) === k).length})
          </button>
        ))}
      </div>

      <div style={{ display: 'flex', gap: 10, marginBottom: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        {/* "Agregar archivos" (2026-10-14): the user's own WAV/AIFF files, no Discover/Bandcamp round trip at
            all - a plain hidden file input, triggered by a styled label (same pattern DiscoverView.tsx's own
            "Import Downloaded File" input already uses). */}
        <label style={{ ...smallBtn, cursor: 'pointer', display: 'inline-flex', alignItems: 'center' }}>
          <Plus size={12} style={{ marginRight: 4, verticalAlign: -1 }} />
          Agregar archivos
          <input
            type="file"
            multiple
            accept=".wav,.aiff,.aif"
            style={{ display: 'none' }}
            onChange={(e) => {
              void pickLocalFiles(e.target.files)
              e.target.value = ''
            }}
          />
        </label>
      </div>

      <div style={{ display: 'flex', gap: 10, marginBottom: 18, flexWrap: 'wrap', alignItems: 'center' }}>
        <input placeholder="Buscar título o artista" value={query} onChange={(e) => setQuery(e.target.value)} style={{ ...inputStyle, maxWidth: 260 }} />
        {query.trim() !== '' && (
          <span style={{ ...pillStyle(colors.accentWash, colors.accentHover), display: 'flex', alignItems: 'center', gap: 6 }}>
            Filtro activo: "{query}"
            <button onClick={() => setQuery('')} style={{ background: 'transparent', border: 'none', color: 'inherit', cursor: 'pointer', padding: 0, display: 'flex' }}>
              <X size={11} />
            </button>
          </span>
        )}
        <button style={checkState === 'checking' ? buttonDisabled : smallBtn} disabled={checkState === 'checking'} onClick={() => void runCheckAnalyzed()}>
          Actualizar estados
        </button>
        {checkState === 'checking' && <LoadingIndicator label="Actualizando estados…" />}
        {checkState === 'rekordbox_open' && (
          <span style={{ fontSize: 11.5, color: colors.warn }}>Rekordbox está abierto - cerralo para poder chequear si hay temas recién analizados.</span>
        )}
        {checkState === 'error' && <LoadingErrorNotice message={checkMessage} />}
        <button style={selectMode ? { ...smallBtn, background: colors.accent, color: colors.accentText } : smallBtn} onClick={toggleSelectMode}>
          {selectMode ? 'Cancelar selección' : 'Seleccionar temas'}
        </button>
        {selectMode && (
          <>
            <span style={{ fontSize: 11.5, color: colors.textFaint }}>{selectedKeys.size} seleccionados</span>
            {(() => {
              const n = eligibleSelectedIds().length
              // sendPhase !== 'idle' (2026-10-07): while a dry-run/apply is already showing, a second click here
              // would race startSendDryRun() against whatever is in flight - disabled the same way every other
              // trigger button in this file is, not just when there's nothing eligible selected.
              const busy = sendPhase !== 'idle'
              const disabled = !n || busy
              return (
                <button
                  style={disabled ? buttonDisabled : buttonPrimary}
                  disabled={disabled}
                  onClick={() => void startSendDryRun()}
                  title={!n ? 'Seleccioná al menos un tema con estado "Importado"' : ''}
                >
                  Enviar a Rekordbox {n || ''}
                </button>
              )
            })()}
            <button
              style={selectedKeys.size === 0 || removePhase !== 'idle' ? buttonDisabled : { ...smallBtn, color: colors.danger, borderColor: colors.danger }}
              disabled={selectedKeys.size === 0 || removePhase !== 'idle'}
              onClick={() => void startRemovePreview([...selectedKeys])}
            >
              Quitar de PHA {selectedKeys.size || ''}
            </button>
          </>
        )}
      </div>

      {localPhase !== 'idle' && localQueue[localIndex] && (
        <div style={{ ...cardStyle, padding: 16, borderRadius: 12, marginBottom: 16 }}>
          <div style={{ fontWeight: 700, marginBottom: 8 }}>
            Agregar archivo {localIndex + 1} de {localQueue.length}: {localQueue[localIndex].file.name}
          </div>
          {localPhase === 'error' && <div style={{ marginBottom: 8 }}><LoadingErrorNotice message={localError} /></div>}
          {localWaveformLoading && <div style={{ fontSize: 10.5, color: colors.textFaint, marginBottom: 8 }}>Generando forma de onda…</div>}
          {localWaveform && (
            <div style={{ maxWidth: 560, marginBottom: 10 }}>
              <PreviewWaveform envelope={localWaveform.envelope} durationSeconds={localWaveform.durationMs / 1000} height={32} />
            </div>
          )}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 420, fontSize: 12 }}>
            <input placeholder="Título" value={localTitle} onChange={(e) => setLocalTitle(e.target.value)} style={inputStyle} />
            <input placeholder="Artista" value={localArtist} onChange={(e) => setLocalArtist(e.target.value)} style={inputStyle} />
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <div style={{ display: 'flex', gap: 1 }}>
                {[1, 2, 3, 4, 5].map((n) => (
                  <button
                    key={n}
                    onClick={() => setLocalRating(n)}
                    style={{ background: 'transparent', border: 'none', cursor: 'pointer', padding: 0, fontSize: 16, color: (localRating ?? 0) >= n ? colors.warn : colors.inputBorder }}
                  >
                    ★
                  </button>
                ))}
              </div>
              <div style={{ width: 1, height: 14, background: colors.cardBorder, flex: 'none' }} />
              <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                {Object.keys(REKORDBOX_COLOR_HEX).map((col) => (
                  <button
                    key={col}
                    onClick={() => setLocalColor(localColor === col ? null : col)}
                    title={col}
                    style={{
                      width: 14,
                      height: 14,
                      borderRadius: '50%',
                      background: REKORDBOX_COLOR_HEX[col],
                      border: localColor === col ? '1.5px solid #fff' : '1.5px solid transparent',
                      cursor: 'pointer',
                      padding: 0,
                    }}
                  />
                ))}
              </div>
            </div>
            {(localRating === null || !localColor) && <div style={{ fontSize: 10.5, color: colors.warn }}>Elegí un rating y un color antes de continuar.</div>}
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <button
                style={localRating !== null && localColor && localPhase !== 'uploading' ? buttonPrimary : buttonDisabled}
                disabled={localRating === null || !localColor || localPhase === 'uploading'}
                onClick={() => void confirmLocalFile()}
              >
                {localIndex + 1 < localQueue.length ? 'Confirmar y seguir' : 'Confirmar'}
              </button>
              <button style={smallBtn} disabled={localPhase === 'uploading'} onClick={cancelLocalQueue}>
                Cancelar
              </button>
              {localPhase === 'uploading' && <LoadingIndicator label="Agregando…" />}
            </div>
          </div>
        </div>
      )}

      {removePhase !== 'idle' && (
        <div style={{ ...cardStyle, padding: 16, borderRadius: 12, marginBottom: 16, border: `1px solid ${colors.danger}` }}>
          <div style={{ fontWeight: 700, marginBottom: 8, display: 'flex', alignItems: 'center', gap: 10, color: colors.danger }}>
            Quitar de PHA
            {removePhase === 'loading' && <LoadingIndicator label="Revisando qué se va a quitar…" />}
          </div>
          {removePhase === 'error' && <div style={{ marginBottom: 8 }}><LoadingErrorNotice message={removeError} /></div>}
          {removePhase === 'confirm' && (
            <div style={{ fontSize: 12, lineHeight: 1.7 }}>
              <div style={{ marginBottom: 6, color: colors.textFaint }}>
                Esto NO es reversible desde la app. El archivo de audio se mueve a una carpeta "Eliminados" junto a la biblioteca (no se borra directo); todo lo demás
                (registro interno, respuestas guardadas, carpeta de análisis) se borra para siempre.
              </div>
              {removePreviews.map((p) => (
                <div key={p.registryTrackId} style={{ padding: '6px 0', borderBottom: `1px solid ${colors.rowDivider}` }}>
                  <div style={{ fontWeight: 600 }}>{p.label}</div>
                  {!p.ok && <div style={{ color: colors.danger, fontSize: 11 }}>No se puede quitar: {p.message || 'error desconocido'}</div>}
                  {p.ok && p.stillInRekordbox && (
                    <div style={{ color: colors.warn, fontSize: 11 }}>
                      Este tema ya está en tu Rekordbox real{p.rekordboxStatus ? ` (${p.rekordboxStatus})` : ''} - quitarlo de PHA NO lo borra de Rekordbox, solo deja de rastrearlo acá.
                    </div>
                  )}
                </div>
              ))}
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 10, cursor: 'pointer' }}>
                <input type="checkbox" checked={removeAck} onChange={(e) => setRemoveAck(e.target.checked)} />
                Entiendo que esto borra archivos y datos reales de PHA, y no se puede deshacer desde la app.
              </label>
              <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
                <button
                  style={removeAck && removePreviews.some((p) => p.ok) ? { ...buttonPrimary, background: colors.danger } : buttonDisabled}
                  disabled={!removeAck || !removePreviews.some((p) => p.ok)}
                  onClick={() => void confirmRemove()}
                >
                  Quitar {removePreviews.filter((p) => p.ok).length} de PHA
                </button>
                <button style={smallBtn} onClick={cancelRemove}>
                  Cancelar
                </button>
              </div>
            </div>
          )}
          {removePhase === 'removing' && <LoadingIndicator label="Quitando de PHA…" />}
          {removePhase === 'done' && (
            <div style={{ fontSize: 12 }}>
              {removeResults.map((r) => (
                <div key={r.registryTrackId} style={{ padding: '4px 0', color: r.ok ? colors.good : colors.danger }}>
                  {r.label}: {r.ok ? 'quitado de PHA' : `error - ${r.message || 'desconocido'}`}
                </div>
              ))}
              <button style={{ ...smallBtn, marginTop: 8 }} onClick={cancelRemove}>
                Cerrar
              </button>
            </div>
          )}
        </div>
      )}

      {sendPhase !== 'idle' && (
        <div style={{ ...cardStyle, padding: 16, borderRadius: 12, marginBottom: 16 }}>
          <div style={{ fontWeight: 700, marginBottom: 8, display: 'flex', alignItems: 'center', gap: 10 }}>
            Enviar a Rekordbox
            {sendPhase === 'dry_run' && sendPlan.length === 0 && <LoadingIndicator label="Generando vista previa…" />}
          </div>
          {sendPhase === 'error' && <div style={{ marginBottom: 8 }}><LoadingErrorNotice message={sendError} /></div>}
          {(sendPhase === 'dry_run' || sendPhase === 'applying') && sendPlan.length > 0 && (
            <div style={{ fontSize: 12, lineHeight: 1.7 }}>
              <div style={{ marginBottom: 6, color: colors.textFaint }}>Vista previa - nada se escribió todavía:</div>
              {sendPlan.map((a) => (
                <div key={a.registry_track_id} style={{ padding: '6px 0', borderBottom: `1px solid ${colors.rowDivider}` }}>
                  <div style={{ fontWeight: 600 }}>{a.title}</div>
                  <div style={{ color: colors.textFaint, fontSize: 11, wordBreak: 'break-all' }}>{a.audio_path}</div>
                  <div style={{ color: colors.textDim, fontSize: 11 }}>
                    rating {a.rating} · color {a.color} · playlist "{a.playlist_name}" {a.folder_name ? `(en "${a.folder_name}")` : '(raíz)'}
                  </div>
                </div>
              ))}
              <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
                <button style={sendPhase === 'applying' ? buttonDisabled : buttonPrimary} disabled={sendPhase === 'applying'} onClick={() => void confirmSend()}>
                  Confirmar y aplicar
                </button>
                <button style={smallBtn} disabled={sendPhase === 'applying'} onClick={cancelSend}>
                  Cancelar
                </button>
                {sendPhase === 'applying' && <LoadingIndicator label="Escribiendo en Rekordbox…" />}
              </div>
            </div>
          )}
          {sendPhase === 'done' && sendReport && (
            <div style={{ fontSize: 12 }}>
              <div style={{ color: colors.good, marginBottom: 6 }}>Enviado. {(sendReport.registry_update_errors as unknown[] | undefined)?.length ? 'Atención: el registro no se pudo actualizar para algunos temas (ver abajo) - en Rekordbox ya quedaron escritos.' : ''}</div>
              <pre style={{ fontSize: 10.5, color: colors.textFaint, whiteSpace: 'pre-wrap', wordBreak: 'break-all', maxHeight: 200, overflowY: 'auto' }}>{JSON.stringify(sendReport, null, 2)}</pre>
              <button style={smallBtn} onClick={cancelSend}>
                Cerrar
              </button>
            </div>
          )}
        </div>
      )}

      {unknown > 0 && <div style={{ fontSize: 11.5, color: colors.textFaint, marginBottom: 8 }}>Esta playlist tiene {unknown} {unknown === 1 ? 'tema que PHA no conoce' : 'temas que PHA no conoce'}.</div>}

      <div style={{ display: 'flex', gap: 14, alignItems: 'flex-start' }}>
      <PlaylistRail items={rail} total={review.entries.length + unanalyzedImports.length} pending={unanalyzedImports.length} selected={selection} onSelect={setPlaylist} />
      {/* 2026-10-14: no more maxHeight/overflowY here - the table now grows/shrinks with its real content (a
          1-row search result is a 1-row-tall box, not an empty 1000px one) and the PAGE's own scroll (AppShell's
          <main style={{overflow:'auto'}}>) is what moves through a long list - Ctrl+F and normal scroll both work
          again, same as any other page. */}
      <div style={{ flex: 1, minWidth: 0, border: `1px solid ${colors.cardBorder}`, borderRadius: 14, background: colors.bg }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12.5, tableLayout: 'fixed' }}>
          <colgroup>
            {selectMode && <col style={{ width: 36 }} />}
            {ordered && <col style={{ width: 42 }} />}
            <col style={{ width: '38%' }} />
            <col style={{ width: '28%' }} />
            <col style={{ width: '14%' }} />
            <col style={{ width: '20%' }} />
          </colgroup>
          <thead>
            <tr style={{ textAlign: 'left', color: colors.textFaint, borderBottom: `1px solid ${colors.divider}`, fontSize: 11, background: colors.bg, position: 'sticky', top: 0, zIndex: 1 }}>
              {selectMode && <th style={th} />}
              {ordered && <th style={th}>#</th>}
              <th style={th}>Título</th>
              <th style={th}>Artista</th>
              <th style={th}>Secciones</th>
              <th style={th}>Estado</th>
            </tr>
          </thead>
          <tbody>
            {entries.map(({ e, position }) => {
              const { artist, title } = splitArtistTitle(e.name)
              const rowClick = () => (selectMode ? toggleSelected(e.key) : setOpenKey(e.key))
              return (
                <LibraryRow key={e.key} onClick={rowClick} clickable selected={!selectMode && openKey === e.key}>
                  {selectMode && (
                    <td style={td} onClick={(ev) => ev.stopPropagation()}>
                      <input type="checkbox" checked={selectedKeys.has(e.key)} onChange={() => toggleSelected(e.key)} />
                    </td>
                  )}
                  {ordered && <td style={tdSecondary}>{position}</td>}
                  <td style={{ ...td, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={e.name}>
                    {title}
                  </td>
                  <td style={{ ...td, color: colors.textDim, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{artistLabel(artist)}</td>
                  <td style={tdSecondary}>{SECTIONS_LABEL[sectionsOf(e) as SectionsState] ?? '—'}</td>
                  <td style={td}>
                    <span style={{ display: 'inline-flex', gap: 4, alignItems: 'center', flexWrap: 'wrap' }}>
                      <StatusPill status={libraryStatus(e, qi)} />
                    </span>
                  </td>
                </LibraryRow>
              )
            })}
            {filteredUnanalyzedImports.map((t) => {
              const key = registryKey(t.registryTrackId)
              const name = t.title || t.artist || 'Sin título'
              // 'analyzed' (2026-10-07, Joggen's case) is already a real Rekordbox track - never selectable for
              // "Enviar a Rekordbox" (resolveEligibleRegistryIds already refuses it too; disabling the checkbox
              // here makes that visible instead of a silent no-op), and its legend says PHA's OWN pipeline is
              // what's missing, not Rekordbox - the "Sin analizar" wording is reserved for imported/sent rows.
              const alreadyInRekordbox = t.rekordboxStatus === 'analyzed'
              const legend = unanalyzedLegend(t.rekordboxStatus)
              // 2026-10-14 (point 4): a virtual row has no review.entries counterpart at all - nothing in
              // Prepare/Review to open yet (PHA's own pipeline never ran on it). Never navigable: cursor stays
              // default and a tooltip explains why, instead of looking clickable and doing nothing.
              const rowClick = () => (selectMode ? (alreadyInRekordbox ? undefined : toggleSelected(key)) : undefined)
              return (
                <LibraryRow key={key} onClick={rowClick} clickable={selectMode && !alreadyInRekordbox} title={selectMode ? undefined : 'Todavía no analizado por PHA'}>
                  {selectMode && (
                    <td style={td} onClick={(ev) => ev.stopPropagation()}>
                      <input
                        type="checkbox"
                        checked={selectedKeys.has(key)}
                        disabled={alreadyInRekordbox}
                        onChange={() => toggleSelected(key)}
                        title={alreadyInRekordbox ? 'Ya está en Rekordbox - no se puede volver a enviar' : undefined}
                      />
                    </td>
                  )}
                  <td style={{ ...td, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={name}>
                    {t.title || '—'}
                  </td>
                  <td style={{ ...td, color: colors.textDim, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{artistLabel(t.artist)}</td>
                  <td style={tdSecondary}>—</td>
                  <td style={td}>
                    <span style={{ display: 'inline-flex', gap: 4, alignItems: 'center', flexWrap: 'wrap' }}>
                      <span style={{ fontStyle: 'italic', color: colors.textFaint }} title={legend}>{legend}</span>
                      <RekordboxStatusChip status={t.rekordboxStatus} />
                      <RatingColorBadge rating={t.rating} color={t.color} />
                      {!selectMode && (
                        <button title="Quitar de PHA" onClick={() => void startRemovePreview([key])} style={{ background: 'transparent', border: 'none', color: colors.textFaint, cursor: 'pointer', padding: 2, display: 'flex' }}>
                          <X size={12} />
                        </button>
                      )}
                    </span>
                  </td>
                </LibraryRow>
              )
            })}
            {entries.length === 0 && filteredUnanalyzedImports.length === 0 && review.loading && (
              <tr>
                <td colSpan={4 + (selectMode ? 1 : 0) + (ordered ? 1 : 0)} style={{ padding: 12 }}>
                  <SkeletonRows rows={6} height={32} gap={6} />
                </td>
              </tr>
            )}
            {entries.length === 0 && filteredUnanalyzedImports.length === 0 && !review.loading && (
              <tr>
                <td colSpan={4 + (selectMode ? 1 : 0) + (ordered ? 1 : 0)} style={{ padding: 24, textAlign: 'center', color: colors.textFaint }}>
                  Ningún tema coincide con este filtro.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {opened && (
        <TrackDetail
          key={opened.key}
          entry={opened}
          qi={qi}
          playlists={playlistsOf(opened.groups)}
          preview={review.previews[opened.key]}
          previewError={review.previewErrors[opened.key]}
          loadPreview={(k) => void review.loadPreview(k)}
          onClose={() => setOpenKey(null)}
          onOpenInPrepare={onOpenTrack ? () => onOpenTrack(opened.key) : undefined}
          onRemove={registryInfoByKey.has(opened.key) ? () => void startRemovePreview([opened.key]) : undefined}
        />
      )}
      </div>
    </div>
  )
}
