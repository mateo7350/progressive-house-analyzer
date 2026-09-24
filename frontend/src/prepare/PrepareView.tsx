// PREPARE - pipeline UI for a selected track plus the "Para revisar" section.
// Analyze / Preview Cues stay as before (mock for Old Library, real for New
// Official). Approve and Write to Rekordbox are REAL now: the approval is a
// persisted decision (data/review_decisions) and the write goes through the
// all-or-nothing Rekordbox sync (see ReviewSection.tsx / reviewLogic.ts);
// tracks without a Rekordbox counterpart (mock data) cannot be approved or
// written. ANALYZE still never implies WRITE TO REKORDBOX.
//
// The 5-stage horizontal tracker (Audio -> Analysis -> Memory Cues ->
// Approval -> Rekordbox) is the primary "where is this track" visual;
// the detailed checklist below stays for per-artifact granularity, now
// color-coded by tier (computed/blue, approved/amber, written/green) so
// those three states never read as visually equal.
import { useEffect, useState } from 'react'
import { Check, RefreshCw } from 'lucide-react'
import { MOCK_TRACKS } from '../app/mockTracks'
import { colors, inputStyle, buttonPrimary, buttonDisabled, pageContentStyle } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import type { Track, TrackAnalysisStatus } from '../app/types/track'
import { scanNewOfficialLibrary, type LibraryScanResult } from './newLibraryScan'
import SectionGroundTruthEditor from './SectionGroundTruthEditor'
import ReviewSection, { TrackReviewActions, useReviewState } from './ReviewSection'
import { useVocalState } from './VocalSection'
import { findEntryByPath, overlayMemoryCueStatus } from './reviewLogic'
import { AudioExclusivityContext, useAudioExclusivity } from './audioExclusivity'
import { runPhaAnalysis, type RealAnalysisSummary } from './phaAnalysis'
import UnanalyzedTracksSection from './UnanalyzedTracksSection'

// Old Library stays on MOCK_TRACKS (Shell V1 placeholder data, unchanged).
// The mock 'new_official' rows (deep_horizon/night_current/slow_tide) were
// always placeholders standing in for real Bandcamp imports - now that real
// imports exist on disk, PREPARE reads New Official Library from the real
// scan instead, per "No depender de MOCK_TRACKS para estos tracks nuevos".
// mockTracks.ts itself is untouched - LibraryView still sees the full set.
const OLD_LIBRARY_MOCKS = MOCK_TRACKS.filter((t) => t.identity.library === 'old')

// Memory-cue stage of the selected track comes from the persisted review state when the track exists in
// Rekordbox; otherwise the (mock/local) status is left untouched.
function withReviewStatus(t: Track, status: 'proposed' | 'approved' | 'written' | null): Track {
  if (!status || t.analysisStatus.memoryCues.status === 'none') return t
  return { ...t, analysisStatus: { ...t.analysisStatus, memoryCues: { ...t.analysisStatus.memoryCues, status } } }
}

function nowIso() {
  return new Date().toISOString()
}

type Tier = 'pending' | 'computed' | 'approved' | 'written' | 'error'

interface PipelineRow {
  label: string
  tier: Tier
  detail?: string
}

function buildPipelineRows(t: Track): PipelineRow[] {
  const a = t.analysisStatus
  const cueTier: Tier =
    a.memoryCues.status === 'written'
      ? 'written'
      : a.memoryCues.status === 'approved'
        ? 'approved'
        : a.memoryCues.status === 'proposed' || a.memoryCues.status === 'manual_review'
          ? 'computed'
          : a.memoryCues.status === 'error'
            ? 'error'
            : 'pending'
  const hvrTier: Tier = a.hvr.status === 'computed' ? 'computed' : a.hvr.status === 'error' ? 'error' : 'pending'
  return [
    { label: 'Audio Ready', tier: t.identity.audioPath || t.workflowStatus !== 'discovered' ? 'computed' : 'pending' },
    { label: 'Beat Grid', tier: a.beatGrid.status === 'computed' ? 'computed' : a.beatGrid.status === 'error' ? 'error' : 'pending' },
    { label: 'Quadratures', tier: a.quadratures.status === 'computed' ? 'computed' : a.quadratures.status === 'error' ? 'error' : 'pending' },
    { label: 'H/V/R', tier: hvrTier },
    { label: 'Memory Cues', tier: cueTier, detail: a.memoryCues.status !== 'none' ? a.memoryCues.status.replace('_', ' ').toUpperCase() : undefined },
    { label: 'Preview', tier: cueTier === 'computed' || cueTier === 'approved' || cueTier === 'written' ? 'computed' : 'pending', detail: a.memoryCues.status === 'none' ? 'nothing to preview yet' : 'available' },
    { label: 'Approved', tier: cueTier === 'approved' || cueTier === 'written' ? 'approved' : 'pending' },
    { label: 'Synced to Rekordbox', tier: cueTier === 'written' ? 'written' : 'pending' },
  ]
}

const TIER_COLOR: Record<Tier, string> = { pending: colors.inputBorder, computed: colors.computed, approved: colors.approved, written: colors.written, error: colors.danger }

function stageIndex(t: Track): number {
  const a = t.analysisStatus
  const audioReady = !!t.identity.audioPath || t.workflowStatus !== 'discovered'
  const analyzed = a.beatGrid.status === 'computed' && a.quadratures.status === 'computed' && a.hvr.status === 'computed'
  const cues = a.memoryCues.status !== 'none' && a.memoryCues.status !== 'error'
  const approved = a.memoryCues.status === 'approved' || a.memoryCues.status === 'written'
  const written = a.memoryCues.status === 'written'
  if (written) return 4
  if (approved) return 3
  if (cues) return 2
  if (analyzed) return 1
  if (audioReady) return 0
  return -1
}

const STAGES = ['Audio', 'Analysis', 'Memory Cues', 'Approval', 'Rekordbox']

function StageTracker({ track }: { track: Track }) {
  const current = stageIndex(track)
  return (
    <div style={{ display: 'flex', alignItems: 'center', marginBottom: 26 }}>
      {STAGES.map((label, i) => {
        const done = i <= current
        const isLast = i === STAGES.length - 1
        const dotColor = i === 4 && done ? colors.written : i === 3 && done ? colors.approved : done ? colors.computed : colors.inputBorder
        return (
          <div key={label} style={{ display: 'flex', alignItems: 'center', flex: isLast ? 'none' : 1 }}>
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6, flex: 'none' }}>
              <div
                style={{
                  width: 22,
                  height: 22,
                  borderRadius: '50%',
                  background: done ? dotColor : 'transparent',
                  border: `1.5px solid ${done ? dotColor : colors.inputBorder}`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                }}
              >
                {done && <Check size={12} color={colors.bg} strokeWidth={3} />}
              </div>
              <div style={{ fontSize: 10.5, color: done ? colors.text : colors.textFaint, fontWeight: done ? 600 : 400, whiteSpace: 'nowrap' }}>{label}</div>
            </div>
            {!isLast && <div style={{ flex: 1, height: 1.5, background: i < current ? colors.computed : colors.inputBorder, margin: '0 6px 18px' }} />}
          </div>
        )
      })}
    </div>
  )
}

const PREP_TABS: Array<{ id: 'finder' | 'review' | 'pipeline'; label: string }> = [
  { id: 'finder', label: 'Finder' },
  { id: 'review', label: 'Review' },
  { id: 'pipeline', label: 'Pipeline' },
]

export default function PrepareView() {
  // Puramente de presentación - agrupa los 4 bloques ya existentes (scan header + Tracks sin analizar, Para
  // revisar, y el rail Tracks(N)+StageTracker) bajo pestañas; ninguno cambió de lógica, solo de dónde se
  // renderiza. Todo el estado de más abajo sigue viviendo acá arriba, compartido entre pestañas igual que antes.
  const [prepTab, setPrepTab] = useState<'finder' | 'review' | 'pipeline'>('review')
  const [tracks, setTracks] = useState<Track[]>(OLD_LIBRARY_MOCKS)
  const [selectedId, setSelectedId] = useState<string>(OLD_LIBRARY_MOCKS[0]?.identity.id ?? '')
  const [previewOpen, setPreviewOpen] = useState(false)
  const [scanning, setScanning] = useState(false)
  const [scanError, setScanError] = useState<string | null>(null)
  const [scanInfo, setScanInfo] = useState<Pick<LibraryScanResult, 'configured' | 'libraryPath' | 'filesFound' | 'invalid'> | null>(null)

  // Real ANALYZE (New Official Library only - see analyze()/analyzeReal()
  // below). Old Library keeps the original instant mock behavior
  // (analyzeMock()), untouched.
  const [analyzing, setAnalyzing] = useState(false)
  const [analyzeStage, setAnalyzeStage] = useState<string | null>(null)
  const [analyzeError, setAnalyzeError] = useState<string | null>(null)
  const [analyzeSummaries, setAnalyzeSummaries] = useState<Record<string, RealAnalysisSummary>>({})

  // Section Ground Truth editor (docs/SECTION_GROUND_TRUTH_V1.md) - a
  // separate, standalone tool, not Game 4. Only relevant for New Official
  // Library tracks that already have a real half-quadrature grid (i.e.
  // have been through Analyze) - see SectionGroundTruthEditor.tsx's own
  // load error if the grid doesn't exist yet.
  const [sectionEditorOpen, setSectionEditorOpen] = useState(false)

  // Real, persisted review/approval/write state (backend-owned, not React state).
  const review = useReviewState()
  // "Vocales" no longer has its own standalone section - it's now a tab of each track's ReviewDetail (below),
  // sharing this ONE instance so answering there is reflected immediately in the row list's chip count too.
  const vocal = useVocalState()
  // One audio-exclusivity registry for the whole page: "Para revisar"'s cue player and "Vocales"'s question/batch
  // players all share it, so playing a clip in one section always pauses whatever was playing in the other.
  const audioExclusivity = useAudioExclusivity()

  async function runScan() {
    setScanning(true)
    setScanError(null)
    try {
      const scan = await scanNewOfficialLibrary()
      setScanInfo({ configured: scan.configured, libraryPath: scan.libraryPath, filesFound: scan.filesFound, invalid: scan.invalid })
      setTracks((prev) => {
        // Replace any previously-scanned new_official tracks with this
        // scan's results (a file can disappear between scans), keep
        // everything else (Old Library mocks) untouched.
        const withoutOldScan = prev.filter((t) => t.identity.library !== 'new_official')
        return [...withoutOldScan, ...scan.tracks]
      })
      setSelectedId((prev) => {
        if (prev && (scan.tracks.some((t) => t.identity.id === prev) || OLD_LIBRARY_MOCKS.some((t) => t.identity.id === prev))) return prev
        return scan.tracks[0]?.identity.id ?? OLD_LIBRARY_MOCKS[0]?.identity.id ?? ''
      })
    } catch (err) {
      setScanError(err instanceof Error ? err.message : String(err))
    } finally {
      setScanning(false)
    }
  }

  useEffect(() => {
    runScan()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const track = tracks.find((t) => t.identity.id === selectedId)

  function updateTrack(id: string, patch: (t: Track) => Track) {
    setTracks((prev) => prev.map((t) => (t.identity.id === id ? patch(t) : t)))
  }

  function analyzeMock() {
    updateTrack(selectedId, (t) => {
      const analysisStatus: TrackAnalysisStatus = {
        ...t.analysisStatus,
        beatGrid: { status: 'computed', computedAt: nowIso() },
        quadratures: { status: 'computed', computedAt: nowIso() },
        hvr: { status: 'computed', computedAt: nowIso() },
        waveform: { status: 'computed', computedAt: nowIso() },
        pssi: { status: 'computed', computedAt: nowIso() },
        halfQuadratureEnergy: { status: 'computed', computedAt: nowIso() },
        memoryCues: { status: 'proposed', proposedAt: nowIso() },
      }
      return { ...t, analysisStatus, workflowStatus: 'cues_ready' }
    })
  }

  async function analyzeReal(t: Track) {
    setAnalyzing(true)
    setAnalyzeStage('starting')
    setAnalyzeError(null)
    const trackId = t.identity.id
    try {
      if (!t.identity.audioPath) throw new Error('missing_audioPath') // New Official Library tracks always have one; a mock/old track reaching here would be a real bug elsewhere
      const summary = await runPhaAnalysis({ audioPath: t.identity.audioPath, sourceUrl: t.identity.sourceUrl }, setAnalyzeStage)
      setAnalyzeSummaries((prev) => ({ ...prev, [trackId]: summary }))
      applyRealAnalysisResult(trackId, summary)
    } catch (err) {
      setAnalyzeError(err instanceof Error ? err.message : String(err))
      updateTrack(trackId, (prev) => ({
        ...prev,
        analysisStatus: { ...prev.analysisStatus, hvr: { status: 'error' }, memoryCues: { status: 'error' } },
        workflowStatus: 'error',
      }))
    } finally {
      setAnalyzing(false)
      setAnalyzeStage(null)
    }
  }

  function applyRealAnalysisResult(trackId: string, summary: RealAnalysisSummary) {
    updateTrack(trackId, (t) => {
      const ok = (s?: { status: string }) => s?.status === 'OK'
      const artifact = (s?: { status: string }) => (ok(s) ? ({ status: 'computed', computedAt: nowIso() } as const) : ({ status: 'error' } as const))
      const hvrOk = ok(summary.harmonic) && ok(summary.rhythm) && ok(summary.vocal) && ok(summary.timeline)
      const memoryCueStatus: TrackAnalysisStatus['memoryCues']['status'] =
        summary.final_status === 'READY' ? 'proposed' : summary.final_status === 'MANUAL_REVIEW' ? 'manual_review' : 'error'
      const analysisStatus: TrackAnalysisStatus = {
        ...t.analysisStatus,
        beatGrid: artifact(summary.beat_anchor),
        quadratures: artifact(summary.quadratures),
        hvr: hvrOk ? { status: 'computed', computedAt: nowIso() } : { status: 'error' },
        memoryCues: { status: memoryCueStatus, proposedAt: memoryCueStatus !== 'error' ? nowIso() : undefined },
      }
      return { ...t, analysisStatus, workflowStatus: summary.final_status === 'FAILED' ? 'error' : 'cues_ready' }
    })
  }

  function analyze() {
    if (!track) return
    if (track.identity.library === 'new_official') {
      analyzeReal(track)
    } else {
      analyzeMock()
    }
  }

  const reviewEntry = track ? findEntryByPath(review.entries, track.identity.audioPath) : undefined
  const displayTrack = track ? withReviewStatus(track, overlayMemoryCueStatus(reviewEntry)) : undefined
  const rows = displayTrack ? buildPipelineRows(displayTrack) : []
  const canAnalyze = (track?.analysisStatus.memoryCues.status === 'none' || track?.analysisStatus.memoryCues.status === 'error') && !analyzing
  const canPreview = track?.analysisStatus.memoryCues.status !== 'none' && track?.analysisStatus.memoryCues.status !== 'error'
  const lastSummary = track ? analyzeSummaries[track.identity.id] : undefined
  const newCount = tracks.filter((t) => t.identity.library === 'new_official').length

  if (sectionEditorOpen && track) {
    return <SectionGroundTruthEditor track={track} onClose={() => setSectionEditorOpen(false)} />
  }

  return (
    <div style={pageContentStyle}>
      <SectionHeader title="Prepare" subtitle="Analyze never implies Write to Rekordbox — each stage is a separate, explicit action" />

      <div style={{ display: 'flex', gap: 6, marginBottom: 16 }}>
        {PREP_TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setPrepTab(t.id)}
            style={prepTab === t.id ? { ...buttonPrimary, padding: '5px 14px', fontSize: 12 } : { ...buttonPrimary, padding: '5px 14px', fontSize: 12, background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim }}
          >
            {t.label}
          </button>
        ))}
      </div>

      {prepTab === 'finder' && (
        <>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
            <button
              onClick={runScan}
              disabled={scanning}
              style={{ ...(scanning ? buttonDisabled : buttonPrimary), display: 'flex', alignItems: 'center', gap: 6, background: scanning ? undefined : 'transparent', border: `1px solid ${colors.inputBorder}`, color: scanning ? undefined : colors.textDim }}
            >
              <RefreshCw size={12} />
              {scanning ? 'Scanning…' : 'Rescan New Official Library'}
            </button>
            {scanInfo?.configured && (
              <span style={{ fontSize: 10.5, color: colors.textFaint }}>
                {scanInfo.libraryPath} · {newCount} track{newCount === 1 ? '' : 's'} · {scanInfo.filesFound} file{scanInfo.filesFound === 1 ? '' : 's'} scanned
                {scanInfo.invalid.length > 0 && ` · ${scanInfo.invalid.length} invalid/orphaned`}
              </span>
            )}
            {scanInfo && !scanInfo.configured && <span style={{ fontSize: 10.5, color: colors.warn }}>New Official Library path not configured — see Settings.</span>}
          </div>
          {scanError && <div style={{ color: colors.danger, fontSize: 12, marginBottom: 10 }}>{scanError}</div>}
          <UnanalyzedTracksSection onAnalyzed={() => void review.refresh()} />
          {scanInfo && scanInfo.invalid.length > 0 && (
            <div style={{ fontSize: 10.5, color: colors.textFaint, marginBottom: 14, lineHeight: 1.6 }}>
              {scanInfo.invalid.map((e) => (
                <div key={e.path}>
                  ⚠ {e.reason.replace(/_/g, ' ')}: {e.path}
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {prepTab === 'review' && (
        <AudioExclusivityContext.Provider value={audioExclusivity}>
          <ReviewSection state={review} vocal={vocal} />
        </AudioExclusivityContext.Provider>
      )}

      {prepTab === 'pipeline' && (
      <div style={{ display: 'flex', gap: 20, alignItems: 'flex-start' }}>
        {/* Track queue rail (design 07): same tracks / same selection state
            as the old <select>, just a list. */}
        <div style={{ width: 240, flex: 'none', border: `1px solid ${colors.cardBorder}`, borderRadius: 12, overflow: 'hidden', background: colors.bg }}>
          <div style={{ padding: '14px 16px', fontSize: 11, fontWeight: 700, letterSpacing: '0.04em', color: colors.textFaint, borderBottom: `1px solid ${colors.divider}` }}>
            Tracks ({tracks.length})
          </div>
          <div style={{ maxHeight: 640, overflowY: 'auto' }}>
            {tracks.map((t) => {
              const active = t.identity.id === selectedId
              return (
                <button
                  key={t.identity.id}
                  onClick={() => setSelectedId(t.identity.id)}
                  style={{
                    display: 'block',
                    width: '100%',
                    textAlign: 'left',
                    padding: '10px 16px',
                    border: 'none',
                    borderBottom: `1px solid ${colors.rowDivider}`,
                    borderLeft: `2px solid ${active ? colors.accent : 'transparent'}`,
                    background: active ? colors.card : 'transparent',
                    color: colors.text,
                    fontFamily: 'inherit',
                    cursor: 'pointer',
                  }}
                >
                  <div style={{ fontSize: 12, fontWeight: 700, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t.identity.title}</div>
                  <div style={{ fontSize: 11, color: colors.textFaint, marginTop: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {t.identity.artist} · {t.identity.library === 'new_official' ? 'New Official' : 'Old Library'}
                  </div>
                </button>
              )
            })}
          </div>
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
      {!track ? (
        <div style={{ color: colors.textFaint, fontSize: 13 }}>No tracks yet — import something from Discover or check Old Library data.</div>
      ) : (
        <>
          <div style={{ background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: '20px 24px', marginBottom: 18 }}>
            <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 4 }}>{track.identity.title}</div>
            <div style={{ fontSize: 11.5, color: colors.textDim, marginBottom: 14 }}>{track.identity.artist}</div>
            <div style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', columnGap: 10, rowGap: 3, fontSize: 11, color: colors.textFaint, marginBottom: 18, maxWidth: 640 }}>
              {track.identity.release && (
                <>
                  <span>release</span>
                  <span style={{ color: colors.textDim }}>{track.identity.release}</span>
                </>
              )}
              {track.identity.registryTrackId && (
                <>
                  <span>registryTrackId</span>
                  <span style={{ color: colors.textDim, wordBreak: 'break-all' }}>{track.identity.registryTrackId}</span>
                </>
              )}
              <span>source</span>
              <span style={{ color: colors.textDim }}>{track.identity.source}</span>
              {track.identity.sourceUrl && (
                <>
                  <span>sourceUrl</span>
                  <span style={{ color: colors.textDim, wordBreak: 'break-all' }}>{track.identity.sourceUrl}</span>
                </>
              )}
              {track.identity.audioPath && (
                <>
                  <span>audioPath</span>
                  <span style={{ color: colors.textDim, wordBreak: 'break-all' }}>{track.identity.audioPath}</span>
                </>
              )}
              {track.identity.acquisition && (
                <>
                  <span>acquisition</span>
                  <span style={{ color: colors.textDim }}>{track.identity.acquisition}</span>
                </>
              )}
              <span>rating</span>
              <span style={{ color: colors.textDim }}>{track.djMetadata.rating ?? '—'}</span>
              <span>color</span>
              <span style={{ color: colors.textDim }}>{track.djMetadata.color ?? '—'}</span>
              {track.djMetadata.comment && (
                <>
                  <span>comment</span>
                  <span style={{ color: colors.textDim }}>{track.djMetadata.comment}</span>
                </>
              )}
              <span>workflowStatus</span>
              <span style={{ color: colors.textDim }}>{track.workflowStatus}</span>
            </div>
            <StageTracker track={displayTrack ?? track} />
          </div>
        </>
      )}

      {track && (
        <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap' }}>
          <div style={{ flex: '1 1 360px', background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: '6px 18px' }}>
            {rows.map((r) => (
              <div key={r.label} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '9px 0', borderBottom: `1px solid ${colors.cardBorder}` }}>
                <span style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', background: TIER_COLOR[r.tier] }} />
                <span style={{ fontSize: 12.5 }}>{r.label}</span>
                {r.detail && <span style={{ fontSize: 10, color: colors.textFaint, marginLeft: 'auto', letterSpacing: 0.3 }}>{r.detail}</span>}
              </div>
            ))}
          </div>

          <div style={{ flex: '1 1 240px', display: 'flex', flexDirection: 'column', gap: 8, alignSelf: 'flex-start', maxWidth: 260 }}>
            <button onClick={analyze} disabled={!canAnalyze} style={canAnalyze ? buttonPrimary : buttonDisabled}>
              {analyzing ? `Analyzing… (${analyzeStage ?? 'starting'})` : 'Analyze'}
            </button>
            {analyzeError && <div style={{ fontSize: 10.5, color: colors.danger }}>{analyzeError}</div>}
            <button onClick={() => setPreviewOpen(true)} disabled={!canPreview} style={canPreview ? buttonPrimary : buttonDisabled}>
              Preview Cues
            </button>
            <TrackReviewActions entry={reviewEntry} state={review} />
            <div style={{ fontSize: 10.5, color: colors.textFaint, marginTop: 4, lineHeight: 1.5 }}>Escribir solo se habilita con una aprobación vigente, una vista previa reciente, Rekordbox cerrado y sin bloqueos.</div>

            {track.identity.library === 'new_official' && (
              <button
                onClick={() => setSectionEditorOpen(true)}
                style={{ ...buttonPrimary, background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, marginTop: 10 }}
              >
                Edit Sections (Ground Truth)
              </button>
            )}

            {lastSummary && (
              <div style={{ marginTop: 10, padding: '10px 12px', background: colors.inputBg, border: `1px solid ${colors.cardBorder}`, borderRadius: 8, fontSize: 10.5, color: colors.textDim, lineHeight: 1.6 }}>
                <div style={{ fontWeight: 700, marginBottom: 4, color: lastSummary.final_status === 'READY' ? colors.good : lastSummary.final_status === 'MANUAL_REVIEW' ? colors.warn : colors.danger }}>
                  {lastSummary.final_status}
                </div>
                {lastSummary.beat_anchor && (
                  <div>
                    beat/anchor: {lastSummary.beat_anchor.anchor_method} · {lastSummary.beat_anchor.bpm?.toFixed(2)} BPM · {lastSummary.beat_anchor.beat_count} beats
                  </div>
                )}
                {lastSummary.quadratures && <div>quadratures: {lastSummary.quadratures.count}</div>}
                {lastSummary.vocal && <div>vocal regions: {lastSummary.vocal.region_count}</div>}
                {lastSummary.timeline && <div>state runs: {lastSummary.timeline.state_runs} ({lastSummary.timeline.unique_states?.join(', ')})</div>}
                {lastSummary.memory_cues && <div>memory cues: {lastSummary.memory_cues.cue_count}</div>}
                {lastSummary.error && <div style={{ color: colors.danger, marginTop: 4 }}>{lastSummary.failed_stage}: {lastSummary.error}</div>}
              </div>
            )}
          </div>
        </div>
      )}

        </div>
      </div>
      )}

      {previewOpen && track && (
        <div
          onClick={() => setPreviewOpen(false)}
          style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}
        >
          <div onClick={(e) => e.stopPropagation()} style={{ background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 12, padding: 24, maxWidth: 440 }}>
            <div style={{ fontWeight: 700, marginBottom: 10 }}>Preview Cues — {track.identity.title}</div>
            <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 16 }}>
              Placeholder. The real Preview will reuse the same CDJ screen renderer Mix Trainer already uses (CDJScreen/CDJOverview), showing the proposed Memory Cue points on the actual waveform - not built in Shell V1.
            </div>
            <button onClick={() => setPreviewOpen(false)} style={buttonPrimary}>
              Close
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
